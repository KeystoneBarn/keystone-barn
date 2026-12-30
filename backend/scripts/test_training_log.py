"""Run: python3 backend/scripts/test_training_log.py  (temp databases, a pretend ClickUp)"""
import os
import sys
import tempfile
from datetime import date, datetime, timedelta, timezone

T = tempfile.mkdtemp()
os.environ.update(HORSE_WEEK_DB=T + "/h.db", TODAY_DB=T + "/t.db", APPROVER_PIN="test-pin")
os.environ.pop("CLICKUP_TOKEN", None)
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import history_live as H
import horse_week as W
import tasks_live
import today_list
import training_log as L

DAY = date(2026, 12, 23)
W.barn_today = today_list.barn_today = L.barn_today = lambda: DAY
tasks_live.CACHE.statuses[L.LIST_ID] = ("to do", "complete")
NOW = datetime.now(timezone.utc)
LATER = NOW + timedelta(minutes=11)


class R:
    status_code = 200

    def __init__(self, j=None):
        self.j = j

    def json(self):
        return self.j

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError("ClickUp said no")


opts = lambda key, *names: {"options": [{"id": "o-" + n, key: n} for n in names]}
FIELDS = [{"id": "f-dur", "name": "Duration", "type_config": opts("name", "5 min", "10 min", "15 min", "20 min", "30 min", "45 min")},
          {"id": "f-area", "name": "Area", "type_config": opts("label", "Poll", "Neck", "Back", "Stifle", "Hock", "Hoof", "Other")},
          {"id": "f-pads", "name": "Pads", "type_config": opts("label", "Physio pad", "Hard", "Soft", "Firm")},
          {"id": L.F_TYPE, "name": "Training Type", "type_config": opts("name", "🟦 Squishy Pads")}]


class Fake:
    """Just enough ClickUp: list, get, create, delete on one list."""
    def __init__(self):
        self.tasks, self.n, self.down = {}, 0, False

    def put_in(self, name, day):
        self.n += 1
        ms = str(tasks_live._day_ms(date.fromisoformat(day)))
        self.tasks[f"t{self.n}"] = {"id": f"t{self.n}", "name": name, "due_date": ms, "text_content": "", "custom_fields": [],
                                    "date_created": "1000", "date_updated": "1000"}
        return f"t{self.n}"

    def get(self, url, params=None, timeout=None):
        if self.down:
            raise RuntimeError("offline")
        if url.endswith("/field"):
            return R({"fields": FIELDS})
        if "/list/" in url:
            assert url.endswith(L.LIST_ID + "/task")
            return R({"tasks": [t for t in self.tasks.values() if params["due_date_gt"] < int(t["due_date"]) < params["due_date_lt"]], "last_page": True})
        t = self.tasks.get(url.rsplit("/", 1)[1])
        r = R(t)
        r.status_code = 200 if t else 404
        return r

    def post(self, url, json=None, timeout=None):
        if "/field/" in url:
            tid, fid = url.split("/task/")[1].split("/field/")
            self.tasks[tid]["custom_fields"].append({"id": fid, "value": json["value"]})
            return R({})
        assert url.endswith(f"/list/{L.LIST_ID}/task"), "only ever the Training Log"
        assert json["status"] == "complete"
        tid = self.put_in(json["name"], datetime.fromtimestamp(json["due_date"] / 1000, W.BARN_TZ).date().isoformat())
        self.tasks[tid].update(text_content=json["markdown_content"], markdown_description=json["markdown_content"], sent=json,
                               custom_fields=list(json["custom_fields"]))
        return R({"id": tid})

    def put(self, url, json=None, timeout=None):
        assert set(json) == {"markdown_content"}, "a note never changes anything else"
        t = self.tasks[url.rsplit("/", 1)[1]]
        t.update(text_content=json["markdown_content"], markdown_description=json["markdown_content"],
                 date_updated=str(int(t["date_updated"]) + 600_000))
        return R(t)

    def delete(self, url, timeout=None):
        if "/field/" in url:
            t, fid = self.tasks[url.split("/task/")[1].split("/")[0]], url.rsplit("/", 1)[1]
            t["custom_fields"] = [f for f in t["custom_fields"] if f["id"] != fid]
            return R({})
        del self.tasks[url.rsplit("/", 1)[1]]
        return R({})


cu = Fake()
gid = lambda horse, label: next(g["id"] for h in W.payload()["horses"] if h["name"] == horse for g in h["goals"] if g["label"] == label)
tally = lambda horse: {g["label"]: len(g["done"]) for h in W.payload()["horses"] if h["name"] == horse for g in h["goals"] if g["done"]}
sync = lambda: L.sync_once(cu, LATER)
names = lambda: sorted(t["name"] for t in cu.tasks.values())


def history():
    """What History would read back from the log."""
    H.HISTORY.fetched_at = 1
    H.HISTORY.by_task = {i: [{"id": i, "source": "training", "horse": t["name"].split(":")[0], "title": t["name"].split(": ", 1)[1],
                              "when": int(t["due_date"]) + 4 * 3600_000}] for i, t in cu.tasks.items()}


class Clock(datetime):
    @classmethod
    def now(cls, tz=None):
        return datetime(2026, 12, 23, 20, tzinfo=tz)


W.datetime = Clock

# a tick waits, then becomes one tidy entry
W.tick(W.TickBody(id=gid("DeNozzo", "Lesson"), who="Sydney", rider="Meghann", day="2026-12-22"))
assert L.sync_once(cu, NOW + timedelta(minutes=2)) == {"written": 0, "linked": 0, "removed": 0} and not cu.tasks
assert sync()["written"] == 1 and names() == ["DeNozzo: Lesson with Meghann"]
sent = cu.tasks["t1"]["sent"]
f = {x["id"]: x["value"] for x in sent["custom_fields"]}
assert f == {L.F_ANIMAL: L.ANIMALS["DeNozzo"], L.F_RIDER: L.RIDERS["Meghann"], L.F_TYPE: "3360c35a-45c1-4e2b-adac-16ad6a313aae"}
assert "by Sydney" in sent["markdown_content"] and H.META_SOURCE.match(sent["markdown_content"])
assert datetime.fromtimestamp(sent["due_date"] / 1000, W.BARN_TZ).date() == date(2026, 12, 22)
assert sync()["written"] == 0
history()
assert tally("DeNozzo") == {"Lesson": 1}, "its own entry isn't counted again"

# a second lesson the same day is an extra: its own entry, and no goal filled
second = W.ExtraBody(horse="DeNozzo", what="Lesson", who="Sydney", rider="Maddie", day="2026-12-22")
W.extra(second)
W.extra(second)
assert sync()["written"] == 1 and "DeNozzo: Lesson with Maddie" in names()
history()
row = lambda horse: next(h for h in W.payload()["horses"] if h["name"] == horse)
assert tally("DeNozzo") == {"Lesson": 1}
assert [(x["what"], x["day"], x["who"]) for x in row("DeNozzo")["extras"]] == [("Lesson", "2026-12-22", "Maddie")]
W.extra(W.ExtraBody(horse="Ulyssa", what="Lesson", who="Sydney", rider="Clara"))
assert tally("Ulyssa") == {} and row("Ulyssa")["days"] == ["2026-12-23"], "worked today, practice ride still open"
sync()
history()
assert tally("Ulyssa") == {} and len(row("Ulyssa")["extras"]) == 1
W.extra(W.ExtraBody(id=row("Ulyssa")["extras"][0]["id"], on=False))
assert sync()["removed"] == 1 and not any(x.startswith("Ulyssa") for x in names())
# typed in, with no training type of its own: still logged, once
W.extra(W.ExtraBody(horse="Tammy", what="obstacle course", who="Sydney"))
sync()
t = next(t for t in cu.tasks.values() if t["name"] == "Tammy: Obstacle course")
assert [x["id"] for x in t["sent"]["custom_fields"]] == [L.F_ANIMAL] and sync()["written"] == 0
# a lesson only the barn board has, past the goal, shows as an extra too
cu.put_in("Dahlia: Lesson with Kari", "2026-12-21")
cu.put_in("Dahlia: Lesson with Pat", "2026-12-22")
history()
assert tally("Dahlia") == {"Lesson": 1} and [x["who"] for x in row("Dahlia")["extras"]] == ["Pat"]

# already in the log from the barn board: linked, not written twice, and counted once
b = cu.put_in("Hugo: Lesson with Pat", "2026-12-20")
W.tick(W.TickBody(id=gid("Hugo", "Lesson"), who="Sydney", rider="Pat", day="2026-12-20"))
cu.put_in("Hugo: Ride with Clara", "2026-12-20")
assert sync() == {"written": 0, "linked": 1, "removed": 0}
history()
assert tally("Hugo") == {"Lesson": 1, "Practice ride": 1}
# undoing that tick never touches the board's entry
W.tick(W.TickBody(id=gid("Hugo", "Lesson"), on=False))
sync()
assert b in cu.tasks
# someone else's ride that day isn't mine
W.tick(W.TickBody(id=gid("Hugo", "Fun ride"), who="Sydney", rider="Sydney", day="2026-12-20"))
assert sync()["written"] == 1 and "Hugo: Fun ride with Sydney" in names()

# undone after it was written: removed, unless someone worked on it
W.tick(W.TickBody(id=gid("Linka", "Poles"), who="Clara"))
sync()
assert "Linka: Poles" in names()
W.tick(W.TickBody(id=gid("Linka", "Poles"), on=False))
assert sync()["removed"] == 1 and "Linka: Poles" not in names()
W.tick(W.TickBody(id=gid("Linka", "Poles"), who="Clara"))
sync()
next(t for t in cu.tasks.values() if t["name"] == "Linka: Poles")["date_updated"] = "9000000"
W.tick(W.TickBody(id=gid("Linka", "Poles"), on=False))
sync()
assert "Linka: Poles" in names()

# body work: no rider, "targeted" goes in the text; pads get the Squishy Pads type
W.tick(W.TickBody(id=gid("Mickey", "Targeted red light"), who="Sydney"))
W.tick(W.TickBody(id=gid("Mickey", "Squishy pads"), who="Sydney"))
sync()
m = {t["name"]: t["sent"] for t in cu.tasks.values() if t["name"].startswith("Mickey")}
assert set(m) == {"Mickey: Red light", "Mickey: Squishy pads"} and "Targeted red light." in m["Mickey: Red light"]["markdown_content"]
assert [x["id"] for x in m["Mickey: Squishy pads"]["custom_fields"]] == [L.F_ANIMAL, L.F_TYPE]

# a note said with the tick is in the entry from the start
W.tick(W.TickBody(id=gid("Ratatouille", "Practice ride"), who="Sydney", rider="Sydney", note="  Tripped\n a lot ", day="2026-12-21"))
sync()
rat = next(t for t in cu.tasks.values() if t["name"] == "Ratatouille: Practice ride with Sydney")
text = lambda: rat["text_content"]
assert text().startswith("Tripped a lot\n\nSource: ticked") and rat["date_updated"] == "1000"
done = lambda horse, label: next(g["done"] for g in row(horse)["goals"] if g["label"] == label)
tid = done("Ratatouille", "Practice ride")[0]["tick"]
# changed later: only the note changes, once
W.set_note(W.NoteBody(tick=tid, note="Tripped a lot on the left lead"))
sync()
assert text().startswith("Tripped a lot on the left lead\n\nSource: ticked") and text().count("Tripped") == 1
stamp = rat["date_updated"]
sync()
assert rat["date_updated"] == stamp
W.set_note(W.NoteBody(tick=tid, note="Did great"))
sync()
assert text().startswith("Did great\n\nSource") and "Tripped" not in text()
# our own note doesn't count as someone else's edit: an undo still removes it
W.tick(W.TickBody(id=gid("Ratatouille", "Practice ride"), on=False))
assert sync()["removed"] == 1 and rat not in cu.tasks.values()
try:
    W.set_note(W.NoteBody(tick=tid, note="x"))
    raise SystemExit("noted an undone tick")
except W.HTTPException:
    pass
# a note on a session the barn board already logged is added to it, and its own words stay
b2 = cu.put_in("Stendahl: Poles", "2026-12-21")
cu.tasks[b2].update(text_content="W4 D1", markdown_description="W4 D1")
W.extra(W.ExtraBody(horse="Stendahl", what="Poles", who="Clara", note="Did great", day="2026-12-21"))
assert sync() == {"written": 0, "linked": 1, "removed": 0} and cu.tasks[b2]["text_content"] == "Did great\n\nW4 D1"
assert row("Stendahl")["extras"][0]["note"] == "Did great"
W.set_note(W.NoteBody(extra=row("Stendahl")["extras"][0]["id"], note=""))
sync()
assert cu.tasks[b2]["text_content"] == "W4 D1"

# Qu's walk ticked on both lists is one walk
tcon = today_list._db()
tcon.execute("INSERT INTO today_items (horse,text,per_week) VALUES ('Qu','Hand walk, 15 min',5)")
tcon.commit()
qu = next(i for i in today_list.today_payload()["items"] if i["horse"] == "Qu")
today_list.tick(today_list.TickBody(item_id=qu["id"], slot="Done", who="Sydney"))
W.tick(W.TickBody(id=gid("Qu", "Walk, in hand or under saddle"), who="Sydney"))
d = sync()
assert (d["written"], d["linked"]) == (1, 1) and sum(n.startswith("Qu:") for n in names()) == 1
history()
assert tally("Qu") == {"Walk, in hand or under saddle": 1}

# nothing else from the Today list goes in (turnout, medicine)
for i in today_list.today_payload()["items"]:
    if i["horse"] == "Mickey":
        today_list.tick(today_list.TickBody(item_id=i["id"], slot=i["slots"][0]["slot"], who="Sydney"))
n = len(cu.tasks)
sync()
assert len(cu.tasks) == n

# month goals
tr = next(x for x in W.payload()["month"] if x["title"] == "Trailer loading")["id"]
W.month_tick(W.TickBody(id=tr, horse="Tammy", who="Sydney"))
sync()
assert "Tammy: Trailer loading" in names()

# ClickUp down: nothing is lost, and nothing is written blind
W.tick(W.TickBody(id=gid("Avelin", "Bemer"), who="Sydney"))
cu.down = True
try:
    sync()
    raise SystemExit("wrote without reading")
except RuntimeError:
    pass
cu.down = False
assert sync()["written"] == 1 and "Avelin: Bemer" in names()
# a crash between writing and remembering doesn't write it twice
con = L._db()
con.execute("DELETE FROM hw_log WHERE src LIKE 'tick:%' AND task_id=?", (next(i for i, t in cu.tasks.items() if t["name"] == "Avelin: Bemer"),))
con.commit()
con.close()
assert sync() == {"written": 0, "linked": 1, "removed": 0}
assert not L.on(), "no token, no writing"

# Avelin's stuck Bemer (Dec 29): undone after it was logged, it must not come back from the History cache as a locked check
history()
bem = gid("Dahlia", "Bemer")
W.tick(W.TickBody(id=bem, who="Maddie", mins=20, spec=["Neck", "Back", "nonsense"], note="Loved it"))
sync()
new = next(t for t in cu.tasks.values() if t["name"] == "Dahlia: Bemer")
assert new["sent"]["markdown_content"].startswith("20 min, neck, back. Loved it\n\n")
vals = lambda t: {f["id"]: f["value"] for f in t["custom_fields"] if f["id"].startswith("f-")}
assert vals(new) == {"f-dur": "o-20 min", "f-area": ["o-Neck", "o-Back"]}
history()
d = next(g for g in row("Dahlia")["goals"] if g["id"] == bem)["done"]
assert len(d) == 1 and (d[0]["who"], d[0]["detail"]) == ("Maddie", "20 min, neck, back")
# minutes corrected later reach the note and the Duration field; a note sent without chips leaves them alone
W.set_note(W.NoteBody(tick=d[0]["tick"], note="Loved it", mins=30, spec=["Hock"]))
sync()
assert vals(new) == {"f-dur": "o-30 min", "f-area": ["o-Hock"]} and new["text_content"].startswith("30 min, hock. Loved it\n\n")
W.set_note(W.NoteBody(tick=d[0]["tick"], note="Sleepy"))
sync()
assert new["text_content"].startswith("30 min, hock. Sleepy\n\n") and sync() == {"written": 0, "linked": 0, "removed": 0}
W.tick(W.TickBody(id=bem, on=False, tick=d[0]["tick"]))
history()
assert "Bemer" not in tally("Dahlia"), "gone straight away, before ClickUp catches up"
stale = dict(H.HISTORY.by_task)
assert sync()["removed"] == 1 and new["id"] not in H.HISTORY.by_task
H.HISTORY.by_task = stale               # a refresh that started earlier puts it back
assert "Bemer" not in tally("Dahlia")
history()


# the circle that's tapped is the one that comes off
red = gid("Hugo", "Targeted red light")
W.tick(W.TickBody(id=red, who="Sydney", day="2026-12-21")); W.tick(W.TickBody(id=red, who="Clara"))
first = next(g for g in row("Hugo")["goals"] if g["id"] == red)["done"][0]
W.tick(W.TickBody(id=red, on=False, tick=first["tick"]))
assert [x["who"] for x in next(g for g in row("Hugo")["goals"] if g["id"] == red)["done"]] == ["Clara"]

# driving is its own entry, even beside the same rider's ride that day
cu.put_in("Hugo: Practice ride with Pat", "2026-12-23")
W.tick(W.TickBody(id=gid("Hugo", "Driving"), who="Pat", rider="Pat", mins=45))
sync()
t = next(t for t in cu.tasks.values() if t["name"] == "Hugo: Driving with Pat")
f = {x["id"]: x["value"] for x in t["sent"]["custom_fields"]}
assert f[L.F_TYPE] == "8ead01f3-f48e-48d5-815f-3478851aaf31" and f["f-dur"] == "o-45 min"
# two red lights on different spots the same day are two sessions; a double tap is one
for spot in ("Neck", "Neck", "Hoof"):
    W.extra(W.ExtraBody(horse="Tammy", what="Red light", who="Clara", mins=10, spec=[spot], day="2026-12-22"))
assert [x["detail"] for x in row("Tammy")["extras"] if x["what"] == "Red light"] == ["10 min, neck", "10 min, hoof"]
# a pad or area added in ClickUp is offered on the site by itself
assert W.payload()["choices"]["pads"] == ["Physio pad", "Hard", "Soft", "Firm"] and "Other" in W.payload()["choices"]["area"]
# pads get their own type and field; a choice ClickUp doesn't have is only in the text
W.extra(W.ExtraBody(horse="Ulyssa", what="Squishy pads", who="Clara", mins=60, spec=["Firm"], day="2026-12-22"))
sync()
t = next(t for t in cu.tasks.values() if t["name"] == "Ulyssa: Squishy pads")
assert vals(t) == {"f-pads": ["o-Firm"]} and {"id": L.F_TYPE, "value": "o-🟦 Squishy Pads"} in t["custom_fields"]
assert t["text_content"].startswith("60 min, firm")
# an entry the barn board made: empty fields are filled, filled ones left alone
tid = cu.put_in("Ulyssa: PEMF", "2026-12-22")
cu.tasks[tid]["custom_fields"] = [{"id": "f-dur", "value": "o-15 min"}]
W.extra(W.ExtraBody(horse="Ulyssa", what="PEMF", who="Clara", mins=30, spec=["Back"], day="2026-12-22"))
assert sync()["linked"] == 1 and vals(cu.tasks[tid]) == {"f-dur": "o-15 min", "f-area": ["o-Back"]}
print("training log: all good")
