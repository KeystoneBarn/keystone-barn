/*
  "+ Observation" on a horse in the horses' week (Meghann, 2026-12-30): one thing
  someone saw, on the day it happened. It's on the History tab right away. Staff ones
  wait for Meghann's OK before the Health Log; with the PIN Meghann can put one
  straight in, as a new entry or as news on one that's still open.
  Saved by backend/barn_notes.py.

  "+ In heat" on a mare is the same pop-up with signs to tap (heat). It's saved as an
  ordinary observation that starts "In heat" or "Maybe in heat", so History and the
  Health Log need nothing new.

  "Medicine given" (med) is the same again with the medicine and how much. It always
  waits for Meghann's OK (2027-01-01).

  DayPick is shared with the notes box on the History tab.
*/
import { useState } from "react";
import { AttachBar } from "./Attach";
import { Person } from "./Person";

const API = (typeof import.meta !== "undefined" && import.meta.env && import.meta.env.DEV)
  ? "http://localhost:8000"
  : "";
const PIN_KEY = "kb-today-pin";
const iso = (back = 0) => { const d = new Date(); d.setDate(d.getDate() - back); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`; };
const niceDay = (d) => new Date(d + "T12:00").toLocaleDateString("en-US", { weekday: "short", month: "short", day: "numeric" });

/* Today, Yesterday, or any earlier day. With `optional`, tapping the picked one clears it. */
export function DayPick({ day, onPick, optional }) {
  const [t, y] = [iso(), iso(1)], older = day && day !== t && day !== y;
  const tap = (d) => onPick(optional && d === day ? "" : d);
  return (
    <div className="ob-days">
      {[[t, "Today"], [y, "Yesterday"]].map(([d, l]) => <button key={d} type="button" className="ob-chip" data-on={day === d ? "1" : "0"} aria-pressed={day === d} onClick={() => tap(d)}>{l}</button>)}
      <label className="ob-chip" data-on={older ? "1" : "0"}>{older ? niceDay(day) : "Earlier…"}
        <input type="date" aria-label="An earlier day" max={t} value={older ? day : ""} onChange={(e) => e.target.value && e.target.value <= t && onPick(e.target.value)} />
      </label>
    </div>
  );
}

const savedPin = () => { try { return sessionStorage.getItem(PIN_KEY) || ""; } catch { return ""; } };
const keepPin = (p) => { try { if (p) sessionStorage.setItem(PIN_KEY, p); else sessionStorage.removeItem(PIN_KEY); } catch { /* private mode */ } };
const answer = async (r) => { const d = await r.json().catch(() => ({})); if (!r.ok) throw Object.assign(new Error(d.detail || "It didn't save. Try again."), { status: r.status }); return d; };

export const MARES = ["Dahlia", "Avelin", "Mickey", "Tammy", "Ulyssa", "Linka"];
const SIGNS = ["Peeing often", "Squatting", "Tail up", "Winking", "Squealing", "Kicking", "Touchy flanks", "Hanging by a gelding"];
const heatText = (sure, signs, note) => [sure ? "In heat." : "Maybe in heat.",
  signs.length && `Signs: ${SIGNS.filter((s) => signs.includes(s)).join(", ").toLowerCase()}.`, note.trim()].filter(Boolean).join(" ");

const medText = (what, amount, note) => [`Medicine given: ${what.trim()}, ${amount.trim() || "amount not said"}.`, note.trim()].filter(Boolean).join(" ");

export default function Observation({ horse, me, heat, med, onClose, onSaved }) {
  const [what, setWhat] = useState("");         // med only
  const [amount, setAmount] = useState("");     // med only
  const [day, setDay] = useState(iso());
  const [text, setText] = useState("");
  const [sure, setSure] = useState(true);       // heat only
  const [signs, setSigns] = useState([]);       // heat only
  const [files, setFiles] = useState([]);
  const [adding, setAdding] = useState(false);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const [pin, setPin] = useState("");           // set = straight into the Health Log
  const [open, setOpen] = useState([]);         // this horse's open Observations
  const [addTo, setAddTo] = useState("");

  const straightIn = async () => {
    const p = savedPin() || window.prompt("PIN to put it straight in the Health Log:") || "";
    if (!p) return;
    setErr(""); setBusy(true);
    try {
      const d = await answer(await fetch(`${API}/api/history/observations/${horse}`, { headers: { "X-Pin": p } }));
      setOpen(d.open || []); setPin(p); keepPin(p);
    } catch (e) {
      if (e.status === 401) { keepPin(""); setErr("Wrong PIN."); }
      else setErr("Can't reach the Health Log right now. You can still save it, and it waits for your OK.");
    }
    setBusy(false);
  };
  const save = async () => {
    setBusy(true); setErr("");
    try {
      const d = await answer(await fetch(`${API}/api/history/notes`, {
        method: "POST", headers: { "Content-Type": "application/json", ...(pin ? { "X-Pin": pin } : {}) },
        body: JSON.stringify({ text: heat ? heatText(sure, signs, text) : med ? medText(what, amount, text) : text, author: me, day, horses: [horse], kind: "observation", files: files.map((f) => f.id), health: !!pin, add_to: (pin && addTo) || null }),
      }));
      onSaved(`Saved for ${horse}, ${day === iso() ? "today" : niceDay(day)}. ` + (d.health ? "It's in the Health Log and on History."
        : pin ? "It's on History, but the Health Log didn't take it, so it waits for your OK." : "It's on History now. The Health Log copy waits for Meghann's OK."));
    } catch (e) { setErr(e instanceof TypeError ? "No connection. What you typed is still here, so try again." : e.message); setBusy(false); }
  };
  return (
    <div className="td-editor-bg" role="dialog" aria-modal="true" aria-label={`${heat ? "In heat" : med ? "Medicine given" : "Observation"}: ${horse}`} onClick={(e) => e.target === e.currentTarget && !text && !files.length && !signs.length && !what && onClose()}>
      <div className="td-editor hw-rider hw-log">
        <div className="hw-loghead"><h3>{horse}: {heat ? "in heat" : med ? "medicine given" : "observation"}</h3><button className="hw-x" aria-label="Close without saving" onClick={onClose}>✕</button></div>
        <div className="hw-chiprow"><b>{med ? "Day it was given" : "Day it happened"}</b><DayPick day={day} onPick={setDay} /></div>
        {heat && (
          <>
            <div className="hw-chiprow" role="group" aria-label="How sure"><b>How sure?</b>
              <div className="ob-days">{[[true, "In heat"], [false, "Maybe"]].map(([v, l]) => <button key={l} type="button" className="ob-chip" data-on={sure === v ? "1" : "0"} aria-pressed={sure === v} onClick={() => setSure(v)}>{l}</button>)}</div>
            </div>
            <div className="hw-chiprow" role="group" aria-label="Signs"><b>Signs, if any</b>
              <div className="ob-days">{SIGNS.map((s) => <button key={s} type="button" className="ob-chip" data-on={signs.includes(s) ? "1" : "0"} aria-pressed={signs.includes(s)} onClick={() => setSigns(signs.includes(s) ? signs.filter((x) => x !== s) : [...signs, s])}>{s}</button>)}</div>
            </div>
          </>
        )}
        {med && <>
          <label className="ob-add"><b>Medicine</b><input value={what} maxLength={80} onChange={(e) => setWhat(e.target.value)} placeholder="Banamine, Equioxx..." /></label>
          <label className="ob-add"><b>How much</b><input value={amount} maxLength={80} onChange={(e) => setAmount(e.target.value)} placeholder="1 tablet, 10 cc..." /></label>
        </>}
        <textarea className="hw-lognote" rows={heat || med ? 1 : 3} maxLength={heat || med ? 1800 : 2000} value={text} onChange={(e) => setText(e.target.value)} aria-label={heat || med ? "Notes, optional" : "What you saw"}
          placeholder={med ? "Why, what time, who gave it..." : heat ? "Anything else, if you like..." : "What you saw, heard or felt: knees popped while picking hooves..."} />
        <AttachBar files={files} onChange={setFiles} onBusy={setAdding} />
        {me === "Meghann" && !med && (
          <div className="hw-chiprow"><b>Health Log</b>
            <div className="ob-days">
              <button type="button" className="ob-chip" data-on={pin ? "0" : "1"} aria-pressed={!pin} disabled={busy} onClick={() => { setPin(""); setAddTo(""); }}>Wait for my OK</button>
              <button type="button" className="ob-chip" data-on={pin ? "1" : "0"} aria-pressed={!!pin} disabled={busy} onClick={straightIn}>Straight in</button>
            </div>
          </div>
        )}
        {pin && open.length > 0 && (
          <label className="ob-add"><b>More about something already open?</b>
            <select value={addTo} onChange={(e) => setAddTo(e.target.value)}>
              <option value="">No, this is new</option>
              {open.map((o) => <option key={o.id} value={o.id}>{o.name}</option>)}
            </select>
          </label>
        )}
        <div className="hw-logfoot"><button className="td-primary" disabled={busy || adding || (med ? !what.trim() : !heat && !text.trim())} onClick={save}>{busy ? "One moment…" : "Save"}</button></div>
        {err && <p className="td-err" role="alert">{err}</p>}
        <p className="ob-from">From <Person name={me} /></p>
      </div>
    </div>
  );
}
