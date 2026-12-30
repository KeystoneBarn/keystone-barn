/*
  The short facts at the top of a horse's page, from the ClickUp profile. Profile
  lines pick up research notes over time ("passport says chestnut; USEF says bay"),
  so these keep only the fact: every page reads like Dahlia's.
*/
const plain = (v) => String(v || "").replace(/\[([^\]]*)\]\([^)]*\)/g, "$1").replace(/\*\*/g, "").trim();
const UNSET = /^(none|unknown|n\/?a|not (known|verified|recorded)|tbd|-|—)\b/i;
const COLORS = /\b(?:(?:dark|light|red|liver|blood|seal|dapple|flea-bitten|blue|bay|brown|grey|gray|white|yellow) )?(?:bay|chestnut|dun|grullo|grulla|black|gray|grey|palomino|buckskin|roan|sorrel|pinto|cremello|brown|white)\b/i;
const cap = (s) => s && s[0].toUpperCase() + s.slice(1);

/** Up to the first bracket, comma, semicolon or full stop. */
export const short = (v) => {
  const s = plain(v).split(/\s*\(|[,;]|\.(?:\s|$)|:\s/)[0].trim();
  return !s || UNSET.test(s) ? null : cap(s);
};
export const colorOf = (v) => cap(COLORS.exec(plain(v))?.[0]) || short(v);
/** "17.2h", "14.1 hh (measured Oct 2026)", "15 hands" -> "17.2 hands" */
export const heightOf = (v) => { const m = /\b(1[0-9](?:\.[0-3])?)\s*(?:hh|h|hands?)\b/i.exec(plain(v)) || /^\s*(1[0-9](?:\.[0-3])?)(?![\d.])/.exec(plain(v)); return m && `${m[1]} hands`; };
/** Profile "Clip" line: "Irish clip (Meghann, Dec 29 ...)" -> "Irish clip". Null if not clipped. */
export const clipOf = (v) => { const s = short(v); return s && !/^(?:no|not|never|unclipped|grown (?:out|back))\b/i.test(s) ? s : null; };
export const registeredName = (v) => { const s = plain(v).split(/\s+\(/)[0].trim(); return UNSET.test(s) ? null : s || null; };

/** "2015-05-20" -> "11 yrs, born May 20, 2015" */
export function ageAndBirth(dob, now = new Date()) {
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(plain(dob));
  if (!m) return null;
  const born = new Date(+m[1], +m[2] - 1, +m[3]);
  const age = now.getFullYear() - born.getFullYear() - (now < new Date(now.getFullYear(), born.getMonth(), born.getDate()) ? 1 : 0);
  return `${age} yrs, born ${born.toLocaleDateString("en-US", { month: "short", day: "numeric", year: "numeric" })}`;
}

/** Diagnoses, one per box. Commas inside brackets don't split; "none known" isn't a diagnosis. */
export const diagnoses = (v) => plain(v).split(/,(?![^(]*\))/).map((c) => c.trim())
  .filter((c) => c && !UNSET.test(c) && !/^no\b.*\b(condition|issue|diagnos|concern)/i.test(c));
