/*
  Plan view of the barn and its eight paddocks, with each horse drawn where the
  Paddocks board has it right now. North is up, and the barn sits at its real
  slant and proportions, measured off Apple Maps' Dec 2026 aerial: the barn is
  ~2.3x as long as it is wide, the north row is ~3/4 of the barn's width deep,
  the south row ~1.4x, and the outdoor arena runs along the barn's west end.
  Everything is drawn in the barn's own frame (x along the barn, west end to
  east end; y across it, north wall to south wall) and rotated ANG degrees.
  Horse names and paddock numbers are placed after the turn so they stay
  upright.

  Layout from Meghann's hand sketch (2026-09-24):
    - The barn is the long band across the middle. Paddocks 1 | 2 sit on its
      north side, 4 | 3 on its south side, each pair split by a fence.
    - Stalls are inside the barn toward the east end (matches the barn
      blueprint): 1 and 2 at the north wall, 3 and 4 at the south wall, all
      entered from the aisle on their west side. The aisle runs east between
      Stalls 2 and 3 into the bump-out (grooming & wash bays, feed room, office).
    - Oct 2026 (Meghann's fence sketch, 2026-10-10): new electric fence makes
      eight paddocks, 1-4 west to east on the north side and 5-8 east to west
      on the south. North: 2|3 is the old permanent fence; 1|2 jogs near the
      barn wall. South: all electric; 6 is a small square against the barn
      wall and 5 wraps around it in an L. Each paddock is its own tap target.
    - Stall 1 also opens north into Paddock 4; Stall 4 south into Paddock 5.
    - The N Porch is the barn's NE corner, east of Stall 1: open to Paddock 4
      and with a door into Stall 2. The S Porch mirrors it at the SE corner
      (Paddock 5, Stall 3).
    - The aisle has doors into Paddock 3 (north wall) and Paddock 6 (south
      wall).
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
const FENCE_X = 240;                        // between pairs: 2|3 (permanent, in the photo), 7|6 (electric)
const SPLIT_W = 116, SPLIT_E = 392;         // inside pairs: 1|2, 8|7 and 3|4, 6|5
const SQUARE_Y = BOT + (SPLIT_E - FENCE_X); // outer edge of Paddock 6, the small square by the barn
const SX = 430;                             // west wall of the stall block
const OUTER_W = 72, INNER_W = 100;          // S1/S4 (outer) are narrower than S2/S3 (inner)
const PX = SX + OUTER_W;                    // porches start east of S1 / S4
const BUMP = { x1: SX + INNER_W, x2: 675, y1: 62, y2: 198 };   // grooming, wash, feed, office
const AISLE = { y1: 118, y2: 142 };         // gap between S2 and S3, main barn -> bump-out
const ARENA = { x1: -311, x2: -43, y1: 20, y2: 553 };          // outdoor arena, off the barn's west end
const PEN = { cx: ARENA.x1 + 52, cy: ARENA.y1 + 52, r: 40 };    // round pen, the arena's north-west corner
const NE_CUT = [[424, N_EDGE], [EAST, -96]];                     // the north row's cut-off north-east corner

const NORTH = [[WEST, N_EDGE], ...NE_CUT, [EAST, TOP], [WEST, TOP]];
const SOUTH = [[WEST, BOT], [EAST, BOT], [EAST, S_EDGE], [WEST, S_EDGE]];
const BARN = [
  [WEST, TOP], [EAST, TOP], [EAST, BUMP.y1], [BUMP.x2, BUMP.y1], [BUMP.x2, BUMP.y2],
  [EAST, BUMP.y2], [EAST, BOT], [WEST, BOT],
];

// Tap areas for each paddock, following the fences below. 1|2 jogs near the
// barn wall; 5 is the L wrapped around 6.
const JOG = [[SPLIT_W + 13, N_EDGE], [SPLIT_W + 13, TOP - 34], [SPLIT_W - 2, TOP]];
const PADDOCKS = {
  "paddock-1": [[WEST, N_EDGE], ...JOG, [WEST, TOP]],
  "paddock-2": [...JOG, [FENCE_X, TOP], [FENCE_X, N_EDGE]],
  "paddock-3": [[FENCE_X, N_EDGE], [SPLIT_E, N_EDGE], [SPLIT_E, TOP], [FENCE_X, TOP]],
  "paddock-4": [[SPLIT_E, N_EDGE], ...NE_CUT, [EAST, TOP], [SPLIT_E, TOP]],
  "paddock-5": [[SPLIT_E, BOT], [EAST, BOT], [EAST, S_EDGE], [FENCE_X, S_EDGE], [FENCE_X, SQUARE_Y], [SPLIT_E, SQUARE_Y]],
  "paddock-6": [[FENCE_X, BOT], [SPLIT_E, BOT], [SPLIT_E, SQUARE_Y], [FENCE_X, SQUARE_Y]],
  "paddock-7": [[SPLIT_W, BOT], [FENCE_X, BOT], [FENCE_X, S_EDGE], [SPLIT_W, S_EDGE]],
  "paddock-8": [[WEST, BOT], [SPLIT_W, BOT], [SPLIT_W, S_EDGE], [WEST, S_EDGE]],
};
const LIGHT = "#dfe6cf", DARK = "#e7ead3";   // neighbours alternate so each paddock reads on its own
const PADDOCK_FILL = {
  "paddock-1": LIGHT, "paddock-2": DARK, "paddock-3": LIGHT, "paddock-4": DARK,
  "paddock-5": LIGHT, "paddock-6": DARK, "paddock-7": LIGHT, "paddock-8": DARK,
};
const TARGET_FILL = "#f3e7b8";
// Where each paddock's number sits (barn frame); its horses stack below it.
const PADDOCK_LABEL = {
  "paddock-1": { n: 1, at: [(WEST + SPLIT_W) / 2, -150] },
  "paddock-2": { n: 2, at: [(SPLIT_W + 13 + FENCE_X) / 2, -150] },
  "paddock-3": { n: 3, at: [(FENCE_X + SPLIT_E) / 2, -150] },
  "paddock-4": { n: 4, at: [(SPLIT_E + EAST) / 2 - 20, -120] },
  "paddock-5": { n: 5, at: [(SPLIT_E + EAST) / 2, 400] },     // the L's east arm
  "paddock-6": { n: 6, at: [(FENCE_X + SPLIT_E) / 2, BOT + 30] },
  "paddock-7": { n: 7, at: [(SPLIT_W + FENCE_X) / 2, 360] },
  "paddock-8": { n: 8, at: [(WEST + SPLIT_W) / 2, 360] },
};
// Fence lines inside the paddock rows; everything but 2|3 is electric.
const FENCES = [
  { pts: [[FENCE_X, N_EDGE + 4], [FENCE_X, TOP - 4]] },
  { pts: [[SPLIT_W - 2, TOP - 4], [SPLIT_W + 13, TOP - 34], [SPLIT_W + 13, N_EDGE + 4]], electric: true },
  { pts: [[SPLIT_E, N_EDGE + 4], [SPLIT_E, TOP - 4]], electric: true },
  { pts: [[FENCE_X, BOT + 4], [FENCE_X, S_EDGE - 4]], electric: true },
  { pts: [[SPLIT_W, BOT + 4], [SPLIT_W, S_EDGE - 4]], electric: true },
  { pts: [[FENCE_X, SQUARE_Y], [SPLIT_E, SQUARE_Y], [SPLIT_E, BOT + 4]], electric: true },
];

const ROOMS = [
  { id: "zone-Stall 1", label: "Stall 1", x: SX, y: TOP, w: OUTER_W, h: 62 },
  { id: "zone-Stall 2", label: "Stall 2", x: SX, y: TOP + 62, w: INNER_W, h: AISLE.y1 - TOP - 62 },
  { id: "zone-Stall 3", label: "Stall 3", x: SX, y: AISLE.y2, w: INNER_W, h: BOT - 62 - AISLE.y2 },
  { id: "zone-Stall 4", label: "Stall 4", x: SX, y: BOT - 62, w: OUTER_W, h: 62 },
  { id: "zone-Porch N", label: "N Porch", x: PX, y: TOP, w: EAST - PX, h: 62, porch: true },
  { id: "zone-Porch S", label: "S Porch", x: PX, y: BOT - 62, w: EAST - PX, h: 62, porch: true },
];

// Doorways: a light bar drawn over a wall.
const DOORS = [
  [SX + 12, TOP, SX + OUTER_W - 12, TOP],               // Stall 1 -> Paddock 4
  [PX + 14, TOP, EAST - 14, TOP],                        // N Porch -> Paddock 4
  [SX + 12, BOT, SX + OUTER_W - 12, BOT],               // Stall 4 -> Paddock 5
  [PX + 14, BOT, EAST - 14, BOT],                        // S Porch -> Paddock 5
  [PX + 4, TOP + 62, SX + INNER_W - 4, TOP + 62],        // N Porch -> Stall 2
  [PX + 4, BOT - 62, SX + INNER_W - 4, BOT - 62],        // S Porch -> Stall 3
  [SX, TOP + 16, SX, TOP + 46],                          // aisle -> Stall 1
  [SX, TOP + 72, SX, AISLE.y1 - 10],                     // aisle -> Stall 2
  [SX, AISLE.y2 + 10, SX, BOT - 72],                     // aisle -> Stall 3
  [SX, BOT - 46, SX, BOT - 16],                          // aisle -> Stall 4
  [FENCE_X + 15, TOP, SX - 15, TOP],                     // aisle -> Paddock 3
  [FENCE_X + 15, BOT, SX - 15, BOT],                     // aisle -> Paddock 6
];

// The view box: everything after the turn, plus a margin and room for the compass.
const ARENA_PTS = [[ARENA.x1, ARENA.y1], [ARENA.x2, ARENA.y1], [ARENA.x2, ARENA.y2], [ARENA.x1, ARENA.y2]];
const ALL = [...NORTH, ...SOUTH, ...ARENA_PTS, [BUMP.x2, BUMP.y1], [BUMP.x2, BUMP.y2]].map(turn);
const VIEW = (() => {
  const xs = ALL.map((p) => p[0]), ys = ALL.map((p) => p[1]);
  const x = Math.min(...xs) - 20, y = Math.min(...ys) - 20;
  return { x, y, w: Math.max(...xs) + 20 - x, h: Math.max(...ys) + 20 - y };
})();
const LINE = 34;                             // line height for stacked horse names

function HorseTag({ h, x, y, anchor = "middle", selected, onPick, small }) {
  const pick = (e) => { e.stopPropagation(); onPick(h); };
  const cls = "pm-hname" + (small ? " sm" : "") + (selected ? " on" : "");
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

  // Upright names for one spot, centred on a barn-frame point.
  const names = (id, at, first = 36) => {
    const [x, y] = turn(at);
    const here = horsesAt(id);
    return (
      <>
        {here.map((h, i) => (
          <HorseTag key={h} h={h} small x={x} y={y + first + i * LINE} selected={selected === h} onPick={onPick} />
        ))}
        <HayTag text={hayAt(id)} x={x} y={y + first + here.length * LINE} />
      </>
    );
  };

  return (
    <figure className="pm-wrap">
      <svg viewBox={`${VIEW.x} ${VIEW.y} ${VIEW.w} ${VIEW.h}`} className={"pm-svg pm-real" + (readOnly ? " readonly" : "")} role="img"
        aria-label="Map: the barn at its real slant, Paddocks 1 to 4 on its north side, 8 to 5 on its south side, stalls and porches at the east end, outdoor arena off the west end">
        <g transform={`rotate(${ANG})`}>
          {/* outdoor arena + round pen, off the barn's west end */}
          <rect x={ARENA.x1} y={ARENA.y1} width={ARENA.x2 - ARENA.x1} height={ARENA.y2 - ARENA.y1}
            className={"tm-arena" + (isTarget("zone-Outdoor Arena") ? " target" : "")}
            onClick={() => place("zone-Outdoor Arena")} />
          <circle {...PEN} className={"tm-pen" + (isTarget("zone-Round Pen") ? " target" : "")}
            onClick={() => place("zone-Round Pen")} />

          {/* paddocks */}
          {Object.entries(PADDOCKS).map(([id, poly]) => (
            <polygon key={id} points={pts(poly)} fill={PADDOCK_FILL[id]}
              className={"pm-pad" + (isTarget(id) ? " target" : "")} onClick={() => place(id)} />
          ))}
          <polygon points={pts(NORTH)} className="pm-outline" />
          <polygon points={pts(SOUTH)} className="pm-outline" />
          {FENCES.map((f, i) => (
            <polyline key={i} points={pts(f.pts)} className={"pm-fence" + (f.electric ? " electric" : "")} />
          ))}

          {/* barn */}
          <polygon points={pts(BARN)} className="pm-barn" />
          <text x={(WEST + SX) / 2} y={(TOP + BOT) / 2 - 4} className="pm-barn-label">BARN</text>
          <text x={(WEST + SX) / 2} y={(TOP + BOT) / 2 + 28} className="pm-aisle-label">aisle</text>
          <text x={(BUMP.x1 + BUMP.x2) / 2} y={BUMP.y1 + 32} className="pm-room-label">
            {["Grooming", "& wash", "Feed room", "Office"].map((t, i) => (
              <tspan key={t} x={(BUMP.x1 + BUMP.x2) / 2} dy={i ? 22 : 0}>{t}</tspan>
            ))}
          </text>

          {/* stalls + porches */}
          {ROOMS.map((r) => (
            <g key={r.id} onClick={() => place(r.id)}>
              <rect x={r.x} y={r.y} width={r.w} height={r.h}
                className={(r.porch ? "pm-porch" : "pm-stall") + (isTarget(r.id) ? " target" : "")} />
              <text x={r.x + r.w / 2} y={r.y + r.h / 2 + 6} className="pm-small-label">{r.label}</text>
            </g>
          ))}
          {DOORS.map(([x1, y1, x2, y2], i) => (
            <line key={i} x1={x1} y1={y1} x2={x2} y2={y2} className="pm-door" />
          ))}
        </g>

        {/* names, upright; the halo keeps them clear of walls and fences */}
        <g className="pm-haloed" style={{ "--halo": "#f7f1e4" }}>
          {ROOMS.map((r) => (
            <g key={r.id} onClick={() => place(r.id)}>{names(r.id, [r.x + r.w / 2, r.y + r.h / 2], 10)}</g>
          ))}
        </g>
        {Object.entries(PADDOCK_LABEL).map(([id, p]) => {
          const [x, y] = turn(p.at);
          return (
            <g key={id} onClick={() => place(id)} className="pm-haloed"
              style={{ "--halo": isTarget(id) ? TARGET_FILL : PADDOCK_FILL[id] }}>
              <text x={x} y={y} textAnchor="middle" className="pm-pad-name">{p.n}</text>
              {names(id, p.at)}
            </g>
          );
        })}
        <g className="pm-haloed" style={{ "--halo": "#ecdcbd" }} onClick={() => place("zone-Outdoor Arena")}>
          {(() => {
            const [x, y] = turn([(ARENA.x1 + ARENA.x2) / 2, ARENA.y1 + 200]);
            return <>
              <text x={x} y={y} textAnchor="middle" className="tm-pasture-label">Outdoor</text>
              <text x={x} y={y + 24} textAnchor="middle" className="tm-pasture-sub">Arena</text>
            </>;
          })()}
          {names("zone-Outdoor Arena", [(ARENA.x1 + ARENA.x2) / 2, ARENA.y1 + 200], 56)}
        </g>
        <g className="pm-haloed" style={{ "--halo": "#e3cfa6" }} onClick={() => place("zone-Round Pen")}>
          {(() => {
            const [x, y] = turn([PEN.cx, PEN.cy]);
            return <text x={x} y={y + 6} textAnchor="middle" className="tm-pen-label">Round pen</text>;
          })()}
          {names("zone-Round Pen", [PEN.cx, PEN.cy], 36)}
        </g>

        {/* compass: true north */}
        <g className="pm-compass" transform={`translate(${VIEW.x + VIEW.w - 50}, ${VIEW.y + 60})`}>
          <path d="M0,-28 L10,4 L0,-4 L-10,4 Z" />
          <text x="0" y="28">N</text>
        </g>
      </svg>
      <figcaption className="pm-cap">
        {caption || <>Barn plan at its real angle, north up. Light gaps in the walls are doorways; dotted gold lines are electric fence. {selected
          ? <>Tap a paddock, stall, porch or the arena to move <strong>{selected}</strong>.</>
          : "Tap a horse's name to move them."}</>}
      </figcaption>
    </figure>
  );
}
