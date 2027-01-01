/*
  Visits tab (was "Vet"): vet, farrier, chiro and other provider visits, each
  with its own link (#visits/<list id>; old #vet/ links still open) so one visit
  can be texted to the provider. Finished visits also show in History
  (backend/history_live.py to_visit_posts) with a link back here.

  Visits (/api/vet → visits):
  * Brain's vet docs in the ClickUp Health Log (backend/vet_live.py), list id
    "vet-<doc id>": one card per horse.
  * JSON visits in backend/checklists/<id>.json marked "vet": true, for a
    hand-written prep sheet (e.g. mickey-2026-12-08): optional coloured
    header, info sections before/after the checklist, own list of names.
  * One page per 🏥Appointment task (backend/appointments_live.py), list id
    "appt-<task id>": the task's description, in order (L.sections), plus
    photos/videos from the task and the tasks it links to (L.media).
  Ticks and notes are saved on the site (not in ClickUp) by the shared
  checklist API (backend/checklist.py), separately for each visit.
  Once the visit day has passed, a summary of ticks + notes sits on top and
  the prep folds away underneath. "I'm done with my notes" (VisitSort.jsx) sorts the
  notes onto each horse's own records, once Meghann approves each one.
*/
import { useCallback, useEffect, useState } from "react";
import { HORSE_COLOR } from "./data";
import { Person } from "./Person";
import VisitSort from "./VisitSort";
import "./vet.css";

const API = (typeof import.meta !== "undefined" && import.meta.env && import.meta.env.DEV)
  ? "http://localhost:8000"
  : "";
const WHO_KEY = "kb-checklist-who"; // same key as the standalone checklist page
const GENERAL = "_general";

const fmt = (ts) => new Date(ts * 1000).toLocaleString([], { weekday: "short", hour: "numeric", minute: "2-digit" });
// Soonest first; two visits on one day go by their time.
const soonest = (a, b) => (a.date || "").localeCompare(b.date || "") || (a.at || 0) - (b.at || 0);
const visitFromHash = () => decodeURIComponent(window.location.hash.replace(/^#/, "").split("/")[1] || "");

// "**Mickey** · Norwegian Fjord" -> Mickey in bold
function Rich({ text }) {
  return String(text || "").split("**").map((part, i) => (i % 2 ? <strong key={i}>{part}</strong> : part));
}

function InfoItems({ items }) {
  return (
    <ul className="vt-info-list">
      {items.map((it, i) => (
        <li key={i}>
          <Rich text={it.text} />
          {it.items?.length > 0 && <InfoItems items={it.items} />}
        </li>
      ))}
    </ul>
  );
}

function InfoSection({ s }) {
  return (
    <section className="vt-card vt-info">
      <div className="vt-card-h"><div><h3>{s.title}</h3></div></div>
      <div className="vt-info-body">
        {s.items && <InfoItems items={s.items} />}
        {s.text && <p><Rich text={s.text} /></p>}
        {s.note && <p className="vt-info-note">{s.note}</p>}
      </div>
    </section>
  );
}

function Notes({ itemId, notes, open, onOpen, draft, setDraft, onSend, always }) {
  const mine = notes.filter((n) => n.item_id === itemId);
  return (
    <div className="vt-notes">
      {mine.map((n) => (
        <div key={n.id} className="vt-note">
          {n.text}
          <small><Person name={n.who} />{fmt(n.at)}</small>
        </div>
      ))}
      {always || open ? (
        <div className="vt-noteform">
          <textarea
            placeholder="Jot a note…"
            value={draft || ""}
            onChange={(e) => setDraft(itemId, e.target.value)}
          />
          <button onClick={() => onSend(itemId)}>Add</button>
        </div>
      ) : (
        <button className="vt-addnote" onClick={() => onOpen(itemId)}>+ Note</button>
      )}
    </div>
  );
}

// Lab cells like "61.41 H" / "0.59 L" -> flagged in rust.
function Flag({ v }) {
  const m = /^(.*\S)\s+([HL])$/.exec(String(v));
  return m ? <span className="ho-flag">{m[1]} <small>{m[2]}</small></span> : <Rich text={v} />;
}

// Table cell: "<br>"-separated lines; "Rx: …" lines get the Rx tag.
function Cell({ v }) {
  const parts = String(v ?? "").split(/<br\s*\/?>/i);
  if (parts.length === 1 && !/^Rx\b/i.test(parts[0])) return <Flag v={parts[0]} />;
  return parts.map((t, i) => (/^Rx\b[:\s]*/i.test(t)
    ? <div key={i} className="ho-rx"><b>Rx</b> {t.replace(/^Rx\b[:\s]*/i, "")}</div>
    : <div key={i}><Flag v={t} /></div>));
}

function SecHead({ title, aside }) {
  if (!title) return null;
  return (
    <div className="ho-sech">
      <h3>{title}</h3>
      {aside && <span>{aside}</span>}
    </div>
  );
}

const mediaSrc = (m) => `${API}/api/appt-media/${m.task_id}/${encodeURIComponent(m.att_id)}`;

function CompareCell({ c }) {
  if (!c) return <td className="ho-notyet">not yet</td>;
  return (
    <td>
      <div className="ho-cdate">{c.date}{c.badge && <span className="ho-badge">{c.badge}</span>}</div>
      {(c.lines || []).map((l, i) => <div key={i}>{l}</div>)}
      {(c.rx || []).map((r, i) => <div key={"r" + i} className="ho-rx"><b>Rx</b> {r}</div>)}
      {c.video?.length > 0 && (
        <div className="ho-vid">▶ Video {c.video.map((v) => (
          <a key={v.att_id} href={mediaSrc(v)} target="_blank" rel="noreferrer">{v.label}</a>
        ))}</div>
      )}
    </td>
  );
}

// Handoff-style blocks (Brain's "ER Vet Handoff" artifact look) for JSON visits.
function Block({ b }) {
  switch (b.type) {
    case "alert":
      return (
        <div className="ho-alert">
          <div className="ho-alert-label">{b.label}</div>
          <div className="ho-alert-title">{b.title}</div>
          {b.lines.map((l, i) => <p key={i}><Rich text={l} /></p>)}
        </div>
      );
    case "cards":
      return <div className="ho-cards">{b.cards.map((c) => (
        <div key={c.title} className="ho-card"><h4>{c.title}</h4><p><Rich text={c.text} /></p></div>
      ))}</div>;
    case "facts":
      return <div className="ho-facts">{b.items.map((f) => (
        <div key={f.label}><div className="ho-facts-l">{f.label}</div><div><Rich text={f.value} /></div></div>
      ))}</div>;
    case "compare":
      return (
        <section className="ho-sec">
          <SecHead title={b.title} aside={b.aside} />
          <div className="ho-tablewrap">
            <table className="ho-table ho-compare">
              <thead><tr><th>Day</th><th>{b.cols[0]}</th><th>{b.cols[1]}</th></tr></thead>
              <tbody>{b.rows.map((r) => (
                <tr key={r.day}><td className="ho-day">{r.day}</td><CompareCell c={r.a} /><CompareCell c={r.b} /></tr>
              ))}</tbody>
            </table>
          </div>
          {b.note && <p className="ho-note">{b.note}</p>}
        </section>
      );
    case "prose":
      return (
        <section className="ho-sec">
          <SecHead title={b.title} aside={b.aside} />
          {b.paras.map((t, i) => <p key={i} className="ho-para"><Rich text={t} /></p>)}
          {b.note && <p className="ho-note">{b.note}</p>}
        </section>
      );
    case "timeline":
      return (
        <section className="ho-sec">
          <SecHead title={b.title} aside={b.aside} />
          <div className="ho-tl">{b.events.map((e, i) => (
            <div key={i} className="ho-tl-ev" data-now={e.now ? "1" : "0"}>
              <div className="ho-tl-date">{e.date}</div>
              <div className="ho-tl-title">{e.title}</div>
              {e.text && <div className="ho-tl-text">{e.text}</div>}
            </div>
          ))}</div>
        </section>
      );
    case "table": {
      // a column is numeric (right-aligned) when every value in it is a short number / "–"
      const isNum = (v) => /^[~<>]?\s*(\d[\d.,]*|–|-)(\s*[HL])?$/.test(String(v ?? "").trim());
      const numCol = (j) => j > 0 && b.rows.every((r) => isNum(r[j]));
      return (
        <section className="ho-sec">
          <SecHead title={b.title} aside={b.aside} />
          <div className="ho-tablewrap">
            <table className={"ho-table" + (b.head ? " ho-num" : " ho-kv")}>
              {b.head && <thead><tr>{b.head.map((h, j) => <th key={j} className={numCol(j) ? "ho-n" : undefined}>{h}</th>)}</tr></thead>}
              <tbody>{b.rows.map((r, i) => (
                <tr key={i}>{r.map((c, j) => <td key={j} className={numCol(j) ? "ho-n" : undefined}><Cell v={c} /></td>)}</tr>
              ))}</tbody>
            </table>
          </div>
          {b.note && <p className="ho-note">{b.note}</p>}
        </section>
      );
    }
    case "lines":
      return (
        <section className="ho-sec">
          <SecHead title={b.title} aside={b.aside} />
          {b.items.map((t, i) => <p key={i} className="ho-line"><Rich text={t} /></p>)}
          {b.warn && <div className="ho-warn">{b.warn}</div>}
        </section>
      );
    case "columns":
      return (
        <div className="ho-cols">{b.cols.map((c) => (
          <section key={c.title} className="ho-sec">
            <SecHead title={c.title} />
            {c.items.map((t, i) => <p key={i} className="ho-line"><Rich text={t} /></p>)}
            {c.note && <p className="ho-note">{c.note}</p>}
          </section>
        ))}</div>
      );
    case "bars": {
      const vals = b.bars.map((x) => x[1]);
      const lo = Math.min(...vals) - 60;
      const hi = Math.max(...vals);
      return (
        <section className="ho-sec">
          <SecHead title={b.title} aside={b.aside} />
          <div className="ho-bars-box">
            <div className="ho-bars">{b.bars.map(([label, v, dark], i) => (
              <div key={i} className="ho-bar">
                <span className="ho-bar-v">{v}</span>
                <div className="ho-bar-fill" data-dark={dark ? "1" : "0"} style={{ height: `${Math.round(((v - lo) / (hi - lo)) * 100)}%` }} />
                <span className="ho-bar-l">{label}</span>
              </div>
            ))}</div>
            {b.note && <p className="ho-note">{b.note}</p>}
          </div>
        </section>
      );
    }
    case "footer":
      return <p className="ho-footer">{b.text}</p>;
    default:
      return null;
  }
}

function Body({ blocks }) {
  return blocks.map((b, i) => (b.ul
    ? <InfoItems key={i} items={b.ul} />
    : <p key={i}><Rich text={b.p} /></p>));
}

const todayStr = () => {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
};

function Media({ media }) {
  if (!media?.length) return null;
  const groups = [];
  for (const m of media) {
    const key = m.from || "";
    let g = groups.find((x) => x.key === key);
    if (!g) groups.push(g = { key, items: [] });
    g.items.push(m);
  }
  return (
    <section className="vt-card vt-info">
      <div className="vt-card-h"><div><h3>📷 Photos &amp; videos</h3></div></div>
      <div className="vt-info-body">
        {groups.map((g) => (
          <div key={g.key} className="vt-media-group">
            <div className="vt-media-from">{g.key || "This appointment"}</div>
            <div className="vt-media">
              {g.items.map((m) => {
                const src = mediaSrc(m);
                return (
                  <figure key={m.att_id}>
                    {m.kind === "video"
                      ? <video src={src} controls playsInline preload="metadata" />
                      : <a href={src} target="_blank" rel="noreferrer"><img src={src} alt={m.title} loading="lazy" /></a>}
                    <figcaption>{m.date || m.title}</figcaption>
                  </figure>
                );
              })}
            </div>
          </div>
        ))}
      </div>
    </section>
  );
}

function Summary({ L, checks, notes, posts, sync, onSort, onCopy, onPost, copied, posting }) {
  const by = {};
  for (const n of notes) (by[n.item_id] = by[n.item_id] || []).push(n);
  const general = by[GENERAL] || [];
  const skipped = [];
  const rows = L.groups.map((g) => {
    const items = g.items.filter((it) => {
      const hit = checks[it.id] || by[it.id];
      if (!hit) skipped.push(it);
      return hit;
    });
    return { g, items };
  }).filter((x) => x.items.length);
  const last = posts?.length ? posts[posts.length - 1] : null;
  return (
    <section className="vt-card vt-summary">
      <div className="vt-card-h"><div><h3>📋 Visit summary</h3>
        <div className="vt-meta">What was checked and noted at this visit</div></div></div>
      <div className="vt-info-body">
        {general.length > 0 && (
          <>
            <div className="vt-sum-h">{L.general_label || "General notes"}</div>
            {general.map((n) => <div key={n.id} className="vt-note">{n.text}<small><Person name={n.who} />{fmt(n.at)}</small></div>)}
          </>
        )}
        {rows.map(({ g, items }) => (
          <div key={g.name}>
            <div className="vt-sum-h">{g.name}</div>
            {items.map((it) => (
              <div key={it.id} className="vt-sum-item">
                <span>{checks[it.id] ? "✓" : "○"}</span>
                <div>
                  {it.title}{checks[it.id] && <span className="vt-sum-who"> <Person name={checks[it.id].who} /></span>}
                  {(by[it.id] || []).map((n) => <div key={n.id} className="vt-sum-note">{n.text} <small><Person name={n.who} /></small></div>)}
                </div>
              </div>
            ))}
          </div>
        ))}
        {skipped.length > 0 && (
          <>
            <div className="vt-sum-h">Not covered</div>
            {skipped.map((it) => <div key={it.id} className="vt-sum-item vt-sum-skip"><span>○</span><div>{it.title}</div></div>)}
          </>
        )}
        {!general.length && !rows.length && <p className="vt-info-note">Nothing checked or noted yet.</p>}
        {onSort && <button className="vs-go" onClick={onSort}>I'm done with my notes</button>}
        <div className="vt-sum-actions">
          <button className="vt-share" onClick={onCopy}>{copied ? "Copied" : "Copy summary"}</button>
          {L.task_id && !sync && <button className="vt-post" disabled={posting} onClick={onPost}>{posting ? "Adding…" : last ? "Add to ClickUp task again" : "Add to ClickUp task"}</button>}
        </div>
        {sync && notes.length > 0 && (sync.waiting || sync.at) && (
          <div className="vt-by" role="status">{!sync.waiting ? `✓ Saved to ClickUp ${fmt(sync.at)}`
            : sync.error ? "Couldn't reach ClickUp. The notes are safe here, and it keeps trying."
              : "These go into the ClickUp task by themselves, about 10 minutes after the last change."}</div>
        )}
        {last && <div className="vt-by">✓ Added to the ClickUp task <Person name={last.who} />{fmt(last.at)}</div>}
      </div>
    </section>
  );
}

export default function Vet() {
  const [visits, setVisits] = useState(null);
  const [listId, setListId] = useState(visitFromHash);
  const [state, setState] = useState(null); // { list, people, checks, notes }
  const [failed, setFailed] = useState(false);
  const [missing, setMissing] = useState(false); // the link's visit doesn't exist
  const [me, setMe] = useState(() => { try { return localStorage.getItem(WHO_KEY); } catch { return null; } });
  const [err, setErr] = useState("");
  const [open, setOpen] = useState(() => new Set());
  const [drafts, setDrafts] = useState({});
  const [copied, setCopied] = useState(false);
  const [sumCopied, setSumCopied] = useState(false);
  const [posting, setPosting] = useState(false);
  const [showPast, setShowPast] = useState(false);
  const [sorting, setSorting] = useState(false);

  // Visit list: refresh every 5 minutes (the server re-reads ClickUp every 5).
  useEffect(() => {
    let alive = true;
    const load = () => fetch(API + "/api/vet", { cache: "no-store" })
      .then((r) => (r.ok ? r.json() : null))
      .then((d) => {
        if (!alive) return;
        const v = d?.visits || [];
        if (v.length) { setVisits(v); setFailed(false); } else setFailed(true);
      })
      .catch(() => alive && setFailed(true));
    load();
    const id = setInterval(load, 5 * 60_000);
    return () => { alive = false; clearInterval(id); };
  }, []);

  // No visit in the link (or an unknown one): open the newest.
  useEffect(() => {
    if (!visits) return;
    // Older visits (linked from History) aren't in the list but still open.
    if (!listId || (missing && !state)) {
      const today = todayStr();
      const up = visits.filter((v) => (v.date || "") >= today).sort(soonest);
      const first = (up[0] || visits[0]).list_id;
      if (!listId || listId !== first) setListId(first);
    }
  }, [visits, listId, state, missing]);

  // Keep the visit in the address so the link opens straight to it.
  useEffect(() => {
    if (listId && visitFromHash() !== listId) {
      window.history.replaceState(null, "", "#visits/" + encodeURIComponent(listId));
    }
  }, [listId]);

  const base = listId ? `${API}/api/checklists/${encodeURIComponent(listId)}` : null;

  const loadState = useCallback(() => {
    if (!base) return Promise.resolve();
    return fetch(base, { cache: "no-store" })
      .then((r) => { if (r.status === 404) setMissing(true); return r.ok ? r.json() : null; })
      .then((d) => { if (d) setState(d); })
      .catch(() => {});
  }, [base]);

  // Ticks and notes: every 5 seconds while the tab is visible.
  useEffect(() => {
    if (!base) return undefined;
    setState(null);
    setMissing(false);
    setOpen(new Set());
    loadState();
    const id = setInterval(() => { if (!document.hidden && document.activeElement?.tagName !== "TEXTAREA") loadState(); }, 5000);
    return () => clearInterval(id);
  }, [base, loadState]);

  const people = state?.people || [];
  const who = people.includes(me) ? me : null;

  const pick = (p) => { setMe(p); try { localStorage.setItem(WHO_KEY, p); } catch { /* private mode */ } setErr(""); };
  const needMe = () => {
    if (who) return true;
    setErr("Tap your name first, so everyone knows who checked it.");
    return false;
  };
  const post = async (path, body) => {
    const r = await fetch(base + path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
    if (!r.ok) {
      let m = "Didn't save. Try again.";
      try { m = (await r.json()).detail || m; } catch { /* keep default */ }
      throw new Error(m);
    }
  };
  const toggle = async (id) => {
    if (!needMe()) return;
    try { await post("/check", { item_id: id, done: !state?.checks?.[id], who }); setErr(""); await loadState(); }
    catch (e) { setErr(e.message); }
  };
  const setDraft = (id, v) => setDrafts((d) => ({ ...d, [listId + id]: v }));
  const send = async (id) => {
    if (!needMe()) return;
    const text = (drafts[listId + id] || "").trim();
    if (!text) return;
    try {
      await post("/notes", { item_id: id, who, text });
      setDrafts((d) => ({ ...d, [listId + id]: "" }));
      setOpen((s) => { const n = new Set(s); n.delete(id); return n; });
      setErr(""); await loadState();
    } catch (e) { setErr(e.message); }
  };
  const share = async () => {
    const url = `${window.location.origin}/#visits/${encodeURIComponent(listId)}`;
    try {
      if (navigator.share) await navigator.share({ title: state?.list?.title, url });
      else { await navigator.clipboard.writeText(url); setCopied(true); setTimeout(() => setCopied(false), 2500); }
    } catch { /* share sheet closed */ }
  };

  const copySummary = async () => {
    try {
      const r = await fetch(base + "/summary", { cache: "no-store" });
      const { text } = await r.json();
      await navigator.clipboard.writeText(text);
      setSumCopied(true); setTimeout(() => setSumCopied(false), 2500);
    } catch { setErr("Couldn't copy. Try again."); }
  };
  const postSummary = async () => {
    if (!needMe()) return;
    if (!window.confirm("Save these notes to the visit in ClickUp now? They go in its description.")) return;
    setPosting(true);
    try { await post("/summary", { who }); setErr(""); await loadState(); }
    catch (e) { setErr(e.message); }
    setPosting(false);
  };

  if (!visits || !state) {
    return (
      <div className="vt-wrap">
        <p className="hx-empty">
          {failed
            ? "No appointments right now. Each 🏥Appointment task in the Horse Health Log gets a page here; its description is the agenda."
            : "Loading the visit…"}
        </p>
      </div>
    );
  }

  const L = state.list;
  const checks = state.checks || {};
  const notes = state.notes || [];
  const all = L.groups.flatMap((g) => g.items);
  const done = all.filter((i) => checks[i.id]).length;
  const noteProps = {
    notes, setDraft, onSend: send,
    onOpen: (id) => setOpen((s) => new Set(s).add(id)),
  };

  const after = L.date && L.date < todayStr();
  const item = (it) => {
    const c = checks[it.id];
    return (
      <div key={it.id} className="vt-item" data-done={c ? "1" : "0"}>
        <div className="vt-row">
          <button className="vt-box" aria-label={(c ? "Uncheck " : "Check ") + it.title} onClick={() => toggle(it.id)}>{c ? "✓" : ""}</button>
          <div>
            <div className="vt-it-title">{it.title}</div>
            {it.detail && <div className="vt-it-detail">{it.detail}</div>}
            {c && <div className="vt-by">✓ <Person name={c.who} />{fmt(c.at)}</div>}
          </div>
        </div>
        <Notes {...noteProps} itemId={it.id} open={open.has(it.id)} draft={drafts[listId + it.id]} />
      </div>
    );
  };
  const counter = (items) => {
    const n = items.filter((i) => checks[i.id]).length;
    return <div className="vt-count" data-full={n === items.length ? "1" : "0"}>{n}/{items.length}</div>;
  };
  const groupCard = (g) => {
    const color = HORSE_COLOR[g.name];
    return (
      <section key={g.name} className="vt-card" style={color ? { "--hc": color } : undefined}>
        <div className="vt-card-h">
          <div>
            <h3>{color && <span className="vt-dot" />}{g.name}</h3>
            {g.tag && <span className="vt-tag">{g.tag}</span>}
            {g.meta && <div className="vt-meta">{g.meta}</div>}
          </div>
          {counter(g.items)}
        </div>
        {g.items.map(item)}
      </section>
    );
  };
  const sections = L.blocks
    ? L.blocks.map((b, i) => (b.type === "group"
      ? groupCard(L.groups.find((g) => g.name === b.name) || { name: b.name, items: [] })
      : <Block key={"k" + i} b={b} />))
    : L.sections
    ? L.sections.map((sec, si) => {
      const color = HORSE_COLOR[sec.name];
      const lead = sec.body.filter((b) => !b.after);
      const tail = sec.body.filter((b) => b.after);
      return (
        <section key={si} className={"vt-card" + (sec.items.length ? "" : " vt-info")} style={color ? { "--hc": color } : undefined}>
          {sec.name && (
            <div className="vt-card-h">
              <div><h3>{color && <span className="vt-dot" />}{sec.name}</h3></div>
              {sec.items.length > 0 && counter(sec.items)}
            </div>
          )}
          {lead.length > 0 && <div className={"vt-info-body" + (sec.name ? "" : " vt-info-top")}><Body blocks={lead} /></div>}
          {sec.items.map(item)}
          {tail.length > 0 && <div className="vt-info-body vt-info-top"><Body blocks={tail} /></div>}
        </section>
      );
    })
    : (
      <>
        {(L.blocks_before || []).map((b, i) => <Block key={"bb" + i} b={b} />)}
        {(L.info_before || []).map((s, i) => <InfoSection key={"b" + i} s={s} />)}
        {L.groups.map((g) => {
          const color = HORSE_COLOR[g.name];
          return (
            <section key={g.name} className="vt-card" style={color ? { "--hc": color } : undefined}>
              <div className="vt-card-h">
                <div>
                  <h3>{color && <span className="vt-dot" />}{g.name}</h3>
                  {g.tag && <span className="vt-tag">{g.tag}</span>}
                  {g.meta && <div className="vt-meta">{g.meta}</div>}
                </div>
                {counter(g.items)}
              </div>
              {g.items.map(item)}
            </section>
          );
        })}
        {(L.info_after || []).map((s, i) => <InfoSection key={"a" + i} s={s} />)}
        {(L.blocks_after || []).map((b, i) => <Block key={"ba" + i} b={b} />)}
      </>
    );
  const general = (
    <section className="vt-card vt-general">
      <div className="vt-card-h"><div><h3>{L.general_label || "General notes"}</h3><div className="vt-meta">Findings, decisions, who's doing what and when</div></div></div>
      <Notes {...noteProps} itemId={GENERAL} always draft={drafts[listId + GENERAL]} />
    </section>
  );
  const summary = (
    <Summary L={L} checks={checks} notes={notes} posts={state.posts} sync={state.sync} copied={sumCopied} posting={posting}
      onSort={who === "Meghann" && L.task_id && state.sync && notes.length > 0 ? () => setSorting(true) : null}
      onCopy={copySummary} onPost={postSummary} />
  );

  return (
    <div className="vt-wrap">
      {visits.length > 1 && (() => {
        // Upcoming = today or later (by the appointment's day, not its ClickUp
        // status), soonest first. Past ones hide behind a toggle, newest first.
        const today = todayStr();
        const up = visits.filter((v) => (v.date || "") >= today).sort(soonest);
        const past = visits.filter((v) => (v.date || "") < today);
        const onPast = past.some((v) => v.list_id === listId);
        const shown = showPast || onPast ? [...up, ...past] : up;
        return (
          <div className="vt-visits">
            {shown.map((v) => (
              <button key={v.list_id} className="chip" data-on={v.list_id === listId ? "1" : "0"}
                data-past={(v.date || "") < today ? "1" : "0"}
                onClick={() => { setListId(v.list_id); window.scrollTo(0, 0); }}>
                {v.title}
              </button>
            ))}
            {past.length > 0 && !onPast && (
              <button className="vt-pasttoggle" onClick={() => setShowPast((x) => !x)}>
                {showPast ? "Hide past" : `Show past (${past.length})`}
              </button>
            )}
          </div>
        );
      })()}

      <div className="vt-head">
        {L.eyebrow && <div className="vt-eyebrow">{L.eyebrow}</div>}
        <h2 className="vt-title">{L.heading || L.title}</h2>
        {L.subtitle && <p className="vt-intro">{L.subtitle}</p>}
        {(L.sublines || []).map((t, i) => <p key={i} className="vt-intro"><Rich text={t} /></p>)}
      </div>

      {L.header && (
        <div className="vt-banner" style={{ background: L.header.color || "var(--galv)" }}>
          {(L.header.lines || []).map((ln, i) => <p key={i}><Rich text={ln} /></p>)}
        </div>
      )}

      <div className="vt-status">
        <span>● {done} of {all.length} done</span>
        <button className="vt-share" onClick={share}>{copied ? "Link copied" : "Share this visit"}</button>
      </div>

      <div className="vt-who" data-needed={who ? "0" : "1"}>
        <span>I am:</span>
        {people.map((p) => (
          <button key={p} className="chip" data-on={p === who ? "1" : "0"} onClick={() => pick(p)}><Person name={p} plain />{p}</button>
        ))}
      </div>
      {err && <div className="vt-err">{err}</div>}
      {sorting && <VisitSort base={base} onClose={() => setSorting(false)} />}

      {after ? (
        <>
          {summary}
          {general}
          <details className="vt-prep">
            <summary>Prep notes and checklist ({done} of {all.length} done)</summary>
            {sections}
            <Media media={L.media} />
          </details>
        </>
      ) : (
        <>
          {sections}
          <Media media={L.media} />
          {general}
          {(done > 0 || notes.length > 0) && summary}
        </>
      )}
    </div>
  );
}
