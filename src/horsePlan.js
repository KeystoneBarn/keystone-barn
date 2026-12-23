/*
  "Today's plan": which horses to suggest, and what. Pure functions, tested by
  backend/scripts/test_horse_plan.mjs.

  * Never a horse marked "Check with Meghann" or "Resting"; "Walk only" horses
    get their walk and nothing else.
  * Horses with the least done come first; one already worked today waits.
  * Body work never decides who's suggested; it's listed on the card (bodyLeft).
  * Lessons are booked with an instructor, so the plan never suggests one.
*/
export const left = (g) => Math.max(0, g.target - g.done.length);
const isWalk = (g) => /\bwalk\b/i.test(g.label);
const suggestable = (h, g) => left(g) > 0 && (g.kind === "r" || g.kind === "g") && !/\blesson\b/i.test(g.label)
  && (h.status !== "walk" || isWalk(g));

export const tally = (h, kinds = "rgbo") => h.goals.filter((g) => kinds.includes(g.kind)).reduce(([d, t], g) => [d + Math.min(g.done.length, g.target), t + g.target], [0, 0]);

export function candidates(data) {
  const out = [];
  for (const h of data.horses) {
    if (h.status !== "ok" && h.status !== "walk") continue;
    const open = h.goals.filter((g) => suggestable(h, g));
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

/* Keep what's already on this device's plan (even once it's done), then fill up
   to n. `saved` = [{horse, goal}], `skipped` = goal ids swapped away today. */
export function buildPlan(data, n, saved = [], skipped = []) {
  const horse = (name) => data.horses.find((h) => h.name === name);
  const goal = (s) => horse(s.horse)?.goals.find((g) => g.id === s.goal);
  const keep = saved.filter((s) => {
    const g = goal(s);
    if (!g) return false;
    if (g.done.some((d) => d.day === data.date)) return true;
    return ["ok", "walk"].includes(horse(s.horse).status) && suggestable(horse(s.horse), g);
  });
  const plan = keep.slice(0, n);
  const all = candidates(data);
  const free = (c) => !plan.some((p) => p.horse === c.horse) && !c.today;
  // Swapped-away horses only come back once everyone else has been offered.
  for (const pool of [all.filter((c) => !skipped.includes(c.goal)), skipped.map((id) => all.find((c) => c.goal === id)).filter(Boolean)]) {
    for (const c of pool) if (plan.length < n && free(c)) plan.push({ horse: c.horse, goal: c.goal });
  }
  return plan;
}

export function swap(data, n, plan, pos, skipped = []) {
  const gone = plan[pos];
  const nextSkipped = [...skipped.filter((id) => id !== gone.goal), gone.goal];
  const rest = plan.filter((_, i) => i !== pos);
  const next = buildPlan(data, n, rest, nextSkipped);
  const added = next.find((p) => !rest.some((r) => r.horse === p.horse));
  if (!added || added.horse === gone.horse) return { plan, skipped };       // nobody else to offer
  rest.splice(pos, 0, added);
  return { plan: rest, skipped: nextSkipped };
}

export function why(h, g) {
  const [done, total] = tally(h, "rg");
  if (isWalk(g)) return `${g.done.length} of ${g.target} walks done this week.`;
  if (!h.days.length) return "Nothing yet this week.";
  if (g.kind === "g") return `${g.done.length} of ${g.target} done this week.`;
  return `${done} of ${total} rides and ground work done this week.`;
}

export const bodyLeft = (h) => h.goals.filter((g) => g.kind === "b" && left(g) > 0)
  .map((g) => (/^(bemer|pemf)/i.test(g.label) ? g.label : g.label.toLowerCase()) + (left(g) > 1 ? ` ×${left(g)}` : ""));
