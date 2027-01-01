/*
  History tab: what happened at the barn, three ways in.

  * Timeline: newest first, grouped by day, Barncat/Instagram style.
  * Calendar: a month grid with a dot per horse that had something that day;
    tap a day for its posts. For when you know the date.
  * Search: words across titles, text, replies and names.
  A horse row on top filters all three.

  Posts come from /api/history (backend/history_live.py): the 📰 Barn Feed list
  (filed from the Fjord Team group text by the barn-feed-filer task on
  Meghann's Mac), the Health Log, the Training Log, and finished visits from the
  Visits tab. Nothing here writes.
*/
import { createContext, useContext, useEffect, useMemo, useState } from "react";
import { HORSE_COLOR } from "./data";
import logoIcon from "./img/keystone-barn-logo-icon.png";
import { People, Person } from "./Person";
import { WhoPicker } from "./TodayBox";
import { AttachBar, FileList } from "./Attach";
import { DayPick } from "./Observation";
import HistoryReview from "./HistoryReview";
import "./horseWeek.css";
import "./history.css";

const API = (typeof import.meta !== "undefined" && import.meta.env && import.meta.env.DEV)
  ? "http://localhost:8000"
  : "";

const SOURCE_LABEL = { feed: "Group text", health: "Health Log", training: "Training Log", visit: "Visit", note: "Barn site" };
const DAY_MS = 86400000;

const dayKey = (ms) => {
  const d = new Date(ms);
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
};
const dayLabel = (ms) => {
  const today = dayKey(Date.now());
  const k = dayKey(ms);
  if (k === today) return "Today";
  if (k === dayKey(Date.now() - DAY_MS)) return "Yesterday";
  return new Date(ms).toLocaleDateString([], { weekday: "long", month: "short", day: "numeric" });
};
// ClickUp stores a date with no time as exactly 4:00 AM; that's not a real time, so show none.
const timeLabel = (ms) => {
  const t = new Date(ms).toLocaleTimeString("en-US", { hour: "numeric", minute: "2-digit" });
  return /^4:00\sAM$/.test(t) ? "" : t;
};
const color = (horse) => (horse && HORSE_COLOR[horse]) || "#5B6236";

const fetchHistory = () => fetch(API + "/api/history")
  .then((r) => (r.ok ? r.json() : Promise.reject(new Error("HTTP " + r.status))));

function useHistory() {
  const [state, setState] = useState({ loading: true, posts: [], live: false, error: null, tagList: [] });
  useEffect(() => {
    let alive = true;
    fetchHistory()
      .then((d) => alive && setState({ loading: false, posts: d.posts || [], live: !!d.live, error: d.error, tagList: d.tag_list || [] }))
      .catch((e) => alive && setState({ loading: false, posts: [], live: false, error: String(e.message || e), tagList: [] }));
    return () => { alive = false; };
  }, []);
  // Tagging a horse can also settle "which horse?", so pick up the new name after a tag.
  const reload = () => fetchHistory().then((d) => d.posts && setState((s) => ({ ...s, posts: d.posts }))).catch(() => {});
  const setPostTags = (id, tags) => setState((s) => ({ ...s, posts: s.posts.map((p) => ((p.task_id || p.id) === id ? { ...p, tags } : p)) }));
  const setTagList = (tagList) => setState((s) => ({ ...s, tagList }));
  return { ...state, setPostTags, setTagList, reload };
}

// No horse on the post = the whole barn: show the barn logo, not a letter.
function Avatar({ horse }) {
  if (!horse) return <span className="hi-av hi-av-barn" aria-hidden="true"><img src={logoIcon} alt="" /></span>;
  return (
    <span className="hi-av" style={{ background: color(horse) }} aria-hidden="true">
      {horse[0]}
    </span>
  );
}

/* ------------------------------------------------------------ tags
   One fixed list (backend/tag_list.py). Anyone can put a listed tag on a post
   or take it off; only Meghann (site PIN) can add a new word to the list. */
const TagCtx = createContext(null);
const HORSE_BY_TAG = Object.fromEntries(Object.keys(HORSE_COLOR).map((h) => [h.toLowerCase(), h]));
const PIN_KEY = "kb-today-pin";

function TagChip({ t, onClick, on }) {
  const horse = HORSE_BY_TAG[t];
  return (
    <button className="hi-tag" data-on={on ? "1" : "0"} onClick={onClick}>
      {horse ? <><i style={{ background: color(horse) }} />{horse}</> : `#${t}`}
    </button>
  );
}

function TagPicker({ p, onClose }) {
  const ctx = useContext(TagCtx);
  const [busy, setBusy] = useState("");
  const [err, setErr] = useState("");
  const [word, setWord] = useState("");
  const toggle = async (t) => {
    if (t === p.own_tag) { setErr(`This one is about ${HORSE_BY_TAG[t]}, so that tag stays.`); return; }
    const on = !p.tags.includes(t);
    setBusy(t); setErr("");
    try {
      const r = await fetch(API + "/api/history/tag", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ id: p.task_id || p.id, tag: t, on }) });
      if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail || "Didn't save. Try again.");
      ctx.setPostTags(p.task_id || p.id, on ? [...p.tags, t] : p.tags.filter((x) => x !== t));
      if (HORSE_BY_TAG[t]) ctx.reload();
    } catch (e) { setErr(e.message); }
    setBusy("");
  };
  const addWord = async () => {
    let pin = ""; try { pin = sessionStorage.getItem(PIN_KEY) || ""; } catch { /* */ }
    if (!pin) pin = window.prompt("Only Meghann adds new tags. PIN:") || "";
    if (!pin) return;
    setErr("");
    const r = await fetch(API + "/api/tags", { method: "POST", headers: { "Content-Type": "application/json", "X-Pin": pin }, body: JSON.stringify({ tag: word }) });
    if (r.status === 401) { try { sessionStorage.removeItem(PIN_KEY); } catch { /* */ } setErr("Wrong PIN."); return; }
    const d = await r.json().catch(() => ({}));
    if (!r.ok) { setErr(d.detail || "Didn't save."); return; }
    try { sessionStorage.setItem(PIN_KEY, pin); } catch { /* */ }
    ctx.setTagList(d.tags);
    const t = word.trim().toLowerCase().replace(/^#/, "");
    setWord("");
    if (!p.tags.includes(t)) toggle(t);
  };
  const horses = ctx.tagList.filter((t) => HORSE_BY_TAG[t]);
  const rest = ctx.tagList.filter((t) => !HORSE_BY_TAG[t]);
  return (
    <div className="hi-picker">
      <div className="hi-picker-head"><b>Tags</b><button className="hi-link" onClick={onClose}>Done</button></div>
      {[horses, rest].map((group, i) => (
        <div key={i} className="hi-picker-row">
          {group.map((t) => <TagChip key={t} t={t} on={p.tags.includes(t)} onClick={() => !busy && toggle(t)} />)}
        </div>
      ))}
      <div className="hi-picker-new">
        <input value={word} onChange={(e) => setWord(e.target.value)} placeholder="New tag (Meghann only)" aria-label="New tag" />
        <button className="hi-link" disabled={!word.trim()} onClick={addWord}>Add</button>
      </div>
      {busy && <p className="hi-picker-note">Saving…</p>}
      {err && <p className="hi-picker-err">{err}</p>}
    </div>
  );
}

function Highlight({ text, q }) {
  if (!q) return text;
  const s = String(text || "");
  const i = s.toLowerCase().indexOf(q.toLowerCase());
  if (i < 0) return s;
  return <>{s.slice(0, i)}<mark>{s.slice(i, i + q.length)}</mark>{s.slice(i + q.length)}</>;
}

function Post({ p, q, onPhoto }) {
  const ctx = useContext(TagCtx);
  const [picking, setPicking] = useState(false);
  return (
    <article className="hi-post" data-check={p.check ? "1" : "0"}>
      <header className="hi-post-head">
        <Avatar horse={p.horse} />
        <div className="hi-post-who">
          <div className="hi-post-title"><Highlight text={p.horse && !p.title.includes(p.horse) ? `${p.horse} · ${p.title}` : p.title} q={q} /></div>
          <div className="hi-post-meta">
            <People names={p.by} />{[timeLabel(p.when), SOURCE_LABEL[p.source] || p.source].filter(Boolean).join(" · ")}
          </div>
        </div>
      </header>
      {p.photos.length > 0 && (
        <div className="hi-photos" data-n={Math.min(p.photos.length, 4)}>
          {p.photos.slice(0, 4).map((src, i) => (
            <button key={src} className="hi-photo" onClick={() => onPhoto(p.photos, i)} aria-label="Open photo">
              <img src={API + src} alt="" loading="lazy" />
              {i === 3 && p.photos.length > 4 && <span className="hi-more">+{p.photos.length - 4}</span>}
            </button>
          ))}
        </div>
      )}
      {p.text && <p className="hi-text"><Highlight text={p.text} q={q} /></p>}
      {p.files?.length > 0 && <div className="hi-files"><FileList files={p.files} /></div>}
      {p.replies.length > 0 && (
        <div className="hi-replies">
          {p.replies.map((r, i) => (
            <p key={i}><People names={r.who} /><Highlight text={r.text} q={q} /></p>
          ))}
        </div>
      )}
      {p.visit && <a className="hi-visit" href={`#visits/${p.visit}`}>Open visit ›</a>}
      {p.check && <p className="hi-check">Not sure which horse. Meghann will check.</p>}
      {p.source === "note" && p.tags.length > 0 && <footer className="hi-foot">{p.tags.map((t) => <TagChip key={t} t={t} onClick={() => ctx.showTag(t)} />)}</footer>}
      {p.source === "note" ? <NoteFoot p={p} /> : <footer className="hi-foot">
        {p.tags.map((t) => <TagChip key={t} t={t} onClick={() => ctx.showTag(t)} />)}
        <button className="hi-tag hi-tag-add" onClick={() => setPicking(!picking)} aria-label="Add or remove tags">+ tag</button>
        {p.videos > 0 && <span className="hi-vid">▶ {p.videos} video{p.videos > 1 ? "s" : ""} in the group text</span>}
        {p.reactions && <span className="hi-react">{p.reactions}</span>}
      </footer>}
      {ctx.pin && p.source !== "note" && <EditBar p={p} />}
      {picking && <TagPicker p={p} onClose={() => setPicking(false)} />}
    </article>
  );
}

/* ------------------------------------------------------------ notes box
   Paste a bunch of notes at once. They show here right away as one post; the
   barn-feed-filer task sorts them by horse later (backend/barn_notes.py). */
const NAME_KEY = "bb-author", DRAFT_KEY = "kb-notes-draft", FILES_KEY = "kb-notes-files", ABOUT_KEY = "kb-notes-about";
const stored = (k) => { try { return localStorage.getItem(k) || ""; } catch { return ""; } };
const store = (k, v) => { try { if (v) localStorage.setItem(k, v); else localStorage.removeItem(k); } catch { /* private mode */ } };

// Files of an unfinished note. The site clears ones nobody posted after a day, so don't offer older ones.
const draftFiles = () => { try { const d = JSON.parse(stored(FILES_KEY)); return Date.now() - d.at < 20 * 3600e3 ? d.files : []; } catch { return []; } };

function NotesBox({ onPosted }) {
  const [text, setText] = useState(() => stored(DRAFT_KEY));
  const [files, setFiles] = useState(draftFiles);
  const [adding, setAdding] = useState(false);
  const [open, setOpen] = useState(() => !!stored(DRAFT_KEY) || draftFiles().length > 0);
  const [who, setWho] = useState(() => stored(NAME_KEY));
  // The day and horses are optional, and part of the unfinished note like its words.
  const [about, setAbout] = useState(() => { try { return { day: "", horses: [], ...JSON.parse(stored(ABOUT_KEY)) }; } catch { return { day: "", horses: [] }; } });
  const tell = (x) => { const a = { ...about, ...x }; setAbout(a); store(ABOUT_KEY, a.day || a.horses.length ? JSON.stringify(a) : ""); };
  const [asking, setAsking] = useState(false);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState("");
  const change = (v) => { setText(v); store(DRAFT_KEY, v); };
  useEffect(() => { store(FILES_KEY, files.length ? JSON.stringify({ at: Date.now(), files }) : ""); }, [files]);
  const send = async (name) => {
    setBusy(true); setMsg("");
    try {
      const r = await fetch(API + "/api/history/notes", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ text, author: name, files: files.map((f) => f.id), day: about.day || null, horses: about.horses }) });
      if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail);
      change(""); setFiles([]); setOpen(false); tell({ day: "", horses: [] });
      setMsg(`Posted${about.day && about.day !== dayKey(Date.now()) ? ` under ${new Date(about.day + "T12:00").toLocaleDateString("en-US", { weekday: "short", month: "short", day: "numeric" })}` : ""}. It gets sorted by horse in the next couple of hours.`);
      onPosted();
    } catch (e) { setMsg((e instanceof TypeError ? "" : e.message) || "Didn't post. Your note is still here, so try again."); }
    setBusy(false);
  };
  if (!open) return (
    <div className="hi-notes-closed">
      <button className="hi-notes-open" onClick={() => { setMsg(""); setOpen(true); }}>+ Add barn notes</button>
      {msg && <p className="hi-notes-msg" role="status">{msg}</p>}
    </div>
  );
  return (
    <div className="hi-notes">
      <label htmlFor="hi-notes-text">Barn notes</label>
      <p>Put everything in at once, any horses. It shows here right away and gets sorted by horse later.</p>
      <textarea id="hi-notes-text" rows={6} maxLength={8000} value={text} onChange={(e) => change(e.target.value)}
        placeholder="Mickey's right hind was turning in more today. Clara rode Hugo and he looked soft." />
      <AttachBar files={files} onChange={setFiles} onBusy={setAdding} />
      <div className="hi-about"><b>Day it happened, if it's all one day</b><DayPick optional day={about.day} onPick={(day) => tell({ day })} /></div>
      <div className="hi-about"><b>Horses it's about, if you like</b>
        <div className="ob-days">{Object.keys(HORSE_COLOR).sort().map((h) => {
          const on = about.horses.includes(h);
          return <button key={h} type="button" className="ob-chip" data-on={on ? "1" : "0"} aria-pressed={on} onClick={() => tell({ horses: on ? about.horses.filter((x) => x !== h) : [...about.horses, h] })}><i style={{ background: color(h) }} />{h}</button>;
        })}</div>
      </div>
      {asking
        ? <WhoPicker title="Who are these from?" onPick={(n) => { store(NAME_KEY, n); setWho(n); setAsking(false); if (!who) send(n); }} onCancel={() => setAsking(false)} />
        : (
          <div className="hi-notes-row">
            <button className="hi-notes-post" disabled={busy || adding || !(text.trim() || files.length)} onClick={() => (who ? send(who) : setAsking(true))}>{busy ? "Posting…" : "Post"}</button>
            <button className="hi-link" disabled={adding} onClick={() => setOpen(false)}>Close</button>
            {who && <span>From <Person name={who} /> <button className="hi-link" onClick={() => setAsking(true)}>Change</button></span>}
          </div>
        )}
      {msg && <p className="hi-notes-msg" role="alert">{msg}</p>}
    </div>
  );
}

// Under a pasted post until it's sorted: what happens next, and a way to undo it.
function NoteFoot({ p }) {
  const ctx = useContext(TagCtx);
  const [err, setErr] = useState("");
  if (p.sorted) return <p className="hi-note-foot">{p.observation ? "Sorted. The finished post takes its place shortly." : "Sorted by horse. The separate posts take its place shortly."}</p>;
  const down = async () => {
    if (!window.confirm("Take this post down? It won't be sorted or saved to the horses' records.")) return;
    const r = await fetch(API + `/api/history/notes/${p.note_id}`, { method: "DELETE" }).catch(() => null);
    if (r && (r.ok || r.status === 404)) ctx.reload(); else setErr(" Didn't work. Try again.");
  };
  return <p className="hi-note-foot">{p.observation ? "The Health Log copy waits for Meghann's OK. " : "Not sorted by horse yet. "}<button className="hi-link" onClick={down}>Take down</button>{err}</p>;
}

/* ------------------------------------------------------------ edit and delete
   Meghann only (site PIN, checked by backend/history_edit.py on every call). */
const editCall = async (path, pin, method = "GET", body) => {
  const r = await fetch(API + "/api/history/edit" + path, {
    method, headers: { "X-Pin": pin, ...(body ? { "Content-Type": "application/json" } : {}) }, body: body && JSON.stringify(body),
  }).catch(() => { throw new Error("No connection. Try again."); });
  const d = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(d.detail || "Didn't work. Try again.");
  return d;
};
const RECORD = { health: "Health Log", training: "Training Log", visit: "visit" };

function EditBar({ p }) {
  const ctx = useContext(TagCtx);
  const [form, setForm] = useState(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const path = "/" + encodeURIComponent(p.id);
  const run = async (fn) => { setBusy(true); setErr(""); try { await fn(); } catch (e) { setErr(e.message); } setBusy(false); };
  const open = () => run(async () => { const d = await editCall(path, ctx.pin); setForm({ ...d, was_title: d.title, was_text: d.text }); });
  const save = () => run(async () => { await editCall(path, ctx.pin, "PUT", form); await ctx.reload(); setForm(null); });
  const del = () => {
    if (!window.confirm(p.source === "feed"
      ? "Delete this post? It moves to ClickUp's trash, where you can restore it for 30 days."
      : `Take this off the History tab? The ${RECORD[p.source]} record stays in ClickUp.`)) return;
    run(async () => { const d = await editCall(path, ctx.pin, "DELETE"); ctx.removed(p, d.undo); await ctx.reload(); });
  };
  if (form) return (
    <div className="hi-edit">
      <label>Title<input value={form.title} onChange={(e) => setForm({ ...form, title: e.target.value })} /></label>
      <label>Post<textarea rows={6} value={form.text} onChange={(e) => setForm({ ...form, text: e.target.value })} /></label>
      <div className="hi-edit-row">
        <button className="hi-notes-post" disabled={busy || !form.title.trim()} onClick={save}>{busy ? "Saving…" : "Save"}</button>
        <button className="hi-link" onClick={() => { setForm(null); setErr(""); }}>Cancel</button>
      </div>
      {err && <p className="hi-picker-err" role="alert">{err}</p>}
    </div>
  );
  return (
    <div className="hi-edit hi-edit-row">
      {(p.source === "feed" || p.source === "training") && <button className="hi-edit-btn" disabled={busy} onClick={open}>Edit</button>}
      <button className="hi-edit-btn" data-del="1" disabled={busy} onClick={del}>{p.source === "feed" ? "Delete" : "Take off History"}</button>
      {p.source === "health" && <span>To change a health record's wording, edit it in ClickUp.</span>}
      {err && <p className="hi-picker-err" role="alert">{err}</p>}
    </div>
  );
}

function DayList({ posts, q, onPhoto, empty }) {
  const groups = useMemo(() => {
    const out = [];
    for (const p of posts) {
      const k = dayKey(p.when);
      if (!out.length || out[out.length - 1].k !== k) out.push({ k, when: p.when, items: [] });
      out[out.length - 1].items.push(p);
    }
    return out;
  }, [posts]);
  if (!posts.length) return <p className="hi-empty">{empty}</p>;
  return groups.map((g) => (
    <section key={g.k} className="hi-day">
      <h3 className="hi-day-h">{dayLabel(g.when)}</h3>
      {g.items.map((p) => <Post key={p.id} p={p} q={q} onPhoto={onPhoto} />)}
    </section>
  ));
}

function Calendar({ posts, onPhoto }) {
  const [month, setMonth] = useState(() => { const d = new Date(); return new Date(d.getFullYear(), d.getMonth(), 1); });
  const [picked, setPicked] = useState(() => dayKey(Date.now()));
  const byDay = useMemo(() => {
    const m = {};
    for (const p of posts) (m[dayKey(p.when)] ||= []).push(p);
    return m;
  }, [posts]);
  const first = month.getDay();
  const days = new Date(month.getFullYear(), month.getMonth() + 1, 0).getDate();
  const cells = [...Array(first).fill(null), ...Array.from({ length: days }, (_, i) => i + 1)];
  const today = dayKey(Date.now());
  const shift = (n) => setMonth(new Date(month.getFullYear(), month.getMonth() + n, 1));
  const dayPosts = byDay[picked] || [];
  return (
    <>
      <div className="hi-cal">
        <div className="hi-cal-head">
          <button className="hi-cal-nav" onClick={() => shift(-1)} aria-label="Previous month">‹</button>
          <h3>{month.toLocaleDateString([], { month: "long", year: "numeric" })}</h3>
          <button className="hi-cal-nav" onClick={() => shift(1)} aria-label="Next month">›</button>
        </div>
        <div className="hi-cal-grid">
          {["S", "M", "T", "W", "T", "F", "S"].map((d, i) => <span key={i} className="hi-cal-dow">{d}</span>)}
          {cells.map((n, i) => {
            if (!n) return <span key={i} />;
            const k = dayKey(new Date(month.getFullYear(), month.getMonth(), n).getTime());
            const horses = [...new Set((byDay[k] || []).map((p) => p.horse))];
            return (
              <button key={i} className="hi-cal-day" data-on={k === picked ? "1" : "0"} data-today={k === today ? "1" : "0"}
                onClick={() => setPicked(k)} aria-label={`${n}: ${(byDay[k] || []).length} entries`}>
                <span>{n}</span>
                <span className="hi-cal-dots">
                  {horses.slice(0, 4).map((h) => <i key={h || "barn"} style={{ background: color(h) }} />)}
                </span>
              </button>
            );
          })}
        </div>
      </div>
      <DayList posts={dayPosts} onPhoto={onPhoto} empty="Nothing recorded that day." />
    </>
  );
}

function Lightbox({ photos, index, onClose }) {
  const [i, setI] = useState(index);
  useEffect(() => {
    const onKey = (e) => {
      if (e.key === "Escape") onClose();
      if (e.key === "ArrowRight") setI((x) => Math.min(photos.length - 1, x + 1));
      if (e.key === "ArrowLeft") setI((x) => Math.max(0, x - 1));
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [photos.length, onClose]);
  return (
    <div className="hi-lightbox" role="dialog" aria-label="Photo" onClick={onClose}>
      <img src={API + photos[i]} alt="" onClick={(e) => e.stopPropagation()} />
      {photos.length > 1 && <p className="hi-lb-count">{i + 1} of {photos.length} · tap outside to close</p>}
      {i > 0 && <button className="hi-lb-prev" onClick={(e) => { e.stopPropagation(); setI(i - 1); }} aria-label="Previous photo">‹</button>}
      {i < photos.length - 1 && <button className="hi-lb-next" onClick={(e) => { e.stopPropagation(); setI(i + 1); }} aria-label="Next photo">›</button>}
    </div>
  );
}

const VIEWS = [["feed", "Timeline"], ["calendar", "Calendar"], ["search", "Search"]];

export default function History() {
  const { loading, posts, live, error, tagList, setPostTags, setTagList, reload } = useHistory();
  const [tag, setTag] = useState(null);
  const [view, setView] = useState("feed");
  const [horse, setHorse] = useState(null);
  const [q, setQ] = useState("");
  const [onlyPhotos, setOnlyPhotos] = useState(false);
  const [box, setBox] = useState(null);
  const [shown, setShown] = useState(60);
  const [pin, setPin] = useState("");           // set = Meghann is editing
  const [gone, setGone] = useState(null);       // the post just taken off, for Undo
  const [okPin, setOkPin] = useState("");       // set = Meghann opened "Needs your OK"
  const [wait, setWait] = useState(0);
  const countWaiting = () => fetch(API + "/api/history/review/count").then((r) => r.json()).then((d) => setWait(d.count || 0)).catch(() => {});
  useEffect(() => { countWaiting(); }, []);
  const askPin = async (why) => {
    let p = ""; try { p = sessionStorage.getItem(PIN_KEY) || ""; } catch { /* */ }
    if (!p) p = window.prompt(why + " PIN:") || "";
    if (!p) return "";
    try { await editCall("", p); try { sessionStorage.setItem(PIN_KEY, p); } catch { /* */ } return p; }
    catch (e) { try { sessionStorage.removeItem(PIN_KEY); } catch { /* */ } window.alert(e.message); return ""; }
  };
  const startEditing = async () => { const p = await askPin("Only Meghann edits posts."); if (p) setPin(p); };
  const startReview = async () => { const p = await askPin("This list is Meghann's."); if (p) { setOkPin(p); window.scrollTo({ top: 0 }); } };
  const stopEditing = () => { setPin(""); setGone(null); try { sessionStorage.removeItem(PIN_KEY); } catch { /* */ } };
  const undo = async () => { try { await editCall(`/${encodeURIComponent(gone.p.id)}/undo`, pin, "POST"); setGone(null); reload(); } catch (e) { window.alert(e.message); } };

  const horses = useMemo(() => {
    const count = {};
    for (const p of posts) if (p.horse) count[p.horse] = (count[p.horse] || 0) + 1;
    return Object.keys(count).sort();
  }, [posts]);
  const mine = useMemo(() => posts.filter((p) =>
    (!horse || p.horse === horse || p.tags.includes(horse.toLowerCase())) && (!tag || p.tags.includes(tag))), [posts, horse, tag]);
  const showTag = (t) => { if (HORSE_BY_TAG[t]) { setHorse(HORSE_BY_TAG[t]); setTag(null); } else setTag(t); window.scrollTo({ top: 0, behavior: "smooth" }); };
  const found = useMemo(() => {
    const s = q.trim().toLowerCase();
    return mine.filter((p) => (!onlyPhotos || p.photos.length) && (!s || [p.title, p.text, p.by, p.horse, ...p.tags, ...p.replies.flatMap((r) => [r.who, r.text])]
      .some((x) => String(x || "").toLowerCase().includes(s))));
  }, [mine, q, onlyPhotos]);
  const onPhoto = (photos, index) => setBox({ photos, index });

  return (
    <TagCtx.Provider value={{ tagList, setPostTags, setTagList, reload, showTag, pin, removed: (p, canUndo) => setGone({ p, canUndo }) }}>
    <div className="hi-wrap">
      <div className="hi-top">
        <h2 className="hi-h">History</h2>
        <div className="hi-views" role="tablist">
          {VIEWS.map(([id, label]) => (
            <button key={id} role="tab" aria-selected={!okPin && view === id} className="hi-view" data-on={!okPin && view === id ? "1" : "0"} onClick={() => { setOkPin(""); setView(id); }}>{label}</button>
          ))}
        </div>
      </div>

      {(wait > 0 || okPin) && (
        <button className="hr-open" data-on={okPin ? "1" : "0"} onClick={() => (okPin ? setOkPin("") : startReview())}>{okPin ? "‹ Back to History" : `Needs your OK, Meghann (${wait})`}</button>
      )}
      {okPin && <HistoryReview api={API} pin={okPin} posts={posts} onPhoto={onPhoto} onCount={countWaiting} onFiled={reload}
        wrongPin={() => { setOkPin(""); try { sessionStorage.removeItem(PIN_KEY); } catch { /* */ } }} />}

      {!okPin && <>
      <NotesBox onPosted={() => { setView("feed"); setHorse(null); setTag(null); reload(); }} />

      <div className="hi-editing" data-on={pin ? "1" : "0"}>
        {pin ? <><span>Editing is on. Each post has its own buttons.</span><button className="hi-link" onClick={stopEditing}>Done</button></>
          : <button className="hi-link" onClick={startEditing}>Edit posts (Meghann)</button>}
      </div>
      {gone && (
        <p className="hi-gone" role="status">{gone.canUndo ? "Taken off History." : "Deleted."} “{gone.p.title}” {gone.canUndo && <button className="hi-link" onClick={undo}>Undo</button>}</p>
      )}

      <div className="hi-horses">
        <button className="hi-hchip" data-on={!horse ? "1" : "0"} onClick={() => setHorse(null)}>All</button>
        {horses.map((h) => (
          <button key={h} className="hi-hchip" data-on={horse === h ? "1" : "0"} onClick={() => setHorse(horse === h ? null : h)}>
            <i style={{ background: color(h) }} />{h}
          </button>
        ))}
      </div>

      {tag && (
        <div className="hi-tagbar">Showing <TagChip t={tag} on onClick={() => setTag(null)} /> <button className="hi-link" onClick={() => setTag(null)}>Show all</button></div>
      )}
      {loading && <p className="hi-empty">Loading the barn's history…</p>}
      {!loading && !live && (
        <p className="hi-err">Can't reach ClickUp right now, so older posts are missing. Try again in a few minutes.{error ? ` (${error})` : ""}</p>
      )}

      {!loading && (live || posts.length > 0) && view === "feed" && (
        <>
          <DayList posts={mine.slice(0, shown)} onPhoto={onPhoto} empty="Nothing recorded yet." />
          {mine.length > shown && <button className="hi-more-btn" onClick={() => setShown(shown + 60)}>Show older</button>}
        </>
      )}
      {!loading && live && view === "calendar" && <Calendar posts={mine} onPhoto={onPhoto} />}
      {!loading && live && view === "search" && (
        <>
          <div className="hi-search">
            <input type="search" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search: shoe, gabapentin, blanket…" aria-label="Search the barn's history" autoFocus />
            <label className="hi-photo-only"><input type="checkbox" checked={onlyPhotos} onChange={(e) => setOnlyPhotos(e.target.checked)} /> Has photos</label>
          </div>
          {(q.trim() || onlyPhotos)
            ? <><p className="hi-count">{found.length} found</p><DayList posts={found.slice(0, 100)} q={q.trim()} onPhoto={onPhoto} empty="Nothing matches." /></>
            : <p className="hi-empty">Type a word to search everything the barn has written down.</p>}
        </>
      )}

      </>}

      {box && <Lightbox photos={box.photos} index={box.index} onClose={() => setBox(null)} />}
    </div>
    </TagCtx.Provider>
  );
}
