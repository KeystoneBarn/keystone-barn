"""
Old barn boards -> 🏇 Training Log.

Meghann (2026-12-30): "File training, ask health." Boards from before the site
kept its own ticks are typed out by Claude; the training on them is written as a
plain list, a .txt file on a 📸 Barn Board Archive task named "Training from the boards: ...":

    WEEK 2026-12-06
    Fri Hugo: Ride with Clara [90] "W/T/C"; PEMF

This files each item as one completed entry, dated that day, like the entries
already made from the boards. While the list's task is "to process" it is read
again every few minutes; once it's marked processed it is left alone.

* Anything already in the log is linked, not written twice.
* Only the kinds of work in KINDS are accepted. Health never comes through here:
  a line it doesn't know is skipped and named in the server log.
* Nothing is ever changed or deleted, and an entry someone deletes stays deleted.
"""
import hashlib
import logging
import re
import threading
import time
from datetime import date, timedelta

from requests import get as _download

import training_log as L
from clickup_live import BASE, HTTP_TIMEOUT, _session
from horse_week import _db as _week_db
from today_list import _now

log = logging.getLogger("board-log")
ARCHIVE_ID = "901716447005"
NAME = "Training from the boards"
BEFORE = "2026-12-13"       # boards from this week on are already in the log
PAUSE = 1.5                 # seconds between new entries; ClickUp allows 100 calls a minute for the whole site
EVERY_SECONDS = 600
DAYS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"]

HIND, MANE, TAIL = "abfb7038-b949-47f3-8b61-1ae8108912ef", "88254724-1d2a-4359-9e32-7415b79ce781", "7123a512-8fa7-475d-ba7c-b59d9894942c"
GAME, HAND = "548a477d-ad3f-4a22-bc3f-2e5adf40f2f1", "cf5bfbe4-61ec-4553-a6e6-a0c6869ccd2a"
RIDE, BATH = "ce2fb3a3-049e-42ef-9ea6-fa7cb66e70a1", "e8546469-4b37-45fb-b247-8b2613686908"
# What the site's own ticks have no type for. None = filed with the type left blank.
KINDS = {"walk ride": RIDE, "walk": None, "groundwork": HAND, "ponied": HAND, "rest day": "4f17e741-9c0c-4d36-af18-e4a8a38de25a",
         "butt wash": HIND, "leg + tail wash": HIND, "leg wash": BATH, "leg + face wash": BATH, "rinse": BATH, "tail wash": TAIL,
         "tail care": TAIL, "mane trim": MANE, "mane care": None, "clipping": None, "groom": None,
         "balance pads": "5c811290-6faf-41ab-a0fa-83aa41130058"}
KNOWN = {"poles", "ride", "red light", "pemf", "training ride", "lesson", "turnout (track)", "turnout (indoor recess)", "turnout (outdoor arena)", "turnout (round pen)", "bath", "hand walk",
         "trail ride", "bemer", "desensitizing", "deep groom", "manners", "driving", "mounting block game", "massage", "lunging",
         "targeting game", "space game", "liberty", "jumping", "pessoa"} | set(KINDS)
ITEM = re.compile(r"""^(?P<what>[^\["“]+?)(?:\s*\[(?P<mins>\d+)\])?(?:\s*["“”](?P<note>[^"“”]*)["“”])?$""")


def parse(text):
    """-> ([item], [line that can't be used])"""
    out, bad, week, seen = [], [], None, {}
    for line in (l.strip() for l in (text or "").splitlines()):
        m = re.match(r"WEEK (\d{4}-\d\d-\d\d)$", line)
        if m:
            week = date.fromisoformat(m[1])
            if week.weekday() != 6:
                bad.append(line)
                week = None
            continue
        m = re.match(r"(Sun|Mon|Tue|Wed|Thu|Fri|Sat) (\w+): (.+)$", line)
        if not m:
            continue
        if not week or m[2] not in L.ANIMALS:
            bad.append(line)
            continue
        day = (week + timedelta(days=DAYS.index(m[1]))).isoformat()
        for part in re.split(r";\s*(?=(?:[^\"“”]*[\"“”][^\"“”]*[\"“”])*[^\"“”]*$)", m[3]):
            i = ITEM.match(part.strip())
            what, _, rider = (i["what"].strip() if i else "").partition(" with ")
            if not i or what.lower() not in KNOWN or (rider and rider not in L.RIDERS) or day >= BEFORE:
                bad.append(f"{day} {m[2]}: {part.strip()}")
                continue
            title = f"{what} with {rider}" if rider else what
            n = seen[(day, m[2], title)] = seen.get((day, m[2], title), 0) + 1
            key = hashlib.sha1(f"{day}|{m[2]}|{title}|{n}".encode()).hexdigest()[:10]
            sort, option = L.sort_of(what)
            if what.lower() in KINDS:
                option = KINDS[what.lower()]
            out.append({"src": key, "horse": m[2], "day": day, "week": week, "title": title, "rider": rider or None, "option": option,
                        "sort": L._same_as(what), "mins": int(i["mins"]) if i["mins"] else None, "note": i["note"]})
    return out, bad


def _mark(key):
    return f"board line {key}"


def _find(w, entries, taken):
    """The entry this already is, if any. Another rider's entry, or one already matched, is a different session."""
    for e in entries:
        if _mark(w["src"]) in e["text"]:
            return e["id"]
    same = [e for e in entries if e["id"] not in taken and _mark("") not in e["text"]
            and (e["horse"], e["day"], e["sort"]) == (w["horse"], w["day"], w["sort"])]
    who = re.compile(r"\bwith " + re.escape(w["rider"]) + r"\b", re.I) if w["rider"] else None
    named = next((e for e in same if who and who.search(e["title"])), None)
    plain = next((e for e in same if not who or not re.search(r"\bwith \w", e["title"])), None)
    return (named or plain or {}).get("id")


def _create(session, w, board):
    end = w["week"] + timedelta(days=6)
    span = f"Sun {w['week'].month}/{w['week'].day} – Sat {end.month}/{end.day}, {end.year}"
    said = ", ".join(x for x in (f"{w['mins']} min" if w["mins"] else "", w["note"]) if x)
    lines = [f'Board: "{said}".'] if said else []
    lines.append(f"Source: Barn Board: {span}" + (f" (https://app.clickup.com/t/{board})" if board else "") + f". ({_mark(w['src'])})")
    fields = [{"id": L.F_ANIMAL, "value": L.ANIMALS[w["horse"]]}]
    if w["option"]:
        fields.append({"id": L.F_TYPE, "value": w["option"]})
    if w["rider"]:
        fields.append({"id": L.F_RIDER, "value": L.RIDERS[w["rider"]]})
    fields += [{"id": f, "value": v} for f, v in L._chip_fields(session, {"mins": w["mins"], "spec": [], "field": "area"}) if v]
    r = session.post(f"{BASE}/list/{L.LIST_ID}/task", timeout=HTTP_TIMEOUT, json={
        "name": f"{w['horse']}: {w['title']}", "status": L.tasks_live._statuses(session, L.LIST_ID)[1],
        "due_date": L.tasks_live._day_ms(date.fromisoformat(w["day"])), "due_date_time": False,
        "markdown_content": "\n\n".join(lines), "custom_fields": fields})
    r.raise_for_status()
    return r.json()["id"]


def _lists(session, task_id):
    """The .txt lists attached to a task. The files sit on ClickUp's file host, which never gets our key."""
    r = session.get(f"{BASE}/task/{task_id}", timeout=HTTP_TIMEOUT)
    r.raise_for_status()
    out = []
    for a in r.json().get("attachments") or []:
        url = a.get("url_w_query") or a.get("url") or ""       # private files: only the signed link opens, once
        if (a.get("title") or "").lower().endswith(".txt") and re.match(r"https://[\w.-]+\.(clickup-attachments|clickup)\.com/", url):
            f = _download(url, timeout=HTTP_TIMEOUT)
            f.raise_for_status()
            text = f.content.decode("utf-8-sig")
            if not text.lstrip().startswith("WEEK "):       # a sign-in page instead of the file
                raise ValueError(f"{a['title']} didn't come through as a list")
            out.append(text)
    return out


def _archive(session):
    """-> (texts of lists still to process, {first day of a week: its board's task id})"""
    texts, boards, page = [], {}, 0
    while True:
        r = session.get(f"{BASE}/list/{ARCHIVE_ID}/task", timeout=HTTP_TIMEOUT, params={"include_closed": "true", "page": page})
        r.raise_for_status()
        body = r.json()
        for t in body["tasks"]:
            name = t.get("name") or ""
            if name.startswith(NAME) and (t.get("status") or {}).get("status", "").lower() == "to process":
                texts += _lists(session, t["id"])
            elif name.startswith("Barn Board:") and t.get("start_date"):
                boards[L.datetime.fromtimestamp(int(t["start_date"]) / 1000, L.BARN_TZ).date()] = t["id"]
        if body.get("last_page", True) or not body["tasks"]:
            return texts, boards
        page += 1


def sync_once(session=None, pause=PAUSE):
    session = session or _session()
    did = {"written": 0, "linked": 0, "skipped": 0}
    texts, boards = _archive(session)
    con = _week_db()
    try:
        con.execute("CREATE TABLE IF NOT EXISTS board_log (src TEXT PRIMARY KEY, task_id TEXT NOT NULL, made INTEGER NOT NULL, at TEXT NOT NULL)")
        for text in texts:
            items, bad = parse(text)
            did["skipped"] += len(bad)
            for line in bad:
                log.warning("board line not used: %s", line)
            done = {r["src"] for r in con.execute("SELECT src FROM board_log")}
            new = [w for w in items if w["src"] not in done]
            for week in sorted({w["week"] for w in new}, reverse=True):
                todo = [w for w in new if w["week"] == week]
                entries = L._entries(session, [w["day"] for w in todo])     # raises if the log can't be read: nothing is written
                taken = {r["task_id"] for r in con.execute("SELECT task_id FROM board_log")}
                for w in todo:
                    tid, made = _find(w, entries, taken), 0
                    if not tid:
                        tid, made = _create(session, w, boards.get(week)), 1
                        time.sleep(pause)
                    taken.add(tid)
                    con.execute("INSERT OR IGNORE INTO board_log VALUES (?,?,?,?)", (w["src"], tid, made, _now()))
                    con.commit()
                    did["written" if made else "linked"] += 1
        return did
    finally:
        con.close()


def _loop():
    time.sleep(300)             # after a restart everything else reads ClickUp first
    while True:
        try:
            did = sync_once()
            if any(did.values()):
                log.info("board log: %s", did)
        except Exception as exc:
            log.warning("boards not filed, will carry on where it stopped: %s", exc)
        time.sleep(EVERY_SECONDS)


def start():
    if L.on():
        threading.Thread(target=_loop, name="board-log", daemon=True).start()
