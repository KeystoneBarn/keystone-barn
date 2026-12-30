"""
"Where the time goes", the pie chart on each horse's card (Horses tab).

Every 🏇 Training Log entry up to today, read from the History cache (nothing
extra is fetched) and sorted by its title into a type and a kind. Counts
sessions, not minutes: most old boards have no minutes. The site does the
time-range and type choices itself (src/WorkChart.jsx), so this sends every day
as [day, type, kind, how many].

Types: r rides, g ground work, b body work, o turnout and grooming, d driving.
The Training Type field isn't used: poles sit under "In-Hand" there.
"""
import re
from collections import Counter
from datetime import datetime

from fastapi import APIRouter, HTTPException

import history_live
import horse_week
from horse_week import BARN_TZ, HORSES

router = APIRouter()

SKIP = re.compile(r"\brest day\b", re.I)
# First match wins, so the narrow ones come first.
SORTS = [(re.compile(rx, re.I), sort, kind) for rx, sort, kind in (
    (r"tack fitting", "g", "Other"),
    (r"red ?light", "b", "Red light"),
    (r"\bpemf\b", "b", "PEMF"),
    (r"\bbemer\b", "b", "Bemer"),
    (r"balance pads?|physio pads?|squishy|sure ?foot", "b", "Balance pads"),
    (r"massage|stretch|bom[- ]?bom", "b", "Massage"),
    (r"chiro|body ?work", "b", "Other"),
    (r"turn ?out", "o", "Turnout"),
    (r"\bclip|\bmane\b|tail (care|trim)", "o", "Clipping"),
    (r"bath|wash|rinse", "o", "Baths"),
    (r"groom", "o", "Grooming"),
    (r"\bpoles?\b|cavaletti", "g", "Poles"),
    (r"\bdriv\w+", "d", "Driving"),
    (r"desensiti", "g", "Desensitizing"),
    (r"hand ?walk|\bwalk, in hand|^walk$", "g", "Hand walk"),
    (r"\blung\w*|pessoa", "g", "Lunging"),
    (r"lesson", "r", "Lesson"),
    (r"train(ing|er)( ride)?\b(?!.*ground)", "r", "Training ride"),
    (r"\btrail\b(?!er)", "r", "Trail ride"),
    (r"\bwalk ride", "r", "Walk ride"),
    (r"\bshow\b|jump|ponied", "r", "Other"),
    (r"\b(ride|rode|riding|bareback)\b", "r", "Ride"),
    (r"ground ?work|manners|\bgame\b|liberty|in[- ]hand|round ?pen|trailer|mounting block|strength|targeting", "g", "Other"),
)]


def sort(title):
    """'Training ride with Jennifer' -> ('r', 'Training ride'); None for a rest day."""
    what = re.split(r" with (?=[A-Z])", title or "")[0].strip()
    if SKIP.search(what):
        return None
    return next(((s, k) for rx, s, k in SORTS if rx.search(what)), ("o", "Other"))


def _gone():
    """Undone on the site: deleted in ClickUp, but the cache can hold it for hours."""
    con = horse_week._db()
    ids = {r["task_id"] for r in con.execute("SELECT task_id FROM hw_gone")}
    con.close()
    return ids


@router.get("/api/work/{horse}")
def work(horse: str):
    """One horse, or "all"."""
    if horse != "all" and horse not in HORSES:
        raise HTTPException(404, "No such horse")
    with history_live.HISTORY.lock:
        live = bool(history_live.HISTORY.fetched_at)
        posts = [p for ps in history_live.HISTORY.by_task.values() for p in ps if p["source"] == "training"]
    gone, now, n = _gone(), datetime.now(BARN_TZ), Counter()
    for p in posts:
        if p.get("horse") not in HORSES or (horse != "all" and p["horse"] != horse) or p.get("id") in gone:
            continue
        when = datetime.fromtimestamp(p["when"] / 1000, BARN_TZ)
        got = sort(p["title"])
        if when <= now and got:
            n[(when.date().isoformat(), *got)] += 1
    return {"live": live, "today": now.date().isoformat(), "rows": [[*k, c] for k, c in sorted(n.items())]}
