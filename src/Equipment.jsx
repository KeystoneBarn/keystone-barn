/*
  Equipment tab: how to run each machine, read live from the "# Staff Guide"
  part of its ClickUp record (backend/equipment_live.py). Pick a machine, then
  for the drag pick what you're going for. #equipment/drag opens one directly.
*/
import { useEffect, useState } from "react";
import "./equipment.css";

const API = (typeof import.meta !== "undefined" && import.meta.env && import.meta.env.DEV)
  ? "http://localhost:8000"
  : "";

const slug = (s) => s.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "");
const slugFromHash = () => {
  const [tab, id] = window.location.hash.replace(/^#/, "").split("/");
  return tab === "equipment" && id ? id : null;
};

// **bold**, _italic_ and [words](https://…); everything else is plain text.
// (no lookbehind: older iOS Safari can't parse it)
function Rich({ text }) {
  const parts = String(text).split(/(\[[^\]]+\]\(https?:\/\/[^)\s]+\)|\*\*[^*]+\*\*|\b_[^_\s][^_]*_\b)/g);
  return parts.map((part, i) => {
    const link = /^\[([^\]]+)\]\((https?:\/\/[^)\s]+)\)$/.exec(part);
    if (link) return <a key={i} href={link[2]} target="_blank" rel="noreferrer">{link[1]}</a>;
    if (/^\*\*[^*]+\*\*$/.test(part)) return <strong key={i}>{part.slice(2, -2)}</strong>;
    if (/^_[^_]+_$/.test(part)) return <em key={i}>{part.slice(1, -1)}</em>;
    return part;
  });
}

function Blocks({ blocks }) {
  return blocks.map((b, i) => {
    if (b.type === "p") return b.items.map((t, j) => <p key={`${i}-${j}`}><Rich text={t} /></p>);
    const Tag = b.type === "ol" ? "ol" : "ul";
    return <Tag key={i}>{b.items.map((t, j) => <li key={j}><Rich text={t} /></li>)}</Tag>;
  });
}

// "**S-tines:** angled back, shallow" -> ["S-tines", "angled back, shallow"]
const asRow = (t) => {
  const m = /^\*\*([^*]+?):?\*\*:?\s*(.+)$/.exec(t);
  return m ? [m[1], m[2]] : null;
};

// The tine position, drawn like the drag's own manual: moving left, footing in
// tan, base in brown. Only drawn when the row says both an angle and a depth.
function TineSketch({ part, value }) {
  const back = /\bback\b/i.test(value), fwd = /\bforward\b/i.test(value);
  const deep = /\bdeep\b/i.test(value), shallow = /\bshallow\b/i.test(value);
  if (back === fwd || deep === shallow) return null;
  const s = /s-?tine/i.test(part);
  if (!s && !/coil/i.test(part)) return null;
  const tip = deep ? 52 : 43;
  const tine = (x) => s
    ? (fwd
      ? `M${x} 12 C${x - 16} 8 ${x - 14} 26 ${x + 4} 25 C${x + 14} 26 ${x + 9} ${tip - 8} ${x - 5} ${tip}`
      : `M${x} 12 C${x - 16} 8 ${x - 14} 28 ${x + 4} 23 C${x + 14} 20 ${x + 18} ${tip - 14} ${x + 14} ${tip}`)
    : (fwd ? `M${x} 12 L${x} ${tip}` : `M${x} 12 L${x + 20} ${tip}`);
  return (
    <svg className="eq-sketch" viewBox="0 0 120 72" role="img"
      aria-label={`${part} angled ${back ? "back" : "forward"}, ${deep ? "deep" : "shallow"}`}>
      <rect x="0" y="36" width="120" height="26" fill="#e3c183" />
      <rect x="0" y="62" width="120" height="10" fill="#5a4030" />
      <rect x="24" y="8" width="72" height="8" rx="1" fill="#6b6b66" />
      {[38, 72].map((x) => <path key={x} d={tine(x)} fill="none" stroke="#24241f" strokeWidth="3" strokeLinecap="round" />)}
      <path d="M14 24 H4 M8 20 L4 24 L8 28" fill="none" stroke="#A0522D" strokeWidth="2" />
    </svg>
  );
}

function SettingCard({ card }) {
  const items = card.blocks.flatMap((b) => (b.type === "ul" ? b.items : []));
  const rows = items.map(asRow).filter(Boolean);
  const rest = card.blocks
    .map((b) => (b.type === "ul" ? { ...b, items: b.items.filter((t) => !asRow(t)) } : b))
    .filter((b) => b.items.length);
  return (
    <div className="eq-setting" aria-live="polite">
      <h4>{card.title}</h4>
      <Blocks blocks={rest} />
      {rows.length > 0 && (
        <dl className="eq-rows">
          {rows.map(([k, v]) => (
            <div key={k}>
              <dt>{k}</dt>
              <dd><Rich text={v} /></dd>
              <TineSketch part={k} value={v} />
            </div>
          ))}
        </dl>
      )}
    </div>
  );
}

function Picker({ section }) {
  const [i, setI] = useState(0);
  const card = section.cards[i] || section.cards[0];
  return (
    <>
      <div className="eq-picks">
        {section.cards.map((c, n) => (
          <button key={c.title} className="eq-pick" aria-pressed={c === card} onClick={() => setI(n)}>{c.title}</button>
        ))}
      </div>
      <SettingCard card={card} />
    </>
  );
}

function Section({ section }) {
  const pick = section.kind === "pick" && section.cards.length > 1;
  return (
    <section className="eq-section" data-kind={section.kind}>
      <h3>{section.title}</h3>
      <Blocks blocks={section.blocks} />
      {pick
        ? <Picker section={section} />
        : section.cards.map((c) => (
          <div className="eq-card" key={c.title}>
            <h4>{c.title}</h4>
            <Blocks blocks={c.blocks} />
          </div>
        ))}
    </section>
  );
}

export default function Equipment() {
  const [data, setData] = useState(null);
  const [failed, setFailed] = useState(false);
  const [open, setOpen] = useState(slugFromHash);

  useEffect(() => {
    let alive = true;
    fetch(API + "/api/equipment")
      .then((r) => (r.ok ? r.json() : Promise.reject(new Error("HTTP " + r.status))))
      .then((d) => { if (alive) (d.live ? setData(d.machines || []) : setFailed(true)); })
      .catch(() => { if (alive) setFailed(true); });
    const onHash = () => setOpen(slugFromHash());
    window.addEventListener("hashchange", onHash);
    return () => { alive = false; window.removeEventListener("hashchange", onHash); };
  }, []);

  if (failed) return <p className="eq-note">The equipment guides can't load right now. Try again in a minute.</p>;
  if (!data) return <p className="eq-note">Loading…</p>;
  if (!data.length) return <p className="eq-note">No equipment guides yet.</p>;

  const machine = data.find((m) => slug(m.name) === open) || data[0];
  const choose = (m) => {
    setOpen(slug(m.name));
    window.history.replaceState(null, "", "#equipment/" + slug(m.name));
  };
  return (
    <div className="eq-wrap">
      <div className="chips chips-row">
        {data.map((m) => (
          <button key={m.id} className="chip" data-on={m === machine ? "1" : "0"} onClick={() => choose(m)}>{m.name}</button>
        ))}
      </div>
      <article key={machine.id}>
        <h2 className="eq-name">{machine.name}</h2>
        <div className="eq-intro"><Blocks blocks={machine.intro} /></div>
        {machine.sections.map((s) => <Section key={s.title} section={s} />)}
      </article>
    </div>
  );
}
