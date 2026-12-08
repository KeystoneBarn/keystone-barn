/*
  Vet tab: vet-visit checklists, newest first, each with its own link
  (#vet/<list id>) so one visit can be texted to the vet.

  Visits (/api/vet → visits):
  * Brain's vet docs in the ClickUp Health Log (backend/vet_live.py), list id
    "vet-<doc id>": one card per horse.
  * JSON visits in backend/checklists/<id>.json marked "vet": true, for a
    hand-written prep sheet (e.g. mickey-2026-12-08): optional coloured
    header, info sections before/after the checklist, own list of names.
  Ticks and notes are saved on the site (not in ClickUp) by the shared
  checklist API (backend/checklist.py), separately for each visit.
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
  const [visits, setVisits] = useState(null);
  const [listId, setListId] = useState(visitFromHash);
  const [state, setState] = useState(null); // { list, people, checks, notes }
  const [failed, setFailed] = useState(false);
  const [me, setMe] = useState(() => { try { return localStorage.getItem(WHO_KEY); } catch { return null; } });
  const [err, setErr] = useState("");
  const [open, setOpen] = useState(() => new Set());
  const [drafts, setDrafts] = useState({});
  const [copied, setCopied] = useState(false);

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
    if (!listId || (!visits.some((v) => v.list_id === listId) && !state)) {
      const first = visits[0].list_id;
      if (!listId || listId !== first) setListId(first);
    }
  }, [visits, listId, state]);

  // Keep the visit in the address so the link opens straight to it.
  useEffect(() => {
    if (listId && visitFromHash() !== listId) {
      window.history.replaceState(null, "", "#vet/" + encodeURIComponent(listId));
    }
  }, [listId]);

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
    setState(null);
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
    const url = `${window.location.origin}/#vet/${encodeURIComponent(listId)}`;
    try {
      if (navigator.share) await navigator.share({ title: state?.list?.title, url });
      else { await navigator.clipboard.writeText(url); setCopied(true); setTimeout(() => setCopied(false), 2500); }
    } catch { /* share sheet closed */ }
  };

  if (!visits || !state) {
    return (
      <div className="vt-wrap">
        <p className="hx-empty">
          {failed
            ? "No vet visit right now. Before the next visit, ask Brain to write one as a doc in the Horse Health Log with “Vet” in the name."
            : "Loading the vet visit…"}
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

  return (
    <div className="vt-wrap">
      {visits.length > 1 && (
        <div className="vt-visits">
          {visits.map((v) => (
            <button key={v.list_id} className="chip" data-on={v.list_id === listId ? "1" : "0"}
              onClick={() => { setListId(v.list_id); window.scrollTo(0, 0); }}>
              {v.title}
            </button>
          ))}
        </div>
      )}

      <div className="vt-head">
        {L.eyebrow && <div className="vt-eyebrow">{L.eyebrow}</div>}
        <h2 className="vt-title">{L.title}</h2>
        {L.subtitle && <p className="vt-intro">{L.subtitle}</p>}
      </div>

      {L.header && (
        <div className="vt-banner" style={{ background: L.header.color || "var(--galv)" }}>
          {(L.header.lines || []).map((ln, i) => <p key={i}><Rich text={ln} /></p>)}
        </div>
      )}

      <div className="vt-status">
        <span>● {done} of {all.length} done</span>
        <button className="vt-share" onClick={share}>{copied ? "Link copied" : "Share link for the vet"}</button>
      </div>

      <div className="vt-who" data-needed={who ? "0" : "1"}>
        <span>I am:</span>
        {people.map((p) => (
          <button key={p} className="chip" data-on={p === who ? "1" : "0"} onClick={() => pick(p)}>{p}</button>
        ))}
      </div>
      {err && <div className="vt-err">{err}</div>}

      {(L.info_before || []).map((s, i) => <InfoSection key={"b" + i} s={s} />)}

      {L.groups.map((g) => {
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
                  <Notes {...noteProps} itemId={it.id} open={open.has(it.id)} draft={drafts[listId + it.id]} />
                </div>
              );
            })}
          </section>
        );
      })}

      {(L.info_after || []).map((s, i) => <InfoSection key={"a" + i} s={s} />)}

      <section className="vt-card vt-general">
        <div className="vt-card-h"><div><h3>{L.general_label || "General notes"}</h3><div className="vt-meta">Findings, decisions, who's doing what and when</div></div></div>
        <Notes {...noteProps} itemId={GENERAL} always draft={drafts[listId + GENERAL]} />
      </section>
    </div>
  );
}
