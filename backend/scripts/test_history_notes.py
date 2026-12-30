"""Run: python3 backend/scripts/test_history_notes.py  (a temp database, no ClickUp)"""
import os
import sys
import tempfile
from datetime import datetime, timedelta

os.environ.update(BARN_NOTES_DB=tempfile.mkdtemp() + "/n.db", CLICKUP_TOKEN="", APPROVER_PIN="test-pin", APPROVALS_DB=tempfile.mkdtemp() + "/a.db")
sys.path.insert(0, os.environ.get("BACKEND", os.path.join(os.path.dirname(__file__), "..")))
from fastapi import HTTPException
import barn_notes as N
import history_live as H

ms = lambda y, m, d, h=4: int(datetime(y, m, d, h, tzinfo=H.BARN_TZ).timestamp() * 1000)
day = lambda v: datetime.fromtimestamp(v / 1000, H.BARN_TZ).strftime("%Y-%m-%d")


def split(text, base, upd=(2026, 12, 24, 16), bare=True):
    opening, ups = H.split_follow_ups(text, ms(*base), ms(*upd), bare)
    return opening, [(day(u["when"]), u["text"].strip()) for u in ups]


# Avelin: "Dec 24: ..." lines
o, u = split("""Follow-up to Avelin: Trim.
Dec 7: Front legs sore on a circle.
Dec 9: Barn board: forward.
Approx. Dec 9–10: Wore boots for two days.
Dec 12 (reported): Tender toes.
Dec 24: Still seems sore and grumpy.

Sources: Barn Board""", (2026, 12, 7))
assert u == [("2026-12-09", "Barn board: forward."), ("2026-12-12", "Tender toes."),
             ("2026-12-24", "Still seems sore and grumpy.")], u
assert "Dec 7:" in o and "Wore boots" in o and "Sources" in o

# Mickey: a heading with the year, news underneath
o, u = split("""Questions for the vet
Next: Thu Dec 17, 10:00 AM

December 24, 2026: Right hind rotating inward more
Meghann watched Sydney lead Mickey back.

Source: Meghann, Dec 24.""", (2026, 12, 7))
assert len(u) == 1 and u[0][0] == "2026-12-24", u
assert u[0][1].startswith("Right hind rotating inward more\nMeghann watched") and "Questions" in o

# Dahlia: background from earlier in the year never moves, even next year; a list
# of dates inside one update stays with it; a filer follow-up the same day is its own post
text = """Equilab history
Jan 7: Saddles sucked.
Feb 25: Sore?
Oct 18: Felt less sore.

Open questions
Is this her back?

December 20, 2026: Swelling returned
Nov 29: first noticed.
Dec 3 evening to Dec 17: the trial.
Dec 19–20: visible again.

Dec 20 follow-up (Meghann, text): Texted Dr. Jon."""
o, u = split(text, (2026, 10, 16))
assert [x[0] for x in u] == ["2026-10-18", "2026-12-20", "2026-12-20"], u
assert "Jan 7" in o and "Open questions\nIs this her back?" in o and "Nov 29: first noticed." in u[1][1]
_, raw = H.split_follow_ups(text, ms(2026, 10, 16), ms(2026, 12, 24, 16))
assert len({x["when"] for x in raw}) == 3, "each post needs its own id"
assert "Jan 7" in split(text, (2026, 10, 16), (2027, 2, 1))[0], "still background in the new year"

# Over New Year, and plans
assert split("Coughing\nDec 28: Same.\nJan 3: Better.", (2026, 12, 20), (2027, 1, 4))[1][-1] == ("2027-01-03", "Better.")
o, u = split("Sore\nDec 30: recheck", (2026, 12, 20))
assert not u and "Dec 30: recheck" in o, "a plan isn't news"
o, u = split("Dec 18 to 20: 5 tablets.\nDec 21: 4 tablets.\nDec 24 closeout: Didn't help.", (2026, 12, 18), bare=False)
assert u == [("2026-12-24", "Didn't help.")] and "4 tablets" in o, "a taper is a plan"

# No words lost: every line is in the opening or an update
for t, b in ((text, (2026, 10, 16)),):
    o, ups = H.split_follow_ups(t, ms(*b), ms(2026, 12, 24, 16))
    assert len((o + "\n" + "\n".join(x["text"] for x in ups)).split()) >= len(t.split()) - 12

# The notes box
nid = N.add_note(N.NewNote(text=" Mickey worse. Hugo soft. ", author="Meghann"))["id"]
assert N.add_note(N.NewNote(text="Mickey worse. Hugo soft.", author="Meghann"))["id"] == nid, "double tap"
assert [n["id"] for n in N.list_notes()["notes"]] == [nid]
p = H.history_payload()["posts"]
assert p[0]["text"] == "Mickey worse. Hugo soft." and p[0]["by"] == "Meghann" and not p[0]["sorted"]
N.mark_filed(nid)
assert not N.list_notes()["notes"] and N.posts()[0]["sorted"], "stays up while History catches up"
real = N._now
N._now = lambda: real() + timedelta(minutes=31)
assert not N.posts()
N._now = real
for bad in (lambda: N.take_down(nid), lambda: N.add_note(N.NewNote(text=" ", author="M")),
            lambda: N.add_note(N.NewNote(text="x" * 9000, author="M"))):
    try:
        bad()
        raise SystemExit("should have been refused")
    except HTTPException:
        pass
two = N.add_note(N.NewNote(text="oops", author="Clara"))["id"]
N.take_down(two)
assert not N.list_notes()["notes"]

# Posted for staff now, on the record later: once per horse
feed = lambda h: {"source": "feed", "horse": h, "note_ids": ["12"]}
log_ = lambda h, ids: {"source": "health", "horse": h, "note_ids": ids}
kept = N.once_per_horse([feed("Mickey"), log_("Mickey", ["12"]), log_("Avelin", ["12"]), log_("Hugo", [])])
assert [(k["source"], k["horse"]) for k in kept] == [("feed", "Mickey"), ("health", "Avelin"), ("health", "Hugo")]
assert N.source_ids("Rotating.\nsource: history note 12") == ["12"]
assert "history note" not in H._plain("Rotating.\nsource: history note 12")
# The horse a post is about is always one of its tags
H.HISTORY.posts = [{"id": "a", "source": "training", "when": 1, "horse": "Dahlia", "title": "Ride", "text": "", "tags": ["ride"], "ctags": []},
                   {"id": "b", "source": "feed", "when": 2, "horse": "DeNozzo", "title": "Shoe", "text": "", "tags": [], "ctags": ["denozzo"]},
                   {"id": "c", "source": "feed", "when": 3, "horse": None, "title": "Snow", "text": "", "tags": [], "ctags": []}]
got = {p["id"]: (p["tags"], p.get("own_tag")) for p in H.history_payload()["posts"] if p["source"] != "note"}
assert got == {"a": (["ride", "dahlia"], "dahlia"), "b": (["denozzo"], None), "c": ([], None)}, got

# The Health Log passed 3,200 records on 2026-12-24 and the newest fell off the end
class Long:
    def get(self, url, params=None, **k):
        n = params["page"]
        return type("P", (), {"raise_for_status": lambda s: None,
                              "json": lambda s: {"tasks": [{"id": f"p{n}"}], "last_page": n == 45}})()


assert [t["id"] for t in H._fetch(Long(), "x", 0)][-1] == "p45", "every page is read"

# Edit and delete, PIN only, against a pretend ClickUp
import history_edit as E


class R:
    def __init__(self, code=200, body=None):
        self.status_code, self.body = code, body

    def json(self):
        return dict(self.body)

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(self.status_code)


class ClickUp:
    tasks = {
        "f1": {"id": "f1", "name": "DeNozzo lost a shoe", "start_date": "5",
               "markdown_description": "Lost teh shoe.\n\n↳ Clara: found it\n\n1 photo\n\nby: Sydney\nsource: fjord 99"},
        "t1": {"id": "t1", "name": "Dahlia: Ride with Meghann", "start_date": "4",
               "markdown_description": "Good today.\n\nSource: ticked on the site. (site tick tick:12)"}}

    def get(self, url, **k):
        t = self.tasks.get(url.rsplit("/", 1)[1])
        return R(200, {**t, "text_content": t["markdown_description"]}) if t else R(404)

    def put(self, url, json=None, **k):
        t = self.tasks[url.rsplit("/", 1)[1]]
        t["name"] = json.get("name", t["name"])
        t["markdown_description"] = json.get("markdown_content", t["markdown_description"])
        return R()

    def delete(self, url, **k):
        return R(200 if self.tasks.pop(url.rsplit("/", 1)[1], None) else 404)


def refused(code, fn):
    try:
        fn()
    except HTTPException as exc:
        assert exc.status_code == code, (exc.status_code, exc.detail)
        return
    raise SystemExit(f"should have been refused with {code}")


E.TOKEN, E._session = "x", ClickUp
base = {"text": "", "tags": [], "ctags": [], "horse": None, "photos": ["/p.jpg"]}
H.HISTORY.posts = [{**base, "id": "f1", "source": "feed", "when": 5, "title": "x"},
                   {**base, "id": "t1", "source": "training", "when": 4, "title": "x"},
                   {**base, "id": "h1", "source": "health", "when": 3, "title": "x"},
                   {**base, "id": "h1@9", "task_id": "h1", "source": "health", "when": 2, "title": "x"}]
shown = lambda: [p["id"] for p in H.history_payload()["posts"] if p["source"] != "note"]
PIN = "test-pin"
for f in (lambda: E.check_pin(None), lambda: E.get_wording("f1", "nope"), lambda: E.take_off("f1", ""), lambda: E.put_back("h1", None),
          lambda: E.save_wording("f1", E.Edit(title="a", text="b", was_title="c", was_text="d"), "nope")):
    refused(401, f)
w = E.get_wording("f1", PIN)
assert w == {"title": "DeNozzo lost a shoe", "text": "Lost teh shoe."}, w
new = E.Edit(title="DeNozzo lost his shoe", text="Lost the shoe.", was_title=w["title"], was_text=w["text"])
E.save_wording("f1", new, PIN)
assert ClickUp.tasks["f1"]["markdown_description"] == "Lost the shoe.\n\n↳ Clara: found it\n\n1 photo\n\nby: Sydney\nsource: fjord 99"
p = next(p for p in H.history_payload()["posts"] if p["id"] == "f1")
assert (p["title"], p["text"], p["by"], p["photos"]) == ("DeNozzo lost his shoe", "Lost the shoe.", "Sydney", ["/p.jpg"]), p
refused(409, lambda: E.save_wording("f1", new, PIN))
w = E.get_wording("t1", PIN)
E.save_wording("t1", E.Edit(title=w["title"], text="Great today.", was_title=w["title"], was_text=w["text"]), PIN)
assert ClickUp.tasks["t1"]["markdown_description"].endswith("(site tick tick:12)")
refused(400, lambda: E.get_wording("h1", PIN))
assert E.take_off("h1@9", PIN)["undo"] and shown() == ["f1", "t1", "h1"], shown()
E.put_back("h1@9", PIN)
assert "h1@9" in shown()
assert not E.take_off("f1", PIN)["undo"] and "f1" not in shown() and "f1" not in ClickUp.tasks
E.take_off("t1", PIN)
assert "t1" not in shown() and "t1" in ClickUp.tasks, "a record only comes off the tab"
refused(404, lambda: E.take_off("../x", PIN))
# staff never see ClickUp addresses or the site's own markers
assert H._plain("Source: Barn Board: Sun 9/13 (https://app.clickup.com/t/86e3112n5). (board line 19f1e03b35)") == "Source: Barn Board: Sun 9/13."
assert H._plain("Great ride (hard)\n\nNot checked yet. (site tick tick:31)") == "Great ride (hard)\n\nNot checked yet."
print("history notes: all good")
