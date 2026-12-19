"""Offline check of live oral meds in feed_live (💊Treatment + 🪣 AM/PM).

Fixtures mirror Health Log tasks read on 2026-09-28.

    python3 backend/scripts/test_feed_meds.py
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import feed_live as fl  # noqa: E402

NOTE = [{"id": "ad3ed7d8", "name": "💊Treatment", "orderindex": 5}, {"id": "33128385", "name": "🌾Feed", "orderindex": 11}]
PRODUCT = [{"id": "7311941c", "name": "Prascend (oral)", "orderindex": 10},
           {"id": "1818cb9c", "name": "Adequan", "orderindex": 20},
           {"id": "e0438379", "name": "Reserpine", "orderindex": 55}]
UNIT = [{"id": "47cb31db", "name": "tablets", "orderindex": 2}, {"id": "eeabe0b1", "name": "mL", "orderindex": 3}]
AMPM = [{"id": "ba8087ce", "name": "AM", "orderindex": 0}, {"id": "84343b51", "name": "PM", "orderindex": 1}]
ANIMAL = [{"id": "5f6de970", "name": "Qu🐴", "orderindex": 1}, {"id": "35c12c6e", "name": "Mickey🐴", "orderindex": 3}]


def task(tid, note, product, qty=None, unit=None, ampm=None, animal=None, start=None, due=None, status="in progress", md=""):
    def f(fid, opts, v, t="drop_down"):
        return {"id": fid, "type": t, "type_config": {"options": opts} if opts else {}, "value": v}
    return {
        "id": tid, "name": tid, "url": "u/" + tid, "start_date": start, "due_date": due,
        "status": {"status": status}, "markdown_description": md,
        "custom_fields": [
            f(fl.F_NOTE_TYPE, NOTE, note), f(fl.F_PRODUCT, PRODUCT, product),
            f(fl.F_VALUE, None, qty, "number"), f(fl.F_UNIT, UNIT, unit),
            f(fl.F_AMPM, AMPM, ampm), f(fl.F_ANIMAL, ANIMAL, animal),
        ],
    }


def main():
    # Start date alone = when an ongoing daily med began, not a course
    daily = fl._to_med(task("mickey-prascend", 5, 10, "2", 2, 0, 3, start="1756800000000"), {})[0]
    assert daily["horse"] == "Mickey" and daily["amount"] == "2 tablets" and daily["course"] is None, daily

    doses = {"reserpine": [{"date": "2026-09-01", "amount": None}, {"date": "2026-09-02", "amount": None}]}
    today = fl._barn_today
    fl._barn_today = lambda: "2026-09-15"  # inside the course, so it isn't past due
    try:
        course = fl._to_med(task("reserpine", 5, 55, "1", 2, 0, 1, "1788253200000", "1790845200000"), doses)[0]
    finally:
        fl._barn_today = today
    assert course["course"] == {"start": "2026-09-01", "end": "2026-10-01"}, course
    assert course["doses_given"] == 2 and course["last_dose"]["date"] == "2026-09-02"

    # Injection series: 💊Treatment but no AM/PM -> not a bucket med
    # (the real Adequan series records carry no Value and no AM/PM)
    assert fl._to_med(task("adequan", 5, 20, None, 3, None, 1), {}) == []
    # Feed entries are left to _to_line
    assert fl._to_med(task("feed", 11, 10, "1", 2, 0, 3), {}) == []
    assert fl._day("1788580800000") == "2026-09-05"   # API-created (midnight Eastern) all-day date

    # Week prep records: the real planned TopLine record (read 2026-11-01)
    md = ("AM bucket: 4 lbs TopLine daily, effective November 2, 2026. Planned ration.\n\n"
          "Replaces Qu: TopLine 2.5 lbs daily ([https://app.clickup.com/t/86dzjhqf4](https://app.clickup.com/t/86dzjhqf4)), "
          "ending November 1. Cardinal NWI - 1c 2026 (Oct 8) ([https://app.clickup.com/t/86e3q264z](https://app.clickup.com/t/86e3q264z)).")
    r = fl._to_record(task("86e3xtzu3", 11, 10, "4", 0, 0, 1, start="1793613600000", status="to do", md=md))
    assert r["planned"] and r["start"] == "2026-11-02" and r["end"] is None, r
    assert r["replaces"] == ["86dzjhqf4"], r["replaces"]
    assert "clickup" not in r["notes"] and r["split"] is None and r["when"] == "AM", r
    old = fl._to_record(task("86dzjhqf4", 11, 10, "2.5", 0, 0, 1, start="1769594400000", due="1793527200000"))
    assert not old["planned"] and old["end"] == "2026-11-01", old
    # Injection series and dose subtasks never become bucket records
    assert fl._to_record(task("adequan", 5, 20, None, 3, None, 1)) is None
    assert fl._to_record({**task("dose", 5, 10, "2", 0, 0, 1), "parent": "x"}) is None
    split = fl._to_record(task("dig", 11, 10, "2", 0, None, 1, md="Split: AM 1 lb, PM 1 lb."))
    assert split["split"] == {"AM": 1.0, "PM": 1.0}, split
    # History in the notes is not a split (Qu's Hoof record, 2026-11-02)
    hoof = fl._to_record(task("hoof", 11, 10, "2", 0, 0, 1, md=(
        "Combined AM + PM doses into the AM bucket as part of eliminating evening feeding "
        "(PM feed dropped as of 10/10/2026). Replaces Qu: ProElite Hoof 1 scoop AM and 1 scoop PM.")))
    assert hoof["split"] is None, hoof["split"]
    assert fl._to_record(task("c", 11, 10, "2", 0, 0, 1, status="complete"))["closed"]
    # Hay records (🌾Hay note type) -> horse + batch for the paddock map
    hay_note = [{"id": "5781684c", "name": "🌾Hay", "orderindex": 12}]
    def hay(tid, name, batch=None, status="in progress"):
        return {"id": tid, "name": name, "status": {"status": status}, "start_date": "1793264400000", "due_date": None,
                "custom_fields": [
                    {"id": fl.F_NOTE_TYPE, "type": "drop_down", "type_config": {"options": hay_note}, "value": 12},
                    {"id": fl.F_ANIMAL, "type": "drop_down", "type_config": {"options": ANIMAL}, "value": 1},
                    {"id": fl.F_TEST_PRODUCT, "type": "short_text", "value": batch},
                ]}
    h = fl._to_hay(hay("h1", "Qu: Free-choice hay, Cardinal NWI 1st Crop 2026", "Cardinal NWI 1st Crop 2026"))
    assert h == {"horse": "Qu", "batch": "Cardinal NWI 1st Crop 2026", "start": "2026-10-29", "end": None}, h
    assert fl._to_hay(hay("h2", "Qu: Free-choice hay, Rice Farm MN 1st Crop 2026"))["batch"] == "Rice Farm MN 1st Crop 2026"
    assert fl._to_hay(hay("h3", "Qu: Free-choice hay, X", "X", status="complete")) is None
    print("feed meds ok")


if __name__ == "__main__":
    main()
