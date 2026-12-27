/*
  "The horses' week", on its own tab (#week). It was on the Barn Board until
  2026-12-26, where it pushed the notes off the screen. Keep it short: small
  type, one row per thing, and side by side wherever the screen is wide enough.

  Four views in one box so it never fills the screen:
    Today     the next few things worth doing, each with a reason; finish one and the
              next takes its place (horsePlan.js)
    By horse  tap a horse: this week's goals, who did what, what's left
    By type   tap Rides / Ground / Body / Other: every horse, most left first
    Focus areas  every-horse-once goals, and one horse learning one thing

  Ticks save on the site (backend/horse_week.py) and go into the Training Log a
  few minutes later (backend/training_log.py); entries made there count too. Meghann's "Edit" (site PIN) sets each horse to Fine to ride, Check
  with me, Walk only or Resting, and changes goals, month goals and picks.
*/
import { useCallback, useEffect, useMemo, useState } from "react";
import { createPortal } from "react-dom";
import { HORSE_COLOR } from "./data";
import { WhoPopup } from "./TodayBox";
import { bodyLeft, buildPlan, doneToday, left, swap, tally, why } from "./horsePlan";
import { Person } from "./Person";
import { AttachBar, FileList } from "./Attach";
import "./horseWeek.css";

const API = (typeof import.meta !== "undefined" && import.meta.env && import.meta.env.DEV)
  ? "http://localhost:8000"
  : "";
const POLL_MS = 30_000;
const PIN_KEY = "kb-today-pin";
const PLAN_KEY = "kb-horse-plan";
const KINDS = [["r", "Rides"], ["g", "Ground"], ["b", "Body"], ["o", "Other"]];
const KIND_ONE = { r: "Ride", g: "Ground", b: "Body", o: "Other" };
const STATUS = [["ok", "Fine to ride"], ["ask", "Check with me"], ["walk", "Walk only"], ["rest", "Resting"]];
const STATUS_LINE = { ask: "Check with Meghann first.", walk: "Walk only.", rest: "Resting." };
const STAGES = ["Learning", "Getting it", "Got it"];

const read = (k, d) => { try { return JSON.parse(localStorage.getItem(k)) ?? d; } catch { return d; } };
const write = (k, v) => { try { localStorage.setItem(k, JSON.stringify(v)); } catch { /* private mode */ } };
const getName = () => { try { return localStorage.getItem("bb-author") || ""; } catch { return ""; } };
const saveName = (n) => { try { localStorage.setItem("bb-author", n); } catch { /* private mode */ } };
const dow = (iso, today) => (iso === today ? "Today" : new Date(iso + "T12:00").toLocaleDateString("en-US", { weekday: "short" }));
const nice = (iso) => new Date(iso + "T12:00").toLocaleDateString("en-US", { weekday: "short", month: "short", day: "numeric" });
const list = (xs) => (xs.length < 2 ? xs.join("") : `${xs.slice(0, -1).join(", ")} and ${xs.at(-1)}`);
const statusNote = (h) => (h.note && h.status === "walk" && /walk/i.test(h.note) ? h.note : [STATUS_LINE[h.status], h.note].filter(Boolean).join(" "));

function Name({ name }) {
  return <span className="hw-name"><i style={{ background: HORSE_COLOR[name] || "#8a8a8a" }} />{name}</span>;
}

export default function HorseWeek() {
  const [data, setData] = useState(null);
  const [err, setErr] = useState("");
  const [tab, setTab] = useState("plan");
  const [picked, setPicked] = useState(null);
  const [kind, setKind] = useState("r");
  const [asking, setAsking] = useState(null);
  const [riding, setRiding] = useState(null);
  const [adding, setAdding] = useState(null);
  const [noting, setNoting] = useState(null);
  const [editing, setEditing] = useState(false);

  const load = useCallback(() => {
    fetch(API + "/api/horse-week")
      .then((r) => (r.ok ? r.json() : Promise.reject()))
      .then((d) => { setData(d); setErr(""); })
      .catch(() => setErr("Can't reach the site right now. The horses' week may be out of date."));
  }, []);
  useEffect(() => {
    load();
    const id = setInterval(load, POLL_MS);
    const vis = () => document.visibilityState === "visible" && load();
    document.addEventListener("visibilitychange", vis);
    return () => { clearInterval(id); document.removeEventListener("visibilitychange", vis); };
  }, [load]);

  const send = useCallback(async (path, body) => {
    try {
      const r = await fetch(API + "/api/horse-week/" + path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
      if (!r.ok) throw new Error();
      setData(await r.json());
      setErr("");
    } catch {
      setErr("That didn't save. Check the connection and try again.");
    }
  }, []);
  // Ticking needs a name; ask once, then carry on with the same tap. Undo doesn't.
  // A ride also asks who rode, since the Training Log keeps that.
  const act = (path, body, ride) => {
    const name = getName();             // the Today box may have set or cleared it
    if (body.on === false) return send(path, { ...body, who: name || null });
    if (!name) return setAsking({ path, body, ride });
    if (ride) return setRiding({ path, body: { ...body, who: name }, ride });
    send(path, { ...body, who: name });
  };

  if (!data) return err ? <div className="bb-paper hw-box" style={{ "--paper": "#fffdf5" }}><p className="td-err">{err}</p></div> : null;
  const sel = data.horses.find((h) => h.name === picked) || data.horses[0];
  const open = (name) => { setPicked(name); setTab("horse"); };

  return (
    <div className="bb-paper hw-box" style={{ "--paper": "#fffdf5", "--tilt": "0deg" }}>
      <span className="td-tape" aria-hidden="true" />
      <div className="td-head">
        <div className="bb-head">🐴 The horses' week</div>
        <div className="td-count">{nice(data.start)} to {nice(data.end)}</div>
      </div>
      <div className="hw-tabs">
        {[["plan", "Today"], ["horse", "By horse"], ["type", "By type"], ["month", "Focus areas"]].map(([k, l]) => (
          <button key={k} data-on={tab === k ? "1" : "0"} aria-pressed={tab === k} onClick={() => setTab(k)}>{l}</button>
        ))}
      </div>
      {tab === "plan" && <Plan data={data} act={act} open={open} addNote={setNoting} addExtra={setAdding} />}
      {tab === "horse" && <ByHorse data={data} h={sel} pick={setPicked} act={act} addExtra={setAdding} addNote={setNoting} />}
      {tab === "type" && <ByType data={data} kind={kind} setKind={setKind} open={open} />}
      {tab === "month" && <Month data={data} act={act} />}
      {data.autolog && (tab === "horse" || tab === "month") && <p className="hw-more">Ticks go into the Training Log by themselves after about 10 minutes, so there's time to undo.</p>}
      {!data.log_live && <p className="hw-quiet">Can't read the Training Log right now, so only rides ticked here are counted.</p>}
      {asking && (
        <WhoPopup onCancel={() => setAsking(null)}
          onPick={(n) => { saveName(n); const a = asking; setAsking(null); if (a.ride) setRiding({ ...a, body: { ...a.body, who: n } }); else send(a.path, { ...a.body, who: n }); }} />
      )}
      {adding && createPortal(<AddExtra {...adding} today={data.date} onClose={() => setAdding(null)}
        onPick={(what, ride) => { const a = adding; setAdding(null); act("extra", { horse: a.horse, day: a.day, what }, ride && a.horse); }} />, document.body)}
      {riding && createPortal(
        <div className="td-editor-bg" role="dialog" aria-label={`Who rode ${riding.ride}?`} onClick={(e) => e.target === e.currentTarget && setRiding(null)}>
          <div className="td-editor hw-rider">
            <h3>{riding.ride}'s ride</h3>
            <NoteField value={riding.body.note || ""} onChange={(note) => setRiding((x) => ({ ...x, body: { ...x.body, note } }))} />
            <AttachBar files={riding.files || []} onBusy={(busy) => setRiding((x) => x && { ...x, busy })} onChange={(fn) => setRiding((x) => x && { ...x, files: fn(x.files || []) })} />
            <p className="hw-ask"><b>Who rode?</b> Tapping a name saves it.</p>
            <div className="hw-opts">
              {[riding.body.who, ...data.riders.filter((r) => r !== riding.body.who)].filter((r) => data.riders.includes(r)).map((r) => (
                <button key={r} disabled={riding.busy} onClick={() => { setRiding(null); send(riding.path, { ...riding.body, rider: r, files: ids(riding.files) }); }}><Person name={r} plain />{r === riding.body.who ? `${r} (me)` : r}</button>
              ))}
              <button disabled={riding.busy} onClick={() => { setRiding(null); send(riding.path, { ...riding.body, files: ids(riding.files) }); }}>Not sure</button>
            </div>
            <button className="td-link" onClick={() => setRiding(null)}>Cancel, don't tick it</button>
          </div>
        </div>, document.body)}
      {noting?.many && createPortal(<NotePick {...noting} pick={setNoting} onClose={() => setNoting(null)} />, document.body)}
      {noting && !noting.many && createPortal(<NoteEditor {...noting} onClose={() => setNoting(null)} onSave={(note, files) => { send("note", { tick: noting.tick, extra: noting.extra, note, files: ids(files) }); setNoting(null); }} />, document.body)}
      {err && <p className="td-err">{err}</p>}
      {data.editing && <div className="td-foot"><span /><button className="td-link" onClick={() => setEditing(true)}>Edit horses and goals</button></div>}
      {editing && createPortal(<Editor data={data} setData={setData} start={sel.name} onClose={() => { setEditing(false); load(); }} />, document.body)}
    </div>
  );
}

/* ------------------------------------------------------------------ notes */
const ids = (files) => (files || []).map((f) => f.id);
function NoteField({ value, onChange }) {
  return <label className="hw-notefield">Any notes? <span>Optional</span>
    <textarea rows={2} maxLength={500} value={value} onChange={(e) => onChange(e.target.value)} placeholder="Did great, tripped a lot..." /></label>;
}
function NoteEditor({ title, note, files, onSave, onClose }) {
  const [text, setText] = useState(note || "");
  const [added, setAdded] = useState([]);
  const [busy, setBusy] = useState(false);
  return (
    <div className="td-editor-bg" role="dialog" aria-label={`Note for ${title}`} onClick={(e) => e.target === e.currentTarget && onClose()}>
      <div className="td-editor hw-rider">
        <h3>{title}</h3>
        <NoteField value={text} onChange={setText} />
        <FileList files={files} />
        <AttachBar files={added} onChange={setAdded} onBusy={setBusy} />
        <div className="td-form-row"><button className="td-primary" disabled={busy || (text.trim() === (note || "") && !added.length)} onClick={() => onSave(text.trim(), added)}>Save</button></div>
        <button className="td-link" onClick={onClose}>Cancel</button>
      </div>
    </div>
  );
}
/* Several days ticked: read every note, or tap a day to write one. */
function NotePick({ title, many, pick, onClose }) {
  return (
    <div className="td-editor-bg" role="dialog" aria-label={`Notes for ${title}`} onClick={(e) => e.target === e.currentTarget && onClose()}>
      <div className="td-editor hw-rider">
        <h3>{title}</h3>
        {many.map((t) => <button key={t.tick} className="hw-notepick" onClick={() => pick({ tick: t.tick, note: t.note, files: t.files, title: `${title}, ${t.label}` })}>
          <Person name={t.who} plain /><b>{t.label}</b><span>{t.note || (t.files?.length ? "" : "Add a note")}{t.files?.length ? ` 📎 ${t.files.length}` : ""}</span></button>)}
        <button className="td-link" onClick={onClose}>Close</button>
      </div>
    </div>
  );
}
/* The note on one tick or extra, or a way to add one. */
function Note({ d, title, addNote }) {
  const key = d.tick ? { tick: d.tick } : d.id ? { extra: d.id } : null;
  if (!key) return null;
  const edit = () => addNote({ ...key, title, note: d.note, files: d.files });
  return <button className="td-link" aria-label={`${d.note ? "Change" : "Add a"} note: ${title}`} onClick={edit}>Note</button>;
}

/* ------------------------------------------------------------------ plan */
function Plan({ data, act, open, addNote, addExtra }) {
  const [st, setSt] = useState(() => { const s = read(PLAN_KEY, {}); return { n: s.n || 3, day: s.day, plan: s.plan || [], skipped: s.skipped || [] }; });
  const fresh = st.day === data.date;
  const plan = useMemo(() => buildPlan(data, st.n, fresh ? st.plan : [], fresh ? st.skipped : []), [data, st, fresh]);
  const keep = (x) => { const next = { ...st, day: data.date, plan, skipped: fresh ? st.skipped : [], ...x }; setSt(next); write(PLAN_KEY, next); };
  // Remember what was offered, so a tick or a poll doesn't reshuffle the list.
  const sig = JSON.stringify(plan);
  useEffect(() => { if (!fresh || JSON.stringify(st.plan) !== sig) keep({}); }, [sig, fresh]);  // eslint-disable-line react-hooks/exhaustive-deps

  const horse = (n) => data.horses.find((h) => h.name === n);
  const todo = (n) => data.month.filter((m) => (m.horse ? m.horse === n && m.stage < 2 : m.horses.some((x) => x.name === n && !x.done))).map((m) => m.title.toLowerCase().replace(/meghann/g, "Meghann"));
  const cards = plan.map((p) => { const h = horse(p.horse), g = h.goals.find((x) => x.id === p.goal); return { h, g }; });
  const did = doneToday(data);
  const done = did.length + data.picks.filter((p) => p.done_day).length;
  const working = cards.some((c) => c.g.kind === "r" || c.g.kind === "g");
  const hold = data.horses.filter((h) => h.status === "ask" || h.status === "rest");
  const noBody = data.horses.filter((h) => !h.body.length && !h.extras.some((x) => x.kind === "b") && !h.goals.some((g) => g.kind === "b" && g.done.length)).map((h) => h.name);
  return (
    <>
      <div className="hw-planhead">
        <b>{done} done today</b>
        <span className="hw-size">Show
          {[2, 3, 4].map((n) => <button key={n} data-on={st.n === n ? "1" : "0"} aria-pressed={st.n === n} aria-label={`Show ${n} at a time`} onClick={() => keep({ n })}>{n}</button>)}
        </span>
      </div>
      <div className="hw-cards">
        {data.picks.map((p) => (
          <div key={"p" + p.id} className="hw-card" data-done={p.done_day ? "1" : "0"}>
            <div className="hw-card-top">
              <div className="hw-what">{p.horse && <Name name={p.horse} />}<h4>{p.text}</h4></div>
              <button className="hw-did" onClick={() => act("pick", { id: p.id, on: !p.done_day })}>{p.done_day ? `✓ ${p.done_by || "Done"}. Undo` : "Did it"}</button>
            </div>
            <p className="hw-pick">Meghann's pick</p>
            {p.horse && horse(p.horse).status !== "ok" && <p>{statusNote(horse(p.horse))}</p>}
          </div>
        ))}
        {cards.map(({ h, g }, i) => {
          const work = g.kind === "r" || g.kind === "g", extra = work ? todo(h.name) : [];
          return (
            <div key={h.name} className="hw-card" data-done="0">
              <div className="hw-card-top">
                <div className="hw-what"><button className="hw-plain" onClick={() => open(h.name)}><Name name={h.name} /></button><h4 className="hw-kind" data-k={g.kind}>{g.label}</h4></div>
                <button className="hw-swap" aria-label={`Swap ${h.name}: ${g.label}`} onClick={() => keep(swap(data, st.n, plan, i, fresh ? st.skipped : []))}>Swap</button>
                <button className="hw-did" aria-label={`Did it, ${h.name}: ${g.label}`} onClick={() => act("tick", { id: g.id, on: true }, g.kind === "r" && h.name)}>Did it</button>
              </div>
              <p>
                {why(h, g)}{h.note ? ` ${h.note}` : ""}
                {h.status === "ok" && extra.length > 0 && <> Could add: {extra.join(", ")}.</>}
                {work && bodyLeft(h).length > 0 && <> <span className="hw-bodyleft">Body work left:</span> {bodyLeft(h).join(", ")}.</>}
              </p>
              {!work && <button className="td-link hw-instead" onClick={() => addExtra({ horse: h.name, day: data.date })}>Did a bath or something else instead</button>}
            </div>
          );
        })}
      </div>
      {cards.length === 0 && <p className="td-empty">That's everything for today. Nice work.</p>}
      {did.length > 0 && (
        <div className="hw-extras hw-didlist">
          <b>Done today</b>
          {did.map((d, i) => (
            <div key={i}>
              <span>✓ <b>{d.horse}</b>: <span className="hw-kind" data-k={d.kind}>{d.label}</span>{d.who && <> <Person name={d.who} /></>}</span>
              <Note d={d} title={`${d.horse}: ${d.label}`} addNote={addNote} />
              {(d.tick || (d.id && !d.goal)) && <button className="td-link" aria-label={`Undo ${d.horse}: ${d.label}`} onClick={() => (d.tick ? act("tick", { id: d.goal, on: false }) : act("extra", { id: d.id, on: false }))}>Undo</button>}
              {d.note && <q>{d.note}</q>}
              <FileList files={d.files} />
            </div>
          ))}
        </div>
      )}
      {working && noBody.length > 0 && <p className="hw-more"><b>More time?</b> No body work yet this week: {list(noBody)}.</p>}
      {hold.length > 0 && <div className="hw-hold"><b>Not on the list</b>{hold.map((h) => <p key={h.name}><b>{h.name}:</b> {statusNote(h)}</p>)}</div>}
    </>
  );
}

/* ------------------------------------------------------------------ by horse */
/* "Walk, in hand or under saddle" -> the name, and the rest as the small line. */
const split = (label) => { const i = label.indexOf(", "); return i < 0 ? [label, ""] : [label.slice(0, i), label.slice(i + 2)]; };
/* The one small line under a goal, laid out like Meghann's fuel tracker. It's there
   before and after a tick, so rows never grow: who did it is inside the circles. */
function GoalLine({ g, h, today, addNote }) {
  const ticks = g.done.filter((d) => d.tick), title = `${h.name}: ${split(g.label)[0]}`;
  const day = (d) => (g.done.length > 2 ? new Date(d.day + "T12:00").toLocaleDateString("en-US", { weekday: "short" }).slice(0, 2) : dow(d.day, today));
  if (!g.done.length) return <span className="hw-line"><span>{split(g.label)[1] || (g.target ? "Not yet" : "Optional")}</span></span>;
  const one = ticks.length === 1 && ticks[0];
  const noted = ticks.some((t) => t.note || t.files?.length);
  return (
    <span className="hw-line">
      <span>{g.done.map((d) => day(d) + (d.what ? ` ${d.what.toLowerCase()}` : "")).join(g.done.length > 2 ? " " : ", ")}</span>
      {ticks.length > 0 && <button className="td-link hw-notelink" aria-label={`${noted ? "Read or change" : "Add a"} note: ${title}`}
        onClick={() => addNote(one ? { tick: one.tick, note: one.note, files: one.files, title: `${title}, ${dow(one.day, today)}` } : { title, many: ticks.map((t) => ({ ...t, label: dow(t.day, today) })) })}>{noted ? "Note ✎" : "Note"}</button>}
    </span>
  );
}

function ByHorse({ data, h, pick, act, addExtra, addNote }) {
  // Which day a tick is for: today, or earlier this week for something missed.
  const [day, setDay] = useState(null);
  const days = [];
  for (const d = new Date(data.start + "T12:00"); days.at(-1) !== data.date && days.length < 7; d.setDate(d.getDate() + 1)) {
    days.push(`${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`);
  }
  const on = days.includes(day) ? day : data.date;
  const count = (x) => (x.status === "rest" ? "Resting" : tally(x).join(" of "));
  const learning = data.month.filter((m) => (m.horse ? m.horse === h.name && m.stage < 2 : m.horses.some((x) => x.name === h.name && !x.done))).map((m) => m.title);
  const things = (xs) => xs.map((x) => `${dow(x.day, data.date)}: ${x.what}`).join("; ");
  return (
    <>
      <div className="hw-chips">
        {data.horses.map((x) => (
          <button key={x.name} data-on={x.name === h.name ? "1" : "0"} aria-pressed={x.name === h.name} onClick={() => pick(x.name)}>
            <Name name={x.name} /><span>{x.status === "ask" ? "Ask" : x.status === "rest" ? "Rest" : tally(x).join("/")}</span>
          </button>
        ))}
      </div>
      <div className="hw-one">
        <div className="td-head"><h3>{h.name}</h3><span className="td-count">{count(h)}{h.status === "rest" ? "" : " this week"}{h.extras.length ? `, +${h.extras.length} extra` : ""}</span></div>
        {(h.status !== "ok" || h.note) && <p className="hw-flag">{statusNote(h)}</p>}
        {days.length > 1 && (
          <div className="hw-days"><span>Tick<br />for</span>
            {days.map((d) => <button key={d} data-on={d === on ? "1" : "0"} aria-pressed={d === on} onClick={() => setDay(d)}>{dow(d, data.date)}</button>)}
          </div>
        )}
        <div className="hw-goals">{h.goals.filter((g) => h.status !== "rest" || g.kind === "b" || g.kind === "o").map((g) => (
          <div key={g.id} className="hw-row hw-goal">
            <div><b className="hw-kind" data-k={g.kind}>{split(g.label)[0]}</b><GoalLine g={g} h={h} today={data.date} addNote={addNote} /></div>
            <div className="hw-pips">
              {Array.from({ length: Math.max(g.target, g.done.length, 1) }, (_, i) => {
                const d = g.done[i], locked = d && !g.done.some((x) => x.tick);
                return <button key={i} data-k={g.kind} data-on={d ? "1" : "0"} disabled={locked} title={locked ? "From the Training Log" : undefined}
                  aria-label={`${g.label} ${i + 1}: ${d ? `done ${dow(d.day, data.date)}${d.who ? ` by ${d.who}` : ""}` : "not done"}`} onClick={() => act("tick", { id: g.id, on: !d, day: on }, g.kind === "r" && h.name)}>{d && (d.who ? <Person name={d.who} plain /> : "✓")}</button>;
              })}
            </div>
          </div>
        ))}</div>
        {h.extras.length > 0 && (
          <div className="hw-extras">
            <b>Extras this week</b>
            {h.extras.map((x, i) => (
              <div key={x.id || "log" + i}>
                <span><b className="hw-kind" data-k={x.kind}>{x.what}</b> {dow(x.day, data.date)} <Person name={x.who} /></span>
                <Note d={x} title={`${h.name}: ${x.what}, ${dow(x.day, data.date)}`} addNote={addNote} />
                {x.id && <button className="td-link" aria-label={`Take back ${x.what}`} onClick={() => act("extra", { id: x.id, on: false })}>Undo</button>}
                {x.note && <q>{x.note}</q>}
                <FileList files={x.files} />
              </div>
            ))}
          </div>
        )}
        <button className="hw-add" onClick={() => addExtra({ horse: h.name, day: on })}>+ Add something extra</button>
        {h.body.length > 0 && <div className="hw-row"><div><b className="hw-kind" data-k="b">Other body work</b><span>{things(h.body)}</span></div></div>}
        {h.other.length > 0 && <div className="hw-row"><div><b>Other</b><span>{things(h.other)}</span></div></div>}
        {learning.length > 0 && h.status !== "rest" && <div className="hw-row"><div><b>Still to practice this month</b><span>{learning.join(", ")}</span></div></div>}
      </div>
    </>
  );
}

/* Something done that isn't in the ideal week, like a second lesson. */
const EXTRAS = [["r", ["Lesson", "Training ride", "Ride", "Trail ride", "Driving", "Jumping"]], ["g", ["Poles", "Lunging", "Liberty", "Desensitizing", "Trailer loading"]],
  ["b", ["Bemer", "Red light", "PEMF", "Massage or stretch", "Chiro"]], ["o", ["Bath", "Deep groom", "Turnout"]]];
function AddExtra({ horse, day, today, onPick, onClose }) {
  const [text, setText] = useState("");
  return (
    <div className="td-editor-bg" role="dialog" aria-label={`Add something extra for ${horse}`} onClick={(e) => e.target === e.currentTarget && onClose()}>
      <div className="td-editor hw-editor hw-rider">
        <h3>What else did {horse} do {day === today ? "today" : "on " + new Date(day + "T12:00").toLocaleDateString("en-US", { weekday: "long" })}?</h3>
        {EXTRAS.map(([k, xs]) => <div key={k} className="hw-opts">{xs.map((x) => <button key={x} className="hw-kind" data-k={k} onClick={() => onPick(x, k === "r")}>{x}</button>)}</div>)}
        <div className="td-form-row">
          <input value={text} maxLength={60} onChange={(e) => setText(e.target.value)} placeholder="Something else" aria-label="Something else" />
          <button className="td-primary" disabled={!text.trim()} onClick={() => onPick(text.trim(), /\b(ride|rode|riding|lesson)\b/i.test(text))}>Add</button>
        </div>
        <button className="td-link" onClick={onClose}>Cancel</button>
      </div>
    </div>
  );
}

/* ------------------------------------------------------------------ by type */
function ByType({ data, kind, setKind, open }) {
  const rows = data.horses.map((h) => {
    const goals = h.goals.filter((g) => g.kind === kind);
    const seen = kind === "b" ? h.body : kind === "o" ? h.other : [];
    const n = goals.reduce((a, g) => a + left(g), 0);
    const hold = h.status === "rest" || h.status === "ask" || (h.status === "walk" && kind === "r");
    const text = hold && (kind === "r" || kind === "g") ? STATUS_LINE[h.status]
      : [n > 0 && "Left: " + goals.filter(left).map((g) => g.label.replace(/ ride$/, "") + (left(g) > 1 ? ` ×${left(g)}` : "")).join(", "),
         seen.map((x) => `${dow(x.day, data.date)}: ${x.what}`).join("; ")].filter(Boolean).join(" · ") || (goals.some((g) => g.target > 0) ? "All done" : "Nothing yet this week");
    return { h, goals, text, hold: hold && (kind === "r" || kind === "g"), rank: kind === "r" || kind === "g" ? n : n || (seen.length ? 0 : 1) };
  }).sort((a, b) => (a.hold - b.hold) || (b.rank - a.rank));
  return (
    <>
      <div className="hw-types">{KINDS.map(([k, l]) => <button key={k} data-k={k} data-on={kind === k ? "1" : "0"} aria-pressed={kind === k} onClick={() => setKind(k)}>{l}</button>)}</div>
      <div className="hw-trows">{rows.map(({ h, goals, text, hold }) => (
        <button key={h.name} className="hw-trow" onClick={() => open(h.name)}>
          <span><Name name={h.name} /><span className="hw-sub" data-hold={hold ? "1" : "0"}>{text}</span></span>
          {!hold && <span className="hw-dots" aria-hidden="true">{goals.flatMap((g) => Array.from({ length: g.target }, (_, i) => i < g.done.length)).sort((x, y) => y - x).map((on, i) => <i key={i} data-k={kind} data-on={on ? "1" : "0"} />)}</span>}
        </button>
      ))}</div>
    </>
  );
}

/* ------------------------------------------------------------------ month */
function Month({ data, act }) {
  if (!data.month.length) return <p className="td-empty">No focus areas yet.</p>;
  return <div className="hw-months">{data.month.map((m) => (
    <div key={m.id} className="hw-month">
      <div className="td-head"><h3>{m.horse ? `${m.horse}: ${m.title.toLowerCase()}` : m.title}</h3>{!m.horse && <span className="td-count">{m.horses.filter((h) => h.done).length} of {m.horses.length}</span>}</div>
      {m.note && <p>{m.note}</p>}
      <div className="hw-opts">
        {m.horse
          ? STAGES.map((s, i) => <button key={s} data-on={m.stage === i ? "1" : "0"} aria-pressed={m.stage === i} onClick={() => act("month", { id: m.id, stage: i })}>{s}</button>)
          : m.horses.map((h) => <button key={h.name} data-on={h.done ? "1" : "0"} aria-pressed={h.done} title={h.who || undefined} onClick={() => act("month", { id: m.id, horse: h.name, on: !h.done })}>{h.done ? "✓ " : ""}{h.name}</button>)}
      </div>
    </div>
  ))}</div>;
}

/* ------------------------------------------------------------------ editor (PIN) */
function Editor({ data, setData, start, onClose }) {
  const [pin, setPin] = useState(() => { try { return sessionStorage.getItem(PIN_KEY) || ""; } catch { return ""; } });
  const [ok, setOk] = useState(false);
  const [err, setErr] = useState("");
  const [saved, setSaved] = useState("");
  const [name, setName] = useState(start);
  const h = data.horses.find((x) => x.name === name);
  const [note, setNote] = useState(h.note || "");
  const [goal, setGoal] = useState({ label: "", kind: "r" });
  const [month, setMonth] = useState({ title: "", horse: "" });
  const [pick, setPick] = useState({ text: "", horse: "" });

  const unlock = useCallback(async (p) => {
    setErr("");
    try {
      const r = await fetch(API + "/api/today/pin", { method: "POST", headers: { "X-Pin": p } });
      if (!r.ok) throw new Error(r.status === 401 ? "Wrong PIN." : "Can't open editing right now.");
      setOk(true);
      try { sessionStorage.setItem(PIN_KEY, p); } catch { /* */ }
    } catch (e) { setErr(e.message); }
  }, []);
  useEffect(() => { if (pin) unlock(pin); }, []);  // eslint-disable-line react-hooks/exhaustive-deps

  const call = async (path, method, body, msg) => {
    setErr(""); setSaved("");
    try {
      const r = await fetch(API + "/api/horse-week/" + path, { method, headers: { "Content-Type": "application/json", "X-Pin": pin }, body: body ? JSON.stringify(body) : undefined });
      if (!r.ok) throw new Error();
      setData(await r.json());
      setSaved(msg);
      return true;
    } catch { setErr("Didn't save. Try again."); return false; }
  };
  const choose = (n) => { setName(n); setNote(data.horses.find((x) => x.name === n).note || ""); setSaved(""); };
  const target = (g, d) => call(`goals/${g.id}`, "PUT", { horse: h.name, label: g.label, kind: g.kind, target: g.target + d }, `Saved: ${h.name}, ${g.label} ${g.target + d ? `${g.target + d}× a week` : "optional"}.`);
  const horses = data.horses.map((x) => x.name);

  return (
    <div className="td-editor-bg" role="dialog" aria-label="Edit horses and goals">
      <div className="td-editor hw-editor">
        <div className="td-ed-head"><h3>Edit horses and goals</h3><button className="td-link" onClick={onClose}>Done</button></div>
        {!ok ? (
          <div className="td-form-row">
            <input type="password" inputMode="numeric" value={pin} onChange={(e) => setPin(e.target.value)} placeholder="PIN" aria-label="PIN" onKeyDown={(e) => e.key === "Enter" && unlock(pin)} />
            <button className="td-primary" onClick={() => unlock(pin)}>Open</button>
          </div>
        ) : (
          <>
            <p className="hw-saved" role="status">{saved || "Changes save as you tap, on every screen."}</p>
            <div className="hw-opts">{data.horses.map((x) => <button key={x.name} data-on={x.name === name ? "1" : "0"} aria-pressed={x.name === name} onClick={() => choose(x.name)}>{x.name}</button>)}</div>
            <section className="td-ed-sec">
              <h4>{h.name} right now</h4>
              <div className="hw-status">{STATUS.map(([k, l]) => <button key={k} data-on={h.status === k ? "1" : "0"} aria-pressed={h.status === k} onClick={() => call(`horses/${h.name}`, "PUT", { status: k, note }, `Saved: ${h.name}, ${l.toLowerCase()}.`)}>{l}</button>)}</div>
              <div className="td-form-row">
                <input value={note} onChange={(e) => setNote(e.target.value)} placeholder="Note staff will see (optional)" aria-label={`Note for ${h.name}`} />
                <button className="td-primary" disabled={note.trim() === (h.note || "")} onClick={() => call(`horses/${h.name}`, "PUT", { status: h.status, note }, `Saved: ${h.name}'s note.`)}>Save note</button>
              </div>
            </section>
            <section className="td-ed-sec">
              <h4>{h.name}'s ideal week</h4>
              {h.goals.map((g) => (
                <div key={g.id} className="hw-egoal">
                  <b className="hw-kind" data-k={g.kind}>{g.label}</b>
                  <span>
                    <button aria-label={`One fewer ${g.label}`} disabled={g.target <= 0} onClick={() => target(g, -1)}>−</button>
                    <em>{g.target ? `${g.target}×` : "Optional"}</em>
                    <button aria-label={`One more ${g.label}`} disabled={g.target >= 7} onClick={() => target(g, 1)}>+</button>
                    <button className="td-link" onClick={() => call(`goals/${g.id}/off`, "POST", null, `Took ${g.label} off ${h.name}'s week.`)}>Take off</button>
                  </span>
                </div>
              ))}
              <div className="td-form-row">
                <select value={goal.kind} onChange={(e) => setGoal({ ...goal, kind: e.target.value })} aria-label="Type">{KINDS.map(([k]) => <option key={k} value={k}>{KIND_ONE[k]}</option>)}</select>
                <input value={goal.label} onChange={(e) => setGoal({ ...goal, label: e.target.value })} placeholder="Add a goal, like Body work" aria-label="New weekly goal" />
                <button className="td-primary" disabled={!goal.label.trim()} onClick={async () => { if (await call("goals", "POST", { horse: h.name, ...goal, target: 1 }, `Added ${goal.label} for ${h.name}.`)) setGoal({ ...goal, label: "" }); }}>Add</button>
              </div>
            </section>
            <section className="td-ed-sec">
              <h4>Focus areas</h4>
              {data.month.map((m) => <div key={m.id} className="hw-egoal"><b>{m.title}</b><span><em>{m.horse || (m.picked.length ? `${m.picked.length} horses` : "Every horse")}</em><button className="td-link" onClick={() => call(`month-goals/${m.id}/off`, "POST", null, `Took ${m.title} off.`)}>Take off</button></span></div>)}
              <div className="td-form-row">
                <select value={month.horse} onChange={(e) => setMonth({ ...month, horse: e.target.value })} aria-label="Who it's for"><option value="">Every horse</option>{horses.map((x) => <option key={x}>{x}</option>)}</select>
                <input value={month.title} onChange={(e) => setMonth({ ...month, title: e.target.value })} placeholder="Add a focus area, like Trailer loading" aria-label="New focus area" />
                <button className="td-primary" disabled={!month.title.trim()} onClick={async () => { if (await call("month-goals", "POST", { title: month.title, horse: month.horse || null }, `Added ${month.title}.`)) setMonth({ title: "", horse: "" }); }}>Add</button>
              </div>
            </section>
            <section className="td-ed-sec">
              <h4>Your picks</h4>
              <p className="td-hint">These go at the top of everyone's plan until someone does them.</p>
              {data.picks.map((p) => <div key={p.id} className="hw-egoal"><b>{p.horse ? `${p.horse}: ` : ""}{p.text}</b><span><button className="td-link" onClick={() => call(`picks/${p.id}/off`, "POST", null, "Took it off.")}>Take off</button></span></div>)}
              <div className="td-form-row">
                <select value={pick.horse} onChange={(e) => setPick({ ...pick, horse: e.target.value })} aria-label="Horse"><option value="">No horse</option>{horses.map((x) => <option key={x}>{x}</option>)}</select>
                <input value={pick.text} onChange={(e) => setPick({ ...pick, text: e.target.value })} placeholder="Something to do next" aria-label="New pick" />
                <button className="td-primary" disabled={!pick.text.trim()} onClick={async () => { if (await call("picks", "POST", { text: pick.text, horse: pick.horse || null }, "Added to the top of the plan.")) setPick({ text: "", horse: "" }); }}>Add</button>
              </div>
            </section>
          </>
        )}
        {err && <p className="td-err">{err}</p>}
      </div>
    </div>
  );
}
