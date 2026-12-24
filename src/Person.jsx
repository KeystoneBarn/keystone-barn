/*
  A person as a small colored letter instead of a written-out name.
  Colors are Meghann's picks (2026-12-24); anyone not listed gets their first
  letter on a pale color. Tapping a letter spells the name out, since Meghann and
  Maddie share an M and phones have no hover. Where people choose a name, use
  <Person name plain /> next to the written name.
*/
import { useState } from "react";
import "./person.css";

const COLORS = {
  Clara: "#2E7D4F", Maddie: "#C8405F", Meghann: "#5F7A94", Sydney: "#7A45B8",
  Pat: "#1769D2", Kim: "#6E7378", Jennifer: "#6E7378",
};
const PALE = ["#F2DEC4", "#D5E6D3", "#D3E2EE", "#EADBEB", "#EFE6B8", "#F0D6D2"];
const TITLES = /^(dr|mr|mrs|ms)\.?\s+/i;

export function Person({ name, plain }) {
  const [open, setOpen] = useState(false);
  const full = String(name || "").trim();
  if (!full) return null;
  const color = COLORS[full.split(" ")[0]];
  const pale = PALE[[...full].reduce((n, c) => n + c.charCodeAt(0), 0) % PALE.length];
  const letter = <i className="pn-av" aria-hidden="true" style={color ? { background: color } : { background: pale, color: "#33302a" }}>{full.replace(TITLES, "")[0].toUpperCase()}</i>;
  if (plain) return letter;
  return (
    <span className="pn" role="button" tabIndex={0} aria-label={full} title={full} onClick={(e) => { e.stopPropagation(); setOpen(!open); }}
      onKeyDown={(e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); setOpen(!open); } }}>
      {letter}{open && <span className="pn-name">{full}</span>}
    </span>
  );
}

/** "Sydney, Meghann" -> two letters side by side. */
export function People({ names }) {
  return String(names || "").split(/\s*(?:,|&|\band\b)\s*/).filter(Boolean).map((n, i) => <Person key={i + n} name={n} />);
}
