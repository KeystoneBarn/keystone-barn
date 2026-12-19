import { useEffect, useMemo, useState } from "react";
import {
  STATIC_BUCKETS, BUCKET_PRODUCTS, DAYS_PER_WEEK, hayFor, computeHay,
  mergeLiveBuckets, computePmSummary, computeFeedMill, computeCourses,
} from "./bucketData";
import { useFeedBuckets } from "./useFeedBuckets";
import { useWeights } from "./useWeights";
import { useProducts } from "./useProducts";
import { BUCKET_SIZE, HORSE_COLOR, PADDOCKS, locationIdFor } from "./data";
import PaddockMap from "./PaddockMap";
import PrepWeek from "./PrepWeek";

const API = (typeof import.meta !== "undefined" && import.meta.env && import.meta.env.DEV)
  ? "http://localhost:8000"
  : "";

// Where each horse is fed, from the Eats At line on its ClickUp profile. A
// named spot (Stall 3, N Porch) is drawn there; "Paddock" / "Outside" means
// the horse eats in the paddock it lives in (its Lives In line). A horse with
// no profile yet is drawn in its built-in home paddock.
const HOME = {};
PADDOCKS.forEach((p) => p.horses.forEach((h) => { HOME[h] = "paddock-" + p.id; }));

// Short name for a hay batch, the way the barn says it: "Cardinal NWI 1st Crop
// 2026" is WI hay, "Rice Farm MN 1st Crop 2026" is MN hay. A batch that names
// both (Avelin and Mickey's shared access) gives both.
function hayNames(batch) {
  const out = [];
  if (/\bN?WI\b|cardinal|wisconsin/i.test(batch)) out.push("WI");
  if (/\bMN\b|rice farm|minnesota/i.test(batch)) out.push("MN");
  return out.length ? out : [batch];
}

function EatsMap({ hay }) {
  const [where, setWhere] = useState(null);
  const [lives, setLives] = useState(null);
  useEffect(() => {
    fetch(API + "/api/horses")
      .then((r) => (r.ok ? r.json() : null))
      .then((d) => {
        if (!d?.horses) return;
        const eats = { ...HOME };
        const home = { ...HOME };
        for (const [h, v] of Object.entries(d.horses)) {
          const p = v.profile || {};
          const livesId = locationIdFor(p["Lives In"]);
          const id = locationIdFor(p["Eats At"]) || livesId;
          if (id && h in HORSE_COLOR) eats[h] = id;
          if (livesId && h in HORSE_COLOR) home[h] = livesId;
        }
        if (Object.keys(eats).length) setWhere(eats);
        setLives(home);
      })
      .catch(() => {});
  }, []);
  if (!where) return null;
  const horsesAt = (id) => Object.keys(where).filter((h) => where[h] === id).sort();

  // Hay goes where a horse lives (its paddock's baskets and troughs), from the
  // open 🌾Hay records in the Health Log.
  const livesAt = lives || HOME;
  const hayBySpot = {};
  const fullNames = {};
  for (const r of hay || []) {
    const spot = livesAt[r.horse];
    if (!spot) continue;
    for (const n of hayNames(r.batch)) {
      (hayBySpot[spot] ||= new Set()).add(n);
      if (n === r.batch) continue;
      // the batch name for the key: the single-hay record names it plainly
      if (hayNames(r.batch).length === 1) fullNames[n] = r.batch;
    }
  }
  const hayAt = (id) => (hayBySpot[id] ? [...hayBySpot[id]].sort().reverse().join(" + ") + " hay" : null);
  const key = Object.entries(fullNames).sort(([a], [b]) => b.localeCompare(a));

  return (
    <>
      <PaddockMap
        readOnly
        horsesAt={horsesAt}
        hayAt={hayAt}
        caption="Where each horse eats, from the Eats At line on their ClickUp profile. Horses listed in a paddock eat out in that paddock. 🌾 shows the hay for that paddock's baskets and troughs, from each horse's hay record and where they live."
      />
      <p className="fp-hay-key">
        Paddock 6 is flexible turnout space; map names show primary assignments, not exclusive occupancy.
      </p>
      {key.length > 0 && (
        <p className="fp-hay-key">
          {key.map(([n, batch], i) => (
            <span key={n}>{i > 0 && " · "}<b>{n} hay</b> = {batch}</span>
          ))}
        </p>
      )}
    </>
  );
}

const TYPE_LABEL = { feed: "Feed", supplement: "Supplement", med: "Medication" };
const TYPE_COLOR = { feed: "#3F6B45", supplement: "#5A6822", med: "#5b3e7a" };

function HorseIndex({ horses, selected, onSelect }) {
  return (
    <div className="bk-index">
      <button
        className="bk-idx-btn"
        data-on={selected === null ? "1" : "0"}
        onClick={() => onSelect(null)}
      >All</button>
      {horses.map((h) => (
        <button
          key={h}
          className="bk-idx-btn"
          data-on={selected === h ? "1" : "0"}
          style={{ "--hc": HORSE_COLOR[h] || "#46535c" }}
          onClick={() => onSelect(h)}
        >
          <span className="bk-idx-dot" style={{ background: HORSE_COLOR[h] || "#46535c" }} />
          {h}
        </button>
      ))}
    </div>
  );
}

function ItemRow({ item, liveImgByName }) {
  const p = BUCKET_PRODUCTS[item.product];
  // Products new to ClickUp (e.g. Platinum Performance DJ) have no BUCKET_PRODUCTS
  // entry; their live name matches the Product Cabinet name, so look that up too.
  const img = p?.img || liveImgByName[p?.full] || liveImgByName[item.product];
  const type = p?.type || item.type;
  const tc = TYPE_COLOR[type] || "#46535c";
  return (
    <li className="bk-item" style={{ "--tc": tc }}>
      {img && (
        <span className="bk-thumb">
          <img src={img} alt="" loading="lazy" />
        </span>
      )}
      <span className="bk-info">
        <span className="bk-product">{p?.full || item.product}</span>
        <span className="bk-type-inline" style={{ color: tc }}>
          {item.note || TYPE_LABEL[type] || ""}
        </span>
      </span>
      <span className="bk-amount-right">{item.amount}</span>
    </li>
  );
}

function Meal({ label, items, liveImgByName }) {
  if (!items || items.length === 0) return null;
  return (
    <div className="bk-meal">
      <div className="field-label">{label}</div>
      <ul className="bk-items">
        {items.map((item) => <ItemRow key={label + item.product} item={item} liveImgByName={liveImgByName} />)}
      </ul>
    </div>
  );
}

function BucketCard({ bucket, liveImgByName, weights }) {
  const color = HORSE_COLOR[bucket.horse] || "#46535c";
  const hay = hayFor(bucket.horse, weights);
  const count = bucket.am.length + bucket.pm.length + bucket.oralMeds.length;
  return (
    <article className="bk-card" style={{ "--hc": color }}>
      <header className="bk-head">
        <span className="bk-swatch" style={{ background: color }} />
        <h3 className="bk-name">{bucket.horse}</h3>
        <span className="bk-count">
          {BUCKET_SIZE[bucket.horse] ? `${BUCKET_SIZE[bucket.horse]} bucket · ` : ""}{count} items daily
        </span>
      </header>
      <div className="bk-hay">
        <span className="bk-hay-icon">🌾</span>
        <span className="bk-hay-text">
          <strong>{hay.daily} lbs hay/day</strong>
          <span className="bk-hay-note">
            {hay.weight} lb × {Math.round(hay.pct * 1000) / 10}%{hay.metabolic ? " · metabolic" : ""}
          </span>
        </span>
      </div>
      <Meal label="AM bucket" items={bucket.am} liveImgByName={liveImgByName} />
      {bucket.oralMeds.length > 0 && (
        <Meal
          label={bucket.oralMeds.some((i) => i.when === "PM") ? "Oral meds" : "Oral meds (in AM bucket)"}
          items={bucket.oralMeds.map((i) => (i.when === "PM" ? { ...i, note: [i.note, "Evening trip"].filter(Boolean).join(" · ") } : i))}
          liveImgByName={liveImgByName}
        />
      )}
      <Meal label="PM bucket" items={bucket.pm} liveImgByName={liveImgByName} />
    </article>
  );
}

function PmSummary({ pmSummary }) {
  if (pmSummary.length === 0) return null;
  return (
    <div className="bk-card bk-pm-card">
      <header className="bk-head">
        <span className="bk-swatch" style={{ background: "#46535c" }} />
        <h3 className="bk-name">Evening trip</h3>
        <span className="bk-count">{pmSummary.length} horses</span>
      </header>
      <p className="prose" style={{ margin: "0 0 10px", fontSize: 13 }}>
        No evening feeding. Someone comes out in the evening only for these:
      </p>
      <ul className="bk-items">
        {pmSummary.map((row) =>
          row.items.map((item) => {
            const p = BUCKET_PRODUCTS[item.product];
            return (
              <li className="bk-item" key={row.horse + item.product}>
                <span className="bk-info">
                  <span className="bk-product">{row.horse}</span>
                  <span className="bk-type-inline">{p?.full || item.product}</span>
                </span>
                <span className="bk-amount-right">{item.amount}</span>
              </li>
            );
          })
        )}
      </ul>
    </div>
  );
}

// Herd-wide weekly totals for the feed-mill run. Everything here is computed in
// bucketData.js (daily × 7), so the day and week columns can never desync.
function FeedMill({ feedMill, courses, hay }) {
  const hayDay = Math.round(hay.weeklyTotal / DAYS_PER_WEEK);
  return (
    <div className="bk-totals">
      <h3 className="sec-h">Feed mill — weekly shopping list</h3>
      <p className="prose" style={{ margin: "0 0 12px", fontSize: 13.5 }}>
        Herd totals, every horse's daily bucket × 7. The <b>week</b> column is what to
        order; the <b>day</b> column is what gets scooped. Finite med courses are listed
        after — kept out of the weekly math on purpose.
      </p>

      <div className="bk-total-hay">
        <span className="bk-total-label">
          🌾 Hay <span className="bk-mill-sub">2% BW · every horse · free-choice</span>
        </span>
        <span className="bk-total-val">{hayDay} lbs/day</span>
        <span className="bk-total-week">{hay.weeklyTotal} lbs/week</span>
      </div>

      <div className="bk-total-grid" style={{ marginBottom: 10 }}>
        {hay.bales.map((b) => (
          <div className="bk-total-row" key={b.id}>
            <span className="bk-total-label">
              {b.label}
              <span className="bk-mill-sub">
                {b.lbs} lb{b.note ? ` · ${b.note}` : ""} · one lasts ~{b.daysPerBale} d
              </span>
            </span>
            <span className="bk-total-val">{b.perWeek}/week</span>
            <span className="bk-total-week">order {b.perWeekRounded}</span>
          </div>
        ))}
      </div>

      <div className="bk-total-grid">
        {feedMill.map((r) => (
          <div className="bk-total-row" key={r.product + r.unit}>
            <span className="bk-total-label">
              {r.full}
              <span className="bk-mill-sub">
                {TYPE_LABEL[r.type] || r.type} · {r.horses.length} horse{r.horses.length === 1 ? "" : "s"}
              </span>
            </span>
            <span className="bk-total-val">{r.daily} {r.unit}/day</span>
            <span className="bk-total-week">{r.weekly} {r.unit}/week</span>
          </div>
        ))}
      </div>

      {courses.length > 0 && (
        <>
          <h3 className="sec-h" style={{ marginTop: 22 }}>Active med courses</h3>
          <p className="prose" style={{ margin: "0 0 10px", fontSize: 13.5 }}>
            Finite or tapering — not multiplied out to a weekly number. Drops off this
            list automatically once its ClickUp task is marked complete.
          </p>
          <div className="bk-total-grid">
            {courses.map((c, i) => (
              <div className="bk-total-row" key={c.horse + c.product + i}>
                <span className="bk-total-label">
                  {c.horse} — {BUCKET_PRODUCTS[c.product]?.full || c.product}
                  <span className="bk-mill-sub">
                    {c.note}
                    {c.start ? ` · ${c.start}${c.end ? ` → ${c.end}` : " → ongoing"}` : c.end ? ` · until ${c.end}` : ""}
                    {c.dosesGiven ? ` · ${c.dosesGiven} dose${c.dosesGiven === 1 ? "" : "s"} logged` : ""}
                    {c.lastDose?.date ? `, last ${c.lastDose.date}${c.lastDose.amount ? ` (${c.lastDose.amount})` : ""}` : ""}
                  </span>
                </span>
                <span className="bk-total-val">
                  {c.courseTotal
                    ? `${c.courseTotal.qty} ${c.courseTotal.unit} / ${c.courseTotal.days} d`
                    : c.amount}
                </span>
              </div>
            ))}
          </div>
        </>
      )}
    </div>
  );
}

export default function Buckets() {
  const [selected, setSelected] = useState(null);
  const [view, setView] = useState("current");
  const { byHorse, live, activeTaskIds, records, hay: hayRecords } = useFeedBuckets();
  const { products: liveProducts } = useProducts();

  const buckets = useMemo(
    () => mergeLiveBuckets(STATIC_BUCKETS, byHorse, live, activeTaskIds),
    [byHorse, live, activeTaskIds]
  );
  const pmSummary = useMemo(() => computePmSummary(buckets), [buckets]);
  const feedMill = useMemo(() => computeFeedMill(buckets), [buckets]);
  const courses = useMemo(() => computeCourses(buckets), [buckets]);
  const { weights } = useWeights();
  const hay = useMemo(() => computeHay(weights), [weights]);
  // Photos for products the Feed Buckets bundle has no static image for, borrowed
  // from the Product Cabinet's live ClickUp photos by matching display name.
  const liveImgByName = useMemo(
    () => Object.fromEntries(liveProducts.filter((p) => p.img).map((p) => [p.n, p.img])),
    [liveProducts]
  );

  const horses = buckets.map((b) => b.horse);
  const visible = selected ? buckets.filter((b) => b.horse === selected) : buckets;

  return (
    <div className="bk-wrap">
      <div className="bk-intro">
        <h2 style={{ margin: 0, fontSize: 26, letterSpacing: "-0.03em", fontWeight: 700 }}>
          Feed Buckets
        </h2>
        <p className="prose" style={{ margin: "8px 0 0" }}>
          What goes in each horse's AM bucket, oral meds (purple) included. There's no evening
          feeding: the Evening trip card lists the few meds someone comes out to give. Hay is free-choice at 2% of body weight for every horse — the metabolic
          badge is clinical context only, it never changes the hay. Herd totals for the mill
          run are at the bottom.
          {!live && " AM/PM amounts shown are the last known snapshot, not live."}
        </p>
      </div>

      <div className="fp-views" role="tablist">
        <button className="bk-idx-btn" data-on={view === "current" ? "1" : "0"} onClick={() => setView("current")}>
          Current feeding
        </button>
        <button className="bk-idx-btn" data-on={view === "prep" ? "1" : "0"} onClick={() => setView("prep")}>
          Prep next week
        </button>
      </div>

      {view === "current" && <EatsMap hay={hayRecords} />}

      <HorseIndex horses={horses} selected={selected} onSelect={setSelected} />

      {view === "prep" ? (
        <PrepWeek records={live ? records : null} selected={selected} liveImgByName={liveImgByName} />
      ) : (
        <>
          <div className="bk-grid">
            {visible.map((b) => <BucketCard key={b.horse} bucket={b} liveImgByName={liveImgByName} weights={weights} />)}
            {selected === null && <PmSummary pmSummary={pmSummary} />}
          </div>

          <FeedMill feedMill={feedMill} courses={courses} hay={hay} />
        </>
      )}
    </div>
  );
}
