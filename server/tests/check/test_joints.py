"""Correct joints pass and the same two parts placed wrong are refused.

The correct positions come from official sets drawn for the LDraw model repository (the source is named in
cases.json), not from this code and not from BrickWright's own snapping. Four are placed by hand from the drawings.
"""
import json
import os

import pytest

from check import check

CASES = json.load(open(os.path.join(os.path.dirname(__file__), "cases.json")))
WRONG = [(c, w) for c in CASES for w in c["wrong"]]


def overlaps(result):
    return [r for r in result["reasons"] if r["code"] == "overlap"]


@pytest.mark.parametrize("case", CASES, ids=lambda c: f"{c['family']}: {c['name']}")
def test_a_joint_from_a_real_model_passes(case):
    result = check(case["ldr"])
    assert result["ok"], result["reasons"]
    assert result["groups"]["count"] == 1


@pytest.mark.parametrize("case,wrong", WRONG, ids=lambda x: x.get("why") or x["name"])
def test_the_same_parts_placed_wrong_overlap(case, wrong):
    result = check(wrong["ldr"])
    assert not result["ok"]
    assert overlaps(result), result["reasons"]
    assert overlaps(result)[0]["lines"] == [1, 2]


def test_every_family_has_a_correct_case_and_two_wrong_ones():
    families = {}
    for c in CASES:
        families[c["family"]] = families.get(c["family"], 0) + len(c["wrong"])
    assert len(CASES) >= 22
    assert all(n >= 2 for n in families.values()), families


PIN = "1 4 0 -24 -10 1 0 0 0 1 0 0 0 1 3700.dat\n1 0 0 -14 {z} 0 0 1 0 1 0 -1 0 0 2780.dat\n"
CLIP = ("1 4 0 -24 30 1 0 0 0 1 0 0 0 1 3004.dat\n1 4 -10 -24 -10 1 0 0 0 1 0 0 0 1 3005.dat\n"
        "1 1 0 -32 30 1 0 0 0 1 0 0 0 1 2540.dat\n1 2 {x} -32 -10 -1 0 0 0 1 0 0 0 -1 61252.dat\n")


def test_reported_pin_case_is_a_real_overlap_and_the_seated_pin_is_not():
    """The editor put the pin's middle in the brick's middle: its collar (radius 8) sits in the bore (radius 6)."""
    bad = check(PIN.format(z=-10))
    assert [r["lines"] for r in overlaps(bad)] == [[1, 2]]
    assert "10 LDU" in overlaps(bad)[0]["detail"]  # says how far to move it
    assert check(PIN.format(z=0))["ok"] and check(PIN.format(z=-20))["ok"]


def test_reported_clip_case_is_a_real_overlap_and_the_clip_on_the_free_bar_is_not():
    """The editor put the clip (made for radius 4) over the handle's arm (radius 6)."""
    bad = check(CLIP.format(x=-10))
    assert [r["lines"] for r in overlaps(bad)] == [[3, 4]]
    handle = "1 1 0 -32 30 1 0 0 0 1 0 0 0 1 2540.dat\n1 2 {x} -32 -10 -1 0 0 0 1 0 0 0 -1 61252.dat\n"
    for x in (0, 16, -16):
        assert check(handle.format(x=x))["ok"], x
    for x in (10, -10, 7, 12):
        assert overlaps(check(handle.format(x=x))), x


def test_a_joined_pair_is_still_refused_where_it_overlaps_outside_the_joint():
    """The excuse holds only near the joint, for the two parts BrickWright itself joins there."""
    # a long pin's stop bush (radius 9) pressed into the beam: the ridges in the same hole are no excuse for it
    pin = "1 4 0 0 0 1 0 0 0 1 0 0 0 1 32523.dat\n1 0 0 {y} 20 0 -1 0 1 0 0 0 0 1 32054.dat\n"
    good, bad = check(pin.format(y=0)), check(pin.format(y=5))
    assert good["ok"] and good["tight_joints"] == {"pin in hole": 1}
    assert overlaps(bad) and "joined there" in overlaps(bad)[0]["detail"]
    # a click hinge folded until one plate runs through the other: the axis is right, the angle is impossible
    hinge = "1 4 0 0 0 1 0 0 0 1 0 0 0 1 44301.dat\n1 4 {0} {1} 0 {2} {3} 0 {4} {5} 0 0 0 -1 44302.dat\n"
    import math
    right = (55.7218, 17.6046, -0.819, -0.574, -0.574, 0.819)  # as in an official model
    assert check(hinge.format(*right))["ok"]
    px, py = _hinge_point()
    t = math.radians(150)
    c, s = math.cos(t), math.sin(t)
    x, y, a, b, d, e = right
    folded = (px + c * (x - px) - s * (y - py), py + s * (x - px) + c * (y - py), c * a - s * d, c * b - s * e, s * a + c * d, s * b + c * e)
    got = overlaps(check(hinge.format(*(round(v, 6) for v in folded))))
    assert got and "joined there" in got[0]["detail"]


def _hinge_point():
    import bricklayer as bl
    from bricklayer.ldraw.conversion import pose_from_type1
    from bricklayer.ldraw.partdata import record
    pose = record("44301").element_pose(pose_from_type1([0, 0, 0, 1, 0, 0, 0, 1, 0, 0, 0, 1]))
    (c,) = [c.transformed(pose) for c in bl.Element("44301", bl.Color.WHITE).connectors if c.type.name.startswith("hinge")]
    return float(c.position.x) * 20, -float(c.position.z) * 24


def test_two_parts_in_the_same_place_overlap():
    line = "1 4 0 0 0 1 0 0 0 1 0 0 0 1 3001.dat\n"
    assert overlaps(check(line * 2))


@pytest.mark.parametrize("hips,right,left", [("3815", "3816", "3817"), ("3815b", "3816b", "3817b")])
def test_minifig_legs_hang_on_their_hips(hips, right, left):
    """As in 165 and 38 of the official models; BrickWright's own points miss each other by 0.35 and 1.3 LDU there."""
    i = "1 0 0 0 1 0 0 0 1"
    good = f"1 4 0 0 0 {i} {hips}.dat\n1 4 0 12 0 {i} {right}.dat\n1 4 0 12 0 1 0 0 0 0.7071 -0.7071 0 0.7071 0.7071 {left}.dat\n"
    r = check(good)
    assert r["ok"] and r["groups"]["count"] == 1, r["reasons"]
    assert overlaps(check(f"1 4 0 0 0 {i} {hips}.dat\n1 4 0 9 0 {i} {right}.dat\n"))
    assert overlaps(check(f"1 4 0 0 0 {i} {hips}.dat\n1 4 2 12 0 {i} {right}.dat\n"))
    assert check(f"1 4 0 0 0 {i} {hips}.dat\n1 4 -4 12 0 {i} {right}.dat\n")["groups"]["count"] == 2
