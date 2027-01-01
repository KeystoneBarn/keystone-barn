/*
  "Needs your OK" on the History tab (Meghann, 2027-01-01). One card per message, one line
  per piece of it, one OK for the card. Nothing goes in the Health Log before that.
  Saved by backend/history_review.py; the suggestions come from the barn-feed-filer task.

  For each line: where I think it goes, any other open record, a new entry, a to-do,
  "Something else" (she says what's wrong and it comes back redone), Later, or Don't file.
*/
import { useEffect, useState } from "react";
import { HORSE_COLOR } from "./data";
import "./historyReview.css";

const LATER_KEY = "kb-review-later";
const laters = () => { try { return JSON.parse(localStorage.getItem(LATER_KEY)) || {}; } catch { return {}; } };
const keepLaters = (x) => { try { localStorage.setItem(LATER_KEY, JSON.stringify(x)); } catch { /* private mode */ } };
const nice = (day) => new Date(day + "T12:00").toLocaleDateString("en-US", { month: "short", day: "numeric" });
const bare = (name, horse) => (horse && name?.startsWith(horse + ":") ? name.slice(horse.length + 1).trim() : name || "");

const first = (p) => (p.kind === "ask" ? "tell" : p.kind === "add" ? "add:" + p.task_id : p.kind);

/* [[value, words]]: my suggestion first, then everywhere else it could go. */
function places(p, records) {
  if (p.kind === "ask") return [["tell", "Answer"], ["later", "Later"], ["skip", "No answer needed"]];
  const seen = new Set(), out = [];
  const put = (v, words) => { if (!seen.has(v)) { seen.add(v); out.push([v, words]); } };
  if (p.kind === "add") put(first(p), `Add to: ${bare(p.task_name, p.horse) || "the record I picked"}`);
  if (p.kind === "job") put("job", p.where);
  if (p.kind === "todo") put("todo", "To-do for me");
  if (p.kind === "new") put("new", "New health entry");
  if (p.horse) {
    for (const r of p.rides) put("add:" + r.id, `Add to that day's session: ${bare(r.name, p.horse)}`);
    for (const r of records[p.horse] || []) put("add:" + r.id, `Add to: ${r.name}`);
    put("new", "New health entry");
  }
  put("todo", "To-do for me");
  put("tell", "Something else…");
  put("later", "Later");
  put("skip", "Don't file");
  return out;
}

const SOON = "within about 2 hours, 7 AM to 9 PM";
const DONE = { filed: "Filed", approved: `OK'd. This one gets written ${SOON}`, skipped: "Not filed. It stays on History", told: `Sent. It comes back here redone ${SOON}`, answered: `Sent. I'll use your answer ${SOON}` };

function Piece({ p, pick, set, records, busy, back }) {
  const id = `hr-${p.id}`, later = pick.to === "later";
  const full = (places(p, records).find(([v]) => v === pick.to) || ["", ""])[1];      // the box cuts long names off
  if (p.state !== "waiting") return (
    <div className="hr-piece" data-done="1">
      <b>{p.what}</b>
      <p role="status">{DONE[p.kind === "ask" && p.state === "told" ? "answered" : p.state]}{p.state === "filed" && p.name ? `: ${p.name}` : ""}.
        {(p.state === "skipped" || p.state === "told") && <button className="hi-link" disabled={busy} onClick={back}>Undo</button>}</p>
      {p.state === "told" && p.words && <p className="hr-said">You said: {p.words}</p>}
    </div>
  );
  return (
    <div className="hr-piece" data-off={later || pick.to === "skip" ? "1" : "0"}>
      <label htmlFor={id}><b>{p.what}</b></label>
      {p.words && <p className="hr-said">You said: {p.words}. Here it is again.</p>}
      <select id={id} value={pick.to} disabled={busy} onChange={(e) => set({ to: e.target.value, err: "" })}>
        {places(p, records).map(([v, t]) => <option key={v} value={v}>{t}</option>)}
      </select>
      {pick.to.startsWith("add:") && full.length > 34 && <p className="hr-full">{full}</p>}
      {pick.to === "tell" && (
        <textarea rows={3} value={pick.words} disabled={busy} aria-label={p.kind === "ask" ? "Your answer" : "What should I do with this?"} maxLength={4000}
          placeholder={p.kind === "ask" ? "Your answer" : "Tell me what's different, or add what I don't know. Like: this is about her saddle, not soreness."}
          onChange={(e) => set({ words: e.target.value, err: "" })} />
      )}
      {p.kind !== "ask" && !later && !["tell", "skip"].includes(pick.to) && (
        <details><summary>See or change the exact words</summary>
          <textarea rows={Math.min(12, Math.ceil(pick.text.length / 42) + 1)} value={pick.text} disabled={busy} aria-label="Exact words to file" maxLength={8000} onChange={(e) => set({ text: e.target.value, err: "" })} />
        </details>
      )}
      {pick.err && <p className="hr-err" role="alert">{pick.err}</p>}
    </div>
  );
}

function Card({ c, records, post, onPhoto, call, changed }) {
  const start = () => { const l = laters(); return Object.fromEntries(c.pieces.map((p) => [p.id, { to: l[p.id] === p.v ? "later" : first(p), text: p.text || "", words: "", err: "" }])); };
  const [picks, setPicks] = useState(start);
  const [pieces, setPieces] = useState(c.pieces);
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState("");
  const set = (id, x) => { setNote(""); setPicks((a) => ({ ...a, [id]: { ...a[id], ...x } })); };
  const put = (id, x) => setPieces((a) => a.map((p) => (p.id === id ? { ...p, ...x } : p)));
  const waiting = pieces.filter((p) => p.state === "waiting");
  const todo = waiting.filter((p) => picks[p.id].to !== "later");

  const send = async (all) => {
    setBusy(true); setNote("");
    const l = laters();
    for (const p of waiting) {
      const k = picks[p.id], to = all || k.to;
      if (to === "later") { l[p.id] = p.v; continue; }
      delete l[p.id];
      if (to === "tell" && !k.words.trim()) { set(p.id, { err: p.kind === "ask" ? "Write your answer, or pick Later." : "Write what you want me to do, or pick Later." }); continue; }
      const body = to === "skip" ? { do: "skip" } : to === "tell" ? { do: "tell", words: k.words }
        : { do: "file", text: k.text, kind: to.split(":")[0], task_id: to.startsWith("add:") ? to.slice(4) : null };
      try {
        const r = await call("/" + p.id, { v: p.v, ...body });
        put(p.id, { state: r.state, name: r.name, ...(to === "tell" ? { words: k.words } : {}) });
      } catch (e) { set(p.id, { err: e.message }); }
    }
    keepLaters(l);
    if (!todo.length && !all) setNote("Saved for later. It stays on this list.");
    setBusy(false); changed();
  };
  const back = async (p) => {
    setBusy(true);
    try { await call("/" + p.id, { v: p.v, do: "back" }); put(p.id, { state: "waiting" }); } catch (e) { setNote(e.message); }
    setBusy(false); changed();
  };
  const horses = [...new Set(pieces.map((p) => p.horse).filter(Boolean))];
  const files = todo.some((p) => !["tell", "skip"].includes(picks[p.id].to));
  return (
    <article className="hr-card" style={{ "--hc": HORSE_COLOR[horses[0]] || "#5B6236" }}>
      <h3>{horses.join(", ") || "The barn"}</h3>
      <p className="hr-meta">{c.who} · {nice(c.day)} · {c.via}</p>
      <p className="hr-text">{c.said}</p>
      {post?.photos?.length > 0 && <div className="hr-photos">{post.photos.map((u, i) => <button key={u} onClick={() => onPhoto(post.photos, i)} aria-label={`Open photo ${i + 1}`}><img src={call.base + u} alt="" loading="lazy" /></button>)}</div>}
      <h4>{pieces.some((p) => p.kind !== "ask") ? "Where this goes" : "I need to know"}</h4>
      {pieces.map((p) => <Piece key={p.id} p={p} pick={picks[p.id]} set={(x) => set(p.id, x)} records={records} busy={busy} back={() => back(p)} />)}
      {waiting.length > 0 && (
        <div className="hr-foot">
          <button className="hr-ok" disabled={busy} onClick={() => send()}>{busy ? "Saving…" : files ? "OK, file it" : todo.length ? "OK" : "Keep for later"}</button>
          {waiting.some((p) => p.kind !== "ask") && waiting.length > 1 && <button className="hi-link" disabled={busy} onClick={() => send("skip")}>File nothing</button>}
        </div>
      )}
      {note && <p className="hr-note" role="status">{note}</p>}
    </article>
  );
}

export default function HistoryReview({ api, pin, posts, onPhoto, onCount, onFiled, wrongPin }) {
  const [d, setD] = useState(null);
  const [err, setErr] = useState("");
  const call = async (path, body) => {
    const r = await fetch(api + "/api/history/review" + path, body ? { method: "POST", headers: { "Content-Type": "application/json", "X-Pin": pin }, body: JSON.stringify(body) } : { headers: { "X-Pin": pin }, cache: "no-store" })
      .catch(() => { throw new Error("No connection. Nothing was lost; try again."); });
    const j = await r.json().catch(() => ({}));
    if (r.status === 401) wrongPin();
    if (!r.ok) throw new Error(typeof j.detail === "string" ? j.detail : "It didn't save. Try again.");
    return j;
  };
  call.base = api;
  const load = () => {
    setErr("");
    call("").then((j) => {
      const l = laters(), put = (c) => c.pieces.filter((p) => p.state === "waiting").every((p) => l[p.id] === p.v);      // later ones, and ones I'm redoing, go last
      setD({ ...j, cards: [...j.cards.filter((c) => !put(c)), ...j.cards.filter(put)] });
    }).catch((e) => setErr(e.message));
  };
  useEffect(load, [pin]); // eslint-disable-line react-hooks/exhaustive-deps
  if (err) return <p className="hi-err">{err} <button className="hi-link" onClick={load}>Try again</button></p>;
  if (!d) return <p className="hi-empty">Getting your list…</p>;
  return (
    <div className="hr">
      {d.error && <p className="hi-err">{d.error}</p>}
      {!d.cards.length && <p className="hi-empty">Nothing needs your OK. You're caught up.</p>}
      {d.cards.map((c) => <Card key={c.id} c={c} records={d.records} post={posts.find((p) => p.id === c.post_id)} onPhoto={onPhoto} call={call} changed={() => { onCount(); onFiled(); }} />)}
    </div>
  );
}
