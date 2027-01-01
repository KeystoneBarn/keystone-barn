"""Run: python3 backend/scripts/test_history_review.py  (temp databases, a pretend ClickUp)"""
import os, sys, tempfile
d = tempfile.mkdtemp()
os.environ.update(CHECKLIST_DB=d + "/c.db", BARN_NOTES_DB=d + "/n.db", NOTE_FILES_DB=d + "/f.db", HORSE_WEEK_DB=d + "/h.db", HISTORY_REVIEW_DB=d + "/r.db", CLICKUP_TOKEN="", APPROVER_PIN="test-pin")
sys.path.insert(0, os.environ.get("BACKEND", os.path.join(os.path.dirname(__file__), "..")))
from fastapi import HTTPException
import feed_live, history_live, history_review as R, visit_filing as V

PIN, R.TOKEN = "test-pin", "x"
A = V._animals()
opts = lambda pairs: [{"id": i, "name": n, "orderindex": k} for k, (i, n) in enumerate(pairs)]
TYPES = [(V.OBSERVATION, "👀Observation"), (V.TREATMENT, "💊Treatment"), ("feed", "🌾Feed")]


class Reply:
    def __init__(self, j): self.j = j
    def raise_for_status(self): pass
    def json(self): return self.j


class ClickUp:
    def __init__(self): self.t, self.links, self.writes, self.fail, self.lose = {}, [], 0, False, False
    def make(self, name, lst, horse=None, kind=None, md="", status="custom"):
        tid = f"t{len(self.t) + 1}"
        self.t[tid] = {"id": tid, "name": name, "list": {"id": lst}, "status": {"status": "x", "type": status}, "markdown_description": md, "custom_fields": [
            {"id": V.F_ANIMAL, "value": A.get(horse), "type_config": {"options": opts((v, n) for n, v in A.items())}},
            {"id": V.F_NOTE_TYPE, "value": kind, "type_config": {"options": opts(TYPES)}}]}
        return self.t[tid]
    def get(self, url, **k):
        p = url.split("/")
        if p[-2] == "list" or p[-1] == "task": return Reply({"tasks": [t for t in self.t.values() if t["list"]["id"] == p[-2]] if not (k.get("params") or {}).get("page") else []})
        return Reply(self.t[p[-1]])
    def _w(self):
        if self.fail: raise RuntimeError("offline")
        self.writes += 1
    def put(self, url, json=None, **k):
        self._w(); self.t[url.split("/")[-1]]["markdown_description"] = json["markdown_content"]
        if self.lose: raise RuntimeError("reply lost")
        return Reply({})
    def post(self, url, json=None, **k):
        assert "comment" not in url
        p = url.split("/")
        if p[-2] == "link": self.links.append((p[-3], p[-1])); return Reply({})
        self._w(); f = {x["id"]: x["value"] for x in json.get("custom_fields") or []}
        t = self.make(json["name"], p[-2], next((n for n, v in A.items() if v == f.get(V.F_ANIMAL)), None), f.get(V.F_NOTE_TYPE), json["markdown_content"]); t["sent"] = json
        if self.lose: raise RuntimeError("reply lost")
        return Reply(t)


C = ClickUp(); R._session = V._session = lambda: C
H, T = R.HEALTH_LIST, R.TRAINING_LIST
buck = C.make("Avelin: Bucked at the right canter", H, "Avelin", V.OBSERVATION, "Hers.")
sore = C.make("Avelin: Ongoing soreness", H, "Avelin", V.OBSERVATION)
shut = C.make("Avelin: Coughing", H, "Avelin", V.OBSERVATION, status="closed")
hugo = C.make("Hugo: Skin bumps", H, "Hugo", V.OBSERVATION)
dose = C.make("Avelin: Equioxx", H, "Avelin", V.TREATMENT, "1 tablet AM and 1 tablet PM")
ride = C.make("Avelin: Ride with Maddie", T, "Avelin", status="closed")
visit = C.make("Vet: Standing Appt", H, None, "appt", "Prep.", status="closed")


def bad(code, fn, *a, **k):
    try: fn(*a, **k)
    except HTTPException as e: assert e.status_code == code, (e.status_code, e.detail); return e.detail
    raise AssertionError("should have failed")


def piece(ref, **k): return R.Piece(**{"ref": ref, "what": ref, "kind": "add", "horse": "Avelin", "text": ref + " text", "task_id": buck["id"], "task_name": "Bucked", **k})
def card(*p, key="fjord 1", **k): return R.Card(**{"key": key, "who": "Maddie", "day": "2027-01-01", "said": "Just as bad as yesterday.", "source": "source: fjord 351244", "pieces": list(p), **k})
def find(ref): return next(p for c in R.cards(PIN)["cards"] for p in c["pieces"] if p["what"] == ref)
def say(ref, do="file", **k): p = find(ref); return R.answer(p["id"], R.Answer(v=p["v"], do=do, **k), PIN)


# Only the PIN shows or files anything; a bad card is refused
c = card(piece("trot"), piece("sore"), piece("cough", kind="new", title="Coughing at the trot", task_id=None, links=[shut["id"]]), piece("scope", kind="todo", title="Schedule scope", due="2027-01-20"))
assert set(R.suggest(c)["pieces"].values()) == {"waiting"} and R.count() == {"count": 1}
bad(401, R.cards, None); bad(401, R.answer, 1, R.Answer(v=1, do="file"), "nope")
bad(400, R.suggest, card(piece("x", kind="delete"))); bad(400, R.suggest, card(piece("x"), source="source: anything\nelse")); bad(400, R.suggest, card(piece("x", horse="Nobody")))
assert C.writes == 0
got = R.cards(PIN)
assert {r["id"] for r in got["records"]["Avelin"]} == {buck["id"], sore["id"], dose["id"]}      # open ones only

# Add: at the end of the description, hers kept, once, however often it's tapped
p = find("trot")
assert say("trot")["state"] == "filed" and R.answer(p["id"], R.Answer(v=1, do="file"), PIN)["state"] == "filed"
assert buck["markdown_description"] == "Hers.\n\n**Jan 1 follow-up (Maddie, group text):** trot text\n\nFrom the group text, Jan 1, 2027\n\nsource: fjord 351244", buck["markdown_description"]

# Another record than suggested, and wording she changed
say("sore", task_id=sore["id"], text="Not sore at all.")
assert "Not sore at all." in sore["markdown_description"] and "sore text" not in sore["markdown_description"]

# A new one whose reply got lost: the second tap finds it
C.lose = True; bad(502, say, "cough"); C.lose = False; say("cough")
made = [t for t in C.t.values() if t["name"] == "Avelin: Coughing at the trot"]
assert len(made) == 1 and made[0]["sent"]["status"] == "in progress" and C.links == [(made[0]["id"], shut["id"])]
say("scope"); todo = next(t for t in C.t.values() if t["list"]["id"] == V.ACTION_ITEMS)
assert todo["name"] == "Avelin: Schedule scope" and "due_date" in todo["sent"]
assert R.cards(PIN)["cards"] == [] and R.count() == {"count": 0}

# The filer sending everything again changes nothing she answered
assert set(R.suggest(c)["pieces"].values()) == {"filed"} and R.count() == {"count": 0}

# Wrong horse, closed record, somebody else's list: refused, nothing written, and it still waits
R.suggest(card(piece("a"), piece("b"), piece("c"), piece("d"), key="2"))
w = C.writes
for other, code in ((hugo, 400), (shut, 409), (todo, 400)): bad(code, say, "a", task_id=other["id"])
assert C.writes == w and find("a")["state"] == "waiting"
C.fail = True; bad(502, say, "a"); C.fail = False
say("a", task_id=ride["id"]); assert "a text" in ride["markdown_description"]                     # a finished ride takes more
say("b", kind="new"); assert any(t["name"] == "Avelin: b text" for t in C.t.values())

# An update that looks like a dose is never read as one
say("c", task_id=dose["id"], text="AM: 9 tablets, PM: 9 tablets")
assert feed_live._split(feed_live.without_updates(dose["markdown_description"])) == {"AM": 1.0, "PM": 1.0}

# Don't file, and change of mind
n = find("d"); say("d", "skip"); assert R.count() == {"count": 0}
R.answer(n["id"], R.Answer(v=1, do="back"), PIN); assert R.count() == {"count": 1}

# Something else: her words reach the filer, its old suggestion can't come back, the new one can
bad(400, say, "d", "tell", words=" ")
say("d", "tell", words="This is about her saddle")
assert R.count() == {"count": 0} and find("d")["state"] == "told"
told = [x for x in R.answers()["answers"] if x["state"] == "told"]
assert told[0]["words"] == "This is about her saddle" and told[0]["piece"]["text"] == "d text"
assert R.suggest(card(piece("d"), key="2"))["pieces"] == {"d": "told"}
assert R.suggest(card(piece("d", text="Saddle slips", redo=True), key="2"))["pieces"] == {"d": "waiting"}
bad(409, R.answer, n["id"], R.Answer(v=1, do="file"), PIN)                                          # the old version, still on her screen
assert find("d")["words"] and say("d")["state"] == "filed"

# A feed record: her OK is kept, the filer writes it
R.suggest(card(piece("feed", kind="job", where="Feed record, Horse Health Log", task_id=None), piece("who", kind="ask", text="", horse=None, task_id=None), key="3"))
w = C.writes
assert say("feed", text="InsulinWise, 1 scoop")["state"] == "approved" and C.writes == w
job = next(x for x in R.answers()["answers"] if x["state"] == "approved")
assert job["piece"]["text"] == "InsulinWise, 1 scoop" and R.job_done(job["id"], R.Done(task_id="t99")) == {"ok": True}
bad(404, R.job_done, job["id"], R.Done(task_id="t99"))
bad(400, say, "who"); say("who", "tell", words="Mickey's")
told = next(x for x in R.answers()["answers"] if x["state"] == "told")
assert R.job_done(told["id"], R.Done(result="Noted on Mickey")) == {"ok": True} and R.cards(PIN)["cards"] == []

# A herd visit has no horse on it: only when the filer suggested it
R.suggest(card(piece("v", task_id=visit["id"]), key="4")); say("v"); assert visit["markdown_description"].startswith("Prep.\n\n**Jan 1 follow-up")
print("history review: all good")
