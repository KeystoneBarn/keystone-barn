/*
  The outdoor arena and track pasture system, west of the barn, north up.
  Traced from Apple Maps' new aerial (Dec 2026), with the tracks from
  Meghann's markup of it (2026-12-10): red Track 1, purple Track 2, orange
  Track 3. Coordinates are the photo's pixels, shifted and scaled x1.4.

    - Track 1 loops off the arena's west side around the Obstacle Pasture.
    - Track 2 runs west from Track 1 around the Hill Pasture.
    - Track 3 is the loop around the pond (Pond Pasture), joined to Track 2
      at its west end and its south-east corner.
    - The tracks join the arena ONLY through the gate between the round pen
      and the main arena.
    - Waterers: Track 1 near the arena's south corner, and Track 3's east side.
  The arena and barn are where the photo has them; the round pen and gate
  positions are from her earlier description.
*/
import { HORSE_COLOR } from "./data";

const VIEW = "20 100 900 600";
const path = (s) => "M " + s.trim().split(/\s+/).join(" L ");

const TRACKS = [
  {
    id: "zone-Track 1", name: "Track 1", label: [530, 132],
    d: [path("621,174 601,156 537,149 472,153 426,177 422,213 430,258 440,303 472,324 508,355 563,264 611,183 621,174")],
  },
  {
    id: "zone-Track 2", name: "Track 2", label: [330, 136],
    d: [
      path("424,177 375,164 324,154 278,153 265,167 249,203 233,222"),
      path("246,224 272,258 311,297 353,332 388,319 440,303"),
    ],
  },
  {
    id: "zone-Track 3", name: "Track 3", label: [227, 676],
    d: [path("233,222 188,203 143,209 120,232 114,277 107,335 85,393 55,432 49,484 65,555 101,610 181,638 285,633 369,600 398,536 400,458 382,393 353,332")],
  },
];

const PASTURES = [
  {
    id: "zone-Obstacle Pasture", name: "Obstacle", sub: "Pasture", label: [500, 222],
    poly: "598,190 537,164 440,185 437,245 448,300 498,337 543,267",
  },
  {
    id: "zone-Hill Pasture", name: "Hill", sub: "Pasture", label: [335, 212],
    poly: "414,185 375,174 285,166 262,206 282,251 349,319 430,297 427,245",
  },
  {
    id: "zone-Pond Pasture", name: "Pond", sub: "Pasture", label: [230, 420],
    poly: "136,225 128,277 120,335 97,397 68,435 65,484 78,549 110,597 181,623 285,618 359,587 385,529 387,458 369,393 324,335 265,264 214,225",
  },
];

const ARENA = "632,232 713,280 604,436 537,394";
const ARENA_LABEL = [612, 362];
const ROUND_PEN = { cx: 640, cy: 271, r: 22 };
const GATE = [[611, 292], [641, 310]];      // round pen <-> main arena
const BARN = "729,283 907,393 862,472 684,362";
const BARN_LABEL = [796, 382], BARN_DEG = 31.7;
const WATERERS = [[508, 347], [401, 503]];

function Names({ horses, x, y, selected, onPick, step = 26 }) {
  return horses.map((h, i) => (
    <text key={h} x={x} y={y + i * step} textAnchor="middle"
      className={"pm-hname" + (selected === h ? " on" : "")}
      onClick={(e) => { e.stopPropagation(); onPick(h); }} role="button">
      <tspan style={{ fill: HORSE_COLOR[h] }}>● </tspan>{h}
    </text>
  ));
}

export default function TrackMap({ horsesAt, selected, onPick, onPlace, isTarget }) {
  const place = (id) => { if (isTarget(id)) onPlace(id); };

  return (
    <figure className="pm-wrap">
      <svg viewBox={VIEW} className="pm-svg tm-svg" role="img"
        aria-label="Map: outdoor arena and round pen west of the barn, with Tracks 1 to 3 around the Obstacle, Hill and Pond pastures">
        {/* pastures */}
        {PASTURES.map((p) => (
          <polygon key={p.id} points={p.poly}
            className={"tm-pasture" + (isTarget(p.id) ? " target" : "")} onClick={() => place(p.id)} />
        ))}

        {/* arena + round pen + barn */}
        <polygon points={ARENA} className={"tm-arena" + (isTarget("zone-Outdoor Arena") ? " target" : "")}
          onClick={() => place("zone-Outdoor Arena")} />
        <circle {...ROUND_PEN} className={"tm-pen" + (isTarget("zone-Round Pen") ? " target" : "")}
          onClick={() => place("zone-Round Pen")} />
        <polygon points={BARN} className="tm-barn" />
        <text x={BARN_LABEL[0]} y={BARN_LABEL[1]} className="tm-barn-label"
          transform={`rotate(${BARN_DEG} ${BARN_LABEL[0]} ${BARN_LABEL[1]})`}>BARN</text>

        {/* tracks */}
        {TRACKS.map((t) => (
          <g key={t.id} onClick={() => place(t.id)}>
            {t.d.map((d) => <path key={d} d={d} className={"tm-track" + (isTarget(t.id) ? " target" : "")} />)}
            {t.d.map((d) => <path key={"hit" + d} d={d} className="tm-hit" />)}
          </g>
        ))}

        {/* the one gate into the track system */}
        <line x1={GATE[0][0]} y1={GATE[0][1]} x2={GATE[1][0]} y2={GATE[1][1]} className="tm-gate" />
        <text x={GATE[1][0] - 22} y={GATE[1][1] + 24} textAnchor="middle" className="tm-note">gate to tracks</text>

        {WATERERS.map(([x, y]) => (
          <g key={x + "," + y}>
            <circle cx={x} cy={y} r={11} className="tm-water" />
            <text x={x + 16} y={y + 5} className="tm-note">water</text>
          </g>
        ))}

        {/* labels + who's there */}
        {TRACKS.map((t) => (
          <g key={t.id + "l"} onClick={() => place(t.id)} className="pm-haloed" style={{ "--halo": "#f5f0e6" }}>
            <text x={t.label[0]} y={t.label[1]} textAnchor="middle" className="tm-track-label">{t.name}</text>
            <Names horses={horsesAt(t.id)} x={t.label[0]} y={t.label[1] + (t.id.endsWith("3") ? -58 : 30)}
              selected={selected} onPick={onPick} />
          </g>
        ))}
        {PASTURES.map((p) => (
          <g key={p.id + "l"} onClick={() => place(p.id)}>
            <text x={p.label[0]} y={p.label[1]} textAnchor="middle" className="tm-pasture-label">{p.name}</text>
            <text x={p.label[0]} y={p.label[1] + 20} textAnchor="middle" className="tm-pasture-sub">{p.sub}</text>
            <Names horses={horsesAt(p.id)} x={p.label[0]} y={p.label[1] + 50} selected={selected} onPick={onPick} />
          </g>
        ))}
        <g onClick={() => place("zone-Outdoor Arena")}>
          <text x={ARENA_LABEL[0]} y={ARENA_LABEL[1]} textAnchor="middle" className="tm-pasture-label">Outdoor</text>
          <text x={ARENA_LABEL[0]} y={ARENA_LABEL[1] + 20} textAnchor="middle" className="tm-pasture-sub">Arena</text>
          <Names horses={horsesAt("zone-Outdoor Arena")} x={ARENA_LABEL[0]} y={ARENA_LABEL[1] + 46} selected={selected} onPick={onPick} step={22} />
        </g>
        <g onClick={() => place("zone-Round Pen")}>
          <text x={ROUND_PEN.cx} y={ROUND_PEN.cy - 4} textAnchor="middle" className="tm-pen-label">Round</text>
          <text x={ROUND_PEN.cx} y={ROUND_PEN.cy + 12} textAnchor="middle" className="tm-pen-label">pen</text>
          {horsesAt("zone-Round Pen").map((h, i) => (
            <text key={h} x={ROUND_PEN.cx + ROUND_PEN.r + 8} y={ROUND_PEN.cy + 6 + i * 22}
              className={"pm-hname tm-pen-name" + (selected === h ? " on" : "")}
              onClick={(e) => { e.stopPropagation(); onPick(h); }} role="button">
              <tspan style={{ fill: HORSE_COLOR[h] }}>● </tspan>{h}
            </text>
          ))}
        </g>

        <g className="pm-compass" transform="translate(880, 150)">
          <path d="M0,-28 L10,4 L0,-4 L-10,4 Z" />
          <text x="0" y="28">N</text>
        </g>
      </svg>
      <figcaption className="pm-cap">
        Outdoor arena &amp; track system, west of the barn. The tracks connect only through the gate
        between the round pen and the arena. Traced from the Dec 2026 aerial photo.
      </figcaption>
    </figure>
  );
}
