/*
  Blanketing: which horse wears what tonight.

  Blankets come live from the ClickUp 🚜 Tack & Equipment list (/api/tack
  `blankets`), each with its horse(s), size, fill and the maker's temperature
  range ("approximately 10°F to 46°F" in the description). Tonight's low comes
  from the 🌤️ Daily Wx Log (/api/board `weather`).

  Who and what (Dec 2026 on): each horse's profile "Blanketing guideline"
  (/api/horses) lists its own steps, "Below 25°F use the purple Equinavia
  300g"; the coldest step that applies tonight is the pick, matched to the
  horse's own blanket by name. Old-style "Keep blanketed" → the barn rule below. A Fjord that's clipped, or that Meghann "keeps an
  eye on" in the cold → the check list. Everyone else grows a coat, even if
  they own blankets (Qu, winter 2026).

  What: Meghann's 40 / 20 / 0 rule (TIERS) on tonight's feels-like low: the
  wind chill (Wren's posted Wind Chill, else the NWS formula from the wind),
  then WET_PENALTY colder when real rain or snow is forecast (by amount; the
  chance alone doesn't count, Dec 28 2026). The horse's own blanket
  for that tier is found by name (Atlantic / Silver) in Tack & Equipment.
*/

export const WET_PENALTY = 5;          // °F colder when it's wet
export const WET_INCHES = 0.1;         // this much forecast counts as wet; a high % chance alone doesn't
export const RAIN_INCHES = 0.25;       // "really raining", for steps that say so (Avelin)

// Rough ranges by fill (g) for blankets without the maker's numbers.
const FILL_RANGES = [
  { max: 0, low: 40, high: 55 },       // sheet
  { max: 150, low: 30, high: 50 },     // lightweight
  { max: 250, low: 15, high: 45 },     // mediumweight
  { max: 9999, low: -10, high: 30 },   // heavyweight
];

export function rangeOf(b) {
  if (b.low_f != null && b.high_f != null) return { low: b.low_f, high: b.high_f, est: false };
  if (b.fill_g == null) return null;
  const r = FILL_RANGES.find((x) => b.fill_g <= x.max);
  return { low: r.low, high: r.high, est: true };
}

export function weightLabel(b) {
  if (b.fill_g == null) return null;
  if (b.fill_g === 0) return "Sheet";
  if (b.fill_g <= 150) return `Light ${b.fill_g}g`;
  if (b.fill_g <= 250) return `Medium ${b.fill_g}g`;
  return `Heavy ${b.fill_g}g`;
}

export function isWet(weather) {
  if (!weather) return false;
  return (weather.precip_in ?? 0) >= WET_INCHES;
}

// Really raining, not snowing: enough of it, not posted as snow, and a day
// that gets above freezing.
export function isPouring(weather) {
  if (!weather || weather.precip_snow) return false;
  return (weather.precip_in ?? 0) >= RAIN_INCHES && (weather.high ?? weather.low ?? 0) > 32;
}

// NWS wind chill: defined for 50°F and below with wind over 3 mph.
export function windChill(weather) {
  if (weather?.low == null) return null;
  const t = weather.low;
  if (weather.wind_chill != null) return Math.min(t, weather.wind_chill);
  const v = weather.wind_mph;
  if (v == null || v <= 3 || t > 50) return t;
  const f = v ** 0.16;
  return Math.round(35.74 + 0.6215 * t - 35.75 * f + 0.4275 * t * f);
}

export function feelsLike(weather) {
  const chill = windChill(weather);
  if (chill == null) return null;
  return chill - (isWet(weather) ? WET_PENALTY : 0);
}

// Indoor-only quilts (Bucas Quilt Stay-Dry) never go out as a turnout alone.
export const isIndoorQuilt = (b) => /\bquilt\b/i.test(b?.name || "");

export function blanketsFor(horse, blankets) {
  return (blankets || []).filter((b) => (b.horses || []).includes(horse));
}

// Meghann's barn rule (Nov 25, 2026), by tonight's feels-like low. Checked
// coldest first. `match` finds the horse's own blanket by name in ClickUp.
// DeNozzo's is named "Power Turnout Extra 300g" (Silver/Navy, no "Silver" in the name).
const WARM = /silver|power turnout extra/i;
export const TIERS = [
  { below: 0, match: WARM, label: "Warm blanket (Silver Bucas) + neck piece", neck: true,
    note: "Below 0°F: for sure the warm blanket and neck piece." },
  { below: 20, match: WARM, label: "Silver Bucas", neck: false, maybe: true,
    note: "Below 20°F: probably the Silver Bucas. Ask Meghann if unsure." },
  { below: 40, match: /atlantic/i, label: "Atlantic 200g", neck: false,
    note: "Below 40°F: the 200g Atlantic." },
];

export function tierFor(t) {
  if (t == null) return null;
  return TIERS.find((x) => t < x.below) || null;
}

// Who's on the plan comes from each horse's profile ("Blanketing guideline"
// line), not from who owns a blanket. Since Dec 2026 the guidelines carry
// each horse's own steps ("Below 25°F use the purple Equinavia 300g"); the
// old "Keep blanketed" wording still falls back to the barn-wide TIERS.
const BLANKETED = /keep blanketed/i;
const CLIPPED = /\bclipped (?:on|for|across|over)\b/i;
const DELICATE = /keep an eye/i;
const STEP = /\bbelow\s+(-?\d+)\s*°?\s*F\b/i;
const MAIN = /\b(?:use|wear|consider)\b/i;
const ACTION = /\b(?:use|wear|consider|add|layer)/i;
const WATCH = /keep an eye|\bcheck\b/i;
const MAYBE = /\b(?:consider|can|may)\b/i;
// Conditions a step can carry besides its temperature:
const IF_WET = /\bwhen wet and below\b/i;            // "When wet and below 25°F, wear ..."
const IF_POURING = /\breally raining\b/i;            // "Check on her if it's really raining and below 40°F"
const CHILL_ONLY = /\bwind chill alone\b/i;          // "... if the wind chill alone is below -15°F"
const WET_NECK = /\bwhen wet, add its neck\b/i;      // whole guideline: neck only in real rain or snow

// Does this step apply in this weather? (t = feels-like)
function applies(s, t, weather) {
  if (s.ifWet && !isWet(weather)) return false;
  if (s.ifPouring && !isPouring(weather)) return false;
  return (s.chillOnly ? windChill(weather) : t) < s.below;
}

// A blanket named in a step, matched to the horse's own by name.
const NAMED = [
  [/atlantic/i, /atlantic/i],
  [/equinavia/i, /equinavia/i],
  [/power turnout|silver/i, /power turnout|silver/i],
  [/quilt/i, /quilt/i],
];

// "Below 40°F feels-like, use the navy Atlantic 200g; below 25°F use the
// purple Equinavia 300g." -> one step per threshold.
export function stepsOf(guideline) {
  const out = [];
  for (const raw of (guideline || "").split(/(?<=[.;])\s+/)) {
    const m = STEP.exec(raw);
    if (!m) continue;
    const text = raw.trim().replace(/;$/, ".").replace(/^./, (c) => c.toUpperCase());
    const kind = WATCH.test(text) ? "check" : ACTION.test(text) ? "blanket" : null;
    if (kind) out.push({ below: Number(m[1]), text, kind, main: kind === "blanket" && MAIN.test(text), maybe: MAYBE.test(text),
      ifWet: IF_WET.test(text), ifPouring: IF_POURING.test(text), chillOnly: CHILL_ONLY.test(text) });
  }
  return out;
}

export function winterPlan(profile) {
  const g = profile?.["Blanketing guideline"] || "";
  if (!g.trim()) return "manual";          // no rule on file: don't guess from inventory
  if (BLANKETED.test(g)) return "blanket";
  const steps = stepsOf(g);
  if (steps.some((s) => s.kind === "blanket")) return "own";
  if (steps.some((s) => s.kind === "check")) return "watch";
  if (/fjord/i.test(profile?.Breed || "") && (CLIPPED.test(g) || DELICATE.test(g))) {
    return CLIPPED.test(g) ? "clipped" : "delicate";
  }
  return "natural";
}

const inches = (s) => {
  const m = /(\d+(?:\.\d+)?)/.exec(s || "");
  return m ? `${m[1]}"` : null;
};

const shortName = (b) => b.name.replace(/^.*\|\s*/, "").replace(/^Bucas\s+/i, "").replace(/\s*with neck piece/i, "").replace(/\s*\(.*\)\s*$/, "");

function ownPick(horse, h, own, t, weather) {
  const steps = stepsOf(h.profile["Blanketing guideline"]).filter((s) => s.kind === "blanket");
  // Wet-only steps don't count toward the "no blanket" cutoff on a dry night.
  const wet = isWet(weather);
  const open = steps.filter((s) => wet || !s.ifWet);
  const warmest = Math.max(...(open.length ? open : steps).map((s) => s.below));
  const dry = !wet && steps.some((s) => s.ifWet);
  const on = t == null ? null : steps.filter((s) => applies(s, t, weather));
  const g = h.profile["Blanketing guideline"];
  const said = /(\d+)[- ]inch/i.exec(g);
  const row = { horse, size: inches(h.profile["Blanket Size"]) || own[0]?.size || (said ? `${said[1]}"` : null), warmest, dry };
  if (on == null) return { ...row, on: null };
  if (!on.length) return { ...row, on: false };
  const mains = on.filter((s) => s.main).sort((a, b) => a.below - b.below);
  const main = mains[0] || on.sort((a, b) => a.below - b.below)[0];
  // The first blanket the step names ("silver Power Turnout ... or purple Equinavia").
  const named = NAMED.map((n) => [n, main.text.search(n[0])]).filter(([, i]) => i >= 0).sort((a, b) => a[1] - b[1]).map(([n]) => n)[0];
  const item = named ? own.find((b) => named[1].test(b.name)) || null : null;
  // "with neck." is a must; "with neck for wind, rain or snow" stays in the text.
  const neck = /with (?:its )?neck\b(?!\s+(?:for|as))/i.test(main.text) || on.some((s) => /^below -?\d+\s*°?F,?\s*add its neck\.?$/i.test(s.text))
    || (wet && WET_NECK.test(g));
  return {
    ...row, on: true, item, maybe: main.maybe,
    label: item ? shortName(item) + (neck ? " + neck" : "")
      : `Any fitting ${row.size ? row.size + " " : ""}${(/(\d+)\s*g\b/.exec(main.text) || [])[1] ? (/(\d+)\s*g\b/.exec(main.text))[1] + "g " : ""}blanket`,
    text: main.text,
    extras: on.filter((s) => s !== main && !mains.includes(s)).sort((a, b) => b.below - a.below).map((s) => s.text),
  };
}

function tierPick(horse, h, own, t) {
  const tier = tierFor(t);
  const row = { horse, size: inches(h.profile["Blanket Size"]) || own[0]?.size || null, warmest: TIERS[TIERS.length - 1].below };
  if (t == null) return { ...row, on: null };
  if (!tier) return { ...row, on: false };
  const item = own.find((b) => tier.match.test(b.name)) || null;
  return {
    ...row, on: true, item, maybe: !!tier.maybe,
    label: item ? shortName(item) + (tier.neck ? " + neck" : "") : tier.label,
    text: tier.note, extras: [],
  };
}

// Tonight's lineup -> { t, blanket: [...], check: [...], manual: [...] }
//   blanket: { horse, size, on, item, label, text, extras, maybe, warmest }
//            on: true = blanket tonight, false = warm enough, null = no weather
//   check:   { horse, why }  horses to look in on tonight
//   manual:  [horse]         no blanketing rule in their profile
export function lineup(horses, blankets, weather) {
  const t = feelsLike(weather);
  const blanket = [];
  const check = [];
  const manual = [];
  for (const [horse, h] of Object.entries(horses || {}).sort(([a], [b]) => a.localeCompare(b))) {
    const plan = winterPlan(h?.profile);
    const own = blanketsFor(horse, blankets);
    if (plan === "own") blanket.push(ownPick(horse, h, own, t, weather));
    else if (plan === "blanket") blanket.push(tierPick(horse, h, own, t));
    else if (plan === "manual") manual.push(horse);
    else if (plan === "watch") {
      const s = stepsOf(h.profile["Blanketing guideline"]).filter((x) => x.kind === "check");
      const hit = t == null ? s[0] : s.find((x) => applies(x, t, weather));
      if (hit) check.push({ horse, why: "watch", text: hit.text });
    } else if (plan !== "natural") check.push({ horse, why: plan, legacy: true });
  }
  // Old-style clipped/delicate Fjords: only when someone's blanketed tonight.
  const anyOn = blanket.some((r) => r.on);
  return { t, blanket, check: check.filter((c) => !c.legacy || anyOn), manual };
}

// Staff-facing rules. Sources: Dr. Erin Wilson's notes in the Horse
// Healthcare Wiki ("Blanketing & Seasonal Care") and the makers' ranges.
export const GUIDELINES = [
  {
    title: "Go by the feels-like low and the horse's own plan",
    body: "Each horse's profile says which blanket goes on below which temperature; the lineup above follows it. Blankets go on in the evening.",
  },
  {
    title: "Wind and wet count as colder",
    body: `On a windy night the site goes by the wind chill. Real rain or snow in the forecast (${WET_INCHES} inch or more) counts ${WET_PENALTY}°F colder on top; a high chance of a trace doesn't. Only waterproof turnouts go out in the wet.`,
  },
  {
    title: "Look in on anyone on the check list",
    body: "The lineup names the Fjords to check on, only on nights cold or wet enough for them. Shivering, tucked up, not eating, or GI upset means tell Meghann.",
  },
  {
    title: "Everyone else grows a coat",
    body: "Horses not on the list are normally naked, even if they own a blanket. Use your judgement: if one is cold for the conditions, blanket them and tell Meghann. Hay is their heater: make sure there's plenty out on cold nights.",
  },
  {
    title: "No rule or no weather? Check manually",
    body: "If a horse has no blanketing rule yet, or tonight's weather isn't posted, look at the horse and the conditions yourself. The site won't guess from what's in the tack room.",
  },
  {
    title: "Never blanket a wet or sweaty horse",
    body: "A blanket over a damp coat traps the cold. Towel them off or wait until they're dry first.",
  },
  {
    title: "Check the fit every time",
    body: "Slide a hand under at the withers and shoulders: no rubs, no pressure. Belly straps a hand's width below the belly, leg straps crossed and looped through each other.",
  },
  {
    title: "Off in the morning",
    body: "Blankets come off at morning feed once the day warms past 40°F. Sweat under it means it was too warm: go lighter next time and tell Meghann.",
  },
];
