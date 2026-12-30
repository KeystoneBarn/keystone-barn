/*
  SUBJECT: Keystone Barn Resources — the no-login reference hub for barn staff at
  Keystone (Forest Lake, MN). Audience: staff standing in the feed room on a phone,
  one glove off. Job: find the right product, know when to escalate, know which
  horse is in which paddock. Data comes from the ClickUp 🧴 Products list and
  🌳 Shared Environment list.

  STOLEN LOGIC: the enamel barn sign bolted over a galvanized panel, crossed with
  a veterinary dispensary label — condensed caps, ruled fields, a stamped verdict.
  Not the warm-cream-and-serif farm cliché.

  TYPE     Archivo 800 (enamel signage display) · Archivo Narrow (labels, doses,
           the utility voice) · Bitter (slab serif for anything you actually read)
  COLOR    limewash #E4E7E0 page (green-grey lime, not cream) · galvanized #46535C
           structure · iodine #8C3A16 lead (betadine stain, the real barn color) ·
           hay #C08A12 · alfalfa #3F6B45 · barn red #A31E22 reserved for vet alerts
  LAYOUT   Enamel sign header → sticky galvanized tabs → dispensary-label cards
           that unfold in place. Paddocks render as a four-quadrant plan view.
  SIGNATURE  The escalation ladder: literal color-banded rungs you climb, with the
           step number stamped on the rail. Ambient: hay chaff drifting in the sign.
*/
import { useEffect, useMemo, useState } from "react";
import "./theme.css";
import logoIcon from "./img/keystone-barn-logo-icon.png";
import saddleIcon from "./img/icon-saddle.svg";
import footerImg from "./img/keystone-barn-footer.png";
import { useProducts } from "./useProducts";
import { useFeedBuckets } from "./useFeedBuckets";
import { useTack } from "./useTack";
import { useExperiments } from "./useExperiments";
import { STATIC_BUCKETS } from "./bucketData";
import { STATIC_PROGRAMS, mergeLivePrograms } from "./experimentsData";
import Board from "./Board";
import Products from "./Products";
import Horses from "./Horses";
import Paddocks from "./Paddocks";
import Buckets from "./Buckets";
import TackBoard from "./TackBoard";
import Experiments from "./Experiments";
import GuidePage from "./GuidePage";
import Care from "./Care";
import Vet from "./Vet";
import Blankets from "./Blankets";
import History from "./History";
import Equipment from "./Equipment";
import HorseWeek from "./HorseWeek";
import Pets from "./Pets";



// Tab badges are counted from the same live data each tab shows, so they
// can't drift from what's on the tab.
// Phones show the "main" ones in one row plus More, which opens the rest: every
// tab is two taps away at most and the menu never fills the screen. Wide screens show all.
const buildTabs = ({ products, herd, tack, experiments }) => [
  { id: "week", main: true, label: "Horses' Week", icon: "🗓️" },
  { id: "visits", label: "Visits", icon: "📋" },
  { id: "history", main: true, label: "History", icon: "📖" },
  { id: "blankets", main: true, label: "Blankets", icon: "🧥" },
  { id: "experiments", label: "Experiments", count: experiments, icon: "🧪" },
  { id: "care", label: "Care", icon: "🩺" },
  { id: "horses", label: "Horses", count: herd, icon: "🐎" },
  { id: "buckets", main: true, label: "Feed Buckets", count: herd, icon: "🪣" },
  { id: "paddocks", label: "Paddocks", count: herd, icon: "📍" },
  { id: "tack", label: "Tack Board", count: tack, icon: <img className="nav-chip-img" src={saddleIcon} alt="" /> },
  { id: "equipment", label: "Equipment", icon: "🚜" },
  { id: "therapies", label: "Therapies", icon: "🌿" },
  { id: "products", label: "Products", count: products, icon: "🧴" },
  { id: "animals", label: "Other Animals", icon: "🐾" },
];

// Therapy guides live under one Therapies tab so the nav stays short.
const THERAPIES = [
  { id: "redlight", label: "Red Light", icon: "🔴" },
  { id: "surefoot", label: "Sure Foot", icon: "🦶" },
  { id: "bemer", label: "Bemer", icon: "🧲" },
  { id: "pemf", label: "PEMF", icon: "⚡" },
];

// Phones: the menu slides away while you scroll down and comes back as soon as
// you scroll up, so it isn't covering the screen the whole time.
function useNavHidden() {
  const [hidden, setHidden] = useState(false);
  useEffect(() => {
    let last = window.scrollY;
    const onScroll = () => {
      const y = window.scrollY;
      if (y < 160) setHidden(false);            // near the top: always show
      else if (y > last + 6) setHidden(true);   // scrolling down
      else if (y < last - 6) setHidden(false);  // scrolling up
      last = y;
    };
    window.addEventListener("scroll", onScroll, { passive: true });
    return () => window.removeEventListener("scroll", onScroll);
  }, []);
  return hidden;
}

// The open tab lives in the address (#care/weight), so a copied link opens
// the same spot. The home-screen app has no address bar, hence CopyLink.
const TAB_IDS = ["board", "week", "history", "blankets", "products", "horses", "buckets", "tack", "equipment", "experiments", "paddocks", "therapies", "care", "visits", "animals"];
const tabFromHash = () => {
  let t = window.location.hash.replace(/^#/, "").split("/")[0];
  if (t === "vet") t = "visits"; // the tab's old name; links already texted out still work
  return TAB_IDS.includes(t) ? t : "board";
};

function CopyLink() {
  const [done, setDone] = useState(false);
  const copy = async () => {
    const url = window.location.href;
    try {
      await navigator.clipboard.writeText(url);
    } catch {
      try { if (navigator.share) { await navigator.share({ url }); return; } } catch { return; }
      window.prompt("Copy this link:", url);
      return;
    }
    setDone(true);
    setTimeout(() => setDone(false), 2000);
  };
  return (
    <button className="sign-link" onClick={copy} aria-label="Copy a link to this page">
      {done ? "✓ Copied" : "🔗 Copy link"}
    </button>
  );
}

export default function App() {
  const [tab, setTab] = useState(tabFromHash);
  useEffect(() => {
    if (tabFromHash() !== tab) window.history.replaceState(null, "", tab === "board" ? window.location.pathname : "#" + tab);
  }, [tab]);
  useEffect(() => {
    const onHash = () => setTab(tabFromHash());
    window.addEventListener("hashchange", onHash);
    return () => window.removeEventListener("hashchange", onHash);
  }, []);
  const navHidden = useNavHidden();
  const [more, setMore] = useState(false);
  const [therapy, setTherapy] = useState("redlight");
  const [query, setQuery] = useState("");
  const [cats, setCats] = useState([]);
  const [sxSel, setSxSel] = useState([]);
  const { products } = useProducts();
  const { byHorse, live: feedLive } = useFeedBuckets();
  const { horses: tack } = useTack();
  const { programs: livePrograms, live: expLive } = useExperiments();

  const TABS = useMemo(
    () => buildTabs({
      products: products.filter((p) => !p.retired).length,
      // Every horse on the place has at least one active feed entry.
      herd: feedLive ? Object.keys(byHorse).length : STATIC_BUCKETS.length,
      tack: tack.length,
      experiments: mergeLivePrograms(STATIC_PROGRAMS, livePrograms, expLive).length,
    }),
    [products, byHorse, feedLive, tack, livePrograms, expLive],
  );



  return (
    <>
      <header className="sign">
        <div className="sign-inner">
          {/* the logo is the way home to the Board (there's no Board button) */}
          <button className="sign-home" onClick={() => { setTab("board"); window.scrollTo(0, 0); }} aria-label="Keystone Barn, go to the Barn Board">
            <img data-el="logo" src={logoIcon} alt="" style={{ height: 44, width: "auto", flex: "none" }} />
            <div data-el="text">
              <h1 className="sign-title">Keystone Barn</h1>
              <p className="sign-motto">Raising Horses, Raising Each Other.</p>
            </div>
          </button>
          <CopyLink />
        </div>
      </header>

      <nav className="nav" data-hidden={navHidden && !more ? "1" : "0"} data-more={more ? "1" : "0"}>
        <div className="nav-chips">
          {TABS.map((t) => (
            <button
              key={t.id}
              className="nav-chip"
              data-on={tab === t.id ? "1" : "0"}
              data-main={t.main ? "1" : "0"}
              onClick={() => { setTab(t.id); setMore(false); }}
            >
              <span className="nav-chip-icon">{t.icon}</span>
              <span className="nav-chip-label">{t.label}</span>
              {t.count != null && <span className="nav-chip-count">{t.count}</span>}
            </button>
          ))}
          <button className="nav-chip nav-more" data-on={TABS.some((t) => t.id === tab && !t.main) ? "1" : "0"} aria-expanded={more} onClick={() => setMore(!more)}>
            <span className="nav-chip-icon" aria-hidden="true">{more ? "✕" : "☰"}</span>
            <span className="nav-chip-label">{more ? "Close" : "More"}</span>
          </button>
        </div>
      </nav>

      <main className="wrap">
        {tab === "board" && <Board onBlankets={() => setTab("blankets")} onWeek={() => { setTab("week"); window.scrollTo(0, 0); }} />}
        {tab === "week" && <HorseWeek />}
        {tab === "history" && <History />}
        {tab === "blankets" && <Blankets />}
        {tab === "products" && (
          <Products
            query={query} setQuery={setQuery}
            cats={cats} setCats={setCats}
            sxSel={sxSel} setSxSel={setSxSel}
          />
        )}
        {tab === "horses" && <Horses />}
        {tab === "buckets" && <Buckets />}
        {tab === "tack" && <TackBoard />}
        {tab === "equipment" && <Equipment />}
        {tab === "animals" && <Pets />}
        {tab === "experiments" && (
          <Experiments onGuide={(g) => { setTherapy(g === "surefoot.html" ? "surefoot" : "redlight"); setTab("therapies"); }} />
        )}
        {tab === "paddocks" && <Paddocks />}
        {tab === "therapies" && (
          <>
            <div className="chips chips-row">
              {THERAPIES.map((t) => (
                <button key={t.id} className="chip" data-on={therapy === t.id ? "1" : "0"} onClick={() => setTherapy(t.id)}>
                  <span className="chip-emoji">{t.icon}</span>{t.label}
                </button>
              ))}
            </div>
            <GuidePage key={therapy} guide={therapy} />
          </>
        )}
        {tab === "care" && <Care />}
        {tab === "visits" && <Vet />}
      </main>

      <footer className="foot">
        <img data-el="scene" src={footerImg} alt="" />
        <p>
          Kept in sync with the Keystone ClickUp workspace. If something on a shelf
          doesn't match what you see here, tell Meghann. Nothing here replaces a call to the vet.
        </p>
      </footer>
    </>
  );
}
