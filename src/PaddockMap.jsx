/*
  Plan view of the barn and its paddocks, with each horse drawn where the
  Paddocks board has it right now. North is up, and the barn sits at its real
  slant and proportions, measured off Apple Maps' Dec 2026 aerial. Everything
  is drawn in the barn's own frame (x along the barn, west end to east end; y
  across it, north wall to south wall) and rotated ANG degrees. Names and
  numbers are placed after the turn so they stay upright.

  Layout from Meghann's two whiteboard drawings of 2026-12-24:
    - The big open middle is the indoor arena. A half-height wall closes its
      east side, with one opening into the aisle that serves the stalls.
    - Stalls 1 and 2 (north) and 3 and 4 (south). The N and S porch stalls are
      east of them, deeper than Stalls 1 and 4, and open into Stalls 2 and 3
      from the east.
    - The grooming bay sits between Stall 2's east side and the N Porch's wall;
      the wash bay mirrors it at Stall 3 and the S Porch.
    - The electric fences between 1|2 and 5|6 are gone: each pair is one space.
    - A covered porch runs along both long walls, with sliding divider doors at
      the paddock lines (1|2 and 5|6 still have theirs). Every paddock has a
      door into the barn.
    - East of the bays: feed room on the north side; office, bathroom and
      mechanical room on the south side (their inner walls aren't known).
    - 4 shelters (three-sided), 4 hay troughs, 4 hay baskets.
    - The circle in Paddock 5 is a hill with a tree on top.
  Sizes from her the same day: stalls and both bays 12' square, covered porches
  12' deep, N and S porch stalls 12' x about 16', aisle 12', barn 78' wide. FT
  turns feet into map units. She put the indoor arena at about 120' long; the
  photo's outline leaves about 144' once the aisle and stalls are taken off, and
  the photo is what's drawn. The close-up under the map is the
  same drawing, unturned and bigger. The outdoor
  arena, round pen and tracks are on TrackMap.
  Tapping a place works like tapping a card below: with a horse selected, it
  moves the horse there.
*/
import { HORSE_COLOR } from "./data";

const ANG = 31.5;                           // the barn's long walls run ESE at this slant
const RAD = (ANG * Math.PI) / 180;
const turn = ([x, y]) => [x * Math.cos(RAD) - y * Math.sin(RAD), x * Math.sin(RAD) + y * Math.cos(RAD)];
const pts = (arr) => arr.map((p) => p.join(",")).join(" ");

const TOP = 0, BOT = 260;                   // barn's north and south walls
const WEST = 0, EAST = 600;                 // barn's west and east ends
const N_EDGE = -192, S_EDGE = 625;          // outer edges of the north and south rows
const FENCE_X = 240;                        // 2|3 (permanent, in the photo) and 7|6
const SPLIT_W = 118, SPLIT_E = 400;         // 1|2, 8|7 and 3|4, 6|5
const FT = (BOT - TOP) / 78;                // map units per foot
const COVER = 12 * FT;                      // depth of the covered porch along each long wall
const NE_CUT = [[424, N_EDGE], [EAST, -96]];                     // the north row's cut-off corner

const SE = EAST - 12 * FT, SX = SE - 12 * FT;   // east and west walls of the stalls
const HALF = SX - 12 * FT;                  // half-height wall, east side of the indoor arena
const ST = 12 * FT, PD = 16 * FT;           // depth of each stall, and of the deeper porch stalls
const IN_N = ST * 2, IN_S = BOT - ST * 2;   // inner walls of Stalls 2 and 3
const BAY_N = PD + 12 * FT, BAY_S = BOT - BAY_N;                 // inner edges of the bays; the aisle runs between
const MID = (TOP + BOT) / 2;
const BUMP = { x2: 675, y1: PD, y2: BOT - PD };                  // feed room (north); office, bathroom, mechanical (south)

const NORTH = [[WEST, N_EDGE], ...NE_CUT, [EAST, TOP], [WEST, TOP]];
const SOUTH = [[WEST, BOT], [EAST, BOT], [EAST, S_EDGE], [WEST, S_EDGE]];
const BARN = [
  [WEST, TOP], [EAST, TOP], [EAST, BUMP.y1], [BUMP.x2, BUMP.y1], [BUMP.x2, BUMP.y2],
  [EAST, BUMP.y2], [EAST, BOT], [WEST, BOT],
];

// Tap areas. Paddocks 1 & 2 and 5 & 6 are one open space each.
const PADDOCKS = {
  "paddock-1": [[WEST, N_EDGE], [FENCE_X, N_EDGE], [FENCE_X, TOP], [WEST, TOP]],
  "paddock-3": [[FENCE_X, N_EDGE], [SPLIT_E, N_EDGE], [SPLIT_E, TOP], [FENCE_X, TOP]],
  "paddock-4": [[SPLIT_E, N_EDGE], ...NE_CUT, [EAST, TOP], [SPLIT_E, TOP]],
  "paddock-5": [[FENCE_X, BOT], [EAST, BOT], [EAST, S_EDGE], [FENCE_X, S_EDGE]],
  "paddock-7": [[SPLIT_W, BOT], [FENCE_X, BOT], [FENCE_X, S_EDGE], [SPLIT_W, S_EDGE]],
  "paddock-8": [[WEST, BOT], [SPLIT_W, BOT], [SPLIT_W, S_EDGE], [WEST, S_EDGE]],
};
const LIGHT = "#dfe6cf", DARK = "#e7ead3";   // neighbours alternate so each paddock reads on its own
const PADDOCK_FILL = {
  "paddock-1": LIGHT, "paddock-3": DARK, "paddock-4": LIGHT,
  "paddock-5": LIGHT, "paddock-7": DARK, "paddock-8": LIGHT,
};
const TARGET_FILL = "#f3e7b8";
// Paddock numbers (all eight, as the barn says them) and where each space's horses go.
const NUMBERS = [
  { n: 1, id: "paddock-1", at: [30, -160] }, { n: 2, id: "paddock-1", at: [170, -180] },
  { n: 3, id: "paddock-3", at: [320, -160] }, { n: 4, id: "paddock-4", at: [552, -84] },
  { n: 5, id: "paddock-5", at: [560, 340] }, { n: 6, id: "paddock-5", at: [280, 340] },
  { n: 7, id: "paddock-7", at: [180, 340] }, { n: 8, id: "paddock-8", at: [58, 340] },
];
const NAMES_AT = {
  "paddock-1": [120, -73], "paddock-3": [322, -88], "paddock-4": [462, -70],
  "paddock-5": [430, 400], "paddock-7": [178, 415], "paddock-8": [58, 415],
};

const FENCES = [
  { pts: [[FENCE_X, N_EDGE + 4], [FENCE_X, TOP - COVER]] },
  { pts: [[SPLIT_E, N_EDGE + 4], [SPLIT_E, TOP - COVER]], electric: true },
  { pts: [[FENCE_X, BOT + COVER], [FENCE_X, S_EDGE - 4]], electric: true },
  { pts: [[SPLIT_W, BOT + COVER], [SPLIT_W, S_EDGE - 4]], electric: true },
];
const COVERS = [[WEST, TOP - COVER], [WEST, BOT]];
const SLIDERS = [SPLIT_W, FENCE_X, SPLIT_E].flatMap((x) => [[x, TOP - COVER, x, TOP], [x, BOT, x, BOT + COVER]]);
const GATES = [
  [WEST, -85, WEST, -52], [FENCE_X, -80, FENCE_X, -44], [SPLIT_E, -80, SPLIT_E, -44], [513, -143.5, 545, -126],
  [WEST, 348, WEST, 392], [SPLIT_W, 350, SPLIT_W, 392], [FENCE_X, 350, FENCE_X, 392], [EAST, 350, EAST, 392],
];

// three-sided shelters, open toward the barn; hay troughs; hay baskets
const shed = (x1, x2, back, front) => [[x1, front], [x1, back], [x2, back], [x2, front]];
const SHELTERS = [
  shed(192, 234, N_EDGE + 8, N_EDGE + 38), shed(246, 288, N_EDGE + 8, N_EDGE + 38),
  shed(150, 232, S_EDGE - 8, S_EDGE - 50), shed(248, 330, S_EDGE - 8, S_EDGE - 50),
];
const TROUGHS = [[14, -130, 24, 44], [438, -146, 26, 34], [160, 500, 30, 50], [312, 494, 34, 46]];
const BASKETS = [[162, -17], [350, -17], [68, BOT + 18], [340, BOT + 18]];
const HILL = { cx: 520, cy: 530, r: 50 };

const ROOMS = [
  { id: "zone-Stall 1", label: "Stall 1", short: "1", x: SX, y: TOP, w: SE - SX, h: ST },
  { id: "zone-Stall 2", label: "Stall 2", short: "2", x: SX, y: ST, w: SE - SX, h: ST },
  { id: "zone-Stall 3", label: "Stall 3", short: "3", x: SX, y: IN_S, w: SE - SX, h: ST },
  { id: "zone-Stall 4", label: "Stall 4", short: "4", x: SX, y: BOT - ST, w: SE - SX, h: ST },
  { id: "zone-Porch N", label: "N Porch", short: "N", x: SE, y: TOP, w: EAST - SE, h: PD, porch: true },
  { id: "zone-Porch S", label: "S Porch", short: "S", x: SE, y: BOT - PD, w: EAST - SE, h: PD, porch: true },
];
const BAYS = [
  { label: "Grooming", x: SE, y: PD, w: EAST - SE, h: BAY_N - PD },
  { label: "Wash", x: SE, y: BAY_S, w: EAST - SE, h: BAY_N - PD },
];
const WALLS = [
  [EAST, PD, EAST, BAY_N], [EAST, BAY_N, BUMP.x2, BAY_N],
  [EAST, BOT - PD, EAST, BAY_S], [EAST, BAY_S, BUMP.x2, BAY_S],
];

// Doorways: a light bar drawn over a wall.
const DOORS = [
  [8, TOP, 32, TOP], [204, TOP, 228, TOP], [252, TOP, 276, TOP], [HALF + 8, TOP, SX - 8, TOP],   // Paddocks 1-4
  [8, BOT, 32, BOT], [204, BOT, 228, BOT], [252, BOT, 276, BOT], [HALF + 8, BOT, SX - 8, BOT],   // Paddocks 8-5
  [SX + 10, TOP, SE - 10, TOP], [SE + 10, TOP, EAST - 10, TOP], [SX + 10, BOT, SE - 10, BOT], [SE + 10, BOT, EAST - 10, BOT], // Stalls 1, 4, porches
  [WEST, 106, WEST, 155],                                 // indoor arena -> arena yard
  [HALF, MID - 7 * FT, HALF, MID + 7 * FT],                               // indoor arena -> aisle
  [SX, 14, SX, 32], [SX, ST + 14, SX, ST + 32],                    // aisle -> Stalls 1, 2
  [SX, IN_S + 11, SX, IN_S + 29], [SX, BOT - 32, SX, BOT - 14],                 // aisle -> Stalls 3, 4
  [SE, ST + 1, SE, PD - 1], [SE, BOT - PD + 1, SE, BOT - ST - 1],   // porches -> Stalls 2, 3
  [BUMP.x2, MID - 6 * FT, BUMP.x2, MID + 6 * FT],                 // aisle -> outside, east
];

const VIEW = (() => {
  const all = [...NORTH, ...SOUTH, [BUMP.x2, TOP], [BUMP.x2, BOT]].map(turn);
  const xs = all.map((p) => p[0]), ys = all.map((p) => p[1]);
  const x = Math.min(...xs) - 12, y = Math.min(...ys) - 12;
  return { x, y, w: Math.max(...xs) + 12 - x, h: Math.max(...ys) + 12 - y };
})();
const LINE = 30;                             // line height for stacked horse names

function HorseTag({ h, x, y, anchor = "middle", selected, onPick, small }) {
  const pick = (e) => { e.stopPropagation(); onPick(h); };
  const cls = "pm-hname" + (small ? " sm" : "") + (h.length > 9 ? " long" : "") + (selected ? " on" : "");
  return (
    <text x={x} y={y} textAnchor={anchor} className={cls} onClick={pick} role="button">
      <tspan style={{ fill: HORSE_COLOR[h] }}>● </tspan>{h}
    </text>
  );
}

// A hay line under a spot's horses ("🌾 MN hay"), for whoever fills the baskets.
function HayTag({ text, x, y }) {
  if (!text) return null;
  return <text x={x} y={y} textAnchor="middle" className="pm-hay">🌾 {text}</text>;
}

const noop = () => {};
const none = () => null;

// readOnly: a fixed picture (e.g. the Eats At map) — nothing is tappable.
// hayAt(id): optional hay label for a paddock or stall (Feed Buckets map).
export default function PaddockMap({
  horsesAt, selected = null, onPick = noop, onPlace = noop, isTarget = () => false,
  readOnly = false, caption, hayAt = none,
}) {
  const place = (id) => { if (!readOnly && isTarget(id)) onPlace(id); };
  if (readOnly) onPick = noop;

  // Upright names for one space, centred on a barn-frame point. More than three go in two columns.
  const names = (id, at) => {
    const [x, y] = turn(at);
    const here = horsesAt(id);
    const cols = here.length > 3 ? 2 : 1;
    const rows = Math.ceil(here.length / cols);
    const top = y - ((rows - 1) * LINE) / 2 + 9;
    return (
      <>
        {here.map((h, i) => (
          <HorseTag key={h} h={h} small x={x + (cols === 2 ? (i < rows ? -62 : 62) : 0)} y={top + (i % rows) * LINE}
            selected={selected === h} onPick={onPick} />
        ))}
        <HayTag text={hayAt(id)} x={x} y={top + rows * LINE - 4} />
      </>
    );
  };

  // The barn itself, shared by the turned map and the close-up.
  const barn = (close) => (
    <>
      {COVERS.map(([x, y]) => <rect key={y} x={x} y={y} width={EAST - WEST} height={COVER} className="pm-cover" />)}
      <rect x={EAST} y={TOP} width={BUMP.x2 - EAST} height={PD} className="pm-cover" />
      <rect x={EAST} y={BOT - PD} width={BUMP.x2 - EAST} height={PD} className="pm-cover" />
      <polygon points={pts(BARN)} className="pm-barn" />
      <rect x={WEST + 2} y={TOP + 2} width={HALF - WEST - 2} height={BOT - TOP - 4} className="pm-indoor" />
      <line x1={HALF} y1={TOP} x2={HALF} y2={BOT} className="pm-halfwall" />
      {BAYS.map((b) => <rect key={b.label} x={b.x} y={b.y} width={b.w} height={b.h} className="pm-bay" />)}
      {WALLS.map(([x1, y1, x2, y2], i) => <line key={i} x1={x1} y1={y1} x2={x2} y2={y2} className="pm-wall" />)}
      {ROOMS.map((r) => (
        <rect key={r.id} x={r.x} y={r.y} width={r.w} height={r.h} onClick={() => place(r.id)}
          className={(r.porch ? "pm-porch" : "pm-stall") + (isTarget(r.id) ? " target" : "")} />
      ))}
      {SLIDERS.map(([x1, y1, x2, y2], i) => <line key={i} x1={x1} y1={y1} x2={x2} y2={y2} className="pm-slider" />)}
      {DOORS.map(([x1, y1, x2, y2], i) => (
        <line key={i} x1={x1} y1={y1} x2={x2} y2={y2} className={"pm-door" + (close ? " close" : "")} />
      ))}
      {BASKETS.map(([cx, cy]) => <circle key={cx + "," + cy} cx={cx} cy={cy} r={10} className="pm-basket" />)}
    </>
  );

  return (
    <figure className="pm-wrap">
      <svg viewBox={`${VIEW.x} ${VIEW.y} ${VIEW.w} ${VIEW.h}`} className={"pm-svg pm-real" + (readOnly ? " readonly" : "")} role="img"
        aria-label="Map: the barn at its real slant, Paddocks 1 to 4 on its north side, 8 to 5 on its south side, indoor arena in the middle, stalls and porches at the east end">
        <g transform={`rotate(${ANG})`}>
          {Object.entries(PADDOCKS).map(([id, poly]) => (
            <polygon key={id} points={pts(poly)} fill={PADDOCK_FILL[id]}
              className={"pm-pad" + (isTarget(id) ? " target" : "")} onClick={() => place(id)} />
          ))}
          <polygon points={pts(NORTH)} className="pm-outline" />
          <polygon points={pts(SOUTH)} className="pm-outline" />
          {FENCES.map((f, i) => (
            <polyline key={i} points={pts(f.pts)} className={"pm-fence" + (f.electric ? " electric" : "")} />
          ))}
          {GATES.map(([x1, y1, x2, y2], i) => (
            <g key={i}>
              <line x1={x1} y1={y1} x2={x2} y2={y2} className="pm-gate" />
              <line x1={x1} y1={y1} x2={x2} y2={y2} className="pm-gate in" />
            </g>
          ))}
          {SHELTERS.map((s, i) => <polyline key={i} points={pts(s)} className="pm-shelter" />)}
          {TROUGHS.map(([x, y, w, h]) => <rect key={x} x={x} y={y} width={w} height={h} className="pm-trough" />)}
          <circle {...HILL} className="pm-hill" /><circle cx={HILL.cx} cy={HILL.cy} r={HILL.r * 0.66} className="pm-hill" />
          {barn(false)}
          <text x={(WEST + HALF) / 2} y={(TOP + BOT) / 2 - 2} className="pm-barn-label">INDOOR</text>
          <text x={(WEST + HALF) / 2} y={(TOP + BOT) / 2 + 30} className="pm-aisle-label">arena</text>
        </g>

        {/* stalls: number here, with a dot per horse; names are in the close-up */}
        {ROOMS.map((r) => {
          const here = horsesAt(r.id);
          const [x, y] = turn([r.x + r.w / 2, r.y + r.h / 2]);
          return (
            <g key={r.id} onClick={() => place(r.id)}>
              <text x={x - here.length * 8} y={y + 8} textAnchor="middle" className="pm-room-num">{r.short}</text>
              {here.map((h, i) => (
                <circle key={h} cx={x + 9 + i * 15 - (here.length - 1) * 8} cy={y} r={6} fill={HORSE_COLOR[h]} className="pm-dot" />
              ))}
            </g>
          );
        })}

        {/* the tree on the hill, upright */}
        {(() => {
          const [x, y] = turn([HILL.cx, HILL.cy]);
          return (
            <g className="pm-tree">
              <rect x={x - 3} y={y + 2} width={6} height={18} />
              <circle cx={x - 10} cy={y - 2} r={11} /><circle cx={x + 10} cy={y - 2} r={11} /><circle cx={x} cy={y - 13} r={13} />
              <text x={x} y={y + 38} textAnchor="middle">hill</text>
            </g>
          );
        })()}

        {NUMBERS.map((p) => {
          const [x, y] = turn(p.at);
          return (
            <text key={p.n} x={x} y={y + 13} textAnchor="middle" className="pm-pad-name" onClick={() => place(p.id)}>{p.n}</text>
          );
        })}
        {Object.entries(NAMES_AT).map(([id, at]) => (
          <g key={id} onClick={() => place(id)} className="pm-haloed"
            style={{ "--halo": isTarget(id) ? TARGET_FILL : PADDOCK_FILL[id] }}>{names(id, at)}</g>
        ))}

        <g className="pm-compass" transform={`translate(${VIEW.x + VIEW.w - 40}, ${VIEW.y + 46})`}>
          <path d="M0,-28 L10,4 L0,-4 L-10,4 Z" />
          <text x="0" y="28">N</text>
        </g>
      </svg>

      <ul className="pm-key" aria-label="Map key">
        <li><svg viewBox="0 0 22 16"><path d="M3,14 V3 H19 V14" className="pm-shelter" /></svg>Shelter</li>
        <li><svg viewBox="0 0 22 16"><rect x="3" y="3" width="16" height="10" className="pm-trough" /></svg>Hay trough</li>
        <li><svg viewBox="0 0 22 16"><circle cx="11" cy="8" r="6" className="pm-basket" /></svg>Hay basket</li>
        <li><svg viewBox="0 0 22 16"><rect x="2" y="2" width="18" height="12" className="pm-cover" /></svg>Covered porch</li>
        <li><svg viewBox="0 0 22 16"><path d="M2,8 H20" className="pm-slider" /></svg>Sliding divider</li>
        <li><svg viewBox="0 0 22 16"><path d="M2,8 H20" className="pm-gate" /><path d="M2,8 H20" className="pm-gate in" /></svg>Gate</li>
        <li><svg viewBox="0 0 22 16"><path d="M2,8 H20" className="pm-fence electric" /></svg>Electric fence</li>
      </ul>

      <h3 className="pm-close-h">Stalls up close</h3>
      <svg viewBox={`${HALF - 16} ${TOP - COVER - 5} ${BUMP.x2 - HALF + 24} ${BOT + 2 * COVER + 10}`} className={"pm-svg pm-closeup" + (readOnly ? " readonly" : "")} role="img"
        aria-label="Close-up of the barn's east end: Stalls 1 to 4, the porch stalls, grooming and wash bays, feed room on the north side, and office, bathroom and mechanical room on the south side">
        <rect x={380} y={TOP - COVER} width={EAST - 380} height={COVER} fill={LIGHT} />
        <rect x={380} y={BOT} width={EAST - 380} height={COVER} fill={LIGHT} />
        {barn(true)}
        <text x={(SX + EAST) / 2} y={(IN_N + IN_S) / 2 + 4} className="pm-c-note">Aisle</text>
        <text x={(HALF + SX) / 2} y={TOP - COVER / 2 + 4} className="pm-c-note">4</text>
        <text x={(HALF + SX) / 2} y={BOT + COVER / 2 + 4} className="pm-c-note">5</text>
        <text x={(EAST + BUMP.x2) / 2} y={(BUMP.y1 + BAY_N) / 2 + 3} className="pm-c-note">Feed room</text>
        {["Office", "Bathroom", "Mechanical"].map((t, i) => (
          <text key={t} x={(EAST + BUMP.x2) / 2} y={(BUMP.y2 + BAY_S) / 2 - 7.5 + i * 10.5} className="pm-c-note">{t}</text>
        ))}
        {BAYS.map((b) => (
          <text key={b.label} y={b.y + b.h / 2 - 1.5} className="pm-c-note">
            <tspan x={b.x + b.w / 2}>{b.label}</tspan><tspan x={b.x + b.w / 2} dy="9">bay</tspan>
          </text>
        ))}
        {ROOMS.map((r) => {
          const here = horsesAt(r.id);
          const top = r.y + r.h / 2 - here.length * 5 + 3;
          return (
            <g key={r.id} onClick={() => place(r.id)}>
              <text x={r.x + r.w / 2} y={top} className="pm-c-label">{r.label}</text>
              {here.map((h, i) => (
                <HorseTag key={h} h={h} x={r.x + r.w / 2} y={top + 10.5 + i * 10} selected={selected === h} onPick={onPick} />
              ))}
              <HayTag text={hayAt(r.id)} x={r.x + r.w / 2} y={top + 10 + here.length * 10} />
            </g>
          );
        })}
      </svg>
      <figcaption className="pm-cap">
        {caption || <>Barn plan at its real angle, north up. Light gaps in the walls are doorways. {selected
          ? <>Tap a paddock, stall or porch to move <strong>{selected}</strong>.</>
          : "Tap a horse's name to move them."}</>}
      </figcaption>
    </figure>
  );
}
