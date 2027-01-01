"""
"I'm done with my notes" on a visit page (Meghann, 2027-01-01).

visit_notes.py keeps a visit's notes in the visit's own ClickUp task. This carries them
the rest of the way: one list, sorted by horse, where Meghann says what each note is, and
only then is it filed where the barn rulebook puts it.

GET  /api/checklists/{list_id}/sort   the notes not sorted yet, with a suggestion each (PIN)
POST /api/checklists/{list_id}/sort   file one line (PIN)

  add   more news on something open: a dated follow-up, in the text of an Observation, as a
        comment on anything else (the site reads doses out of treatment texts)
  new   a new Observation, in progress
  med   a medicine that starts: a taper gets one dated dose a day, like the other Dex courses
  todo  a task in Action Items
  skip  stays on the visit only

Nothing is guessed: a dose or a to-do is never suggested, and a note with no clear match
waits for a choice. Every record ends with "source: visit note <id>", which is how a second
try after a lost connection finds what the first one already made.
"""
import hashlib
import json
import logging
import re
import threading
import time
from datetime import date, datetime, timedelta
from typing import List, Optional

from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel

import approvals
import barn_notes
import checklist
from barn_notes import F_ANIMAL, F_NOTE_TYPE, HEALTH_LIST, OBSERVATION, _animals, _field, _nice, _title
from clickup_live import BASE, HTTP_TIMEOUT, TOKEN, _session
from feed_live import F_AMPM, F_PRODUCT, F_UNIT, F_VALUE
from today_list import BARN_TZ

log = logging.getLogger("visit-filing")
router = APIRouter()
TREATMENT = "ad3ed7d8-11d9-4290-8c03-1a440dd765de"
ACTION_ITEMS, MEGHANN = "900202064448", 4295769
# Notes saved before this were put on the horses' records by hand.
SINCE = 1798824646          # Jan 1, 2027
KINDS = ("add", "new", "med", "todo", "skip")
NOT_OPEN = re.compile(r"feed|weight|profile|hay|appointment|location|lab", re.I)
STOP = set("with from that this have been were they them then when what does should about after before right left vet note horse check could would".split())
_lock = threading.Lock()


def _db():
    con = checklist._db()
    con.execute("CREATE TABLE IF NOT EXISTS cl_filed (key TEXT PRIMARY KEY, list_id TEXT, note_id INTEGER, horse TEXT,"
                " kind TEXT, name TEXT, task_id TEXT, at REAL)")
    return con


def _pin(pin):
    if not approvals.pin_ok(pin):
        raise HTTPException(401, "Wrong PIN")


def _visit(list_id):
    if not list_id.startswith("appt-"):
        raise HTTPException(400, "Only visits with a ClickUp task can be sorted")
    if not TOKEN:
        raise HTTPException(503, "Can't reach ClickUp right now")
    return checklist.get_checklist(list_id)


# ------------------------------------------------------------------ suggestions
def _named(text):
    return [h for h in _animals() if re.search(rf"\b{re.escape(h)}\b", text or "", re.I)]


def pieces(text, fallback):
    """-> [(horse or None, words)]. A note naming several horses is split by sentence;
    a sentence that names nobody stays with the one before it."""
    named = _named(text)
    if len(named) < 2:
        return [(h, text) for h in (named or fallback or [None])]
    out, who, lead = {h: [] for h in named}, [], []
    for s in re.split(r"(?<=[.!?])\s+|\n+", text.strip()):
        who = _named(s) or who
        for h in who:
            out[h].append(s)
        if not who:
            lead.append(s)
    return [(h, " ".join(lead + out[h])) for h in named]


def _stems(text):
    return {w[:5] for w in re.findall(r"[a-z]{4,}", (text or "").lower()) if w not in STOP}


def suggest(text, about, records, horse):
    """The open record it's most likely more news about, or None."""
    say, ask, own = _stems(text), _stems(about), _stems(horse)
    scored = [(3 * len(say & n) + len(ask & n), r["id"]) for r in records for n in [_stems(r["name"]) - own]]
    best = sorted(scored, reverse=True)[:2]
    if not best or best[0][0] < 2 or (len(best) > 1 and best[0][0] == best[1][0]):
        return None
    return best[0][1]


def _options(t, fid):
    f = next((f for f in t.get("custom_fields") or [] if f.get("id") == fid), {})
    return (f.get("type_config") or {}).get("options") or []


def _open_tasks(session):
    out = []
    for page in range(6):
        r = session.get(f"{BASE}/list/{HEALTH_LIST}/task", params={"page": page, "subtasks": "false"}, timeout=HTTP_TIMEOUT)
        r.raise_for_status()
        got = r.json().get("tasks") or []
        out += got
        if len(got) < 100:
            break
    return out


def _records(tasks):
    """horse -> the open things a note could be more news about"""
    names, out = {v: k for k, v in _animals().items()}, {}
    for t in tasks:
        horse, kind = names.get(_field(t, F_ANIMAL)), _field(t, F_NOTE_TYPE)
        label = next((o["name"] for o in _options(t, F_NOTE_TYPE) if o["id"] == kind), "")
        if horse and kind and not NOT_OPEN.search(label) and (t.get("status") or {}).get("type") not in ("closed", "done"):
            out.setdefault(horse, []).append({"id": t["id"], "name": re.sub(rf"^{horse}:\s*", "", t.get("name") or "")})
    return out


def _cautions():
    """Horses whose profile says to think twice about a steroid."""
    try:
        import horses_live
        text = json.dumps(horses_live.horses_payload(), ensure_ascii=False, default=str)
        horses = json.loads(text).get("horses") or {}
    except Exception as exc:
        log.warning("profiles not read: %s", exc)
        return {}
    out = {}
    for name, h in (horses.items() if isinstance(horses, dict) else [(x.get("name"), x) for x in horses]):
        p = (h or {}).get("profile") or {}
        why = [str(p.get("Conditions"))] if re.search(r"insulin|laminitis|metabolic|cushing|ppid", str(p.get("Conditions")), re.I) else []
        why += [f"{k}: {p[k]}" for k in ("PPID", "Metabolic") if p.get(k) and not re.match(r"no\b", str(p[k]), re.I)]
        if why:
            out[name] = "; ".join(why)
    return out


@router.get("/api/checklists/{list_id}/sort")
def to_sort(list_id: str, x_pin: Optional[str] = Header(None)):
    _pin(x_pin)
    data = _visit(list_id)
    try:
        tasks = _open_tasks(_session())
    except Exception as exc:
        log.warning("%s: %s", list_id, exc)
        raise HTTPException(502, "ClickUp didn't answer. Your notes are safe here; try again in a minute.")
    records = _records(tasks)
    con = _db()
    filed = [dict(r) for r in con.execute("SELECT note_id, horse, kind, name FROM cl_filed WHERE list_id=? AND task_id IS NOT NULL ORDER BY at", (list_id,))]
    con.close()
    done = {(f["note_id"], f["horse"]) for f in filed}
    items = {i["id"]: (g.get("name") or "", i["title"]) for g in data["list"]["groups"] for i in g["items"]}
    lines, seen = [], set()
    for n in data["notes"]:
        twin = (n["item_id"], n["text"].strip().lower())
        if n["at"] < SINCE or twin in seen:
            continue
        seen.add(twin)
        group, title = items.get(n["item_id"], ("", ""))
        for horse, text in pieces(n["text"], _named(group)):
            if (n["id"], horse or "") in done or (horse is None and any(f["note_id"] == n["id"] for f in filed)):
                continue
            task = suggest(text, title, records.get(horse) or [], horse) if horse else None
            lines.append({"note_id": n["id"], "horse": horse, "text": text, "who": n["who"], "about": re.sub(r"\*\*", "", title),
                          "kind": "add" if task else None, "task_id": task})
    some = next((t for t in tasks if _options(t, F_PRODUCT)), {})
    pick = lambda fid: [{"id": o["id"], "name": o["name"]} for o in _options(some, fid)]
    return {"lines": lines, "filed": filed, "records": records, "horses": list(_animals()), "products": pick(F_PRODUCT),
            "units": pick(F_UNIT), "times": pick(F_AMPM), "cautions": _cautions(),
            "by_hand": sum(1 for n in data["notes"] if n["at"] < SINCE)}


# ------------------------------------------------------------------ filing
class Step(BaseModel):
    qty: float
    days: int


class Med(BaseModel):
    product: str                    # option ids
    unit: str
    when: str
    start: str
    steps: List[Step] = []          # a course, day by day
    qty: Optional[float] = None     # or the same amount daily
    days: Optional[int] = None      # blank: until she ends it


class Line(BaseModel):
    note_id: int
    kind: str
    horse: Optional[str] = None
    text: str
    task_id: Optional[str] = None
    due: Optional[str] = None
    med: Optional[Med] = None


def _ms(d):
    return int(datetime(d.year, d.month, d.day, tzinfo=BARN_TZ).timestamp() * 1000)


def _iso(v):
    try:
        return date.fromisoformat(v or "")
    except ValueError:
        raise HTTPException(400, "Pick the day again")


def _post(session, list_id, body):
    r = session.post(f"{BASE}/list/{list_id}/task", json=body, timeout=HTTP_TIMEOUT)
    r.raise_for_status()
    return r.json()


def _made_before(session, list_id, source, name):
    """The record an earlier try made before the connection dropped."""
    r = session.get(f"{BASE}/list/{list_id}/task", timeout=HTTP_TIMEOUT, params={
        "order_by": "created", "include_closed": "true", "include_markdown_description": "true"})
    r.raise_for_status()
    line = re.compile(re.escape(source) + r"\s*$", re.M)
    return next((t for t in r.json().get("tasks") or []
                 if t.get("name") == name and line.search(t.get("markdown_description") or t.get("description") or "")), None)


def _amount(q, unit):
    return f"{q:g} {unit[:-1] if q == 1 and unit.endswith('s') else unit}"


def _start_med(session, line, source, foot, again):
    m, horse, start = line.med, line.horse, _iso(line.med.start)
    health = _open_tasks(session)
    some = next((t for t in health if _options(t, F_PRODUCT)), {})
    name = lambda fid, oid: next((o["name"] for o in _options(some, fid) if o["id"] == oid), None)
    product, unit, when = name(F_PRODUCT, m.product), name(F_UNIT, m.unit), name(F_AMPM, m.when)
    if not (product and unit and when):
        raise HTTPException(400, "Pick the medicine, the unit, and AM or PM")
    fields = [{"id": F_ANIMAL, "value": _animals()[horse]}, {"id": F_NOTE_TYPE, "value": TREATMENT},
              {"id": F_PRODUCT, "value": m.product}, {"id": F_AMPM, "value": m.when}]
    plan = [s.qty for s in m.steps for _ in range(s.days)]
    days = len(plan) or m.days
    end = start + timedelta(days=days - 1) if days else None
    if plan:
        title, at, rows = f"{horse}: {product} series", start, []
        for s in m.steps:
            last = at + timedelta(days=s.days - 1)
            rows.append(f"* {_nice(at.isoformat())}" + (f" to {_nice(last.isoformat())}" if s.days > 1 else "") + f": {_amount(s.qty, unit)} each day, {when}.")
            at = last + timedelta(days=1)
        text = f"{line.text}\n\n" + "\n".join(rows) + "\n\nThis records the plan, not doses given."
    else:
        title, text = f"{horse}: {product} {_amount(m.qty, unit)} daily ({when})", line.text
        fields += [{"id": F_VALUE, "value": m.qty}, {"id": F_UNIT, "value": m.unit}]
    t = again and _made_before(session, HEALTH_LIST, source, title)
    if not t:
        same = next((x for x in health if _field(x, F_ANIMAL) == _animals()[horse] and _field(x, F_PRODUCT) == m.product and _field(x, F_NOTE_TYPE) == TREATMENT), None)
        if same:
            raise HTTPException(409, f"{horse} already has {product} open ({same['name']}). Add this to that record instead.")
        t = _post(session, HEALTH_LIST, {
            "name": title, "status": "in progress", "start_date": _ms(start), "start_date_time": False,
            **({"due_date": _ms(end), "due_date_time": False} if end else {}), "markdown_content": f"{text}\n\n{foot}", "custom_fields": fields})
    if plan:
        r = session.get(f"{BASE}/task/{t['id']}", params={"include_subtasks": "true"}, timeout=HTTP_TIMEOUT)
        r.raise_for_status()
        have = {s["name"] for s in r.json().get("subtasks") or []}
        for i, q in enumerate(plan):
            sub, day = f"{horse}: {product} day {i + 1} of {len(plan)}", start + timedelta(days=i)
            if sub not in have:
                _post(session, HEALTH_LIST, {
                    "name": sub, "parent": t["id"], "status": "to do", "due_date": _ms(day), "due_date_time": False,
                    "markdown_content": f"Planned {when} dose: {_amount(q, unit)}. Not a record of administration.",
                    "custom_fields": fields + [{"id": F_VALUE, "value": q}, {"id": F_UNIT, "value": m.unit}]})
    return t["id"], title


def _add(session, line, text, source):
    t = barn_notes._get(session, line.task_id)
    if str((t.get("list") or {}).get("id")) != HEALTH_LIST or _field(t, F_ANIMAL) != _animals()[line.horse] \
            or (t.get("status") or {}).get("type") in ("closed", "done"):
        raise HTTPException(400, f"That isn't an open record for {line.horse}. Pick another.")
    here = re.compile(re.escape(source) + r"\b")
    if _field(t, F_NOTE_TYPE) == OBSERVATION:
        old = (t.get("markdown_description") or t.get("description") or "").rstrip()
        if not here.search(old):
            session.put(f"{BASE}/task/{t['id']}", json={"markdown_content": f"{old}\n\n{text}".strip()}, timeout=HTTP_TIMEOUT).raise_for_status()
    else:
        r = session.get(f"{BASE}/task/{t['id']}/comment", timeout=HTTP_TIMEOUT)
        r.raise_for_status()
        if not any(here.search(c.get("comment_text") or "") for c in r.json().get("comments") or []):
            session.post(f"{BASE}/task/{t['id']}/comment", json={"comment_text": text.replace("**", ""), "notify_all": False}, timeout=HTTP_TIMEOUT).raise_for_status()
    return t["id"], t.get("name")


@router.post("/api/checklists/{list_id}/sort")
def file_line(list_id: str, line: Line, x_pin: Optional[str] = Header(None)):
    _pin(x_pin)
    data = _visit(list_id)
    line.text = line.text.strip()
    note = next((n for n in data["notes"] if n["id"] == line.note_id), None)
    if not note or line.kind not in KINDS or not line.text or len(line.text) > 4000:
        raise HTTPException(400, "That note can't be filed like this. Close the list and open it again.")
    if (line.horse and line.horse not in _animals()) or (not line.horse and line.kind in ("add", "new", "med")):
        raise HTTPException(400, "Say which horse")
    if line.kind == "add" and not line.task_id:
        raise HTTPException(400, "Pick which record it goes on")
    m = line.med
    if line.kind == "med" and (not m or not ((m.steps and all(s.qty > 0 and s.days > 0 for s in m.steps) and sum(s.days for s in m.steps) <= 60)
                                             or (not m.steps and m.qty and m.qty > 0 and (m.days is None or 0 < m.days <= 366)))):
        raise HTTPException(400, "Fill in how much, and for how many days")
    seed, today = data["list"], datetime.now(BARN_TZ).date()
    day = min(_iso(seed["date"]) if seed.get("date") else today, today).isoformat()
    about = next((i["title"] for g in seed["groups"] for i in g["items"] if i["id"] == note["item_id"]), "")
    about = re.sub(r"\*\*", "", about)
    what = line.model_dump_json() if hasattr(line, "model_dump_json") else line.json()
    key = hashlib.sha1(f"{list_id}|{what}".encode()).hexdigest()
    source = f"source: visit note {note['id']}-{key[:6]}"
    foot = f"From {note['who']}'s notes on the barn site, {seed.get('title') or 'vet visit'}, {_nice(day)}, {day[:4]}\n\n{source}"
    asked = f"\n\nAbout: {about}" if about else ""
    with _lock:
        con = _db()
        try:
            row = con.execute("SELECT task_id, name FROM cl_filed WHERE key=?", (key,)).fetchone()
            if row and row["task_id"]:
                return {"ok": True, "name": row["name"]}
            con.execute("INSERT OR IGNORE INTO cl_filed VALUES (?,?,?,?,?,?,NULL,?)", (key, list_id, note["id"], line.horse or "", line.kind, "", time.time()))
            con.commit()
            session, again = _session(), bool(row)
            if line.kind == "skip":
                tid, name = "-", "Only on the visit"
            elif line.kind == "add":
                tid, name = _add(session, line, f"**{_nice(day)} visit ({note['who']}):** {line.text}{asked}\n\n{foot}", source)
            elif line.kind == "med":
                tid, name = _start_med(session, line, source, foot, again)
            elif line.kind == "new":
                name, at = f"{line.horse}: {_title(line.text)}", _ms(date.fromisoformat(day))
                t = (again and _made_before(session, HEALTH_LIST, source, name)) or _post(session, HEALTH_LIST, {
                    "name": name, "status": "in progress", "start_date": at, "start_date_time": False, "due_date": at, "due_date_time": False,
                    "markdown_content": f"{line.text}{asked}\n\n{foot}",
                    "custom_fields": [{"id": F_ANIMAL, "value": _animals()[line.horse]}, {"id": F_NOTE_TYPE, "value": OBSERVATION}]})
                tid = t["id"]
            else:
                name = (f"{line.horse}: " if line.horse and not _named(line.text) else "") + _title(line.text)
                t = (again and _made_before(session, ACTION_ITEMS, source, name)) or _post(session, ACTION_ITEMS, {
                    "name": name, "assignees": [MEGHANN], "markdown_content": f"{line.text}{asked}\n\n{foot}",
                    **({"due_date": _ms(_iso(line.due)), "due_date_time": False} if line.due else {})})
                tid = t["id"]
            con.execute("UPDATE cl_filed SET task_id=?, name=?, at=? WHERE key=?", (tid, name, time.time(), key))
            con.commit()
        except HTTPException:
            raise
        except Exception as exc:
            log.warning("%s note %s not filed: %s", list_id, note["id"], exc)
            raise HTTPException(502, "ClickUp didn't take it. Nothing is lost; tap File again.")
        finally:
            con.close()
    if line.kind in ("add", "new"):
        barn_notes._show(session, tid)
    return {"ok": True, "name": name}
