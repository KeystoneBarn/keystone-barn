/*
  Keeps an open page current. Phones and the barn iPad leave the site open for days,
  so without this they keep running the version they first loaded.

  When the page is looked at again, and every 10 minutes, it asks the site which build
  is live. If that changed it reloads, but never while someone is in the middle of
  something: then it waits, and checks again.
*/
const EVERY_MS = 10 * 60_000, QUIET_MS = 60_000, TRIED = "kb-build-tried";
const BUILD = /assets\/index-[\w-]+\.js/;
const mine = [...document.scripts].map((s) => s.src.match(BUILD)?.[0]).find(Boolean);
let touched = 0, checking = false;

// Something typed, attached, or a window open: reloading would lose it.
export const busy = () =>
  !!document.querySelector('[role="dialog"], .td-editor-bg, .at-bar .at-file, .at-add:disabled') ||
  [...document.querySelectorAll('textarea, input[type="text"], input[type="search"], input[type="password"], input:not([type])')].some((e) => e.value.trim());

async function check(back) {
  if (checking || document.visibilityState !== "visible") return;
  checking = true;
  try {
    const r = await fetch("/", { cache: "no-store" });
    const live = r.ok && (await r.text()).match(BUILD)?.[0];
    const tried = sessionStorage.getItem(TRIED);        // reloaded for this one already: don't loop
    if (live && live !== mine && live !== tried && !busy() && (back || Date.now() - touched > QUIET_MS)) {
      sessionStorage.setItem(TRIED, live);
      window.location.reload();
    }
  } catch { /* offline, or the site is mid-update: next time */ }
  checking = false;
}

export function keepFresh() {
  if (!mine) return;                    // the dev server has no builds
  for (const e of ["pointerdown", "keydown", "scroll"]) window.addEventListener(e, () => { touched = Date.now(); }, { passive: true, capture: true });
  document.addEventListener("visibilitychange", () => check(true));
  window.addEventListener("pageshow", (e) => e.persisted && check(true));
  setInterval(() => check(false), EVERY_MS);
}
