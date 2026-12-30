"""
Barn ticks -> 🏇 Training Log, by themselves.

Meghann (2026-12-23): rides, body work and ground work ticked on the site go to
the Training Log without her approval, so the weekly barn board only has to
verify them. This is the one exception to approvals.py. The Horse Health Log is
never written here.

What is written: ticks in "The horses' week" (goals, extras, every-horse month goals,
and picks that name a horse and a kind of work), plus walks on "Today at the
barn". One completed task per horse per session, named and filled in like the
ones from the barn board ("DeNozzo: Lesson with Sydney").

How it stays clean:
* A tick waits GRACE_MINUTES first, so a mis-tap that's undone is never written.
* The log is read before anything is written. If the session is already there,
  the tick is linked to it instead. If the log can't be read, nothing is written.
* The rider is only filled in when someone said who rode; who ticked is in the text.
* Minutes, areas and pads tapped on the site fill the log's Duration, Area and Pads fields,
  so time by type of work can be added up later, and go in front of the note for reading.
  Choices are matched by name in ClickUp (_choices); one that isn't there is only in the text.
* A note on a tick goes at the top of its entry. Added or changed later, only the
  note changes; everything else in the entry stays as it is. Its photos, videos and
  PDFs (note_files.py) are attached to the entry.
* Undoing a tick later removes the entry (to ClickUp's trash) only if this
  module made it and nobody has touched it since.

TRAINING_AUTOLOG=0 switches it off.
"""
import json
import logging
import os
import re
import threading
import time
from datetime import date, datetime, timedelta, timezone

import horse_week as W
import note_files
import tasks_live
import today_list
from clickup_live import BASE, HTTP_TIMEOUT, TOKEN, _session
from today_list import BARN_TZ, _now, barn_today

log = logging.getLogger("training-log")
LIST_ID = tasks_live.TRAINING_LIST_ID
GRACE_MINUTES = int(os.environ.get("TRAINING_AUTOLOG_GRACE", "10"))
EVERY_SECONDS = 120
START = "2026-12-20"        # nothing ticked before this week is ever sent
DAYS_BACK = 8

F_ANIMAL = "5d51bbad-2a7b-4179-94d8-b9440b8f4922"
F_RIDER = "c766d5be-6979-487d-82c8-be2bf01e7a30"
F_TYPE = "b205cbb7-c47b-4afc-bd0b-dde2c94f9108"
ANIMALS = {
    "Hugo": "a8dda4d5-22a1-44e9-9d9e-b067f3afe9ca", "Qu": "5f6de970-6a5d-4a96-8aef-bc296282c914",
    "Dahlia": "e8515060-873c-4b94-b555-15ac0dfa1330", "Mickey": "35c12c6e-13ac-46a4-9207-f48210247aa9",
    "Avelin": "25ddec94-8823-471c-b288-264a7c03addd", "Ulyssa": "f3ce1e9f-6832-4184-9117-b4d53c02cc2f",
    "Tammy": "d276c70f-ebeb-427f-a577-7ea88d7d4671", "Linka": "76d86ad2-1a00-4392-86d3-70fb20bf0803",
    "Stendahl": "da84746d-52e6-43b0-b055-4e7ab66b0868", "Ratatouille": "5a526a08-2ce2-4c90-8200-2367a53ece0e",
    "DeNozzo": "abb5fcd8-d5d8-4e25-8f65-95d9009d0e89",
}
RIDERS = {
    "Sydney": "957b55d3-f22c-406c-b33b-093da125ec1a", "Clara": "9f0d2325-8b6c-4234-9792-5bbfd38369a8",
    "Maddie": "4ba10f2e-43eb-4586-a5bf-236718918550", "Meghann": "60fcfb64-af30-4848-bc72-c6d764cd3761",
    "Jennifer": "2a1ff731-055d-4aa9-a866-6d198ef8057a", "Kim": "be0b9dce-a5b9-41cb-a9aa-0613eb8f2536",
    "Pat": "602069d4-9da5-4518-9f3e-3ba3cca6eb8b", "Harriette": "df1c8ab4-9692-4309-9c9e-5ae6f9c039ee",
    "Kari": "0d4f578e-fbe9-49c6-a43d-a52faf6b4e56", "Friends": "b96c6c24-111a-4e93-b6fc-31c1a4dbd055",
}
# (words, sort of session, 📋 Training Type option). First match wins; no match = type left blank.
SORTS = [
    (r"\bhand ?walk", "walk", "cf5bfbe4-61ec-4553-a6e6-a0c6869ccd2a"),
    (r"\bwalk\b", "walk", None),                      # in hand or ridden: not said, so not guessed
    (r"\bpoles?\b|cavaletti", "poles", "cf5bfbe4-61ec-4553-a6e6-a0c6869ccd2a"),
    (r"desensiti", "desensitizing", "25593a61-ad79-48df-a22e-3b4bdb691142"),
    (r"trailer|trailering", "trailer", "89093256-2e81-4980-8475-19c2131bd847"),
    (r"\blung", "lunge", "061314b2-f73a-4ca6-840f-dc1624a062cc"),
    (r"liberty", "liberty", "93c66caf-76e5-4b2d-8b14-92b1b3e42132"),
    (r"\bgame", "game", "548a477d-ad3f-4a22-bc3f-2e5adf40f2f1"),
    (r"bemer", "bemer", "14086aee-a313-42db-b812-1ddd5d6e6843"),
    (r"red ?light", "redlight", "2f2d738e-9b56-471e-a123-014dd2d6a480"),
    (r"pemf", "pemf", "4648532a-3e4e-4eb3-a8bc-6d4a5ff09193"),
    (r"bom[- ]?bom", "bombom", "a77f8ffa-c5d0-41f1-822f-3262d24ea16a"),     # percussive massage gun
    (r"massage|stretch", "massage", "9dc19344-be3a-406e-ba65-88df6aaffb1e"),
    (r"squish|balance pad|sure ?foot", "pads", None),
    (r"\blesson\b", "lesson", "3360c35a-45c1-4e2b-adac-16ad6a313aae"),
    (r"\btrain(ing|er)\b", "training", "3ec96de4-200c-437d-8bd5-9b8bcbae64e1"),
    (r"\bdriv", "drive", "8ead01f3-f48e-48d5-815f-3478851aaf31"),
    (r"\btrail\b", "ride", "50ad9618-1e2f-4862-b24b-12e3290fa653"),
    (r"\bchiro", "chiro", "a7eeeafb-7606-49e8-a301-7f3393e152d9"),
    (r"\bturn ?out", "turnout", "dcce5d8d-2574-40a6-9e02-c043b98523c5"),
    (r"\bbath", "bath", "e8546469-4b37-45fb-b247-8b2613686908"),
    (r"\bdeep groom", "groom", "431e54d5-5bf3-447d-9a34-f2538bba147a"),
    (r"\bpessoa", "pessoa", "d9f5f7f5-46bf-4673-8f18-6b6002b0808b"),
    (r"\bmanners", "manners", "f7c560df-007f-42e7-b21c-45d531954995"),
    (r"\bjump", "ride", "0ab6bf5b-04fa-4d8a-9bec-a334bbb96497"),
    (r"\b(ride|riding|rode)\b", "ride", "ce2fb3a3-049e-42ef-9ea6-fa7cb66e70a1"),
]


def sort_of(title):
    for rx, sort, option in SORTS:
        if re.search(rx, title or "", re.I):
            return sort, option
    return None, None


def _same_as(title):
    """What two entries must share to be the same session."""
    return sort_of(title)[0] or re.sub(r" with .*", "", title.strip().lower())


def _db():
    con = W._db()
    con.execute("""CREATE TABLE IF NOT EXISTS hw_log (src TEXT PRIMARY KEY, task_id TEXT NOT NULL,
                   made INTEGER NOT NULL, at TEXT NOT NULL)""")
    return con


# ------------------------------------------------------------------ what was ticked
def _title(label, rider, kind):
    label = re.sub(r"^targeted ", "", label.strip(), flags=re.I)
    label = label[:1].upper() + label[1:]
    return f"{label} with {rider}" if rider and kind in "rg" and " with " not in label else label


def wanted(con):
    """Every live tick that belongs in the log: {src: {horse, day, title, sort, ...}}."""
    first = max(START, (barn_today() - timedelta(days=DAYS_BACK)).isoformat())
    out = {}

    def add(src, horse, day, at, label, kind, rider, who, detail=None, note=None, row=None):
        chips = None
        if row and (row["mins"] or row["spec"]):
            chips = json.dumps({"mins": row["mins"], "spec": [x for x in (row["spec"] or "").split(", ") if x],
                                "field": "pads" if sort_of(label)[0] == "pads" else "area"})
            note = ". ".join(x for x in (W.detail_of(row), note) if x)
        sort, option = sort_of(label)
        if horse in ANIMALS and (sort or src.startswith("extra")):
            out[src] = {"src": src, "horse": horse, "day": day, "at": at, "sort": _same_as(label), "option": option, "kind": kind,
                        "title": _title(label, rider, kind), "rider": rider, "who": who, "detail": detail, "note": note, "chips": chips}

    for r in con.execute("""SELECT t.*, g.horse, g.label, g.kind FROM hw_ticks t JOIN hw_goals g ON g.id = t.goal_id
                            WHERE t.undone_at IS NULL AND t.day >= ? ORDER BY t.id""", (first,)):
        add(f"tick:{r['id']}", r["horse"], r["day"], r["at"], r["label"], r["kind"], r["rider"], r["who"],
            r["label"] if re.match("targeted", r["label"], re.I) else None, r["note"], r)
    for r in con.execute("SELECT * FROM hw_extras WHERE undone_at IS NULL AND day >= ? ORDER BY id", (first,)):
        add(f"extra:{r['id']}", r["horse"], r["day"], r["at"], r["what"], r["kind"], r["rider"], r["who"], note=r["note"], row=r)
    for r in con.execute("""SELECT t.*, m.title FROM hw_month_ticks t JOIN hw_month m ON m.id = t.month_id
                            WHERE t.undone_at IS NULL ORDER BY t.id"""):
        day = _barn_day(r["at"])
        if day >= first:
            add(f"month:{r['id']}", r["horse"], day, r["at"], r["title"], "g", None, r["who"])
    for r in con.execute("SELECT * FROM hw_picks WHERE done_day >= ? AND horse IS NOT NULL", (first,)):
        if W.kind_of(r["text"]) != "o":
            # Picks have no tick time of their own; the grace period runs from when we first see it.
            add(f"pick:{r['id']}", r["horse"], r["done_day"], None, r["text"], "g", None, r["done_by"])
    today = today_list._db()
    for r in today.execute("""SELECT t.id, t.day, t.who, t.at, i.horse, i.text FROM today_ticks t JOIN today_items i ON i.id = t.item_id
                              WHERE t.undone_at IS NULL AND t.day >= ? AND i.text LIKE '%walk%' ORDER BY t.id""", (first,)):
        add(f"today:{r['id']}", r["horse"], r["day"], r["at"], r["text"].split(",")[0], "g", None, r["who"])
    today.close()
    return out


def _utc(at):
    d = datetime.fromisoformat(at.replace("Z", "+00:00"))
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def _barn_day(at):
    return _utc(at).astimezone(BARN_TZ).date().isoformat()


# ------------------------------------------------------------------ ClickUp
def _entries(session, days):
    """Log entries on those days, every status. Raises if ClickUp can't be read."""
    lo = date.fromisoformat(min(days))
    hi = date.fromisoformat(max(days)) + timedelta(days=1)
    names = {v: k for k, v in ANIMALS.items()}
    out, page = [], 0
    while True:
        r = session.get(f"{BASE}/list/{LIST_ID}/task", timeout=HTTP_TIMEOUT, params={
            "include_closed": "true", "subtasks": "true", "page": page,
            "due_date_gt": tasks_live._day_ms(lo) - 1, "due_date_lt": tasks_live._day_ms(hi)})
        r.raise_for_status()
        body = r.json()
        for t in body["tasks"]:
            name = t.get("name") or ""
            horse, _, title = name.partition(":")
            if horse not in ANIMALS:
                f = next((f for f in t.get("custom_fields") or [] if f.get("id") == F_ANIMAL), {})
                opts = (f.get("type_config") or {}).get("options") or []
                v = f.get("value")
                v = v if isinstance(v, str) else next((o["id"] for o in opts if o.get("orderindex") == v), None)
                horse, title = names.get(v), name
            if horse and t.get("due_date"):
                out.append({"id": t["id"], "horse": horse, "title": title.strip(), "sort": _same_as(title),
                            "day": datetime.fromtimestamp(int(t["due_date"]) / 1000, BARN_TZ).date().isoformat(),
                            "text": t.get("text_content") or t.get("description") or ""})
        if body.get("last_page", True) or not body["tasks"]:
            return out
        page += 1


def _mark(src):
    return f"site tick {src}"


def _find(w, entries, taken):
    """The entry this tick is already in, if any."""
    for e in entries:
        if re.search(re.escape(_mark(w["src"])) + r"\b", e["text"]):
            return e["id"]
    same = [e for e in entries if e["horse"] == w["horse"] and e["day"] == w["day"] and e["sort"] == w["sort"]]
    if w["sort"] == "walk":                 # ticked on both lists: one walk
        return same[0]["id"] if same else None
    free = [e for e in same if e["id"] not in taken]
    who = re.compile(r"\bwith " + re.escape(w["rider"]) + r"\b", re.I) if w["rider"] else None
    named = next((e for e in free if who and who.search(e["title"])), None)
    # An entry naming someone else is a different ride.
    plain = next((e for e in free if not who or not re.search(r"\bwith \w", e["title"])), None)
    return (named or plain or {}).get("id")


def _create(session, w):
    d = date.fromisoformat(w["day"])
    lines = [x for x in (w["note"], w["detail"] and w["detail"] + ".") if x]
    lines.append(f"Source: ticked on the Keystone Barn site{' by ' + w['who'] if w['who'] else ''}, "
                 f"for {d.strftime('%a %b')} {d.day}, {d.year}. Not checked against the barn board yet. ({_mark(w['src'])})")
    fields = [{"id": F_ANIMAL, "value": ANIMALS[w["horse"]]}]
    if w["option"]:
        fields.append({"id": F_TYPE, "value": w["option"]})
    if w["rider"] in RIDERS:
        fields.append({"id": F_RIDER, "value": RIDERS[w["rider"]]})
    if w["sort"] == "pads" and "training type" in _choices(session):
        fields += [{"id": F_TYPE, "value": v} for k, v in _choices(session)["training type"][1].items() if "squishy" in k]
    if w["chips"]:
        fields += [{"id": f, "value": v} for f, v in _chip_fields(session, json.loads(w["chips"])) if v]
    r = session.post(f"{BASE}/list/{LIST_ID}/task", timeout=HTTP_TIMEOUT, json={
        "name": f"{w['horse']}: {w['title']}", "status": tasks_live._statuses(session, LIST_ID)[1],
        "due_date": tasks_live._day_ms(d), "due_date_time": False,
        "markdown_content": "\n\n".join(lines), "custom_fields": fields})
    r.raise_for_status()
    return r.json()["id"]


def _put_note(session, task_id, old, new):
    """Put a tick's note at the top of its entry, replacing its earlier wording. Returns when the entry was saved."""
    r = session.get(f"{BASE}/task/{task_id}", timeout=HTTP_TIMEOUT, params={"include_markdown_description": "true"})
    if r.status_code == 404:
        return None
    r.raise_for_status()
    t = r.json()
    text = t.get("markdown_description") or t.get("description") or ""
    if new and new in (t.get("text_content") or "") + text and not (old and old in text and old not in new):
        return None
    if old and old in text:
        text = text.replace(old, new or "", 1).strip()
    elif new:
        text = f"{new}\n\n{text}".strip()
    else:
        return None
    r = session.put(f"{BASE}/task/{task_id}", timeout=HTTP_TIMEOUT, json={"markdown_content": text})
    r.raise_for_status()
    return int(r.json().get("date_updated") or 0) or None


_fields = {"at": 0.0, "got": {}}


def _choices(session):
    """{field name: (id, {option name: option id})} for the log's pick-from-a-list fields."""
    if time.time() - _fields["at"] > 600:
        r = session.get(f"{BASE}/list/{LIST_ID}/field", timeout=HTTP_TIMEOUT)
        r.raise_for_status()                # can't be read: the whole round waits, so no time is lost
        _fields.update(at=time.time(), got={
            f["name"].strip().lower(): (f["id"], {(o.get("name") or o.get("label") or "").strip().lower(): o["id"]
                                                  for o in (f.get("type_config") or {}).get("options") or []})
            for f in r.json()["fields"]})
        for f in r.json()["fields"]:
            name = f["name"].strip().lower()
            shown = [o["label"].strip() for o in (f.get("type_config") or {}).get("options") or [] if o.get("label") and "," not in o["label"]]
            if name in W.CHOICES and shown:
                W.CHOICES[name] = shown         # the site offers what ClickUp has
    return _fields["got"]


def _chip_fields(session, chips):
    """[(field id, value or None)] for {"mins", "spec"}."""
    got, out = _choices(session), []
    for name, picked, many in (("duration", [f"{chips['mins']} min"] if chips["mins"] else [], False),
                               *((n, chips["spec"] if chips["field"] == n else [], True) for n in ("area", "pads"))):
        if name in got:
            fid, options = got[name]
            ids = [options[x.lower()] for x in picked if x.lower() in options]
            out.append((fid, (ids if many else ids[0]) if ids else None))
    return out


def _put_chips(session, task_id, old, new, blank_only):
    """Taps changed after the entry was written. An entry the site didn't make only gets its empty fields filled."""
    none = {"mins": None, "spec": [], "field": "area"}
    had = dict(_chip_fields(session, json.loads(old) if old else none))
    want = {f: v for f, v in _chip_fields(session, json.loads(new) if new else none) if v != had[f]}
    if not want:
        return
    r = session.get(f"{BASE}/task/{task_id}", timeout=HTTP_TIMEOUT)
    if r.status_code == 404:
        return
    r.raise_for_status()
    full = {f["id"] for f in r.json().get("custom_fields") or [] if f.get("value") not in (None, "", [])}
    for fid, value in want.items():
        url = f"{BASE}/task/{task_id}/field/{fid}"
        if fid in full:
            if blank_only:
                continue
            session.delete(url, timeout=HTTP_TIMEOUT).raise_for_status()
        if value:
            session.post(url, timeout=HTTP_TIMEOUT, json={"value": value}).raise_for_status()


def _remove(session, task_id, seen=None):
    """Trash an entry this module made, unless someone has worked on it since. True if it's gone."""
    r = session.get(f"{BASE}/task/{task_id}", timeout=HTTP_TIMEOUT)
    if r.status_code == 404:
        return True
    r.raise_for_status()
    t = r.json()
    if int(t.get("date_updated") or 0) - max(int(t.get("date_created") or 0), seen or 0) > 60_000:
        log.info("training log: %s was edited, left alone after its tick was undone", task_id)
        return False
    session.delete(f"{BASE}/task/{task_id}", timeout=HTTP_TIMEOUT).raise_for_status()
    return True


def _forget(con, task_id):
    """A deleted entry leaves the site now, not when History next reads everything (hours later)."""
    con.execute("INSERT OR IGNORE INTO hw_gone VALUES (?,?)", (task_id, _now()))
    import history_live
    history_live.HISTORY.drop(task_id)


_seen = {}


def sync_once(session=None, now=None):
    now = now or datetime.now(timezone.utc)
    con = _db()
    try:
        want = wanted(con)
        links = {r["src"]: dict(r) for r in con.execute("SELECT * FROM hw_log")}
        gone = [l for s, l in links.items() if s not in want and _still_recent(l, now) and _undone(con, s)]
        for w in want.values():
            w["at"] = w["at"] or _seen.setdefault(w["src"], now.isoformat())
        new = [w for s, w in want.items() if s not in links and now - _utc(w["at"]) >= timedelta(minutes=GRACE_MINUTES)]
        if not new and not gone and not _stale_notes(want, links) and not note_files.pending(set(want) & set(links)):
            return {"written": 0, "linked": 0, "removed": 0}
        session = session or _session()
        did = {"written": 0, "linked": 0, "removed": 0}
        for l in gone:
            shared = con.execute("SELECT 1 FROM hw_log WHERE task_id=? AND src<>?", (l["task_id"], l["src"])).fetchone()
            if l["made"] and not shared:
                if _remove(session, l["task_id"], l["seen"]):
                    _forget(con, l["task_id"])
                did["removed"] += 1
            elif l["made"]:
                con.execute("UPDATE hw_log SET made=1 WHERE task_id=?", (l["task_id"],))
            con.execute("DELETE FROM hw_log WHERE src=?", (l["src"],))
            con.commit()
        if new:
            entries = _entries(session, [w["day"] for w in new])
            taken = {r["task_id"] for r in con.execute("SELECT task_id FROM hw_log")}
            for w in new:
                tid, made = _find(w, entries, taken), 0
                if not tid:
                    tid, made = _create(session, w), 1
                    entries.append({"id": tid, "horse": w["horse"], "day": w["day"], "title": w["title"], "sort": w["sort"], "text": ""})
                taken.add(tid)
                con.execute("INSERT INTO hw_log (src,task_id,made,at,noted,chips) VALUES (?,?,?,?,?,?)",
                            (w["src"], tid, made, _now(), *((w["note"], w["chips"]) if made else (None, None))))
                con.commit()
                did["written" if made else "linked"] += 1
        for w, l in _stale_notes(want, {r["src"]: dict(r) for r in con.execute("SELECT * FROM hw_log")}):
            if l["chips"] != w["chips"]:
                _put_chips(session, l["task_id"], l["chips"], w["chips"], blank_only=not l["made"])
            seen = _put_note(session, l["task_id"], l["noted"], w["note"])
            con.execute("UPDATE hw_log SET noted=?, chips=? WHERE src=?", (w["note"], w["chips"], w["src"]))
            if seen:
                con.execute("UPDATE hw_log SET seen=? WHERE task_id=?", (seen, l["task_id"]))
            con.commit()
        # Photos, videos and PDFs last: a slow or failed one holds nothing else up, and is tried again.
        links = {r["src"]: r["task_id"] for r in con.execute("SELECT src, task_id FROM hw_log")}
        for src in sorted(note_files.pending(set(want) & set(links))):
            if note_files.deliver(session, src, links[src]):
                r = session.get(f"{BASE}/task/{links[src]}", timeout=HTTP_TIMEOUT)      # our own change, not someone's edit
                r.raise_for_status()
                con.execute("UPDATE hw_log SET seen=? WHERE task_id=?", (int(r.json().get("date_updated") or 0), links[src]))
                con.commit()
        return did
    finally:
        con.close()


def _stale_notes(want, links):
    """Ticks already in the log whose note was added or changed since."""
    return [(w, links[s]) for s, w in want.items() if s in links and (w["note"] or "") != (links[s]["noted"] or "")]


def _still_recent(link, now):
    return now - _utc(link["at"]) < timedelta(days=DAYS_BACK)


def _undone(con, src):
    """Only a real undo removes an entry, never a tick that's merely old or whose goal was edited."""
    kind, rid = src.split(":")
    if kind == "today":
        t = today_list._db()
        r = t.execute("SELECT undone_at FROM today_ticks WHERE id=?", (rid,)).fetchone()
        t.close()
        return bool(r and r["undone_at"])
    if kind == "pick":
        r = con.execute("SELECT done_day FROM hw_picks WHERE id=?", (rid,)).fetchone()
        return bool(r and not r["done_day"])
    table = {"tick": "hw_ticks", "month": "hw_month_ticks", "extra": "hw_extras"}[kind]
    r = con.execute(f"SELECT undone_at FROM {table} WHERE id=?", (rid,)).fetchone()
    return bool(r and r["undone_at"])


def _loop():
    time.sleep(20)
    try:
        _choices(_session())
    except Exception as exc:
        log.warning("area and pad choices not read yet: %s", exc)
    time.sleep(70)
    while True:
        try:
            _choices(_session())
            did = sync_once()
            if any(did.values()):
                log.info("training log: %s", did)
        except Exception as exc:
            log.warning("training log not updated, will retry: %s", exc)
        try:
            import barn_notes
            barn_notes.send_files()
        except Exception as exc:
            log.warning("observation photos not sent, will retry: %s", exc)
        time.sleep(EVERY_SECONDS)


def on():
    return bool(TOKEN) and os.environ.get("TRAINING_AUTOLOG", "1") != "0"


def start():
    if on():
        threading.Thread(target=_loop, name="training-log", daemon=True).start()
