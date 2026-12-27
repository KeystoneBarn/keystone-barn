/*
  Other Animals tab: the dog and cat med charts, read live from the
  "# Med Chart" part of their ClickUp records (backend/pets_live.py).
  Reference only, no boxes to tick (Meghann, 2026-12-26).
  Pill photos are matched by the words on the chart; words with no photo just
  show as words, so a changed dose never sits beside the wrong pill.
*/
import { useCallback, useEffect, useState } from "react";
import whiteTablet from "./img/pills/white-tablet.jpg";
import halfWhite from "./img/pills/half-white-tablet.jpg";
import blueWhite from "./img/pills/blue-white-capsule.jpg";
import orangeTablet from "./img/pills/orange-tablet.jpg";
import pinkWhite from "./img/pills/pink-white-capsule.jpg";
import halfYellow from "./img/pills/half-yellow-tablet.jpg";
import goldCapsule from "./img/pills/gold-capsule.jpg";
import granolaBar from "./img/pills/granola-bar.jpg";
import packet from "./img/pills/probiotic-packet.svg";
import syringe from "./img/pills/syringe.svg";
import roundTablet from "./img/pills/round-tablet.svg";
import "./pets.css";

const API = (typeof import.meta !== "undefined" && import.meta.env && import.meta.env.DEV)
  ? "http://localhost:8000"
  : "";
const ICONS = { dogs: "🐶", cats: "🐱" };
const PHOTOS = [
  [/^\d+ white tablets?$/i, whiteTablet],
  [/^½ white tablet$/i, halfWhite],
  [/^\d+ blue \+ white capsules?$/i, blueWhite],
  [/^\d+ round orange tablets?$/i, orangeTablet],
  [/^\d+ pink \+ white capsules?$/i, pinkWhite],
  [/^½ yellow tablet$/i, halfYellow],
  [/^\d+ gold capsules?$/i, goldCapsule],
  [/^\d+ granola bars?$/i, granolaBar],
  // the cats' three are the drawings from Meghann's cat chart
  [/^\d+ packets? calming probiotic$/i, packet],
  [/^[\d.]+ mL pregabalin$/i, syringe],
  [/^\d+ mg gabapentin$/i, roundTablet],
];

function Item({ text }) {
  const photo = PHOTOS.find(([rx]) => rx.test(text))?.[1];
  return <li>{photo && <img src={photo} alt="" />}<span>{text}</span></li>;
}

function Chart({ chart }) {
  // each animal keeps one color down the whole chart
  const names = [...new Set((chart.times || []).flatMap((t) => t.rows.map((r) => r.who)))].filter((n) => !/^all /i.test(n));
  return (
    <section className="pet-chart">
      <h2><span aria-hidden="true">{ICONS[chart.key]}</span> {chart.label}</h2>
      {!chart.times && <p className="pet-note">This chart can't load right now. Try again in a minute, and check with Meghann before giving meds.</p>}
      {(chart.notes || []).map((n) => <p className="pet-note" key={n}>{n}</p>)}
      {(chart.times || []).map((t) => (
        <div className="pet-time" key={t.title}>
          <h3>{t.title}</h3>
          {t.rows.map((r, i) => (
            <div className="pet-row" data-c={names.includes(r.who) ? names.indexOf(r.who) % 4 : "all"} key={r.who + i}>
              <b>{r.who}</b>
              <ul>{r.items.map((item, j) => <Item key={j} text={item} />)}</ul>
            </div>
          ))}
          {t.notes.map((n) => <p className="pet-note" key={n}>{n}</p>)}
        </div>
      ))}
    </section>
  );
}

export default function Pets() {
  const [charts, setCharts] = useState(null);
  const [failed, setFailed] = useState(false);
  const load = useCallback(() => fetch(API + "/api/pets", { cache: "no-store" })
    .then((r) => (r.ok ? r.json() : Promise.reject(new Error("HTTP " + r.status))))
    .then((d) => { setCharts(d.charts || []); setFailed(false); })
    // never leave old doses up when the site can't be reached
    .catch(() => { setCharts(null); setFailed(true); }), []);
  useEffect(() => {
    load();
    const id = setInterval(load, 60_000);
    const vis = () => { if (!document.hidden) load(); };
    document.addEventListener("visibilitychange", vis);
    return () => { clearInterval(id); document.removeEventListener("visibilitychange", vis); };
  }, [load]);

  if (failed) return <p className="pet-note">The med charts can't load right now. Trying again.</p>;
  if (!charts) return <p className="pet-note">Loading…</p>;
  return <div className="pet-wrap">{charts.map((c) => <Chart key={c.key} chart={c} />)}</div>;
}
