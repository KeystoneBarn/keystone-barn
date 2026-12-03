/*
  Vet tab: the agenda for the next vet visit, one card per horse.

  Content: the newest "vet" doc in the ClickUp Horse Health Log, which Brain
  writes before each visit (backend/vet_live.py, /api/vet).
  Ticks and notes: saved on the site, not in ClickUp, through the shared
  checklist API (backend/checklist.py) under list id "vet-<doc id>", so every
  visit starts clean and the vet can use the same list at /checklist/vet-<id>.
*/
import { useCallback, useEffect, useState } from "react";
import { HORSE_COLOR } from "./data";
import "./vet.css";

const API = (typeof import.meta !== "undefined" && import.meta.env && import.meta.env.DEV)
  ? "http://localhost:8000"
  : "";
const WHO_KEY = "kb-checklist-who"; // same key as the standalone checklist page
const GENERAL = "_general";

const fmt = (ts) => new Date(ts * 1000).toLocaleString([], { weekday: "short", hour: "numeric", minute: "2-digit" });

function Notes({ itemId, notes, open, onOpen, draft, setDraft, onSend, always }) {
  const mine = notes.filter((n) => n.item_id === itemId);
  return (
    <div className="vt-notes">
      {mine.map((n) => (
        <div key={n.id} className="vt-note">
          {n.text}
          <small>{n.who} · {fmt(n.at)}</small>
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

export default function Vet() {
  const [agenda, setAgenda] = useState(null);
  const [state, setState] = useState(null); // { people, checks, notes }
  const [failed, setFailed] = useState(false);
  const [me, setMe] = useState(() => { try { return localStorage.getItem(WHO_KEY); } catch { return null; } });
  const [err, setErr] = useState("");
  const [open, setOpen] = useState(() => new Set());
  const [drafts, setDrafts] = useState({});
  const [copied, setCopied] = useState(false);

  // Agenda: refresh every 5 minutes (the server re-reads ClickUp every 5).
  useEffect(() => {
    let alive = true;
    const load = () => fetch(API + "/api/vet", { cache: "no-store" })
      .then((r) => (r.ok ? r.json() : null))
      .then((d) => { if (!alive) return; if (d?.agenda) { setAgenda(d.agenda); setFailed(false); } else setFailed(true); })
      .catch(() => alive && setFailed(true));
    load();
    const id = setInterval(load, 5 * 60_000);
    return () => { alive = false; clearInterval(id); };
  }, []);

  const listId = agenda?.list_id;
  const base = listId ? `${API}/api/checklists/${encodeURIComponent(listId)}` : null;

  const loadState = useCallback(() => {
    if (!base) return Promise.resolve();
    return fetch(base, { cache: "no-store" })
      .then((r) => (r.ok ? r.json() : null))
      .then((d) => { if (d) setState(d); })
      .catch(() => {});
  }, [base]);

  // Ticks and notes: every 5 seconds while the tab is visible.
  useEffect(() => {
    if (!base) return undefined;
    loadState();
    const id = setInterval(() => { if (!document.hidden && document.activeElement?.tagName !== "TEXTAREA") loadState(); }, 5000);
    return () => clearInterval(id);
  }, [base, loadState]);

  const pick = (p) => { setMe(p); try { localStorage.setItem(WHO_KEY, p); } catch { /* private mode */ } setErr(""); };
  const needMe = () => {
    if (me) return true;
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
    try { await post("/check", { item_id: id, done: !state?.checks?.[id], who: me }); setErr(""); await loadState(); }
    catch (e) { setErr(e.message); }
  };
  const setDraft = (id, v) => setDrafts((d) => ({ ...d, [id]: v }));
  const send = async (id) => {
    if (!needMe()) return;
    const text = (drafts[id] || "").trim();
    if (!text) return;
    try {
      await post("/notes", { item_id: id, who: me, text });
      setDrafts((d) => ({ ...d, [id]: "" }));
      setOpen((s) => { const n = new Set(s); n.delete(id); return n; });
      setErr(""); await loadState();
    } catch (e) { setErr(e.message); }
  };
  const share = async () => {
    const url = `${window.location.origin}/checklist/${listId}`;
    try {
      if (navigator.share) await navigator.share({ title: agenda.title, url });
      else { await navigator.clipboard.writeText(url); setCopied(true); setTimeout(() => setCopied(false), 2500); }
    } catch { /* share sheet closed */ }
  };

  if (!agenda) {
    return (
      <div className="vt-wrap">
        <p className="hx-empty">
          {failed
            ? "No vet agenda right now. Before the next visit, ask Brain to write one as a doc in the Horse Health Log with “Vet” in the name."
            : "Loading the vet agenda…"}
        </p>
      </div>
    );
  }

  const checks = state?.checks || {};
  const notes = state?.notes || [];
  const all = agenda.groups.flatMap((g) => g.items);
  const done = all.filter((i) => checks[i.id]).length;
  const noteProps = {
    notes, setDraft, onSend: send,
    onOpen: (id) => setOpen((s) => new Set(s).add(id)),
  };

  return (
    <div className="vt-wrap">
      <div className="vt-head">
        {agenda.eyebrow && <div className="vt-eyebrow">{agenda.eyebrow}</div>}
        <h2 className="vt-title">{agenda.title}</h2>
        {agenda.intro && <p className="vt-intro">{agenda.intro}</p>}
        <div className="vt-status">
          <span>● {done} of {all.length} done</span>
          <button className="vt-share" onClick={share}>{copied ? "Link copied" : "Share link for the vet"}</button>
        </div>
      </div>

      <div className="vt-who" data-needed={me ? "0" : "1"}>
        <span>I am:</span>
        {(state?.people || []).map((p) => (
          <button key={p} className="chip" data-on={p === me ? "1" : "0"} onClick={() => pick(p)}>{p}</button>
        ))}
      </div>
      {err && <div className="vt-err">{err}</div>}

      {agenda.groups.map((g) => {
        const n = g.items.filter((i) => checks[i.id]).length;
        const color = HORSE_COLOR[g.name];
        return (
          <section key={g.name} className="vt-card" style={color ? { "--hc": color } : undefined}>
            <div className="vt-card-h">
              <div>
                <h3>{color && <span className="vt-dot" />}{g.name}</h3>
                {g.tag && <span className="vt-tag">{g.tag}</span>}
                {g.meta && <div className="vt-meta">{g.meta}</div>}
              </div>
              <div className="vt-count" data-full={n === g.items.length ? "1" : "0"}>{n}/{g.items.length}</div>
            </div>
            {g.items.map((it) => {
              const c = checks[it.id];
              return (
                <div key={it.id} className="vt-item" data-done={c ? "1" : "0"}>
                  <div className="vt-row">
                    <button className="vt-box" aria-label={(c ? "Uncheck " : "Check ") + it.title} onClick={() => toggle(it.id)}>{c ? "✓" : ""}</button>
                    <div>
                      <div className="vt-it-title">{it.title}</div>
                      {it.detail && <div className="vt-it-detail">{it.detail}</div>}
                      {c && <div className="vt-by">✓ {c.who} · {fmt(c.at)}</div>}
                    </div>
                  </div>
                  <Notes {...noteProps} itemId={it.id} open={open.has(it.id)} draft={drafts[it.id]} />
                </div>
              );
            })}
          </section>
        );
      })}

      <section className="vt-card vt-general">
        <div className="vt-card-h"><div><h3>General notes</h3><div className="vt-meta">Findings, decisions, who's doing what and when</div></div></div>
        <Notes {...noteProps} itemId={GENERAL} always draft={drafts[GENERAL]} />
      </section>
    </div>
  );
}
