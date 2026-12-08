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

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel

import vet_live

router = APIRouter()

BASE = Path(__file__).parent
SEED_DIR = BASE / "checklists"
PAGE = BASE / "static" / "checklist.html"
# Point this at the same persistent folder the existing SQLite DB uses.
# Same persistent folder as zones.db (Render disk mounted at /app/data).
DB_PATH = os.environ.get("CHECKLIST_DB", str(BASE / "data" / "checklists.db"))

PEOPLE = ["Meghann", "Dr. Jon", "Sydney"]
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
    return con


def _seed(list_id: str) -> dict:
    if not list_id.replace("-", "").replace("_", "").isalnum():
        raise HTTPException(404, "No such checklist")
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
    """JSON checklists marked "vet": true show on the Vet tab as visits."""
    out = []
    for path in sorted(SEED_DIR.glob("*.json")):
        try:
            seed = json.loads(path.read_text())
        except ValueError:
            continue
        if seed.get("vet"):
            out.append({"list_id": path.stem, "title": seed.get("title") or path.stem,
                        "date": seed.get("date")})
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
    return {"list": seed, "people": _people(seed), "checks": checks, "notes": notes}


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
    return {"ok": True}
