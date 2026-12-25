/*
  The outdoor arena and track pasture system, west of the barn, north up.
  Traced from Apple Maps' new aerial (Dec 2026), with the tracks from
  Meghann's markup of it (2026-12-10): red Track 1, purple Track 2, orange
  Track 3. Coordinates are the photo's pixels, shifted and scaled x1.4.

    - Track 1 loops off the arena's west side around the Obstacle Pasture.
    - Track 2 runs west from Track 1 around the Hill Pasture.
    - Track 3 is the loop around the pond (Pond Pasture), joined to Track 2
      at its west end and its south-east corner.
    - Updated from Meghann's drawing of 2026-12-24: the outdoor arena sits in a
      fenced yard as wide as the paddocks, with the hay area at its north end;
      the round pen is outside that yard, off its north side. Track 1 joins the
      yard at its north-west corner. Gates are where she drew them, set onto
      the photo's shapes. The gallop track is off the map to the south.
    - Waterers: Track 1 near the arena's south corner, and Track 3's east side.
  The arena and barn are where the photo has them. The yard, paddocks and round
  pen are placed in the barn's frame (see PaddockMap) through bp().
*/
import { HORSE_COLOR } from "./data";

const VIEW = "20 96 918 604";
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
// Barn-frame point (PaddockMap's units) -> this map.
const bp = (x, y) => [729 + x * 0.2967 - y * 0.1731, 283 + x * 0.1833 + y * 0.3038];
const poly = (...p) => p.map(([x, y]) => bp(x, y).map((v) => v.toFixed(1)).join(",")).join(" ");
const YARD = poly([-395, -192], [0, -192], [0, 625], [-395, 625]);
const PADS = [
  poly([0, -192], [424, -192], [600, -96], [600, 0], [0, 0]),
  poly([0, 260], [600, 260], [600, 625], [0, 625]),
];
const PAD_LINES = [[[240, -192], [240, 0]], [[400, -192], [400, 0]], [[118, 260], [118, 625]], [[240, 260], [240, 625]]];
const PAD_NUMS = [[1, 60, -96], [2, 180, -96], [3, 320, -96], [4, 490, -80], [5, 500, 440], [6, 320, 440], [7, 180, 440], [8, 60, 440]];
const [PX, PY] = bp(-205, -325);
const PEN_R = 35;                                          // 60' across, at the barn's scale (78' wide)
const ROUND_PEN = { cx: PX, cy: PY, r: PEN_R };
const HAY = bp(-150, -88);
const ALONG = [[0.85, 0.526], [-0.495, 0.869]];            // the barn's long and short directions
// Gates: centre, then the direction the gate runs (any length).
const GATES = [
  // arena yard: to Track 1, out the south-west corner, south side x2, north side x2, Paddock 8, Paddock 1
  [...bp(-395, -110), ...ALONG[1]], [...bp(-395, 585), ...ALONG[1]],
  [...bp(-325, 625), ...ALONG[0]], [...bp(-28, 625), ...ALONG[0]],
  [...bp(-345, -192), ...ALONG[0]], [...bp(-70, -192), ...ALONG[0]],
  [...bp(0, 370), ...ALONG[1]], [...bp(0, -68), ...ALONG[1]],
  // round pen
  [PX - 0.7 * PEN_R, PY + 0.71 * PEN_R, 0.71, 0.7],
  // Track 1 to outside: by the yard (north, south), and up by Track 2
  [618, 157, 20, 18], [491, 354, 36, 31], [447, 154, 46, -24],
  // Obstacle: north-east and south-east corners, and its west side
  [583, 184, 61, 26], [485, 327, 50, 37], [444, 280, 11, 55],
  // Track 1 | Track 2 (north and south arms), Hill <-> Track 1
  [404, 172, 3, -10], [417, 309, 3, 10], [424, 232, 13, 60],
  // Track 2 | Track 3 at the north-west, and the lane between Hill and Pond
  [253, 194, 10, 4], [258, 240, 8, -6], [270, 224, 20, 45],
  // the south-west corner: Pond, Track 2 | Track 3, Hill
  [334, 348, 45, 58], [371, 325, 4, 10], [337, 307, 67, 68],
].map(([x, y, dx, dy]) => {
  const k = 11 / Math.hypot(dx, dy);
  return [x - dx * k, y - dy * k, x + dx * k, y + dy * k];
});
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

        {/* paddocks and the arena yard, faint */}
        <polygon points={YARD} className="tm-yard" />
        {PADS.map((p) => <polygon key={p} points={p} className="tm-pad" />)}
        {PAD_LINES.map(([a, b], i) => {
          const [x1, y1] = bp(...a), [x2, y2] = bp(...b);
          return <line key={i} x1={x1} y1={y1} x2={x2} y2={y2} className="tm-padline" />;
        })}
        {PAD_NUMS.map(([n, x, y]) => {
          const [cx, cy] = bp(x, y);
          return <text key={n} x={cx} y={cy + 6} textAnchor="middle" className="tm-padnum">{n}</text>;
        })}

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

        {GATES.map(([x1, y1, x2, y2], i) => (
          <g key={i}>
            <line x1={x1} y1={y1} x2={x2} y2={y2} className="pm-gate" />
            <line x1={x1} y1={y1} x2={x2} y2={y2} className="pm-gate in" />
          </g>
        ))}
        <text x={HAY[0]} y={HAY[1] + 5} textAnchor="middle" className="tm-hay">Hay</text>
        <text x={520} y={612} textAnchor="middle" className="tm-note">to the gallop track</text>
        <path d="M 490,628 L 548,664 M 548,664 l -14,-1 M 548,664 l -7,-12" className="tm-arrow" />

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
        Arena yard, round pen and tracks, west of the barn, north up. White bars are gates.
        Shapes traced from the Dec 2026 aerial photo.
      </figcaption>
    </figure>
  );
}
