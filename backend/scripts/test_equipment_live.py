"""Run: python3 backend/scripts/test_equipment_live.py"""
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import equipment_live as eq


def task(name, md, item="Equipment", status="active"):
    return {"id": str(len(name)), "name": name, "status": {"status": status}, "markdown_description": md,
            "custom_fields": [{"id": eq.F_ITEM_TYPE, "type": "drop_down", "value": 0,
                               "type_config": {"options": [{"id": "x", "name": item, "orderindex": 0}]}}]}


GUIDE = """Private cost $15,000
## Order
* PRO 12345
# 📋 Staff Guide
Intro line.
## Pick your setting
### Everyday
*   **S-tines:** Back and shallow, 1\\-2 in
### Empty card
## Rules
1. No sharp turns
2. See [the record](https://app.clickup.com/t/abc) or [manual](https://example.com/a.pdf)
https://app.clickup.com/t/zzz
# Repair notes
Private repair
"""
out = eq.build([task("Tow & Collect 1500 — order 13443", GUIDE), task("Drag", GUIDE), task("Gator", "just notes"),
                task("Saddle", GUIDE, item="Saddle"), task("Old", GUIDE, status="retired")])
blob = json.dumps(out)
assert [m["name"] for m in out] == ["Drag", "Tow & Collect"], out
for private in ("15,000", "12345", "13443", "Private", "clickup"):
    assert private not in blob, private
pick, rules = out[0]["sections"]
assert (pick["kind"], rules["kind"]) == ("pick", "rules")
assert pick["cards"] == [{"title": "Everyday", "blocks": [{"type": "ul", "items": ["**S-tines:** Back and shallow, 1-2 in"]}]}]
assert rules["blocks"][0]["items"] == ["No sharp turns", "See the record or [manual](https://example.com/a.pdf)"]
assert eq.build([task("Drag", "")]) == []
print("ok")
