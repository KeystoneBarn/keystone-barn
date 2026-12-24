"""Run: python3 backend/scripts/test_note_files.py  (temp databases, a pretend ClickUp)"""
import asyncio
import os
import sys
import tempfile
import time

T = tempfile.mkdtemp()
os.environ.update(NOTE_FILES_DB=T + "/f.db", BARN_NOTES_DB=T + "/n.db", TODAY_DB=T + "/t.db", HORSE_WEEK_DB=T + "/h.db",
                  APPROVALS_DB=T + "/a.db", APPROVER_PIN="test-pin", CLICKUP_TOKEN="")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from fastapi import HTTPException
import barn_notes as N
import horse_week as W
import note_files as F
import today_list as D
import training_log as L

JPG, PDF = b"\xff\xd8\xff\xe0" + b"j" * 5000, b"%PDF-1.7\n" + b"p" * 5000
MP4 = b"\x00\x00\x00\x18ftypmp42" + b"v" * 700_000


class Req:
    def __init__(self, data, size=1000):
        self.data, self.size, self.headers = data, size, {}

    async def stream(self):
        for i in range(0, len(self.data), self.size):
            yield self.data[i:i + self.size]
        yield b""


def up(data, name="IMG_1.jpg", size=1000):
    return asyncio.run(F.upload(Req(data, size), name))


def refused(code, fn, *a, **k):
    try:
        fn(*a, **k)
    except HTTPException as e:
        assert e.status_code == code, (e.status_code, e.detail)
        return e.detail
    raise AssertionError(f"expected {code}")


on_disk = lambda: sorted(os.listdir(F.DIR))
path = lambda f: os.path.join(F.DIR, f["id"] + "." + f["name"].rsplit(".", 1)[1])

# --- what's let in: judged by the bytes, not the name; nothing left behind when refused
a = up(JPG, "../../x<script>.html", 3)
assert a["kind"] == "image" and a["name"] == "xscript.jpg" or a["name"].endswith(".jpg") and "/" not in a["name"] and "<" not in a["name"], a
assert open(path(a), "rb").read() == JPG
assert up(PDF, "Bill of sale.PDF")["name"] == "Bill of sale.pdf"
assert up(MP4, "")["name"] == "video.mp4"
before = on_disk()
for bad in (b"<html><script>alert(1)</script></html>", b"<svg xmlns='http://www.w3.org/2000/svg'/>", b"\x00\x00\x00\x18ftypheic" + b"h" * 99, b"", b"hi"):
    refused(400, up, bad)
F.LIMIT = {**F.LIMIT, "video": 500_000}
assert "too big" in refused(413, up, MP4)
F.LIMIT["video"] = 100 * F.MB
keep, F.KEEP_FREE = F.KEEP_FREE, 10 ** 18
refused(507, up, JPG)
F.KEEP_FREE = keep
assert on_disk() == before, "a refused upload left something behind"
refused(404, F.read, "../f.db", Req(b""))
refused(404, F.read, "0" * 32, Req(b""))

# --- pasted note: shows at once, photos only is fine, a retry isn't a second post
body = lambda text, *fs: N.NoteBody(text=text, author="Clara", files=[f["id"] for f in fs]) if hasattr(N, "NoteBody") else None
add = next(r.endpoint for r in N.router.routes if r.path == "/api/history/notes" and "POST" in r.methods)
Model = list(add.__annotations__.values())[0]
note = lambda text, *fs: add(Model(text=text, author="Clara", files=[f["id"] for f in fs]))["id"]
v, p = up(MP4, "clip.mp4"), up(JPG)
n1 = note("Mickey stood square", a, v, a)
assert note("Mickey stood square", a, v) == n1
n2, n3 = note("", p), note("", up(JPG))
assert n2 != n3 and note("", p) == n2, "photo-only notes"
refused(400, note, "")
posts = {x["note_id"]: x for x in F.decorate(N.posts())}
assert posts[n1]["photos"] == [a["url"]] and [x["id"] for x in posts[n1]["files"]] == [v["id"]]
assert posts[n2]["photos"] == [p["url"]] and posts[n2]["files"] == []

# --- the filer can't finish a note while a file has nowhere to go
filed = next(r.endpoint for r in N.router.routes if r.path.endswith("/filed"))
assert v["id"] in refused(409, filed, n1)


class R:
    def __init__(self, j=None, code=200):
        self.j, self.status_code = j, code

    def json(self):
        return self.j

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(self.status_code)


class Fake:
    lists, sent, down = {"feed1": F.FEED_LIST, "train1": F.TRAINING_LIST, "health1": "901715510360"}, [], False

    def get(self, url, **k):
        t = url.rsplit("/", 1)[1]
        return R({"id": t, "list": {"id": self.lists.get(t, F.TRAINING_LIST)}, "date_updated": "5"})

    def post(self, url, data=None, headers=None, **k):
        if self.down:
            return R(code=500)
        size, got = data.len, b""
        while True:
            b = data.read(8192)
            if not b:
                break
            assert len(b) <= 8192
            got += b
        assert len(got) == size, "Content-Length must match"
        assert headers["Content-Type"].split("boundary=")[1].encode() in got and b'name="attachment"' in got
        self.sent.append((url.split("/task/")[1].split("/")[0], got))
        return R({"id": f"att{len(self.sent)}.jpg"})


F._session, F.TOKEN = Fake, "x"
assert "Barn Feed" in refused(400, F.place, v["id"], F.To(task_id="health1"))      # Health Log needs Meghann's OK
refused(400, F.place, v["id"], F.To(task_id="../x"))
assert not Fake.sent
Fake.down = True
refused(502, F.place, v["id"], F.To(task_id="feed1"))
Fake.down = False
F.place(v["id"], F.To(task_id="feed1"))
F.place(v["id"], F.To(task_id="feed1"))
assert len(Fake.sent) == 1 and MP4 in Fake.sent[0][1], "sent whole, once"
F.place(a["id"], F.To(tick=999))
filed(n1)
post = F.decorate([{"id": "feed1", "source": "feed", "photos": []}])[0]
assert [x["id"] for x in post["files"]] == [v["id"]]

# --- ticks: files show on the tick, go to the Training Log entry once, and don't block the rest
goal = next(g for h in W.payload()["horses"] for g in h["goals"] if g["kind"] == "r")
t1, t2 = up(JPG), up(PDF)
W.tick(W.TickBody(id=goal["id"], who="Clara", rider="Clara", files=[t1["id"]]))
done = lambda: next(g for h in W.payload()["horses"] for g in h["goals"] if g["id"] == goal["id"])["done"][-1]
W.set_note(W.NoteBody(tick=done()["tick"], note="Soft", files=[t2["id"]]))
assert [x["id"] for x in done()["files"]] == [t1["id"], t2["id"]] and done()["note"] == "Soft"
src = f"tick:{done()['tick']}"
assert F.pending([src]) == {src}
con = L._db()
con.execute("INSERT INTO hw_log (src,task_id,made,at,noted) VALUES (?,?,1,?,'Soft')", (src, "train1", W._now()))
con.commit()
con.close()
Fake.down, n = True, len(Fake.sent)
L.sync_once(Fake())
assert not F.pending([src]) and len(Fake.sent) == n, "a failure waits before trying again"
con = F._db()
con.execute("UPDATE links SET again=0")
con.commit()
con.close()
Fake.down = False
L.sync_once(Fake())
L.sync_once(Fake())
assert len(Fake.sent) == n + 2 and {x[0] for x in Fake.sent[n:]} == {"train1"}
log = F.decorate([{"id": "train1", "source": "training", "photos": []}])[0]
assert log["photos"] == [t1["url"]] and [x["id"] for x in log["files"]] == [t2["id"]]
W.tick(W.TickBody(id=goal["id"], who="Clara", files=[up(JPG)["id"]]))
s2 = f"tick:{done()['tick']}"
W.tick(W.TickBody(id=goal["id"], on=False))
assert s2 == src or not F.pending([s2]), "undone: its photo is never sent"
x = up(JPG)
W.extra(W.ExtraBody(horse="Hugo", what="Lesson", who="Clara", rider="Clara", files=[x["id"]]))
ex = next(h for h in W.payload()["horses"] if h["name"] == "Hugo")["extras"][-1]
assert ex["files"][0]["id"] == x["id"]

# --- brain dump: with the first line; staff see it once approved; gone when it's off the list
b = up(JPG)
D.dump(D.DumpBody(text="Fix the pond gate latch\nSweep the porch", files=[b["id"]]), "test-pin")
dr = [i for i in D.list_items("test-pin")["items"] if i["status"] == "draft"]
assert sorted(len(i["files"]) for i in dr if i["text"] in ("Fix the pond gate latch", "Sweep the porch")) == [0, 1]
latch = next(i for i in dr if i["files"])
assert latch["text"] == "Fix the pond gate latch"
D.update_item(latch["id"], D.ItemBody(**{**{k: latch[k] for k in ("horse", "text", "once_on")}, "status": "active"}), "test-pin")
assert next(i for i in D.today_payload()["items"] if i["id"] == latch["id"])["files"][0]["id"] == b["id"]
D.move_off(latch["id"], "test-pin")
assert f"today:{latch['id']}" not in F.by_owner()

# --- keeping the disk small
loose, waiting = up(JPG), up(MP4)
note("Waiting", waiting)
F.tidy()
assert os.path.exists(path(loose)), "just uploaded, not attached yet"
F.tidy(time.time() + 3 * F.DAY)
assert not os.path.exists(path(loose)) and not os.path.exists(path(b)), "nobody attached these"
assert os.path.exists(path(waiting)), "not in ClickUp yet, so it must stay"
assert not os.path.exists(path(v)) and not os.path.exists(path(t2)), "ClickUp has these"
assert os.path.exists(path(t1)), "photos stay, they're small"
F._session = type("Gone", (Fake,), {"get": lambda s, u, **k: R({"attachments": []})})
refused(404, F.read, v["id"], Req(b""))
print("note files: all good")
