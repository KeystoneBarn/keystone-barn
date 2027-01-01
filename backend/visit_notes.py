"""
Visit notes -> the visit's own ClickUp task, by themselves (Meghann, 2027-01-01).

Once someone saves a note on a visit page, the notes and ticks are copied into the
DESCRIPTION of that 🏥Appointment task, never a comment: one section at the bottom,

    ## Visit notes from the barn site
    ...
    (visit page appt-<task id>, kept up to date by the barn site)

About 10 minutes after the last change, and again in the same place whenever the
notes change, so nothing is ever there twice. The prep above it is left alone, and
the visit's status is never touched.

  * The site skips this section when it builds the page and the History card
    (strip), or the notes would show twice.
  * If someone edits the section in ClickUp, their words win: from then on only
    new notes are added below.
  * A task changed in the last few minutes waits, so nobody's typing is overwritten.
  * ClickUp down: tried again every 2 minutes.
  * Each item's wording is kept here (cl_items), so notes survive a reworded prep.
"""
import logging
import os
import re
import threading
import time
from datetime import datetime
from zoneinfo import ZoneInfo

from clickup_live import BASE, HTTP_TIMEOUT, TOKEN, _session

log = logging.getLogger("visit_notes")

HEADING = "Visit notes from the barn site"
GRACE_SECONDS = 600
QUIET_SECONDS = 180          # leave a task someone just edited
EVERY_SECONDS = 120
BARN_TZ = ZoneInfo("America/Chicago")
# Visits whose last note is older than this stay as they are.
SINCE = datetime(2026, 12, 30, tzinfo=BARN_TZ).timestamp()

_HEAD = re.compile(r"^\s{0,3}#{1,4}\s+\W*" + re.escape(HEADING) + r"\W*$", re.I)
_END = re.compile(r"\(visit page appt-\w+, kept up to date", re.I)
_H2 = re.compile(r"^\s{0,3}#{1,2}\s+\S")
_URL = re.compile(r"https?://\S+")
_sync_lock = threading.Lock()


# ------------------------------------------------------------------ the section
def split(md):
    """-> (before, section or None, after). It ends at its last line, or, if that was
    deleted, at the next big heading."""
    lines = (md or "").splitlines()
    at = next((i for i, l in enumerate(lines) if _HEAD.match(l)), None)
    if at is None:
        return md or "", None, ""
    nxt = next((i for i in range(at + 1, len(lines)) if _H2.match(lines[i])), len(lines))
    end = next((i + 1 for i in range(at + 1, nxt) if _END.search(lines[i])), nxt)
    return "\n".join(lines[:at]), "\n".join(lines[at:end]), "\n".join(lines[end:])


def strip(md):
    """A visit's description without the copied notes."""
    before, section, after = split(md)
    return md or "" if section is None else f"{before.rstrip()}\n\n{after.strip()}".strip()


def _same(text):
    """Only the words: ClickUp changes spacing, bullets and escapes when it saves."""
    return re.sub(r"[\W_]+", "", text or "").lower()


def _esc(text):
    """Typed text as plain words: nothing in it turns into formatting."""
    out, at = [], 0
    for m in _URL.finditer(text):
        out += [re.sub(r"([\\`*_\[\]<>~|])", r"\\\1", text[at:m.start()]), m.group(0)]
        at = m.end()
    out.append(re.sub(r"([\\`*_\[\]<>~|])", r"\\\1", text[at:]))
    return re.sub(r"^(\s*)([#+\-]|\d+[.)])(?=\s)", r"\1\\\2", "".join(out))


def _when(ts):
    d = datetime.fromtimestamp(ts, BARN_TZ)
    return f"{d:%b} {d.day}"


def _bullet(n, indent="", lead=""):
    lines = [l.strip() for l in n["text"].splitlines() if l.strip()]
    lines[-1:] = [lines[-1] + "\0"]
    out = [f"{indent}* {lead}{_esc(lines[0])}"] + [f"{indent}    * {_esc(l)}" for l in lines[1:]]
    return [l.replace("\0", f" ({n['who']}, {_when(n['at'])})") for l in out]


def _plain(title):
    return _esc(re.sub(r"\*\*", "", title or "").strip())


def build(task_id, seed, checks, notes, items):
    """The whole section, word for word from the site."""
    by, twice = {}, set()
    for n in notes:
        key = (n["item_id"], n["who"], _same(n["text"]) or n["text"])
        if key not in twice:                 # the same note saved by a double tap
            by.setdefault(n["item_id"], []).append(n)
        twice.add(key)
    groups, shown, left = [], set(), []
    for g in seed.get("groups") or []:
        rows = []
        for it in g["items"]:
            shown.add(it["id"])
            c, ns = checks.get(it["id"]), by.get(it["id"]) or []
            if not c and not ns:
                left.append(it["title"])
            elif ns or c["who"] != "ClickUp":
                rows.append((it["title"], c, ns))
        groups.append((g.get("name") or "Checklist", rows))
    gone = {}                  # the prep was reworded since: still her notes
    for iid in list(dict.fromkeys([*by, *checks])):
        if iid == "_general" or iid in shown:
            continue
        k = items.get(iid) or {"section": "Other notes", "title": "An earlier question"}
        gone.setdefault(k["section"], []).append((k["title"], checks.get(iid), by.get(iid) or []))
    groups += list(gone.items())

    out = [f"## {HEADING}"]
    if by.get("_general"):
        out += ["", f"**{seed.get('general_label') or 'General notes'}**"]
        for n in by["_general"]:
            out += _bullet(n)
    for name, rows in groups:
        if not rows:
            continue
        out += ["", f"**{_plain(name)}**"]
        for title, c, ns in rows:
            out.append(f"* {'✓ ' if c else ''}{_plain(title)}" + (f" ({c['who']})" if c else ""))
            for n in ns:
                out += _bullet(n, "    ", "Note: ")
    if left:
        out += ["", "**Not ticked**"] + [f"* {_plain(t)}" for t in left]
    return "\n".join(out + ["", _end(task_id)])


def _end(task_id):
    return f"(visit page appt-{task_id}, kept up to date by the barn site)"


def add_below(section, new, items, task_id):
    """Someone edited the section: keep it as it is, put only the new notes under it."""
    lines = section.rstrip().splitlines()
    if lines and _END.search(lines[-1]):
        lines.pop()
    for n in new:
        t = (items.get(n["item_id"]) or {}).get("title")
        lines += _bullet(n, "", f"On “{_plain(t)}”: " if t else "")
    return "\n".join(lines).rstrip() + "\n\n" + _end(task_id)


# ------------------------------------------------------------------ saving
def tables(con):
    con.execute("CREATE TABLE IF NOT EXISTS cl_items (list_id TEXT, item_id TEXT, section TEXT, title TEXT,"
                " PRIMARY KEY (list_id, item_id))")
    con.execute("CREATE TABLE IF NOT EXISTS cl_sync (list_id TEXT PRIMARY KEY, sent TEXT, seen TEXT,"
                " note_ids TEXT, at REAL, edited INTEGER DEFAULT 0, error TEXT)")


def remember(con, list_id, seed):
    """Keep the wording of each item, in case the prep is rewritten later."""
    con.executemany("INSERT OR REPLACE INTO cl_items VALUES (?,?,?,?)",
                    [(list_id, i["id"], g.get("name") or "Checklist", i["title"])
                     for g in seed.get("groups") or [] for i in g["items"]])


def status(con, list_id):
    """What the visit page says about the copy, or None for a visit with no ClickUp task."""
    if not list_id.startswith("appt-"):
        return None
    last = _last_change(con, list_id)
    row = con.execute("SELECT at, error FROM cl_sync WHERE list_id=?", (list_id,)).fetchone()
    at = row["at"] if row else None
    return {"at": at, "waiting": bool(TOKEN and last and last > (at or 0)), "error": bool(row and row["error"])}


def _last_change(con, list_id):
    """Time of the newest note or tick, if the visit has a note recent enough to copy."""
    n = con.execute("SELECT MAX(at) FROM cl_notes WHERE list_id=?", (list_id,)).fetchone()[0]
    if not n or n < SINCE:
        return None
    return max(n, con.execute("SELECT MAX(at) FROM cl_checks WHERE list_id=?", (list_id,)).fetchone()[0] or 0)


def _get(session, task_id):
    r = session.get(f"{BASE}/task/{task_id}", params={"include_markdown_description": "true"}, timeout=HTTP_TIMEOUT)
    r.raise_for_status()
    return r.json()


def _md(t):
    return t.get("markdown_description") or t.get("description") or ""


def _keep_ids(con, list_id, kind, before, after):
    """If saving changed how ClickUp writes a prep question, move its ticks and notes along."""
    import appointments_live as a
    parse = a.parse_handoff if kind.lower().startswith("vet") else a.parse_description
    ids = lambda md: [i["id"] for g in (lambda p: p.get("groups") or p.get("sections") or [])(parse(strip(md))) for i in g["items"]]
    old, new = ids(before), ids(after)
    if old == new:
        return
    if len(old) != len(new):
        log.error("%s: the prep reads differently after saving (%d questions, was %d)", list_id, len(new), len(old))
        return
    log.warning("%s: %d prep questions reworded by ClickUp, moving their notes", list_id, sum(o != n for o, n in zip(old, new)))
    for o, n in zip(old, new):
        if o != n:
            con.execute("UPDATE cl_notes SET item_id=? WHERE list_id=? AND item_id=?", (n, list_id, o))
            con.execute("UPDATE OR REPLACE cl_checks SET item_id=? WHERE list_id=? AND item_id=?", (n, list_id, o))


def sync(list_id, session=None, now=False):
    """Copy one visit's notes. -> True if saved (or already right), False if it has to wait."""
    import appointments_live
    import checklist
    with _sync_lock:
        started, task_id = time.time(), list_id[5:]
        session = session or _session()
        data = checklist.get_checklist(list_id)
        seed, checks, notes = data["list"], data["checks"], data["notes"]
        con = checklist._db()
        try:
            remember(con, list_id, seed)
            con.commit()
            items = {r["item_id"]: dict(r) for r in con.execute("SELECT * FROM cl_items WHERE list_id=?", (list_id,))}
            row = con.execute("SELECT * FROM cl_sync WHERE list_id=?", (list_id,)).fetchone()
            want = build(task_id, seed, checks, notes, items)
            t = _get(session, task_id)
            md = _md(t)
            before, section, after = split(md)
            if not now and time.time() - int(t.get("date_updated") or 0) / 1000 < QUIET_SECONDS:
                return False
            had = set((row["note_ids"] or "").split(",")) if row else set()
            # Words in there that aren't the site's: theirs from now on.
            edited = section is not None and bool((row and row["edited"]) or (
                _same(section) != _same(want) and (not row or _same(section) not in (row["seen"], row["sent"]))))
            if edited:
                new = [n for n in notes if str(n["id"]) not in had and _same(n["text"]) not in _same(section)]
                want = add_below(section, new, items, task_id) if new else section
            if section is None or _same(section) != _same(want):
                text = "\n\n".join(x.strip("\n") for x in (before, want, after) if x.strip())
                session.put(f"{BASE}/task/{task_id}", json={"markdown_content": text}, timeout=HTTP_TIMEOUT).raise_for_status()
                t = _get(session, task_id)
                section = split(_md(t))[1]
                if section is None:
                    raise RuntimeError("the notes aren't in the task after saving")
                _keep_ids(con, list_id, appointments_live._kind(t.get("name")), md, _md(t))
                with appointments_live.CACHE.lock:
                    appointments_live.CACHE.seeds.pop(task_id, None)
                log.info("%s: %d notes copied to ClickUp", list_id, len(notes))
            con.execute("INSERT OR REPLACE INTO cl_sync VALUES (?,?,?,?,?,?,NULL)",
                        (list_id, _same(want), _same(section), ",".join(str(n["id"]) for n in notes), started, int(edited)))
            con.commit()
            return True
        finally:
            con.close()


def sync_due():
    import checklist
    con = checklist._db()
    try:
        ids = [r[0] for r in con.execute("SELECT DISTINCT list_id FROM cl_notes WHERE list_id LIKE 'appt-%' AND at>=?", (SINCE,))]
        due = [i for i in ids if (lambda s, last: s["waiting"] and time.time() - last >= GRACE_SECONDS)(status(con, i), _last_change(con, i) or 0)]
    finally:
        con.close()
    for list_id in due:
        try:
            sync(list_id)
        except Exception as exc:
            log.warning("%s not copied to ClickUp, will retry: %s", list_id, exc)
            con = checklist._db()
            con.execute("INSERT INTO cl_sync (list_id, error) VALUES (?,?) ON CONFLICT(list_id) DO UPDATE SET error=excluded.error",
                        (list_id, str(exc)[:200]))
            con.commit()
            con.close()


def _loop():
    time.sleep(60)
    while True:
        try:
            sync_due()
        except Exception as exc:
            log.warning("visit notes: %s", exc)
        time.sleep(EVERY_SECONDS)


def start():
    if TOKEN and os.environ.get("VISIT_NOTES_SYNC", "1") != "0":
        threading.Thread(target=_loop, name="visit-notes", daemon=True).start()
