"""
The notes box on the History tab.

Meghann (2026-12-24) has a bunch of notes at once, about several horses. She
pastes them here in one go; they show in History straight away as one post, so
staff see them, and the barn-feed-filer task sorts them a bit later: one post
per horse, rides onto that day's session, health news drafted for her OK.

A note can say its day and horses. An "observation" (Meghann, 2026-12-30) is one
thing seen on one horse, from the button in the horses' week. Staff ones are sorted
like any note, so the Health Log copy waits for Meghann's OK. With her PIN it goes
into the Health Log right away, as a new entry or a dated follow-up on an open one.

GET    /api/history/notes             notes nobody has sorted yet, oldest first
POST   /api/history/notes             {text, author, files, day, horses, kind, health, add_to}
                                      files: ids from note_files.py; health needs the PIN
GET    /api/history/observations/{horse}   that horse's open Observations (PIN)
POST   /api/history/notes/{id}/filed  the filer, once every piece is saved
DELETE /api/history/notes/{id}        take down one that isn't sorted yet

A sorted note stays up for LINGER_MINUTES, because the pieces only show once
History has re-read ClickUp. Nothing is deleted: rows keep filed_at/removed_at.
"""
import json
import logging
import os
import re
import sqlite3
import threading
from datetime import date, datetime, timedelta
from typing import List, Optional

from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel

import approvals
import note_files
from clickup_live import BASE, HTTP_TIMEOUT, TOKEN, _session
from today_list import BARN_TZ

log = logging.getLogger("barn-notes")
router = APIRouter()
DB_PATH = os.environ.get("BARN_NOTES_DB", os.path.join(os.path.dirname(__file__), "data", "barn_notes.db"))
MAX_CHARS = 8000
LINGER_MINUTES = 30
HEALTH_LIST = "901715510360"
F_ANIMAL, F_NOTE_TYPE = "5d51bbad-2a7b-4179-94d8-b9440b8f4922", "c59fdd97-1dab-4492-a0b3-257d62442b36"
OBSERVATION = "afdd9023-6168-4828-b056-b0461e3e6808"
# The line the filer ends every piece with: "source: history note 12"
SOURCE = re.compile(r"^\s*source:\s*history notes?\s+([\d,\s]+?)\s*$", re.I | re.M)


def _db():
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row
    con.execute("""CREATE TABLE IF NOT EXISTS barn_notes (
        id INTEGER PRIMARY KEY AUTOINCREMENT, text TEXT NOT NULL, author TEXT NOT NULL,
        created TEXT NOT NULL, filed_at TEXT, removed_at TEXT)""")
    have = {c["name"] for c in con.execute("PRAGMA table_info(barn_notes)")}
    for col in ("day", "horses", "kind", "task_id"):        # added 2026-12-30
        if col not in have:
            con.execute(f"ALTER TABLE barn_notes ADD COLUMN {col} TEXT")
    # Records Meghann took off the History tab (history_edit.py). ClickUp keeps them.
    con.execute("CREATE TABLE IF NOT EXISTS hidden_posts (post_id TEXT PRIMARY KEY, at TEXT NOT NULL)")
    return con


def _now():
    return datetime.now(BARN_TZ)


def _animals():
    from training_log import ANIMALS        # name -> ClickUp option
    return ANIMALS


def _waiting():
    con = _db()
    rows = con.execute("SELECT * FROM barn_notes WHERE filed_at IS NULL AND removed_at IS NULL ORDER BY id").fetchall()
    con.close()
    files = note_files.by_owner()
    return [{"id": r["id"], "text": r["text"], "author": r["author"], "created": r["created"],
             "day": r["day"] or r["created"][:10], "day_picked": bool(r["day"]),
             "horses": json.loads(r["horses"] or "[]"), "kind": r["kind"] or "note", "files": files.get(f"note:{r['id']}", [])} for r in rows]


class NewNote(BaseModel):
    text: str = ""
    author: str
    files: List[str] = []
    day: Optional[str] = None       # the day it happened, if they picked one
    horses: List[str] = []
    kind: str = "note"              # or "observation": one horse, one thing seen
    health: bool = False            # an observation straight into the Health Log (PIN)
    add_to: Optional[str] = None    # that horse's open Observation it's more news about


@router.get("/api/history/notes")
def list_notes():
    return {"notes": _waiting()}


def _day(v):
    if not v:
        return None
    try:
        d = date.fromisoformat(v)
    except ValueError:
        raise HTTPException(400, "Pick the day again")
    if d > _now().date():
        raise HTTPException(400, "That day hasn't happened yet")
    return d.isoformat()


def _nice(iso):
    d = date.fromisoformat(iso[:10])
    return f"{d.strftime('%b')} {d.day}"


def _title(text):
    """The first sentence, short enough for a name."""
    first = re.split(r"(?<=[.!?])\s|\n", text.strip(), maxsplit=1)[0].strip().rstrip(".")
    return first if len(first) <= 80 else first[:80].rsplit(" ", 1)[0] + "…"


def _field(t, fid):
    """The option id a dropdown is set to. ClickUp answers with its position or its id."""
    f = next((f for f in t.get("custom_fields") or [] if f.get("id") == fid), {})
    v = f.get("value")
    v = v.get("id") if isinstance(v, dict) else v
    return next((o["id"] for o in (f.get("type_config") or {}).get("options") or [] if v is not None and v in (o.get("id"), o.get("orderindex"))), v)


def _get(session, task_id):
    r = session.get(f"{BASE}/task/{task_id}", timeout=HTTP_TIMEOUT, params={"include_markdown_description": "true"})
    r.raise_for_status()
    return r.json()


def _to_health(session, note, add_to):
    """Write an observation to the Health Log. -> the ClickUp entry"""
    horse, day = note["horse"], note["day"]
    posted = date.fromisoformat(note["created"][:10])
    source = (f"Source: posted on the Keystone Barn site by {note['author']}, {_nice(note['created'])}, {posted.year}\n\n"
              f"source: history note {note['id']}")
    if add_to:
        t = _get(session, add_to)
        if (str((t.get("list") or {}).get("id")) != HEALTH_LIST or _field(t, F_ANIMAL) != _animals()[horse]
                or _field(t, F_NOTE_TYPE) != OBSERVATION or (t.get("status") or {}).get("type") in ("closed", "done")):
            raise ValueError("not an open observation for this horse")
        old = (t.get("markdown_description") or t.get("description") or "").rstrip()
        new = f"**{_nice(day)} follow-up ({note['author']}, barn site):** {note['text']}\n\n{source}"
        session.put(f"{BASE}/task/{t['id']}", timeout=HTTP_TIMEOUT,
                    json={"markdown_content": f"{old}\n\n{new}".strip()}).raise_for_status()
        return t["id"]
    d = date.fromisoformat(day)
    at = int(datetime(d.year, d.month, d.day, tzinfo=BARN_TZ).timestamp() * 1000)
    r = session.post(f"{BASE}/list/{HEALTH_LIST}/task", timeout=HTTP_TIMEOUT, json={
        "name": f"{horse}: {_title(note['text'])}", "status": "in progress",
        "start_date": at, "start_date_time": False, "due_date": at, "due_date_time": False,
        "markdown_content": f"{note['text']}\n\n{source}",
        "custom_fields": [{"id": F_ANIMAL, "value": _animals()[horse]}, {"id": F_NOTE_TYPE, "value": OBSERVATION}]})
    r.raise_for_status()
    return r.json()["id"]


def _show(session, task_id):
    """Put the entry on History now, not at its next refresh."""
    try:
        import history_live
        history_live.HISTORY.replace(_get(session, task_id), {"source": "health", "photos": []})
    except Exception as exc:
        log.warning("%s is saved but not on History yet: %s", task_id, exc)


def send_files(session=None):
    """Photos on observations that went into the Health Log. Called again by the training log's loop."""
    con = _db()
    rows = con.execute("SELECT id, task_id FROM barn_notes WHERE task_id IS NOT NULL").fetchall()
    con.close()
    tasks = {f"note:{r['id']}": r["task_id"] for r in rows}
    for owner in sorted(note_files.pending(tasks)):
        note_files.deliver(session or _session(), owner, tasks[owner])


@router.get("/api/history/observations/{horse}")
def open_observations(horse: str, x_pin: Optional[str] = Header(None)):
    if not approvals.pin_ok(x_pin):
        raise HTTPException(401, "Wrong PIN")
    if horse not in _animals():
        raise HTTPException(404, "No such horse")
    if not TOKEN:
        raise HTTPException(503, "Can't reach ClickUp right now")
    try:
        r = _session().get(f"{BASE}/list/{HEALTH_LIST}/task", timeout=HTTP_TIMEOUT, params={
            "order_by": "updated", "custom_fields": json.dumps([
                {"field_id": F_ANIMAL, "operator": "=", "value": _animals()[horse]},
                {"field_id": F_NOTE_TYPE, "operator": "=", "value": OBSERVATION}])})
        r.raise_for_status()
        tasks = r.json().get("tasks") or []
    except Exception as exc:
        log.warning("open observations for %s: %s", horse, exc)
        raise HTTPException(502, "ClickUp didn't answer")
    return {"open": [{"id": t["id"], "name": re.sub(rf"^{horse}:\s*", "", t.get("name") or "")} for t in tasks
                     if (t.get("status") or {}).get("type") not in ("closed", "done")]}


@router.post("/api/history/notes")
def add_note(b: NewNote, x_pin: Optional[str] = Header(None)):
    text, author, day = b.text.strip(), b.author.strip()[:40], _day(b.day)
    horses = [h for h in dict.fromkeys(b.horses) if h in _animals()]
    kind = "observation" if b.kind == "observation" else None
    if not (text or b.files) or not author:
        raise HTTPException(400, "Write a note and say who it's from")
    if len(text) > MAX_CHARS:
        raise HTTPException(400, "That's too long for one post. Split it in two.")
    if kind and (len(horses) != 1 or not text):
        raise HTTPException(400, "Say which horse and what you saw")
    if b.health and not kind:
        raise HTTPException(400, "Only an observation goes straight to the Health Log")
    if b.health and not approvals.pin_ok(x_pin):
        raise HTTPException(401, "Wrong PIN")
    con = _db()
    if kind and not day:
        day = _now().date().isoformat()
    # A double tap, or a retry on bad wifi: the same words, or for photos with no words, the same photos.
    about = (day, json.dumps(horses) if horses else None, kind)
    same = next((r for r in con.execute("""SELECT id, task_id FROM barn_notes WHERE text=? AND author=? AND day IS ? AND horses IS ? AND kind IS ?
                                           AND removed_at IS NULL AND (filed_at IS NULL OR task_id IS NOT NULL)""", (text, author, *about)).fetchall()
                 if text or {f["id"] for f in note_files.by_owner().get(f"note:{r['id']}", [])} & set(b.files)), None)
    if same:
        con.close()
        note_files.link(b.files, f"note:{same['id']}")
        return {"id": same["id"], "health": bool(same["task_id"])}
    created = _now().isoformat(timespec="seconds")
    nid = con.execute("INSERT INTO barn_notes (text, author, created, day, horses, kind) VALUES (?,?,?,?,?,?)", (text, author, created, *about)).lastrowid
    con.commit()
    note_files.link(b.files, f"note:{nid}")
    task_id = None
    if b.health:
        # If ClickUp fails, the note stays up and is sorted the usual way. It isn't tried again
        # here: the entry may exist, and the filer looks for its "source: history note" line first.
        try:
            session = _session()
            task_id = _to_health(session, {"id": nid, "text": text, "author": author, "horse": horses[0], "day": day, "created": created}, b.add_to)
            con.execute("UPDATE barn_notes SET task_id=?, filed_at=? WHERE id=?", (task_id, _now().isoformat(timespec="seconds"), nid))
            con.commit()
        except Exception as exc:
            log.warning("observation %s didn't reach the Health Log: %s", nid, exc)
        else:
            _show(session, task_id)
            if b.files:
                threading.Thread(target=_send_quietly, daemon=True).start()
    con.close()
    return {"id": nid, "health": bool(task_id)}


def _send_quietly():
    try:
        send_files()
    except Exception as exc:
        log.warning("observation photos will be tried again: %s", exc)


def _close(nid, column):
    con = _db()
    n = con.execute(f"UPDATE barn_notes SET {column}=? WHERE id=? AND filed_at IS NULL AND removed_at IS NULL",
                    (_now().isoformat(timespec="seconds"), nid)).rowcount
    con.commit()
    con.close()
    if not n:
        raise HTTPException(404, "That note was already sorted or taken down")
    return {"ok": True}


@router.post("/api/history/notes/{nid}/filed")
def mark_filed(nid: int):
    left = note_files.unplaced(nid)
    if left:
        raise HTTPException(409, "Not placed yet: " + ", ".join(f"{f['name']} ({f['id']})" for f in left))
    return _close(nid, "filed_at")


@router.delete("/api/history/notes/{nid}")
def take_down(nid: int):
    done = _close(nid, "removed_at")
    note_files.unlink(f"note:{nid}")
    return done


def posts():
    """Notes as History posts: the unsorted ones, plus any sorted a moment ago."""
    try:
        con = _db()
        rows = con.execute("SELECT * FROM barn_notes WHERE removed_at IS NULL AND task_id IS NULL AND (filed_at IS NULL OR filed_at>?)",
                           ((_now() - timedelta(minutes=LINGER_MINUTES)).isoformat(timespec="seconds"),)).fetchall()
        con.close()
    except Exception as exc:
        log.warning("notes unreadable: %s", exc)
        return []
    return [_post(r) for r in rows]


def _post(r):
    horses, made = json.loads(r["horses"] or "[]"), datetime.fromisoformat(r["created"])
    # An earlier day goes under that day, at the 4:00 AM ClickUp uses for "no time".
    at = made if not r["day"] or r["day"] == r["created"][:10] else datetime.combine(
        date.fromisoformat(r["day"]), datetime.min.time(), BARN_TZ).replace(hour=4)
    return {"id": f"note:{r['id']}", "source": "note", "note_id": r["id"], "sorted": bool(r["filed_at"]),
            "observation": r["kind"] == "observation", "when": int(at.timestamp() * 1000),
            "horse": horses[0] if len(horses) == 1 else None, "title": "Observation" if r["kind"] else "Barn notes",
            "text": r["text"], "replies": [], "by": r["author"], "videos": 0, "reactions": "",
            "tags": [h.lower() for h in horses], "check": False, "photos": []}


def hide(post_id):
    con = _db()
    con.execute("INSERT OR REPLACE INTO hidden_posts VALUES (?,?)", (post_id, _now().isoformat(timespec="seconds")))
    con.commit()
    con.close()


def unhide(post_id):
    con = _db()
    con.execute("DELETE FROM hidden_posts WHERE post_id=?", (post_id,))
    con.commit()
    con.close()


def hidden():
    try:
        con = _db()
        ids = {r["post_id"] for r in con.execute("SELECT post_id FROM hidden_posts")}
        con.close()
        return ids
    except Exception as exc:
        log.warning("hidden posts unreadable: %s", exc)
        return set()


def source_ids(text):
    return [i for m in SOURCE.finditer(text or "") for i in re.findall(r"\d+", m.group(1))]


def once_per_horse(posts):
    """A health note is posted for staff right away, then goes on the horse's
    record once Meghann OKs it. History keeps the first and skips the second."""
    key = lambda p: {(p.get("horse"), i) for i in p.get("note_ids") or []}
    told = {k for p in posts if p["source"] == "feed" for k in key(p)}
    return [p for p in posts if p["source"] == "feed" or not key(p) or not key(p) <= told]
