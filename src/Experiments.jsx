import { useMemo, useState } from "react";
import {
  STATIC_PROGRAMS, TIMELINE,
  mergeLivePrograms,
} from "./experimentsData";
import { useExperiments } from "./useExperiments";
import { findExercise, photoFor } from "./exerciseLibrary";

const API = (typeof import.meta !== "undefined" && import.meta.env && import.meta.env.DEV)
  ? "http://localhost:8000"
  : "";
const EBO_URL = "https://www.equinebodyworkonline.com/";

const WEEK_COLORS = ["#2563eb", "#16a34a", "#ca8a04", "#9333ea"];
const weekColor = (num) => WEEK_COLORS[(num - 1) % WEEK_COLORS.length];
const DAY_MS = 86400000;

function parseLocalDate(iso) {
  const [y, m, d] = iso.split("-").map(Number);
  return new Date(y, m - 1, d);
}

const shortDate = (d) => d.toLocaleDateString(undefined, { weekday: "short", month: "short", day: "numeric" });

// GPW grids run Monday–Sunday, so Week 1 Monday is the first Monday on or
// after the ClickUp start date (a Sunday 9/13 start -> Mon 9/14). Counting
// weeks straight from the start date put every Sunday in the wrong week.
function planAnchor(program) {
  const start = parseLocalDate(program.startDate);
  const toMonday = (8 - start.getDay()) % 7;
  return new Date(start.getFullYear(), start.getMonth(), start.getDate() + toMonday);
}

function dayAt(program, index) {
  const week = program.weeks[Math.floor(index / 7)];
  if (!week) return null;
  const anchor = planAnchor(program);
  const date = new Date(anchor.getFullYear(), anchor.getMonth(), anchor.getDate() + index);
  return { week: week.num, date, ...week.days[index % 7] };
}

const dateKey = (d) => `${d.getFullYear()}-${d.getMonth() + 1}-${d.getDate()}`;

// Same text for several horses shows once with their names; differences show per horse.
function byText(workouts, field) {
  const groups = [];
  workouts.forEach((w) => {
    if (!w[field]) return;
    const g = groups.find((x) => x.text === w[field]);
    if (g) g.horses.push(w.horse);
    else groups.push({ text: w[field], horses: [w.horse] });
  });
  return groups;
}

function programProgress(program) {
  const today = new Date();
  today.setHours(0, 0, 0, 0);

  if (!program.weeks.length) {
    const start = parseLocalDate(program.startDate);
    const due = parseLocalDate(program.dueDate);
    if (today < start) return { label: `Starts ${shortDate(start)}`, currentWeek: null };
    if (today > due) return { label: "Program complete", currentWeek: null };
    const total = Math.round((due - start) / DAY_MS) + 1;
    return { label: `Day ${Math.floor((today - start) / DAY_MS) + 1} of ${total}`, currentWeek: null };
  }

  const anchor = planAnchor(program);
  const totalDays = program.weeks.length * 7;
  const index = Math.round((today - anchor) / DAY_MS);

  if (index < 0) {
    return { label: `Starts ${shortDate(anchor)}`, currentWeek: 1, next: { date: anchor, ...dayAt(program, 0) } };
  }
  if (index >= totalDays) {
    return { label: "Program complete", currentWeek: program.weeks.length, complete: true };
  }

  const currentWeek = Math.floor(index / 7) + 1;
  // Next workout day after today, so a rest day still says what's coming.
  let next = null;
  for (let i = index + 1; i < totalDays; i++) {
    const d = dayAt(program, i);
    if (!d.rest) {
      next = { date: new Date(anchor.getFullYear(), anchor.getMonth(), anchor.getDate() + i), ...d };
      break;
    }
  }
  return {
    label: `Day ${index + 1} of ${totalDays} · Week ${currentWeek}`,
    currentWeek,
    todayName: today.toLocaleDateString(undefined, { weekday: "long" }),
    today: dayAt(program, index),
    next,
  };
}

// A plan day. With dated workout subtasks in ClickUp ("Hugo: W1 Even Walk"):
// their name, component images, Focus and what to log, grouped across horses.
// Otherwise the GPW coaching note plus the pattern's photo and focus from the
// exercise reference.
function DayExercise({ day, workouts, style }) {
  if (workouts?.length) return <WorkoutDay day={day} workouts={workouts} style={style} />;
  const ex = findExercise(day.name, day.mode);
  return (
    <div className="exp-ex" style={style}>
      {ex?.img && <img className="exp-ex-img" src={ex.img} alt={`${day.name} (${day.mode})`} loading="lazy" />}
      <div>
        <p className="exp-day-detail" style={{ marginTop: 0 }}><strong>{day.name}.</strong> {day.detail}</p>
        {ex && <p className="exp-ex-focus"><span>Works:</span> {ex.focus}</p>}
      </div>
    </div>
  );
}

function WorkoutDay({ day, workouts, style }) {
  const titles = [...new Set(workouts.map((w) => w.title))];
  const done = workouts.every((w) => w.done);
  // Each horse's subtask has its own copy of a picture ("even", "Even Walk"):
  // show each pattern once.
  const stem = (t) => (t || "").toLowerCase().replace(/[^a-z]+/g, " ").replace(/\b(walk|png|jpg)\b/g, "").trim();
  const images = [];
  workouts.forEach((w) => w.images.forEach((i) => {
    const src = i.src ? API + i.src : photoFor(i.title);
    if (src && !images.some((x) => x.src === src || stem(x.title) === stem(i.title))) images.push({ src, title: i.title });
  }));
  const many = new Set(workouts.map((w) => w.horse)).size > 1;
  const Lines = ({ field, label }) => byText(workouts, field).map((g, i, all) => (
    <p className="exp-ex-focus" key={field + i}>
      <span>{label}{all.length > 1 || !many ? "" : ""}:</span>{" "}
      {all.length > 1 && <strong>{g.horses.join(", ")}: </strong>}{g.text}
    </p>
  ));
  return (
    <div style={style}>
      <p className="exp-day-detail" style={{ marginTop: 0 }}>
        <strong>{titles.join(" / ")}{day?.detail ? "." : ""}</strong> {day?.detail}
        {done && <span className="exp-done"> ✓ done</span>}
      </p>
      {images.length > 0 && (
        <div className="exp-wimgs">
          {images.map((i) => (
            <a key={i.src} href={i.src} target="_blank" rel="noreferrer" title="Open full size">
              <img src={i.src} alt={i.title} loading="lazy" />
              <span>{i.title}</span>
            </a>
          ))}
        </div>
      )}
      <Lines field="how" label="How" />
      <Lines field="focus" label="Focus" />
      <Lines field="log" label="Record" />
    </div>
  );
}

const fmtMD = (ms) => { const d = new Date(ms); return `${d.getMonth() + 1}/${d.getDate()}`; };

// Week by week, the way the workouts are listed in ClickUp: each named workout
// once (e.g. "Circle Walk"), with Tammy's and Mickey's notes merged where
// they match.
function WeeklyWorkouts({ workouts }) {
  const weeks = {};
  workouts.forEach((w) => { (weeks[w.week || 0] = weeks[w.week || 0] || []).push(w); });
  return (
    <div className="exp-sec">
      <div className="exp-sec-h">Workouts</div>
      {Object.keys(weeks).map(Number).sort((a, b) => a - b).map((n) => {
        const list = weeks[n];
        const titles = [];
        list.forEach((w) => { if (!titles.includes(w.title)) titles.push(w.title); });
        // Optional sessions last within the week
        titles.sort((a, b) => /optional/i.test(a) - /optional/i.test(b));
        const from = Math.min(...list.map((w) => w.start || w.date));
        const to = Math.max(...list.map((w) => w.date));
        return (
          <div className="exp-wweek" key={n} style={{ "--wc": weekColor(n || 1) }}>
            <div className="exp-wweek-h">
              <span className="exp-week-badge" style={{ background: weekColor(n || 1) }}>{n ? `Week ${n}` : "Rotation"}</span>
              {n > 0 && <span className="exp-wweek-dates">{fmtMD(from)}{to !== from ? `–${fmtMD(to)}` : ""}</span>}
            </div>
            {titles.map((t) => (
              <div className="exp-day" key={t}>
                <div className="exp-day-body">
                  <WorkoutDay workouts={list.filter((w) => w.title === t)} />
                </div>
              </div>
            ))}
          </div>
        );
      })}
    </div>
  );
}

// One pattern: photo, name and gait, what it works, suggested reps.
function ExerciseCard({ name, gait, img, focus, reps }) {
  return (
    <div className="exp-xcard">
      {img
        ? <a href={img} target="_blank" rel="noreferrer" title="Open full size"><img src={img} alt={`${name} (${gait})`} loading="lazy" /></a>
        : <div className="exp-xcard-noimg">No photo</div>}
      <div className="exp-xcard-body">
        <div className="exp-xcard-name">{name}{gait ? ` (${gait})` : ""}</div>
        {focus && <p>{focus}</p>}
        {reps && <p className="exp-xcard-reps">{reps}</p>}
      </div>
    </div>
  );
}

// Every pattern a GPW grid uses, once each, in the order they first appear.
function PlanExercises({ weeks }) {
  const seen = new Map();   // one card per pattern ("Walk" and "Walk & Trot" days share it)
  weeks.forEach((w) => w.days.forEach((d) => {
    if (d.rest || !d.name) return;
    const key = findExercise(d.name, d.mode) || `${d.name}|${d.mode}`;
    if (!seen.has(key)) seen.set(key, d);
  }));
  if (!seen.size) return null;
  return (
    <div className="exp-details">
      <div className="exp-sec">
        <div className="exp-sec-h">Exercises in this plan</div>
        <div className="exp-xgrid">
          {[...seen.values()].map((d) => {
            const ex = findExercise(d.name, d.mode);
            return <ExerciseCard key={d.name + d.mode} name={d.name} gait={d.mode} img={ex?.img} focus={ex?.focus} reps={ex?.reps} />;
          })}
        </div>
      </div>
    </div>
  );
}

function TodayCard({ progress, program, workoutsOn }) {
  if (!program.weeks.length || progress.complete) return null;
  const { today, next } = progress;
  const color = weekColor(today?.week || 1);
  return (
    <div className="exp-day" style={{ margin: "0 14px 12px", borderColor: color, borderWidth: 2 }}>
      <div className="exp-day-head">
        <span className="exp-day-num">
          {today ? `Today · Week ${today.week} ${today.weekday}` : "Not started yet"}
        </span>
        {today && !today.rest && today.mode && <span className="exp-day-mode">{today.mode}</span>}
      </div>
      <div className="exp-day-body">
        {today && !today.rest && <DayExercise day={today} workouts={workoutsOn(today.date)} />}
        {today?.rest && (
          <p className="exp-day-detail" style={{ marginTop: 0, fontStyle: "italic", color: "var(--ink-3)" }}>Rest day</p>
        )}
        {next && (!today || today.rest) && (
          <p className="exp-day-detail" style={{ color: "var(--ink-2)" }}>
            Next: <strong>{next.name}</strong> ({next.mode}) · {shortDate(next.date)}
          </p>
        )}
      </div>
    </div>
  );
}

function Timeline() {
  return (
    <div className="exp-timeline">
      <h3 className="sec-h">What to expect</h3>
      <div className="exp-tl-list">
        {TIMELINE.map((t) => (
          <div className="exp-tl-row" key={t.when}>
            <span className="exp-tl-when">{t.when}</span>
            <span className="exp-tl-what">{t.what}</span>
          </div>
        ))}
      </div>
    </div>
  );
}

function WeekCard({ week, weekIndex, program, workoutsOn, expanded, onToggle, todayName, isCurrentWeek }) {
  const color = weekColor(week.num);
  return (
    <div className="exp-week" style={{ "--wc": color }}>
      <button className="exp-week-head" onClick={onToggle}>
        <span className="exp-week-badge" style={{ background: color }}>Week {week.num}</span>
        <span className="exp-week-title">{isCurrentWeek ? "Current week" : ""}</span>
        <span className={"sx-caret" + (expanded ? " open" : "")}>›</span>
      </button>

      {expanded && (
        <div className="exp-week-body">
          {week.days.map((d, di) => {
            const isToday = isCurrentWeek && todayName === d.weekday;
            const date = dayAt(program, weekIndex * 7 + di)?.date;
            return (
              <div className="exp-day" key={d.weekday} style={isToday ? { borderColor: color, borderWidth: 2 } : undefined}>
                <div className="exp-day-head">
                  <span className="exp-day-num">{d.weekday}{date ? ` ${date.getMonth() + 1}/${date.getDate()}` : ""}{isToday ? " · Today" : ""}</span>
                  {!d.rest && d.mode && <span className="exp-day-mode">{d.mode}</span>}
                </div>
                {d.rest ? (
                  <div className="exp-day-body">
                    <p className="exp-day-detail" style={{ fontStyle: "italic", color: "var(--ink-3)" }}>Rest day</p>
                  </div>
                ) : (
                  <div className="exp-day-body">
                    <DayExercise day={d} workouts={date && workoutsOn(date)} />
                  </div>
                )}
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}

function WeekFocus({ focus, currentWeek }) {
  const week = focus.find((w) => w.num === currentWeek);
  if (!week) return null;
  return (
    <div className="rule-note" style={{ margin: "0 14px 12px" }}>
      <strong>Week {week.num} focus: {week.title}.</strong> {week.summary}
      {week.points.length > 0 && (
        <ul style={{ margin: "6px 0 0", paddingLeft: 18 }}>
          {week.points.map((pt) => <li key={pt}>{pt}</li>)}
        </ul>
      )}
    </div>
  );
}

function SessionLog({ log }) {
  if (!log.length) return null;
  return (
    <div style={{ padding: "0 14px 14px" }}>
      <h4 className="exp-day-num" style={{ margin: "4px 0 6px" }}>Session log</h4>
      {log.map((l) => (
        <div className="exp-note-row" key={l.date + l.text}>
          <span className="exp-note-horse">{l.horses.join(", ")}</span>
          <span className="exp-note-text" style={{ whiteSpace: "pre-line" }}>{l.text}</span>
        </div>
      ))}
    </div>
  );
}

// Each horse's task carries its own protocol (Hugo's stiffness caveats,
// Dahlia's repeat-round goals). One shared version shows plainly; otherwise
// pick a horse.
function Sections({ sections }) {
  return sections.map((sec, i) => {
    const bullets = sec.lines.filter((l) => /^[*-]\s+/.test(l));
    const prose = sec.lines.filter((l) => !/^[*-]\s+/.test(l));
    return (
      <div className="exp-sec" key={sec.title + i}>
        {sec.title && <div className="exp-sec-h">{sec.title}</div>}
        {prose.map((l, j) => {
          const wk = /^(week\s+\d+)\s*:\s*(.+)$/i.exec(l);
          return wk ? (
            <div className="exp-sched" key={j}>
              <span className="exp-sched-wk">{wk[1]}</span>
              <span><Rich text={wk[2]} /></span>
            </div>
          ) : <p key={j}><Rich text={l} /></p>;
        })}
        {bullets.length > 0 && (
          <ul>{bullets.map((l, j) => <li key={j}><Rich text={l.replace(/^[*-]\s+/, "")} /></li>)}</ul>
        )}
      </div>
    );
  });
}

function HorseProtocols({ items }) {
  const list = [...(items || [])].sort((a, b) => a.horse.localeCompare(b.horse));
  const [pick, setPick] = useState(null);
  if (!list.length) return null;
  const distinct = new Set(list.map((x) => JSON.stringify(x.sections))).size;
  const cur = list.find((x) => x.horse === pick) || list[0];
  return (
    <div className="exp-details" style={{ padding: 0 }}>
      <div className="exp-sec">
        <div className="exp-sec-h">Protocol{distinct > 1 ? " by horse" : ""}</div>
        {distinct > 1 && (
          <div className="exp-horses" style={{ padding: "0 0 6px" }}>
            {list.map((x) => (
              <button key={x.horse} className="bk-idx-btn" data-on={x.horse === cur.horse ? "1" : "0"}
                onClick={() => setPick(x.horse)}>{x.horse}</button>
            ))}
          </div>
        )}
      </div>
      <Sections sections={cur.sections} />
    </div>
  );
}

// "**Bold:** rest" -> <strong>Bold:</strong> rest
function Rich({ text }) {
  return text.split(/(\*\*[^*]+\*\*)/).map((part, i) =>
    /^\*\*[^*]+\*\*$/.test(part) ? <strong key={i}>{part.slice(2, -2)}</strong> : part);
}

// The protocol as written on the ClickUp task, for programs without a GPW
// day-by-day grid: schedule, setup, stop rules, what to log. Bullets stay
// bullets; "Week 2: Even; Clover; …" lines read as a small schedule.
function ProgramDetails({ program }) {
  const hasWorkouts = program.workouts?.length > 0;
  const details = hasWorkouts ? program.details.filter((x) => !/^schedule$/i.test(x.title)) : program.details;
  return (
    <div className="exp-details">
      {details.map((sec, i) => {
        const bullets = sec.lines.filter((l) => /^[*-]\s+/.test(l));
        const prose = sec.lines.filter((l) => !/^[*-]\s+/.test(l));
        return (
          <div className="exp-sec" key={sec.title + i}>
            {sec.title && <div className="exp-sec-h">{sec.title}</div>}
            {prose.map((l, j) => {
              const wk = /^(week\s+\d+)\s*:\s*(.+)$/i.exec(l);
              return wk ? (
                <div className="exp-sched" key={j}>
                  <span className="exp-sched-wk">{wk[1]}</span>
                  <span><Rich text={wk[2]} /></span>
                </div>
              ) : <p key={j}><Rich text={l} /></p>;
            })}
            {bullets.length > 0 && (
              <ul>{bullets.map((l, j) => <li key={j}><Rich text={l.replace(/^[*-]\s+/, "")} /></li>)}</ul>
            )}
          </div>
        );
      })}
      {hasWorkouts && <WeeklyWorkouts workouts={program.workouts} />}
      {program.diagrams.length > 0 && (
        <div className="exp-sec">
          <div className="exp-sec-h">Exercise reference</div>
          <div className="exp-xgrid">
            {program.diagrams.map((d) => {
              const ex = findExercise(d.title);
              return (
                <ExerciseCard key={d.src} img={ex?.img || API + d.src}
                  name={ex?.name || d.title} gait={ex?.gait} focus={ex?.focus} reps={ex?.reps} />
              );
            })}
          </div>
        </div>
      )}
      {program.ebo && (
        <p className="exp-ebo">
          Exercises from <a href={EBO_URL} target="_blank" rel="noreferrer">Equine Bodywork Online ↗</a>
        </p>
      )}
    </div>
  );
}

function ProgramCard({ program }) {
  const progress = programProgress(program);
  const [openWeek, setOpenWeek] = useState(progress.currentWeek);
  const byDate = useMemo(() => {
    const m = {};
    (program.workouts || []).forEach((w) => {
      const k = dateKey(new Date(w.date));
      (m[k] = m[k] || []).push(w);
    });
    Object.values(m).forEach((l) => l.sort((a, b) => a.horse.localeCompare(b.horse)));
    return m;
  }, [program.workouts]);
  const workoutsOn = (d) => (d ? byDate[dateKey(d)] : null);

  return (
    <div className="exp-card" style={{ marginBottom: 16 }}>
      <div className="exp-head">
        <span className="exp-icon">{program.icon}</span>
        <div className="exp-title-wrap">
          <h3 className="exp-title">{program.title}</h3>
          <p className="exp-goal">{program.hypothesis}</p>
        </div>
      </div>
      <div className="exp-meta">
        <span className="exp-tag">{progress.label}</span>
        {program.source && <span className="exp-tag">{program.source}</span>}
      </div>
      <div className="exp-horses">
        {program.horses.map((h) => (
          <span className="exp-horse-chip" key={h}>{h}</span>
        ))}
      </div>
      <TodayCard progress={progress} program={program} workoutsOn={workoutsOn} />
      {program.focus?.length > 0 && <WeekFocus focus={program.focus} currentWeek={progress.currentWeek} />}
      {program.weeks.length > 0 ? (
        <div className="exp-weeks" style={{ padding: "0 14px 14px" }}>
          {program.weeks.map((w, wi) => (
            <WeekCard
              key={w.num}
              week={w}
              weekIndex={wi}
              program={program}
              workoutsOn={workoutsOn}
              expanded={openWeek === w.num}
              onToggle={() => setOpenWeek(openWeek === w.num ? null : w.num)}
              todayName={progress.todayName}
              isCurrentWeek={progress.currentWeek === w.num}
            />
          ))}
          <HorseProtocols items={program.horseDetails} />
          <PlanExercises weeks={program.weeks} />
        </div>
      ) : program.details?.length > 0 || program.diagrams?.length > 0 || program.workouts?.length > 0 ? (
        <ProgramDetails program={program} />
      ) : (
        <div style={{ padding: "0 14px 14px" }}>
          <p className="prose" style={{ margin: 0, fontSize: 13.5, fontStyle: "italic", color: "var(--ink-3)" }}>
            Day-by-day plan not yet added for this program.
          </p>
        </div>
      )}
      {program.log?.length > 0 && <SessionLog log={program.log} />}
    </div>
  );
}

const VERDICT = {
  worked: { label: "Worked", cls: "worked" },
  didnt: { label: "Didn't work", cls: "didnt" },
  inconclusive: { label: "Inconclusive", cls: "inconclusive" },
  done: { label: "Done", cls: "done" },
};
const RESULTS_SHOWN = 12;
const fmtMonth = (ms) => new Date(Number(ms)).toLocaleDateString(undefined, { month: "short", day: "numeric", year: "numeric" });

function ResultRow({ r }) {
  const v = VERDICT[r.verdict] || VERDICT.done;
  return (
    <div className="exp-result">
      <div className="exp-result-top">
        <span className={`exp-verdict exp-verdict-${v.cls}`}>{v.label}</span>
        <span className="exp-result-title">
          {r.horse && <strong>{r.horse}: </strong>}{r.title}
        </span>
      </div>
      {r.outcome && <p className="exp-result-outcome">{r.outcome}</p>}
      <p className="exp-result-when">
        {r.end_date ? `Ended ${fmtMonth(r.end_date)}` : ""}
        {r.outcome_date ? `${r.end_date ? " · " : ""}Written up ${r.outcome_date}` : ""}
      </p>
    </div>
  );
}

function Results({ results }) {
  const [showAll, setShowAll] = useState(false);
  if (!results?.length) return null;
  const shown = showAll ? results : results.slice(0, RESULTS_SHOWN);
  return (
    <div className="exp-card exp-results" style={{ marginBottom: 16 }}>
      <div className="exp-head">
        <span className="exp-icon">📋</span>
        <div className="exp-title-wrap">
          <h3 className="exp-title">Results</h3>
          <p className="exp-goal">Finished experiments, newest first, with the outcome written on each one.</p>
        </div>
      </div>
      <div className="exp-results-list">
        {shown.map((r) => <ResultRow key={r.id} r={r} />)}
      </div>
      {results.length > RESULTS_SHOWN && (
        <button className="exp-results-more" onClick={() => setShowAll(!showAll)}>
          {showAll ? "Show fewer" : `Show all ${results.length}`}
        </button>
      )}
    </div>
  );
}

export default function Experiments({ onGuide }) {
  const { programs: livePrograms, results, live } = useExperiments();
  const programs = mergeLivePrograms(STATIC_PROGRAMS, livePrograms, live);

  return (
    <div className="bk-wrap">
      <div className="bk-intro">
        <h2 style={{ margin: 0, fontSize: 22, letterSpacing: "-0.02em", fontWeight: 700 }}>
          🧪 Experiments
        </h2>
        <p className="prose" style={{ margin: "6px 0 0" }}>
          Everything here comes live from ClickUp's Experiments list: which programs
          are running and who's on them, the day-by-day plan read from the GPW PDF
          attached to each task, the weekly focus, the session log from comments,
          and the results of the ones that have finished.
          {!live && " (Showing the last known snapshot — live feed unavailable.)"}
        </p>
      </div>

      {programs.length > 0 ? (
        <>
          <Timeline />
          {programs.map((p) => (
            <ProgramCard key={p.id} program={p} />
          ))}
        </>
      ) : (
        <div className="exp-card" style={{ marginBottom: 16 }}>
          <p className="prose" style={{ margin: 0, padding: "14px", fontStyle: "italic", color: "var(--ink-3)" }}>
            No experiments running right now.
          </p>
        </div>
      )}

      <Results results={results} />
    </div>
  );
}
