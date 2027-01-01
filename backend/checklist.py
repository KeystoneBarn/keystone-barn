"""Shared checklists: anyone with the link can check items off and add notes.

No login. Each check records who (picked from PEOPLE) and when.
Notes are append-only so two people typing at once never overwrite each other.

Add a new checklist by dropping a JSON file in backend/checklists/<id>.json.
It is then live at /checklist/<id>.
"""
import json
import os
import sqlite3
import time
from pathlib import Path

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel

import appointments_live
import vet_live
import visit_notes

router = APIRouter()

BASE = Path(__file__).parent
SEED_DIR = BASE / "checklists"
PAGE = BASE / "static" / "checklist.html"
# Point this at the same persistent folder the existing SQLite DB uses.
# Same persistent folder as zones.db (Render disk mounted at /app/data).
DB_PATH = os.environ.get("CHECKLIST_DB", str(BASE / "data" / "checklists.db"))

# Name chips: never a specific vet (Meghann, 2026-12-08: "don't specify which
# vet since that will be in the records elsewhere").
PEOPLE = ["Meghann", "Sydney", "Vet"]
GENERAL = "_general"


def _db():
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row
    con.execute(
        "CREATE TABLE IF NOT EXISTS cl_checks ("
        " list_id TEXT, item_id TEXT, done INTEGER, who TEXT, at REAL,"
        " PRIMARY KEY (list_id, item_id))"
    )
    con.execute(
        "CREATE TABLE IF NOT EXISTS cl_notes ("
        " id INTEGER PRIMARY KEY AUTOINCREMENT, list_id TEXT, item_id TEXT,"
        " who TEXT, text TEXT, at REAL)"
    )
    con.execute(
        "CREATE TABLE IF NOT EXISTS cl_posts ("
        " id INTEGER PRIMARY KEY AUTOINCREMENT, list_id TEXT, task_id TEXT,"
        " who TEXT, at REAL)"
    )
    visit_notes.tables(con)
    return con


def _seed(list_id: str) -> dict:
    if not list_id.replace("-", "").replace("_", "").isalnum():
        raise HTTPException(404, "No such checklist")
    if list_id.startswith("appt-"):
        # Appointment pages come live from the 🏥Appointment task's description
        # (appointments_live.py).
        seed = appointments_live.checklist_seed(list_id[5:])
        if not seed:
            raise HTTPException(404, "No such checklist")
        return dict(seed)
    if list_id.startswith("vet-"):
        # Vet-visit agendas come live from the ClickUp doc Brain writes (vet_live.py).
        seed = vet_live.checklist_seed(list_id[4:])
        if not seed:
            raise HTTPException(404, "No such checklist")
        return seed
    path = SEED_DIR / f"{list_id}.json"
    if not path.exists():
        raise HTTPException(404, "No such checklist")
    return json.loads(path.read_text())


def _people(seed: dict) -> list:
    """Names allowed to tick/note: the visit's own "people" list, else PEOPLE."""
    return seed.get("people") or PEOPLE


def json_vet_visits() -> list:
    """JSON checklists marked "vet": true show on the Visits tab as visits."""
    out = []
    for path in sorted(SEED_DIR.glob("*.json")):
        try:
            seed = json.loads(path.read_text())
        except ValueError:
            continue
        if seed.get("vet"):
            out.append({"list_id": path.stem, "title": seed.get("title") or path.stem,
                        "date": seed.get("date"), "task_id": seed.get("task_id")})
    return out


def _item_ids(seed: dict) -> set:
    return {i["id"] for g in seed["groups"] for i in g["items"]}


class CheckIn(BaseModel):
    item_id: str
    done: bool
    who: str


class NoteIn(BaseModel):
    item_id: str
    who: str
    text: str


@router.get("/checklist/{list_id}")
def checklist_page(list_id: str):
    _seed(list_id)
    return FileResponse(PAGE)


@router.get("/api/checklists/{list_id}")
def get_checklist(list_id: str):
    seed = _seed(list_id)
    with _db() as con:
        checks = {
            r["item_id"]: {"who": r["who"], "at": r["at"]}
            for r in con.execute(
                "SELECT * FROM cl_checks WHERE list_id=? AND done=1", (list_id,)
            )
        }
        notes = [
            dict(r)
            for r in con.execute(
                "SELECT id, item_id, who, text, at FROM cl_notes"
                " WHERE list_id=? ORDER BY at",
                (list_id,),
            )
        ]
    # Items already ticked in the ClickUp doc ([x]) show as done unless someone
    # has ticked/unticked them on the site since.
    with _db() as con:
        touched = {r["item_id"] for r in con.execute(
            "SELECT item_id FROM cl_checks WHERE list_id=?", (list_id,))}
    for item_id in seed.pop("done_in_doc", []):
        if item_id not in touched:
            checks[item_id] = {"who": "ClickUp", "at": seed.get("doc_updated") or time.time()}
    with _db() as con:
        posts = [dict(r) for r in con.execute(
            "SELECT who, at, task_id FROM cl_posts WHERE list_id=? ORDER BY at", (list_id,))]
        sync = visit_notes.status(con, list_id)
    return {"list": seed, "people": _people(seed), "checks": checks, "notes": notes, "posts": posts, "sync": sync}


@router.post("/api/checklists/{list_id}/check")
def set_check(list_id: str, body: CheckIn):
    seed = _seed(list_id)
    if body.item_id not in _item_ids(seed):
        raise HTTPException(400, "Unknown item")
    if body.who not in _people(seed):
        raise HTTPException(400, "Pick a name first")
    with _db() as con:
        con.execute(
            "INSERT OR REPLACE INTO cl_checks VALUES (?,?,?,?,?)",
            (list_id, body.item_id, int(body.done), body.who, time.time()),
        )
        visit_notes.remember(con, list_id, seed)
    return {"ok": True}


@router.post("/api/checklists/{list_id}/notes")
def add_note(list_id: str, body: NoteIn):
    seed = _seed(list_id)
    if body.item_id not in _item_ids(seed) | {GENERAL}:
        raise HTTPException(400, "Unknown item")
    if body.who not in _people(seed):
        raise HTTPException(400, "Pick a name first")
    text = body.text.strip()
    if not text or len(text) > 2000:
        raise HTTPException(400, "Note must be 1-2000 characters")
    with _db() as con:
        con.execute(
            "INSERT INTO cl_notes (list_id, item_id, who, text, at) VALUES (?,?,?,?,?)",
            (list_id, body.item_id, body.who, text, time.time()),
        )
        visit_notes.remember(con, list_id, seed)
    return {"ok": True}


# --- after-visit summary ------------------------------------------------------
# Meghann (2026-12-08): after the appointment she reviews what everyone ticked
# and wrote, then attaches it to the appointment task. The page shows the
# summary on top. Since 2027-01-01 the notes go into the task's description by
# themselves (visit_notes.py); POST summary does that right away.

def _fmt_at(ts):
    return time.strftime("%b %-d %-I:%M %p", time.localtime(ts))


def summary_text(list_id: str) -> str:
    data = get_checklist(list_id)
    seed, checks, notes = data["list"], data["checks"], data["notes"]
    by_item = {}
    for n in notes:
        by_item.setdefault(n["item_id"], []).append(n)
    out = [f"VISIT SUMMARY: {seed.get('title') or list_id}"]
    general = by_item.get(GENERAL) or []
    if general:
        out += ["", (seed.get("general_label") or "General notes").upper()]
        out += [f"- {n['text']} ({n['who']})" for n in general]
    skipped = []
    for g in seed.get("groups") or []:
        rows = []
        for it in g["items"]:
            c, ns = checks.get(it["id"]), by_item.get(it["id"]) or []
            if not c and not ns:
                skipped.append(it["title"])
                continue
            rows.append(("[x] " if c else "[ ] ") + it["title"] + (f" ({c['who']})" if c else ""))
            rows += [f"    - {n['text']} ({n['who']})" for n in ns]
        if rows:
            out += ["", (g.get("name") or "Checklist").upper()] + rows
    if skipped:
        out += ["", "NOT COVERED"] + [f"[ ] {t}" for t in skipped]
    out += ["", f"From the Keystone Barn site, {time.strftime('%b %-d, %Y')}"]
    return "\n".join(out)


class PostIn(BaseModel):
    who: str


@router.get("/api/checklists/{list_id}/summary")
def get_summary(list_id: str):
    return {"text": summary_text(list_id)}


@router.post("/api/checklists/{list_id}/summary")
def post_summary(list_id: str, body: PostIn):
    seed = _seed(list_id)
    task_id = seed.get("task_id")
    if not task_id:
        raise HTTPException(400, "This visit isn't tied to a ClickUp task; use Copy instead.")
    if body.who not in _people(seed):
        raise HTTPException(400, "Pick a name first")
    try:
        if list_id.startswith("appt-"):      # its description, never a second copy in a comment
            visit_notes.sync(list_id, now=True)
            return {"ok": True}
        appointments_live.post_comment(task_id, summary_text(list_id))
    except Exception as exc:
        raise HTTPException(502, f"ClickUp didn't take it: {exc}")
    with _db() as con:
        con.execute("INSERT INTO cl_posts (list_id, task_id, who, at) VALUES (?,?,?,?)",
                    (list_id, task_id, body.who, time.time()))
    return {"ok": True}


@router.get("/api/appt-media/{task_id}/{att_id}")
def appt_media(task_id: str, att_id: str, request: Request):
    """Stream one photo/video from a Health Log task (Range-aware, for iPhone video)."""
    if not task_id.isalnum():
        raise HTTPException(404)
    try:
        url, mime = appointments_live.attachment_url(task_id, att_id)
    except Exception:
        url, mime = None, None
    if not url:
        raise HTTPException(404, "No such photo or video")
    return stream_media(url, mime, request)


def stream_media(url, mime, request):
    """Pass a ClickUp file through, a piece at a time, honoring Range."""
    import requests
    headers = {}
    if request.headers.get("range"):
        headers["Range"] = request.headers["range"]
    up = requests.get(url, headers=headers, stream=True, timeout=60)
    if up.status_code >= 400:
        up.close()
        raise HTTPException(502, "ClickUp wouldn't send it")
    out = {"Accept-Ranges": "bytes", "Cache-Control": "private, max-age=3600"}
    for h in ("Content-Length", "Content-Range"):
        if up.headers.get(h):
            out[h] = up.headers[h]
    ctype = mime or up.headers.get("Content-Type") or "application/octet-stream"
    return StreamingResponse(up.iter_content(256 * 1024), status_code=up.status_code,
                             media_type=ctype, headers=out)
