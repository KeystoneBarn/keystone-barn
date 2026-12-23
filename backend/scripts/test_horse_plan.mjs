// Run: node backend/scripts/test_horse_plan.mjs
import assert from "node:assert";
import { buildPlan, candidates, doneToday, swap } from "../../src/horsePlan.js";
let id = 0;
const g = (label, kind, target, ...days) => ({ id: ++id, label, kind, target, done: days.map((day) => ({ day })) });
const h = (name, status, goals) => ({ name, status, goals, days: [...new Set(goals.flatMap((x) => x.done.map((d) => d.day)))] });
const T = "2026-12-17", W = "2026-12-16";
const data = { date: T, horses: [
  h("Hugo", "ok", [g("Lesson", "r", 1), g("Practice ride", "r", 1, W), g("Poles", "g", 2)]),
  h("Stendahl", "ok", [g("Training ride", "r", 1), g("Poles", "g", 2)]),
  h("Avelin", "ask", [g("Practice ride", "r", 1)]),
  h("Mickey", "rest", [g("Fun ride", "r", 2)]),
  h("Qu", "walk", [g("Fun ride", "r", 1), g("Walk", "g", 5, W)]),
  h("Linka", "ok", [g("Lesson", "r", 1)]),
  h("Tammy", "ok", [g("Fun ride", "r", 2, T), g("Poles", "g", 2)]),
] };
const names = (p) => p.map((x) => x.horse);
const label = (p, n) => { const x = p.find((y) => y.horse === n); return data.horses.find((y) => y.name === n).goals.find((y) => y.id === x.goal).label; };
let c = candidates(data);
assert.deepEqual(names(c).sort(), ["Hugo", "Qu", "Stendahl", "Tammy"], "no ask, rest, or lesson-only horses");
assert.equal(c[0].horse, "Stendahl"); assert.equal(c.at(-1).horse, "Tammy", "worked today goes last");
assert.equal(label(c, "Qu"), "Walk"); assert.equal(label(c, "Hugo"), "Poles");
let p = buildPlan(data, 2);
assert.equal(p.length, 2);
let s = swap(data, 2, p, 0);
assert.notEqual(s.plan[0].horse, p[0].horse); assert.equal(s.plan[1].horse, p[1].horse, "the other card stays put");
for (let i = 0; i < 8; i++) { s = swap(data, 2, s.plan, 0, s.skipped); assert.equal(new Set(names(s.plan)).size, 2); assert(!names(s.plan).some((n) => ["Avelin", "Mickey", "Linka"].includes(n))); }
// a horse put on rest drops off a saved plan
data.horses[1].status = "rest";
assert(!names(buildPlan(data, 2, p)).includes("Stendahl"));
const tam = { horse: "Tammy", goal: data.horses[6].goals[0].id };
assert(!names(buildPlan(data, 2, [tam])).includes("Tammy"), "finished today: the next horse takes the place");

// a long day: something new every time, every horse worked once, then body work, never the same thing twice
const body = () => [g("Bemer", "b", 1), g("Targeted red light", "b", 2), g("PEMF", "b", 0)];
const names11 = ["Hugo", "DeNozzo", "Dahlia", "Ratatouille", "Stendahl", "Avelin", "Linka", "Ulyssa", "Tammy", "Mickey", "Qu"];
const day = { date: T, horses: names11.map((n) => h(n, { Avelin: "ask", Mickey: "rest", Qu: "walk" }[n] || "ok",
  [...(n === "Qu" ? [g("Walk", "g", 5)] : [g("Practice ride", "r", 1), g("Fun ride", "r", 1), g("Poles", "g", 2)]), ...body()])) };
let plan = [], did = [];
for (let i = 0; i < 100; i++) {
  const before = plan;
  plan = buildPlan(day, 4, plan);
  if (!plan.length) break;
  assert(before.slice(1).every((x) => plan.some((y) => y.goal === x.goal)), "the other cards stay");
  const x = day.horses.find((y) => y.name === plan[0].horse), goal = x.goals.find((y) => y.id === plan[0].goal);
  goal.done.push({ day: T, tick: i + 1 });
  if ("rg".includes(goal.kind)) x.days = [T];
  did.push([x.name, goal.label, goal.kind]);
}
const work = did.filter((d) => "rg".includes(d[2]));
assert.deepEqual(work.map((d) => d[0]).sort(), names11.filter((n) => n !== "Avelin" && n !== "Mickey").sort(), "all nine workable horses, once each");
assert.equal(did.filter((d) => d[2] === "b").length, 18, "then Bemer and one red light each; optional ones never");
assert(did.slice(0, 6).every((d) => d[2] !== "b"), "riding comes first");
assert.equal(new Set(did.map(String)).size, did.length);
assert.equal(doneToday(day).length, 27);
console.log("horse plan: all good");
