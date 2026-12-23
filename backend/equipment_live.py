"""
Equipment tab: staff guides for the barn's machines, live from the ClickUp
"🚜 Tack & Equipment" list (901716108644).

One active task per machine with Item Type = "Equipment" (Drag, Tractor, …).
The site is public and these tasks also hold costs, order details and repair
notes, so ONLY what sits under a top-level "# Staff Guide" heading is ever
sent. It runs to the next top-level "# " heading or the end. A machine without
that heading doesn't appear.

Inside the guide:
  first lines        the short intro under the machine's name
  ## Heading         a section, shown in order
  ### Heading        a card inside the section
  - **Label:** text  a labelled row (used by the drag settings)
How a section looks comes from words in its title:
  "setting"                              tap-to-pick cards
  "rule", "safety", "stop", "never"      red box
Only **bold**, _italic_ and web links are read; links into ClickUp lose the
link and keep their words.
"""
import logging
import os
import re
import threading
import time

from clickup_live import BASE, HTTP_TIMEOUT, TOKEN, _dropdown_name, _session

log = logging.getLogger("equipment_live")

EQUIPMENT_LIST_ID = os.environ.get("CLICKUP_EQUIPMENT_LIST", "901716108644")
REFRESH_SECONDS = int(os.environ.get("CLICKUP_EQUIPMENT_REFRESH_SECONDS", "600"))
F_ITEM_TYPE = "a0b725a3-5e5b-4f94-9db3-cf8ad3ca6f64"

HEADING = re.compile(r"^(#{1,6})\s+(.*?)\s*#*$")
BULLET = re.compile(r"^\s*[*\-+]\s+(.*)$")
NUMBER = re.compile(r"^\s*\d+[.)]\s+(.*)$")
LINK = re.compile(r"!?\[([^\]]*)\]\(\s*<?([^)\s>]*)>?[^)]*\)")
BARE_CLICKUP = re.compile(r"https?://[^\s)]*clickup[^\s)]*", re.I)
ESCAPE = re.compile(r"\\([\\`*_{}\[\]()#+\-.!|>~])")


def _clean(text):
    def link(m):
        words, url = m.group(1), m.group(2)
        if m.group(0).startswith("!"):
            return ""
        if not re.match(r"https?://", url, re.I) or "clickup" in url.lower():
            return words
        return f"[{words}]({url})"

    text = BARE_CLICKUP.sub("", LINK.sub(link, text)) if "clickup" in text.lower() else LINK.sub(link, text)
    return ESCAPE.sub(r"\1", text).strip()


def _title(text):
    return re.sub(r"[*_]{1,3}", "", _clean(text)).strip()


def staff_guide(markdown):
    """The lines under "# Staff Guide", or None if the task has none."""
    out = None
    for line in (markdown or "").splitlines():
        m = HEADING.match(line.strip())
        if m and len(m.group(1)) == 1:
            if out is not None:
                break
            if re.search(r"\bstaff guide\b", m.group(2), re.I):
                out = []
            continue
        if out is not None:
            out.append(line)
    return out


def _kind(title):
    if re.search(r"\bsettings?\b", title, re.I):
        return "pick"
    if re.search(r"\b(rules?|safety|stop|never)\b", title, re.I):
        return "rules"
    return "plain"


def _add(blocks, line):
    if not line.strip() or re.match(r"^\s*(\d+[.)]|[*\-_+\s]+)\s*$", line):
        return                                   # blank, bare bullet or a rule line
    m, kind = BULLET.match(line), "ul"
    if not m:
        m, kind = NUMBER.match(line), "ol"
    text = _clean(m.group(1) if m else line)
    if not text:
        return
    if not m:
        kind = "p"
    if blocks and blocks[-1]["type"] == kind:
        blocks[-1]["items"].append(text)
    else:
        blocks.append({"type": kind, "items": [text]})


def parse_guide(lines):
    """-> (intro blocks, [{title, kind, blocks, cards: [{title, blocks}]}])"""
    intro, sections = [], []
    target = intro
    for line in lines:
        m = HEADING.match(line.strip())
        if m:
            title = _title(m.group(2))
            if len(m.group(1)) == 2 or not sections:
                sec = {"title": title, "kind": _kind(title), "blocks": [], "cards": []}
                sections.append(sec)
                target = sec["blocks"]
            else:
                card = {"title": title, "blocks": []}
                sections[-1]["cards"].append(card)
                target = card["blocks"]
            continue
        _add(target, line)
    for s in sections:
        s["cards"] = [c for c in s["cards"] if c["blocks"]]
    return intro, [s for s in sections if s["blocks"] or s["cards"]]


def _status(task):
    raw = task.get("status")
    return ((raw.get("status") if isinstance(raw, dict) else raw) or "").lower()


def build(tasks):
    out = []
    for t in tasks:
        if t.get("parent") or _status(t) != "active":
            continue
        if (_dropdown_name(t, F_ITEM_TYPE) or "").lower() != "equipment":
            continue
        lines = staff_guide(t.get("markdown_description"))
        if lines is None:
            continue
        intro, sections = parse_guide(lines)
        if not intro and not sections:
            continue
        # "Tow & Collect 1500 Pro E … — order 13443" -> "Tow & Collect"
        name = re.split(r"\s+[—–|]\s+", (t.get("name") or "").strip())[0]
        name = re.sub(r"\s+\d{3,}\b.*$", "", name)
        out.append({"id": t.get("id"), "name": name, "intro": intro, "sections": sections})
    # the drag and tractor are the ones people look up; then A to Z
    first = {"drag": 0, "tractor": 1}
    out.sort(key=lambda m: (first.get(m["name"].lower(), 9), m["name"].lower()))
    return out


class _EquipmentCache:
    def __init__(self):
        self.lock = threading.Lock()
        self.machines = []
        self.fetched_at = 0.0

    def refresh(self):
        try:
            session, tasks, page = _session(), [], 0
            while page <= 20:
                resp = session.get(
                    f"{BASE}/list/{EQUIPMENT_LIST_ID}/task",
                    params={"include_markdown_description": "true", "page": page},
                    timeout=HTTP_TIMEOUT,
                )
                resp.raise_for_status()
                payload = resp.json()
                batch = payload.get("tasks") or []
                tasks.extend(batch)
                if payload.get("last_page", True) or not batch:
                    break
                page += 1
            machines = build(tasks)
            with self.lock:
                self.machines = machines
                self.fetched_at = time.time()
            log.info("equipment refresh ok: %d guides", len(machines))
        except Exception as exc:                 # keep serving the last good copy
            log.warning("equipment refresh failed: %s", exc)

    def loop(self):
        while True:
            self.refresh()
            time.sleep(max(60, REFRESH_SECONDS))


CACHE = _EquipmentCache()


def start():
    if not TOKEN:
        log.warning("CLICKUP_TOKEN unset — no equipment guides")
        return
    threading.Thread(target=CACHE.loop, name="equipment-live-refresh", daemon=True).start()


def equipment_payload():
    with CACHE.lock:
        return {"live": bool(CACHE.fetched_at), "fetched_at": CACHE.fetched_at, "machines": CACHE.machines}
