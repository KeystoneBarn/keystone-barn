"""Offline check: courses, tapers and closed history in Feed Buckets / week prep.

Fixtures mirror the Health Log as read on 2026-12-19 (read-only):
- Hugo: Dex (oral) series 1dg0kkxx7uf, AM, no Value on the parent, 15 dated
  AM dose subtasks Dec 18 - Jan 1 (5,5,5,4,4,4,3,3,3,2,2,2,1,1,1 tablets);
  day 1 Complete (given), the rest To Do (planned).
- Dahlia: Methocarbamol 1dg0kkxwfv6, AM, Value 30, Dec 3-17, Complete
  (closed the night of Dec 18), 15 subtasks with no Value, all Complete.
- Ulyssa: Cetirizine 1dg0kkxwfva, AM, Value 20, Dec 7-20, in progress.
- Mickey: Adequan series, no AM/PM, no Value (injection, never a bucket).

Writes the resulting /api/feeding `records` to a fixture the week-prep test
reads, so both halves are checked end to end. Nothing touches ClickUp.

    python3 backend/scripts/test_course_history.py
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))

import feed_live as fl  # noqa: E402

OPT = {
    fl.F_NOTE_TYPE: [{"id": "ad3ed7d8-11d9-4290-8c03-1a440dd765de", "name": "💊Treatment", "orderindex": 5}],
    fl.F_PRODUCT: [{"id": "dex", "name": "Dex (oral)", "orderindex": 21}, {"id": "other", "name": "Other", "orderindex": 44},
                   {"id": "cet", "name": "Cetirizine", "orderindex": 60}, {"id": "adq", "name": "Adequan", "orderindex": 20}],
    fl.F_UNIT: [{"id": "tab", "name": "tablets", "orderindex": 2}],
    fl.F_AMPM: [{"id": "am", "name": "AM", "orderindex": 0}, {"id": "pm", "name": "PM", "orderindex": 1}],
    fl.F_ANIMAL: [{"id": "hugo", "name": "Hugo🐴", "orderindex": 0}, {"id": "dahlia", "name": "Dahlia🐴", "orderindex": 2},
                  {"id": "ulyssa", "name": "Ulyssa🐴", "orderindex": 5}, {"id": "mickey", "name": "Mickey🐴", "orderindex": 3}],
}


def t(tid, name, animal, product, qty=None, unit=None, ampm=None, start=None, due=None, status="in progress",
      parent=None, closed=None, md="", test_product=None):
    def dd(fid, v):
        return {"id": fid, "type": "drop_down", "type_config": {"options": OPT[fid]}, "value": v}
    cf = [dd(fl.F_NOTE_TYPE, "ad3ed7d8-11d9-4290-8c03-1a440dd765de"), dd(fl.F_ANIMAL, animal), dd(fl.F_PRODUCT, product),
          dd(fl.F_UNIT, unit), dd(fl.F_AMPM, ampm), {"id": fl.F_VALUE, "type": "number", "value": qty}]
    if test_product:
        cf.append({"id": fl.F_TEST_PRODUCT, "type": "short_text", "value": test_product})
    return {"id": tid, "name": name, "url": "u/" + tid, "status": {"status": status}, "start_date": start,
            "due_date": due, "parent": parent, "date_closed": closed, "markdown_description": md, "custom_fields": cf}


DEX_DUE = ["1797588000000", "1797674400000", "1797760800000", "1797847200000", "1797933600000", "1798020000000",
           "1798106400000", "1798192800000", "1798279200000", "1798365600000", "1798452000000", "1798538400000",
           "1798624800000", "1798711200000", "1798797600000"]
DEX_QTY = [5, 5, 5, 4, 4, 4, 3, 3, 3, 2, 2, 2, 1, 1, 1]
DEX_MD = ("Oral Dex (dexamethasone) taper for skin allergies, starting December 18, 2026. Dec 18 to 20: 5 tablets daily. "
          "Dec 21 to 23: 4 tablets daily. Remaining steps: Dec 24 to 26, 3 tablets daily; Dec 27 to 29, 2 tablets daily; "
          "Dec 30 to Jan 1, 1 tablet daily.")
DAHLIA_DUE = [str(1796292000000 + i * 86400000) for i in range(15)]

hugo = t("1dg0kkxx7uf", "Hugo: Dex (oral) series", "hugo", "dex", ampm="am", start=DEX_DUE[0], due=DEX_DUE[-1], md=DEX_MD)
hugo_doses = [t(f"dex{i + 1}", f"Hugo: Dex (oral) day {i + 1} of 15", "hugo", "dex", str(q), "tab", "am", due=d,
                status="complete" if i == 0 else "to do", parent=hugo["id"])
              for i, (d, q) in enumerate(zip(DEX_DUE, DEX_QTY))]
dahlia = t("1dg0kkxwfv6", "Dahlia: Methocarbamol 30 tablets daily (15 AM + 15 PM)", "dahlia", "other", "30", "tab", "am",
           start="1796292000000", due="1797501600000", status="complete", closed="1797651419181",
           test_product="Methocarbamol 500 mg")
dahlia_doses = [t(f"meth{i + 1}", f"Dahlia: Methocarbamol day {i + 1} of 15", "dahlia", "other", due=d,
                  status="complete", parent=dahlia["id"], test_product="Methocarbamol") for i, d in enumerate(DAHLIA_DUE)]
ulyssa = t("1dg0kkxwfva", "Ulyssa: Cetirizine 10 tablets twice daily", "ulyssa", "cet", "20", "tab", "am",
           start="1796637600000", due="1797760800000", md="10 tablets AM and 10 tablets PM")
adequan = t("1dg0kkxx3bh", "Mickey: Adequan series", "mickey", "adq", start="1797328800000", due="1799402400000")


def main():
    assert fl._day(DEX_DUE[0]) == "2026-12-18" and fl._day(DEX_DUE[-1]) == "2027-01-01"
    assert fl._day(DAHLIA_DUE[-1]) == "2026-12-17"

    # "series" in a title no longer decides anything: Dex is an AM bucket record by its fields
    rec = fl._to_record(hugo)
    assert rec and rec["when"] == "AM" and rec["qty"] is None and rec["start"] == "2026-12-18" and rec["end"] == "2027-01-01", rec
    # an injection series with no AM/PM stays out
    assert fl._to_record(adequan) is None
    assert fl._to_med(adequan, {}) == []

    subtasks = hugo_doses + dahlia_doses
    schedule = fl._dose_schedule(subtasks)
    assert [d["qty"] for d in schedule[hugo["id"]]] == DEX_QTY
    assert [d["given"] for d in schedule[hugo["id"]]] == [True] + [False] * 14
    assert all(d["qty"] is None and d["given"] for d in schedule[dahlia["id"]])
    # given doses (the live bucket's "doses given so far") still count only Complete ones
    assert len(fl._given_doses(subtasks)[hugo["id"]]) == 1

    # closed history: Dahlia ended Dec 17, closed late on Dec 18 (Chicago) -> end stays Dec 17
    hist = fl._history_records([dahlia], set(), today="2026-12-19")
    assert len(hist) == 1 and hist[0]["closed"] and hist[0]["closed_on"] == "2026-12-18" and hist[0]["end"] == "2026-12-17", hist
    # a course closed early never runs past the day it was closed
    from datetime import datetime, timezone
    noon_dec10 = int(datetime(2026, 12, 10, 18, tzinfo=timezone.utc).timestamp() * 1000)  # 12:00 Chicago
    early = fl._to_record({**dahlia, "date_closed": str(noon_dec10)})
    assert early["end"] == "2026-12-10", early["end"]
    # outside the history window it's dropped
    assert fl._history_records([dahlia], set(), today="2027-03-01") == []

    # live bucket today: the taper shows today's planned amount, never a fixed Value
    orig = fl._barn_today
    try:
        fl._barn_today = lambda: "2026-12-21"
        med = fl._to_med(hugo, fl._given_doses(subtasks), schedule)
        assert len(med) == 1 and med[0]["qty"] == 4 and med[0]["amount"] == "4 tablets" and med[0]["today"] == {"planned": True, "given": False}, med
        fl._barn_today = lambda: "2026-12-18"
        med = fl._to_med(hugo, {}, schedule)
        assert med[0]["qty"] == 5 and med[0]["today"]["given"], med
    finally:
        fl._barn_today = orig

    records = [fl._to_record(hugo), fl._to_record(ulyssa)] + hist
    for r in records:
        r["doses"] = schedule.get(r["id"], [])
    with open(os.path.join(HERE, "fixtures_course_records.json"), "w") as f:
        json.dump(records, f, indent=1, ensure_ascii=False)
    print("course history ok")


if __name__ == "__main__":
    main()
