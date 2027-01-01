"""
"Needs your OK" on the History tab (Meghann, 2027-01-01), instead of drafts on her Daily brief.

The barn-feed-filer task reads the group texts and ride notes and suggests where each piece
goes. Every text is one card; every piece of it is one line on that card. Nothing reaches the
Health Log until she taps OK here, with her PIN.

POST /api/history/review               the filer: a card and its pieces (safe to send again)
GET  /api/history/review/answers       the filer: what she said since (no PIN: nothing here files anything)
POST /api/history/review/{id}/done     the filer, after writing a "job" she OK'd or using an answer that needs no new card
GET  /api/history/review/count         how many wait, for the button
GET  /api/history/review               the cards, and where each piece could go (PIN)
POST /api/history/review/{id}          her answer for one piece (PIN)

kind  add   a dated follow-up at the end of a record's description, never a comment
      new   a new Observation, in progress
      todo  a task in Action Items
      job   something the site can't write itself (a feed or treatment record, the Squawk
            Sheet): her OK is kept, and the filer writes it on its next run
      ask   only a question for her
state waiting, filed, skipped (stays on History only), told (she said what's wrong; the
      filer redoes it and it waits again), approved (a job, not written yet)

"Later" isn't a state: the piece just keeps waiting.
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
import barn_notes
import visit_filing as V
from barn_notes import F_ANIMAL, F_NOTE_TYPE, HEALTH_LIST, OBSERVATION, _animals, _field, _nice, _title
from clickup_live import BASE, HTTP_TIMEOUT, TOKEN, _session
from today_list import BARN_TZ

log = logging.getLogger("history-review")
router = APIRouter()
DB_PATH = os.environ.get("HISTORY_REVIEW_DB", os.path.join(os.path.dirname(__file__), "data", "history_review.db"))
TRAINING_LIST = "901717915141"
KINDS = ("add", "new", "todo", "job", "ask")
OPEN = ("waiting", "told")
MAX_OPEN = 200              # a runaway sender can't fill the list
ANSWER_DAYS = 21            # how long the filer can still read an answer
SOURCE = re.compile(r"^source: (?:fjord|text|history note|board note|session note) [\w ,.\-]{1,400}$")
_lock = threading.Lock()


def _db():
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row
    con.execute("""CREATE TABLE IF NOT EXISTS cards (
        id INTEGER PRIMARY KEY AUTOINCREMENT, key TEXT UNIQUE, who TEXT, day TEXT, said TEXT, via TEXT, post_id TEXT, created TEXT)""")
    con.execute("""CREATE TABLE IF NOT EXISTS pieces (
        id INTEGER PRIMARY KEY AUTOINCREMENT, card_id INTEGER, ref TEXT, v INTEGER DEFAULT 1, body TEXT,
        state TEXT DEFAULT 'waiting', trying INTEGER DEFAULT 0, words TEXT, result TEXT, task_id TEXT, at TEXT, UNIQUE (card_id, ref))""")
    return con


def _now():
    return datetime.now(BARN_TZ).isoformat(timespec="seconds")


def _pin(pin):
    if not approvals.pin_ok(pin):
        raise HTTPException(401, "Wrong PIN")


# ------------------------------------------------------------------ the filer's side
class Piece(BaseModel):
    ref: str                            # the filer's own name for it: stays the same between runs
    what: str                           # a few words: "Mad and running at the trot"
    kind: str
    horse: Optional[str] = None
    text: str = ""                      # exactly what would be written
    title: Optional[str] = None         # new, todo, job: the name, without the horse
    task_id: Optional[str] = None       # add: which record
    task_name: Optional[str] = None
    where: Optional[str] = None         # job: the list, in words
    due: Optional[str] = None
    links: List[str] = []               # new: related records
    redo: bool = False                  # the answer to what she said


class Card(BaseModel):
    key: str
    who: str
    day: str
    said: str                           # the message itself
    via: str = "group text"
    source: str                         # "source: fjord 351244"
    post_id: Optional[str] = None       # its History post, for the photos
    pieces: List[Piece]


@router.post("/api/history/review")
def suggest(c: Card):
    V._iso(c.day)
    if not c.key.strip() or not c.pieces or len(c.pieces) > 20 or len(c.said) > 8000 or not SOURCE.match(c.source.strip()):
        raise HTTPException(400, "A card needs a key, the message, a source line and at least one piece")
    for p in c.pieces:
        if p.kind not in KINDS or not p.what.strip() or len(p.text) > 8000 or (p.horse and p.horse not in _animals()):
            raise HTTPException(400, f"{p.ref}: check the kind, the horse and the wording")
        if (p.kind != "ask" and not p.text.strip()) or (p.kind == "add" and not (p.task_id and p.horse)) \
                or (p.kind == "new" and not p.horse) or (p.kind == "job" and not p.where):
            raise HTTPException(400, f"{p.ref}: something is missing")
        if p.due:
            V._iso(p.due)
    out = {}
    with _lock:
        con = _db()
        try:
            n = con.execute("SELECT COUNT(*) FROM pieces WHERE state IN ('waiting','told')").fetchone()[0]
            con.execute("INSERT OR IGNORE INTO cards (key, created) VALUES (?,?)", (c.key, _now()))
            cid = con.execute("SELECT id FROM cards WHERE key=?", (c.key,)).fetchone()["id"]
            con.execute("UPDATE cards SET who=?, day=?, said=?, via=?, post_id=? WHERE id=?", (c.who[:40], c.day, c.said, c.via[:60], c.post_id, cid))
            for p in c.pieces:
                body = json.dumps({**p.model_dump(exclude={"redo"}), "source": c.source.strip()}, sort_keys=True, ensure_ascii=False)
                row = con.execute("SELECT * FROM pieces WHERE card_id=? AND ref=?", (cid, p.ref)).fetchone()
                if not row:
                    n += 1
                    if n > MAX_OPEN:
                        raise HTTPException(429, "Too many are waiting already")
                    con.execute("INSERT INTO pieces (card_id, ref, body, at) VALUES (?,?,?,?)", (cid, p.ref, body, _now()))
                    out[p.ref] = "waiting"
                elif (row["state"] == "waiting" and row["body"] != body and not row["trying"]) or (row["state"] == "told" and p.redo):
                    con.execute("UPDATE pieces SET body=?, v=v+1, state='waiting', trying=0, at=? WHERE id=?", (body, _now(), row["id"]))
                    out[p.ref] = "waiting"
                else:                       # she already answered this one: it isn't touched
                    out[p.ref] = row["state"]
            con.commit()
        finally:
            con.close()
    return {"ok": True, "pieces": out}


@router.get("/api/history/review/answers")
def answers():
    con = _db()
    since = (datetime.now(BARN_TZ) - timedelta(days=ANSWER_DAYS)).isoformat(timespec="seconds")
    rows = con.execute("""SELECT p.*, c.key, c.post_id FROM pieces p JOIN cards c ON c.id=p.card_id
                          WHERE p.state IN ('told','approved') OR (p.state IN ('filed','skipped') AND p.at>?) ORDER BY p.at""", (since,)).fetchall()
    con.close()
    return {"answers": [{"id": r["id"], "key": r["key"], "ref": r["ref"], "state": r["state"], "words": r["words"], "result": r["result"],
                         "task_id": r["task_id"], "at": r["at"], "post_id": r["post_id"],
                         **({"piece": json.loads(r["body"])} if r["state"] in ("told", "approved") else {})} for r in rows]}


class Done(BaseModel):
    task_id: Optional[str] = None
    result: str = "Done"                # what came of it, in a few words


@router.post("/api/history/review/{pid}/done")
def job_done(pid: int, b: Done):
    con = _db()
    n = con.execute("UPDATE pieces SET state='filed', task_id=?, result=?, at=? WHERE id=? AND state IN ('approved','told')", ((b.task_id or "")[:40] or None, b.result[:200], _now(), pid)).rowcount
    con.commit()
    con.close()
    if not n:
        raise HTTPException(404, "Nothing OK'd or answered with that number")
    return {"ok": True}


# ------------------------------------------------------------------ her side
@router.get("/api/history/review/count")
def count():
    con = _db()
    n = con.execute("SELECT COUNT(DISTINCT card_id) FROM pieces WHERE state='waiting'").fetchone()[0]
    con.close()
    return {"count": n}


def _rides(horse, day):
    """That horse's sessions that day, from what History already holds."""
    import history_live
    near = lambda ms: datetime.fromtimestamp(ms / 1000, BARN_TZ).date().isoformat() == day
    return [{"id": p["id"], "name": p["title"]} for p in history_live.HISTORY.snapshot()["posts"]
            if p["source"] == "training" and p.get("horse") == horse and near(p["when"])]


@router.get("/api/history/review")
def cards(x_pin: Optional[str] = Header(None)):
    _pin(x_pin)
    con = _db()
    rows = con.execute("""SELECT p.*, c.who, c.day, c.said, c.via, c.post_id FROM pieces p JOIN cards c ON c.id=p.card_id
                          WHERE c.id IN (SELECT card_id FROM pieces WHERE state IN ('waiting','told')) ORDER BY c.day DESC, c.id DESC, p.id""").fetchall()
    con.close()
    out = {}
    for r in rows:
        card = out.setdefault(r["card_id"], {"id": r["card_id"], "who": r["who"], "day": r["day"], "said": r["said"], "via": r["via"], "post_id": r["post_id"], "pieces": []})
        b = json.loads(r["body"])
        piece = {k: b.get(k) for k in ("what", "kind", "horse", "text", "title", "task_id", "task_name", "where", "due")}
        card["pieces"].append({**piece, "id": r["id"], "v": r["v"], "state": r["state"], "words": r["words"], "result": r["result"],
                               "rides": _rides(b["horse"], r["day"]) if b.get("horse") else []})
    records, error = {}, None
    if out and TOKEN:
        try:
            records = V._records(V._open_tasks(_session()))
        except Exception as exc:
            log.warning("open records not read: %s", exc)
            error = "ClickUp didn't answer, so only my first suggestion shows for each one."
    return {"cards": list(out.values()), "records": records, "error": error}


class Answer(BaseModel):
    v: int                              # the version she was looking at
    do: str                             # file, skip, tell, back (undo a skip or a tell)
    kind: Optional[str] = None
    task_id: Optional[str] = None
    text: Optional[str] = None
    words: Optional[str] = None


def _from(card, day):
    return f"From the {card['via']}, {_nice(day)}, {day[:4]}"


def _same(text):
    return re.sub(r"[\W_]+", "", text or "").lower()


def _add(session, b, card, task_id, text):
    t = barn_notes._get(session, task_id)
    lst, horse = str((t.get("list") or {}).get("id")), _field(t, F_ANIMAL)
    suggested = task_id == b.get("task_id")
    if lst not in (HEALTH_LIST, TRAINING_LIST) or (horse != _animals()[b["horse"]] and not (suggested and not horse)):
        raise HTTPException(400, f"That isn't one of {b['horse']}'s records. Pick another.")
    if _field(t, F_NOTE_TYPE) in (OBSERVATION, V.TREATMENT) and (t.get("status") or {}).get("type") in ("closed", "done"):
        raise HTTPException(409, "That record is closed now. Pick another, or make it a new one.")
    old = (t.get("markdown_description") or t.get("description") or "").rstrip()
    if not (b["source"] in old and _same(text) in _same(old)):      # not when a second try finds the first one got there
        new = f"**{_nice(card['day'])} follow-up ({card['who']}, {card['via']}):** {text}\n\n{_from(card, card['day'])}\n\n{b['source']}"
        session.put(f"{BASE}/task/{t['id']}", json={"markdown_content": f"{old}\n\n{new}".strip()}, timeout=HTTP_TIMEOUT).raise_for_status()
    return t["id"], t.get("name"), "training" if lst == TRAINING_LIST else "health"


def _new(session, b, card, text, again):
    name, at = f"{b['horse']}: {b.get('title') or _title(text)}", V._ms(date.fromisoformat(card["day"]))
    t = (again and V._made_before(session, HEALTH_LIST, b["source"], name)) or V._post(session, HEALTH_LIST, {
        "name": name, "status": "in progress", "start_date": at, "start_date_time": False,
        "markdown_content": f"{text}\n\n{_from(card, card['day'])}\n\n{b['source']}",
        "custom_fields": [{"id": F_ANIMAL, "value": _animals()[b["horse"]]}, {"id": F_NOTE_TYPE, "value": OBSERVATION}]})
    for other in b.get("links") or []:
        try:
            session.post(f"{BASE}/task/{t['id']}/link/{other}", timeout=HTTP_TIMEOUT).raise_for_status()
        except Exception as exc:                # the entry is what matters; its text names the other one
            log.warning("%s not linked to %s: %s", t["id"], other, exc)
    return t["id"], name, "health"


def _todo(session, b, card, text, again):
    title = b.get("title") or _title(text)
    name = f"{b['horse']}: {title}" if b.get("horse") and not title.startswith(b["horse"]) else title
    t = (again and V._made_before(session, V.ACTION_ITEMS, b["source"], name)) or V._post(session, V.ACTION_ITEMS, {
        "name": name, "assignees": [V.MEGHANN], "markdown_content": f"{text}\n\n{_from(card, card['day'])}\n\n{b['source']}",
        **({"due_date": V._ms(V._iso(b["due"])), "due_date_time": False} if b.get("due") else {})})
    return t["id"], name, None


def _write(session, kind, b, a, card, text, again):
    if kind == "new":
        return _new(session, b, card, text, again)
    if kind == "todo":
        return _todo(session, b, card, text, again)
    target = a.task_id or (b.get("task_id") if b["kind"] == "add" else None)
    if not target:
        raise HTTPException(400, "Pick which record it goes on")
    return _add(session, b, card, target, text)


def _show(session, task_id, source):
    """On History now, not at its next refresh."""
    try:
        import history_live
        history_live.HISTORY.replace(barn_notes._get(session, task_id), {"source": source, "photos": []})
    except Exception as exc:
        log.warning("%s is saved but not on History yet: %s", task_id, exc)


@router.post("/api/history/review/{pid}")
def answer(pid: int, a: Answer, x_pin: Optional[str] = Header(None)):
    _pin(x_pin)
    source = None
    with _lock:
        con = _db()
        try:
            r = con.execute("SELECT * FROM pieces WHERE id=?", (pid,)).fetchone()
            if not r:
                raise HTTPException(404, "That one is gone. Open the list again.")
            card = con.execute("SELECT * FROM cards WHERE id=?", (r["card_id"],)).fetchone()
            b = json.loads(r["body"])
            save = lambda **k: (con.execute(f"UPDATE pieces SET {', '.join(x + '=?' for x in k)}, at=? WHERE id=?", (*k.values(), _now(), pid)), con.commit())
            if a.do == "back":
                if r["state"] not in ("skipped", "told"):
                    raise HTTPException(409, "That one is already filed")
                save(state="waiting")
                return {"ok": True, "state": "waiting"}
            if r["state"] in ("filed", "approved") and a.do == "file":      # a double tap, or a retry on bad wifi
                return {"ok": True, "state": r["state"], "name": r["result"]}
            if r["state"] != "waiting" or a.v != r["v"]:
                raise HTTPException(409, "This changed while you were looking. Open the list again.")
            if a.do == "skip":
                save(state="skipped", result="Only on History")
                return {"ok": True, "state": "skipped"}
            if a.do == "tell":
                words = (a.words or "").strip()
                if not words or len(words) > 4000:
                    raise HTTPException(400, "Write what you want me to do")
                save(state="told", words=words)
                return {"ok": True, "state": "told"}
            kind, text = a.kind or b["kind"], (a.text if a.text is not None else b["text"]).strip()
            if a.do != "file" or kind not in ("add", "new", "todo", "job") or not text or len(text) > 8000:
                raise HTTPException(400, "That can't be filed like this. Open the list again.")
            if kind in ("add", "new") and not b.get("horse"):
                raise HTTPException(400, "Tell me which horse first, under Something else")
            if kind == "job":
                if b["kind"] != "job":
                    raise HTTPException(400, "That can't be filed like this. Open the list again.")
                save(state="approved", body=json.dumps({**b, "text": text}, sort_keys=True, ensure_ascii=False), result=b["where"])
                return {"ok": True, "state": "approved", "name": b["where"]}
            if not TOKEN:
                raise HTTPException(503, "Can't reach ClickUp right now. Nothing was filed.")
            again = bool(r["trying"])
            save(trying=1)
            session = _session()
            try:
                tid, name, source = _write(session, kind, b, a, card, text, again)
            except HTTPException:               # refused before anything was written
                save(trying=int(again))
                raise
            save(state="filed", task_id=tid, result=name, trying=0)
        except HTTPException:
            raise
        except Exception as exc:
            log.warning("review %s not filed: %s", pid, exc)
            raise HTTPException(502, "ClickUp didn't take it. Nothing is lost; tap OK again.")
        finally:
            con.close()
    if source:
        _show(session, tid, source)
    return {"ok": True, "state": "filed", "name": name}
