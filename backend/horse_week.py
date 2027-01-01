"""
"The horses' week": the ideal week from the barn whiteboard as a small tracker
on the Barn Board, plus a short plan of what would help today.

Why this exists
---------------
Sydney asked for something like "Today at the barn" for the horses: walk in, see
what's useful to do, without reading the whole whiteboard. One horse or one type
of work at a time, "3 of 6 this week", never everything on one screen.

* Weekly goals per horse (training, lesson, practice, fun, poles...) with a
  target. The week runs Sunday to Saturday, like the whiteboard.
* A target of 0 means optional: it can be ticked, but is never "left to do".
* What counts: a tick here, or a 🏇 Training Log entry (read from the History
  cache, so nothing extra is fetched). The same session often arrives both ways,
  so per horse, day and kind of work the log only adds what ticks didn't cover.
  A walk ticked on "Today at the barn" counts for a walk goal too.
* Horse status, set only by Meghann: ok / ask (check with her first) / walk /
  rest. The plan never suggests a horse on ask or rest, and only walks for walk.
  It is never guessed from health records.
* Extras: something done that isn't in the ideal week, like a second lesson. They
  show beside the goals, never fill one, and count as work that day.
* Notes: a few words on a tick or an extra ("tripped a lot"), then or later. They go
  into that session's Training Log entry. So do the pop-up's chips: minutes, and
  what was worked on or used (CHOICES), like "20 min, neck, back".
* Month goals: "every horse once" (starts fresh each month), or one horse
  learning one thing (Learning, Getting it, Got it).
* Usual days: a goal with its own weekday and rider (Hugo's training ride, Sundays with
  Jennifer). Shows as planned until it's done. Anyone can move or skip it, for that week
  only; the usual day itself is Meghann's to change. Seeded from their answers, 2026-12-30.
* Most rides a week (max_rides): Ulyssa 3. Ideas stop offering rides once done and planned
  reach it. Driving isn't counted.
* Picks: something Meghann puts at the top of the plan until it's done.

Anyone with the link can tick, like the Today list. Editing needs APPROVER_PIN.
training_log.py writes the ticks to the 🏇 Training Log a few minutes later.
Taking something off keeps its ticks.
"""
import json
import os
import re
import sqlite3
from datetime import date, datetime, timedelta
from typing import List, Optional

from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel

import approvals
import note_files
import today_list
from today_list import BARN_TZ, _need_pin, _now, barn_today

router = APIRouter()
DB_PATH = os.environ.get("HORSE_WEEK_DB", os.path.join(os.path.dirname(__file__), "data", "horse_week.db"))
SEED_PATH = os.path.join(os.path.dirname(__file__), "horse_week_seed.json")
# Column order on the barn's whiteboard.
HORSES = ["Hugo", "DeNozzo", "Dahlia", "Ratatouille", "Stendahl", "Avelin", "Linka", "Ulyssa", "Tammy", "Mickey", "Qu"]
STATUSES = ("ok", "ask", "walk", "rest")
DRIVES = ("Hugo", "Stendahl", "Avelin")     # drive once a week (Meghann, 2026-12-30); for the rest it's an extra
USUAL = [(h, "Training", 0, "Jennifer") for h in ("Hugo", "Dahlia", "DeNozzo")] + [("Avelin", "Lesson", 0, "Pat")] \
    + [(h, "Lesson", 2, None) for h in ("DeNozzo", "Dahlia", "Hugo")]      # first run only
KINDS = ("r", "g", "b", "o")     # rides, ground, body, other: the whiteboard's key


def _db():
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row
    con.executescript("""
    CREATE TABLE IF NOT EXISTS hw_horses (horse TEXT PRIMARY KEY, status TEXT NOT NULL DEFAULT 'ok', note TEXT, updated_at TEXT);
    CREATE TABLE IF NOT EXISTS hw_goals (id INTEGER PRIMARY KEY AUTOINCREMENT, horse TEXT NOT NULL, label TEXT NOT NULL,
        kind TEXT NOT NULL, target INTEGER NOT NULL DEFAULT 1, active INTEGER NOT NULL DEFAULT 1);
    CREATE TABLE IF NOT EXISTS hw_ticks (id INTEGER PRIMARY KEY AUTOINCREMENT, goal_id INTEGER NOT NULL, day TEXT NOT NULL,
        who TEXT, at TEXT NOT NULL, undone_at TEXT);
    CREATE TABLE IF NOT EXISTS hw_month (id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL, note TEXT, horse TEXT,
        horses TEXT NOT NULL DEFAULT '[]', stage INTEGER NOT NULL DEFAULT 0, active INTEGER NOT NULL DEFAULT 1, updated_at TEXT);
    CREATE TABLE IF NOT EXISTS hw_month_ticks (id INTEGER PRIMARY KEY AUTOINCREMENT, month_id INTEGER NOT NULL, horse TEXT NOT NULL,
        month TEXT NOT NULL, who TEXT, at TEXT NOT NULL, undone_at TEXT);
    CREATE TABLE IF NOT EXISTS hw_picks (id INTEGER PRIMARY KEY AUTOINCREMENT, horse TEXT, text TEXT NOT NULL,
        active INTEGER NOT NULL DEFAULT 1, done_day TEXT, done_by TEXT, created_at TEXT);
    CREATE INDEX IF NOT EXISTS hw_ticks_goal ON hw_ticks(goal_id, day);
    """)
    have = {r["name"] for r in con.execute("PRAGMA table_info(hw_ticks)")}
    if "rider" not in have:             # who rode, when that isn't who ticked
        con.execute("ALTER TABLE hw_ticks ADD COLUMN rider TEXT")
    con.execute("""CREATE TABLE IF NOT EXISTS hw_extras (id INTEGER PRIMARY KEY AUTOINCREMENT, horse TEXT NOT NULL, what TEXT NOT NULL,
                   kind TEXT NOT NULL, day TEXT NOT NULL, who TEXT, rider TEXT, at TEXT NOT NULL, undone_at TEXT)""")
    con.execute("CREATE TABLE IF NOT EXISTS hw_log (src TEXT PRIMARY KEY, task_id TEXT NOT NULL, made INTEGER NOT NULL, at TEXT NOT NULL)")
    # note: what was said about it. noted: the note already in the log entry. seen: when we last wrote that entry.
    # chips: the minutes, areas and pads already in its fields.
    for table, col, sort in (("hw_ticks", "note", "TEXT"), ("hw_extras", "note", "TEXT"), ("hw_log", "noted", "TEXT"), ("hw_log", "seen", "INTEGER"),
                             ("hw_log", "chips", "TEXT")):
        if col not in {r["name"] for r in con.execute(f"PRAGMA table_info({table})")}:
            con.execute(f"ALTER TABLE {table} ADD COLUMN {col} {sort}")
    for table in ("hw_ticks", "hw_extras"):
        for col, sort in (("mins", "INTEGER"), ("spec", "TEXT")):
            if col not in {r["name"] for r in con.execute(f"PRAGMA table_info({table})")}:
                con.execute(f"ALTER TABLE {table} ADD COLUMN {col} {sort}")
    # Log entries training_log.py deleted after an undo. The History cache can hold them for hours.
    con.execute("CREATE TABLE IF NOT EXISTS hw_gone (task_id TEXT PRIMARY KEY, at TEXT NOT NULL)")
    if not con.execute("SELECT 1 FROM hw_horses LIMIT 1").fetchone():
        _seed(con)
    if con.execute("PRAGMA user_version").fetchone()[0] < 1:      # once, so it stays gone if Meghann removes it
        con.commit()
        con.execute("BEGIN IMMEDIATE")          # two phones at once: the second waits, then sees it's done
        if con.execute("PRAGMA user_version").fetchone()[0] < 1:
            for h in DRIVES:
                con.execute("INSERT INTO hw_goals (horse,label,kind,target) VALUES (?,'Driving','r',1)", (h,))
            con.execute("PRAGMA user_version = 1")
        con.commit()
    if "max_rides" not in {r["name"] for r in con.execute("PRAGMA table_info(hw_horses)")}:
        con.execute("ALTER TABLE hw_horses ADD COLUMN max_rides INTEGER")
    # dow: 0 is Sunday. rider: who usually rides.
    con.execute("""CREATE TABLE IF NOT EXISTS hw_usual (id INTEGER PRIMARY KEY AUTOINCREMENT, goal_id INTEGER NOT NULL, dow INTEGER NOT NULL,
                   rider TEXT, active INTEGER NOT NULL DEFAULT 1)""")
    # One week's change. day NULL: skipped.
    con.execute("""CREATE TABLE IF NOT EXISTS hw_usual_week (usual_id INTEGER NOT NULL, week TEXT NOT NULL, day TEXT, who TEXT, at TEXT NOT NULL,
                   PRIMARY KEY (usual_id, week))""")
    if con.execute("PRAGMA user_version").fetchone()[0] < 2:
        con.commit()
        con.execute("BEGIN IMMEDIATE")
        if con.execute("PRAGMA user_version").fetchone()[0] < 2:
            for h, label, dow, rider in USUAL:
                g = con.execute("SELECT id FROM hw_goals WHERE horse=? AND active=1 AND kind='r' AND label LIKE ? ORDER BY id", (h, label + "%")).fetchone()
                if g:
                    con.execute("INSERT INTO hw_usual (goal_id,dow,rider) VALUES (?,?,?)", (g["id"], dow, rider))
            con.execute("UPDATE hw_horses SET max_rides=3 WHERE horse='Ulyssa'")
            con.execute("PRAGMA user_version = 2")
        con.commit()
    return con


def _seed(con):
    """First run only: the ideal week as it stood on the whiteboard in Dec 2026."""
    with open(SEED_PATH) as f:
        seed = json.load(f)
    for h in HORSES:
        s = seed["horses"].get(h, {})
        con.execute("INSERT OR IGNORE INTO hw_horses (horse,status,note,updated_at) VALUES (?,?,?,?)", (h, s.get("status", "ok"), s.get("note"), _now()))
        for label, kind, target in s.get("goals", []):
            con.execute("INSERT INTO hw_goals (horse,label,kind,target) VALUES (?,?,?,?)", (h, label, kind, target))
    for m in seed["month"]:
        con.execute("INSERT INTO hw_month (title,note,horse,horses,updated_at) VALUES (?,?,?,?,?)",
                    (m["title"], m.get("note"), m.get("horse"), json.dumps(m.get("horses", [])), _now()))
    con.commit()


def week_start(d):
    return d - timedelta(days=(d.weekday() + 1) % 7)


# ------------------------------------------------------------------ Training Log
BODY = re.compile(r"\b(red ?light|bemer|pemf|massage|bom[- ]?bom|stretch|chiro|bodywork|balance pads?|sure ?foot|squishy)", re.I)
OTHER = re.compile(r"\b(bath|wash|groom|clip|turn ?out|tied|arena time)", re.I)
WALK = re.compile(r"\bwalk\b", re.I)
GROUND = re.compile(r"\b(poles?|cavaletti|hand ?walk|lung\w*|ground ?work|desensiti\w*|liberty|round ?pen|in[- ]hand|strength|mounting block|pessoa|manners|trailer)", re.I)
RIDE = re.compile(r"\b(rides?|riding|rode|lesson|jump\w*|trail|driv\w+|bareback|trainer|training)\b", re.I)
DRIVE = re.compile(r"\bdriv\w+", re.I)
WITH = re.compile(r"\bwith\s+([A-Z][\w.]+)")


def kind_of(title):
    if BODY.search(title):
        return "b"
    if OTHER.search(title):
        return "o"
    if GROUND.search(title):
        return "g"
    if RIDE.search(title):
        return "r"
    return "o"


# Which goal an entry fills, tried in order. A plain "Ride" is practice first, then fun.
FILLS = [
    (re.compile(r"\b(poles?|cavaletti)\b", re.I), [r"\bpoles?\b"]),
    (re.compile(r"\blesson\b", re.I), [r"\blesson\b"]),
    (re.compile(r"\b(training|trainer)\b", re.I), [r"\btrain"]),
    (DRIVE, [r"\bdriv"]),            # never a fun or practice ride: with no Driving goal it's an extra
    (re.compile(r"\b(trail|fun|bareback)\b", re.I), [r"\bfun\b", r"\bpractice\b"]),
    (RIDE, [r"\bpractice\b", r"\bfun\b"]),
]
# Body and other work: the log's words -> a goal named the same thing.
SAME = [re.compile(x, re.I) for x in (r"bemer", r"red ?light", r"pemf", r"massage|stretch|bom[- ]?bom", r"squish|balance pad|sure ?foot", r"bath|wash", r"turn ?out")]


def _same_goal(title, kind, goals):
    """The body/other goal an entry belongs to, by name, else a plain "Body work" one."""
    mine = [g for g in goals if g["kind"] == kind]
    for rx in SAME:
        if rx.search(title):
            g = next((g for g in mine if rx.search(g["label"])), None)
            if g:
                return g
    what = title.split(" with ")[0].lower()
    return next((g for g in mine if g["label"].lower() == what or re.search(r"body ?work", g["label"], re.I)), None)


def _log_entries(ws, we):
    """Training Log entries dated in the week, straight from the History cache.
    by_task, not posts: History hides a log entry the group text already told."""
    try:
        import history_live
        with history_live.HISTORY.lock:
            live = bool(history_live.HISTORY.fetched_at)
            posts = [p for ps in history_live.HISTORY.by_task.values() for p in ps if p["source"] == "training"]
    except Exception:
        return False, []
    now, out = datetime.now(BARN_TZ), []
    for p in posts:
        if p.get("horse") not in HORSES:
            continue
        when = datetime.fromtimestamp(p["when"] / 1000, BARN_TZ)
        day = when.date()
        if when > now or not ws <= day <= we:
            continue
        w = WITH.search(p["title"])
        out.append({"id": p.get("id"), "horse": p["horse"], "day": day.isoformat(), "title": p["title"], "kind": kind_of(p["title"]),
                    "who": w.group(1) if w else None})
    out.sort(key=lambda e: e["day"])
    return live, out


MINUTES = (5, 10, 15, 20, 30, 45, 60, 90, 120)
# The Training Log's Area and Pads choices. training_log.py keeps these the same as ClickUp,
# so a pad added there shows up here by itself; this is only what they were on 2026-12-30.
CHOICES = {"area": ["Poll", "Neck", "Back", "Stifle", "Hock", "Hoof", "Other"], "pads": ["Physio pad", "Hard", "Soft", "Wedge"]}


def _mins(m):
    return m if m in MINUTES else None


def _spec(xs):
    return ", ".join(x for x in dict.fromkeys(CHOICES["area"] + CHOICES["pads"]) if x in (xs or [])) or None


def detail_of(row):
    """"20 min, neck, back": what the chips said."""
    got = [x.lower() for x in (row["spec"] or "").split(", ") if x]
    return ", ".join(([f"{row['mins']} min"] if row["mins"] else []) + got) or None


def _chips(row):
    return {"mins": row["mins"], "spec": [x for x in (row["spec"] or "").split(", ") if x], "detail": detail_of(row)}


def _today_box_walks(ws, we):
    """Walks ticked on "Today at the barn" (Qu's hand walk), so nobody ticks twice."""
    con = today_list._db()
    rows = con.execute("""SELECT i.horse, t.day, t.who FROM today_ticks t JOIN today_items i ON i.id = t.item_id
                          WHERE t.undone_at IS NULL AND i.horse IS NOT NULL AND i.text LIKE '%walk%'
                            AND t.day BETWEEN ? AND ? ORDER BY t.day""", (ws.isoformat(), we.isoformat())).fetchall()
    con.close()
    return [dict(r) for r in rows]


def _count(goals, ticks, entries, walks):
    """Fill one horse's goals. goals: [{id,label,kind,target}]; returns ({goal_id: [done...]}, entries
    that fill no goal)."""
    done = {g["id"]: [] for g in goals}
    by_id = {g["id"]: g for g in goals}
    for t in ticks:
        if t["goal_id"] in done:
            done[t["goal_id"]].append({"day": t["day"], "tick": t["id"], "linked": t["linked"], "note": t["note"], "files": t["files"],
                                       **_chips(t),
                                       "who": t["rider"] or (None if by_id[t["goal_id"]]["kind"] == "r" else t["who"])})
    # Walk goals: one per day, whichever place it was written down.
    for g in goals:
        if not WALK.search(g["label"]):
            continue
        for e in [{"day": w["day"], "who": w["who"]} for w in walks] + \
                 [{"day": e["day"], "who": e["who"]} for e in entries if WALK.search(e["title"]) and e["kind"] in "rg"]:
            if all(x["day"] != e["day"] for x in done[g["id"]]):
                done[g["id"]].append(e)
    has_walk = any(WALK.search(g["label"]) for g in goals)
    covered, loose = {}, []
    for gid, ds in done.items():
        for x in ds:
            if "tick" in x and not x["linked"]:      # a linked tick's own entry is already left out
                k = (x["day"], by_id[gid]["kind"], bool(DRIVE.search(by_id[gid]["label"])))
                covered.setdefault(k, []).append(x["who"] if k[1] == "r" else None)
    for e in entries:
        what = e["title"].split(" with ")[0]
        if e["kind"] in "bo":
            g = _same_goal(e["title"], e["kind"], goals)
            if not g:
                loose.append({"day": e["day"], "what": what})
            elif not any("tick" in x and not x["linked"] and x["day"] == e["day"] for x in done[g["id"]]):
                done[g["id"]].append({"day": e["day"], "who": e["who"]})
            continue
        if has_walk and WALK.search(e["title"]) and e["kind"] in "rg":
            continue
        k = (e["day"], e["kind"], bool(DRIVE.search(e["title"])))
        # Already ticked here that day, unless the entry names a different rider: that's another ride.
        same = [w for w in covered.get(k, []) if k[1] != "r" or not w or not e["who"] or w == e["who"]]
        if same:
            covered[k].remove(e["who"] if e["who"] in same else same[0])
            continue
        wants = next((w for rx, w in FILLS if rx.search(e["title"])), [])
        for w in wants:
            g = next((g for g in goals if g["kind"] == e["kind"] and re.search(w, g["label"], re.I)
                      and len(done[g["id"]]) < g["target"]), None)
            if g:
                done[g["id"]].append({"day": e["day"], "who": e["who"],
                                      "what": None if what.lower() == g["label"].lower() else what})
                break
        else:
            loose.append({"day": e["day"], "what": what, "who": e["who"]})
    for ds in done.values():
        ds.sort(key=lambda x: x["day"])
    return done, loose


def _usual(con, ws, goals):
    """This week's planned days for one horse's goals (after their done lists are filled)."""
    moved = {r["usual_id"]: r["day"] for r in con.execute("SELECT usual_id, day FROM hw_usual_week WHERE week=?", (ws.isoformat(),))}
    out = []
    for g in goals:
        plans = []
        for r in con.execute("SELECT * FROM hw_usual WHERE goal_id=? AND active=1", (g["id"],)):
            usual = (ws + timedelta(days=r["dow"])).isoformat()
            day = moved.get(r["id"], usual)
            plans.append({"id": r["id"], "goal": g["id"], "dow": r["dow"], "usual": usual, "day": day or usual, "rider": r["rider"],
                          "skipped": day is None, "done": False})
        plans.sort(key=lambda p: (p["skipped"], p["day"]))
        for p, did in zip(plans, g["done"]):     # whatever day it was done, that's this week's one
            p.update(done=True, skipped=False, day=did["day"])
        out += plans
    return out


def payload():
    d = barn_today()
    ws = week_start(d)
    we = ws + timedelta(days=6)
    month = d.strftime("%Y-%m")
    con = _db()
    live, entries = _log_entries(ws, we)
    walks = _today_box_walks(ws, we)
    # Entries training_log.py wrote for (or matched to) a tick are that tick: count them once.
    own = {r["task_id"] for r in con.execute("""SELECT l.task_id FROM hw_log l JOIN hw_ticks t ON l.src = 'tick:' || t.id
                                                WHERE t.undone_at IS NULL
                                                UNION SELECT l.task_id FROM hw_log l JOIN hw_extras x ON l.src = 'extra:' || x.id
                                                WHERE x.undone_at IS NULL""")}
    # Undone here: the entry training_log.py made is going, or gone and only still in the cache.
    # Without this it comes back as a check nobody can take off.
    gone = {r["task_id"] for r in con.execute("""SELECT task_id FROM hw_gone
                                                 UNION SELECT l.task_id FROM hw_log l JOIN hw_ticks t ON l.src = 'tick:' || t.id
                                                 WHERE l.made AND t.undone_at IS NOT NULL
                                                 UNION SELECT l.task_id FROM hw_log l JOIN hw_extras x ON l.src = 'extra:' || x.id
                                                 WHERE l.made AND x.undone_at IS NOT NULL""")}
    entries = [e for e in entries if e["id"] not in own | gone]
    ticks = [dict(r) for r in con.execute("""SELECT t.*, l.task_id IS NOT NULL AS linked FROM hw_ticks t
                                             LEFT JOIN hw_log l ON l.src = 'tick:' || t.id
                                             WHERE undone_at IS NULL AND day BETWEEN ? AND ? ORDER BY t.at""",
                                          (ws.isoformat(), we.isoformat()))]
    files = note_files.by_owner()
    for t in ticks:
        t["files"] = files.get(f"tick:{t['id']}", [])
    state = {r["horse"]: r for r in con.execute("SELECT * FROM hw_horses")}
    horses = []
    for h in HORSES:
        goals = [dict(r) for r in con.execute("SELECT id,label,kind,target FROM hw_goals WHERE horse=? AND active=1 ORDER BY instr('rgbo', kind), id", (h,))]
        mine = [e for e in entries if e["horse"] == h]
        done, loose = _count(goals, ticks, mine, [w for w in walks if w["horse"] == h])
        for g in goals:
            g["done"] = done[g["id"]]
        s = state.get(h)
        extras = [{"id": x["id"], "day": x["day"], "what": x["what"], "kind": x["kind"], "note": x["note"], **_chips(x), "files": files.get(f"extra:{x['id']}", []), "who": x["rider"] or (None if x["kind"] == "r" else x["who"])}
                  for x in con.execute("SELECT * FROM hw_extras WHERE horse=? AND undone_at IS NULL AND day BETWEEN ? AND ? ORDER BY day, id",
                                       (h, ws.isoformat(), we.isoformat()))]
        # Driving added as an extra fills an open Driving goal, so nobody is asked to drive twice.
        for g in goals:
            if DRIVE.search(g["label"]):
                fill = [x for x in extras if DRIVE.search(x["what"])][:max(0, g["target"] - len(g["done"]))]
                g["done"] = sorted(g["done"] + [{**x, "what": None} for x in fill], key=lambda x: x["day"])
                extras = [x for x in extras if x not in fill]
        extras += [{**x, "kind": kind_of(x["what"])} for x in loose if kind_of(x["what"]) in "rg"]
        extras.sort(key=lambda x: x["day"])
        horses.append({
            "name": h, "status": s["status"] if s else "ok", "note": s["note"] if s else None, "goals": goals,
            "extras": extras, "usual": _usual(con, ws, goals), "max_rides": s["max_rides"] if s else None,
            # Anything logged that has no goal of its own (chiro, a bath...).
            "body": [x for x in loose if kind_of(x["what"]) == "b"],
            "other": [x for x in loose if kind_of(x["what"]) == "o"],
            # Days worked: a Bemer doesn't mean the horse was ridden that day.
            "days": sorted({e["day"] for e in mine if e["kind"] in "rg"} | {x["day"] for g in goals if g["kind"] in "rg" for x in done[g["id"]]}
                           | {x["day"] for x in extras if x["kind"] in "rg"}),
        })
    resting = {h["name"] for h in horses if h["status"] == "rest"}
    months = []
    for r in con.execute("SELECT * FROM hw_month WHERE active=1 ORDER BY id"):
        m = {"id": r["id"], "title": r["title"], "note": r["note"], "horse": r["horse"], "stage": r["stage"], "picked": json.loads(r["horses"])}
        if not r["horse"]:
            got = {t["horse"]: t["who"] for t in con.execute(
                "SELECT horse, who FROM hw_month_ticks WHERE month_id=? AND month=? AND undone_at IS NULL", (r["id"], month))}
            m["horses"] = [{"name": h, "done": h in got, "who": got.get(h)} for h in HORSES
                           if (h in m["picked"] or not m["picked"]) and (h not in resting or h in got)]
        months.append(m)
    picks = [dict(r) for r in con.execute(
        "SELECT id,horse,text,done_day,done_by FROM hw_picks WHERE active=1 AND (done_day IS NULL OR done_day=?) ORDER BY id", (d.isoformat(),))]
    con.close()
    return {"date": d.isoformat(), "start": ws.isoformat(), "end": we.isoformat(), "log_live": live,
            "horses": horses, "month": months, "picks": picks, "editing": bool(approvals.PIN), "riders": RIDERS, "choices": CHOICES, "notes": True,
            "autolog": bool(os.environ.get("CLICKUP_TOKEN")) and os.environ.get("TRAINING_AUTOLOG", "1") != "0"}


@router.get("/api/horse-week")
def get_week():
    return payload()


# ------------------------------------------------------------------ ticks (anyone)
class TickBody(BaseModel):
    id: int
    who: Optional[str] = None
    horse: Optional[str] = None
    stage: Optional[int] = None
    day: Optional[str] = None       # a day earlier this week; today if left out
    rider: Optional[str] = None     # who rode, when that isn't who ticked
    note: Optional[str] = None
    files: List[str] = []           # ids from note_files.py
    mins: Optional[int] = None
    spec: List[str] = []            # from CHOICES
    tick: Optional[int] = None      # with on=false: which one to take back; the latest if left out
    on: bool = True


RIDERS = ["Sydney", "Clara", "Maddie", "Meghann", "Jennifer", "Kim", "Pat", "Harriette", "Kari", "Friends"]    # the log's 🏇 Rider field


def _who(w):
    return (w or "").strip()[:40] or None


def _note(s):
    return re.sub(r"\s+", " ", s or "").strip()[:1500] or None


def _row(con, table, rid):
    r = con.execute(f"SELECT * FROM {table} WHERE id=? AND active=1", (rid,)).fetchone()
    if not r:
        con.close()
        raise HTTPException(404, "That was taken off the list")
    return r


def _day(con, day):
    """A day this week, up to today; today if left out."""
    d = barn_today()
    ok = [(week_start(d) + timedelta(days=i)).isoformat() for i in range((d - week_start(d)).days + 1)]
    if day and day not in ok:
        con.close()
        raise HTTPException(400, "Pick a day this week, up to today")
    return day or d.isoformat()


@router.post("/api/horse-week/tick")
def tick(b: TickBody):
    """on: one more done, today or on an earlier day this week. off: undo one tick from this week."""
    con, made = _db(), None
    g = _row(con, "hw_goals", b.id)
    d = barn_today()
    ws = week_start(d).isoformat()
    day = _day(con, b.day)
    if b.on:
        n = con.execute("SELECT COUNT(*) FROM hw_ticks WHERE goal_id=? AND undone_at IS NULL AND day>=?", (b.id, ws)).fetchone()[0]
        if n < max(1, g["target"]):
            con.execute("INSERT INTO hw_ticks (goal_id,day,who,at,rider,note,mins,spec) VALUES (?,?,?,?,?,?,?,?)",
                        (b.id, day, _who(b.who), _now(), b.rider if b.rider in RIDERS else None, _note(b.note), _mins(b.mins), _spec(b.spec)))
            made = con.execute("SELECT last_insert_rowid()").fetchone()[0]
    else:
        last = con.execute("SELECT MAX(id) FROM hw_ticks WHERE goal_id=? AND undone_at IS NULL AND day>=? AND (? IS NULL OR id=?)",
                           (b.id, ws, b.tick, b.tick)).fetchone()[0]
        con.execute("UPDATE hw_ticks SET undone_at=? WHERE id=?", (_now(), last))
        note_files.unlink(f"tick:{last}")
    con.commit()
    con.close()
    if made:
        note_files.link(b.files, f"tick:{made}")
    return payload()


class ExtraBody(BaseModel):
    id: Optional[int] = None        # with on=false: the extra to take back
    horse: Optional[str] = None
    what: Optional[str] = None
    day: Optional[str] = None
    who: Optional[str] = None
    rider: Optional[str] = None
    note: Optional[str] = None
    files: List[str] = []
    mins: Optional[int] = None
    spec: List[str] = []
    on: bool = True


@router.post("/api/horse-week/extra")
def extra(b: ExtraBody):
    con, made = _db(), None
    if not b.on:
        con.execute("UPDATE hw_extras SET undone_at=? WHERE id=? AND undone_at IS NULL", (_now(), b.id))
        note_files.unlink(f"extra:{b.id}")
    else:
        day = _day(con, b.day)
        what = re.sub(r"\s+", " ", b.what or "").strip()[:60]
        if b.horse not in HORSES or not what:
            con.close()
            raise HTTPException(400, "Pick a horse and what was done")
        rider = b.rider if b.rider in RIDERS else None
        row = (b.horse, what[:1].upper() + what[1:], kind_of(what), day)
        chips = (_mins(b.mins), _spec(b.spec))
        same = [(r["rider"], r["mins"], r["spec"]) for r in con.execute("SELECT rider, mins, spec FROM hw_extras WHERE horse=? AND what=? AND kind=? AND day=? AND undone_at IS NULL", row)]
        if (rider, *chips) not in same and len(same) < 5:         # a double tap adds nothing
            con.execute("INSERT INTO hw_extras (horse,what,kind,day,who,rider,at,note,mins,spec) VALUES (?,?,?,?,?,?,?,?,?,?)",
                        (*row, _who(b.who), rider, _now(), _note(b.note), *chips))
            made = con.execute("SELECT last_insert_rowid()").fetchone()[0]
    con.commit()
    con.close()
    if made:
        note_files.link(b.files, f"extra:{made}")
    return payload()


class NoteBody(BaseModel):
    tick: Optional[int] = None      # one of these two
    extra: Optional[int] = None
    note: Optional[str] = None      # empty takes the note off
    files: List[str] = []           # added to what's there
    mins: Optional[int] = None      # left out: unchanged. 0: none
    spec: Optional[List[str]] = None


@router.post("/api/horse-week/note")
def set_note(b: NoteBody):
    """Add or change the note on something ticked this week."""
    table, rid = ("hw_ticks", b.tick) if b.tick else ("hw_extras", b.extra)
    con = _db()
    n = con.execute(f"UPDATE {table} SET note=? WHERE id=? AND undone_at IS NULL AND day>=?",
                    (_note(b.note), rid, week_start(barn_today()).isoformat())).rowcount
    if n and b.mins is not None:
        con.execute(f"UPDATE {table} SET mins=? WHERE id=?", (_mins(b.mins), rid))
    if n and b.spec is not None:
        con.execute(f"UPDATE {table} SET spec=? WHERE id=?", (_spec(b.spec), rid))
    con.commit()
    con.close()
    if not n:
        raise HTTPException(404, "That was undone, or isn't from this week")
    note_files.link(b.files, f"tick:{b.tick}" if b.tick else f"extra:{b.extra}")
    return payload()


@router.post("/api/horse-week/month")
def month_tick(b: TickBody):
    con = _db()
    m = _row(con, "hw_month", b.id)
    if m["horse"]:
        if b.stage not in (0, 1, 2):
            con.close()
            raise HTTPException(400, "No such step")
        con.execute("UPDATE hw_month SET stage=?, updated_at=? WHERE id=?", (b.stage, _now(), b.id))
    else:
        if b.horse not in HORSES:
            con.close()
            raise HTTPException(400, "No such horse")
        key = (b.id, b.horse, barn_today().strftime("%Y-%m"))
        has = con.execute("SELECT 1 FROM hw_month_ticks WHERE month_id=? AND horse=? AND month=? AND undone_at IS NULL", key).fetchone()
        if b.on and not has:
            con.execute("INSERT INTO hw_month_ticks (month_id,horse,month,who,at) VALUES (?,?,?,?,?)", (*key, _who(b.who), _now()))
        elif not b.on:
            con.execute("UPDATE hw_month_ticks SET undone_at=? WHERE month_id=? AND horse=? AND month=? AND undone_at IS NULL", (_now(), *key))
    con.commit()
    con.close()
    return payload()


class UsualWeekBody(BaseModel):
    id: int
    day: Optional[str] = None       # move it to this day, this week only
    skip: bool = False              # neither: back to the usual day
    who: Optional[str] = None


@router.post("/api/horse-week/usual")
def change_usual(b: UsualWeekBody):
    con = _db()
    _row(con, "hw_usual", b.id)
    ws = week_start(barn_today())
    if b.day and b.day not in [(ws + timedelta(days=i)).isoformat() for i in range(7)]:
        con.close()
        raise HTTPException(400, "Pick a day this week")
    con.execute("DELETE FROM hw_usual_week WHERE usual_id=? AND week=?", (b.id, ws.isoformat()))
    if b.day or b.skip:
        con.execute("INSERT INTO hw_usual_week VALUES (?,?,?,?,?)", (b.id, ws.isoformat(), None if b.skip else b.day, _who(b.who), _now()))
    con.commit()
    con.close()
    return payload()


@router.post("/api/horse-week/pick")
def pick_done(b: TickBody):
    con = _db()
    _row(con, "hw_picks", b.id)
    con.execute("UPDATE hw_picks SET done_day=?, done_by=? WHERE id=?",
                (barn_today().isoformat() if b.on else None, _who(b.who) if b.on else None, b.id))
    con.commit()
    con.close()
    return payload()


# ------------------------------------------------------------------ editing (PIN)
class HorseBody(BaseModel):
    status: str
    note: Optional[str] = None
    max_rides: Optional[int] = None     # left out: unchanged. 0: no limit


class GoalBody(BaseModel):
    horse: str
    label: str
    kind: str = "r"
    target: int = 1


class MonthBody(BaseModel):
    title: str
    note: Optional[str] = None
    horse: Optional[str] = None
    horses: List[str] = []


class PickBody(BaseModel):
    horse: Optional[str] = None
    text: str


def _text(s, n=80):
    s = (s or "").strip()[:n]
    if not s:
        raise HTTPException(400, "It needs a name")
    return s


def _known(h):
    if h not in HORSES:
        raise HTTPException(400, "No such horse")
    return h


def _write(sql, args):
    con = _db()
    con.execute(sql, args)
    con.commit()
    con.close()
    return payload()


@router.put("/api/horse-week/horses/{horse}")
def set_horse(horse: str, b: HorseBody, x_pin: Optional[str] = Header(None)):
    _need_pin(x_pin)
    if b.status not in STATUSES:
        raise HTTPException(400, "No such status")
    return _write("UPDATE hw_horses SET status=?, note=?, updated_at=?, max_rides=CASE WHEN ? IS NULL THEN max_rides ELSE nullif(?, 0) END WHERE horse=?",
                  (b.status, (b.note or "").strip()[:160] or None, _now(), b.max_rides, max(0, min(7, b.max_rides or 0)), _known(horse)))


class UsualBody(BaseModel):
    goal: int
    dow: int
    rider: Optional[str] = None


@router.post("/api/horse-week/usual-days")
def add_usual(b: UsualBody, x_pin: Optional[str] = Header(None)):
    _need_pin(x_pin)
    if b.dow not in range(7):
        raise HTTPException(400, "No such day")
    con = _db()
    _row(con, "hw_goals", b.goal)
    con.close()
    return _write("INSERT INTO hw_usual (goal_id,dow,rider) VALUES (?,?,?)", (b.goal, b.dow, b.rider if b.rider in RIDERS else None))


def _goal(b):
    if b.kind not in KINDS:
        raise HTTPException(400, "No such type")
    return _known(b.horse), _text(b.label), b.kind, max(0, min(7, b.target))


@router.post("/api/horse-week/goals")
def add_goal(b: GoalBody, x_pin: Optional[str] = Header(None)):
    _need_pin(x_pin)
    return _write("INSERT INTO hw_goals (horse,label,kind,target) VALUES (?,?,?,?)", _goal(b))


@router.put("/api/horse-week/goals/{gid}")
def edit_goal(gid: int, b: GoalBody, x_pin: Optional[str] = Header(None)):
    _need_pin(x_pin)
    return _write("UPDATE hw_goals SET horse=?, label=?, kind=?, target=? WHERE id=?", (*_goal(b), gid))


@router.post("/api/horse-week/month-goals")
def add_month(b: MonthBody, x_pin: Optional[str] = Header(None)):
    _need_pin(x_pin)
    return _write("INSERT INTO hw_month (title,note,horse,horses,updated_at) VALUES (?,?,?,?,?)",
                  (_text(b.title), (b.note or "").strip()[:160] or None, _known(b.horse) if b.horse else None,
                   json.dumps([h for h in HORSES if h in b.horses]), _now()))


@router.post("/api/horse-week/picks")
def add_pick(b: PickBody, x_pin: Optional[str] = Header(None)):
    _need_pin(x_pin)
    return _write("INSERT INTO hw_picks (horse,text,created_at) VALUES (?,?,?)",
                  (_known(b.horse) if b.horse else None, _text(b.text, 120), _now()))


@router.post("/api/horse-week/{what}/{rid}/off")
def take_off(what: str, rid: int, x_pin: Optional[str] = Header(None)):
    """Take something off the list. Its ticks are kept."""
    _need_pin(x_pin)
    table = {"goals": "hw_goals", "month-goals": "hw_month", "picks": "hw_picks", "usual-days": "hw_usual"}.get(what)
    if not table:
        raise HTTPException(404, "No such list")
    return _write(f"UPDATE {table} SET active=0 WHERE id=?", (rid,))
