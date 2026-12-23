"""The hands and the check agree: what `attach` and the ops built on it place, the check does not call an overlap.

cases_against_check.json: the 51 attaches (31 pairs of parts) that the 0.2.0 kit's rule placed and the check refused.
`proven` marks the 17 pairs that official models show in a place the check accepts.
"""
import json
import re
from pathlib import Path

import pytest
from conftest import BUILDS, full_run, ops_of
from test_engine import START, on_kit, random_ops

from check import check
from hands import Draft, Limits

CASES = [tuple(x) for x in json.loads((Path(__file__).parent / "cases_against_check.json").read_text())]
NAMES = [f"{c[0]}-on-{c[2]}" for c in CASES]


def attach(part, kind, host, host_kind, **more):
    d = Draft()
    out = d.run([{"op": "put", "part": host, "at": [0, 0, 0], "name": "h"},
                 {"op": "attach", "part": part, "on": "h", "src": [kind], "host_types": [host_kind], "radius": 50, "name": "p", **more}])
    return d, out["results"][1], out["log"]


TILE = "63864"  # a 1 x 3 tile whose "bar" is the peg inside it: no clip reaches it, so clip and bar never fit there


@pytest.mark.parametrize("more", [{"tries": 900}, {}, {"near": [0, 0, 0], "aim": {"up": [0, 0, 1]}}], ids=["many", "plain", "aimed"])
@pytest.mark.parametrize("part, kind, host, host_kind, proven", CASES, ids=NAMES)
def test_the_51_cases(part, kind, host, host_kind, proven, more):
    d, r, log = attach(part, kind, host, host_kind, **more)
    if r["ok"]:
        v = check(d.ldr())
        assert v["overlaps"] == 0 and v["groups"]["count"] == 1, v["reasons"]
        assert "near" in more or any("moved" in x for x in log)  # the caller is told that it is not the place first in line
    elif "tries" in more:
        assert TILE in (part, host), r["error"]
        assert "into h. Try " in r["error"] and len(r["error"]) <= 400, r["error"]
    elif "into h. Try " not in r["error"]:  # refused before any such place came up: as the kit refuses it, word for word
        ops = [{"op": "put", "part": host, "at": [0, 0, 0], "name": "h"},
               {"op": "attach", "part": part, "on": "h", "src": [kind], "host_types": [host_kind], "radius": 50, "name": "p", **more}]
        assert on_kit(ops)[2]["results"][1] == r


@pytest.mark.parametrize("part, host, kind, host_kind", [("63864", "61252", "bar", "clip"), ("61252", "63864", "clip", "bar"),
                                                         ("63864", "63868", "bar", "clip"), ("63868", "63864", "clip", "bar")])
def test_the_tile_is_held_by_a_stud(part, host, kind, host_kind):
    """Official models hold this tile by a stud of the clip plate, not by the clip. Left free, attach finds that; held to
    clip and bar, it refuses and names the joint that works."""
    d, r, _ = attach(part, kind, host, host_kind, tries=900)
    mine, its = re.search(r'Try src \["(\w+)"\] with host_types \["(\w+)"\], where it fits', r["error"]).groups()
    d, r, _ = attach(part, mine, host, its, tries=900)
    assert r["ok"] and check(d.ldr())["ok"]
    d = Draft()
    r = d.run([{"op": "put", "part": host, "at": [0, 0, 0], "name": "h"}, {"op": "attach", "part": part, "on": "h", "tries": 900, "name": "p"}])
    assert r["ok"] and check(d.ldr())["ok"]


@pytest.mark.parametrize("part, host, ldu", [("32062", "59443", 20), ("4519", "59443", 30), ("3705", "59443", 40), ("87083", "59443", 40),
                                             ("32073", "59443", 50), ("15462", "59443", 50), ("59426", "59443", 55)])
def test_axles_in_a_joiner_go_where_official_models_have_them(part, host, ldu):
    d, r, _ = attach(part, "axle", host, "axle_hole", tries=900)
    assert r["ok"] and abs(d.r.last["mount"].offset) * 20 == pytest.approx(ldu)


def test_a_place_the_caller_names_is_never_bent():
    """With `slides` given only those are used; the refusal names one that fits."""
    _, r, _ = attach("61252", "clip", "2540", "bar", slides=[0.3])
    assert not r["ok"]
    slide = float(re.search(r"Try slides \[(.+?)\], where it fits", r["error"]).group(1))
    d, r, _ = attach("61252", "clip", "2540", "bar", slides=[slide])
    assert r["ok"] and check(d.ldr())["ok"]


def test_slides_never_give_an_overlap():
    """Clips, pins and axles away from their resting place: a sample of every kind."""
    placed = 0
    for part, kind, host, host_kind in [("61252", "clip", "2540", "bar"), ("2780", "pin", "3700", "pin_hole"), ("3673", "pin", "3701", "pin_hole"),
                                        ("43093", "pin", "32316", "pin_hole"), ("59426", "axle", "3713", "axle_hole"), ("48336", "bar", "60897", "clip")]:
        for k in range(-20, 21, 2):
            d, r, _ = attach(part, kind, host, host_kind, slides=[k / 10])
            if r["ok"]:
                placed += 1
                assert check(d.ldr())["overlaps"] == 0, (part, host, k)
    assert placed > 20


@pytest.mark.parametrize("seed", range(200, 212))
def test_random_searches_pass_the_check(seed):
    """Every op that searches or stacks, at random places: no overlap that the ops on the grid (START) did not bring."""
    d = Draft(Limits(ops_per_call=1000, seconds=900))
    d.run(START)
    before = check(d.ldr())["overlaps"]
    d.run(random_ops(seed, 25)[len(START):])
    v = check(d.ldr())
    assert v["overlaps"] <= before, [r for r in v["reasons"] if r["code"] == "overlap"]


@pytest.mark.parametrize("name", BUILDS)
def test_recorded_builds_pass_the_check(name):
    """And nothing in them moved against the kit: none of its places was one the check refuses."""
    assert check(full_run(name)[1])["overlaps"] == 0
    assert full_run(name)[0] == on_kit(ops_of(name))[0]


@pytest.mark.parametrize("host, op", [
    ("3001", {"op": "reach", "part": "60897", "via": ["4599b"]}), ("3001", {"op": "chain", "parts": ["4599b", "2555"]}),
    ("2555", {"op": "attach_pair", "part": "4599b", "axis_x": 2}), ("32013", {"op": "attach_pair", "part": "3704", "axis_x": 2}),
], ids=["reach", "chain", "pair", "pair of axles"])
def test_the_ops_that_use_attach(host, op):
    """Four cases the 0.2.0 kit placed with an overlap."""
    ops = [{"op": "put", "part": host, "at": [0, 0, 0], "name": "h"},
           {**op, "on": "h", "near": [1, 1, 6], "aim": {"up": [0, 0, 1]}, "radius": 8}]
    assert check(on_kit(ops)[1])["overlaps"] > 0 or op["part"] == "3704"  # since 0.2.1 the kit places the axles clear by itself
    d = Draft()
    assert d.run(ops)["ok"] and check(d.ldr())["overlaps"] == 0


def test_the_hands_judge_as_the_check_does():
    """The verdict on one pair is the check's own. The hands only leave out the question of how sure a refusal is, and
    look at a few deep points first. Held together on every pair the check's own tests know, and on slid joints."""
    import bricklayer as bl
    from bricklayer.geometry.collision import _intersects, relative_pose

    from check import _placement
    from known_joints.joints import examine
    from check.ldraw import read
    from hands.engine import _passes, kit
    pairs = []
    for c in json.loads((Path(__file__).parents[1] / "check" / "cases.json").read_text()):
        for text in (c["ldr"], *(w["ldr"] for w in c["wrong"])):
            placed = read(text, 100).placed
            if len(placed) == 2:
                pairs.append([_placement(bl.Element(p.part, bl.Color.WHITE), p.part, p.position, p.rotation) for p in placed])
    d = Draft()
    for part, kind, host, host_kind, _ in CASES[::3]:
        d.run([{"op": "put", "part": host, "at": [0, 0, 0], "name": host}])
        a = d.r.m.named(host)
        for slide in (0, 0.05, 0.5, 1.25):
            pairs += [(a, pl) for pl, *_ in list(d.r._candidates(kit.el(part, "white"), host, None, 50, [kind], [host_kind], 90, [slide], None, None))[:6]]
    seen = [0, 0]
    for a, b in pairs:
        if _intersects(a.collision_body, b.collision_body):
            want = examine(a, b, relative_pose(a.collision_body, b.collision_body), {}).allowed is not None
            assert _passes(a, b) == want, (a, b)
            seen[want] += 1
    assert min(seen) >= 3, seen


def test_a_kept_draft_with_moved_parts_equals_a_full_run():
    """The 51 cases side by side in one draft, stored and read back after every op, against one uninterrupted run."""
    room = Limits(ops_per_call=1000, seconds=900)
    ops = []
    for k, (part, kind, host, host_kind, _) in enumerate(CASES):
        ops += [{"op": "put", "part": host, "at": [40 * k, 0, 0], "name": f"h{k}"},
                {"op": "attach", "part": part, "on": f"h{k}", "src": [kind], "host_types": [host_kind], "radius": 50, "tries": 900}]
    whole = Draft(room)
    out = whole.run(ops)
    assert sum("moved, because" in x for x in out["log"]) == 45 and check(whole.ldr())["overlaps"] == 0
    data = Draft(room).dumps()
    for op in ops:
        d = Draft.loads(data, room)
        d.run([op])
        data = d.dumps()
    assert data == whole.dumps()
