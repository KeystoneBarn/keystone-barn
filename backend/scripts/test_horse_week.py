"""Run: python3 backend/scripts/test_horse_week.py  (temp databases, no ClickUp)"""
import os
import sys
import tempfile
from datetime import date, datetime

T = tempfile.mkdtemp()
os.environ.update(HORSE_WEEK_DB=T + "/h.db", TODAY_DB=T + "/t.db", APPROVER_PIN="test-pin")
os.environ.pop("CLICKUP_TOKEN", None)
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import history_live as H
import horse_week as W
import today_list
from fastapi import HTTPException

DAY = date(2026, 12, 16)      # Wednesday
W.barn_today = today_list.barn_today = lambda: DAY
LOG = [(13, "Hugo", "Training ride with Jennifer"), (15, "Hugo", "Lesson with Clara"), (15, "Hugo", "Bemer"),
       (16, "Hugo", "Driving with Sydney"), (15, "Qu", "Walk ride"), (16, "Qu", "Walk ride"), (16, "Avelin", "Bath"),
       (15, "Ratatouille", "Ride"), (15, "Ratatouille", "PEMF"), (12, "Linka", "Ride"), (16, "DeNozzo", "Ride with Sydney")]


def load(log):
    H.HISTORY.fetched_at = 1
    H.HISTORY.by_task = {str(i): [{"source": "training", "horse": h, "title": t,
                                   "when": datetime(2026, 12, d, 4, tzinfo=W.BARN_TZ).timestamp() * 1000}] for i, (d, h, t) in enumerate(log)}


def horse(n, p=None):
    return next(h for h in (p or W.payload())["horses"] if h["name"] == n)


def tally(n):
    return {g["label"]: len(g["done"]) for g in horse(n)["goals"]}


# the log's dates are in Dec 2026; a clock earlier than that would hide them
class Clock(datetime):
    @classmethod
    def now(cls, tz=None):
        return datetime(2026, 12, 16, 12, tzinfo=tz)


W.datetime = Clock
load(LOG)
assert (W.payload()["start"], W.payload()["end"]) == ("2026-12-13", "2026-12-19")
assert W.week_start(date(2026, 12, 13)) == date(2026, 12, 13) and W.week_start(date(2026, 12, 19)) == date(2026, 12, 13)
assert tally("Hugo") == {"Training ride": 1, "Lesson": 1, "Practice ride": 0, "Fun ride": 1, "Poles": 0, "Bemer": 1,
                         "Targeted red light": 0, "Massage or stretch": 0, "PEMF": 0, "Squishy pads": 0}
assert horse("Hugo")["body"] == [] and tally("Ratatouille")["PEMF"] == 1
# ticking a Bemer doesn't hide a red light logged the same day, or count a logged Bemer twice
bem = next(g for g in horse("Hugo")["goals"] if g["label"] == "Bemer")["id"]
load(LOG + [(16, "Hugo", "Bemer with Sydney"), (16, "Hugo", "Red light"), (16, "Hugo", "Chiro")])
W.tick(W.TickBody(id=bem, on=False)); W.tick(W.TickBody(id=bem, who="Sydney"))
assert tally("Hugo")["Targeted red light"] == 1 and tally("Hugo")["Bemer"] == 2
assert [b["what"] for b in horse("Hugo")["body"]] == ["Chiro"]
assert "2026-12-16" in horse("Hugo")["days"] and "2026-12-15" not in horse("Avelin")["days"]
W.tick(W.TickBody(id=bem, on=False))
load(LOG)
assert tally("Ratatouille")["Practice ride"] == 1
assert not any(tally("Linka").values()), "last week's ride must not count"
assert tally("Qu")["Walk, in hand or under saddle"] == 2
assert [o["what"] for o in horse("Avelin")["other"]] == ["Bath"]
assert horse("Avelin")["status"] == horse("Ulyssa")["status"] == "ok"

# the same ride ticked here AND logged is one ride
fun = next(g for g in horse("DeNozzo")["goals"] if g["label"] == "Fun ride")["id"]
W.tick(W.TickBody(id=fun, who="Sydney"))
assert tally("DeNozzo")["Fun ride"] == 1 and tally("DeNozzo")["Practice ride"] == 0
W.tick(W.TickBody(id=fun, who="Sydney"))
assert tally("DeNozzo")["Fun ride"] == 1, "a double tap adds nothing"
W.tick(W.TickBody(id=fun, on=False))
assert tally("DeNozzo")["Fun ride"] == 0 and tally("DeNozzo")["Practice ride"] == 1

# Qu's walk on the Today list the same day as a logged walk counts once
con = today_list._db()
con.execute("INSERT INTO today_items (horse,text,per_week) VALUES ('Qu','Hand walk, 15 min',5)")
con.commit()
qu = next(i for i in today_list.today_payload()["items"] if i["horse"] == "Qu")
today_list.tick(today_list.TickBody(item_id=qu["id"], slot="Done", who="Sydney"))
assert tally("Qu")["Walk, in hand or under saddle"] == 2

# a ride from earlier this week goes on its own day, and the same ride logged later counts once
tr = next(g for g in horse("Dahlia")["goals"] if g["label"] == "Training ride")["id"]
W.tick(W.TickBody(id=tr, day="2026-12-13"))
load(LOG + [(13, "Dahlia", "Training ride with Kim")])
assert [d["day"] for d in horse("Dahlia")["goals"][0]["done"]] == ["2026-12-13"] and tally("Dahlia")["Practice ride"] == 0
assert horse("Dahlia")["days"] == ["2026-12-13"]
load(LOG)
for bad in ("2026-12-12", "2026-12-17", "Sunday"):
    try:
        W.tick(W.TickBody(id=tr, day=bad))
        raise SystemExit("ticked " + bad)
    except HTTPException as e:
        assert e.status_code == 400

# month goals: resting horses aren't in it; ticks start fresh next month
trailer = next(m for m in W.payload()["month"] if m["title"] == "Trailer loading")
assert len(trailer["horses"]) == 10 and "Mickey" not in [h["name"] for h in trailer["horses"]]
W.month_tick(W.TickBody(id=trailer["id"], horse="Hugo", who="Sydney"))
n_done = lambda: sum(h["done"] for m in W.payload()["month"] if m["id"] == trailer["id"] for h in m["horses"])
assert n_done() == 1
DAY = date(2027, 1, 2)
assert n_done() == 0
DAY = date(2026, 12, 16)

# editing needs the PIN
for bad in (None, "nope"):
    try:
        W.set_horse("Avelin", W.HorseBody(status="rest"), x_pin=bad)
        raise SystemExit("edited without the PIN")
    except HTTPException as e:
        assert e.status_code == 401
W.set_horse("Avelin", W.HorseBody(status="ask", note="Sore feet"), x_pin="test-pin")
assert horse("Avelin")["status"] == "ask"
W.add_goal(W.GoalBody(horse="Hugo", label="Stand tied", kind="o", target=0), x_pin="test-pin")
assert tally("Hugo")["Stand tied"] == 0
W.add_pick(W.PickBody(horse="DeNozzo", text="Mounting block game"), x_pin="test-pin")
pid = W.payload()["picks"][0]["id"]
W.pick_done(W.TickBody(id=pid, who="Sydney"))
assert W.payload()["picks"][0]["done_by"] == "Sydney"
DAY = date(2026, 12, 17)
assert W.payload()["picks"] == [], "a finished pick is gone the next day"
print("horse week: all good")
