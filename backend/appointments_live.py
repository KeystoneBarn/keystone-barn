"""
Appointment pages for the Vet tab: one page per 🏥Appointment task.

Meghann's process (2026-12-08): every appointment (vet, ER vet, farrier,
chiro, saddle fitter…) is a task in the "🐴 Horse Health Log" with Note Type
🏥Appointment. She works the prep through with Brain (in a Brain artifact,
which the API can't read), and when it's right Brain writes the final version
into the appointment task's DESCRIPTION. The site turns that description into
the visit page at #vet/appt-<task id>:

    ## Heading                 -> a card
    - [ ] Question?            -> a checklist item (tick + notes, saved on the site)
    - bullet / paragraph       -> info text on the card (bold kept)
    * * *                      -> starts a new card
    ![](image) / ClickUp links -> dropped from the text (no links into ClickUp)

Photos and videos attached to the appointment task, and to Health Log tasks
its description links to (e.g. the March injury, for a before/after), show on
the page. They stream through /api/appt-media/... (ClickUp's attachment links
are short-lived and private), so nothing is copied onto the site's disk.

Appointments due from APPT_DAYS_BACK ago to APPT_DAYS_AHEAD ahead are listed
as chips; an older page still opens from its link. Ticks, notes and the
after-visit summary live in checklist.py, keyed "appt-<task id>".
"""
import hashlib
import logging
import os
import re
import threading
import time
from datetime import datetime
from zoneinfo import ZoneInfo

from clickup_live import BASE, HTTP_TIMEOUT, TOKEN, _dropdown_name, _session
from feed_live import F_ANIMAL, F_NOTE_TYPE, HEALTH_LIST_ID

log = logging.getLogger("appointments_live")

APPT_OPTION = "6bf95eed-90e6-401c-a14b-484a7fdcc7f7"   # 📋 Animal Note Type = 🏥Appointment
APPT_DAYS_BACK = int(os.environ.get("APPT_DAYS_BACK", "60"))
APPT_DAYS_AHEAD = int(os.environ.get("APPT_DAYS_AHEAD", "60"))
REFRESH_SECONDS = 300
SEED_TTL = 120
DAY_MS = 86_400_000
BARN_TZ = ZoneInfo("America/Chicago")
MAX_LINKED = 6

IMG_EXT = {"png", "jpg", "jpeg", "gif", "webp", "heic"}
VID_EXT = {"mov", "mp4", "m4v", "webm"}

HEAD = re.compile(r"^\s{0,3}#{1,4}\s+(.+?)\s*#*\s*$")
RULE = re.compile(r"^\s*([*\-_]\s*){3,}$")
CHECK = re.compile(r"^(\s*)[*\-+]\s+\[([ xX])\]\s+(.+?)\s*$")
BULLET = re.compile(r"^(\s*)(?:[*\-+]|\d+[.)])\s+(.+?)\s*$")
IMAGE = re.compile(r"!\[[^\]]*\]\([^)]*\)")
CU_LINK_PAREN = re.compile(r"\(\s*\[[^\]]*\]\(https?://app\.clickup\.com[^)]*\)\s*\)")
LINK = re.compile(r"\[([^\]]*)\]\(([^)]+)\)")
CU_URL = re.compile(r"\(?https?://app\.clickup\.com\S*\)?")
TASK_REF = re.compile(r"app\.clickup\.com/t/(?:\d+/)?([a-z0-9]+)", re.I)
SENTENCE_END = re.compile(r"(?<!\bDr)(?<!\bNo)(?<!\bvs)[.?!](\s+)(?=[A-Z(])")
DR = re.compile(r"\bDr\.\s+[A-Z][a-z]+")


def _clean(text):
    """Markdown line -> display text: no images, no ClickUp links, bold kept."""
    text = IMAGE.sub("", text or "")
    text = CU_LINK_PAREN.sub("", text)
    text = LINK.sub(lambda m: "" if "clickup.com" in m.group(2) and m.group(1).startswith("http") else m.group(1), text)
    text = CU_URL.sub("", text)
    text = text.replace("\\~", "~").replace("\\*", "*").replace("\\_", "_").replace("\\-", "-")
    text = re.sub(r"(?<!\*)\*(?!\*)", "", text)           # single-* italics
    text = re.sub(r"\s+", " ", text).strip()
    return re.sub(r"\s+([.,;:])", r"\1", text)


def _split(text):
    m = SENTENCE_END.search(text)
    if not m or m.start() < 12 or m.start() > 160:
        return text, None
    return text[: m.start() + 1].strip(), text[m.end():].strip() or None


def _id(card, text):
    return hashlib.sha1(f"{card}|{text}".encode()).hexdigest()[:10]


def parse_description(md):
    """-> {sections: [{name, body, items}], done_in_doc: [...]}

    body blocks are {p: text} or {ul: [{text, items}]}, each with "after": how
    many checklist items came before it, so the page keeps the doc's order."""
    sections, done = [], []
    cur = None

    def new(name):
        nonlocal cur
        cur = {"name": name, "body": [], "items": []}
        sections.append(cur)
        return cur

    for raw in (md or "").splitlines():
        if not raw.strip():
            continue
        if RULE.match(raw):
            new(None)
            continue
        h = HEAD.match(raw)
        if h:
            new(_clean(h.group(1)) or None)
            continue
        if cur is None:
            new(None)
        c = CHECK.match(raw)
        if c:
            text = _clean(c.group(3))
            if not text:
                continue
            title, detail = _split(text)
            iid = _id(cur["name"] or len(sections), text)
            cur["items"].append({"id": iid, "title": title, "detail": detail})
            if c.group(2).lower() == "x":
                done.append(iid)
            continue
        b = BULLET.match(raw)
        if b:
            text = _clean(b.group(2))
            if not text:
                continue
            depth = len(b.group(1).replace("\t", "  ")) // 2
            if not cur["body"] or "ul" not in cur["body"][-1] or cur["body"][-1]["after"] != len(cur["items"]):
                cur["body"].append({"ul": [], "after": len(cur["items"])})
            level = cur["body"][-1]["ul"]
            for _ in range(depth):
                if not level:
                    break
                level = level[-1].setdefault("items", [])
            level.append({"text": text})
            continue
        text = _clean(raw)
        if text:
            cur["body"].append({"p": text, "after": len(cur["items"])})

    sections = [s for s in sections if s["body"] or s["items"]]
    return {"sections": sections, "done_in_doc": done}


def _day(ms):
    return datetime.fromtimestamp(int(ms) / 1000, BARN_TZ)


def _horses(task):
    raw = _dropdown_name(task, F_ANIMAL) or ""
    return raw.rstrip("🐴🐶🐱🐐🐓").strip() or None


def _kind(name):
    """'Vet Appt ER: Mickey' -> 'Vet', 'Farrier Appt: …' -> 'Farrier', 'Chiro: Chiro' -> 'Chiro'."""
    head = (name or "").split(":")[0]
    head = re.sub(r"\b(Appt|Appointment|ER)\b", "", head, flags=re.I).strip()
    return head or "Visit"


class _Appts:
    def __init__(self):
        self.lock = threading.Lock()
        self.visits = []          # chips
        self.tasks = {}           # task id -> list-task json (window)
        self.seeds = {}           # task id -> (fetched_at, seed)
        self.error = None

    def _get(self, path, **params):
        r = _session().get(f"{BASE}{path}", params=params, timeout=HTTP_TIMEOUT)
        r.raise_for_status()
        return r.json()

    def refresh(self):
        if not TOKEN:
            return
        try:
            now = int(time.time() * 1000)
            import json as _json
            tasks, page = [], 0
            while page < 5:
                body = self._get(
                    f"/list/{HEALTH_LIST_ID}/task",
                    include_closed="true", subtasks="false", page=page,
                    due_date_gt=now - APPT_DAYS_BACK * DAY_MS,
                    due_date_lt=now + APPT_DAYS_AHEAD * DAY_MS,
                    custom_fields=_json.dumps([{"field_id": F_NOTE_TYPE, "operator": "=", "value": APPT_OPTION}]),
                )
                batch = body.get("tasks") or []
                tasks += batch
                if body.get("last_page", True) or not batch:
                    break
                page += 1
            visits, by_id = [], {}
            for t in tasks:
                if _dropdown_name(t, F_NOTE_TYPE) != "🏥Appointment" or not t.get("due_date"):
                    continue
                by_id[t["id"]] = t
                d = _day(t["due_date"])
                visits.append({"list_id": f"appt-{t['id']}", "title": f"{d:%b} {d.day} · {t['name']}",
                               "date": d.strftime("%Y-%m-%d"), "task_id": t["id"]})
            with self.lock:
                self.visits, self.tasks, self.error = visits, by_id, None
            log.info("appointments refresh ok: %d", len(visits))
        except Exception as exc:
            log.warning("appointments refresh failed: %s", exc)
            with self.lock:
                self.error = str(exc)

    def loop(self):
        while True:
            self.refresh()
            time.sleep(REFRESH_SECONDS)

    def task_detail(self, task_id):
        return self._get(f"/task/{task_id}", include_markdown_description="true")

    def seed(self, task_id):
        with self.lock:
            hit = self.seeds.get(task_id)
        if hit and time.time() - hit[0] < SEED_TTL:
            return hit[1]
        try:
            t = self.task_detail(task_id)
        except Exception as exc:
            log.warning("appointment %s fetch failed: %s", task_id, exc)
            return hit[1] if hit else None
        if str((t.get("list") or {}).get("id")) != str(HEALTH_LIST_ID) or not t.get("due_date"):
            return None
        md = t.get("markdown_description") or t.get("description") or ""
        parsed = parse_description(md)
        media = _media(t, None)
        for ref in list(dict.fromkeys(TASK_REF.findall(md)))[:MAX_LINKED]:
            if ref == task_id:
                continue
            try:
                lt = self.task_detail(ref)
            except Exception:
                continue
            if str((lt.get("list") or {}).get("id")) != str(HEALTH_LIST_ID):
                continue
            when = lt.get("due_date") or lt.get("start_date") or lt.get("date_created")
            label = lt.get("name") or ""
            if when:
                d = _day(when)
                label = f"{label} · {d:%b} {d.day}, {d.year}"
            media += _media(lt, label)
        d = _day(t["due_date"])
        horse = _horses(t)
        text = " ".join([t.get("name") or "", md])
        people = ["Meghann", "Sydney"] + list(dict.fromkeys(DR.findall(text)))[:2]
        if len(people) == 2:
            people.append(_kind(t.get("name")))
        groups = [{"name": s["name"] or "Checklist", "tag": None, "meta": None, "items": s["items"]}
                  for s in parsed["sections"] if s["items"]]
        seed = {
            "eyebrow": f"Keystone Barn · {d:%a} {d:%b}. {d.day}, {d.year}",
            "title": t.get("name") or "Appointment",
            "date": d.strftime("%Y-%m-%d"),
            "task_id": task_id,
            "horse": horse,
            "people": people,
            "sections": parsed["sections"],
            "groups": groups,
            "media": media,
            "done_in_doc": parsed["done_in_doc"],
            "doc_updated": int(t.get("date_updated") or 0) / 1000 or None,
            "general_label": "Findings and plan",
        }
        with self.lock:
            self.seeds[task_id] = (time.time(), seed)
        return seed


def _media(task, from_label):
    out = []
    for a in task.get("attachments") or []:
        ext = (a.get("extension") or "").lower()
        kind = "video" if ext in VID_EXT else "image" if ext in IMG_EXT else None
        if not kind:
            continue
        when = a.get("date")
        out.append({
            "task_id": task["id"], "att_id": a.get("id"), "kind": kind,
            "title": a.get("title") or "", "from": from_label,
            "date": _day(when).strftime("%b %-d, %Y") if when else None,
            "mimetype": a.get("mimetype") or ("video/mp4" if kind == "video" else "image/jpeg"),
        })
    return out


CACHE = _Appts()


def start():
    if not TOKEN:
        log.warning("CLICKUP_TOKEN unset — no appointment pages")
        return
    threading.Thread(target=CACHE.loop, name="appointments-live-refresh", daemon=True).start()


def visits():
    with CACHE.lock:
        return list(CACHE.visits)


def checklist_seed(task_id):
    return CACHE.seed(task_id)


def attachment_url(task_id, att_id):
    """A fresh signed link for one image/video attachment of a Health Log task, or None."""
    t = CACHE.task_detail(task_id)
    if str((t.get("list") or {}).get("id")) != str(HEALTH_LIST_ID):
        return None, None
    for a in t.get("attachments") or []:
        if a.get("id") == att_id:
            ext = (a.get("extension") or "").lower()
            if ext not in IMG_EXT | VID_EXT:
                return None, None
            return a.get("url_w_query") or a.get("url"), a.get("mimetype")
    return None, None


def post_comment(task_id, text):
    r = _session().post(f"{BASE}/task/{task_id}/comment",
                        json={"comment_text": text, "notify_all": False}, timeout=HTTP_TIMEOUT)
    r.raise_for_status()
    return r.json()
