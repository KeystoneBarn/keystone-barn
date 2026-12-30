"""Run: python3 backend/scripts/test_board_log.py [list.txt]  (temp database, a pretend ClickUp)"""
import os
import sys
import tempfile
from datetime import date, datetime

T = tempfile.mkdtemp()
os.environ.update(HORSE_WEEK_DB=T + "/h.db", TODAY_DB=T + "/t.db")
os.environ.pop("CLICKUP_TOKEN", None)
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import board_log as B
import tasks_live
import training_log as L

tasks_live.CACHE.statuses[L.LIST_ID] = ("to do", "complete")
ms = lambda d: str(tasks_live._day_ms(date.fromisoformat(d)))


class R:
    def __init__(self, j): self.j = j
    def json(self): return self.j
    def raise_for_status(self): pass


class File:
    def __init__(self, text): self.content = text.encode()
    def raise_for_status(self): pass


class Fake:
    def __init__(self, text):
        self.log, self.down, self.fail_at = {}, False, None
        url = "https://t1.p.clickup-attachments.com/list.txt"
        self.files = [{"title": "list.txt", "url": "https://t1.p.clickup-attachments.com/unsigned", "url_w_query": url}, {"title": "board.jpeg", "url": url}, {"title": "x.txt", "url": "https://elsewhere.example/x.txt"}]
        B._download = lambda u, timeout=None: File(text) if u == url else 1 / 0
        self.arch = [{"id": "list", "name": B.NAME + ": test", "status": {"status": "to process"}},
                     {"id": "b1206", "name": "Barn Board: Sun 12/6", "status": {"status": "processed"}, "start_date": ms("2026-12-06")}]

    def add(self, name, day, text=""):
        i = f"t{len(self.log) + 1}"
        self.log[i] = {"id": i, "name": name, "due_date": ms(day), "text_content": text, "custom_fields": []}
        return i

    def get(self, url, params=None, timeout=None):
        if url.endswith("/field"):
            return R({"fields": [{"id": "dur", "name": "Duration", "type_config": {"options": [{"id": "o90", "name": "90 min"}]}}]})
        if f"/list/{B.ARCHIVE_ID}/" in url:
            return R({"tasks": self.arch, "last_page": True})
        if url.endswith("/task/list"):
            return R({"attachments": self.files})
        if self.down:
            raise RuntimeError("offline")
        return R({"tasks": [t for t in self.log.values() if params["due_date_gt"] < int(t["due_date"]) < params["due_date_lt"]], "last_page": True})

    def post(self, url, json=None, timeout=None):
        assert url.endswith(f"/list/{L.LIST_ID}/task") and json["status"] == "complete"
        if self.fail_at == len(self.log):
            raise RuntimeError("cut off")
        i = self.add(json["name"], datetime.fromtimestamp(json["due_date"] / 1000, L.BARN_TZ).date().isoformat(), json["markdown_content"])
        self.log[i]["sent"] = json
        return R({"id": i})


TEXT = """WEEK 2026-12-06
Sun Hugo: Lesson with Pat
Fri Hugo: Ride with Clara [90] "W/T/C; lovely"; PEMF
Tue Qu: Red light; Red light
Tue Mickey: Bute 2g; Banamine
Tue Nobody: Ride
Wed Avelin: Lesson “(M)”"""
cu = Fake(TEXT)
old = cu.add("Hugo: Lesson with Pat", "2026-12-06")
other = cu.add("Avelin: Ride with Sydney", "2026-12-09")
cu.down = True
try:
    B.sync_once(cu, 0)
    raise SystemExit("wrote without reading the log")
except RuntimeError:
    assert len(cu.log) == 2
cu.down = False
cu.fail_at = 4          # cut off part-way: the next round carries on, nothing twice
try:
    B.sync_once(cu, 0)
except RuntimeError:
    pass
cu.fail_at = None
B.sync_once(cu, 0)
names = sorted(t["name"] for t in cu.log.values())
assert names == ["Avelin: Lesson", "Avelin: Ride with Sydney", "Hugo: Lesson with Pat", "Hugo: PEMF", "Hugo: Ride with Clara",
                 "Qu: Red light", "Qu: Red light"], names
ride = next(t for t in cu.log.values() if t["name"] == "Hugo: Ride with Clara")
assert ride["due_date"] == ms("2026-12-11") and {"id": "dur", "value": "o90"} in ride["sent"]["custom_fields"]
assert 'Board: "90 min, W/T/C; lovely".' in ride["text_content"] and "Sun 12/6 – Sat 12/12, 2026 (https://app.clickup.com/t/b1206)" in ride["text_content"]
# a sign-in page is never read as a list
good, B._download = B._download, lambda u, timeout=None: File("<!DOCTYPE html>")
try:
    B.sync_once(cu, 0)
    raise SystemExit("read a sign-in page")
except ValueError:
    B._download = good
# health and unknown names never get in
assert len(B.parse(TEXT)[1]) == 3
# again: nothing new; a deleted entry stays deleted; a lost database finds its own entries
assert B.sync_once(cu, 0)["written"] == 0
pemf = next(i for i, t in cu.log.items() if t["name"] == "Hugo: PEMF")
gone = cu.log.pop(pemf)
assert B.sync_once(cu, 0)["written"] == 0
cu.log[pemf] = gone
os.remove(T + "/h.db")
assert B.sync_once(cu, 0)["written"] == 0
cu.arch[0]["status"]["status"] = "processed"
os.remove(T + "/h.db")
cu.log.clear()
assert B.sync_once(cu, 0)["written"] == 0, "a processed list is left alone"
print("ok")

if len(sys.argv) > 1:
    text = open(sys.argv[1]).read()
    items, bad = B.parse(text)
    print(len(items), "items;", len(bad), "not usable:", bad)
    real = Fake(text)
    for n, d in (("Stendahl: Training ride, very reactive", "2026-11-15"), ("Hugo: Ride with Clara", "2026-12-04"), ("Hugo: Lesson with Pat", "2026-12-06"),
                 ("Hugo: Ride with Clara", "2026-12-11"), ("Hugo: Jump lesson with Clara", "2026-12-08"), ("Avelin: Lesson ride with Meghann", "2026-12-08"),
                 ("DeNozzo: Ride with Maddie", "2026-12-08"), ("Avelin: Fall Fun Show", "2026-10-24")):
        real.add(n, d)
    print(B.sync_once(real, 0), "then again:", B.sync_once(real, 0))
    assert not [t for t in real.log.values() if "sent" in t and not any(f["id"] == L.F_TYPE for f in t["sent"]["custom_fields"])
                and t["name"].split(": ")[1] not in ("Walk", "Groom", "Clipping", "Mane care")]
