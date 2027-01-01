/*
  "I'm done with my notes" on a visit page (Meghann, 2027-01-01). One list of the
  visit's notes, sorted by horse. Each says where it will go, and nothing is filed until
  Meghann taps File. Saved by backend/visit_filing.py.

  A note with no clear match has nothing picked and is never filed by itself; doses and
  to-dos are never suggested. Changes are kept on this device until they're filed.
*/
import { useEffect, useState } from "react";
import { createPortal } from "react-dom";
import { HORSE_COLOR } from "./data";
import "./visitSort.css";

const PIN_KEY = "kb-today-pin";
const KINDS = [["add", "Update an open record"], ["new", "New observation"], ["med", "Start a medicine"], ["todo", "To-do for me"], ["skip", "Leave it on the visit"]];
const DEX = [[4, 3], [3, 3], [2, 3], [1, 3]];       // Meghann's standard allergy course: tablets, days
const iso = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
const plus = (day, n) => { const d = new Date(day + "T12:00"); d.setDate(d.getDate() + n); return d; };
const nice = (d) => d.toLocaleDateString("en-US", { month: "short", day: "numeric" });
const getPin = () => { try { return sessionStorage.getItem(PIN_KEY) || ""; } catch { return ""; } };
const keepPin = (p) => { try { if (p) sessionStorage.setItem(PIN_KEY, p); else sessionStorage.removeItem(PIN_KEY); } catch { /* private mode */ } };
const isDex = (d, m) => /^dex\b/i.test(d.products.find((p) => p.id === m?.product)?.name || "");

/* What's still missing before a line can be filed, or "" when it's ready. */
function missing(l) {
  if (!l.kind) return "Pick where it goes";
  if (!l.text.trim()) return "Write something first";
  if (l.kind === "skip") return "";
  if (l.kind !== "todo" && !l.horse) return "Say which horse";
  if (l.kind === "add" && !l.task_id) return "Pick the record";
  if (l.kind === "med") {
    const m = l.med || {};
    if (!m.product || !m.unit || !m.when || !m.start) return "Fill in the medicine";
    if (!m.dex && !(Number(m.qty) > 0)) return "Say how much";
  }
  return "";
}

function MedForm({ d, l, set }) {
  const m = l.med || {}, put = (x) => set({ med: { ...m, ...x } });
  const tablets = d.units.find((u) => u.name === "tablets")?.id, am = d.times.find((t) => t.name === "AM")?.id;
  const sel = (label, key, opts) => (
    <label>{label}<select value={m[key] || ""} onChange={(e) => put({ [key]: e.target.value, ...(key === "product" ? { dex: false } : {}) })}>
      <option value="">Pick one</option>{opts.map((o) => <option key={o.id} value={o.id}>{o.name}</option>)}</select></label>
  );
  let at = 0;
  return (
    <div className="vs-med">
      {sel("Medicine", "product", d.products)}
      {isDex(d, m) && <button type="button" className="vs-chip" data-on={m.dex ? "1" : "0"} aria-pressed={!!m.dex} onClick={() => put(m.dex ? { dex: false } : { dex: true, unit: tablets, when: m.when || am })}>Standard allergy course, 12 days</button>}
      <label>First day<input type="date" value={m.start || ""} onChange={(e) => put({ start: e.target.value })} /></label>
      {sel("AM or PM", "when", d.times)}
      {m.dex ? m.start && (
        <ul>{DEX.map(([q, n]) => { const a = plus(m.start, at), b = plus(m.start, at + n - 1); at += n; return <li key={q}>{nice(a)} to {nice(b)}: {q} {q === 1 ? "tablet" : "tablets"} (4 mg)</li>; })}</ul>
      ) : (
        <>
          <label>How much each time<input type="number" inputMode="decimal" min="0" step="any" value={m.qty || ""} onChange={(e) => put({ qty: e.target.value })} /></label>
          {sel("Unit", "unit", d.units)}
          <label>How many days<input type="number" inputMode="numeric" min="1" max="366" value={m.days || ""} placeholder="Until I end it" onChange={(e) => put({ days: e.target.value })} /></label>
        </>
      )}
      {isDex(d, m) && d.cautions[l.horse] && <p className="vs-warn">Check with the vet first. {l.horse}'s profile says: {d.cautions[l.horse]}. Dex can raise insulin and the risk of laminitis.</p>}
    </div>
  );
}

function Row({ d, l, set, twin, drop }) {
  const need = missing(l), open = d.records[l.horse] || [];
  return (
    <div className="vs-row" data-ready={need ? "0" : "1"}>
      {l.about && <p className="vs-about">{l.about}</p>}
      <textarea aria-label="The note" value={l.text} maxLength={4000} rows={Math.min(8, Math.ceil(l.text.length / 38) + 1)} onChange={(e) => set({ text: e.target.value })} />
      <div className="vs-pick">
        <label>Horse<select value={l.horse || ""} onChange={(e) => set({ horse: e.target.value || null, task_id: null })}>
          <option value="">No horse</option>{d.horses.map((h) => <option key={h}>{h}</option>)}</select></label>
        <label>Where it goes<select value={l.kind || ""} onChange={(e) => set({ kind: e.target.value || null, guess: false })}>
          <option value="">Pick one</option>{KINDS.map(([k, t]) => <option key={k} value={k}>{t}</option>)}</select></label>
        {l.kind === "add" && <label className="vs-wide">Which record{l.guess ? " (my guess, please check)" : ""}<select value={l.task_id || ""} onChange={(e) => set({ task_id: e.target.value || null, guess: false })}>
          <option value="">{open.length ? "Pick one" : "Nothing open for this horse"}</option>{open.map((o) => <option key={o.id} value={o.id}>{o.name}</option>)}</select></label>}
        {l.kind === "todo" && <label>Due, if any<input type="date" value={l.due || ""} onChange={(e) => set({ due: e.target.value })} /></label>}
      </div>
      {l.kind === "med" && <MedForm d={d} l={l} set={set} />}
      <div className="vs-foot">
        <span role="status">{l.err ? <b>{l.err}</b> : need || "✓ Ready"}</span>
        {l.extra ? <button onClick={drop}>Remove</button> : <button onClick={twin}>+ It's also something else</button>}
      </div>
    </div>
  );
}

export default function VisitSort({ base, onClose }) {
  const key = "kb-visit-sort:" + base;
  const [d, setD] = useState(null);
  const [lines, setLines] = useState([]);
  const [pin, setPin] = useState(getPin);
  const [typed, setTyped] = useState("");
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState("");
  const [did, setDid] = useState([]);

  const call = async (body) => {
    const r = await fetch(base + "/sort", body ? { method: "POST", headers: { "Content-Type": "application/json", "X-Pin": pin }, body: JSON.stringify(body) } : { headers: { "X-Pin": pin }, cache: "no-store" });
    const j = await r.json().catch(() => ({}));
    if (r.status === 401) { keepPin(""); setPin(""); }
    if (!r.ok) throw new Error(typeof j.detail === "string" ? j.detail : "It didn't save. Try again.");
    return j;
  };
  useEffect(() => {
    if (!pin) return;
    setErr("");
    call().then((j) => {
      keepPin(pin);
      let saved = []; try { saved = JSON.parse(localStorage.getItem(key)) || []; } catch { /* none */ }
      const same = (a, b) => a.note_id === b.note_id && (a.horse0 || "") === (b.horse || "");
      saved = saved.filter((s) => s.extra || j.lines.some((l) => same(s, l)));
      setLines([...saved, ...j.lines.filter((l) => !saved.some((s) => !s.extra && same(s, l))).map((l, i) => ({ ...l, horse0: l.horse, guess: !!l.task_id, id: `${l.note_id}-${i}-${Date.now()}` }))]);
      setD(j);
    }).catch((e) => setErr(e instanceof TypeError ? "No connection. Your notes are safe; try again." : e.message));
  }, [pin]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    if (!d) return;
    try { if (lines.length) localStorage.setItem(key, JSON.stringify(lines.map((l) => ({ ...l, err: "" })))); else localStorage.removeItem(key); } catch { /* private mode */ }
  }, [lines, d, key]);

  const set = (id, x) => setLines((ls) => ls.map((l) => (l.id === id ? { ...l, err: "", ...x } : l)));
  const ready = lines.filter((l) => !missing(l));
  const fileAll = async () => {
    let n = 0;
    for (const l of ready) {
      n += 1; setBusy(`Filing ${n} of ${ready.length}…`);
      const m = l.med;
      try {
        const r = await call({
          note_id: l.note_id, kind: l.kind, horse: l.horse || null, text: l.text, task_id: l.kind === "add" ? l.task_id : null, due: (l.kind === "todo" && l.due) || null,
          med: l.kind !== "med" ? null : { product: m.product, unit: m.unit, when: m.when, start: m.start, steps: m.dex ? DEX.map(([qty, days]) => ({ qty, days })) : [], qty: m.dex ? null : Number(m.qty), days: m.dex || !m.days ? null : Number(m.days) },
        });
        setLines((ls) => ls.filter((x) => x.id !== l.id));
        setDid((x) => [...x, { horse: l.horse, kind: l.kind, name: r.name }]);
      } catch (e) { set(l.id, { err: e instanceof TypeError ? "No connection. Tap File again." : e.message }); }
    }
    setBusy("");
  };

  const groups = d ? [...d.horses, null].map((h) => [h, lines.filter((l) => (l.horse0 || null) === h)]).filter((g) => g[1].length) : [];
  const past = [...(d?.filed || []), ...did];
  return createPortal(
    <div className="vs-bg" role="dialog" aria-modal="true" aria-label="Sort my visit notes">
      <div className="vs-box">
        <div className="vs-head"><h3>Where should these go?</h3><button aria-label="Close" disabled={!!busy} onClick={onClose}>✕</button></div>
        {!pin && (
          <form className="vs-pin" onSubmit={(e) => { e.preventDefault(); if (typed.trim()) setPin(typed.trim()); }}>
            <label>Your PIN<input type="password" inputMode="numeric" autoComplete="off" value={typed} onChange={(e) => setTyped(e.target.value)} autoFocus /></label>
            <button className="vs-go">Open my list</button>
          </form>
        )}
        {err && <p className="vs-warn" role="alert">{err}</p>}
        {pin && !d && !err && <p>Sorting your notes…</p>}
        {d && <>
          {lines.length > 0 ? <p>Nothing is filed until you tap the button at the bottom. Fix anything that's wrong.</p>
            : <p>{did.length ? "All sorted." : d.by_hand ? "Nothing to sort. The notes from this visit are already on the horses' records." : "Nothing left to sort."}</p>}
          {groups.map(([h, ls]) => (
            <section key={h || "none"} style={{ "--hc": HORSE_COLOR[h] || "#6b6455" }}>
              <h4>{h || "No horse named"}</h4>
              {ls.map((l) => <Row key={l.id} d={d} l={l} set={(x) => set(l.id, x)} drop={() => setLines((a) => a.filter((x) => x.id !== l.id))}
                twin={() => setLines((a) => a.flatMap((x) => (x.id === l.id ? [x, { ...x, id: x.id + "+" + Date.now(), extra: true, kind: null, task_id: null, guess: false, med: null }] : [x])))} />)}
            </section>
          ))}
          {past.length > 0 && <details open={did.length > 0}><summary>Already sorted ({past.length})</summary>
            <ul>{past.map((f, i) => <li key={i}>{f.kind === "skip" ? `${f.horse ? f.horse + ": left" : "Left"} on the visit` : `${KINDS.find((k) => k[0] === f.kind)?.[1]}: ${f.name}`}</li>)}</ul></details>}
          {lines.length > 0 && <div className="vs-bar">
            <button className="vs-go" disabled={!ready.length || !!busy} onClick={fileAll}>{busy || (ready.length ? `File ${ready.length === lines.length ? "all " : ""}${ready.length}` : "Nothing ready yet")}</button>
            {ready.length < lines.length && !busy && <div>{lines.length - ready.length} still need an answer.{" "}
              {lines.some((l) => !l.kind) && <button className="vs-rest" onClick={() => setLines((ls) => ls.map((l) => (l.kind ? l : { ...l, kind: "skip" })))}>Leave the rest on the visit</button>}</div>}
          </div>}
        </>}
      </div>
    </div>, document.body);
}
