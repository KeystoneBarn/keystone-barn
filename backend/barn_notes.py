"""
The notes box on the History tab.

Meghann (2026-12-24) has a bunch of notes at once, about several horses. She
pastes them here in one go; they show in History straight away as one post, so
staff see them, and the barn-feed-filer task sorts them a bit later: one post
per horse, rides onto that day's session, health news drafted for her OK.

GET    /api/history/notes             notes nobody has sorted yet, oldest first
POST   /api/history/notes             {text, author, files}   files: ids from note_files.py
POST   /api/history/notes/{id}/filed  the filer, once every piece is saved
DELETE /api/history/notes/{id}        take down one that isn't sorted yet

A sorted note stays up for LINGER_MINUTES, because the pieces only show once
History has re-read ClickUp. Nothing is deleted: rows keep filed_at/removed_at.
"""
import logging
import os
import re
import sqlite3
from datetime import datetime, timedelta
from typing import List

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

import note_files
from today_list import BARN_TZ

log = logging.getLogger("barn-notes")
router = APIRouter()
DB_PATH = os.environ.get("BARN_NOTES_DB", os.path.join(os.path.dirname(__file__), "data", "barn_notes.db"))
MAX_CHARS = 8000
LINGER_MINUTES = 30
# The line the filer ends every piece with: "source: history note 12"
SOURCE = re.compile(r"^\s*source:\s*history notes?\s+([\d,\s]+?)\s*$", re.I | re.M)


def _db():
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row
    con.execute("""CREATE TABLE IF NOT EXISTS barn_notes (
        id INTEGER PRIMARY KEY AUTOINCREMENT, text TEXT NOT NULL, author TEXT NOT NULL,
        created TEXT NOT NULL, filed_at TEXT, removed_at TEXT)""")
    # Records Meghann took off the History tab (history_edit.py). ClickUp keeps them.
    con.execute("CREATE TABLE IF NOT EXISTS hidden_posts (post_id TEXT PRIMARY KEY, at TEXT NOT NULL)")
    return con


def _now():
    return datetime.now(BARN_TZ)


def _waiting():
    con = _db()
    rows = con.execute("SELECT * FROM barn_notes WHERE filed_at IS NULL AND removed_at IS NULL ORDER BY id").fetchall()
    con.close()
    files = note_files.by_owner()
    return [{"id": r["id"], "text": r["text"], "author": r["author"], "created": r["created"],
             "day": r["created"][:10], "files": files.get(f"note:{r['id']}", [])} for r in rows]


class NewNote(BaseModel):
    text: str = ""
    author: str
    files: List[str] = []


@router.get("/api/history/notes")
def list_notes():
    return {"notes": _waiting()}


@router.post("/api/history/notes")
def add_note(b: NewNote):
    text, author = b.text.strip(), b.author.strip()[:40]
    if not (text or b.files) or not author:
        raise HTTPException(400, "Write a note and say who it's from")
    if len(text) > MAX_CHARS:
        raise HTTPException(400, "That's too long for one post. Split it in two.")
    con = _db()
    # A double tap, or a retry on bad wifi: the same words, or for photos with no words, the same photos.
    same = next((r for r in con.execute("SELECT id FROM barn_notes WHERE text=? AND author=? AND filed_at IS NULL AND removed_at IS NULL",
                                        (text, author)).fetchall()
                 if text or {f["id"] for f in note_files.by_owner().get(f"note:{r['id']}", [])} & set(b.files)), None)
    nid = same["id"] if same else con.execute(
        "INSERT INTO barn_notes (text, author, created) VALUES (?,?,?)",
        (text, author, _now().isoformat(timespec="seconds"))).lastrowid
    con.commit()
    con.close()
    note_files.link(b.files, f"note:{nid}")
    return {"id": nid}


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
        rows = con.execute("SELECT * FROM barn_notes WHERE removed_at IS NULL AND (filed_at IS NULL OR filed_at>?)",
                           ((_now() - timedelta(minutes=LINGER_MINUTES)).isoformat(timespec="seconds"),)).fetchall()
        con.close()
    except Exception as exc:
        log.warning("notes unreadable: %s", exc)
        return []
    return [{"id": f"note:{r['id']}", "source": "note", "note_id": r["id"], "sorted": bool(r["filed_at"]),
             "when": int(datetime.fromisoformat(r["created"]).timestamp() * 1000),
             "horse": None, "title": "Barn notes", "text": r["text"], "replies": [], "by": r["author"],
             "videos": 0, "reactions": "", "tags": [], "check": False, "photos": []} for r in rows]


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
