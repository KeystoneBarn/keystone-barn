/*
  Care › Medical history: surgeries, imaging, joint injections, Renovo,
  Adequan series, diagnoses... the things a vet asks about, newest first.
  Data: /api/medical (backend/medical_live.py), live from the Health Log.
  Pick a horse (or All) and/or type to search ("renovo", "eye", "hock").
*/
import { useEffect, useMemo, useState } from "react";
import { HORSE_COLOR } from "./data";

const API = (typeof import.meta !== "undefined" && import.meta.env && import.meta.env.DEV)
  ? "http://localhost:8000"
  : "";

const ICON = { Surgery: "🥼", Imaging: "🩻", Injection: "💉", Treatment: "💊", Dental: "🦷", Injury: "🤕", Illness: "🤒", Diagnosis: "🩺" };

const fmt = (d) => d
  ? new Date(d + "T12:00").toLocaleDateString([], { month: "short", day: "numeric", year: "numeric" })
  : "No date";

export default function MedicalHistory() {
  const [data, setData] = useState(null);
  const [failed, setFailed] = useState(false);
  const [horse, setHorse] = useState("All");
  const [q, setQ] = useState("");

  useEffect(() => {
    let alive = true;
    fetch(API + "/api/medical")
      .then((r) => (r.ok ? r.json() : null))
      .then((d) => { if (!alive) return; if (d?.live) setData(d.history); else setFailed(true); })
      .catch(() => alive && setFailed(true));
    return () => { alive = false; };
  }, []);

  const horses = useMemo(() => Object.keys(data || {}).filter((h) => HORSE_COLOR[h]).sort(), [data]);

  const entries = useMemo(() => {
    if (!data) return [];
    const words = q.toLowerCase().split(/\s+/).filter(Boolean);
    return (horse === "All" ? horses : [horse])
      .flatMap((h) => (data[h] || []).map((e) => ({ ...e, horse: h })))
      .filter((e) => {
        if (!words.length) return true;
        const hay = [e.horse, e.kind, e.title, e.summary, ...(e.lines || []).map((l) => l.t)].join(" ").toLowerCase();
        return words.every((w) => hay.includes(w));
      })
      .sort((a, b) => (b.end || b.date || "").localeCompare(a.end || a.date || ""));
  }, [data, horse, horses, q]);

  if (!data) {
    return <p className="hx-empty">{failed ? "Medical history loads from ClickUp; it isn't available right now." : "Loading medical history…"}</p>;
  }

  return (
    <div className="mh">
      <div className="mh-tools">
        <input className="mh-search" type="search" placeholder="Search, e.g. renovo, eye, hock" value={q} onChange={(e) => setQ(e.target.value)} />
      </div>
      <div className="mh-chips">
        {["All", ...horses].map((h) => (
          <button key={h} className="chip" data-on={horse === h ? "1" : "0"} onClick={() => setHorse(h)}>
            {h !== "All" && <span className="bk-idx-dot" style={{ background: HORSE_COLOR[h], marginRight: 6 }} />}
            {h}
          </button>
        ))}
      </div>

      {!entries.length && <p className="hx-empty">Nothing matches{q ? ` “${q}”` : ""}.</p>}

      <ul className="mh-list">
        {entries.map((e, i) => (
          <li key={e.horse + e.title + e.date + i} className="mh-item">
            <details>
              <summary>
                <span className="mh-date">{fmt(e.date)}{e.end && <> – {fmt(e.end)}</>}</span>
                <span className="mh-title">
                  <span aria-hidden="true">{ICON[e.kind] || "📋"}</span>{" "}
                  {horse === "All" && <strong style={{ color: "var(--ink)" }}>{e.horse}: </strong>}
                  {e.title}
                  {e.open && <span className="mh-open">ongoing</span>}
                </span>
                {e.summary && <span className="mh-sum">{e.summary}</span>}
              </summary>
              {e.lines?.length > 0 && (
                <div className="mh-body">
                  {e.lines.map((l, j) => (l.h ? <h4 key={j}>{l.t}</h4> : <p key={j}>{l.t}</p>))}
                </div>
              )}
            </details>
          </li>
        ))}
      </ul>
    </div>
  );
}
