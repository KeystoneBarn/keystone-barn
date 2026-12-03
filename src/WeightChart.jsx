/*
  Weight history: one line per horse, tap a horse's chip to show or hide it.
  Data: /api/horses (live ⚖️Weight entries in the Health Log), the same
  source useWeights() uses for the latest weights. Shown on Care › Weight.

  Lines wear each horse's site colour (HORSE_COLOR). Two pairs share a colour
  (Mickey/Stendahl, Avelin/Tammy), so the second of each is dashed. With 4 or
  fewer horses on, lines are labelled at their right end; the chips are the
  legend either way. Weighing switched from tape to a livestock scale on
  2026-09-26, so a marker there explains the jump.
*/
import { useEffect, useMemo, useRef, useState } from "react";
import { HORSE_COLOR } from "./data";

const API = (typeof import.meta !== "undefined" && import.meta.env && import.meta.env.DEV)
  ? "http://localhost:8000"
  : "";

const DASHED = new Set(["Stendahl", "Tammy"]);
const SCALE_SWITCH = new Date(2026, 8, 26).getTime();
const RANGES = [
  { key: "6m", label: "6 months", ms: 183 * 864e5 },
  { key: "1y", label: "1 year", ms: 366 * 864e5 },
  { key: "all", label: "All", ms: Infinity },
];
const W = 720, H = 300;
const PAD = { l: 52, r: 86, t: 14, b: 30 };

const fmtDay = (t) => new Date(t).toLocaleDateString([], { month: "short", day: "numeric", year: "2-digit" });
const fmtMonth = (t) => new Date(t).toLocaleDateString([], { month: "short", year: "2-digit" });

export default function WeightChart() {
  const [horses, setHorses] = useState(null);
  const [on, setOn] = useState(null);
  const [range, setRange] = useState("1y");
  const [hover, setHover] = useState(null); // timestamp
  const svgRef = useRef(null);

  useEffect(() => {
    let alive = true;
    fetch(API + "/api/horses")
      .then((r) => (r.ok ? r.json() : null))
      .then((d) => {
        if (!alive || !d?.horses) return;
        const series = Object.entries(d.horses)
          .map(([name, h]) => ({ name, pts: (h.weights || []).filter((w) => w.lb).map((w) => ({ t: w.date, lb: w.lb })).sort((a, b) => a.t - b.t) }))
          .filter((s) => s.pts.length && HORSE_COLOR[s.name])
          .sort((a, b) => a.name.localeCompare(b.name));
        setHorses(series);
        setOn((prev) => prev || new Set(series.map((s) => s.name)));
      })
      .catch(() => {});
    return () => { alive = false; };
  }, []);

  const view = useMemo(() => {
    if (!horses || !on) return null;
    const now = Date.now();
    const from = now - RANGES.find((r) => r.key === range).ms;
    const shown = horses
      .filter((s) => on.has(s.name))
      .map((s) => ({ ...s, pts: s.pts.filter((p) => p.t >= from) }))
      .filter((s) => s.pts.length);
    const all = shown.flatMap((s) => s.pts);
    if (!all.length) return { shown, empty: true };
    let x0 = Math.min(...all.map((p) => p.t)), x1 = Math.max(...all.map((p) => p.t));
    if (x1 - x0 < 30 * 864e5) { x0 -= 15 * 864e5; x1 += 15 * 864e5; }
    let y0 = Math.min(...all.map((p) => p.lb)), y1 = Math.max(...all.map((p) => p.lb));
    const step = y1 - y0 > 400 ? 100 : 50;
    y0 = Math.floor((y0 - 10) / step) * step;
    y1 = Math.ceil((y1 + 10) / step) * step;
    const sx = (t) => PAD.l + ((t - x0) / (x1 - x0)) * (W - PAD.l - PAD.r);
    const sy = (lb) => H - PAD.b - ((lb - y0) / (y1 - y0)) * (H - PAD.t - PAD.b);
    const yTicks = [];
    for (let v = y0; v <= y1; v += step) yTicks.push(v);
    // month ticks, thinned to at most ~6
    const xTicks = [];
    const d = new Date(x0); d.setDate(1); d.setHours(0, 0, 0, 0); d.setMonth(d.getMonth() + 1);
    while (d.getTime() <= x1) { xTicks.push(d.getTime()); d.setMonth(d.getMonth() + 1); }
    const every = Math.max(1, Math.ceil(xTicks.length / 6));
    const dates = [...new Set(all.map((p) => p.t))].sort((a, b) => a - b);
    return { shown, x0, x1, sx, sy, yTicks, xTicks: xTicks.filter((_, i) => i % every === 0), dates };
  }, [horses, on, range]);

  if (!horses || !on) return null;

  const toggle = (name) => setOn((s) => {
    const n = new Set(s);
    if (n.has(name)) n.delete(name); else n.add(name);
    return n;
  });

  const onMove = (e) => {
    if (!view || view.empty) return;
    const box = svgRef.current.getBoundingClientRect();
    const x = ((e.clientX - box.left) / box.width) * W;
    let best = null;
    view.dates.forEach((t) => { if (best == null || Math.abs(view.sx(t) - x) < Math.abs(view.sx(best) - x)) best = t; });
    setHover(best);
  };

  const label = view && !view.empty && view.shown.length <= 4;
  // direct labels at line ends, nudged apart so they don't overlap
  const ends = label
    ? view.shown.map((s) => ({ name: s.name, y: view.sy(s.pts[s.pts.length - 1].lb), x: view.sx(s.pts[s.pts.length - 1].t) }))
        .sort((a, b) => a.y - b.y)
        .reduce((acc, e) => { const prev = acc[acc.length - 1]; acc.push({ ...e, ly: prev && e.y - prev.ly < 14 ? prev.ly + 14 : e.y }); return acc; }, [])
    : [];
  const tip = hover != null && view && !view.empty
    ? view.shown.map((s) => ({ name: s.name, p: s.pts.find((p) => p.t === hover) })).filter((r) => r.p).sort((a, b) => b.p.lb - a.p.lb)
    : [];
  const tipLeft = hover != null && view && !view.empty ? (view.sx(hover) / W) * 100 : 0;

  return (
    <section className="wc">
      <div className="wc-head">
        <h3 className="sec-h" style={{ margin: 0 }}>Weight over time</h3>
        <div className="wc-ranges">
          {RANGES.map((r) => (
            <button key={r.key} className="wc-range" data-on={range === r.key ? "1" : "0"} onClick={() => setRange(r.key)}>{r.label}</button>
          ))}
        </div>
      </div>

      <div className="wc-chips">
        {horses.map((s) => (
          <button key={s.name} className="wc-chip" data-on={on.has(s.name) ? "1" : "0"} onClick={() => toggle(s.name)}
            aria-pressed={on.has(s.name)}>
            <svg width="18" height="8" aria-hidden="true"><line x1="1" y1="4" x2="17" y2="4" stroke={HORSE_COLOR[s.name]} strokeWidth="2.5" strokeDasharray={DASHED.has(s.name) ? "4 3" : undefined} strokeLinecap="round" /></svg>
            {s.name}
          </button>
        ))}
        <button className="wc-all" onClick={() => setOn(new Set(on.size === horses.length ? [] : horses.map((s) => s.name)))}>
          {on.size === horses.length ? "Hide all" : "Show all"}
        </button>
      </div>

      <div className="wc-plot" onPointerLeave={() => setHover(null)}>
        {view?.empty || !view ? (
          <p className="hx-empty">Tap a horse above to show its weights.</p>
        ) : (
          <>
            <svg ref={svgRef} viewBox={`0 0 ${W} ${H}`} className="wc-svg" onPointerMove={onMove} onPointerDown={onMove} role="img"
              aria-label={`Weight history for ${view.shown.map((s) => s.name).join(", ")}`}>
              {view.yTicks.map((v) => (
                <g key={v}>
                  <line x1={PAD.l} x2={W - PAD.r} y1={view.sy(v)} y2={view.sy(v)} className="wc-grid" />
                  <text x={PAD.l - 8} y={view.sy(v)} className="wc-axis" textAnchor="end" dominantBaseline="middle">{v.toLocaleString()}</text>
                </g>
              ))}
              {view.xTicks.map((t) => (
                <text key={t} x={view.sx(t)} y={H - 8} className="wc-axis" textAnchor="middle">{fmtMonth(t)}</text>
              ))}
              {SCALE_SWITCH > view.x0 && SCALE_SWITCH < view.x1 && (
                <g>
                  <line x1={view.sx(SCALE_SWITCH)} x2={view.sx(SCALE_SWITCH)} y1={PAD.t} y2={H - PAD.b} className="wc-switch" />
                  <text x={view.sx(SCALE_SWITCH) - 4} y={H - PAD.b - 6} className="wc-note" textAnchor="end">tape</text>
                  <text x={view.sx(SCALE_SWITCH) + 4} y={H - PAD.b - 6} className="wc-note">scale from 9/26</text>
                </g>
              )}
              {hover != null && <line x1={view.sx(hover)} x2={view.sx(hover)} y1={PAD.t} y2={H - PAD.b} className="wc-cross" />}
              {view.shown.map((s) => (
                <g key={s.name}>
                  <polyline fill="none" stroke={HORSE_COLOR[s.name]} strokeWidth="2" strokeLinejoin="round" strokeLinecap="round"
                    strokeDasharray={DASHED.has(s.name) ? "6 4" : undefined}
                    points={s.pts.map((p) => `${view.sx(p.t)},${view.sy(p.lb)}`).join(" ")} />
                  {s.pts.map((p) => (
                    <circle key={p.t} cx={view.sx(p.t)} cy={view.sy(p.lb)} r={p.t === hover ? 5 : 3.5}
                      fill={HORSE_COLOR[s.name]} stroke="var(--panel)" strokeWidth="2" />
                  ))}
                </g>
              ))}
              {ends.map((e) => (
                <text key={e.name} x={e.x + 9} y={e.ly} className="wc-end" dominantBaseline="middle">{e.name}</text>
              ))}
            </svg>
            {tip.length > 0 && (
              <div className="wc-tip" style={{ left: `${tipLeft}%` }} data-side={tipLeft > 55 ? "l" : "r"}>
                <div className="wc-tip-date">{fmtDay(hover)}</div>
                {tip.map((r) => (
                  <div key={r.name} className="wc-tip-row">
                    <svg width="14" height="6" aria-hidden="true"><line x1="1" y1="3" x2="13" y2="3" stroke={HORSE_COLOR[r.name]} strokeWidth="2.5" strokeDasharray={DASHED.has(r.name) ? "3 2" : undefined} /></svg>
                    <strong>{r.p.lb.toLocaleString()} lb</strong>
                    <span>{r.name}</span>
                  </div>
                ))}
              </div>
            )}
          </>
        )}
      </div>
    </section>
  );
}
