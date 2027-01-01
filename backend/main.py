"""
Horse Locations backend — no account needed for anyone, staff or family.
This exists specifically because Claude's artifact storage requires a signed-in
paid account to WRITE (though not to view), which barn staff won't have.
A tiny SQLite-backed API sidesteps that entirely: anyone with the link can
read and write, full stop.
"""
import sqlite3
import json
import mimetypes
import os
import logging
import threading
import time
from datetime import datetime, timezone
from fastapi import FastAPI, Header, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from typing import Optional

import clickup_live
import feed_live
import experiments_live
import board_live
import horses_live
import protocols_live
import tack_live
import equipment_live
import pets_live
import training_log
import board_log
import contacts_live
import care_live
import tasks_live
import approvals
import appointments_live
import vet_live
import visit_notes
import medical_live
import history_live
from checklist import router as checklist_router
from today_list import router as today_router
from horse_week import router as horse_week_router
from checklist import json_vet_visits as checklist_json_vet_visits

app = FastAPI(title="Horse Locations")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])


@app.middleware("http")
async def _cache_headers(request, call_next):
    """Make phones pick up each deploy. The page itself (and the API) must be
    re-checked every visit; without a header, Safari and home-screen shortcuts
    keep showing an old build for days. Built files under /assets/ carry a
    content hash in their names, so those can be cached for good."""
    response = await call_next(request)
    if request.url.path.startswith("/assets/"):
        response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
    elif "cache-control" not in response.headers:
        response.headers["Cache-Control"] = "no-cache"
    return response


STAGGER_SECONDS = int(os.environ.get("LIVE_START_STAGGER_SECONDS", "8"))


@app.on_event("startup")
def _start_clickup_feed():
    """Start each ClickUp refresher a few seconds apart, so their first big
    fetches don't all sit in memory at the same moment after a deploy."""
    starters = [clickup_live.start, feed_live.start, board_live.start, tasks_live.start,
                horses_live.start, care_live.start, vet_live.start, appointments_live.start,
                tack_live.start, protocols_live.start, contacts_live.start,
                experiments_live.start, medical_live.start, history_live.start,
                equipment_live.start, training_log.start, visit_notes.start, pets_live.start, board_log.start]

    def run():
        for i, start in enumerate(starters):
            if i:
                time.sleep(STAGGER_SECONDS)
            try:
                start()
            except Exception as exc:
                logging.getLogger(__name__).warning("start %s failed: %s", start.__module__, exc)

    threading.Thread(target=run, name="live-starters", daemon=True).start()

DB_PATH = os.path.join(os.path.dirname(__file__), "data", "zones.db")

DEFAULT_ZONES = [
    {"id": "pad-se", "cat": "Paddocks", "name": "SE (Tree) Paddock", "occ": ["Hugo", "Tammy", "Linka"], "x": 68, "y": 70},
    {"id": "pad-sw", "cat": "Paddocks", "name": "SW Paddock", "occ": ["Stendahl", "Ulyssa"], "x": 38, "y": 70},
    {"id": "pad-ne", "cat": "Paddocks", "name": "NE Paddock", "occ": ["Dahlia", "Mickey", "Avelin"], "x": 68, "y": 45},
    {"id": "pad-nw", "cat": "Paddocks", "name": "NW Paddock", "occ": ["Qu"], "x": 38, "y": 45},
    {"id": "trk-1", "cat": "Tracks", "name": "Track 1", "occ": [], "x": 53, "y": 58},
    {"id": "trk-2", "cat": "Tracks", "name": "Track 2", "occ": [], "x": 78, "y": 33},
    {"id": "trk-3", "cat": "Tracks", "name": "Track 3 (Pond Loop)", "occ": [], "x": 25, "y": 22},
    {"id": "pas-obstacle", "cat": "Outdoor Pastures", "name": "Obstacle Course Pasture", "occ": [], "x": 85, "y": 52},
    {"id": "pas-poop", "cat": "Outdoor Pastures", "name": "Poop Loop Pasture", "occ": [], "x": 60, "y": 30},
    {"id": "pas-pond", "cat": "Outdoor Pastures", "name": "Pond Pasture", "occ": [], "x": 15, "y": 12},
    {"id": "arena", "cat": "Arena & Round Pen", "name": "Outdoor Arena", "occ": [], "x": 53, "y": 82},
    {"id": "roundpen", "cat": "Arena & Round Pen", "name": "Round Pen", "occ": [], "x": 78, "y": 82},
    {"id": "stall-sw", "cat": "Stalls", "name": "SW Stall", "occ": [], "x": 30, "y": 92},
    {"id": "stall-se", "cat": "Stalls", "name": "SE Stall", "occ": [], "x": 45, "y": 92},
    {"id": "stall-ne", "cat": "Stalls", "name": "NE Stall", "occ": [], "x": 60, "y": 92},
    {"id": "stall-nw", "cat": "Stalls", "name": "NW Stall", "occ": [], "x": 75, "y": 92},
    {"id": "porch-1", "cat": "Porches", "name": "Porch 1", "occ": [], "x": 38, "y": 97},
    {"id": "porch-2", "cat": "Porches", "name": "Porch 2", "occ": [], "x": 68, "y": 97},
]

HORSES = ["Mickey", "Avelin", "Dahlia", "Qu", "Stendahl", "Ulyssa", "Linka", "Tammy", "Hugo"]

# products_data.json / symptoms_data.json are no longer read here: products and
# the symptom index are served live from ClickUp (clickup_live.py), and the
# frontend carries its own copy as the offline fallback. The JSON files stay in
# the repo as the last migration snapshot.


@app.get("/api/products")
def get_products():
    """Live from the ClickUp Products list.

    Returns live=False (and an empty list) when there's no token or ClickUp
    can't be reached; the frontend then falls back to its bundled data, so the
    site degrades to "what it showed yesterday" rather than to a blank page.
    """
    return clickup_live.products_payload()


@app.get("/api/symptoms")
def get_symptoms():
    """Symptom -> products, derived from each product's Indicated For labels.

    The curated blurbs, vet red flags and treatment ladders live in the
    frontend on purpose: they're barn knowledge, not a data table, and nothing
    in ClickUp holds them.
    """
    return clickup_live.symptom_index()


@app.get("/api/product-image/{task_id}")
def get_product_image(task_id: str):
    """Serve a ClickUp product photo from the local cache.

    Never hotlinks ClickUp: attachment URLs are short-lived and can be moved
    behind workspace auth, which would silently break every photo on the site.
    """
    if not task_id.isalnum():
        raise HTTPException(status_code=400, detail="bad id")
    path = clickup_live.cached_image_path(task_id)
    if not path:
        raise HTTPException(status_code=404, detail="no cached image")
    media_type = mimetypes.guess_type(path)[0] or "image/jpeg"
    return FileResponse(path, media_type=media_type, headers={"Cache-Control": "public, max-age=86400"})


@app.get("/api/live-report")
def get_live_report():
    """Data-quality view of the live feed: duplicates, blanks, missing photos."""
    return clickup_live.report()


@app.get("/api/feeding")
def get_feeding():
    """Live AM/PM feed line items per horse, from the Horse Health Log.

    Scoped to 🌾Feed entries only — medication courses and tapers have no
    equivalent structure in ClickUp and stay hand-maintained in the frontend
    bundle. Returns live=False (and an empty by_horse) when there's no token
    or ClickUp can't be reached; the frontend then falls back to its bundled
    AM/PM amounts.
    """
    return feed_live.feed_payload()


@app.get("/api/experiment-image/{fname}")
def get_experiment_image(fname: str):
    """An experiment's exercise diagram, from the local cache (never hotlinked)."""
    path = experiments_live.image_path(fname)
    if not path:
        raise HTTPException(status_code=404, detail="no cached image")
    media_type = mimetypes.guess_type(path)[0] or "image/png"
    return FileResponse(path, media_type=media_type, headers={"Cache-Control": "public, max-age=86400"})


@app.get("/api/experiments")
def get_experiments():
    """Live active-program shell from the Experiments list.

    Scoped to which programs are active, which horses are in each, and
    their hypothesis/dates — Hypothesis, Target Symptom, Animal and the
    task's own start/due dates map cleanly onto structured fields. The
    day-by-day exercise grid has no equivalent structure in ClickUp (it's
    a GPW-generated PDF attachment) and stays hand-transcribed in the
    frontend bundle, matched to a live program by its Target Symptom text.
    """
    return experiments_live.experiments_payload()


def get_db():
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    conn = get_db()
    conn.execute("""
        CREATE TABLE IF NOT EXISTS zones (
            id TEXT PRIMARY KEY,
            cat TEXT NOT NULL,
            name TEXT NOT NULL,
            occ TEXT NOT NULL,
            x REAL NOT NULL,
            y REAL NOT NULL
        )
    """)
    conn.execute("CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT)")
    # Barn Board team notes. Removing a note sets deleted_at rather than
    # dropping the row, so an accidental tap can be recovered by hand.
    conn.execute("""
        CREATE TABLE IF NOT EXISTS board_notes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            text TEXT NOT NULL,
            author TEXT,
            horse TEXT,
            created TEXT NOT NULL,
            deleted_at TEXT
        )
    """)
    count = conn.execute("SELECT COUNT(*) c FROM zones").fetchone()["c"]
    if count == 0:
        for z in DEFAULT_ZONES:
            conn.execute(
                "INSERT INTO zones (id, cat, name, occ, x, y) VALUES (?, ?, ?, ?, ?, ?)",
                (z["id"], z["cat"], z["name"], json.dumps(z["occ"]), z["x"], z["y"]),
            )
        conn.commit()
    conn.close()


init_db()


def zone_row_to_dict(row):
    return {"id": row["id"], "cat": row["cat"], "name": row["name"], "occ": json.loads(row["occ"]), "x": row["x"], "y": row["y"]}


def touch_updated():
    conn = get_db()
    conn.execute(
        "INSERT INTO meta (key, value) VALUES ('last_updated', ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
        (datetime.now(timezone.utc).isoformat(),),
    )
    conn.commit()
    conn.close()


class LocationsBody(BaseModel):
    assignments: dict


@app.get("/api/locations")
def get_locations():
    """Shared horse -> location map for the React app's Paddocks board.

    Stored as a single JSON blob in the meta table so it does not depend
    on the (separately modelled) zones schema below. Returns assignments
    as None until the first write.
    """
    conn = get_db()
    row = conn.execute("SELECT value FROM meta WHERE key='horse_locations'").fetchone()
    updated = conn.execute("SELECT value FROM meta WHERE key='horse_locations_updated'").fetchone()
    conn.close()
    return {
        "assignments": json.loads(row["value"]) if row else None,
        "updated": updated["value"] if updated else None,
    }


@app.put("/api/locations")
def put_locations(body: LocationsBody):
    now = datetime.now(timezone.utc).isoformat()
    conn = get_db()
    conn.execute(
        "INSERT INTO meta (key, value) VALUES ('horse_locations', ?) "
        "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
        (json.dumps(body.assignments),),
    )
    conn.execute(
        "INSERT INTO meta (key, value) VALUES ('horse_locations_updated', ?) "
        "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
        (now,),
    )
    conn.commit()
    conn.close()
    return {"ok": True, "updated": now}


@app.get("/api/zones")
def get_zones():
    conn = get_db()
    rows = conn.execute("SELECT * FROM zones").fetchall()
    updated = conn.execute("SELECT value FROM meta WHERE key='last_updated'").fetchone()
    conn.close()
    return {
        "zones": [zone_row_to_dict(r) for r in rows],
        "horses": HORSES,
        "last_updated": updated["value"] if updated else None,
    }


class MoveBody(BaseModel):
    horse: str
    to_zone: str


@app.post("/api/zones/move")
def move_horse(body: MoveBody):
    if body.horse not in HORSES:
        raise HTTPException(400, "Unknown horse")
    conn = get_db()
    rows = conn.execute("SELECT * FROM zones").fetchall()
    target_exists = any(r["id"] == body.to_zone for r in rows)
    if not target_exists:
        conn.close()
        raise HTTPException(404, "Unknown zone")
    for r in rows:
        occ = json.loads(r["occ"])
        if body.horse in occ:
            occ.remove(body.horse)
            conn.execute("UPDATE zones SET occ=? WHERE id=?", (json.dumps(occ), r["id"]))
    # re-fetch target fresh and add (fresh read avoids acting on stale occ if it was also the source)
    target = conn.execute("SELECT * FROM zones WHERE id=?", (body.to_zone,)).fetchone()
    t_occ = json.loads(target["occ"])
    if body.horse not in t_occ:
        t_occ.append(body.horse)
    conn.execute("UPDATE zones SET occ=? WHERE id=?", (json.dumps(t_occ), body.to_zone))
    conn.commit()
    conn.close()
    touch_updated()
    return {"ok": True}


class RemoveBody(BaseModel):
    horse: str
    zone_id: str


@app.post("/api/zones/remove")
def remove_horse(body: RemoveBody):
    conn = get_db()
    row = conn.execute("SELECT * FROM zones WHERE id=?", (body.zone_id,)).fetchone()
    if not row:
        conn.close()
        raise HTTPException(404, "Unknown zone")
    occ = json.loads(row["occ"])
    if body.horse in occ:
        occ.remove(body.horse)
    conn.execute("UPDATE zones SET occ=? WHERE id=?", (json.dumps(occ), body.zone_id))
    conn.commit()
    conn.close()
    touch_updated()
    return {"ok": True}


class RenameBody(BaseModel):
    name: str


@app.patch("/api/zones/{zone_id}/rename")
def rename_zone(zone_id: str, body: RenameBody):
    conn = get_db()
    row = conn.execute("SELECT * FROM zones WHERE id=?", (zone_id,)).fetchone()
    if not row:
        conn.close()
        raise HTTPException(404, "Unknown zone")
    conn.execute("UPDATE zones SET name=? WHERE id=?", (body.name.strip() or row["name"], zone_id))
    conn.commit()
    conn.close()
    touch_updated()
    return {"ok": True}


class PositionBody(BaseModel):
    x: float
    y: float


@app.patch("/api/zones/{zone_id}/position")
def reposition_zone(zone_id: str, body: PositionBody):
    conn = get_db()
    row = conn.execute("SELECT * FROM zones WHERE id=?", (zone_id,)).fetchone()
    if not row:
        conn.close()
        raise HTTPException(404, "Unknown zone")
    x = max(2, min(98, body.x))
    y = max(2, min(98, body.y))
    conn.execute("UPDATE zones SET x=?, y=? WHERE id=?", (x, y, zone_id))
    conn.commit()
    conn.close()
    touch_updated()
    return {"ok": True}


# ---------------------------------------------------------------- barn board
@app.get("/api/board")
def get_board():
    """Coming Up + Watch List, live from the ClickUp Horse Health Log."""
    return board_live.board_payload()


@app.get("/api/protocols")
def get_protocols():
    """Symptom protocols from the ClickUp 🚨 Protocols list, keyed by symptom group."""
    return protocols_live.protocols_payload()


@app.get("/api/protocol-image/{task_id}")
def get_protocol_image(task_id: str):
    """A protocol task's attached infographic, from the local cache (never hotlinked)."""
    if not task_id.isalnum():
        raise HTTPException(status_code=400, detail="bad id")
    path = protocols_live.image_path(task_id)
    if not path:
        raise HTTPException(status_code=404, detail="no cached image")
    media_type = mimetypes.guess_type(path)[0] or "image/jpeg"
    return FileResponse(path, media_type=media_type, headers={"Cache-Control": "public, max-age=86400"})


@app.get("/api/history")
def get_history():
    """Barn History: Barn Feed posts plus Health and Training Log entries, newest first."""
    d = history_live.history_payload()
    note_files.decorate(d["posts"])
    return d


@app.get("/api/history-photo/{name}")
def get_history_photo(name: str):
    """A Barn Feed photo from the local cache (never hotlinked)."""
    path = history_live.photo_path(name)
    if not path:
        raise HTTPException(status_code=404, detail="no cached photo")
    media_type = mimetypes.guess_type(path)[0] or "image/jpeg"
    return FileResponse(path, media_type=media_type, headers={"Cache-Control": "public, max-age=604800"})


@app.get("/api/equipment")
def get_equipment():
    """Staff guides for the machines, from "# Staff Guide" in 🚜 Tack & Equipment."""
    return equipment_live.equipment_payload()


@app.get("/api/pets")
def get_pets():
    """Dog and cat med charts, from "# Med Chart" in their ClickUp records."""
    return pets_live.pets_payload()


@app.get("/api/tack")
def get_tack():
    """Per-horse bit/collar/boots and ranked saddle options from the 🧢 Tack Board list."""
    return tack_live.tack_payload()


@app.get("/api/contacts")
def get_contacts():
    """Who to Call, from the ClickUp "Animal Service Providers" doc page."""
    return contacts_live.contacts_payload()


@app.get("/api/vet")
def get_vet():
    """Current vet-visit agenda from the newest "vet" doc in the Health Log."""
    payload = vet_live.vet_payload()
    # every visit the Visits tab can open, newest first: Brain's vet docs plus
    # JSON visits in backend/checklists/ marked "vet": true
    visits = payload.get("visits", []) + checklist_json_vet_visits()
    # plus one page per 🏥Appointment task (appointments_live.py), unless a
    # doc/JSON visit above already covers that appointment
    covered = {v.get("task_id") for v in visits if v.get("task_id")}
    visits += [v for v in appointments_live.visits() if v["task_id"] not in covered]
    payload["visits"] = sorted(visits, key=lambda v: v.get("date") or "", reverse=True)
    return payload


@app.get("/api/medical")
def get_medical():
    """Major medical history per horse (surgery, imaging, injections, major treatments)."""
    return medical_live.medical_payload()


@app.get("/api/care")
def get_care():
    """Care tracker records: { live, records: { Horse: { category: [ {id, name, url, date, open, product} ] } } }."""
    return care_live.care_payload()


@app.get("/api/horses")
def get_horses():
    """Per-horse profile, weight history and latest endocrine labs from the Health Log."""
    return horses_live.horses_payload()


@app.get("/api/tasks")
def get_tasks():
    """Barn task list by horse and day (Health Log, pole work, Training Log), with
    staff actions still awaiting Meghann's approval shown on top."""
    return approvals.overlay(tasks_live.tasks_payload())


class CheckBody(BaseModel):
    key: str
    done: bool
    by: Optional[str] = None
    note: Optional[str] = None


@app.post("/api/tasks/check")
def check_task(body: CheckBody):
    """Tick/untick a task. Queued for approval; ClickUp changes only when approved."""
    try:
        return approvals.submit_check(body.key, body.done, body.by, body.note)
    except LookupError:
        raise HTTPException(404, "That task is no longer on the list. Refresh the page.")


class SessionBody(BaseModel):
    horse: str
    activity: str
    date: Optional[str] = None
    minutes: Optional[int] = None
    note: Optional[str] = None
    by: Optional[str] = None


@app.post("/api/training/log")
def log_training(body: SessionBody):
    """Log a ride/drive/lunge/groundwork session. Queued for approval, then goes to the 🏇 Training Log."""
    try:
        return approvals.submit_session(body.horse, body.activity, body.date, body.minutes, body.note, body.by)
    except (LookupError, ValueError) as exc:
        raise HTTPException(400, str(exc))


def _require_pin(pin):
    if not approvals.PIN:
        raise HTTPException(503, "Approvals aren't switched on: set APPROVER_PIN on Render.")
    if not approvals.pin_ok(pin):
        raise HTTPException(403, "Wrong PIN.")


@app.get("/api/approvals")
def get_approvals(x_approver_pin: Optional[str] = Header(None)):
    _require_pin(x_approver_pin)
    return {"pending": approvals.list_pending()}


@app.post("/api/approvals/{pid}/approve")
def approve_action(pid: int, x_approver_pin: Optional[str] = Header(None)):
    _require_pin(x_approver_pin)
    try:
        approvals.approve(pid)
    except LookupError as exc:
        raise HTTPException(404, str(exc))
    except PermissionError as exc:
        raise HTTPException(409, str(exc))
    except Exception as exc:
        raise HTTPException(502, f"Couldn't save to ClickUp: {exc}")
    return {"ok": True}


@app.post("/api/approvals/{pid}/reject")
def reject_action(pid: int, x_approver_pin: Optional[str] = Header(None)):
    _require_pin(x_approver_pin)
    approvals.reject(pid)
    return {"ok": True}


class NoteBody(BaseModel):
    text: str
    author: Optional[str] = None
    horse: Optional[str] = None


def note_row_to_dict(row):
    return {"id": row["id"], "text": row["text"], "author": row["author"], "horse": row["horse"], "created": row["created"]}


@app.get("/api/board/notes")
def get_notes():
    conn = get_db()
    rows = conn.execute("SELECT * FROM board_notes WHERE deleted_at IS NULL ORDER BY id DESC LIMIT 50").fetchall()
    conn.close()
    return {"notes": [note_row_to_dict(r) for r in rows]}


@app.post("/api/board/notes")
def add_note(body: NoteBody):
    text = body.text.strip()[:500]
    if not text:
        raise HTTPException(400, "Empty note")
    author = (body.author or "").strip()[:40] or None
    horse = body.horse if body.horse in HORSES else None
    now = datetime.now(timezone.utc).isoformat()
    conn = get_db()
    cur = conn.execute(
        "INSERT INTO board_notes (text, author, horse, created) VALUES (?, ?, ?, ?)",
        (text, author, horse, now),
    )
    row = conn.execute("SELECT * FROM board_notes WHERE id=?", (cur.lastrowid,)).fetchone()
    conn.commit()
    conn.close()
    return note_row_to_dict(row)


@app.delete("/api/board/notes/{note_id}")
def remove_note(note_id: int):
    conn = get_db()
    conn.execute(
        "UPDATE board_notes SET deleted_at=? WHERE id=? AND deleted_at IS NULL",
        (datetime.now(timezone.utc).isoformat(), note_id),
    )
    conn.commit()
    conn.close()
    return {"ok": True}


# Shared checklists (/checklist/<id>); must be registered before the "/" mount.
app.include_router(checklist_router)
app.include_router(today_router)
app.include_router(horse_week_router)
from tag_list import router as tag_router
from barn_notes import router as barn_notes_router
app.include_router(barn_notes_router)
from visit_filing import router as visit_filing_router
app.include_router(visit_filing_router)
from history_review import router as history_review_router
app.include_router(history_review_router)
import note_files
app.include_router(note_files.router)
from work_chart import router as work_router
app.include_router(work_router)
from history_edit import router as history_edit_router
app.include_router(history_edit_router)
app.include_router(tag_router)

FRONTEND_DIST = os.path.join(os.path.dirname(__file__), "static")
if os.path.isdir(FRONTEND_DIST):
    app.mount("/", StaticFiles(directory=FRONTEND_DIST, html=True), name="static")
