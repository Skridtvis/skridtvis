"""Where the hands place a part and the check then refuses it: the two judge joints by different rules (kit/checks/interlock.py
against kit/known_joints/joints.py). Every pair below is joined by `attach` at many places along its joint; printed is each place the
hands took and the check called an overlap. Changes nothing. 
Usage: hands_against_check.py OUT.json [plain]   (plain: one attach per pair, without `slides`, as a caller would first try)"""
import json
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[3]))
import bricklayer as bl  # noqa: E402

import check  # noqa: E402
import hands  # noqa: E402

CLIPS = ["61252", "4085c", "60897", "4085d", "63868", "48729b", "11090", "60470b", "92280", "6019", "2555", "15712", "18649"]
BARS = ["2540", "48336", "87994", "30374", "63965", "3957a", "4599b", "60478", "23443", "21462", "99781", "2432", "63864",
        "26047", "78257", "32828", "15535", "42003", "60475b"]
PINS = ["2780", "3673", "6558", "43093", "3749", "32054", "4274", "11214", "87082", "18651", "15100", "4459", "61332"]
HOLES = ["3700", "3701", "32316", "32523", "43857", "41239", "6536", "32064b", "18654", "3709b", "32000", "3713", "87083"]
AXLES = ["3704", "32062", "4519", "3705", "32073", "87083", "15462", "59426"]
AXLE_HOLES = ["3713", "6536", "32064b", "43857", "3700", "6589", "94925", "32123b", "59443", "6538c", "32013", "3648b"]
SETS = [("clip", CLIPS, "bar", BARS), ("bar", BARS, "clip", CLIPS), ("pin", PINS, "pin_hole", HOLES),
        ("axle", AXLES, "axle_hole", AXLE_HOLES), ("axle", AXLES, "pin_hole", HOLES)]
SLIDES = [round(0.1 * k, 2) for k in range(-20, 21)]


def main(out, places):
    rows, tried, placed, missing = [], 0, 0, set()
    for kind, parts, host_kind, hosts in SETS:
        for part in parts:
            for host in hosts:
                for p in (part, host):
                    if not bl.part_exists(p):
                        missing.add(p)
                if {part, host} & missing:
                    continue
                for slide in places:
                    tried += 1
                    d = hands.Draft()
                    r = d.run([{"op": "put", "part": host, "at": [0, 0, 0], "name": "h"},
                               {"op": "attach", "part": part, "on": "h", "src": [kind], "host_types": [host_kind],
                                **({} if slide is None else {"slides": [slide]}), "radius": 50, "tries": 900, "name": "p"}])
                    if not r["results"][1]["ok"]:
                        continue
                    placed += 1
                    v = check.check(d.ldr())
                    if v["overlaps"]:
                        rows.append({"part": part, "kind": kind, "host": host, "host_kind": host_kind, "slide": slide,
                                     "ldr": d.ldr(), "check": v["reasons"][0]["detail"]})
    by = defaultdict(list)
    for r in rows:
        by[r["kind"], r["part"], r["host_kind"], r["host"]].append(r)
    Path(out).write_text(json.dumps({"tried": tried, "placed": placed, "refused_by_check": len(rows),
                                     "unknown": sorted(missing), "rows": rows}, indent=1))
    print(f"{tried} tried, {placed} placed by the hands, {len(rows)} of these refused by the check, in {len(by)} pairs; not in the data: {sorted(missing)}")
    for (k, p, hk, h), rs in sorted(by.items()):
        print(f"{p} ({k}) on {h} ({hk}): slides {[r['slide'] for r in rs]}; {rs[0]['check'][:230]}")


main(sys.argv[1], [None] if sys.argv[2:] == ["plain"] else SLIDES)
