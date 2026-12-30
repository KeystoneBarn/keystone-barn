"""Run: python3 backend/scripts/test_observations.py  (temp databases, a pretend ClickUp)"""
import os
import sqlite3
import sys
import tempfile
from datetime import datetime, timedelta

d = tempfile.mkdtemp()
os.environ.update(BARN_NOTES_DB=d + "/n.db", NOTE_FILES_DB=d + "/f.db", APPROVALS_DB=d + "/a.db", HORSE_WEEK_DB=d + "/h.db", CLICKUP_TOKEN="", APPROVER_PIN="test-pin")
sys.path.insert(0, os.environ.get("BACKEND", os.path.join(os.path.dirname(__file__), "..")))
# a database from before this change
old = sqlite3.connect(d + "/n.db")
old.execute("CREATE TABLE barn_notes (id INTEGER PRIMARY KEY AUTOINCREMENT, text TEXT NOT NULL, author TEXT NOT NULL, created TEXT NOT NULL, filed_at TEXT, removed_at TEXT)")
old.execute("INSERT INTO barn_notes (text, author, created) VALUES ('older note','Clara','2026-12-28T09:00:00-06:00')")
old.commit(); old.close()
from fastapi import HTTPException
import barn_notes as N
import history_live as H
import note_files as F

PIN = "test-pin"
today = datetime.now(N.BARN_TZ).date()
YDAY = (today - timedelta(days=1)).isoformat()
ANIMAL = N._animals()["Ratatouille"]


class R:
    status_code = 200
    def __init__(self, j): self.j = j
    def raise_for_status(self): pass
    def json(self): return self.j


class ClickUp:
    tasks, down, sent = {}, False, []
    def _check(self):
        if self.down:
            raise RuntimeError("offline")
    def get(self, url, **k):
        self._check()
        if url.endswith("/task"):
            return R({"tasks": list(self.tasks.values())})
        return R(self.tasks[url.split("/")[-1]])
    def post(self, url, json=None, **k):
        self._check()
        tid = f"t{len(self.tasks) + 1}"
        self.sent.append(json)
        names = {ANIMAL: "Ratatouille🐴", N.OBSERVATION: "👀Observation"}
        self.tasks[tid] = {"id": tid, "name": json["name"], "list": {"id": N.HEALTH_LIST}, "status": {"status": json["status"], "type": "custom"},
                           "start_date": str(json["start_date"] + 4 * 3600_000), "date_updated": str(int(datetime.now().timestamp() * 1000)), "tags": [],
                           "markdown_description": json["markdown_content"], "text_content": json["markdown_content"],
                           "custom_fields": [{"id": f["id"], "value": 0, "type_config": {"options": [{"id": f["value"], "name": names[f["value"]], "orderindex": 0}]}} for f in json["custom_fields"]]}
        return R(self.tasks[tid])
    def put(self, url, json=None, **k):
        self._check()
        t = self.tasks[url.split("/")[-1]]
        t["markdown_description"] = json["markdown_content"]
        t["text_content"] = json["markdown_content"].replace("**", "")
        return R(t)


cu = ClickUp()
N._session, N.TOKEN = lambda: cu, "x"


def refused(code, fn):
    try:
        fn()
    except HTTPException as e:
        assert e.status_code == code, e.detail
    else:
        raise AssertionError("should be refused")


def see(**k):
    return N.NewNote(**{"text": "Knees popped while Sydney picked his hooves.", "author": "Meghann", "horses": ["Ratatouille"], "kind": "observation", "day": YDAY, **k})


posts = lambda: H.history_payload()["posts"]
# the old note still reads the same
assert N._waiting()[0]["day"] == "2026-12-28" and not N._waiting()[0]["day_picked"] and posts()[0]["title"] == "Barn notes"

# staff: shows under the day it happened, tagged, and waits to be sorted
a = N.add_note(see(author="Sydney", text="Coughed twice"), None)
assert a["health"] is False and not cu.tasks
p = next(p for p in posts() if p["id"] == f"note:{a['id']}")
assert (p["horse"], p["title"], p["tags"], p["by"]) == ("Ratatouille", "Observation", ["ratatouille"], "Sydney")
when = datetime.fromtimestamp(p["when"] / 1000, N.BARN_TZ)
assert (when.date().isoformat(), when.hour) == (YDAY, 4)
w = N._waiting()[-1]
assert (w["day"], w["day_picked"], w["horses"], w["kind"]) == (YDAY, True, ["Ratatouille"], "observation")
assert N.add_note(see(author="Sydney", text="Coughed twice"), None)["id"] == a["id"], "a double tap adds nothing"

# refusals
refused(401, lambda: N.add_note(see(health=True), "nope"))
refused(401, lambda: N.add_note(see(health=True), None))
refused(401, lambda: N.open_observations("Ratatouille", None))
refused(400, lambda: N.add_note(see(horses=[]), None))
refused(400, lambda: N.add_note(see(horses=["Hugo", "Qu"]), None))
refused(400, lambda: N.add_note(see(text=" "), None))
refused(400, lambda: N.add_note(see(day=(today + timedelta(days=1)).isoformat()), None))
refused(400, lambda: N.add_note(see(kind="note", health=True), PIN))
assert not cu.tasks

# Meghann, with the PIN: a new entry, shown once, straight away
b = N.add_note(see(health=True), PIN)
assert b["health"] and N.add_note(see(health=True), PIN) == b and len(cu.sent) == 1, "a double tap writes one entry"
t = cu.sent[0]
assert t["name"] == "Ratatouille: Knees popped while Sydney picked his hooves" and t["status"] == "in progress"
assert datetime.fromtimestamp(t["start_date"] / 1000, N.BARN_TZ).date().isoformat() == YDAY
assert t["markdown_content"].endswith(f"source: history note {b['id']}") and {"id": N.F_ANIMAL, "value": ANIMAL} in t["custom_fields"]
mine = [p for p in posts() if "Knees" in p["title"] + p["text"]]
assert len(mine) == 1 and mine[0]["source"] == "health" and mine[0]["text"].startswith("Knees popped while Sydney picked his hooves.") and "history note" not in mine[0]["text"], mine
assert b["id"] not in [w["id"] for w in N._waiting()], "nothing left for the filer"

# more news on that one: a dated follow-up, the first words kept
assert N.open_observations("Ratatouille", PIN) == {"open": [{"id": "t1", "name": "Knees popped while Sydney picked his hooves"}]}
c = N.add_note(see(health=True, add_to="t1", text="No popping today.", day=today.isoformat()), PIN)
md = cu.tasks["t1"]["markdown_description"]
assert c["health"] and len(cu.tasks) == 1 and md.startswith(t["markdown_content"]) and "follow-up (Meghann, barn site):** No popping today." in md
shown = [p for p in posts() if p.get("task_id", p["id"]) == "t1"]
assert len(shown) == 2 and shown[0]["text"].startswith("No popping today.") and shown[1]["text"].startswith("Knees popped"), shown

# never added to a closed one or another horse's: it stays up to be sorted instead
cu.tasks["t1"]["status"]["type"] = "closed"
assert N.add_note(see(health=True, add_to="t1", text="Again"), PIN)["health"] is False
cu.tasks["t1"]["status"]["type"] = "custom"
assert N.add_note(see(health=True, add_to="t1", text="Other horse", horses=["Hugo"]), PIN)["health"] is False
assert "Again" not in cu.tasks["t1"]["markdown_description"] and {"Again", "Other horse"} <= {w["text"] for w in N._waiting()}

# ClickUp down: nothing lost
cu.down = True
e = N.add_note(see(health=True, text="Stumbled"), PIN)
cu.down = False
assert e["health"] is False and any(p["text"] == "Stumbled" for p in posts())

# a photo follows the entry
con = F._db()
con.execute("INSERT INTO files VALUES (?,?,?,?,?,?,?)", ("a" * 32, "knee.jpg", "image", "jpg", "image/jpeg", 5, 1.0)); con.commit(); con.close()
F._put = lambda s, f, tid: f"att-{tid}"
g = N.add_note(see(health=True, text="Puffy knee", files=["a" * 32]), PIN)
N.send_files(cu)
assert F.by_owner()["task:t2"][0]["name"] == "knee.jpg" and g["health"]

# barn notes: day and horses are optional
n = N.add_note(N.NewNote(text="Both muddy", author="Clara", horses=["Hugo", "Qu", "Nobody"], day=YDAY), None)
p = next(p for p in posts() if p["id"] == f"note:{n['id']}")
assert p["horse"] is None and p["tags"] == ["hugo", "qu"] and p["title"] == "Barn notes"
N.add_note(N.NewNote(text="Plain", author="Clara"), None)
assert N._waiting()[-1]["day_picked"] is False and N._waiting()[-1]["horses"] == []
print("observations: all good")
