"""
Live vet-visit agenda for the Visits tab, read from the ClickUp doc Brain writes
before each visit.

Her habit (since 2026-12-03): before a vet visit she talks it through with
ClickUp Brain, and Brain writes a doc in the "🐴 Horse Health Log" list named
like "Dec. 3 Farrier Films & Vet Rechecks | Dr. Jon". The newest doc in that
list with "vet" in its name is the current agenda. No code change or deploy is
needed for a new visit.

Doc shape (verified on the Dec. 3 doc), parsed from its markdown:

    **Keystone Barn · Thursday morning, December 3, 2026 · Dr. Jon Engstrom**
    Start with **Hugo, Tammy and Qu**. ...                 <- intro
    ## First up: Hugo, Tammy and Qu                        <- section
    ### Hugo | Films, shoeing and injection follow-up      <- one card per horse
    - [ ] Take hoof films with the farriers. Hugo's ...    <- item
    ## Lab follow-up                                       <- section, no ###:
    - [ ] Ask Stillwater Equine to send ...                   the section is the card
    ## Visit notes                                         <- no items: skipped

Each item's first sentence is its title; the rest is the detail. Item ids are a
hash of the card name + item text, so Brain can reorder items without losing
ticks (rewording an item starts it fresh). `- [x]` items show as done.

Ticks and notes are stored on the site by checklist.py under list id
"vet-<doc id>", so each visit starts clean.
"""
import hashlib
import logging
import os
import re
import threading
import time

from clickup_live import HTTP_TIMEOUT, TOKEN, _session
from feed_live import HEALTH_LIST_ID

log = logging.getLogger("vet_live")

WORKSPACE_ID = os.environ.get("CLICKUP_WORKSPACE_ID", "2331048")
# Pin a specific doc (e.g. while Brain drafts the next one) with CLICKUP_VET_DOC.
PINNED_DOC = os.environ.get("CLICKUP_VET_DOC", "").strip()
REFRESH_SECONDS = int(os.environ.get("CLICKUP_VET_REFRESH_SECONDS", "300"))
BASE_V3 = "https://api.clickup.com/api/v3"

H2 = re.compile(r"^\s{0,3}##\s+(.+?)\s*$")
H3 = re.compile(r"^\s{0,3}###\s+(.+?)\s*$")
ITEM = re.compile(r"^\s*[*\-]\s+\[([ xX])\]\s+(.+?)\s*$")
LINK = re.compile(r"\[([^\]]*)\]\(([^)]+)\)")
URL = re.compile(r"\(?https?://\S+\)?")
SENTENCE_END = re.compile(r"(?<!\bDr)(?<!\bNo)(?<!\bvs)(?<![A-Z][a-z]{2})[.?!](\s+)(?=[A-Z])")
VET_NAME = re.compile(r"\bvet\b", re.I)


def _plain(text):
    text = LINK.sub(lambda m: m.group(1), text or "")
    text = URL.sub("", text)
    text = re.sub(r"[*_`]+", "", text)
    return re.sub(r"\s+", " ", text).strip()


def _split(text):
    """First sentence -> title, the rest -> detail."""
    m = SENTENCE_END.search(text)
    if not m or m.start() < 12:
        return text.rstrip("."), None
    title = text[: m.start() + 1].strip()
    if title.endswith("."):
        title = title[:-1]
    return title, text[m.end():].strip() or None


def _id(card, text):
    return hashlib.sha1(f"{card}|{text}".encode()).hexdigest()[:10]


def parse(markdown):
    """Doc markdown -> {eyebrow, intro, groups: [{name, tag, meta, items}]}."""
    eyebrow, intro, groups = None, [], []
    section, card = None, None

    def new_card(name, meta):
        return {"name": name, "tag": section, "meta": meta, "items": []}

    for line in (markdown or "").splitlines():
        h2 = H2.match(line)
        if h2 and not line.lstrip().startswith("###"):
            title = _plain(h2.group(1))
            # "First up: Hugo, Tammy and Qu" -> tag "First up"
            section = title.split(":")[0].strip()
            card = new_card(title, None)
            groups.append(card)
            continue
        h3 = H3.match(line)
        if h3:
            name, _, meta = _plain(h3.group(1)).partition("|")
            card = new_card(name.strip(), meta.strip() or None)
            groups.append(card)
            continue
        it = ITEM.match(line)
        if it and card is not None:
            text = _plain(it.group(2))
            if not text:
                continue
            title, detail = _split(text)
            card["items"].append({
                "id": _id(card["name"], text),
                "title": title,
                "detail": detail,
                "done_in_doc": it.group(1).lower() == "x",
            })
            continue
        if section is None:
            text = _plain(line)
            if not text:
                continue
            if eyebrow is None and line.strip().startswith("**") and line.strip().endswith("**"):
                eyebrow = text
            else:
                intro.append(text)

    groups = [g for g in groups if g["items"]]
    for g in groups:
        # a section that is itself the card (e.g. "Lab follow-up") needs no tag
        if g["tag"] == g["name"].split(":")[0].strip():
            g["tag"] = None
    return {"eyebrow": eyebrow, "intro": " ".join(intro) or None, "groups": groups}


class _VetCache:
    def __init__(self):
        self.lock = threading.Lock()
        self.agenda = None        # newest agenda
        self.by_doc = {}          # doc id -> agenda (kept so old visit links still open)
        self.fetched_at = 0.0
        self.error = None
        self.refreshing = False

    def _docs(self):
        """Docs whose parent is the Health Log, newest first."""
        docs, cursor = [], None
        for _ in range(20):
            params = {"parent_id": HEALTH_LIST_ID, "limit": 100}
            if cursor:
                params["next_cursor"] = cursor
            r = _session().get(f"{BASE_V3}/workspaces/{WORKSPACE_ID}/docs",
                               params=params, timeout=HTTP_TIMEOUT)
            r.raise_for_status()
            body = r.json()
            docs += body.get("docs") or []
            cursor = body.get("next_cursor")
            if not cursor:
                break
        keep = [
            d for d in docs
            if not d.get("deleted") and not d.get("archived")
            and str((d.get("parent") or {}).get("id")) == str(HEALTH_LIST_ID)
            and VET_NAME.search(d.get("name") or "")
        ]
        return sorted(keep, key=lambda d: int(d.get("date_created") or 0), reverse=True)

    def _load(self, doc_id, name=None):
        r = _session().get(f"{BASE_V3}/workspaces/{WORKSPACE_ID}/docs/{doc_id}/pages",
                           params={"content_format": "text/md", "max_page_depth": -1},
                           timeout=HTTP_TIMEOUT)
        r.raise_for_status()
        pages = r.json()
        pages = pages if isinstance(pages, list) else pages.get("pages") or []
        if not pages:
            return None
        page = pages[0]
        agenda = parse(page.get("content") or "")
        if not agenda["groups"]:
            return None
        agenda.update({
            "doc_id": doc_id,
            "list_id": f"vet-{doc_id}",
            "title": _plain(name or page.get("name") or "Vet visit"),
            "updated": int(page.get("date_updated") or 0) / 1000 or None,
        })
        return agenda

    def refresh(self):
        if not TOKEN:
            with self.lock:
                self.error = "CLICKUP_TOKEN is not set"
            return
        with self.lock:
            if self.refreshing:
                return
            self.refreshing = True
        try:
            # Keep the 5 newest vet docs (not just the newest), so an older
            # visit's page and its saved ticks stay reachable after Brain
            # writes the next one.
            loaded = []
            if PINNED_DOC:
                a = self._load(PINNED_DOC)
                loaded = [a] if a else []
            else:
                for d in self._docs()[:5]:
                    a = self._load(d["id"], d.get("name"))
                    if a:
                        a["created"] = int(d.get("date_created") or 0) / 1000 or None
                        loaded.append(a)
            if not loaded:
                raise ValueError("no vet doc with checklist items in the Health Log")
            agenda = loaded[0]
            with self.lock:
                self.agenda = agenda
                for a in loaded:
                    self.by_doc[a["doc_id"]] = a
                self.fetched_at = time.time()
                self.error = None
            log.info("vet refresh ok: %s (%d groups)", agenda["title"], len(agenda["groups"]))
        except Exception as exc:
            log.warning("vet refresh failed: %s", exc)
            with self.lock:
                self.error = str(exc)
        finally:
            with self.lock:
                self.refreshing = False

    def loop(self):
        while True:
            self.refresh()
            time.sleep(max(60, REFRESH_SECONDS))


CACHE = _VetCache()


def start():
    if not TOKEN:
        log.warning("CLICKUP_TOKEN unset — no vet agenda")
        return
    threading.Thread(target=CACHE.loop, name="vet-live-refresh", daemon=True).start()


def vet_payload():
    with CACHE.lock:
        return {
            "live": CACHE.agenda is not None,
            "age_seconds": round(time.time() - CACHE.fetched_at, 1) if CACHE.fetched_at else None,
            "error": CACHE.error,
            "agenda": CACHE.agenda,
            "visits": [
                {"list_id": a["list_id"], "title": a["title"],
                 "date": DOC_TASK.get(a["doc_id"], (None, None))[1] or _day(a.get("created") or a.get("updated")),
                 "task_id": DOC_TASK.get(a["doc_id"], (None, None))[0]}
                for a in CACHE.by_doc.values()
            ],
        }


def _day(ts):
    if not ts:
        return None
    return time.strftime("%Y-%m-%d", time.localtime(ts))


# Brain docs written before appointments carried their own agenda: which
# appointment task each one belongs to (summary target) and the visit day.
DOC_TASK = {"274d8-28797": ("1dg0kkxwf2j", "2026-12-03")}   # Dec 3 · Vet Appt: Herd


def checklist_seed(doc_id):
    """The agenda for one doc in checklist.py's seed shape, or None."""
    with CACHE.lock:
        a = CACHE.by_doc.get(doc_id)
    if not a:
        return None
    return {
        "eyebrow": a.get("eyebrow") or "Keystone Barn · Vet visit",
        "title": a["title"],
        "subtitle": a.get("intro") or "",
        "groups": [
            {"name": g["name"], "tag": g["tag"], "meta": g["meta"],
             "items": [{"id": i["id"], "title": i["title"], "detail": i["detail"]} for i in g["items"]]}
            for g in a["groups"]
        ],
        "done_in_doc": [i["id"] for g in a["groups"] for i in g["items"] if i["done_in_doc"]],
        "doc_updated": a.get("updated"),
        "task_id": DOC_TASK.get(doc_id, (None, None))[0],
        "date": DOC_TASK.get(doc_id, (None, None))[1],
    }
