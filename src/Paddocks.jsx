import { useState, useEffect, useRef } from "react";
import { PADDOCKS, PADDOCK_META, HORSE_COLOR, CONTACTS, ZONES, currentSpot, locationIdFor } from "./data";
import PaddockMap from "./PaddockMap";
import TrackMap from "./TrackMap";

// In dev (vite), hit localhost:8000. In production, same-origin (empty string).
const API = (typeof import.meta !== "undefined" && import.meta.env && import.meta.env.DEV) ? "http://localhost:8000" : "";
const LS_KEY = "kb-horse-locations";

const ALL_LOCATIONS = [
  ...PADDOCKS.map((p) => ({ id: "paddock-" + p.id, name: p.name, type: "paddock", corner: p.corner })),
  ...ZONES.map((z) => ({ id: "zone-" + z.name, name: z.name, type: z.type })),
];

// Fallback homes if the ClickUp profiles can't be read.
const INITIAL_ASSIGNMENTS = {};
PADDOCKS.forEach((p) => {
  p.horses.forEach((h) => { INITIAL_ASSIGNMENTS[h] = "paddock-" + p.id; });
});

// Saved spots that no longer exist (e.g. "pad-2" or "pad-3-4" from the older
// paddock layouts) fall back to the horse's home paddock.
const KNOWN_IDS = new Set(ALL_LOCATIONS.map((l) => l.id));
const clean = (a) => {
  const out = { ...INITIAL_ASSIGNMENTS };
  for (const [h, spot] of Object.entries(a || {})) {
    const id = currentSpot(spot);
    if (KNOWN_IDS.has(id)) out[h] = id;
  }
  return out;
};

const ZONE_EMOJI = { track: "🏇", pasture: "🌿", arena: "⭕", stall: "🏠", porch: "🚪", paddock: "🐴" };
const ZONE_COLOR = { track: "#8c6a1e", pasture: "#3F6B45", arena: "#A0522D", stall: "#4A4A4A", porch: "#5B6236", paddock: "#46535c" };

export default function Paddocks() {
  const [assignments, setAssignments] = useState(() => {
    try {
      const saved = localStorage.getItem(LS_KEY);
      if (saved) return clean(JSON.parse(saved));
    } catch (e) {}
    return INITIAL_ASSIGNMENTS;
  });
  const [selected, setSelected] = useState(null);

  // --- Backend persistence (shared board) ---
  const selectedRef = useRef(null); selectedRef.current = selected;
  const lastSavedAt = useRef(0);

  useEffect(() => {
    let alive = true;
    const pull = async () => {
      if (selectedRef.current) return;
      if (Date.now() - lastSavedAt.current < 8000) return;
      try {
        const r = await fetch(API + "/api/locations");
        if (!r.ok) return;
        const data = await r.json();
        if (alive && data && data.assignments) {
          const next = clean(data.assignments);
          setAssignments(next);
          try { localStorage.setItem(LS_KEY, JSON.stringify(next)); } catch (e) {}
        }
      } catch (e) {}
    };
    pull();
    const t = setInterval(pull, 15000);
    return () => { alive = false; clearInterval(t); };
  }, []);

  const save = (next) => {
    setAssignments(next);
    lastSavedAt.current = Date.now();
    try { localStorage.setItem(LS_KEY, JSON.stringify(next)); } catch (e) {}
    fetch(API + "/api/locations", {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ assignments: next }),
    }).catch((e) => {});
  };
  // --- End backend persistence ---

  const moveHorse = (horse, locId) => {
    const next = { ...assignments, [horse]: locId };
    save(next);
    setSelected(null);
  };

  // "Everyone home" resets the board to the Lives In line on each horse's
  // ClickUp profile, falling back to the built-in paddock list.
  const [homes, setHomes] = useState(null);
  useEffect(() => {
    fetch(API + "/api/horses")
      .then((r) => (r.ok ? r.json() : null))
      .then((d) => {
        if (!d?.horses) return;
        const next = { ...INITIAL_ASSIGNMENTS };
        let found = 0;
        for (const [h, v] of Object.entries(d.horses)) {
          const id = locationIdFor(v.profile?.["Lives In"]);
          if (id && h in HORSE_COLOR) { next[h] = id; found += 1; }
        }
        if (found) setHomes(next);
      })
      .catch(() => {});
  }, []);

  const reset = () => {
    if (!window.confirm("Send every horse back to where they live?")) return;
    save(homes || INITIAL_ASSIGNMENTS);
    setSelected(null);
  };

  const horses = Object.keys(HORSE_COLOR);
  const horsesAt = (locId) => horses.filter((h) => assignments[h] === locId);
  // New horses with no profile and no saved spot yet: list them so they can be placed.
  const unplaced = horses.filter((h) => !assignments[h]);

  return (
    <div className="pad-wrap">
      <div className="pad-head">
        <h2 style={{ margin: 0, fontSize: 26, letterSpacing: "-0.03em", fontWeight: 700 }}>
          Who's where
        </h2>
        <span className="pad-eff">{PADDOCK_META.effective}</span>
      </div>

      {selected && (
        <div className="move-banner">
          <span className="move-swatch" style={{ background: HORSE_COLOR[selected] }} />
          Moving <strong>{selected}</strong> — tap a location below
          <button className="move-cancel" onClick={() => setSelected(null)}>×</button>
        </div>
      )}

      {unplaced.length > 0 && (
        <div className="loc-unplaced">
          <span className="loc-unplaced-k">Not placed yet</span>
          {unplaced.map((h) => (
            <button
              key={h}
              className="bk-idx-btn"
              data-on={selected === h ? "1" : "0"}
              style={{ "--hc": HORSE_COLOR[h] }}
              onClick={() => setSelected(selected === h ? null : h)}
            >
              <span className="bk-idx-dot" style={{ background: HORSE_COLOR[h] }} />
              {h}
            </button>
          ))}
        </div>
      )}

      <PaddockMap
        horsesAt={horsesAt}
        selected={selected}
        onPick={(h) => setSelected(selected === h ? null : h)}
        onPlace={(locId) => moveHorse(selected, locId)}
        isTarget={(locId) => !!selected && assignments[selected] !== locId}
      />

      <TrackMap
        horsesAt={horsesAt}
        selected={selected}
        onPick={(h) => setSelected(selected === h ? null : h)}
        onPlace={(locId) => moveHorse(selected, locId)}
        isTarget={(locId) => !!selected && assignments[selected] !== locId}
      />

      <div className="loc-grid">
        {ALL_LOCATIONS.map((loc) => {
          const here = horsesAt(loc.id);
          const isTarget = selected && assignments[selected] !== loc.id;
          return (
            <div
              key={loc.id}
              className={"loc-card" + (isTarget ? " loc-target" : "")}
              style={{ "--lc": ZONE_COLOR[loc.type] || "#46535c" }}
              onClick={() => { if (selected && isTarget) moveHorse(selected, loc.id); }}
            >
              <div className="loc-head">
                <span className="loc-emoji">{ZONE_EMOJI[loc.type] || "📍"}</span>
                <span className="loc-name">{loc.name}</span>
                {loc.corner && <span className="loc-corner">{loc.corner}</span>}
              </div>
              <div className="loc-horses">
                {here.map((h) => (
                  <button
                    key={h}
                    className="bk-idx-btn"
                    data-on={selected === h ? "1" : "0"}
                    style={{ "--hc": HORSE_COLOR[h] }}
                    onClick={(e) => { e.stopPropagation(); setSelected(selected === h ? null : h); }}
                  >
                    <span className="bk-idx-dot" style={{ background: HORSE_COLOR[h] }} />
                    {h}
                  </button>
                ))}
                {here.length === 0 && !selected && <span className="loc-empty">empty</span>}
                {isTarget && <span className="loc-drop">tap to place here</span>}
              </div>
            </div>
          );
        })}
      </div>

      <button className="reset-btn" onClick={reset}>Everyone home</button>

      <div className="notes">
        {PADDOCK_META.extras.map((t, i) => (
          <div className={"note-card" + (i === 1 ? " hot" : "")} key={i}><p>{t}</p></div>
        ))}
      </div>

      <div className="contacts">
        <h3 className="sec-h">Who to call</h3>
        {CONTACTS.map((c) => (
          <div className="contact-row" key={c.role}>
            <span className="r">{c.role}</span>
            <span className="n">{c.name}</span>
            {c.detail && <span className="d">{c.detail}</span>}
            {c.phone && <a className="contact-phone" href={"tel:" + c.phone}>{c.phone}</a>}
          </div>
        ))}
      </div>
    </div>
  );
}
