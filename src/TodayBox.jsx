/*
  "Today at the barn": the short shared tick list at the top of the Barn Board.

  Staff: tap a time (AM / Midday / PM / Done) to tick it. The name is
  remembered on the device (same "bb-author" key as Board notes). Ticks save on
  the site (backend/today_list.py) and every open screen picks them up within
  POLL_MS, so a tick on a phone shows on the barn iPad and the Cozyla.

  Meghann: "Edit list" behind the site PIN. A brain dump becomes drafts that
  nobody sees until each line is approved. Items always end (a date, a number
  of doses, or until routine), only today's items show, and nothing carries
  over to tomorrow. That's what keeps this from becoming the old Tasks tab.
*/
import { useCallback, useEffect, useState } from "react";
import { createPortal } from "react-dom";
import { HORSE_COLOR } from "./data";
import { Person } from "./Person";
import { AttachBar, FileList } from "./Attach";
import "./today.css";

const API = (typeof import.meta !== "undefined" && import.meta.env && import.meta.env.DEV)
  ? "http://localhost:8000"
  : "";
const POLL_MS = 20_000;
const PEOPLE = ["Meghann", "Sydney", "Clara", "Maddie"];
const SLOT_CHOICES = ["AM", "Midday", "PM"];
const WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
const PIN_KEY = "kb-today-pin";

const hm = (iso) => !iso ? "" : new Date(iso).toLocaleTimeString("en-US", { hour: "numeric", minute: "2-digit" });
const getName = () => { try { return localStorage.getItem("bb-author") || ""; } catch { return ""; } };
const setName = (n) => { try { localStorage.setItem("bb-author", n); } catch { /* private mode */ } };

function HorseChip({ name }) {
  if (!name) return null;
  return <span className="td-horse"><i style={{ background: HORSE_COLOR[name] || "#8a8a8a" }} />{name}</span>;
}

export function WhoPicker({ onPick, onCancel, title = "Who's ticking?" }) {
  const [other, setOther] = useState("");
  return (
    <div className="td-who" role="dialog" aria-label={title}>
      <p>{title} (asked once on this device)</p>
      <div className="td-who-row">
        {PEOPLE.map((p) => <button key={p} onClick={() => onPick(p)}><Person name={p} plain />{p}</button>)}
      </div>
      <div className="td-who-row">
        <input value={other} onChange={(e) => setOther(e.target.value)} placeholder="Someone else" aria-label="Your name" />
        <button disabled={!other.trim()} onClick={() => onPick(other.trim())}>OK</button>
        <button className="td-link" onClick={onCancel}>Cancel</button>
      </div>
    </div>
  );
}

/* The same question in front of everything. Inline it opened below a long list, off a
   phone's screen, so a first tick looked like it did nothing (Maddie, 2026-12-24). */
export function WhoPopup(props) {
  return createPortal(
    <div className="td-editor-bg" onClick={(e) => e.target === e.currentTarget && props.onCancel()}>
      <div className="td-editor td-whopop"><WhoPicker {...props} /></div>
    </div>, document.body);
}

export default function TodayBox() {
  const [data, setData] = useState(null);
  const [err, setErr] = useState("");
  const [who, setWho] = useState(getName);
  const [asking, setAsking] = useState(null);    // pending tick while we ask for a name
  const [editing, setEditing] = useState(false);

  const load = useCallback(() => {
    fetch(API + "/api/today")
      .then((r) => (r.ok ? r.json() : Promise.reject()))
      .then((d) => { setData(d); setErr(""); })
      .catch(() => setErr("Can't reach the site right now. Ticks may be out of date."));
  }, []);
  useEffect(() => {
    load();
    const id = setInterval(load, POLL_MS);
    const vis = () => document.visibilityState === "visible" && load();
    document.addEventListener("visibilitychange", vis);
    return () => { clearInterval(id); document.removeEventListener("visibilitychange", vis); };
  }, [load]);

  const send = async (path, body) => {
    try {
      const r = await fetch(API + path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
      if (!r.ok) throw new Error();
      setData(await r.json());
      setErr("");
    } catch {
      setErr("That tick didn't save. Check the connection and try again.");
    }
  };

  const tap = (item, s) => {
    if (s.tick) {
      if (s.tick.via === "clickup") return;   // marked Complete in ClickUp; undo it there
      if (window.confirm(`Undo ${s.tick.who ? s.tick.who + "'s" : "this"} tick for ${item.horse ? item.horse + " " : ""}${item.text} (${s.slot})?`)) {
        send("/api/today/untick", { item_id: item.id, slot: s.slot });
      }
      return;
    }
    if (!who) { setAsking({ item, s }); return; }
    send("/api/today/tick", { item_id: item.id, slot: s.slot, who });
  };

  const items = data?.items || [];
  const total = items.reduce((n, i) => n + i.slots.length, 0);
  const done = items.reduce((n, i) => n + i.slots.filter((s) => s.tick).length, 0);

  return (
    <div className="bb-paper td-box" style={{ "--paper": "#fffdf5", "--tilt": "0deg" }}>
      <span className="td-tape" aria-hidden="true" />
      <div className="td-head">
        <div className="bb-head">✅ Today at the barn</div>
        {total > 0 && <div className="td-count" data-all={done === total ? "1" : "0"}>{done} of {total} ticked</div>}
      </div>
      {total > 0 && <div className="td-bar"><i style={{ width: `${(100 * done) / total}%` }} /></div>}

      {data && items.length === 0 && <p className="td-empty">Nothing extra today. Bucket meds are on the Feed Buckets tab.</p>}
      <ul className="td-list">
        {items.map((it) => {
          const allDone = it.slots.every((s) => s.tick);
          return (
            <li key={it.id} className="td-item" data-done={allDone ? "1" : "0"}>
              <div className="td-what">
                <HorseChip name={it.horse} />
                <span className="td-text">{it.text}</span>
                {(it.note || it.ends || it.week) && (
                  <div className="td-sub">
                    {it.note && <span>{it.note}</span>}
                    {it.week && <span>{it.week.done} of {it.week.target} this week</span>}
                    {it.ends && <span>{it.ends}</span>}
                  </div>
                )}
                <FileList files={it.files} />
              </div>
              <div className="td-slots">
                {it.slots.map((s) => (
                  <button key={s.slot} className="td-slot" data-on={s.tick ? "1" : "0"} onClick={() => tap(it, s)}
                    aria-label={s.tick ? `${s.slot} ticked by ${s.tick.who || "someone"}. Tap to undo.` : `Tick ${s.slot}`}>
                    <span className="td-box-ic" aria-hidden="true">{s.tick ? "✓" : ""}</span>
                    <span className="td-slot-name">{s.slot}</span>
                    {s.tick && <span className="td-by"><Person name={s.tick.who} plain />{hm(s.tick.at)}{s.tick.via === "text" ? " 💬" : ""}</span>}
                  </button>
                ))}
              </div>
            </li>
          );
        })}
      </ul>
      {asking && (
        <WhoPopup
          onCancel={() => setAsking(null)}
          onPick={(n) => { setName(n); setWho(n); const a = asking; setAsking(null); send("/api/today/tick", { item_id: a.item.id, slot: a.s.slot, who: n }); }}
        />
      )}
      {err && <p className="td-err">{err}</p>}
      <div className="td-foot">
        {who ? <button className="td-link" onClick={() => { setName(""); setWho(""); }}>Ticking as <Person name={who} plain />{who} · change</button> : <span />}
        {data?.editing && <button className="td-link" onClick={() => setEditing(true)}>Edit list</button>}
      </div>
      {/* portal: the paper card is rotated, which would trap a fixed overlay inside it */}
      {editing && createPortal(<TodayEditor onClose={() => { setEditing(false); load(); }} />, document.body)}
    </div>
  );
}

/* ------------------------------------------------------------------ editor */
const blank = { horse: "", text: "", note: "", slots: [], days: [], per_week: null, once_on: null, end_date: null, end_count: null, until_routine: true };

function schedOf(it) {
  if (it.once_on) return "once";
  if (it.per_week) return "week";
  if (it.days && it.days.length) return "days";
  return "daily";
}
function endsOf(it) {
  if (it.end_date) return "date";
  if (it.end_count) return "count";
  return "routine";
}

function ItemForm({ item, horses, onSave, onCancel, saveLabel }) {
  const [f, setF] = useState({ ...blank, ...item, horse: item.horse || "", note: item.note || "" });
  const [sched, setSched] = useState(schedOf(item));
  const [ends, setEnds] = useState(item.once_on ? "routine" : endsOf(item));
  const set = (k, v) => setF((x) => ({ ...x, [k]: v }));
  const toggle = (k, v) => setF((x) => ({ ...x, [k]: x[k].includes(v) ? x[k].filter((y) => y !== v) : [...x[k], v] }));
  const save = () => {
    const out = { ...f, horse: f.horse || null };
    out.days = sched === "days" ? f.days : [];
    out.per_week = sched === "week" ? Number(f.per_week) || 3 : null;
    out.once_on = sched === "once" ? f.once_on || new Date().toISOString().slice(0, 10) : null;
    if (sched === "week") out.slots = [];
    out.end_date = ends === "date" && sched !== "once" ? f.end_date : null;
    out.end_count = ends === "count" && sched !== "once" ? Number(f.end_count) || null : null;
    out.until_routine = ends === "routine" && sched !== "once";
    onSave(out);
  };
  return (
    <div className="td-form">
      <div className="td-form-row">
        <select value={f.horse} onChange={(e) => set("horse", e.target.value)} aria-label="Horse">
          <option value="">No horse</option>
          {horses.map((h) => <option key={h}>{h}</option>)}
        </select>
        <input value={f.text} onChange={(e) => set("text", e.target.value)} placeholder="What to do" aria-label="What to do" />
      </div>
      <input value={f.note} onChange={(e) => set("note", e.target.value)} placeholder="Small note (optional): arena or porch, never the paddock" aria-label="Note" />
      {sched !== "week" && (
        <div className="td-form-row" role="group" aria-label="Times">
          <span className="td-lbl">Times</span>
          {SLOT_CHOICES.map((s) => (
            <button key={s} className="td-chip" data-on={f.slots.includes(s) ? "1" : "0"} onClick={() => toggle("slots", s)}>{s}</button>
          ))}
          <span className="td-hint">{f.slots.length ? "" : "none = one Done box"}</span>
        </div>
      )}
      <div className="td-form-row" role="group" aria-label="When">
        <span className="td-lbl">When</span>
        {[["daily", "Every day"], ["days", "Some days"], ["week", "× a week"], ["once", "One day"]].map(([k, l]) => (
          <button key={k} className="td-chip" data-on={sched === k ? "1" : "0"} onClick={() => setSched(k)}>{l}</button>
        ))}
      </div>
      {sched === "days" && (
        <div className="td-form-row">
          {WEEKDAYS.map((d, i) => <button key={d} className="td-chip" data-on={f.days.includes(i) ? "1" : "0"} onClick={() => toggle("days", i)}>{d}</button>)}
        </div>
      )}
      {sched === "week" && (
        <div className="td-form-row"><input type="number" min="1" max="6" value={f.per_week || 3} onChange={(e) => set("per_week", e.target.value)} aria-label="Times a week" className="td-num" /> times a week (Mon–Sun)</div>
      )}
      {sched === "once" && (
        <div className="td-form-row"><input type="date" value={f.once_on || ""} onChange={(e) => set("once_on", e.target.value)} aria-label="Date" /></div>
      )}
      {sched !== "once" && (
        <div className="td-form-row" role="group" aria-label="Ends">
          <span className="td-lbl">Ends</span>
          {[["date", "On a date"], ["count", "After doses"], ["routine", "Until routine"]].map(([k, l]) => (
            <button key={k} className="td-chip" data-on={ends === k ? "1" : "0"} onClick={() => setEnds(k)}>{l}</button>
          ))}
          {ends === "date" && <input type="date" value={f.end_date || ""} onChange={(e) => set("end_date", e.target.value)} aria-label="End date" />}
          {ends === "count" && <input type="number" min="1" value={f.end_count || ""} onChange={(e) => set("end_count", e.target.value)} aria-label="Number of ticks" className="td-num" />}
        </div>
      )}
      <div className="td-form-row td-form-actions">
        <button className="td-primary" disabled={!f.text.trim()} onClick={save}>{saveLabel}</button>
        <button className="td-link" onClick={onCancel}>Cancel</button>
      </div>
    </div>
  );
}

function summary(it) {
  const when = it.once_on ? new Date(it.once_on + "T12:00").toLocaleDateString("en-US", { weekday: "short", month: "short", day: "numeric" }) : it.per_week ? `${it.per_week}× a week`
    : it.days?.length ? it.days.map((d) => WEEKDAYS[d]).join(", ") : "every day";
  const times = it.slots?.length ? it.slots.join(" + ") : "";
  return [times, when, it.ends].filter(Boolean).join(" · ");
}

function TodayEditor({ onClose }) {
  const [pin, setPin] = useState(() => { try { return sessionStorage.getItem(PIN_KEY) || ""; } catch { return ""; } });
  const [ok, setOk] = useState(false);
  const [list, setList] = useState(null);
  const [err, setErr] = useState("");
  const [dumpText, setDumpText] = useState("");
  const [dumpFiles, setDumpFiles] = useState([]);
  const [adding, setAdding] = useState(false);
  const [open, setOpen] = useState(null);     // item id being edited, or "new"

  const call = useCallback(async (path, method = "GET", body, usePin = pin) => {
    const r = await fetch(API + path, {
      method, headers: { "Content-Type": "application/json", "X-Pin": usePin },
      body: body ? JSON.stringify(body) : undefined,
    });
    if (r.status === 401) throw new Error("Wrong PIN.");
    if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail || "Didn't save. Try again.");
    return r.json();
  }, [pin]);

  const run = async (p) => {
    setErr("");
    try { const d = await p; if (d && d.items) setList(d); return d; } catch (e) { setErr(e.message); return null; }
  };

  const unlock = async (p = pin) => {
    const d = await run(call("/api/today/items", "GET", null, p));
    if (d) { setOk(true); try { sessionStorage.setItem(PIN_KEY, p); } catch { /* */ } }
  };
  useEffect(() => { if (pin) unlock(pin); }, []);  // eslint-disable-line react-hooks/exhaustive-deps

  const drafts = list?.items.filter((i) => i.status === "draft") || [];
  const active = list?.items.filter((i) => i.status === "active") || [];

  return (
    <div className="td-editor-bg" role="dialog" aria-label="Edit today's list">
      <div className="td-editor">
        <div className="td-ed-head">
          <h3>Edit the list</h3>
          <button className="td-link" onClick={onClose}>Done</button>
        </div>
        {!ok ? (
          <div className="td-form-row">
            <input type="password" inputMode="numeric" value={pin} onChange={(e) => setPin(e.target.value)} placeholder="PIN" aria-label="PIN"
              onKeyDown={(e) => e.key === "Enter" && unlock()} />
            <button className="td-primary" onClick={() => unlock()}>Open</button>
          </div>
        ) : (
          <>
            {list && list.due_today > list.soft_cap && (
              <p className="td-warn">{list.due_today} things are due today. Lists over {list.soft_cap} stop getting used. Can anything move off or wait?</p>
            )}

            <section className="td-ed-sec">
              <h4>Brain dump</h4>
              <p className="td-hint">One thing per line, like "Mickey midday gabapentin 5 caps" or "Qu hand walk 15 min 5x/week". They become drafts: nobody sees them until you approve each one.</p>
              <textarea value={dumpText} onChange={(e) => setDumpText(e.target.value)} rows={4} aria-label="Brain dump" />
              <AttachBar files={dumpFiles} onChange={setDumpFiles} onBusy={setAdding} />
              {dumpFiles.length > 0 && <p className="td-hint">These go with the first line. For another line, make its draft separately.</p>}
              <button className="td-primary" disabled={adding || !dumpText.trim()} onClick={async () => { if (await run(call("/api/today/dump", "POST", { text: dumpText, files: dumpFiles.map((f) => f.id) }))) { setDumpText(""); setDumpFiles([]); } }}>Make drafts</button>
            </section>

            {drafts.length > 0 && (
              <section className="td-ed-sec">
                <h4>Drafts · {drafts.length}</h4>
                {drafts.map((it) => (
                  <div key={it.id} className="td-ed-item" data-draft="1">
                    {open === it.id ? (
                      <ItemForm item={it} horses={list.horses} saveLabel="Approve" onCancel={() => setOpen(null)}
                        onSave={async (b) => { if (await run(call(`/api/today/items/${it.id}`, "PUT", { ...b, status: "active" }))) setOpen(null); }} />
                    ) : (
                      <>
                        <div><HorseChip name={it.horse} /> <b>{it.text}</b><div className="td-sub"><span>{summary(it)}</span></div><FileList files={it.files} /></div>
                        <div className="td-ed-btns">
                          <button className="td-primary" onClick={() => run(call(`/api/today/items/${it.id}`, "PUT", { ...it, status: "active" }))}>Approve</button>
                          <button className="td-link" onClick={() => setOpen(it.id)}>Fix</button>
                          <button className="td-link" onClick={() => run(call(`/api/today/items/${it.id}/off`, "POST"))}>Drop</button>
                        </div>
                      </>
                    )}
                  </div>
                ))}
              </section>
            )}

            <section className="td-ed-sec">
              <h4>On the list · {active.length}</h4>
              {active.map((it) => (
                <div key={it.id} className="td-ed-item" data-routine={it.routine ? "1" : "0"}>
                  {open === it.id ? (
                    <ItemForm item={it} horses={list.horses} saveLabel="Save" onCancel={() => setOpen(null)}
                      onSave={async (b) => { if (await run(call(`/api/today/items/${it.id}`, "PUT", { ...b, status: "active" }))) setOpen(null); }} />
                  ) : (
                    <>
                      <div>
                        <HorseChip name={it.horse} /> <b>{it.text}</b>
                        <div className="td-sub"><span>{summary(it)}</span>{!it.due_today && <span>not due today</span>}</div>
                        {it.routine && <p className="td-routine">Ticked every day for 2 weeks. Routine now? Move it to Feed Buckets and take it off.</p>}
                      </div>
                      <div className="td-ed-btns">
                        <button className="td-link" onClick={() => setOpen(it.id)}>Edit</button>
                        <button className="td-link" onClick={() => window.confirm(`Take "${it.text}" off the list? Its ticks are kept.`) && run(call(`/api/today/items/${it.id}/off`, "POST"))}>Take off</button>
                      </div>
                    </>
                  )}
                </div>
              ))}
              {open === "new" ? (
                <div className="td-ed-item">
                  <ItemForm item={blank} horses={list.horses} saveLabel="Add" onCancel={() => setOpen(null)}
                    onSave={async (b) => { if (await run(call("/api/today/items", "POST", b))) setOpen(null); }} />
                </div>
              ) : (
                <button className="td-link" onClick={() => setOpen("new")}>+ Add one thing</button>
              )}
            </section>
          </>
        )}
        {err && <p className="td-err">{err}</p>}
      </div>
    </div>
  );
}
