"""Run: python3 backend/scripts/test_visit_filing.py  (temp databases, a pretend ClickUp)"""
import os, sys, tempfile, time
d = tempfile.mkdtemp()
os.environ.update(CHECKLIST_DB=d + "/c.db", BARN_NOTES_DB=d + "/n.db", NOTE_FILES_DB=d + "/f.db", HORSE_WEEK_DB=d + "/h.db", CLICKUP_TOKEN="", APPROVER_PIN="test-pin")
sys.path.insert(0, os.environ.get("BACKEND", os.path.join(os.path.dirname(__file__), "..")))
from fastapi import HTTPException
import appointments_live, barn_notes, checklist
import visit_filing as V

V.TOKEN, V.SINCE, PIN, L = "x", 100, "test-pin", "appt-abc"
SEED = {"title": "Vet: Standing Appt", "date": "2026-12-30", "task_id": "abc", "groups": [
    {"name": "Ulyssa and Avelin: Cough", "items": [{"id": "i1", "title": "**Airway:** scope?"}]},
    {"name": "Linka: New bumps", "items": [{"id": "i2", "title": "Bumps"}]}]}
appointments_live.checklist_seed = lambda t: dict(SEED)
V._cautions = lambda: {"Linka": "Elevated Insulin"}
barn_notes._show = lambda *a: None
DD = lambda fid, opts, v: {"id": fid, "value": v, "type_config": {"options": [{"id": i, "name": n, "orderindex": k} for k, (i, n) in enumerate(opts)]}}
TYPES = [(V.OBSERVATION, "👀Observation"), (V.TREATMENT, "💊Treatment"), ("feed", "🌾Feed")]
PROD, UNIT, WHEN = [("dex", "Dex (oral)"), ("eq", "Equioxx")], [("tab", "tablets")], [("am", "AM"), ("pm", "PM")]


class R:
    def __init__(self, j): self.j = j
    def raise_for_status(self): pass
    def json(self): return self.j


class ClickUp:
    def __init__(self): self.tasks, self.comments, self.fail_after, self.writes, self.lose = {}, {}, None, 0, False
    def make(self, name, list_id, fields, md="", parent=None, status="in progress", **k):
        tid = f"t{len(self.tasks) + 1}"
        f = {x["id"]: x["value"] for x in fields}
        self.tasks[tid] = {"id": tid, "name": name, "list": {"id": list_id}, "parent": parent, "status": {"status": status, "type": "custom"}, "markdown_description": md, "sent": k,
            "custom_fields": [DD(V.F_ANIMAL, [(v, n) for n, v in V._animals().items()], f.get(V.F_ANIMAL)), DD(V.F_NOTE_TYPE, TYPES, f.get(V.F_NOTE_TYPE)),
                              DD(V.F_PRODUCT, PROD, f.get(V.F_PRODUCT)), DD(V.F_UNIT, UNIT, f.get(V.F_UNIT)), DD(V.F_AMPM, WHEN, f.get(V.F_AMPM)), {"id": V.F_VALUE, "value": f.get(V.F_VALUE)}]}
        return self.tasks[tid]
    def get(self, url, **k):
        p = url.split("/")
        if p[-1] == "comment": return R({"comments": self.comments.get(p[-2], [])})
        if p[-2] == "list" or p[-1] == "task": return R({"tasks": [t for t in self.tasks.values() if t["list"]["id"] == p[-2] and not t["parent"]] if not k["params"].get("page") else []})
        return R({**self.tasks[p[-1]], "subtasks": [t for t in self.tasks.values() if t["parent"] == p[-1]]})
    def _w(self):
        self.writes += 1
        if self.fail_after is not None and self.writes > self.fail_after: raise RuntimeError("offline")
    def post(self, url, json=None, **k):
        self._w(); p = url.split("/")
        if p[-1] == "comment": self.comments.setdefault(p[-2], []).append(json); return R({})
        j = dict(json); t = self.make(j.pop("name"), p[-2], j.pop("custom_fields", []), j.pop("markdown_content"), j.pop("parent", None), j.pop("status", "to do"), **j)
        if self.lose: raise RuntimeError("reply lost")
        return R(t)
    def put(self, url, json=None, **k): self._w(); self.tasks[url.split("/")[-1]]["markdown_description"] = json["markdown_content"]; return R({})


C = ClickUp(); V._session = lambda: C
A = V._animals()
f = lambda h, t: [{"id": V.F_ANIMAL, "value": A[h]}, {"id": V.F_NOTE_TYPE, "value": t}]
cough = C.make("Ulyssa: Massive coughing early in work", V.HEALTH_LIST, f("Ulyssa", V.OBSERVATION), "Hers.")
C.make("Ulyssa: TopLine", V.HEALTH_LIST, f("Ulyssa", "feed"))
bumps = C.make("Linka: Bumps, possibly allergy", V.HEALTH_LIST, f("Linka", V.OBSERVATION))
plan = C.make("Mickey: Spinal plan", V.HEALTH_LIST, f("Mickey", V.TREATMENT), "4 tablets daily")

def note(item, text, at):
    con = checklist._db(); i = con.execute("INSERT INTO cl_notes (list_id,item_id,who,text,at) VALUES (?,?,?,?,?)", (L, item, "Meghann", text, at)).lastrowid; con.commit(); con.close(); return i
note("i1", "filed by hand long ago", 50)
n1 = note("i1", "Ulyssa's cough is mechanical. Avelin needs a scope.", 200)
n2 = note("i2", "Start dex tomorrow", 201)
n3 = note("_general", "Call about the bill", 202)

def bad(code, fn, *a, **k):
    try: fn(*a, **k)
    except HTTPException as e: assert e.status_code == code, (e.status_code, e.detail); return e.detail
    raise AssertionError("should have failed")
bad(401, V.to_sort, L, None); bad(401, V.file_line, L, V.Line(note_id=n1, kind="skip", text="x"), "nope")
got = V.to_sort(L, PIN)
rows = {(l["note_id"], l["horse"]): l for l in got["lines"]}
assert set(rows) == {(n1, "Ulyssa"), (n1, "Avelin"), (n2, "Linka"), (n3, None)}, rows.keys()
assert rows[n1, "Ulyssa"]["text"] == "Ulyssa's cough is mechanical." and rows[n1, "Ulyssa"]["task_id"] == cough["id"]
assert rows[n1, "Avelin"]["kind"] is None and rows[n3, None]["kind"] is None            # nothing guessed
assert [r["name"] for r in got["records"]["Ulyssa"]] == ["Massive coughing early in work"]  # no feed records
assert got["by_hand"] == 1 and C.writes == 0

line = V.Line(note_id=n1, kind="add", horse="Ulyssa", text="Mechanical.", task_id=cough["id"])
V.file_line(L, line, PIN); V.file_line(L, line, PIN)
md = cough["markdown_description"]
assert md.startswith("Hers.\n\n**Dec 30 visit (Meghann):** Mechanical.") and md.count("source: visit note") == 1 and "About: Airway: scope?" in md
bad(400, V.file_line, L, V.Line(note_id=n1, kind="add", horse="Avelin", text="x", task_id=cough["id"]), PIN)   # another horse's record
V.file_line(L, V.Line(note_id=n3, kind="add", horse="Mickey", text="AM: 9 tablets, PM: 9 tablets, tapering", task_id=plan["id"]), PIN)
md = plan["markdown_description"]
assert md.startswith("4 tablets daily\n\n**Dec 30 visit (Meghann):** AM: 9 tablets") and not C.comments               # in the text, never a comment
import feed_live as F, tasks_live as T
assert F.without_updates(md) == "4 tablets daily" and F._split(F.without_updates(md)) is None                     # and never read as a dose
assert F.without_updates(md + "\n\nAM: 1 tablet, PM: 2 tablets") == "4 tablets daily\n\n\n\nAM: 1 tablet, PM: 2 tablets"   # her own words below it still count
assert T._note({"text_content": md.replace("**", "")}) == ["4 tablets daily"]
assert F.without_updates("Dec 30: started.\nAM: 1 lb, PM: 2 lbs") == "Dec 30: started.\nAM: 1 lb, PM: 2 lbs"        # ordinary dated text is left alone

# A reply lost after ClickUp made it: the second try finds it
obs = V.Line(note_id=n1, kind="new", horse="Avelin", text="Needs a scope.")
C.lose = True; bad(502, V.file_line, L, obs, PIN); C.lose = False; V.file_line(L, obs, PIN)
made = [t for t in C.tasks.values() if t["name"] == "Avelin: Needs a scope"]
assert len(made) == 1 and made[0]["status"]["status"] == "in progress"

# The Dex course, cut off halfway and finished on the second try
dex = V.Line(note_id=n2, kind="med", horse="Linka", text="Start dex tomorrow", med=V.Med(product="dex", unit="tab", when="am", start="2027-01-02", steps=[V.Step(qty=q, days=3) for q in (4, 3, 2, 1)]))
C.fail_after = C.writes + 6; bad(502, V.file_line, L, dex, PIN); C.fail_after = None; V.file_line(L, dex, PIN)
series = [t for t in C.tasks.values() if t["name"] == "Linka: Dex (oral) series"]
assert len(series) == 1
doses = [t for t in C.tasks.values() if t["parent"] == series[0]["id"]]
assert [x["name"] for x in doses] == [f"Linka: Dex (oral) day {i} of 12" for i in range(1, 13)]
val = lambda t, fid: next(x["value"] for x in t["custom_fields"] if x["id"] == fid)
assert [val(t, V.F_VALUE) for t in doses] == [4] * 3 + [3] * 3 + [2] * 3 + [1] * 3
day = lambda ms: V.datetime.fromtimestamp(ms / 1000, V.BARN_TZ).date().isoformat()
assert [day(t["sent"]["due_date"]) for t in doses][::11] == ["2027-01-02", "2027-01-13"] and day(series[0]["sent"]["due_date"]) == "2027-01-13"
assert "* Jan 11 to Jan 13: 1 tablet each day, AM." in series[0]["markdown_description"]
again = dex.model_copy(update={"text": "again"}); assert "already has Dex" in bad(409, V.file_line, L, again, PIN)
bad(400, V.file_line, L, V.Line(note_id=n2, kind="med", horse="Linka", text="x", med=V.Med(product="eq", unit="tab", when="am", start="2027-01-02")), PIN)   # no amount
V.file_line(L, V.Line(note_id=n2, kind="med", horse="Linka", text="Equioxx", med=V.Med(product="eq", unit="tab", when="am", start="2027-01-02", qty=1)), PIN)
eq = next(t for t in C.tasks.values() if t["name"] == "Linka: Equioxx 1 tablet daily (AM)")
assert "due_date" not in eq["sent"] and val(eq, V.F_VALUE) == 1
V.file_line(L, V.Line(note_id=n3, kind="todo", text="Call about the bill", due="2027-01-05"), PIN)
todo = next(t for t in C.tasks.values() if t["list"]["id"] == V.ACTION_ITEMS)
assert todo["name"] == "Call about the bill" and day(todo["sent"]["due_date"]) == "2027-01-05"
assert V.to_sort(L, PIN)["lines"] == []
print("visit filing: all good")
