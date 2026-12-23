"""Run: python3 backend/scripts/test_today_week.py  (a temp database)"""
import os
import sys
import tempfile
from datetime import date

os.environ.update(TODAY_DB=tempfile.mkdtemp() + "/t.db", APPROVER_PIN="test-pin")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import today_list as T

on = lambda d: setattr(T, "barn_today", lambda: date(2026, 12, d))
qu = lambda: next((i for i in T.today_payload()["items"] if i["horse"] == "Qu"), None)
for d in (19, 20, 22, 23):              # Saturday belongs to the week before
    on(d)
    if d == 19:
        con = T._db()
        con.execute("UPDATE today_items SET start='2026-12-01'")
        con.commit()
        con.close()
        qid = qu()["id"]
    T.tick(T.TickBody(item_id=qid, slot="Done", who="Sydney"))
assert qu()["week"] == {"done": 3, "target": 5}, qu()
w = T.week()
assert (w["start"], w["end"], len(w["ticks"])) == ("2026-12-20", "2026-12-26", 3)
walks = lambda d: [m for m in T.missed(d)["missed"] if m["horse"] == "Qu"]
assert not walks("2026-12-25"), "days left to fit it in"
assert walks("2026-12-26"), "Saturday is the last chance"
for d in (24, 25):
    on(d)
    T.tick(T.TickBody(item_id=qid, slot="Done", who="Sydney"))
on(26)
assert qu() is None, "five done: off the list"
on(27)
assert qu()["week"]["done"] == 0, "Sunday starts fresh"
print("today week: all good")
