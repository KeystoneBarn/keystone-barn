"""
Live feed-bucket line items for the Feed Buckets tab.

Why this exists
----------------
Feed Buckets showed AM/PM amounts baked into src/bucketData.js at commit
time — the same staleness problem clickup_live.py already solved for the
Product Cabinet. This module makes the ClickUp "🐴 Horse Health Log"
list (901715510360), filtered to 🌾Feed entries with status "in progress",
the live source for each horse's daily AM/PM bucket.

Oral meds are live too (added 2026-09-28): any "in progress" 💊Treatment
entry with the 🪣 AM/PM field set is a bucket med. That field is what already
separates the oral meds (Prascend, Thyro-L, Reserpine…) from injection and
shockwave series, which never carry AM/PM. A med whose task has a due
date is a finite course (a start date alone just records when an ongoing
daily med began, like Prascend or Thyro-L); its logged doses (subtasks, which keep the log
uncluttered) supply "doses given so far" and the most recent dose.

`active_task_ids` still carries every "in progress" task id across the whole
Health Log, for anything in the bundle keyed by task id.

Week prep (added 2026-11-01): `records` lists every bucket record that is
"in progress" OR "to do" with its start/end dates, so the Prep next week view
can work out what applies on each day of a chosen week. "to do" means planned:
it is shown, never treated as given, and nothing here writes to ClickUp. A
record that replaces another says so in its description ("Replaces <name>
(<task link>)"); the task id from that link is passed as `replaces` and the
links themselves are stripped, since staff never get sent into ClickUp.

Hay (added 2026-11-14): `hay` lists each open 🌾Hay record as horse + batch,
so the Feed Buckets map can show which hay goes in each paddock.
"""
import json
import logging
import os
import re
from datetime import datetime, timedelta, timezone
import threading
import time

from clickup_live import BASE, HTTP_TIMEOUT, TOKEN, _dropdown_name, _raw_value, _session

log = logging.getLogger("feed_live")

HEALTH_LIST_ID = os.environ.get("CLICKUP_HEALTH_LIST", "901715510360")
REFRESH_SECONDS = int(os.environ.get("CLICKUP_FEED_REFRESH_SECONDS", "300"))

# --- field ids on the Horse Health Log list (verified against the live schema) ---
F_ANIMAL = "5d51bbad-2a7b-4179-94d8-b9440b8f4922"
F_PRODUCT = "8159f668-fe00-4dca-8ed5-f7e7cc626587"
F_VALUE = "1e6e4e2e-863c-4060-addc-921524211049"
F_UNIT = "df597e49-564e-4d50-b196-e990c728b27d"
F_AMPM = "a6574975-8c56-4316-aba0-908b78f959b9"
F_NOTE_TYPE = "c59fdd97-1dab-4492-a0b3-257d62442b36"
F_TEST_PRODUCT = "dccc4ce1-162e-4fce-adee-76012ac57276"  # short text; hay records keep the batch here

FEED_NOTE_TYPE = "🌾Feed"
HAY_NOTE_TYPE = "🌾Hay"
MED_NOTE_TYPE = "💊Treatment"
MED_NOTE_TYPE_ID = "ad3ed7d8-11d9-4290-8c03-1a440dd765de"
INJECTION_NOTE_TYPE_ID = "7d321906-8dfa-4e91-9ce5-64666aaf9f1f"   # 💉Injection: always by hand
# ClickUp all-day dates arrive as 04:00 barn time (09:00 UTC) from the app, but
# as 04:00 UTC (midnight Eastern) from API-created records like the Dex doses.
# Shifting by -4h puts both on the intended day, and keeps a Central-time
# evening dose (01:00-03:00 UTC) on its own day too.
BARN_UTC_OFFSET = timedelta(hours=-4)
SINGULAR = {"lbs": "lb", "scoops": "scoop", "tablets": "tablet", "grams": "gram"}
FETCH_STATUSES = ["in progress", "to do"]
ACTIVE_STATUS = "in progress"

MD_LINK = re.compile(r"\[([^\]]*)\]\((?:[^()]|\([^)]*\))*\)")
BARE_URL = re.compile(r"https?://[^\s)\]]+")
TASK_LINK = re.compile(r"app\.clickup\.com/t/(?:\d+/)?([a-z0-9]+)", re.I)
# One dated update at the end of a description, as visit_filing.py and the barn feed filer write it.
UPDATE = re.compile(r"^[ \t]*(?:\*\*)?[A-Z][a-z]{2} \d{1,2} (?:visit|follow-up) \(.*?(?:^[ \t]*source: [^\n]*$|\Z)", re.M | re.S)
REPLACES = re.compile(r"\breplac(?:es|ing)\b", re.I)
# "AM: 1 lb … PM: 1.5 lbs" style split written in a description. The amount must
# follow AM/PM directly and carry a unit, so "PM feed dropped as of 10/10" is not one.
UNIT_WORD = r"(?:lbs?|pounds?|scoops?|tablets?|tabs?|grams?|g|mL|ml|cc|cups?|oz)\b"
# Also the other way round, "10 tablets AM and 10 tablets PM", as Brain writes it.
SPLIT = {
    w: re.compile(
        rf"\b{w}\b(?:\s*bucket)?\s*[:=\-–]?\s*(\d+(?:\.\d+)?)\s*{UNIT_WORD}"
        rf"|(\d+(?:\.\d+)?)\s*{UNIT_WORD}\s*(?:in\s+(?:the\s+)?)?\b{w}\b",
        re.I,
    )
    for w in ("AM", "PM")
}
# 💊Treatment records that are never in a feed bucket even if AM/PM got set.
# Eligibility comes from the fields (AM/PM, Value) and these route words, never
# from "series" or "course" in a title: Hugo's oral Dex taper is named "... series".
NOT_BUCKET = re.compile(r"\b(inject\w*|IM|IV|topical|appointment|shockwave)\b", re.I)
# How far back closed records are kept, so a past week still shows a course
# that has since been marked complete.
HISTORY_DAYS = int(os.environ.get("CLICKUP_FEED_HISTORY_DAYS", "63"))
DONE_STATUSES = ("complete", "completed", "closed", "done")


def _horse_name(task):
    """Animal dropdown values carry a trailing species emoji, e.g. 'Mickey🐴'."""
    raw = _dropdown_name(task, F_ANIMAL) or ""
    return raw.rstrip("🐴🐶🐱🐐").strip() or None


def _product_name(task):
    """The Product dropdown, or for "Other" (e.g. Methocarbamol) the
    Test/Product text, else the name between "Horse:" and the first number."""
    product = _dropdown_name(task, F_PRODUCT)
    if product and product.lower() != "other":
        return product
    text = (_raw_value(task, F_TEST_PRODUCT) or "").strip()
    if text:
        return text
    m = re.match(r"\s*[^:]+:\s*([^\d(]+?)\s*(?:\d|\(|$)", task.get("name") or "")
    return (m.group(1).strip() if m else None) or product


def _barn_today():
    return (datetime.now(timezone.utc) + BARN_UTC_OFFSET).strftime("%Y-%m-%d")


def _amount_label(qty, unit):
    if qty is None or not unit:
        return ""
    label = SINGULAR.get(unit, unit) if qty == 1 else unit
    qty_str = f"{qty:g}"
    return f"{qty_str} {label}"


def _fetch_feed_tasks(session):
    tasks, page = [], 0
    while True:
        resp = session.get(
            f"{BASE}/list/{HEALTH_LIST_ID}/task",
            params={"statuses[]": FETCH_STATUSES, "subtasks": "false",
                    "include_markdown_description": "true", "page": page},
            timeout=HTTP_TIMEOUT,
        )
        resp.raise_for_status()
        payload = resp.json()
        batch = payload.get("tasks") or []
        tasks.extend(batch)
        if payload.get("last_page", True) or not batch:
            break
        page += 1
        if page > 20:  # hard stop; the status filter narrows this to a small set
            break
    return tasks


def _to_line(task):
    if _dropdown_name(task, F_NOTE_TYPE) != FEED_NOTE_TYPE:
        return None
    horse = _horse_name(task)
    product = _product_name(task)
    ampm = _dropdown_name(task, F_AMPM)
    unit = _dropdown_name(task, F_UNIT)
    if not (horse and product and ampm):
        return None

    raw_value = None
    for f in task.get("custom_fields") or []:
        if f.get("id") == F_VALUE:
            raw_value = f.get("value")
            break
    try:
        qty = float(raw_value) if raw_value not in (None, "") else None
    except (TypeError, ValueError):
        qty = None

    return {
        "horse": horse,
        "when": ampm.upper(),
        "product": product,
        "qty": qty,
        "unit": unit,
        "amount": _amount_label(qty, unit),
    }


def _day(ms):
    """ClickUp epoch-ms (string) -> 'YYYY-MM-DD' in barn-local time, or None."""
    if not ms:
        return None
    try:
        dt = datetime.fromtimestamp(int(ms) / 1000, tz=timezone.utc) + BARN_UTC_OFFSET
    except (TypeError, ValueError):
        return None
    return dt.strftime("%Y-%m-%d")


def _closed_day(task):
    """The barn-local day a task was closed (a real timestamp, so true Chicago time)."""
    ms = task.get("date_closed") or task.get("date_done")
    if not ms:
        return None
    try:
        from zoneinfo import ZoneInfo
        return datetime.fromtimestamp(int(ms) / 1000, tz=ZoneInfo("America/Chicago")).strftime("%Y-%m-%d")
    except (TypeError, ValueError):
        return None


def _qty(task):
    for f in task.get("custom_fields") or []:
        if f.get("id") == F_VALUE:
            try:
                v = f.get("value")
                return float(v) if v not in (None, "") else None
            except (TypeError, ValueError):
                return None
    return None


def _to_med(task, doses, schedule=None):
    """An in-progress 💊Treatment given in the bucket -> its oral-med lines.

    AM or PM set: one line. AM/PM blank (the dropdown has no "both"): a
    twice-daily med whose notes give both doses ("10 tablets AM and 10 tablets
    PM") becomes an AM line and a PM line; otherwise it still shows, flagged,
    rather than silently dropping out of the bucket. A course past its due
    date is left off even if nobody has closed the task yet.
    """
    if _dropdown_name(task, F_NOTE_TYPE) != MED_NOTE_TYPE:
        return []
    horse = _horse_name(task)
    product = _product_name(task)
    ampm = _dropdown_name(task, F_AMPM)
    qty = _qty(task)
    unit = _dropdown_name(task, F_UNIT)
    if not (horse and product):
        return []
    if not ampm and (qty is None or NOT_BUCKET.search(task.get("name") or "")):
        return []
    start, end = _day(task.get("start_date")), _day(task.get("due_date"))
    if end and end < _barn_today():
        return []

    def line(when, q):
        return {
            "horse": horse,
            "when": when,
            "product": product,
            "qty": q,
            "unit": unit,
            "amount": _amount_label(q, unit),
            "task_id": task.get("id"),
            "url": task.get("url"),
            "course": {"start": start, "end": end} if end else None,
            "doses_given": None,
            "last_dose": None,
        }

    if qty is None and ampm:
        # A taper keeps its amounts on the dose subtasks: show today's planned one.
        today = _barn_today()
        todays = [d for d in (schedule or {}).get(task.get("id"), [])
                  if d["date"] == today and d["qty"] is not None and (d["when"] or ampm).upper() == ampm.upper()]
        if len(todays) == 1:
            unit = todays[0]["unit"] or unit
            meds = [line(ampm.upper(), todays[0]["qty"])]
            meds[0]["today"] = {"planned": not todays[0]["given"], "given": todays[0]["given"]}
        else:
            meds = [line(ampm.upper(), None)]
    elif ampm:
        meds = [line(ampm.upper(), qty)]
    else:
        markdown = without_updates(task.get("markdown_description") or task.get("description"))
        split = _split(_clean_md(markdown))
        if split and qty is not None and abs(split["AM"] + split["PM"] - qty) < 1e-9:
            meds = [line("AM", split["AM"]), line("PM", split["PM"])]
        else:
            meds = [line(None, qty)]
    given = doses.get(task.get("id")) or []
    if given:
        last = given[-1]
        for med in meds:
            med["doses_given"] = len(given)
            med["last_dose"] = {"date": last["date"], "amount": last["amount"]}
    return meds


def _status(task):
    raw = task.get("status")
    return ((raw.get("status") if isinstance(raw, dict) else raw) or "").lower()


def _clean_md(text):
    """Description text for the site: links reduced to their label, URLs gone."""
    text = MD_LINK.sub(lambda m: "" if BARE_URL.match(m.group(1)) else m.group(1), text or "")
    text = BARE_URL.sub("", text)
    text = re.sub(r"\(\s*\)", "", text)
    text = re.sub(r"[ \t]{2,}", " ", text)
    return re.sub(r"[ \t]+([.,;:])", r"\1", text).strip()


def _replaces(markdown):
    """Task ids this record says it replaces: the first task link after each "Replaces"."""
    ids = []
    for m in REPLACES.finditer(markdown or ""):
        link = TASK_LINK.search(markdown, m.end())
        if link and link.group(1) not in ids:
            ids.append(link.group(1))
    return ids


def without_updates(text):
    """A record's text without its dated updates ("Dec 30 visit (Meghann): ..." down to
    its "source:" line). News about a horse is never read as a dose or an instruction."""
    return UPDATE.sub("", text or "").strip()


def _split(text):
    """{'AM': qty, 'PM': qty} when the notes give an amount for both buckets."""
    found = {}
    for w, rx in SPLIT.items():
        m = rx.search(text or "")
        if m:
            found[w] = float(m.group(1) or m.group(2))
    return found if len(found) == 2 else None


def _to_record(task):
    """One dated bucket instruction (Feed, or a Treatment given in the bucket)."""
    note = _dropdown_name(task, F_NOTE_TYPE)
    if note not in (FEED_NOTE_TYPE, MED_NOTE_TYPE) or task.get("parent"):
        return None
    ampm = _dropdown_name(task, F_AMPM)
    name = task.get("name") or ""
    if note == MED_NOTE_TYPE and (NOT_BUCKET.search(name) or (not ampm and _qty(task) is None)):
        return None
    markdown = without_updates(task.get("markdown_description") or task.get("description"))
    notes = _clean_md(markdown)
    product = _product_name(task)
    closed = _status(task) not in FETCH_STATUSES
    end = _day(task.get("due_date"))
    closed_on = _closed_day(task) if closed else None
    # A closed record never runs past the day it was closed, so a course
    # stopped early can't spill into later buckets.
    if closed_on and (not end or closed_on < end):
        end = closed_on
    return {
        "id": task.get("id"),
        "name": name,
        "kind": "med" if note == MED_NOTE_TYPE else "feed",
        "status": _status(task),
        # "to do" = planned. A closed record only gets here as the predecessor a
        # "Replaces" note points to, for the "was" side of a change.
        "planned": _status(task) == "to do",
        "closed": closed,
        "closed_on": closed_on,
        "horse": _horse_name(task),
        "product": product,
        "hay": bool(product and "hay" in product.lower()) or bool(re.search(r"\bhay\b", name, re.I)),
        "qty": _qty(task),
        "unit": _dropdown_name(task, F_UNIT),
        "when": ampm,
        "start": _day(task.get("start_date")),
        "end": end,
        "notes": notes,
        "replaces": _replaces(markdown),
        "split": _split(notes),
        "taper": bool(re.search(r"\btaper", notes, re.I)),
    }


def _to_hay(task):
    """An open 🌾Hay record -> which hay batch a horse gets, for the paddock map.
    The batch is the Test/Product text, else the part of the name after
    "Free-choice hay, " ("Qu: Free-choice hay, Cardinal NWI 1st Crop 2026")."""
    if _dropdown_name(task, F_NOTE_TYPE) != HAY_NOTE_TYPE or _status(task) != ACTIVE_STATUS:
        return None
    horse = _horse_name(task)
    if not horse:
        return None
    batch = (_raw_value(task, F_TEST_PRODUCT) or "").strip()
    if not batch:
        name = task.get("name") or ""
        batch = re.split(r"hay\s*,\s*", name, maxsplit=1, flags=re.I)[-1].strip() if "," in name else ""
    if not batch:
        return None
    return {"horse": horse, "batch": batch, "start": _day(task.get("start_date")), "end": _day(task.get("due_date"))}


def _fetch_replaced(session, records):
    """Closed records that an open one says it replaces, so a change can show
    the old amount after the old record has been marked complete."""
    have = {r["id"] for r in records}
    out = []
    for tid in sorted({t for r in records for t in r["replaces"]} - have):
        try:
            resp = session.get(f"{BASE}/task/{tid}", params={"include_markdown_description": "true"}, timeout=HTTP_TIMEOUT)
            resp.raise_for_status()
            rec = _to_record(resp.json())
        except Exception as exc:
            log.warning("replaced record %s not readable: %s", tid, exc)
            continue
        if rec:
            out.append(rec)
    return out


def _fetch_treatment_subtasks(session, note_type_id=MED_NOTE_TYPE_ID):
    """Every 💊Treatment subtask (or another note type's) in the Health Log, open or closed."""
    tasks, page = [], 0
    while True:
        resp = session.get(
            f"{BASE}/list/{HEALTH_LIST_ID}/task",
            params={
                "include_closed": "true",
                "subtasks": "true",
                "custom_fields": json.dumps([{"field_id": F_NOTE_TYPE, "operator": "=", "value": note_type_id}]),
                "page": page,
            },
            timeout=HTTP_TIMEOUT,
        )
        resp.raise_for_status()
        payload = resp.json()
        batch = payload.get("tasks") or []
        tasks.extend(batch)
        if payload.get("last_page", True) or not batch:
            break
        page += 1
        if page > 20:
            break
    return [t for t in tasks if t.get("parent")]


def _fetch_dose_subtasks(session):
    """parent id -> completed dose subtasks (oldest first), 💊Treatment only."""
    return _given_doses(_fetch_treatment_subtasks(session))


def _given_doses(tasks):
    doses = {}
    for t in tasks:
        parent = t.get("parent")
        if not parent or _status(t) not in DONE_STATUSES:
            continue
        qty = _qty(t)
        unit = _dropdown_name(t, F_UNIT)
        doses.setdefault(parent, []).append({
            "date": _day(t.get("due_date") or t.get("date_closed")),
            "amount": _amount_label(qty, unit) or None,
        })
    for v in doses.values():
        v.sort(key=lambda d: d["date"] or "")
    return doses


def _dose_schedule(tasks):
    """parent id -> its dated dose subtasks, planned and given, oldest first.

    Each is {id, date, qty, unit, when, given}. A taper keeps its day-by-day
    amount here (Hugo's Dex: 5, 5, 5, 4 ... tablets). "given" is only ever a
    Complete subtask; anything else is planned. Undated subtasks are left out.
    """
    out = {}
    for t in tasks:
        date = _day(t.get("due_date") or t.get("start_date"))
        if not t.get("parent") or not date:
            continue
        out.setdefault(t["parent"], []).append({
            "id": t.get("id"),
            "date": date,
            "qty": _qty(t),
            "unit": _dropdown_name(t, F_UNIT),
            "when": _dropdown_name(t, F_AMPM),
            "given": _status(t) in DONE_STATUSES,
        })
    for v in out.values():
        v.sort(key=lambda d: d["date"])
    return out


def _hand_doses(tasks):
    """Dose subtasks given by hand, not in a feed bucket: no AM/PM set, or an
    injection/IM/IV/topical by name (Adequan, Legend ...). The Today box shows
    the ones dated today. Each is {id, horse, name, date, amount, when, given}."""
    out = []
    for t in tasks:
        date = _day(t.get("due_date") or t.get("start_date"))
        if not date:
            continue
        when = _dropdown_name(t, F_AMPM)
        name = t.get("name") or ""
        injection = (_dropdown_name(t, F_NOTE_TYPE) or "").endswith("Injection")
        if when and not injection and not NOT_BUCKET.search(name):
            continue
        horse = _horse_name(t)
        if horse and name.lower().startswith(horse.lower() + ":"):
            name = name[len(horse) + 1:].strip()
        out.append({
            "id": t.get("id"), "horse": horse, "name": name, "date": date,
            "amount": _amount_label(_qty(t), _dropdown_name(t, F_UNIT)) or None,
            "when": when if when in ("AM", "PM") else None,
            "given": _status(t) in DONE_STATUSES,
        })
    return out


def hand_doses_on(day):
    """Hand-given ClickUp doses dated `day` ('YYYY-MM-DD'), from the last refresh."""
    with FEED.lock:
        return [d for d in FEED.hand_doses if d["date"] == day]


def _fetch_recent_closed(session):
    """Feed and Treatment records closed in the last HISTORY_DAYS, for past weeks."""
    since = int((time.time() - HISTORY_DAYS * 86400) * 1000)
    tasks, page = [], 0
    while True:
        resp = session.get(
            f"{BASE}/list/{HEALTH_LIST_ID}/task",
            params={"statuses[]": ["complete"], "include_closed": "true", "subtasks": "false",
                    "include_markdown_description": "true", "date_updated_gt": since, "page": page},
            timeout=HTTP_TIMEOUT,
        )
        resp.raise_for_status()
        payload = resp.json()
        batch = payload.get("tasks") or []
        tasks.extend(batch)
        if payload.get("last_page", True) or not batch:
            break
        page += 1
        if page > 20:
            break
    return tasks


def _history_records(tasks, have_ids, today=None):
    """Closed bucket records whose (clipped) end is within the history window."""
    today = today or _barn_today()
    cutoff = (datetime.strptime(today, "%Y-%m-%d") - timedelta(days=HISTORY_DAYS)).strftime("%Y-%m-%d")
    out = []
    for t in tasks:
        if t.get("id") in have_ids:
            continue
        rec = _to_record(t)
        # No end date at all: nothing says which days it covered, so leave it out.
        if rec and rec["closed"] and rec["end"] and rec["end"] >= cutoff:
            out.append(rec)
    return out


class _FeedCache:
    def __init__(self):
        self.lock = threading.Lock()
        self.by_horse = {}
        self.active_task_ids = set()
        self.records = []
        self.hay = []
        self.hand_doses = []
        self.fetched_at = 0.0
        self.error = None
        self.refreshing = False

    def enabled(self):
        return bool(TOKEN)

    def snapshot(self):
        with self.lock:
            return {
                "live": bool(self.by_horse),
                "fetched_at": self.fetched_at,
                "age_seconds": round(time.time() - self.fetched_at, 1) if self.fetched_at else None,
                "error": self.error,
                "by_horse": {h: {"am": list(v["am"]), "pm": list(v["pm"]), "meds": list(v["meds"])} for h, v in self.by_horse.items()},
                "active_task_ids": sorted(self.active_task_ids),
                "records": list(self.records),
                "hay": list(self.hay),
            }

    def refresh(self):
        if not self.enabled():
            with self.lock:
                self.error = "CLICKUP_TOKEN is not set"
            return
        with self.lock:
            if self.refreshing:
                return
            self.refreshing = True
        try:
            session = _session()
            fetched = _fetch_feed_tasks(session)
            records = [r for r in (_to_record(t) for t in fetched) if r]
            records += _fetch_replaced(session, records)
            try:
                records += _history_records(_fetch_recent_closed(session), {r["id"] for r in records})
            except Exception as exc:
                # Past weeks lose their closed courses; this week and later are unaffected.
                log.warning("closed history fetch failed: %s", exc)
            hay = sorted((h for h in (_to_hay(t) for t in fetched) if h), key=lambda h: h["horse"])
            # Current feeding is still "in progress" only; "to do" is for week prep.
            tasks = [t for t in fetched if _status(t) == ACTIVE_STATUS]
            try:
                subtasks = _fetch_treatment_subtasks(session)
            except Exception as exc:
                # Dose history is a nice-to-have; the meds themselves still show.
                log.warning("dose subtask fetch failed: %s", exc)
                subtasks = []
            doses = _given_doses(subtasks)
            schedule = _dose_schedule(subtasks)
            try:
                shots = _fetch_treatment_subtasks(session, INJECTION_NOTE_TYPE_ID)
            except Exception as exc:
                log.warning("injection subtask fetch failed: %s", exc)
                shots = None
            hand = (_hand_doses(subtasks + (shots or []))
                    if subtasks and shots is not None else None)
            for r in records:
                r["doses"] = schedule.get(r["id"], [])
            by_horse = {}
            for t in tasks:
                meds = _to_med(t, doses, schedule)
                if meds:
                    for med in meds:
                        bucket = by_horse.setdefault(med.pop("horse"), {"am": [], "pm": [], "meds": []})
                        bucket["meds"].append(med)
                    continue
                if _dropdown_name(t, F_NOTE_TYPE) == MED_NOTE_TYPE:
                    continue
                line = _to_line(t)
                if not line:
                    continue
                bucket = by_horse.setdefault(line["horse"], {"am": [], "pm": [], "meds": []})
                key = "am" if line["when"] == "AM" else "pm"
                bucket[key].append({
                    "product": line["product"],
                    "amount": line["amount"],
                    "qty": line["qty"],
                    "unit": line["unit"],
                })
            for h in by_horse.values():
                h["am"].sort(key=lambda i: i["product"])
                h["pm"].sort(key=lambda i: i["product"])
                h["meds"].sort(key=lambda i: (i["course"] is not None, i["product"]))
            # Every task here already matched the "in progress" filter server-side,
            # regardless of note type — this is how a finite med course (Bute,
            # Reserpine, a taper) gets to auto-disappear the moment its ClickUp
            # task is marked complete, without a corresponding code change.
            active_task_ids = {t["id"] for t in tasks}
            with self.lock:
                self.by_horse = by_horse
                self.active_task_ids = active_task_ids
                self.records = records
                self.hay = hay
                if hand is not None:          # a failed subtask fetch keeps the last list
                    self.hand_doses = hand
                self.fetched_at = time.time()
                self.error = None
            log.info("feed refresh ok: %d horses, %d active tasks", len(by_horse), len(active_task_ids))
        except Exception as exc:
            log.warning("feed refresh failed: %s", exc)
            with self.lock:
                # Keep serving the previous snapshot; only record the error.
                self.error = str(exc)
        finally:
            with self.lock:
                self.refreshing = False

    def loop(self):
        while True:
            self.refresh()
            time.sleep(max(60, REFRESH_SECONDS))


FEED = _FeedCache()


def start():
    """Kick off background refreshing. Safe to call when there's no token."""
    if not FEED.enabled():
        log.warning("CLICKUP_TOKEN unset — feed buckets serving bundled data only")
        return
    t = threading.Thread(target=FEED.loop, name="feed-live-refresh", daemon=True)
    t.start()


def feed_payload():
    snap = FEED.snapshot()
    return {
        "live": snap["live"],
        "fetched_at": snap["fetched_at"],
        "age_seconds": snap["age_seconds"],
        "by_horse": snap["by_horse"],
        "active_task_ids": snap["active_task_ids"],
        "records": snap["records"],
        "hay": snap["hay"],
    }
