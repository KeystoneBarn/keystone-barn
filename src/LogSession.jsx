/*
  The one pop-up for logging a horse's session, on the Horses' Week tab: a goal's
  "Did it", or one of the buttons on a horse's page. Everything in it is optional:
  tapping who did it saves it.
  Only the chips that fit the work are shown. The same pop-up opens again from a
  filled circle, to correct it, add a note or take it off.

  Area and pad choices come from ClickUp (data.choices). MINUTES is in backend/horse_week.py too.
*/
import { useState } from "react";
import { Person } from "./Person";
import { AttachBar, FileList } from "./Attach";

const RIDE = [15, 30, 45, 60, 90, 120], GROUND = [10, 15, 20], BODY = [5, 10, 15, 20, 30];

function chipsFor(what, kind, choices) {
  const pads = /squish|\bpads?\b/i.test(what), machine = /red ?light|bemer|pemf/i.test(what);
  return {
    times: pads || machine ? BODY : kind === "r" ? RIDE : kind === "g" ? GROUND : [],
    specs: (pads ? choices?.pads : machine ? choices?.area : null) || [],
    pads,
  };
}
/* The type of something typed in by hand. The site decides for itself too (kind_of). */
export const guessKind = (what) => (/red ?light|bemer|pemf|massage|bom[- ]?bom|stretch|chiro|squish|\bpads?\b/i.test(what) ? "b"
  : /\b(poles?|lung\w*|pessoa|manners|mounting block|liberty|ground ?work|hand ?walk|in[- ]hand|trailer|desensiti\w*)\b/i.test(what) ? "g"
    : /\b(ride|rode|riding|lesson|driv\w+)\b/i.test(what) ? "r" : "o");

function Chips({ label, options, isOn, onTap, wrap }) {
  return (
    <div className="hw-chiprow" role="group" aria-label={label}>
      <b>{label}</b>
      <div className="hw-opts" data-wrap={wrap ? "1" : "0"}>{options.map(([v, l]) => <button key={v} data-on={isOn(v) ? "1" : "0"} aria-pressed={isOn(v)} onClick={() => onTap(v)}>{l}</button>)}</div>
    </div>
  );
}

/* s: {horse, what, kind, day, usual?} to log (usual: who normally rides it), plus {edit: true, mins, spec, note, files} to change one. */
export default function LogSession({ s, days, today, me, riders, choices, onSave, onRemove, onClose }) {
  const [day, setDay] = useState(s.day || today);
  const [mins, setMins] = useState(s.mins || 0);
  const [spec, setSpec] = useState(s.spec || []);
  const [note, setNote] = useState(s.note || "");
  const [added, setAdded] = useState([]);
  const [busy, setBusy] = useState(false);
  const { times, specs, pads } = chipsFor(s.what, s.kind, choices);
  const flip = (x) => setSpec(spec.includes(x) ? spec.filter((y) => y !== x) : [...spec, x]);
  const drove = /driv/i.test(s.what);
  const ask = !s.edit;        // the phone is often logging for someone else (Meghann, 2027-01-01)
  const save = (rider) => onSave({ mins: mins || (s.edit ? 0 : null), spec, note: note.trim(), files: added.map((f) => f.id), ...(s.edit ? {} : { day }), ...(rider ? (s.kind === "r" || s.kind === "g" ? { rider } : { who: rider }) : {}) });
  const who = [...new Set([s.usual, me, ...riders])].filter((r) => riders.includes(r));     // whoever usually rides it first
  const dayName = (d) => (d === today ? "Today" : new Date(d + "T12:00").toLocaleDateString("en-US", { weekday: "short" }));
  return (
    <div className="td-editor-bg" role="dialog" aria-modal="true" aria-label={`${s.horse}: ${s.what}`} onClick={(e) => e.target === e.currentTarget && onClose()}>
      <div className="td-editor hw-rider hw-log">
        <div className="hw-loghead"><h3>{s.horse}: {s.what}{s.edit ? `, ${dayName(s.day)}` : ""}</h3><button className="hw-x" aria-label="Close without saving" onClick={onClose}>✕</button></div>
        {!s.edit && days.length > 1 && <Chips label="Day" options={days.map((d) => [d, dayName(d)])} isOn={(d) => d === day} onTap={setDay} />}
        {times.length > 0 && <Chips label="Minutes" options={times.map((t) => [t, t])} isOn={(t) => t === mins} onTap={(t) => setMins(t === mins ? 0 : t)} />}
        {specs.length > 0 && <Chips label={pads ? "Pads" : "Area"} wrap={pads} options={specs.map((x) => [x, x])} isOn={(x) => spec.includes(x)} onTap={flip} />}
        <textarea className="hw-lognote" rows={note.length > 60 ? 3 : 1} maxLength={1500} value={note} onChange={(e) => setNote(e.target.value)} aria-label="Notes, optional" placeholder={/manners/i.test(s.what) ? "What you worked on: the mounting block game..." : "Notes, if any: did great, tripped a lot..."} />
        <FileList files={s.files} />
        <AttachBar files={added} onChange={setAdded} onBusy={setBusy} />
        {ask ? (
          <>
            <p className="hw-ask"><b>{drove ? "Who drove?" : s.kind === "r" ? "Who rode?" : "Who did it?"}</b> Tapping a name saves it.</p>
            <div className="hw-opts">
              {who.map((r) => <button key={r} disabled={busy} onClick={() => save(r)}><Person name={r} plain />{r === me ? `${r} (me)` : r}</button>)}
              <button disabled={busy} onClick={() => save()}>Not sure</button>
            </div>
          </>
        ) : (
          <div className="hw-logfoot">
            <button className="td-primary" disabled={busy} onClick={() => save()}>Save</button>
            {s.edit && <button className="hw-off" onClick={onRemove}>Take it off</button>}
          </div>
        )}
      </div>
    </div>
  );
}
