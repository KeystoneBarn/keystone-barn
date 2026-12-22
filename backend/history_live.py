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
from image_shrink import shrink_bytes

log = logging.getLogger("history_live")

BARNFEED_LIST_ID = os.environ.get("CLICKUP_BARNFEED_LIST", "1600910000001260")
HEALTH_LIST_ID = os.environ.get("CLICKUP_HEALTH_LIST", "901715510360")
TRAINING_LIST_ID = os.environ.get("CLICKUP_TRAINING_LIST", "901717915141")
REFRESH_SECONDS = int(os.environ.get("CLICKUP_HISTORY_REFRESH_SECONDS", "600"))
DAYS_BACK = int(os.environ.get("HISTORY_DAYS_BACK", "400"))
FULL_EVERY = int(os.environ.get("HISTORY_FULL_REFRESH_SECONDS", str(6 * 3600)))  # catches deletions
PHOTO_BUDGET = int(os.environ.get("HISTORY_PHOTO_BUDGET", "40"))  # downloads per refresh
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
# A dated update the filer appends to an existing Health Log entry, e.g.
# "**Dec 18 follow-up (Dr. Erin, text):** ...". History shows each one on its own day.
FOLLOW_UP = re.compile(
    r"^\s*\**\s*(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.?\s+(\d{1,2})\s+follow[- ]?up\b([^:\n]*):\**\s*",
    re.I)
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
    text = MD_NOISE.sub("", text or "")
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
        "photos": photos,
    }


def split_follow_ups(text, base_ms):
    """Split an entry's text into (opening text, [follow-ups]). Each follow-up is
    {"when": ms, "label": "(Dr. Erin, text)", "text": ...}, dated by its own heading
    at noon barn time. The year comes from the entry's date (a Jan follow-up on a
    Dec entry rolls into the next year). Anything after a * * * divider (the group
    text the filer copies in) stays with the follow-up it came in with."""
    base = datetime.fromtimestamp((base_ms or time.time() * 1000) / 1000, BARN_TZ)
    opening, ups, cur = [], [], None
    for line in (text or "").splitlines():
        m = FOLLOW_UP.match(line)
        if m:
            mon = MONTHS.index(m.group(1)[:3].lower()) + 1
            year = base.year + (1 if mon < base.month else 0)
            try:
                day = datetime(year, mon, int(m.group(2)), 12, tzinfo=BARN_TZ)
            except ValueError:
                (cur["lines"] if cur else opening).append(line)
                continue
            cur = {"when": int(day.timestamp() * 1000), "label": m.group(3).strip(),
                   "lines": [line[m.end():]]}
            ups.append(cur)
            continue
        if SEPARATOR.match(line) and not cur:
            opening.append(line)
            continue
        (cur["lines"] if cur else opening).append(line)
    out = []
    for u in ups:
        body = [l for l in u["lines"]
                if not SEPARATOR.match(l) and not META_SOURCE.match(l) and not META_BY.match(l)]
        out.append({"when": u["when"], "label": u["label"], "text": "\n".join(body)})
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
    opening, ups = split_follow_ups(task.get("text_content") or "", p["when"])
    if not ups:
        return [p]
    p["text"] = _plain(opening)
    posts = [p]
    for u in ups:
        if u["when"] <= p["when"]:
            continue
        posts.append({**p, "id": f"{p['id']}@{u['when']}", "task_id": p["id"],
                      "when": _not_ahead(u["when"]), "title": f"{p['title']}: follow-up" + (f" ({u['label'].strip('() ')})" if u["label"].strip("() ") else ""),
                      "text": _plain(u["text"]), "follow_up": u["label"]})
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
def _fetch(session, list_id, since_ms):
    """Yield tasks a page at a time, so a page is turned into posts and let go
    before the next one is read (instead of holding the whole list at once)."""
    page = 0
    while True:
        r = session.get(
            f"{BASE}/list/{list_id}/task",
            params={"include_closed": "true", "subtasks": "true", "page": page,
                    "date_updated_gt": since_ms, "order_by": "created", "reverse": "true"},
            timeout=HTTP_TIMEOUT,
        )
        r.raise_for_status()
        payload = r.json()
        batch = payload.get("tasks") or []
        last = payload.get("last_page", True)
        del payload
        yield from batch
        if last or not batch or page > 30:
            break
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
                    for t in _fetch(session, list_id, since):
                        by_task[t["id"]] = to_log_posts(t, source)
                except Exception as exc:          # one list down shouldn't blank the feed
                    log.warning("history: %s list failed: %s", source, exc)
                    if full:
                        by_task.update({k: v for k, v in self.by_task.items()
                                        if v and v[0]["source"] == source})
            limit = now * 1000          # nothing dated later than now: this is history
            posts = [p for ps in by_task.values() for p in ps if window <= p["when"] <= limit]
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


def history_payload():
    """Posts with their tags: the list's own tag (log posts) plus any ClickUp tag
    that's on the barn's fixed tag list. Tags outside the list stay in ClickUp
    but don't show here, so the site only ever shows the agreed words."""
    import tag_list
    snap = HISTORY.snapshot()
    allowed = set(tag_list.vocab())
    out = []
    for p in snap["posts"]:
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
        q.pop("ctags", None)
        out.append(q)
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
