"""
Appointment pages for the Visits tab: one page per 🏥Appointment task.

Meghann's process (2026-12-08): every appointment (vet, ER vet, farrier,
chiro, saddle fitter…) is a task in the "🐴 Horse Health Log" with Note Type
🏥Appointment. She works the prep through with Brain (in a Brain artifact,
which the API can't read), and when it's right Brain writes the final version
into the appointment task's DESCRIPTION. The site turns that description into
the visit page at #visits/appt-<task id>:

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
from visit_notes import strip

log = logging.getLogger("appointments_live")

APPT_OPTION = "6bf95eed-90e6-401c-a14b-484a7fdcc7f7"   # 📋 Animal Note Type = 🏥Appointment
# "Brief status" dropdown (Draft / Approved). Meghann approves each brief
# before staff or vendors see it (2026-12-19): a Draft brief stays hidden.
# Blank (older appointments) shows as before.
F_BRIEF_STATUS = "09587c7c-0538-42f9-9a9e-235cbb1e622a"
DRAFT_NOTE = "The brief for this visit is still being prepared. Check back soon."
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


# --- vet appointments: Brain's "ER Vet Handoff" look ---------------------------
# Meghann (2026-12-08): every vet appointment page should look like Brain's
# "Mickey ER Vet Handoff" artifact. Brain writes the description in this shape
# (the guide Brain follows is the "Vet appointment description format" page in
# the ClickUp doc "🔌 Keystone Barn site: how ClickUp feeds it"):
#
#   text before the first ## heading      -> lines under the horse's name
#   ## Presenting …                        -> rust alert box (first bold line = headline)
#   ## any section made of ### subheads    -> grid of small cards
#   ## Contacts / Care team / Who's who    -> "- **Label:** value" bullets as a fact strip
#   ## … with - [ ] items                  -> checklist (ticks + notes on the site)
#   ## … history / timeline                -> "- **Date — Title.** text" bullets as a timeline
#   ## Weights + a | label | lb | table     -> bar chart ("scale" in a 3rd column = dark bar)
#   | pipe | tables |                      -> tables; "61.41 H" / "0.59 L" flagged; "Rx: …" tagged
#   ⚠️ line                                -> warning box;  *italic paragraph* / "Note: …" -> small note
#   anything else                          -> text and bullets
TABLE_ROW = re.compile(r"^\s*\|(.+)\|\s*$")
TABLE_SEP = re.compile(r"^\s*\|?\s*:?-{2,}")
FACT = re.compile(r"^\*\*(.+?):?\*\*:?\s*(.+)$")
EVENT = re.compile(r"^\*\*(.+?)\s+[—–-]\s+(.+?)\*\*\s*(.*)$")
NUM = re.compile(r"^[~<>]?\s*\d[\d,]*(\.\d+)?")


def _cells(line):
    return [_clean_cell(c) for c in TABLE_ROW.match(line).group(1).split("|")]


def _clean_cell(c):
    parts = re.split(r"<br\s*/?>", c, flags=re.I)
    return "<br>".join(_clean(x) for x in parts if _clean(x))


def parse_handoff(md):
    """-> {intro: [lines], blocks: [...], groups: [...], done_in_doc: [...]}"""
    intro, sections, cur = [], [], None
    for raw in (md or "").splitlines():
        h2 = re.match(r"^\s{0,3}##\s+(.+?)\s*#*\s*$", raw)
        if h2 and not raw.lstrip().startswith("###"):
            cur = {"name": _clean(h2.group(1)), "lines": []}
            sections.append(cur)
        elif cur is None:
            if raw.strip() and not RULE.match(raw):
                t = _clean(raw)
                if t:
                    intro.append(t)
        else:
            cur["lines"].append(raw)

    blocks, groups, done = [], [], []
    for sec in sections:
        name, lines = sec["name"], [l for l in sec["lines"] if l.strip() and not RULE.match(l)]
        low = name.lower()
        checks = [l for l in lines if CHECK.match(l)]
        tables, rest, tbl = [], [], None
        for l in lines:
            if TABLE_ROW.match(l):
                if TABLE_SEP.match(l) and tbl is not None:
                    continue
                if tbl is None:
                    tbl = []
                    tables.append(tbl)
                tbl.append(_cells(l))
            else:
                tbl = None
                rest.append(l)
        h3s = [l for l in rest if re.match(r"^\s{0,3}###\s", l)]
        bullets = [BULLET.match(l) for l in rest if BULLET.match(l) and not CHECK.match(l)]
        btexts = [_clean(b.group(2)) for b in bullets]
        notes = [_clean(l) for l in rest if re.match(r"^\s*(\*[^*].*\*|_.*_|Note:.*)\s*$", l.strip())]
        warns = [_clean(l) for l in rest if l.strip().startswith("⚠️")]
        paras = [_clean(l) for l in rest
                 if not BULLET.match(l) and not re.match(r"^\s{0,3}###\s", l)
                 and _clean(l) not in notes and _clean(l) not in warns and _clean(l)]

        if checks:
            if paras or btexts:
                blocks.append({"type": "lines", "title": None, "items": paras + btexts})
            items = []
            for l in checks:
                c = CHECK.match(l)
                text = _clean(c.group(3))
                if not text:
                    continue
                title, detail = _split(text)
                iid = _id(name, text)
                items.append({"id": iid, "title": title, "detail": detail})
                if c.group(2).lower() == "x":
                    done.append(iid)
            g = {"name": name, "tag": None, "meta": None, "items": items}
            groups.append(g)
            blocks.append({"type": "group", "name": name})
            continue
        if low.startswith("presenting"):
            head = next((p for p in paras if p.startswith("**") and p.endswith("**")), None)
            body = [p for p in paras if p != head] + btexts
            blocks.append({"type": "alert", "label": name, "title": (head or "").strip("*"), "lines": body})
            continue
        if h3s and not tables:
            cards, card = [], None
            for l in rest:
                m = re.match(r"^\s{0,3}###\s+(.+?)\s*$", l)
                if m:
                    card = {"title": _clean(m.group(1)), "text": ""}
                    cards.append(card)
                elif card is not None and _clean(l):
                    card["text"] = (card["text"] + " " + _clean(BULLET.sub(r"\2", l))).strip()
            blocks.append({"type": "cards", "title": name, "cards": cards})
            continue
        if re.search(r"contact|care team|who'?s who|people", low) and btexts and all(FACT.match(t) for t in btexts):
            blocks.append({"type": "facts", "items": [
                {"label": FACT.match(t).group(1), "value": FACT.match(t).group(2)} for t in btexts]})
            continue
        if re.search(r"history|timeline", low) and btexts and all(EVENT.match(t) for t in btexts):
            evs = [{"date": EVENT.match(t).group(1), "title": EVENT.match(t).group(2).rstrip(".:"),
                    "text": EVENT.match(t).group(3)} for t in btexts]
            evs[-1]["now"] = True
            blocks.append({"type": "timeline", "title": name, "events": evs})
            continue
        if "weight" in low and tables and len(tables[0]) > 2 and all(NUM.match(r[1] or "") for r in tables[0][1:] if len(r) > 1):
            rows = tables[0][1:]
            bars = [[r[0], int(float(NUM.match(r[1]).group(0).lstrip("~<> ").replace(",", ""))),
                     1 if len(r) > 2 and "scale" in r[2].lower() else 0] for r in rows]
            blocks.append({"type": "bars", "title": name, "bars": bars, "note": " ".join(paras + notes) or None})
            continue
        if tables:
            for i, t in enumerate(tables):
                blocks.append({"type": "table", "title": name if i == 0 else None, "head": t[0], "rows": t[1:],
                               "note": " ".join(notes) or None if i == len(tables) - 1 else None})
            if paras or btexts:
                blocks.insert(len(blocks) - len(tables), {"type": "lines", "title": None, "items": paras + btexts})
            if warns:
                blocks.append({"type": "lines", "title": None, "items": [], "warn": " ".join(warns)})
            continue
        blocks.append({"type": "lines", "title": name, "items": paras + btexts,
                       "warn": " ".join(warns) or None, "note": " ".join(notes) or None})
    return {"intro": intro, "blocks": blocks, "groups": groups, "done_in_doc": done}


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
                               "date": d.strftime("%Y-%m-%d"), "at": int(t["due_date"]), "task_id": t["id"]})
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
        md = strip(t.get("markdown_description") or t.get("description") or "")     # not the notes the site copied there
        draft = (_dropdown_name(t, F_BRIEF_STATUS) or "").strip().lower() == "draft"
        if draft:
            md = DRAFT_NOTE
        parsed = parse_description(md)
        media = [] if draft else _media(t, None)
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
        # Name chips: Meghann, Sydney and the role ("Vet", "Farrier", "Chiro"),
        # never a specific vet's name.
        people = ["Meghann", "Sydney", _kind(t.get("name"))]
        groups = [{"name": s["name"] or "Checklist", "tag": None, "meta": None, "items": s["items"]}
                  for s in parsed["sections"] if s["items"]]
        handoff = None
        if _kind(t.get("name")).lower().startswith("vet"):
            # vet appointments get the handoff look (see parse_handoff)
            handoff = parse_handoff(md)
            groups = handoff["groups"]
            parsed["done_in_doc"] = handoff["done_in_doc"]
        seed = {
            "eyebrow": f"Keystone Barn · {d:%a} {d:%b}. {d.day}, {d.year}",
            "title": t.get("name") or "Appointment",
            "date": d.strftime("%Y-%m-%d"),
            "task_id": task_id,
            "horse": horse,
            "people": people,
            "sections": None if handoff else parsed["sections"],
            "blocks": handoff["blocks"] if handoff else None,
            "sublines": handoff["intro"] if handoff else None,
            "heading": (horse or None) if handoff else None,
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
