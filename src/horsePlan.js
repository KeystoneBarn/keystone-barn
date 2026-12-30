/*
  "Today's plan": which horses to suggest, and what. Pure functions, tested by
  backend/scripts/test_horse_plan.mjs.

  * Never a horse marked "Check with Meghann" or "Resting"; "Walk only" horses
    get their walk and nothing else.
  * Horses with the least done come first; one already worked today waits.
  * Body work is listed on the card (bodyLeft). It gets cards of its own once every
    horse that can be worked has been.
  * Lessons are booked with an instructor, so the plan never suggests one.
  * Usual days: a goal with its own weekday is only offered on that day ("Planned
    today", in HorseWeek.jsx), and that horse isn't suggested for anything else then.
  * The day between two planned rides is an easy day: no rides. Poles are fine (Meghann).
  * At its most rides a week (done + planned), a horse isn't suggested for rides.
*/
export const left = (g) => Math.max(0, g.target - g.done.length);
const isWalk = (g) => /\bwalk\b/i.test(g.label);
const isDrive = (x) => /\bdriv/i.test(x);
/* Planned this week and not done or skipped. */
export const planned = (h) => (h.usual || []).filter((u) => !u.done && !u.skipped);
export const plannedOn = (h, day) => (h.status === "ok" ? planned(h).filter((u) => u.day === day) : []);
const plus = (iso, n) => { const d = new Date(iso + "T12:00Z"); d.setUTCDate(d.getUTCDate() + n); return d.toISOString().slice(0, 10); };
/* The day between two planned rides, like Monday between Sunday training and a Tuesday lesson. */
export function easyDay(h, day) {
  const us = h.usual || [], days = new Set([...us.filter((u) => !u.skipped).map((u) => u.day), ...us.flatMap((u) => [plus(u.usual, 7), plus(u.usual, -7)])]);
  return !days.has(day) && days.has(plus(day, -1)) && days.has(plus(day, 1));
}
export const ridesDone = (h) => h.goals.filter((g) => g.kind === "r" && !isDrive(g.label)).reduce((n, g) => n + g.done.length, 0)
  + (h.extras || []).filter((x) => x.kind === "r" && !isDrive(x.what)).length;
export const atLimit = (h) => !!h.max_rides && ridesDone(h) + planned(h).length >= h.max_rides;
const canRide = (h, g, day) => !easyDay(h, day) && (isDrive(g.label) || !atLimit(h));
const suggestable = (h, g, day) => left(g) > 0 && !(h.usual || []).some((u) => u.goal === g.id) && (g.kind !== "r" || canRide(h, g, day)) && (g.kind === "r" || g.kind === "g") && !/\blesson\b/i.test(g.label)
  && (h.status !== "walk" || isWalk(g));

export const tally = (h, kinds = "rgbo") => h.goals.filter((g) => kinds.includes(g.kind)).reduce(([d, t], g) => [d + Math.min(g.done.length, g.target), t + g.target], [0, 0]);

export function candidates(data) {
  const out = [];
  for (const h of data.horses) {
    if (h.status !== "ok" && h.status !== "walk") continue;
    if (plannedOn(h, data.date).length) continue;
    const open = h.goals.filter((g) => suggestable(h, g, data.date));
    if (!open.length) continue;
    const [done, total] = tally(h, "rg");
    // Rides first, unless they're ahead of the ground work.
    const share = (k) => { const gs = h.goals.filter((g) => g.kind === k); const t = gs.reduce((n, g) => n + g.target, 0); return t ? gs.reduce((n, g) => n + Math.min(g.done.length, g.target), 0) / t : 1; };
    const kind = share("g") < share("r") ? "g" : "r";
    const goal = open.find((g) => g.kind === kind) || open[0];
    out.push({ horse: h.name, goal: goal.id, share: done / total, today: h.days.includes(data.date) });
  }
  return out.sort((a, b) => (a.today - b.today) || (a.share - b.share));
}

/* Once the riding is covered: body work (or another weekly goal), least done first. */
export function bodyCandidates(data) {
  const did = (h) => h.goals.some((g) => (g.kind === "b" || g.kind === "o") && g.done.some((d) => d.day === data.date))
    || [...(h.extras || []), ...(h.body || []), ...(h.other || [])].some((x) => x.day === data.date && x.kind !== "r" && x.kind !== "g");
  const out = [];
  for (const h of data.horses) {
    if (h.status !== "ok" && h.status !== "walk") continue;
    const open = h.goals.filter((g) => (g.kind === "b" || g.kind === "o") && left(g) > 0 && !g.done.some((d) => d.day === data.date));
    if (!open.length) continue;
    const [done, total] = tally(h, "bo");
    const goal = open.reduce((a, g) => (g.done.length / g.target < a.done.length / a.target ? g : a));
    out.push({ horse: h.name, goal: goal.id, share: done / total, today: did(h) });
  }
  return out.sort((a, b) => (a.today - b.today) || (a.share - b.share));
}

/* The next n things to do. Something finished drops off and the next one takes
   its place: every horse that can be worked, then body work. What's already on
   this device's plan stays put. `saved` = [{horse, goal}], `skipped` = goal ids
   swapped away today. */
export function buildPlan(data, n, saved = [], skipped = []) {
  const work = candidates(data).filter((c) => !c.today), body = bodyCandidates(data), all = [...work, ...body];
  const plan = [];
  const add = (c) => { if (plan.length < n && !plan.some((p) => p.horse === c.horse)) plan.push({ horse: c.horse, goal: c.goal }); };
  for (const s of saved) {
    const h = data.horses.find((x) => x.name === s.horse), g = h?.goals.find((x) => x.id === s.goal);
    if (!g) continue;
    const c = (g.kind === "r" || g.kind === "g" ? work : body.filter((x) => !x.today)).find((x) => x.horse === s.horse);
    if (c && (g.id === c.goal || (g.kind === "r" || g.kind === "g" ? suggestable(h, g, data.date) : left(g) > 0))) add(s);
  }
  all.filter((c) => !skipped.includes(c.goal)).forEach(add);
  // Swapped-away ones only come back once everything else has been offered.
  skipped.map((id) => all.find((c) => c.goal === id)).filter(Boolean).forEach(add);
  return plan;
}

export function swap(data, n, plan, pos, skipped = []) {
  const gone = plan[pos];
  const nextSkipped = [...skipped.filter((id) => id !== gone.goal), gone.goal];
  const rest = plan.filter((_, i) => i !== pos);
  const added = buildPlan(data, n, rest, nextSkipped).find((p) => !rest.some((r) => r.goal === p.goal));
  if (!added || added.goal === gone.goal) return { plan, skipped };         // nothing else to offer
  rest.splice(pos, 0, added);
  return { plan: rest, skipped: nextSkipped };
}

/* Everything done today, by anyone. */
export const doneToday = (data) => data.horses.flatMap((h) => [
  ...h.goals.flatMap((g) => g.done.filter((d) => d.day === data.date).map((d) => ({ ...d, horse: h.name, label: g.label, kind: g.kind, goal: g.id }))),
  ...(h.extras || []).filter((x) => x.day === data.date).map((x) => ({ ...x, horse: h.name, label: x.what })),
]);

export function why(h, g, day) {
  const [done, total] = tally(h, "rg");
  if (g.kind === "b" && !tally(h, "b")[0]) return "No body work yet this week.";
  if (g.kind === "b" || g.kind === "o") return `${g.done.length} of ${g.target} done this week.`;
  if (g.kind === "g" && easyDay(h, day)) return "Easy day, between two rides.";
  if (isWalk(g)) return `${g.done.length} of ${g.target} walks done this week.`;
  if (!h.days.length) return "Nothing yet this week.";
  if (g.kind === "g") return `${g.done.length} of ${g.target} done this week.`;
  return `${done} of ${total} rides and ground work done this week.`;
}

export const bodyLeft = (h) => h.goals.filter((g) => g.kind === "b" && left(g) > 0)
  .map((g) => (/^(bemer|pemf)/i.test(g.label) ? g.label : g.label.toLowerCase()) + (left(g) > 1 ? ` ×${left(g)}` : ""));
