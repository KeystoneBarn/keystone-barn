// Week prep for courses, tapers and closed history, on records built by
// backend/scripts/test_course_history.py from Health Log fixtures (read 2026-12-19).
//
//     python3 backend/scripts/test_course_history.py && node backend/scripts/test_course_week.mjs
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { buildWeek, recordLabel } from "../../src/weekPrep.js";

const records = JSON.parse(readFileSync(new URL("./fixtures_course_records.json", import.meta.url)));
const group = (w, horse, product, when = "am") => w.horses.find((h) => h.horse === horse)?.[when].find((g) => g.product === product);
const rows = (g) => g.segments.map((s) => [s.from, s.to, s.qty, s.unit, s.planned ? "planned" : s.given ? "given" : "-", !!s.seeTaper]);

// --- Hugo, Dec 21-27: 4/day Dec 21-23, 3/day Dec 24-26, 2 on Dec 27, all planned
{
  const w = buildWeek(records, "2026-12-21");
  const dex = group(w, "Hugo", "Dex (oral)");
  assert.ok(dex, "Dex is in Hugo's AM bucket");
  assert.deepEqual(rows(dex), [
    ["2026-12-21", "2026-12-23", 4, "tablets", "planned", false],
    ["2026-12-24", "2026-12-26", 3, "tablets", "planned", false],
    ["2026-12-27", "2026-12-27", 2, "tablets", "planned", false],
  ]);
  assert.ok(!group(w, "Hugo", "Dex (oral)", "pm"), "no PM line");
  assert.equal(w.totals.find((t) => t.product === "Dex (oral)").qty, 4 * 3 + 3 * 3 + 2);
  assert.ok(!w.gaps.some((g) => g.record.id === "1dg0kkxx7uf"), "no blank-Value or taper warning");
  assert.deepEqual(w.changes.filter((c) => c.horse === "Hugo").map((c) => [c.date, c.from?.qty, c.to?.qty]),
    [["2026-12-21", 5, 4], ["2026-12-24", 4, 3], ["2026-12-27", 3, 2]]);
  // Dahlia ended Dec 17, Ulyssa ends Dec 20: neither is in this week
  assert.ok(!w.horses.some((h) => h.horse === "Dahlia"), "Dahlia not in Dec 21-27");
  assert.ok(!group(w, "Ulyssa", "Cetirizine"), "Ulyssa not in Dec 21-27");
  assert.equal(recordLabel(dex.segments[0].record), "Hugo: Dex (oral) course, Dec 18 – Jan 1");
}

// --- Dec 14-20: Hugo day 1 given, days 2-3 planned; Dahlia through Dec 17; Ulyssa through Dec 20
{
  const w = buildWeek(records, "2026-12-14");
  assert.deepEqual(rows(group(w, "Hugo", "Dex (oral)")), [
    ["2026-12-18", "2026-12-18", 5, "tablets", "given", false],
    ["2026-12-19", "2026-12-20", 5, "tablets", "planned", false],
  ]);
  const meth = group(w, "Dahlia", "Methocarbamol 500 mg");
  assert.ok(meth, "Dahlia's completed course still shows in its week");
  assert.deepEqual(meth.segments.map((s) => [s.from, s.to, s.qty, s.given]), [["2026-12-14", "2026-12-17", 30, true]]);
  assert.deepEqual(group(w, "Ulyssa", "Cetirizine").segments.map((s) => [s.from, s.to]), [["2026-12-14", "2026-12-20"]]);
  assert.ok(!w.conflicts.length);
}

// --- Dec 28 - Jan 3: the rest of the taper, nothing past Jan 1
{
  const w = buildWeek(records, "2026-12-28");
  assert.deepEqual(rows(group(w, "Hugo", "Dex (oral)")).map((r) => [r[0], r[1], r[2]]),
    [["2026-12-28", "2026-12-29", 2], ["2026-12-30", "2027-01-01", 1]]);
}

// --- a day whose amount can't be read shows "See taper plan", never a repeated amount
{
  const hugo = records.find((r) => r.id === "1dg0kkxx7uf");
  const holes = { ...hugo, doses: hugo.doses.map((d) => (d.date === "2026-12-22" ? { ...d, qty: null } : d)) };
  const w = buildWeek([holes], "2026-12-21");
  assert.deepEqual(rows(group(w, "Hugo", "Dex (oral)")).slice(0, 3), [
    ["2026-12-21", "2026-12-21", 4, "tablets", "planned", false],
    ["2026-12-22", "2026-12-22", null, null, "planned", true],
    ["2026-12-23", "2026-12-23", 4, "tablets", "planned", false],
  ]);
  // and a taper with no dose subtasks at all: every day, plus a note to fix the record
  const bare = buildWeek([{ ...hugo, doses: [] }], "2026-12-21");
  assert.ok(group(bare, "Hugo", "Dex (oral)").segments.every((s) => s.seeTaper && s.qty == null));
  assert.ok(bare.gaps.some((g) => /See taper plan/.test(g.problem)));
  assert.equal(bare.totals.length, 0);
}

// --- a closed record yields to an open one on the same days (no false conflict)
{
  const dahlia = records.find((r) => r.horse === "Dahlia");
  const next = { ...dahlia, id: "next", closed: false, closed_on: null, status: "in progress", start: "2026-12-16", end: null, qty: 20, doses: [] };
  const w = buildWeek([dahlia, next], "2026-12-14");
  assert.equal(w.conflicts.length, 0);
  assert.deepEqual(group(w, "Dahlia", "Methocarbamol 500 mg").segments.map((s) => [s.from, s.to, s.qty]),
    [["2026-12-14", "2026-12-15", 30], ["2026-12-16", "2026-12-20", 20]]);
}

console.log("course week ok");
