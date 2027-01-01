"""
Barn History: one chronological feed of what happened at the barn.

Why this exists
---------------
Staff wanted EquineM's "go back in time" and Barncat's Instagram-style
timeline without ever opening ClickUp. Three lists already hold the history:

* 📰 Barn Feed (CLICKUP_BARNFEED_LIST): posts filed from the Fjord Team group
  text by the barn-feed-filer task on Meghann's Mac. Description shape:
      <what happened>
      ↳ Name: reply
      2 photos · reactions: ❤️ 👍
      by: Sydney, Meghann
      source: fjord 349380,349395
  Tag "check-horse" = the filer guessed the horse.
* 🐴 Horse Health Log and 🏇 Training Log: the records Meghann and the site
  already keep. Profiles and feed/hay setup records are not history and are
  left out.

* Visits: 🏥Appointment entries in the Health Log (vet, farrier, chiro, saddle
  fitter). The Visits tab holds the brief beforehand; once the appointment is
  marked Complete it also shows here as a short card on the day of the visit:
  the horses, the findings, and a link to the full page (to_visit_posts).

Photos come only from Barn Feed posts. Attachment lists are only on the
per-task endpoint, so they are looked up once per task and cached on the
persistent disk (CLICKUP images are never hotlinked: their URLs expire). Posts
from the last two days are re-checked, because the filer attaches photos a
moment after it creates the task.

No token, ClickUp down, or an unexpected shape: live=False and an empty feed.
The History tab then says so instead of pretending nothing happened.
"""
import json
import logging
import os
import re
import threading
import time
from datetime import datetime
from zoneinfo import ZoneInfo

from clickup_live import (
    BASE, DATA_DIR, HTTP_TIMEOUT, IMAGE_CACHE_DIR, TOKEN,
    _dropdown_name, _session,
)
import barn_notes
import visit_notes
from image_shrink import shrink_bytes

log = logging.getLogger("history_live")

BARNFEED_LIST_ID = os.environ.get("CLICKUP_BARNFEED_LIST", "1600910000001260")
HEALTH_LIST_ID = os.environ.get("CLICKUP_HEALTH_LIST", "901715510360")
TRAINING_LIST_ID = os.environ.get("CLICKUP_TRAINING_LIST", "901717915141")
REFRESH_SECONDS = int(os.environ.get("CLICKUP_HISTORY_REFRESH_SECONDS", "600"))
DAYS_BACK = int(os.environ.get("HISTORY_DAYS_BACK", "400"))
FULL_EVERY = int(os.environ.get("HISTORY_FULL_REFRESH_SECONDS", str(6 * 3600)))  # catches deletions
PHOTO_BUDGET = int(os.environ.get("HISTORY_PHOTO_BUDGET", "40"))  # downloads per refresh
MAX_PAGES = 500          # 100 tasks each; only there to end a loop that never ends
RECHECK_MS = 2 * 86400 * 1000

F_ANIMAL = "5d51bbad-2a7b-4179-94d8-b9440b8f4922"
F_NOTE_TYPE = "c59fdd97-1dab-4492-a0b3-257d62442b36"

INDEX_PATH = os.path.join(DATA_DIR, "history-photo-index.json")
PHOTO_NAME = re.compile(r"^feed-[A-Za-z0-9_-]+\.(jpg|jpeg|png|webp)$")

# Health Log note types that are setup, not events.
SKIP_NOTE_TYPES = {"🐴Profile", "🌾Feed", "🌾Hay", "🧢Tack"}
# Health Log note type -> feed tag, so all three lists share one tag set.
NOTE_TAG = {
    "👀Observation": "health", "😎Behavior": "ground", "🤕Injury": "health",
    "🤒Illness": "health", "🌸In Heat": "health", "💊Treatment": "meds",
    "🙌🏼BodyWork": "health", "🚿Grooming": "grooming", "⚖️Weight": "health",
    "❤️‍🩹Vitals": "health", "🏠Environmental": "barn", "🧲Farrier": "farrier",
    "🩸Labs": "vet", "🪱Dewormer": "meds", "💉Vaccination": "vet",
    "💉Injection": "meds", "🩻Imaging": "vet", "🦷Dental": "vet",
    "🥼Surgery": "vet", "👩🏼‍🔬Experiment": "health", "🏥Appointment": "vet",
    "💃 Show": "ride",
}

# Planned work: while one of these is still "to do" it hasn't happened, so it
# isn't history yet. It appears once it's marked Complete in ClickUp.
PLAN_NOTE_TYPES = {"💊Treatment", "💉Injection", "🏥Appointment", "🧲Farrier",
                   "🪱Dewormer", "💉Vaccination"}
DONE = ("complete", "completed", "closed", "done")
PLAN_LEAD = re.compile(r"^\s*Planned(?: final)?(?: (AM|PM))?(?: dose)?:\s*", re.I)
PLAN_NOISE = re.compile(r"\s*(?:Not a record of administration|Mark complete (?:when both are given|once administered))\.", re.I)
WHICH_HORSE = re.compile(r"\s*:?\s*which horse\?\s*$", re.I)

REPLY = re.compile(r"^\s*↳\s*(.+?):\s*(.*)$")
META_BY = re.compile(r"^\s*by:\s*(.+)$", re.I)
META_SOURCE = re.compile(r"^\s*source:\s*", re.I)
META_COUNTS = re.compile(r"^\s*(\d+ photos?|\d+ videos?|reactions:)", re.I)
VIDEOS = re.compile(r"(\d+) videos?", re.I)
REACTIONS = re.compile(r"reactions:\s*(.+)$", re.I)
MD_NOISE = re.compile(r"[*_`#>]+")
# Bookkeeping staff don't need: ClickUp addresses (nobody is sent there) and the site's own markers.
MARKS = re.compile(r"\s*\(\s*https?://app\.clickup\.com/[^\s)]*\s*\)|\s*\((?:board line|site tick) [^)\n]*\)|https?://app\.clickup\.com/[^\s)]*")
# A dated update the filer appends to an existing Health Log entry, e.g.
# "**Dec 18 follow-up (Dr. Erin, text):** ...". History shows each one on its own day.
FOLLOW_UP = re.compile(
    r"^\s*\**\s*(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.?\s+(\d{1,2})\s+follow[- ]?up\b([^:\n]*):\**\s*",
    re.I)
# Meghann and Brain date their updates in other ways too: "Dec 24: Still sore" on a
# line of its own, or a "December 24, 2026: Right hind rotating in more" heading
# with the news under it. "Dec 24 closeout: ..." counts as well.
_MON = r"(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.?\s+(\d{1,2})"
DATED = re.compile(r"^[\s*•#\-]*" + _MON + r"(?:,?\s+(\d{4}))?(\s+(?:update|closeout))?(\s*\([^)\n]*\))?\s*\**\s*:\**\s*(?=\S)", re.I)
# "Dec 8–12:", "Approx. Dec 9–10:", "Dec 3 evening to Dec 17:" name no single day.
SPAN = re.compile(r"^[\s*•#\-]*(?:approx\.?\s+)?" + _MON + r"\b[^:\n]{0,40}:", re.I)
SEPARATOR = re.compile(r"^\s*(\*\s*\*\s*\*|-{3,}|_{3,})\s*$")
MONTHS = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"]
BARN_TZ = ZoneInfo("America/Chicago")


def horse_name(task):
    name = _dropdown_name(task, F_ANIMAL) or ""
    if "🐴" not in name:            # dogs, goats and chickens aren't on this feed
        return None
    return name.replace("🐴", "").strip() or None


def _when(task):
    for key in ("start_date", "due_date", "date_created"):
        v = task.get(key)
        if v:
            try:
                return int(v)
            except (TypeError, ValueError):
                pass
    return 0


def parse_post(description):
    """Split a Barn Feed description into text, replies, by, videos, reactions."""
    text, replies, by, videos, reactions = [], [], None, 0, ""
    for line in (description or "").splitlines():
        m = REPLY.match(line)
        if m:
            replies.append({"who": m.group(1).strip(), "text": m.group(2).strip()})
            continue
        m = META_BY.match(line)
        if m:
            by = m.group(1).strip()
            continue
        if META_SOURCE.match(line):
            continue
        if META_COUNTS.match(line):
            v = VIDEOS.search(line)
            videos = int(v.group(1)) if v else 0
            r = REACTIONS.search(line)
            reactions = r.group(1).strip() if r else ""
            continue
        text.append(line)
    body = "\n".join(text).strip()
    return {"text": body, "replies": replies, "by": by, "videos": videos, "reactions": reactions}


def _plain(text, limit=1200):
    text = MD_NOISE.sub("", MARKS.sub("", barn_notes.SOURCE.sub("", text or "")))
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    return text if len(text) <= limit else text[:limit].rsplit(" ", 1)[0] + " …"


def _tags(task):
    return [t.get("name") for t in task.get("tags") or [] if t.get("name")]


def to_feed_post(task, photos):
    p = parse_post(task.get("text_content") or task.get("description") or "")
    tags = _tags(task)
    return {
        "id": task.get("id"),
        "source": "feed",
        "when": _when(task),
        "horse": horse_name(task),
        "title": task.get("name") or "",
        "text": p["text"],
        "replies": p["replies"],
        "by": p["by"],
        "videos": p["videos"],
        "reactions": p["reactions"],
        "tags": [],
        "ctags": [t for t in tags if t != "check-horse"],
        "check": "check-horse" in tags,
        "note_ids": barn_notes.source_ids(task.get("text_content") or task.get("description")),
        "photos": photos,
    }


def split_follow_ups(text, base_ms, updated_ms=None, bare=True):
    """Split an entry's text into (opening text, [updates]). Each update is
    {"when": ms, "label": "(Dr. Erin, text)", "text": ...}, dated by its own line
    at noon barn time. Anything after a * * * divider (the group text the filer
    copies in) stays with the follow-up it came in with.

    A date only counts as an update if it falls after the entry's own day and not
    after the entry was last edited: earlier dates are background, later ones are
    plans, and both stay in the opening text. With no year written, it's the
    entry's year; it's the next one only when the dates before it already ran past
    the entry's day (Dec 28, then Jan 3). `bare` is off for treatments and the
    like, where "Dec 18: 5 tablets" is the plan, not news.

    A "follow-up" or a heading with the year runs until the next one. A plain
    "Dec 24: ..." runs to the end of its paragraph."""
    base = datetime.fromtimestamp((base_ms or time.time() * 1000) / 1000, BARN_TZ).date()
    last = datetime.fromtimestamp((updated_ms or time.time() * 1000) / 1000, BARN_TZ).date()
    opening, ups, cur, seen = [], [], None, base

    def day_of(mon, day, year, may_roll):
        mon = MONTHS.index(mon[:3].lower()) + 1
        try:
            d = datetime(int(year or base.year), mon, int(day), 12, tzinfo=BARN_TZ)
            if not year and d.date() < base and may_roll:
                d = d.replace(year=base.year + 1)
        except ValueError:
            return None
        return d if base < d.date() <= last else None

    for line in (text or "").splitlines():
        kind = when = None
        m = FOLLOW_UP.match(line)
        if m:
            kind, label, when = "long", m.group(3), day_of(m.group(1), m.group(2), None, True)
        else:
            m = DATED.match(line)
            nested = cur and cur["kind"] == "long"      # a list of dates inside one update
            if m and (m.group(3) or m.group(4) or (bare and not nested)):
                kind = "long" if m.group(3) else "short"
                label, when = m.group(5) or "", day_of(m.group(1), m.group(2), m.group(3), seen > base)
        if when:
            seen = max(seen, when.date())
            cur = {"when": int(when.timestamp() * 1000), "label": label.strip(), "kind": kind,
                   "lines": [line[m.end():]]}
            cur["when"] += sum(u["when"] // 1000 == cur["when"] // 1000 for u in ups)   # two on one day: own ids
            ups.append(cur)
            continue
        if cur and cur["kind"] == "short" and (not line.strip() or SEPARATOR.match(line) or kind or SPAN.match(line)):
            cur = None
        elif cur and m:             # a dated line that isn't an update ends a long one too
            cur = cur if cur["kind"] == "long" and not kind else None
        (cur["lines"] if cur else opening).append(line)
    out = []
    for u in ups:
        body = [l for l in u["lines"]
                if not SEPARATOR.match(l) and not META_SOURCE.match(l) and not META_BY.match(l)]
        out.append({"when": u["when"], "label": u["label"], "note_ids": barn_notes.source_ids("\n".join(u["lines"])),
                    "text": "\n".join(body)})
    return "\n".join(opening), out


def _not_ahead(ms):
    """Follow-ups are stamped noon; one filed this morning shows now, not at noon."""
    now = time.time() * 1000
    day = lambda v: datetime.fromtimestamp(v / 1000, BARN_TZ).date()
    return int(now) if ms > now and day(ms) == day(now) else ms


def to_log_posts(task, source):
    """A Health/Training Log entry as History posts: the entry on its own date,
    plus one post per dated follow-up on the day it came in."""
    p = to_log_post(task, source)
    if not p or source != "health":
        return [p] if p else []
    opening, ups = split_follow_ups(task.get("text_content") or "", p["when"],
                                    int(task.get("date_updated") or 0), p["note"] not in PLAN_NOTE_TYPES)
    if not ups:
        return [p]
    p["text"] = _plain(opening)
    p["note_ids"] = barn_notes.source_ids(opening)
    posts = [p]
    for u in ups:
        posts.append({**p, "id": f"{p['id']}@{u['when']}", "task_id": p["id"],
                      "when": _not_ahead(u["when"]), "title": f"{p['title']}: follow-up" + (f" ({u['label'].strip('() ')})" if u["label"].strip("() ") else ""),
                      "text": _plain(u["text"]), "follow_up": u["label"], "note_ids": u["note_ids"]})
    return posts


APPT_NOTE = "🏥Appointment"
APPT_OPTION = "6bf95eed-90e6-401c-a14b-484a7fdcc7f7"
F_BRIEF_STATUS = "09587c7c-0538-42f9-9a9e-235cbb1e622a"
MD_HEAD = re.compile(r"^\s{0,3}#{1,4}\s+(.+?)\s*#*\s*$")
MD_CHECK = re.compile(r"^\s*(?:[*\-+]\s+)?\[[ xX]\]")
MD_BULLET = re.compile(r"^\s*[*\-+]\s+")
MD_PAREN_LINK = re.compile(r"\s*\(\s*\[[^\]]*\]\([^)]*\)\s*\)")
MD_LINK = re.compile(r"!?\[([^\]]*)\]\([^)]*\)")
BARE_URL = re.compile(r"\(?https?://\S+\)?")
# Sections of a visit's description that say what happened. Everything else is
# prep (symptoms so far, questions, what was planned) and stays on the Visits tab.
FOUND = re.compile(r"^(findings?|exam|outcome|results?|diagnosis|assessment|services|work done|treatment|"
                   r"what (happened|was done|we (did|found))|visit (notes|summary|findings))\b", re.I)
NOT_FOUND = re.compile(r"\b(planned|scheduled|questions?|to ask|history|timeline|before)\b", re.I)
RECAP = re.compile(r"^\W*recap\b", re.I)      # a texted recap pasted in with no headings
HORSES_SEEN = re.compile(r"^horses? seen\b", re.I)
HORSES_DUE = re.compile(r"^horses? scheduled\b", re.I)


def _md_line(line):
    line = MD_PAREN_LINK.sub("", line)
    line = MD_LINK.sub(lambda m: "" if m.group(1).startswith("http") else m.group(1), line)
    line = re.sub(r"\b(\w+): \1:", r"\1:", line)      # "Hugo: Hugo: Front hoof X-rays"
    line = BARE_URL.sub("", line).replace("\\", "")
    if MD_BULLET.match(line):
        line = "• " + MD_BULLET.sub("", line)
    return re.sub(r"[ \t]+", " ", line).strip()


def _sections(md):
    out = [("", [])]
    for line in (md or "").splitlines():
        h = MD_HEAD.match(line)
        if h:
            out.append((MD_NOISE.sub("", h.group(1)).strip(), []))
        else:
            out[-1][1].append(line)
    return out


def _horses_in(text):
    import tag_list
    low = (text or "").lower()
    return [h for h in tag_list.HORSES if re.search(rf"\b{h}\b", low)]


def visit_horses(task, sections):
    """Who the visit was for: the "Horses seen" list if there is one, otherwise the
    Animal field, the title and the "Horses scheduled" list. Only the first
    sentence of a list counts; later ones often name horses seen another day."""
    def listed(pattern):
        for name, lines in sections:
            if pattern.match(name):
                text = " ".join(l for l in lines if l.strip())
                return _horses_in(re.split(r"[.\n]\s", text + " ", maxsplit=1)[0])
        return []
    seen = listed(HORSES_SEEN)
    if seen:
        return seen
    field = (horse_name(task) or "").lower()
    found = ([field] if field else []) + _horses_in(task.get("name")) + listed(HORSES_DUE)
    if not found:          # "ER veterinary visit for Avelin on…", or a recap with a line per horse
        intro = [l.strip() for l in sections[0][1] if l.strip()] if sections else []
        found = _horses_in(re.split(r"[.]\s", intro[0] + " ", maxsplit=1)[0]) if intro else []
        for l in intro[1:]:
            l = MD_NOISE.sub("", l).strip()
            names = _horses_in(l)
            words = [w for w in re.split(r"[^A-Za-z]+", l.lower()) if w and w != "and"]
            # "Tammy, Mickey, Qu" is a list of who was seen; otherwise the line is about its first horse
            found += names if names and set(words) <= set(names) else _horses_in(l.split(" ", 1)[0])
    return list(dict.fromkeys(found))


def to_visit_posts(task):
    """A finished 🏥Appointment as a short History card, plus dated follow-ups."""
    if _dropdown_name(task, F_NOTE_TYPE) != APPT_NOTE or _state(task) not in DONE:
        return []
    if not task.get("due_date"):          # an invoice filed as an appointment, not a visit
        return []
    when = int(task["due_date"])          # same day the Visits tab uses
    md = visit_notes.strip(task.get("markdown_description"))    # the site's own copy of the notes shows as replies
    draft = (_dropdown_name(task, F_BRIEF_STATUS) or "").strip().lower() == "draft"
    opening, ups = ("", []) if draft else split_follow_ups(md, when)
    horses = visit_horses(task, _sections(opening or md))
    found = []
    for name, lines in _sections(opening):
        if FOUND.match(name) and not NOT_FOUND.search(name):
            found += [t for t in (_md_line(l) for l in lines if not MD_CHECK.match(l)) if t]
    if not found:
        intro = _sections(opening)[0][1]
        at = next((i for i, l in enumerate(intro) if RECAP.match(l)), None)
        if at is not None:
            found = [t for t in map(_md_line, intro[at + 1:]) if t]
    title = task.get("name") or "Visit"
    head = title.lower()
    tags = [t for t in ("vet", "farrier") if head.startswith(t)] or (["health"] if head.startswith("chiro") else [])
    post = {
        "id": task.get("id"), "source": "visit", "when": when,
        "horse": HORSE_LABEL.get(horses[0], horses[0].capitalize()) if len(horses) == 1 else None,
        "title": title, "text": _plain("\n".join(found), 600),
        "replies": [], "by": None, "videos": 0, "reactions": "",
        "tags": tags + horses, "ctags": _tags(task), "note": APPT_NOTE,
        "check": False, "photos": [], "visit": f"appt-{task.get('id')}",
    }
    posts = [post]
    for u in ups:
        if u["when"] > when:
            label = u["label"].strip("() ")
            posts.append({**post, "id": f"{post['id']}@{u['when']}", "task_id": post["id"],
                          "when": _not_ahead(u["when"]), "follow_up": u["label"],
                          "title": f"{title}: follow-up" + (f" ({label})" if label else ""),
                          "text": _plain("\n".join(filter(None, map(_md_line, u["text"].splitlines()))))})
    return posts


def _state(task):
    st = task.get("status")
    return ((st.get("status") if isinstance(st, dict) else st) or "").strip().lower()


def _given_text(text):
    """A dose marked Complete was given; drop the planning words it was made with."""
    text = PLAN_NOISE.sub("", text or "")
    return PLAN_LEAD.sub(lambda m: f"Given{' ' + m.group(1).upper() if m.group(1) else ''}: ", text)


def to_log_post(task, source):
    note = _dropdown_name(task, F_NOTE_TYPE)
    if note in SKIP_NOTE_TYPES:
        return None
    if source == "health" and note in PLAN_NOTE_TYPES and _state(task) == "to do":
        return None
    horse = horse_name(task)
    if source == "health" and not horse:
        return None
    text = task.get("text_content") or ""
    if note in ("💊Treatment", "💉Injection") and _state(task) in DONE:
        text = _given_text(text)
    tags = [NOTE_TAG.get(note, "health")] if source == "health" else ["ride"]
    title = task.get("name") or ""
    if horse and title.lower().startswith(horse.lower() + ":"):
        title = title[len(horse) + 1:].strip()
    return {
        "id": task.get("id"),
        "source": source,
        "when": _when(task),
        "horse": horse,
        "title": title,
        "text": _plain(text),
        "replies": [],
        "by": None,
        "videos": 0,
        "reactions": "",
        "tags": tags,
        "ctags": _tags(task),
        "note": note,
        "note_ids": barn_notes.source_ids(text),
        "check": False,
        "photos": [],
    }


# ---------------------------------------------------------------- photos
def _load_index():
    try:
        with open(INDEX_PATH) as f:
            return json.load(f)
    except Exception:
        return {}


def _save_index(index):
    try:
        os.makedirs(DATA_DIR, exist_ok=True)
        tmp = INDEX_PATH + ".tmp"
        with open(tmp, "w") as f:
            json.dump(index, f)
        os.replace(tmp, INDEX_PATH)
    except Exception as exc:
        log.warning("could not write history photo index: %s", exc)


def photo_path(name):
    if not PHOTO_NAME.match(name or ""):
        return None
    path = os.path.join(IMAGE_CACHE_DIR, name)
    return path if os.path.exists(path) else None


def _photos(session, task, index, budget):
    """Cached photo URLs for a Barn Feed task. budget is a one-item list."""
    tid = task.get("id")
    entry = index.get(tid)
    fresh = (time.time() * 1000 - _when(task)) < RECHECK_MS
    if entry is None or fresh:
        if budget[0] <= 0:
            return [f"/api/history-photo/{n}" for n in (entry or {}).get("files", []) if photo_path(n)]
        try:
            r = session.get(f"{BASE}/task/{tid}", timeout=HTTP_TIMEOUT)
            r.raise_for_status()
            atts = r.json().get("attachments") or []
        except Exception as exc:
            log.warning("history attachment lookup failed for %s: %s", tid, exc)
            atts = None
        if atts is not None:
            files = []
            for a in atts:
                ext = (a.get("extension") or "").lower()
                if not ((a.get("mimetype") or "").startswith("image/") or ext in {"jpg", "jpeg", "png", "webp"}):
                    continue
                name = f"feed-{re.sub(r'[^A-Za-z0-9_-]', '', str(a.get('id') or ''))[:60]}.{ext or 'jpg'}"
                if not photo_path(name):
                    if budget[0] <= 0:
                        continue
                    budget[0] -= 1
                    try:
                        img = session.get(a.get("url") or a.get("url_w_query"), timeout=HTTP_TIMEOUT)
                        img.raise_for_status()
                        os.makedirs(IMAGE_CACHE_DIR, exist_ok=True)
                        with open(os.path.join(IMAGE_CACHE_DIR, name), "wb") as f:
                            f.write(shrink_bytes(img.content))
                    except Exception as exc:
                        log.warning("history photo download failed for %s: %s", tid, exc)
                        continue
                files.append(name)
            entry = {"files": files}
            index[tid] = entry
    return [f"/api/history-photo/{n}" for n in (entry or {}).get("files", []) if photo_path(n)]


# ---------------------------------------------------------------- fetch
def _fetch(session, list_id, since_ms, **extra):
    """Yield tasks a page at a time, so a page is turned into posts and let go
    before the next one is read (instead of holding the whole list at once)."""
    page = 0
    while True:
        r = session.get(
            f"{BASE}/list/{list_id}/task",
            params={"include_closed": "true", "subtasks": "true", "page": page,
                    "date_updated_gt": since_ms, "order_by": "created", "reverse": "true", **extra},
            timeout=HTTP_TIMEOUT,
        )
        r.raise_for_status()
        payload = r.json()
        batch = payload.get("tasks") or []
        last = payload.get("last_page", True)
        del payload
        yield from batch
        if last or not batch:
            break
        if page >= MAX_PAGES:           # oldest come first, so stopping here loses the newest
            raise RuntimeError(f"list {list_id} has more than {MAX_PAGES} pages")
        page += 1


class _HistoryCache:
    def __init__(self):
        self.lock = threading.Lock()
        self.posts = []
        self.by_task = {}         # task id -> its posts (an entry plus its follow-ups)
        self.full_at = 0.0
        self.fetched_at = 0.0
        self.error = None

    def snapshot(self):
        with self.lock:
            return {"live": bool(self.fetched_at), "fetched_at": self.fetched_at,
                    "error": self.error, "posts": list(self.posts)}

    def drop(self, task_id):
        """A post deleted on the site: gone now, not at the next full fetch."""
        with self.lock:
            self.by_task = {k: v for k, v in self.by_task.items() if k != task_id}
            self.posts = [p for p in self.posts if p.get("task_id", p["id"]) != task_id]

    def replace(self, task, old):
        """A post edited on the site: show the new wording right away."""
        new = [to_feed_post(task, old["photos"])] if old["source"] == "feed" else to_log_posts(task, old["source"])
        self.drop(task["id"])
        with self.lock:
            self.by_task = {**self.by_task, task["id"]: new}
            self.posts = sorted(self.posts + new, key=lambda p: p["when"], reverse=True)

    def refresh(self):
        """A full fetch on start and every FULL_EVERY seconds; in between, only
        tasks changed since the last fetch are pulled and swapped in. The full
        400-day pull of three lists was the biggest memory spike on the server."""
        if not TOKEN:
            with self.lock:
                self.error = "CLICKUP_TOKEN is not set"
            return
        try:
            session = _session()
            now = time.time()
            full = not self.by_task or now - self.full_at > FULL_EVERY
            window = int((now - DAYS_BACK * 86400) * 1000)
            since = window if full else int((self.fetched_at - 300) * 1000)
            by_task = {} if full else dict(self.by_task)
            index, budget = _load_index(), [PHOTO_BUDGET]
            for t in _fetch(session, BARNFEED_LIST_ID, since):
                by_task[t["id"]] = [to_feed_post(t, _photos(session, t, index, budget))]
            _save_index(index)
            for list_id, source in ((HEALTH_LIST_ID, "health"), (TRAINING_LIST_ID, "training")):
                try:
                    # The whole Training Log, not just 400 days: work_chart.py counts it all.
                    for t in _fetch(session, list_id, 0 if full and source == "training" else since):
                        if source == "health" and _dropdown_name(t, F_NOTE_TYPE) == APPT_NOTE:
                            continue                   # visits have their own fetch below
                        by_task[t["id"]] = to_log_posts(t, source)
                except Exception as exc:          # one list down shouldn't blank the feed
                    log.warning("history: %s list failed: %s", source, exc)
                    if full:
                        by_task.update({k: v for k, v in self.by_task.items()
                                        if v and v[0]["source"] == source})
            try:
                # appointments again, this time with headings (markdown) to find the findings
                for t in _fetch(session, HEALTH_LIST_ID, since, include_markdown_description="true",
                                custom_fields=json.dumps([{"field_id": F_NOTE_TYPE, "operator": "=", "value": APPT_OPTION}])):
                    if _dropdown_name(t, F_NOTE_TYPE) == APPT_NOTE:
                        by_task[t["id"]] = to_visit_posts(t)
            except Exception as exc:
                log.warning("history: visits failed: %s", exc)
                if full:
                    by_task.update({k: v for k, v in self.by_task.items() if v and v[0]["source"] == "visit"})
            limit = now * 1000          # nothing dated later than now: this is history
            posts = [p for ps in by_task.values() for p in ps if window <= p["when"] <= limit]
            posts = barn_notes.once_per_horse(posts)
            posts.sort(key=lambda p: p["when"], reverse=True)
            with self.lock:
                self.by_task = by_task
                self.posts = posts
                self.fetched_at = now
                if full:
                    self.full_at = now
                self.error = None
            log.info("history refresh ok (%s): %d posts", "full" if full else "changes", len(posts))
        except Exception as exc:
            log.warning("history refresh failed: %s", exc)
            with self.lock:
                self.error = str(exc)

    def loop(self):
        while True:
            self.refresh()
            time.sleep(max(60, REFRESH_SECONDS))


HISTORY = _HistoryCache()


def start():
    if not TOKEN:
        log.warning("CLICKUP_TOKEN unset: History tab will say it can't reach ClickUp")
        return
    threading.Thread(target=HISTORY.loop, name="history-live-refresh", daemon=True).start()


HORSE_LABEL = {"denozzo": "DeNozzo"}


def _visit_notes():
    """What people typed under "Findings and plan" on a visit's page, per visit."""
    try:
        import checklist
        with checklist._db() as con:
            rows = con.execute("SELECT list_id, who, text FROM cl_notes WHERE item_id=? ORDER BY at",
                               (checklist.GENERAL,)).fetchall()
    except Exception as exc:
        log.warning("history: visit notes unreadable: %s", exc)
        return {}
    out = {}
    for r in rows:
        out.setdefault(r["list_id"], []).append({"who": r["who"], "text": r["text"]})
    return out


def history_payload():
    """Posts with their tags: the list's own tag (log posts) plus any ClickUp tag
    that's on the barn's fixed tag list. Tags outside the list stay in ClickUp
    but don't show here, so the site only ever shows the agreed words."""
    import tag_list
    snap = HISTORY.snapshot()
    allowed = set(tag_list.vocab())
    notes = _visit_notes()
    out, off = [], barn_notes.hidden()
    for p in snap["posts"]:
        if p["id"] in off:
            continue
        q = dict(p)
        seen = list(p["tags"])
        for t in p.get("ctags") or []:
            t = t.lower()
            if t in allowed and t not in seen:
                seen.append(t)
        q["tags"] = seen
        # "Not sure which horse" is answered once someone tags exactly one horse.
        named = [t for t in seen if t in tag_list.HORSES]
        if q.get("check") and not q.get("horse") and len(named) == 1:
            q["horse"] = HORSE_LABEL.get(named[0], named[0].capitalize())
            q["title"] = WHICH_HORSE.sub("", q["title"])
            q["check"] = False
        own = (q.get("horse") or "").lower()          # the horse it's about is always a tag
        if own in tag_list.HORSES and own not in seen:
            seen.append(own)
            q["own_tag"] = own
        if q.get("visit") and not q.get("follow_up"):
            q["replies"] = notes.get(q["visit"], [])
        q.pop("ctags", None)
        q.pop("note_ids", None)
        out.append(q)
    out += barn_notes.posts()                # pasted on this tab, not sorted by horse yet
    out.sort(key=lambda p: p["when"], reverse=True)
    snap["posts"] = out
    snap["tag_list"] = tag_list.vocab()
    return snap


def set_post_tag(task_id, tag, on):
    """Change one post's ClickUp tags in the cache right away (ClickUp itself is
    written by tag_list), so the next /api/history shows it without a refresh."""
    with HISTORY.lock:
        hit = False
        for p in HISTORY.posts:              # an entry and its follow-ups share one task
            if p.get("task_id", p["id"]) == task_id:
                tags = [t for t in (p.get("ctags") or []) if t.lower() != tag]
                if on:
                    tags.append(tag)
                p["ctags"] = tags
                hit = True
    return hit
