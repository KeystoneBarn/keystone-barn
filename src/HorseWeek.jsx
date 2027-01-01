/*
  "The horses' week", on its own tab (#week). It was on the Barn Board until
  2026-12-26, where it pushed the notes off the screen. Keep it short: small
  type, one row per thing, and side by side wherever the screen is wide enough.

  Four views in one box so it never fills the screen:
    By horse  tap a horse: this week's goals in one small box, then a button each for
              Ride, Groundwork, Body work and Health note (Meghann, 2027-01-01). Opens first.
    Ideas for today  the next few things worth doing, each with a reason; finish one
              and the next takes its place (horsePlan.js)
    By type   tap Rides / Ground / Body / Other: every horse, most left first
    Focus areas  every-horse-once goals, and one horse learning one thing

  Everything is logged through one pop-up (LogSession.jsx): day, minutes, area, who
  did it, a note. Tap a done goal to correct it or take it off.

  Usual days (Hugo's training ride, Sundays) show as planned until done. Tap one
  to mark it done, move it or skip it, for that week only. Meghann sets them under "Edit".

  Ticks save on the site (backend/horse_week.py) and go into the Training Log a
  few minutes later (backend/training_log.py); entries made there count too. Meghann's "Edit" (site PIN) sets each horse to Fine to ride, Check
  with me, Walk only or Resting, and changes goals, month goals and picks.
*/
import { useCallback, useEffect, useMemo, useState } from "react";
import { createPortal } from "react-dom";
import { HORSE_COLOR } from "./data";
import { WhoPopup } from "./TodayBox";
import { atLimit, bodyLeft, buildPlan, doneToday, easyDay, left, planned, plannedOn, ridesDone, swap, tally, why } from "./horsePlan";
import { Person } from "./Person";
import { FileList } from "./Attach";
import LogSession, { guessKind } from "./LogSession";
import Observation, { MARES } from "./Observation";
import "./horseWeek.css";

const API = (typeof import.meta !== "undefined" && import.meta.env && import.meta.env.DEV)
  ? "http://localhost:8000"
  : "";
const POLL_MS = 30_000;
const PIN_KEY = "kb-today-pin";
const PLAN_KEY = "kb-horse-plan";
const KINDS = [["r", "Rides"], ["g", "Ground"], ["b", "Body"], ["o", "Other"]];
// The buttons on a horse's page, and what each one offers. A horse's own goals are added to these.
const MENU = { r: "Ride", g: "Groundwork", b: "Body work", o: "Health note" };
const CHOICES = {
  r: ["Training ride", "Lesson", "Practice ride", "Fun ride"],
  g: ["Poles", "Lunging", "Pessoa", "Liberty", "Desensitizing", "Trailer loading", "Ground manners"],
  b: ["Bemer", "Targeted red light", "Massage or stretch", "PEMF", "Squishy pads", "Chiro"],
};
const DRIVERS = ["Avelin", "Stendahl", "Hugo", "Mickey"];      // only these are offered Driving; more may be added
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
  const [tab, setTab] = useState("horse");
  const [picked, setPicked] = useState(null);
  const [kind, setKind] = useState("r");
  const [asking, setAsking] = useState(null);
  const [logging, setLogging] = useState(null);
  const [adding, setAdding] = useState(null);
  const [noting, setNoting] = useState(null);
  const [editing, setEditing] = useState(false);
  const [planning, setPlanning] = useState(null);  // a planned day tapped: {horse, what, kind, u}
  const [seeing, setSeeing] = useState(null);      // {horse, heat?} an observation is being written for
  const [said, setSaid] = useState("");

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
  // Saving needs a name; ask once, then carry on with the same tap. Undo doesn't.
  const act = (path, body) => {
    const name = getName();             // the Today box may have set or cleared it
    if (body.on === false) return send(path, { ...body, who: name || null });
    if (!name) return setAsking({ path, body });
    send(path, { ...body, who: name });
  };
  // s: {horse, what, kind, day?, goal?} for something new; with tick or extra (its id) and edit, one already there.
  const log = (s) => (s.edit || getName() ? setLogging(s) : setAsking({ log: s }));
  const menu = (horse, kind) => (getName() ? setAdding({ horse, kind }) : setAsking({ add: { horse, kind } }));
  const observe = (horse, what) => { const see = { horse, heat: what === "heat", med: what === "med" }; setSaid(""); if (getName()) setSeeing(see); else setAsking({ see }); };
  const saveLog = (body) => {
    const s = logging;
    setLogging(null);
    if (s.edit) return send("note", { tick: s.tick, extra: s.extra, ...body });
    send(s.goal ? "tick" : "extra", { ...(s.goal ? { id: s.goal } : { horse: s.horse, what: s.what }), who: getName(), ...body });
  };
  const removeLog = () => {
    const s = logging;
    setLogging(null);
    send(s.tick ? "tick" : "extra", s.tick ? { id: s.goal, tick: s.tick, on: false } : { id: s.extra, on: false });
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
        {[["horse", "By horse"], ["plan", "Ideas for today"], ["type", "By type"], ["month", "Focus areas"]].map(([k, l]) => (
          <button key={k} data-on={tab === k ? "1" : "0"} aria-pressed={tab === k} onClick={() => setTab(k)}>{l}</button>
        ))}
      </div>
      {tab === "plan" && <Plan data={data} act={act} log={log} open={open} addExtra={setAdding} plan={setPlanning} />}
      {tab === "horse" && <ByHorse data={data} h={sel} pick={setPicked} log={log} act={act} plan={setPlanning} menu={menu} addNote={setNoting} said={said} />}
      {tab === "type" && <ByType data={data} kind={kind} setKind={setKind} open={open} />}
      {tab === "month" && <Month data={data} act={act} />}
      {data.autolog && (tab === "horse" || tab === "month") && <p className="hw-more">Ticks go into the Training Log by themselves after about 10 minutes, so there's time to undo.</p>}
      {!data.log_live && <p className="hw-quiet">Can't read the Training Log right now, so only rides ticked here are counted.</p>}
      {asking && (
        <WhoPopup onCancel={() => setAsking(null)}
          onPick={(n) => { saveName(n); const a = asking; setAsking(null); if (a.log) setLogging(a.log); else if (a.see) setSeeing(a.see); else if (a.add) setAdding(a.add); else send(a.path, { ...a.body, who: n }); }} />
      )}
      {adding && createPortal(adding.kind
        ? <Menu kind={adding.kind} h={data.horses.find((h) => h.name === adding.horse)} me={getName()} onClose={() => setAdding(null)}
            rename={() => { const a = adding; setAdding(null); setAsking({ add: a }); }}
            log={(s) => { setAdding(null); log(s); }} observe={(what) => { const a = adding; setAdding(null); observe(a.horse, what); }} />
        : <AddExtra {...adding} onClose={() => setAdding(null)}
            onPick={(what, kind) => { const a = adding; setAdding(null); log({ horse: a.horse, what, kind }); }} />, document.body)}
      {logging && createPortal(<LogSession key={logging.tick || logging.extra || "new"} s={logging} days={daysSoFar(data)} today={data.date} me={getName()} riders={data.riders} choices={data.choices}
        onSave={saveLog} onRemove={removeLog} onClose={() => setLogging(null)} />, document.body)}
      {seeing && createPortal(<Observation {...seeing} me={getName()} onClose={() => setSeeing(null)} onSaved={(m) => { setSeeing(null); setSaid(m); }} />, document.body)}
      {planning && createPortal(<PlannedDay {...planning} data={data} onClose={() => setPlanning(null)}
        did={() => { const p = planning; setPlanning(null); log(fromPlan(p, data.date)); }}
        change={(x) => { const p = planning; setPlanning(null); act("usual", { id: p.u.id, ...x }); }} />, document.body)}
      {noting && createPortal(<NotePick {...noting} pick={(s) => { setNoting(null); log(s); }} onClose={() => setNoting(null)} />, document.body)}
      {err && <p className="td-err">{err}</p>}
      {data.editing && <div className="td-foot"><span /><button className="td-link" onClick={() => setEditing(true)}>Edit horses and goals</button></div>}
      {editing && createPortal(<Editor data={data} setData={setData} start={sel.name} onClose={() => { setEditing(false); load(); }} />, document.body)}
    </div>
  );
}

/* ------------------------------------------------------------------ notes */
/* Several days ticked: read every note, or tap a day to write one. */
function NotePick({ title, many, pick, onClose }) {
  return (
    <div className="td-editor-bg" role="dialog" aria-label={`Notes for ${title}`} onClick={(e) => e.target === e.currentTarget && onClose()}>
      <div className="td-editor hw-rider">
        <h3>{title}</h3>
        {many.map((t) => <button key={t.tick || "x" + t.extra} className="hw-notepick" onClick={() => pick(t)}>
          <Person name={t.who} plain /><b>{t.label}</b><span>{t.note || (t.files?.length ? "" : "Add a note")}{t.files?.length ? ` 📎 ${t.files.length}` : ""}</span></button>)}
        <button className="td-link" onClick={onClose}>Close</button>
      </div>
    </div>
  );
}
/* A done thing, ready for the pop-up to change it. Undefined for one that's only in the Training Log. */
const change = (d, horse, what, kind, goal) => (d.tick || d.id) && { edit: true, horse, what, kind, day: d.day, mins: d.mins, spec: d.spec, note: d.note, files: d.files, ...(d.tick ? { tick: d.tick, goal } : { extra: d.id }) };
const daysSoFar = (data) => {
  const days = [];
  for (const d = new Date(data.start + "T12:00"); days.at(-1) !== data.date && days.length < 7; d.setDate(d.getDate() + 1)) {
    days.push(`${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`);
  }
  return days;
};

/* ------------------------------------------------------------------ usual days */
const DAYS = ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"];
const long = (iso) => DAYS[new Date(iso + "T12:00").getDay()];
/* A planned ride, ready for the pop-up that logs it. */
const fromPlan = ({ horse, what, kind, u }, today) => ({ horse, what, kind, goal: u.goal, day: u.day < today ? u.day : today, usual: u.rider });
function PlannedDay({ horse, what, u, data, did, change, onClose }) {
  const all = Array.from({ length: 7 }, (_, i) => { const d = new Date(data.start + "T12:00Z"); d.setUTCDate(d.getUTCDate() + i); return d.toISOString().slice(0, 10); });
  const others = all.filter((d) => d >= data.date && d !== u.day);
  return (
    <div className="td-editor-bg" role="dialog" aria-modal="true" aria-label={`${horse}: ${what}, planned ${long(u.day)}`} onClick={(e) => e.target === e.currentTarget && onClose()}>
      <div className="td-editor hw-rider hw-log">
        <div className="hw-loghead"><h3>{horse}: {what}</h3><button className="hw-x" aria-label="Close" onClick={onClose}>✕</button></div>
        <p className="hw-ask">Planned for {u.day === data.date ? "today" : long(u.day)}{u.rider ? ` with ${u.rider}` : ""}{u.day !== u.usual ? `, moved from ${long(u.usual)}` : ""}.</p>
        <button className="td-primary hw-planned-did" onClick={did}>It's done</button>
        {others.length > 0 && <>
          <p className="hw-ask"><b>Move it, this week only</b></p>
          <div className="hw-opts">{others.map((d) => <button key={d} onClick={() => change(d === u.usual ? {} : { day: d })}>{d === data.date ? "Today" : long(d)}</button>)}</div>
        </>}
        <div className="hw-opts"><button onClick={() => change({ skip: true })}>Skip it this week</button></div>
      </div>
    </div>
  );
}

/* ------------------------------------------------------------------ plan */
function Plan({ data, act, log, open, addExtra, plan: move }) {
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
  const booked = data.horses.flatMap((h) => plannedOn(h, data.date).map((u) => { const g = h.goals.find((x) => x.id === u.goal); return { horse: h.name, what: split(g.label)[0], kind: g.kind, u }; }));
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
        {booked.map((p) => (
          <div key={"u" + p.u.id} className="hw-card" data-done="0">
            <div className="hw-card-top">
              <div className="hw-what"><button className="hw-plain" onClick={() => open(p.horse)}><Name name={p.horse} /></button><h4 className="hw-kind" data-k={p.kind}>{p.what}</h4></div>
              <button className="hw-swap" aria-label={`Move or skip ${p.horse}: ${p.what}`} onClick={() => move(p)}>Move</button>
              <button className="hw-did" aria-label={`Did it, ${p.horse}: ${p.what}`} onClick={() => log(fromPlan(p, data.date))}>Did it</button>
            </div>
            <p>Planned today{p.u.rider ? ` with ${p.u.rider}` : ""}.{horse(p.horse).note ? ` ${horse(p.horse).note}` : ""}</p>
          </div>
        ))}
        {cards.map(({ h, g }, i) => {
          const work = g.kind === "r" || g.kind === "g", extra = work ? todo(h.name) : [];
          return (
            <div key={h.name} className="hw-card" data-done="0">
              <div className="hw-card-top">
                <div className="hw-what"><button className="hw-plain" onClick={() => open(h.name)}><Name name={h.name} /></button><h4 className="hw-kind" data-k={g.kind}>{g.label}</h4></div>
                <button className="hw-swap" aria-label={`Swap ${h.name}: ${g.label}`} onClick={() => keep(swap(data, st.n, plan, i, fresh ? st.skipped : []))}>Swap</button>
                <button className="hw-did" aria-label={`Did it, ${h.name}: ${g.label}`} onClick={() => log({ horse: h.name, what: split(g.label)[0], kind: g.kind, goal: g.id })}>Did it</button>
              </div>
              <p>
                {why(h, g, data.date)}{h.note ? ` ${h.note}` : ""}
                {h.status === "ok" && extra.length > 0 && <> Could add: {extra.join(", ")}.</>}
                {work && bodyLeft(h).length > 0 && <> <span className="hw-bodyleft">Body work left:</span> {bodyLeft(h).join(", ")}.</>}
              </p>
              {!work && <button className="td-link hw-instead" onClick={() => addExtra({ horse: h.name })}>Did a bath or something else instead</button>}
            </div>
          );
        })}
      </div>
      {cards.length + booked.length === 0 && <p className="td-empty">That's everything for today. Nice work.</p>}
      {did.length > 0 && (
        <div className="hw-extras hw-didlist">
          <b>Done today</b>
          {did.map((d, i) => (
            <div key={i}>
              <span>✓ <b>{d.horse}</b>: <span className="hw-kind" data-k={d.kind}>{d.label}</span>{d.detail && `, ${d.detail}`}{d.who && <> <Person name={d.who} /></>}</span>
              {change(d) && <button className="td-link" aria-label={`Change ${d.horse}: ${d.label}`} onClick={() => log(change(d, d.horse, split(d.label)[0], d.kind, d.goal))}>Change</button>}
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
/* This week's goals at a glance. Tap a done one to read or change it, an open one to log it. */
function GoalBox({ h, data, log, act, plan, addNote }) {
  const [locked, setLocked] = useState("");
  const today = data.date;
  const item = (g) => {
    const what = split(g.label)[0], title = `${h.name}: ${what}`, usual = (h.usual || []).filter((u) => u.goal === g.id && !u.done);
    const ticks = g.done.filter((d) => change(d)), next = !g.done.length && usual.find((u) => !u.skipped), skip = !g.done.length && !next && usual[0];
    const days = [...new Set(g.done.map((d) => dow(d.day, today)))].join(", ");
    const more = g.done.length ? `${g.target > 1 || g.done.length > 1 ? `${g.done.length}${g.target ? ` of ${g.target}` : ""}, ` : ""}${days}`
      : next ? `${next.day < today ? "was planned" : "planned"} ${dow(next.day, today).replace("Today", "today")}` : skip ? "skipped, put back" : g.target > 1 ? `0 of ${g.target}` : "";
    const tap = () => {
      setLocked("");
      if (ticks.length === 1 && g.done.length === 1) log(change(ticks[0], h.name, what, g.kind, g.id));
      else if (ticks.length) addNote({ title, many: ticks.map((t) => ({ ...change(t, h.name, what, g.kind, g.id), who: t.who, label: dow(t.day, today) })) });
      else if (g.done.length) setLocked(g.id);
      else if (next) plan({ horse: h.name, what, kind: g.kind, u: next });
      else if (skip) act("usual", { id: skip.id });
      else log({ horse: h.name, what, kind: g.kind, goal: g.id });
    };
    return (
      <button key={g.id} className="hw-gitem" data-k={g.kind} data-done={g.done.length && !left(g) ? "1" : "0"} onClick={tap}
        aria-label={`${what}: ${more || "not yet"}. Tap to ${g.done.length ? "read or change it" : next ? "mark it done, move it or skip it" : skip ? "put it back" : "log it"}`}>
        {g.done.length > 0 && !left(g) && "✓ "}<b>{what.replace(/^Targeted r/, "R").replace(/ (ride|or stretch)$/, "")}</b>{more && <span>{more}</span>}
        {g.done.some((d) => d.note || d.files?.length) && <span aria-hidden="true">✎</span>}{g.done.length > 0 && [...new Set(g.done.map((d) => d.who))].filter(Boolean).map((n) => <Person key={n} name={n} plain />)}
      </button>
    );
  };
  const rows = KINDS.map(([k, l]) => [k, l, h.goals.filter((g) => g.kind === k && (g.target || g.done.length) && (h.status !== "rest" || k === "b" || k === "o" || g.done.length))]).filter((x) => x[2].length);
  if (!rows.length) return null;
  return (
    <div className="hw-gbox" role="group" aria-label={`${h.name}'s goals this week`}>
      {rows.map(([k, l, gs]) => (
        <div key={k}><b className="hw-kind" data-k={k}>{l}<small>{tally(h, k).join(" of ")}</small></b><div>{gs.map(item)}</div></div>
      ))}
      {locked && <p className="hw-lockmsg" role="status">This one was written straight into the Training Log, not ticked here. Meghann can change it there.</p>}
    </div>
  );
}

/* One kind of work for one horse. What's picked counts toward the week's goal if there's room, otherwise it's an extra. */
function Menu({ kind, h, me, log, observe, rename, onClose }) {
  const own = h.goals.filter((g) => g.kind === kind).map((g) => split(g.label)[0]);
  const xs = [...new Set([...(CHOICES[kind] || []), ...own])].filter((x) => !/^driv/i.test(x));
  if (kind === "r" && DRIVERS.includes(h.name)) xs.push("Driving");
  const pick = (what) => {
    const g = h.goals.find((x) => split(x.label)[0].toLowerCase() === what.toLowerCase() && x.done.length < Math.max(1, x.target));
    log({ horse: h.name, what, kind, goal: g?.id, usual: g && planned(h).find((u) => u.goal === g.id)?.rider });
  };
  return (
    <div className="td-editor-bg" role="dialog" aria-modal="true" aria-label={`${h.name}: ${MENU[kind]}`} onClick={(e) => e.target === e.currentTarget && onClose()}>
      <div className="td-editor hw-rider hw-log">
        <div className="hw-loghead"><h3>{h.name}: {MENU[kind].toLowerCase()}</h3><button className="hw-x" aria-label="Close" onClick={onClose}>✕</button></div>
        {(kind === "r" || kind === "g") && h.status !== "ok" && <p className="hw-flag">{statusNote(h)}</p>}
        {kind === "r" && atLimit(h) && <p className="hw-flag">{h.max_rides} rides a week at most, and that's reached.</p>}
        <div className="hw-opts">
          {kind === "o"
            ? [["", "Observation"], ["med", "Medicine given"], ...(MARES.includes(h.name) ? [["heat", "In heat"]] : [])].map(([k, l]) => <button key={l} className="hw-kind" data-k="n" onClick={() => observe(k)}>{l}</button>)
            : xs.map((x) => <button key={x} className="hw-kind" data-k={kind} onClick={() => pick(x)}>{x}</button>)}
        </div>
        <p className="ob-from">Logged by <Person name={me} plain /> {me} <button className="td-link" onClick={rename}>Not you?</button></p>
      </div>
    </div>
  );
}

function ByHorse({ data, h, pick, log, act, plan, menu, addNote, said }) {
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
        {h.status === "ok" && easyDay(h, data.date) && <p className="hw-easy"><b>Easy day</b>, between two rides. Poles, a walk or body work are fine.</p>}
        {h.status === "ok" && !!h.max_rides && <p className="hw-easy"><b>{h.max_rides} rides a week at most.</b> {ridesDone(h)} done{planned(h).length ? `, ${planned(h).length} planned` : ""}{atLimit(h) ? ", so no more rides this week" : ""}.</p>}
        <GoalBox h={h} data={data} log={log} act={act} plan={plan} addNote={addNote} />
        <div className="hw-big">
          {Object.entries(MENU).map(([k, l]) => <button key={k} data-k={k} onClick={() => menu(h.name, k)}>{l}</button>)}
          <button className="hw-add" onClick={() => menu(h.name)}>+ Something extra</button>
        </div>
        {said && <p className="hw-said" role="status">{said}</p>}
        {h.extras.length > 0 && (
          <div className="hw-extras">
            <b>Extras this week</b>
            {h.extras.map((x, i) => (
              <div key={x.id || "log" + i}>
                <span><b className="hw-kind" data-k={x.kind}>{x.what}</b> {dow(x.day, data.date)}{x.detail && `, ${x.detail}`} <Person name={x.who} /></span>
                {x.id && <button className="td-link" aria-label={`Change ${x.what}, ${dow(x.day, data.date)}`} onClick={() => log(change(x, h.name, x.what, x.kind))}>Change</button>}
                {x.note && <q>{x.note}</q>}
                <FileList files={x.files} />
              </div>
            ))}
          </div>
        )}
        {h.body.length > 0 && <div className="hw-row"><div><b className="hw-kind" data-k="b">Other body work</b><span>{things(h.body)}</span></div></div>}
        {h.other.length > 0 && <div className="hw-row"><div><b>Other</b><span>{things(h.other)}</span></div></div>}
        {learning.length > 0 && h.status !== "rest" && <div className="hw-row"><div><b>Still to practice this month</b><span>{learning.join(", ")}</span></div></div>}
      </div>
    </>
  );
}

/* Anything the four buttons don't cover. */
const EXTRAS = [["r", ["Trail ride", "Jumping"]], ["o", ["Bath", "Deep groom", "Clip", "Turnout"]]];
function AddExtra({ horse, onPick, onClose }) {
  const [text, setText] = useState("");
  return (
    <div className="td-editor-bg" role="dialog" aria-label={`Add something extra for ${horse}`} onClick={(e) => e.target === e.currentTarget && onClose()}>
      <div className="td-editor hw-editor hw-rider">
        <h3>What else did {horse} do?</h3>
        {EXTRAS.map(([k, xs]) => <div key={k} className="hw-opts">{xs.map((x) => <button key={x} className="hw-kind" data-k={k} onClick={() => onPick(x, k)}>{x}</button>)}</div>)}
        <div className="td-form-row">
          <input value={text} maxLength={60} onChange={(e) => setText(e.target.value)} placeholder="Something else" aria-label="Something else" />
          <button className="td-primary" disabled={!text.trim()} onClick={() => onPick(text.trim(), guessKind(text))}>Next</button>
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
  const [usual, setUsual] = useState({ goal: "", dow: "0", rider: "" });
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
  const choose = (n) => { setName(n); setUsual({ goal: "", dow: "0", rider: "" }); setNote(data.horses.find((x) => x.name === n).note || ""); setSaved(""); };
  const target = (g, d) => call(`goals/${g.id}`, "PUT", { horse: h.name, label: g.label, kind: g.kind, target: g.target + d }, `Saved: ${h.name}, ${g.label} ${g.target + d ? `${g.target + d}× a week` : "optional"}.`);
  const limit = (n) => call(`horses/${h.name}`, "PUT", { status: h.status, note: h.note, max_rides: n }, `Saved: ${h.name}, ${n ? `${n} rides a week at most` : "no ride limit"}.`);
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
              <h4>{h.name}'s usual days</h4>
              {(h.usual || []).map((u) => { const g = h.goals.find((x) => x.id === u.goal); return (
                <div key={u.id} className="hw-egoal"><b className="hw-kind" data-k={g.kind}>{DAYS[u.dow]}: {g.label}{u.rider ? ` with ${u.rider}` : ""}</b><span><button className="td-link" onClick={() => call(`usual-days/${u.id}/off`, "POST", null, `Took ${h.name}'s ${DAYS[u.dow]} ${g.label.toLowerCase()} off.`)}>Take off</button></span></div>); })}
              <div className="td-form-row">
                <select value={usual.goal} onChange={(e) => setUsual({ ...usual, goal: e.target.value })} aria-label="What"><option value="">What?</option>{h.goals.filter((g) => "rg".includes(g.kind)).map((g) => <option key={g.id} value={g.id}>{g.label}</option>)}</select>
                <select value={usual.dow} onChange={(e) => setUsual({ ...usual, dow: e.target.value })} aria-label="Day">{DAYS.map((d, i) => <option key={d} value={i}>{d}</option>)}</select>
                <select value={usual.rider} onChange={(e) => setUsual({ ...usual, rider: e.target.value })} aria-label="Who rides"><option value="">Anyone</option>{data.riders.map((r) => <option key={r}>{r}</option>)}</select>
                <button className="td-primary" disabled={!usual.goal} onClick={async () => { if (await call("usual-days", "POST", { goal: +usual.goal, dow: +usual.dow, rider: usual.rider || null }, `Added a usual ${DAYS[usual.dow]} for ${h.name}.`)) setUsual({ goal: "", dow: "0", rider: "" }); }}>Add</button>
              </div>
              <div className="hw-egoal">
                <b>Most rides a week</b>
                <span>
                  <button aria-label="One fewer" disabled={!h.max_rides} onClick={() => limit(h.max_rides - 1)}>−</button>
                  <em>{h.max_rides || "No limit"}</em>
                  <button aria-label="One more" disabled={h.max_rides >= 7} onClick={() => limit((h.max_rides || 0) + 1)}>+</button>
                </span>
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
