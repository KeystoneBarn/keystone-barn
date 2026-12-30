/*
  "Work" on a horse's card (Horses tab): a pie of what the horse has done, with the
  list underneath. Pick the time, the kind of work, and this horse or every horse.
  Tap a slice or a row to pick it out.

  Counts sessions from the Training Log (backend/work_chart.py), not minutes: most
  of the old barn boards have none. Colors belong to a kind, so changing the time
  never repaints one; they were checked for color-blind readers as a set and in this
  order, on this card's background. "Other" is always gray.
*/
import { useEffect, useState } from "react";
import "./workChart.css";

const API = (typeof import.meta !== "undefined" && import.meta.env && import.meta.env.DEV)
  ? "http://localhost:8000"
  : "";
const TIMES = [["week", "Past week", 7], ["month", "Past month", 30], ["quarter", "Past 3 months", 91], ["year", "Past year", 365], ["all", "All time", 0]];
const BLUE = "#257de0", ORANGE = "#f47230", TEAL = "#00b894", YELLOW = "#f2a600", PINK = "#ee7fac", GRAY = "#8a8375";
const kinds = (...xs) => xs.map(([k, l], i) => [k, l || k, k === "Other" ? GRAY : [BLUE, ORANGE, TEAL, YELLOW, PINK][i]]);
const RIDES = ["r", "Rides", "#c8372d"], BODY = ["b", "Body work", BLUE], GROUND = ["g", "Ground work", "#2f7a2b"], DRIVE = ["d", "Driving", "#6a4ce2"];
const SHOWS = {
  all: ["Everything", [RIDES, BODY, GROUND, ["o", "Turnout and grooming", YELLOW], DRIVE]],
  rg: ["Rides and ground work", [RIDES, GROUND, DRIVE]],
  r: ["Kinds of rides", kinds(["Ride"], ["Training ride"], ["Lesson"], ["Trail ride"], ["Walk ride"], ["Other", "Shows, jumping and other"])],
  g: ["Kinds of ground work", kinds(["Poles"], ["Hand walk"], ["Desensitizing"], ["Lunging"], ["Other", "Manners, games and other"])],
  b: ["Kinds of body work", kinds(["Red light"], ["PEMF"], ["Bemer"], ["Balance pads"], ["Massage", "Massage and stretching"], ["Other", "Chiro and other"])],
  o: ["Turnout and grooming", kinds(["Turnout"], ["Baths", "Baths and washes"], ["Grooming"], ["Clipping", "Clipping, mane and tail"], ["Other"])],
};
const DARK_TEXT = [ORANGE, TEAL, YELLOW, PINK];
const nice = (iso, year) => new Date(iso + "T12:00").toLocaleDateString("en-US", { month: "short", day: "numeric", ...(year ? { year: "numeric" } : {}) });
const back = (iso, n) => { const d = new Date(iso + "T12:00"); d.setDate(d.getDate() - n + 1); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`; };
const share = (n, sum) => { const p = Math.round((n / sum) * 100); return p ? `${p}%` : "<1%"; };

/* rows: [day, type, kind, how many] -> what the chart shows. */
export function slices(rows, today, time, show) {
  const n = TIMES.find((t) => t[0] === time)[2], broad = show === "all" || show === "rg";
  const from = n ? back(today, n) : rows[0]?.[0] || today;
  const mine = rows.filter((r) => r[0] >= from);
  const parts = SHOWS[show][1].map(([key, label, color]) => ({ key, label, color, n: mine.reduce((a, r) => a + ((broad ? r[1] === key : r[1] === show && r[2] === key) ? r[3] : 0), 0) })).filter((x) => x.n);
  return { from, parts, sum: parts.reduce((a, x) => a + x.n, 0) };
}

const at = (r, a) => `${(160 + r * Math.cos(a)).toFixed(1)} ${(160 + r * Math.sin(a)).toFixed(1)}`;
function Pie({ parts, sum, on, pick }) {
  let a = -Math.PI / 2;
  const drawn = parts.map((x) => { const f = x.n / sum, s = a; a += f * 2 * Math.PI; return { ...x, f, s, e: a, m: (s + a) / 2 }; });
  return (
    <svg className="wkp-pie" viewBox="0 0 320 320" role="img" aria-label={parts.map((x) => `${x.label} ${x.n}`).join(", ")}>
      {drawn.map((x) => {
        const p = { fill: x.color, "data-dim": on && on !== x.key ? "1" : "0", onClick: () => pick(x.key) };
        const tip = <title>{`${x.label}: ${x.n} (${share(x.n, sum)})`}</title>;
        return x.f === 1 ? <circle key={x.key} cx="160" cy="160" r="150" {...p}>{tip}</circle>
          : <path key={x.key} d={`M160 160L${at(150, x.s)}A150 150 0 ${x.f > 0.5 ? 1 : 0} 1 ${at(150, x.e)}Z`} {...p}>{tip}</path>;
      })}
      {drawn.filter((x) => x.f >= 0.06).map((x) => {
        const [cx, cy] = (x.f === 1 ? "160 160" : at(102, x.m)).split(" ");
        return <text key={x.key} x={cx} y={cy} fill={DARK_TEXT.includes(x.color) ? "#191919" : "#fff"}>{share(x.n, sum)}</text>;
      })}
    </svg>
  );
}

export default function WorkChart({ horse }) {
  const [who, setWho] = useState("one"), [time, setTime] = useState("quarter"), [show, setShow] = useState("all");
  const [on, setOn] = useState(""), [data, setData] = useState(null), [err, setErr] = useState(false);
  const want = who === "all" ? "all" : horse;
  useEffect(() => {
    let alive = true;
    setErr(false); setOn("");
    fetch(`${API}/api/work/${want}`).then((r) => (r.ok ? r.json() : Promise.reject()))
      .then((d) => { if (alive) setData({ ...d, want }); })
      .catch(() => { if (alive) setErr(true); });
    return () => { alive = false; };
  }, [want]);
  const choose = (set) => (e) => { set(e.target.value); setOn(""); };
  const ready = data?.want === want && data.live;
  const { from, parts, sum } = ready ? slices(data.rows, data.today, time, show) : {};
  const pick = (k) => setOn(on === k ? "" : k);
  return (
    <div className="hx-section wkp">
      <div className="hx-sh">Work</div>
      <div className="wkp-picks">
        <label>Horse<select value={who} onChange={choose(setWho)}><option value="one">{horse}</option><option value="all">All horses</option></select></label>
        <label>Time<select value={time} onChange={choose(setTime)}>{TIMES.map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select></label>
        <label>Show<select value={show} onChange={choose(setShow)}>{Object.entries(SHOWS).map(([k, [l]]) => <option key={k} value={k}>{l}</option>)}</select></label>
      </div>
      {!ready ? <p className="hx-empty">{err || (data && !data.live) ? "Can't read the Training Log right now. Try again in a few minutes." : "Loading..."}</p> : (
        <div className="wkp-out" aria-live="polite">
          <p className="wkp-range">{nice(from, from.slice(0, 4) !== data.today.slice(0, 4))} to {nice(data.today, from.slice(0, 4) !== data.today.slice(0, 4))} · {sum} {sum === 1 ? "session" : "sessions"}</p>
          {!sum ? <p className="hx-empty wkp-none">Nothing in the Training Log for this.</p> : (
            <div className="wkp-both">
              <Pie parts={parts} sum={sum} on={on} pick={pick} />
              <table>
                <thead><tr><th>Type</th><th>Times</th><th>Share</th></tr></thead>
                <tbody>{[...parts].sort((a, b) => b.n - a.n).map((x) => (
                  <tr key={x.key} data-on={on === x.key ? "1" : "0"} onClick={() => pick(x.key)}><td><i style={{ background: x.color }} />{x.label}</td><td>{x.n}</td><td>{share(x.n, sum)}</td></tr>
                ))}</tbody>
              </table>
            </div>
          )}
          <p className="hx-s">Counts sessions, not minutes. Older barn boards are still being added, so longer times will fill in.</p>
        </div>
      )}
    </div>
  );
}
