"""
Other Animals tab: the dog and cat med charts, live from ClickUp. Reference
only: Meghann didn't want boxes to tick here (2026-12-26).

One task per chart. The site is public and health records hold much more, so
ONLY what sits under a top-level "# Med Chart" heading is ever sent; it runs to
the next top-level "# " heading or the end.

  first lines               a short note above the chart
  ## 6 AM · breakfast       a time of day, shown in order
  - **Nutter:** 5 oz food; 1 white tablet
                            one animal, items split on ";"
Any other line is shown as a note under its time, so nothing written in the
chart is silently dropped. No doses are kept in this code: if ClickUp can't be
read, the tab says so instead of showing an old chart.
"""
import logging
import os
import re
import threading
import time

from clickup_live import BASE, HTTP_TIMEOUT, TOKEN, _session
from equipment_live import BULLET, HEADING, _clean, _title

log = logging.getLogger("pets_live")

CHARTS = [
    ("dogs", "Dogs", os.environ.get("CLICKUP_DOG_CHART_TASK", "1dg0kkxxgby")),
    ("cats", "Cats", os.environ.get("CLICKUP_CAT_CHART_TASK", "1dg0kkxxgbz")),
]
REFRESH_SECONDS = int(os.environ.get("CLICKUP_PETS_REFRESH_SECONDS", "300"))
MAX_AGE = 6 * 3600          # after this long without ClickUp, stop showing doses

ROW = re.compile(r"^\*\*([^*]+?):?\*\*:?\s*(.+)$")


def parse_chart(markdown):
    """-> (notes, [{title, rows: [{who, items}], notes}]), or None with no chart."""
    notes, times, inside = [], [], False
    for line in (markdown or "").splitlines():
        m = HEADING.match(line.strip())
        if m and len(m.group(1)) == 1:
            if inside:
                break
            inside = bool(re.search(r"\bmed chart\b", _title(m.group(2)), re.I))
            continue
        if not inside or not line.strip() or re.match(r"^[\s*\-_+]+$", line):
            continue
        if m:
            times.append({"title": _title(m.group(2)), "rows": [], "notes": []})
            continue
        b = BULLET.match(line)
        text = _clean(b.group(1) if b else line)
        row = ROW.match(text)
        if row and times:
            items = [i.strip() for i in row.group(2).split(";") if i.strip()]
            times[-1]["rows"].append({"who": row.group(1).strip(), "items": items})
        elif text:
            (times[-1]["notes"] if times else notes).append(re.sub(r"\*\*", "", text))
    return (notes, times) if inside or times else None


class _PetsCache:
    def __init__(self):
        self.lock = threading.Lock()
        self.charts = {}

    def refresh(self):
        for key, label, task_id in CHARTS:
            if not task_id:
                continue
            try:
                resp = _session().get(f"{BASE}/task/{task_id}",
                                      params={"include_markdown_description": "true"},
                                      timeout=HTTP_TIMEOUT)
                resp.raise_for_status()
                task = resp.json()
                parsed = parse_chart(task.get("markdown_description"))
                if not parsed or not parsed[1]:
                    raise ValueError("no # Med Chart section")
                chart = {"key": key, "label": label, "notes": parsed[0], "times": parsed[1],
                         "updated": int(task.get("date_updated") or 0), "fetched_at": time.time()}
                with self.lock:
                    self.charts[key] = chart
            except Exception as exc:             # keep the last good copy, up to MAX_AGE
                log.warning("pet chart %s refresh failed: %s", key, exc)

    def loop(self):
        while True:
            self.refresh()
            time.sleep(max(60, REFRESH_SECONDS))


CACHE = _PetsCache()


def start():
    if not TOKEN:
        log.warning("CLICKUP_TOKEN unset — no pet charts")
        return
    threading.Thread(target=CACHE.loop, name="pets-live-refresh", daemon=True).start()


def pets_payload():
    """Both charts in order; one that can't be read has no "times"."""
    now = time.time()
    with CACHE.lock:
        got = dict(CACHE.charts)
    return {"charts": [got[k] if k in got and now - got[k]["fetched_at"] < MAX_AGE else {"key": k, "label": label}
                       for k, label, _ in CHARTS]}
