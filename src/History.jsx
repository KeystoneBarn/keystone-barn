/*
  History tab: what happened at the barn, three ways in.

  * Feed: newest first, grouped by day, Barncat/Instagram style.
  * Calendar: a month grid with a dot per horse that had something that day;
    tap a day for its posts. For when you know the date.
  * Search: words across titles, text, replies and names.
  A horse row on top filters all three.

  Posts come from /api/history (backend/history_live.py): the 📰 Barn Feed list
  (filed from the Fjord Team group text by the barn-feed-filer task on
  Meghann's Mac) plus the Health Log and Training Log. Nothing here writes.
*/
import { useEffect, useMemo, useState } from "react";
import { HORSE_COLOR } from "./data";
import "./history.css";

const API = (typeof import.meta !== "undefined" && import.meta.env && import.meta.env.DEV)
  ? "http://localhost:8000"
  : "";

const SOURCE_LABEL = { feed: "Group text", health: "Health Log", training: "Training Log" };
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
const timeLabel = (ms) => new Date(ms).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });
const color = (horse) => (horse && HORSE_COLOR[horse]) || "#5B6236";

function useHistory() {
  const [state, setState] = useState({ loading: true, posts: [], live: false, error: null });
  useEffect(() => {
    let alive = true;
    fetch(API + "/api/history")
      .then((r) => (r.ok ? r.json() : Promise.reject(new Error("HTTP " + r.status))))
      .then((d) => alive && setState({ loading: false, posts: d.posts || [], live: !!d.live, error: d.error }))
      .catch((e) => alive && setState({ loading: false, posts: [], live: false, error: String(e.message || e) }));
    return () => { alive = false; };
  }, []);
  return state;
}

function Avatar({ horse }) {
  return (
    <span className="hi-av" style={{ background: color(horse) }} aria-hidden="true">
      {horse ? horse[0] : "K"}
    </span>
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
  return (
    <article className="hi-post" data-check={p.check ? "1" : "0"}>
      <header className="hi-post-head">
        <Avatar horse={p.horse} />
        <div className="hi-post-who">
          <div className="hi-post-title"><Highlight text={p.horse && !p.title.startsWith(p.horse) ? `${p.horse} · ${p.title}` : p.title} q={q} /></div>
          <div className="hi-post-meta">
            {timeLabel(p.when)}{p.by ? ` · ${p.by}` : ""} · {SOURCE_LABEL[p.source] || p.source}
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
      {p.replies.length > 0 && (
        <div className="hi-replies">
          {p.replies.map((r, i) => (
            <p key={i}><b>{r.who}:</b> <Highlight text={r.text} q={q} /></p>
          ))}
        </div>
      )}
      {p.check && <p className="hi-check">Not sure which horse. Meghann will check.</p>}
      <footer className="hi-foot">
        {p.tags.map((t) => <span key={t} className="hi-tag">#{t}</span>)}
        {p.videos > 0 && <span className="hi-vid">▶ {p.videos} video{p.videos > 1 ? "s" : ""} in the group text</span>}
        {p.reactions && <span className="hi-react">{p.reactions}</span>}
      </footer>
    </article>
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

const VIEWS = [["feed", "Feed"], ["calendar", "Calendar"], ["search", "Search"]];

export default function History() {
  const { loading, posts, live, error } = useHistory();
  const [view, setView] = useState("feed");
  const [horse, setHorse] = useState(null);
  const [q, setQ] = useState("");
  const [onlyPhotos, setOnlyPhotos] = useState(false);
  const [box, setBox] = useState(null);
  const [shown, setShown] = useState(60);

  const horses = useMemo(() => {
    const count = {};
    for (const p of posts) if (p.horse) count[p.horse] = (count[p.horse] || 0) + 1;
    return Object.keys(count).sort();
  }, [posts]);
  const mine = useMemo(() => (horse ? posts.filter((p) => p.horse === horse) : posts), [posts, horse]);
  const found = useMemo(() => {
    const s = q.trim().toLowerCase();
    return mine.filter((p) => (!onlyPhotos || p.photos.length) && (!s || [p.title, p.text, p.by, p.horse, ...p.tags, ...p.replies.flatMap((r) => [r.who, r.text])]
      .some((x) => String(x || "").toLowerCase().includes(s))));
  }, [mine, q, onlyPhotos]);
  const onPhoto = (photos, index) => setBox({ photos, index });

  return (
    <div className="hi-wrap">
      <div className="hi-top">
        <h2 className="hi-h">History</h2>
        <div className="hi-views" role="tablist">
          {VIEWS.map(([id, label]) => (
            <button key={id} role="tab" aria-selected={view === id} className="hi-view" data-on={view === id ? "1" : "0"} onClick={() => setView(id)}>{label}</button>
          ))}
        </div>
      </div>

      <div className="hi-horses">
        <button className="hi-hchip" data-on={!horse ? "1" : "0"} onClick={() => setHorse(null)}>All</button>
        {horses.map((h) => (
          <button key={h} className="hi-hchip" data-on={horse === h ? "1" : "0"} onClick={() => setHorse(horse === h ? null : h)}>
            <i style={{ background: color(h) }} />{h}
          </button>
        ))}
      </div>

      {loading && <p className="hi-empty">Loading the barn's history…</p>}
      {!loading && !live && (
        <p className="hi-err">Can't reach ClickUp right now, so History is empty. Try again in a few minutes.{error ? ` (${error})` : ""}</p>
      )}

      {!loading && live && view === "feed" && (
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

      {box && <Lightbox photos={box.photos} index={box.index} onClose={() => setBox(null)} />}
    </div>
  );
}
