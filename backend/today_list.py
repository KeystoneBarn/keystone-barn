"""
"Today at the barn": a short shared tick list on the Barn Board.

Why this exists
---------------
The old Tasks tab showed every care item for every horse plus everything
left over from earlier days. Nobody used it. Brain-dumped to-do lists rot the
same way. This list is built so it can't grow into a graveyard:

* It shows only what is due TODAY (barn time). Nothing carries over: a missed
  tick shows once, in Meghann's evening note (/api/today/missed), then the
  next day starts clean.
* Every item ends: a date, a number of doses, or "until routine". An
  until-routine item ticked on 14 days in a row is flagged so Meghann can move
  it off (into Feed Buckets, usually).
* Brain dumps become DRAFTS. Nothing reaches the barn until Meghann approves
  each line.
* Only Meghann edits (APPROVER_PIN, the same PIN as before). Anyone with the
  link can tick, no login, like Board notes.

Items, schedules:
  slots     ["AM","PM"], ["Midday"], ... one tick each; [] = a single "Done".
  days      weekdays it's due (0=Mon..6=Sun); empty = every day.
  per_week  N times a week (Sun–Sat, like the whiteboard): shows every day until done N times.
  once_on   a one-off date.
  end_date / end_count (total ticks) / until_routine.

Ticks live in SQLite on the persistent disk, like Board notes, so they sync
across phones, the barn iPad and the Cozyla on the next poll. A tick can come
from the site or from the Fjord Team group text (via="text", posted by the
barn-feed-filer task). Moving an item off sets status "done": nothing is
deleted.
"""
import json
import os
import re
import sqlite3
from datetime import date, datetime, timedelta
from typing import List, Optional, Union
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel

import approvals
import note_files

router = APIRouter()
DB_PATH = os.environ.get("TODAY_DB", os.path.join(os.path.dirname(__file__), "data", "today.db"))
BARN_TZ = ZoneInfo("America/Chicago")
SEED_PATH = os.path.join(os.path.dirname(__file__), "today_seed.json")
HORSES = ["Mickey", "Ulyssa", "Avelin", "Stendahl", "Hugo", "Linka", "Tammy", "Qu", "Dahlia", "Ratatouille", "DeNozzo"]
SOFT_CAP = 8            # more than this due in one day: the editor warns
ROUTINE_DAYS = 14


def _db():
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row
    con.execute("""CREATE TABLE IF NOT EXISTS today_items (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        horse TEXT, text TEXT NOT NULL, note TEXT,
        slots TEXT NOT NULL DEFAULT '[]', days TEXT NOT NULL DEFAULT '[]',
        per_week INTEGER, once_on TEXT,
        start TEXT, end_date TEXT, end_count INTEGER, until_routine INTEGER DEFAULT 0,
        status TEXT NOT NULL DEFAULT 'active', sort INTEGER DEFAULT 0,
        created_at TEXT, updated_at TEXT)""")
    con.execute("""CREATE TABLE IF NOT EXISTS today_ticks (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        item_id INTEGER NOT NULL, day TEXT NOT NULL, slot TEXT NOT NULL,
        who TEXT, via TEXT DEFAULT 'site', at TEXT NOT NULL, undone_at TEXT)""")
    con.execute("CREATE INDEX IF NOT EXISTS today_ticks_day ON today_ticks(day, item_id)")
    if not con.execute("SELECT 1 FROM today_items LIMIT 1").fetchone():
        _seed(con)
    if con.execute("PRAGMA user_version").fetchone()[0] < 1:
        # Once, 2026-12-24 (Meghann): Qu's walk is ticked on The horses' week now.
        # Off the list like "Take off": its ticks stay and still count there.
        con.execute("UPDATE today_items SET status='done', updated_at=? WHERE horse='Qu' AND text LIKE 'Hand walk%' AND status='active'", (_now(),))
        con.execute("PRAGMA user_version = 1")
        con.commit()
    if con.execute("PRAGMA user_version").fetchone()[0] < 2:
        # Once, 2027-01-01 (Meghann): Mickey's AM and PM turnout come off. Ticks stay.
        con.execute("UPDATE today_items SET status='done', updated_at=? WHERE horse='Mickey' AND text='Turnout' AND status='active'", (_now(),))
        con.execute("PRAGMA user_version = 2")
        con.commit()
    return con


def _seed(con):
    """First run only: the starting list (today_seed.json), so the box isn't empty
    on day one. Once any item exists, even one taken off, this never runs again."""
    try:
        with open(SEED_PATH) as f:
            seed = json.load(f)
    except Exception:
        return
    now, start = _now(), barn_today().isoformat()
    for i, it in enumerate(seed):
        con.execute("""INSERT INTO today_items (horse,text,note,slots,days,per_week,end_date,until_routine,status,sort,start,created_at,updated_at)
                       VALUES (?,?,?,?,?,?,?,?,'active',?,?,?,?)""",
                    (it.get("horse"), it["text"], it.get("note"), json.dumps(it.get("slots", [])), json.dumps(it.get("days", [])),
                     it.get("per_week"), it.get("end_date"), 1 if it.get("until_routine") else 0, i, start, now, now))
    con.commit()


def barn_today():
    return datetime.now(BARN_TZ).date()


def _now():
    return datetime.now(BARN_TZ).isoformat(timespec="seconds")


def _item(r):
    d = dict(r)
    d["slots"] = json.loads(d.get("slots") or "[]")
    d["days"] = json.loads(d.get("days") or "[]")
    d["until_routine"] = bool(d.get("until_routine"))
    return d


def _ticks(con, item_id, since=None, until=None):
    q, a = "SELECT * FROM today_ticks WHERE item_id=? AND undone_at IS NULL", [item_id]
    if since:
        q += " AND day>=?"; a.append(since)
    if until:
        q += " AND day<=?"; a.append(until)
    return [dict(r) for r in con.execute(q + " ORDER BY at", a)]


def _week_start(d):
    return d - timedelta(days=(d.weekday() + 1) % 7)


def is_due(con, it, d):
    """Is this item on the list for day d? Ticked-today items stay listed."""
    if it["status"] != "active":
        return False
    ds = d.isoformat()
    if it.get("start") and ds < it["start"]:
        return False
    if it.get("end_date") and ds > it["end_date"]:
        return False
    if it.get("once_on"):
        return ds == it["once_on"]
    if it["days"] and d.weekday() not in it["days"]:
        return False
    if it.get("end_count"):
        before = [t for t in _ticks(con, it["id"]) if t["day"] < ds]
        if len(before) >= it["end_count"]:
            return False
    if it.get("per_week"):
        ws = _week_start(d).isoformat()
        done_days = {t["day"] for t in _ticks(con, it["id"], ws, ds)}
        if ds not in done_days and len(done_days) >= it["per_week"]:
            return False
    return True


def _slots(it):
    return it["slots"] or ["Done"]


def _routine_flag(con, it, d):
    if not it["until_routine"]:
        return False
    since = (d - timedelta(days=ROUTINE_DAYS)).isoformat()
    full = 0
    for i in range(1, ROUTINE_DAYS + 1):
        day = (d - timedelta(days=i)).isoformat()
        got = {t["slot"] for t in _ticks(con, it["id"], day, day)}
        if set(_slots(it)) <= got:
            full += 1
    return full >= ROUTINE_DAYS and since >= (it.get("created_at") or "")[:10]


def _ends_label(con, it):
    if it.get("once_on"):
        return "today only" if it["once_on"] == barn_today().isoformat() else "one day"
    if it.get("end_date"):
        e = date.fromisoformat(it["end_date"])
        return f"through {e.strftime('%b')} {e.day}"
    if it.get("end_count"):
        left = it["end_count"] - len(_ticks(con, it["id"]))
        return f"{max(left, 0)} left"
    if it["until_routine"]:
        return "until routine"
    return ""


CU = "cu:"    # Today items that come straight from ClickUp dose subtasks


def _clickup_items(con, d):
    """Hand-given doses (Adequan shots and the like) dated day d in the Health Log.
    They show automatically, no editor step: the dose subtask is the plan Meghann
    already wrote. Ticks are kept here like any other item; ClickUp isn't written.
    A dose already marked Complete in ClickUp shows as ticked."""
    try:
        import feed_live
        doses = feed_live.hand_doses_on(d.isoformat())
    except Exception:
        return []
    ds, out = d.isoformat(), []
    for dose in doses:
        iid = CU + dose["id"]
        ticks = {t["slot"]: t for t in _ticks(con, iid, ds, ds)}
        slot = dose["when"] or "Done"
        tick = ticks.get(slot)
        tk = ({"who": tick["who"], "at": tick["at"], "via": tick["via"]} if tick
              else {"who": "ClickUp", "at": None, "via": "clickup"} if dose["given"] else None)
        out.append({"id": iid, "horse": dose["horse"], "text": dose["name"], "note": dose["amount"],
                    "slots": [{"slot": slot, "tick": tk}], "ends": "today only", "source": "clickup"})
    return out


def today_payload(d=None):
    d = d or barn_today()
    ds = d.isoformat()
    con = _db()
    out, files = [], note_files.by_owner()
    for r in con.execute("SELECT * FROM today_items WHERE status='active' ORDER BY sort, id"):
        it = _item(r)
        if not is_due(con, it, d):
            continue
        ticks = {t["slot"]: t for t in _ticks(con, it["id"], ds, ds)}
        row = {
            "id": it["id"], "horse": it["horse"], "text": it["text"], "note": it["note"], "files": files.get(f"today:{it['id']}", []),
            "slots": [{"slot": s, "tick": ({"who": ticks[s]["who"], "at": ticks[s]["at"], "via": ticks[s]["via"]}
                                           if s in ticks else None)} for s in _slots(it)],
            "ends": _ends_label(con, it),
        }
        if it.get("per_week"):
            ws = _week_start(d).isoformat()
            row["week"] = {"done": len({t["day"] for t in _ticks(con, it["id"], ws, ds)}), "target": it["per_week"]}
        out.append(row)
    out += _clickup_items(con, d)
    con.close()
    return {"date": ds, "items": out, "editing": bool(approvals.PIN)}


# ------------------------------------------------------------------ ticks
class TickBody(BaseModel):
    item_id: Union[int, str]
    slot: str
    who: Optional[str] = None
    via: Optional[str] = "site"
    day: Optional[str] = None      # the filer may tick a text from earlier today


@router.get("/api/today")
def get_today():
    return today_payload()


@router.post("/api/today/tick")
def tick(body: TickBody):
    d = date.fromisoformat(body.day) if body.day else barn_today()
    if d > barn_today() or d < barn_today() - timedelta(days=1):
        raise HTTPException(400, "Can only tick today or yesterday")
    con = _db()
    if isinstance(body.item_id, str) and body.item_id.startswith(CU):
        cu = next((i for i in _clickup_items(con, d) if i["id"] == body.item_id), None)
        if not cu:
            con.close()
            raise HTTPException(404, "No such item")
        it = {"id": cu["id"], "slots": [s["slot"] for s in cu["slots"]]}
    else:
        try:
            r = con.execute("SELECT * FROM today_items WHERE id=?", (int(body.item_id),)).fetchone()
        except ValueError:
            r = None
        if not r:
            con.close()
            raise HTTPException(404, "No such item")
        it = _item(r)
    if body.slot not in _slots(it):
        con.close()
        raise HTTPException(400, "No such slot")
    ds = d.isoformat()
    existing = con.execute("SELECT id FROM today_ticks WHERE item_id=? AND day=? AND slot=? AND undone_at IS NULL",
                           (it["id"], ds, body.slot)).fetchone()
    if not existing:
        con.execute("INSERT INTO today_ticks (item_id, day, slot, who, via, at) VALUES (?,?,?,?,?,?)",
                    (it["id"], ds, body.slot, (body.who or "").strip()[:40] or None,
                     "text" if body.via == "text" else "site", _now()))
        con.commit()
    con.close()
    return today_payload()


@router.post("/api/today/untick")
def untick(body: TickBody):
    con = _db()
    con.execute("UPDATE today_ticks SET undone_at=? WHERE item_id=? AND day=? AND slot=? AND undone_at IS NULL",
                (_now(), body.item_id, barn_today().isoformat(), body.slot))
    con.commit()
    con.close()
    return today_payload()


@router.get("/api/today/missed")
def missed(day: Optional[str] = None):
    """Unticked slots for a day (default today): the evening note reads this."""
    d = date.fromisoformat(day) if day else barn_today()
    p = today_payload(d)
    miss = [{"horse": i["horse"], "text": i["text"], "slot": s["slot"]}
            for i in p["items"] for s in i["slots"] if not s["tick"]
            and not ("week" in i and i["week"]["done"] < i["week"]["target"] and d != _week_start(d) + timedelta(days=6))]
    done = sum(1 for i in p["items"] for s in i["slots"] if s["tick"])
    return {"date": p["date"], "missed": miss, "ticked": done}


@router.get("/api/today/week")
def week(start: Optional[str] = None):
    """Every tick in a Sun–Sat week, for the weekly summary into ClickUp."""
    s = date.fromisoformat(start) if start else _week_start(barn_today())
    e = s + timedelta(days=6)
    con = _db()
    rows = con.execute("""SELECT t.day, t.slot, t.who, t.via, t.at, i.horse, i.text, i.id AS item_id
                          FROM today_ticks t JOIN today_items i ON i.id=t.item_id
                          WHERE t.undone_at IS NULL AND t.day BETWEEN ? AND ? ORDER BY t.day, t.at""",
                       (s.isoformat(), e.isoformat())).fetchall()
    items = [_item(r) for r in con.execute("SELECT * FROM today_items WHERE status!='draft'")]
    con.close()
    return {"start": s.isoformat(), "end": e.isoformat(), "ticks": [dict(r) for r in rows],
            "items": [{k: it[k] for k in ("id", "horse", "text", "status", "slots", "per_week", "end_date")} for it in items]}


# ------------------------------------------------------------------ editing (PIN)
def _need_pin(pin):
    if not approvals.PIN:
        raise HTTPException(403, "Editing is off: APPROVER_PIN isn't set on the server")
    if not approvals.pin_ok(pin):
        raise HTTPException(401, "Wrong PIN")


class ItemBody(BaseModel):
    horse: Optional[str] = None
    text: str
    note: Optional[str] = None
    slots: List[str] = []
    days: List[int] = []
    per_week: Optional[int] = None
    once_on: Optional[str] = None
    start: Optional[str] = None
    end_date: Optional[str] = None
    end_count: Optional[int] = None
    until_routine: bool = False
    status: Optional[str] = None
    sort: Optional[int] = None


def _clean(b: ItemBody):
    text = b.text.strip()[:160]
    if not text:
        raise HTTPException(400, "Empty item")
    for f in (b.once_on, b.start, b.end_date):
        if f:
            date.fromisoformat(f)
    return {
        "horse": b.horse if b.horse in HORSES else None, "text": text,
        "note": (b.note or "").strip()[:300] or None,
        "slots": json.dumps([s.strip()[:20] for s in b.slots if s.strip()][:4]),
        "days": json.dumps(sorted({d for d in b.days if 0 <= d <= 6})),
        "per_week": b.per_week if b.per_week and 0 < b.per_week < 7 else None,
        "once_on": b.once_on or None, "start": b.start or None, "end_date": b.end_date or None,
        "end_count": b.end_count if b.end_count and b.end_count > 0 else None,
        "until_routine": 1 if b.until_routine else 0,
    }


@router.get("/api/today/items")
def list_items(x_pin: Optional[str] = Header(None)):
    _need_pin(x_pin)
    d = barn_today()
    con = _db()
    items, files = [], note_files.by_owner()
    for r in con.execute("SELECT * FROM today_items WHERE status IN ('active','draft') ORDER BY status DESC, sort, id"):
        it = _item(r)
        it["files"] = files.get(f"today:{it['id']}", [])
        it["due_today"] = is_due(con, it, d)
        it["routine"] = _routine_flag(con, it, d)
        it["ends"] = _ends_label(con, it)
        items.append(it)
    con.close()
    due = sum(1 for i in items if i["due_today"])
    return {"items": items, "due_today": due, "soft_cap": SOFT_CAP, "horses": HORSES}


@router.post("/api/today/items")
def add_item(body: ItemBody, x_pin: Optional[str] = Header(None)):
    _need_pin(x_pin)
    f = _clean(body)
    f["status"] = body.status if body.status in ("active", "draft") else "active"
    f["start"] = f["start"] or barn_today().isoformat()
    con = _db()
    f["sort"] = _next_sort(con)
    cols = ",".join(f) + ",created_at,updated_at"
    con.execute(f"INSERT INTO today_items ({cols}) VALUES ({','.join('?' * (len(f) + 2))})",
                (*f.values(), _now(), _now()))
    con.commit()
    con.close()
    return list_items(x_pin)


@router.put("/api/today/items/{item_id}")
def update_item(item_id: int, body: ItemBody, x_pin: Optional[str] = Header(None)):
    _need_pin(x_pin)
    f = _clean(body)
    if body.status in ("active", "draft", "done"):
        f["status"] = body.status
    if body.sort is not None:
        f["sort"] = body.sort
    con = _db()
    con.execute(f"UPDATE today_items SET {', '.join(k + '=?' for k in f)}, updated_at=? WHERE id=?",
                (*f.values(), _now(), item_id))
    con.commit()
    con.close()
    return list_items(x_pin)


@router.post("/api/today/items/{item_id}/off")
def move_off(item_id: int, x_pin: Optional[str] = Header(None)):
    """Take an item off the list (status done). Its ticks stay for the record."""
    _need_pin(x_pin)
    con = _db()
    con.execute("UPDATE today_items SET status='done', updated_at=? WHERE id=?", (_now(), item_id))
    con.commit()
    con.close()
    note_files.unlink(f"today:{item_id}")
    return list_items(x_pin)


# --- brain dump -> drafts
SLOT_WORDS = [
    (re.compile(r"\b(am\s*(?:\+|&|and|/)\s*pm|twice (?:a|per) day|2x\s*(?:a |per |/)?day|2×/?day|morning and (?:evening|night))\b", re.I), ["AM", "PM"]),
    (re.compile(r"\b(3x\s*(?:a |per |/)?day|3×/?day|three times a day)\b", re.I), ["AM", "Midday", "PM"]),
    (re.compile(r"\bmidday|noon|lunch\b", re.I), ["Midday"]),
    (re.compile(r"\b(pm|evening|night)\b", re.I), ["PM"]),
    (re.compile(r"\b(am|morning)\b", re.I), ["AM"]),
]
PER_WEEK = re.compile(r"\b(\d)\s*(?:x|×|times)\s*(?:a|per|/)?\s*(?:wk|week)\b", re.I)
THROUGH = re.compile(r"\b(?:through|thru|until|till|to)\s+(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s+(\d{1,2})\b", re.I)
DAYS = {"mon": 0, "tue": 1, "wed": 2, "thu": 3, "fri": 4, "sat": 5, "sun": 6}
MONTHS = {m: i + 1 for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"])}


def guess(line, today=None):
    """One brain-dump line -> a draft item. A best guess Meghann fixes or approves."""
    today = today or barn_today()
    s = re.sub(r"^[\s\-*•·\d.)]+", "", line).strip()
    horse = next((h for h in HORSES if re.match(rf"{h}\b", s, re.I)), None)
    text = re.sub(rf"^{horse}\s*[:\-–,]?\s*", "", s, flags=re.I) if horse else s
    slots = []
    for rx, sl in SLOT_WORDS:
        if rx.search(text):
            slots = sl
            break
    item = {"horse": horse, "text": text[:160], "slots": slots, "days": [], "per_week": None,
            "once_on": None, "end_date": None, "until_routine": False}
    m = PER_WEEK.search(text)
    if m:
        item["per_week"] = int(m.group(1))
        item["slots"] = []
    days = [DAYS[w[:3].lower()] for w in re.findall(r"\b(mon|tue|wed|thu|fri|sat|sun)[a-z]*\b", text, re.I)]
    if days and not item["per_week"]:
        item["days"] = sorted(set(days))
    m = THROUGH.search(text)
    if m:
        mo, dy = MONTHS[m.group(1).lower()[:3]], int(m.group(2))
        y = today.year + (1 if mo < today.month - 1 else 0)
        try:
            item["end_date"] = date(y, mo, dy).isoformat()
        except ValueError:
            pass
    if not item["end_date"]:
        item["until_routine"] = True
    # A chore with no horse and no schedule words ("fix the pond gate latch") is a one-off today.
    if not horse and not slots and not item["per_week"] and not item["days"] and not item["end_date"]:
        item["once_on"], item["until_routine"] = today.isoformat(), False
    return item


def _next_sort(con):
    """New items go to the bottom of the list."""
    return (con.execute("SELECT COALESCE(MAX(sort), 0) FROM today_items").fetchone()[0] or 0) + 1


class DumpBody(BaseModel):
    text: str
    files: List[str] = []           # ids from note_files.py; they go with the first line


@router.post("/api/today/dump")
def dump(body: DumpBody, x_pin: Optional[str] = Header(None)):
    """Turn a brain dump into DRAFT items. Nothing shows to staff until approved."""
    _need_pin(x_pin)
    lines = [l for l in body.text.splitlines() if l.strip()][:30]
    con, made = _db(), []
    for l in lines:
        g = guess(l)
        cur = con.execute("""INSERT INTO today_items (horse,text,slots,days,per_week,once_on,end_date,until_routine,status,sort,start,created_at,updated_at)
                       VALUES (?,?,?,?,?,?,?,?,'draft',?,?,?,?)""",
                    (g["horse"], g["text"], json.dumps(g["slots"]), json.dumps(g["days"]), g["per_week"], g["once_on"],
                     g["end_date"], 1 if g["until_routine"] else 0, _next_sort(con), barn_today().isoformat(), _now(), _now()))
        made.append(cur.lastrowid)
    con.commit()
    con.close()
    if made:
        note_files.link(body.files, f"today:{made[0]}")
    return list_items(x_pin)


@router.post("/api/today/pin")
def check_pin(x_pin: Optional[str] = Header(None)):
    _need_pin(x_pin)
    return {"ok": True}
