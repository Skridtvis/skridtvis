"""Places where BrickWright's data or the LDraw drawings are wrong (kit/known_joints/known.py), each with wrong variants that stay refused.

Every good pose is one used in several official sets; the first part stands unturned at the origin.
"""
import math

import pytest

from check import check

I = (1, 0, 0, 0, 1, 0, 0, 0, 1)
Z90 = (0, 0, 1, 0, 1, 0, -1, 0, 0)      # about y


def pair(a, b, at, turn=I):
    return f"1 4 0 0 0 1 0 0 0 1 0 0 0 1 {a}.dat\n1 4 {' '.join(map(str, at))} {' '.join(map(str, turn))} {b}.dat\n"


def lean(degrees):
    c, s = math.cos(math.radians(degrees)), math.sin(math.radians(degrees))
    return (1, 0, 0, 0, round(c, 6), round(s, 6), 0, round(-s, 6), round(c, 6))


HAND = (1, 0, 0, 0, 0.97, -0.243, 0, 0.243, 0.97)
CASES = {
    "tyre on a wheel that is part of its plate": (("122c01", "3641", (30, 6, 0), Z90), 1, [
        ("122c01", "3641", (27, 6, 0), Z90), ("122c01", "3641", (30, 8, 0), Z90), ("122c01", "3641", (30, 6, 4), Z90)]),
    "tyre 1 LDU along the axle": (("6014", "6015", (0, 0, -5), I), 1, [
        ("6014", "6015", (0, 0, -3), I), ("6014", "6015", (2, 0, -5), I), ("6014", "6015", (0, 0, -1), I)]),
    "control stick folded flat": (("4592", "4593", (0, 0, 0), lean(90)), 1, [
        ("4592", "4593", (0, 0, 0), lean(100)), ("4592", "4593", (0, 2, 0), lean(90)), ("4592", "4593", (0, 0, 2), lean(90)),
        ("4592", "4593", (0, 0, 0), (0.707, 0.707, 0, 0, 0, -1, -0.707, 0.707, 0))]),
    "segments of one hose": (("754", "754", (0, 2.5, 0), I), 1, [
        ("754", "754", (2.5, 2, 0), I), ("754", "754", (0, 0, 0), I), ("754", "754", (0, 2.5, 0), (0, -1, 0, 1, 0, 0, 0, 0, 1))]),
    "16 and 16 teeth": (("4019", "4019", (0, 40, 0), I), 2, [("4019", "4019", (0, 38, 0), I), ("4019", "4019", (0, 36, 0), I)]),
    "8 and 24 teeth": (("3647", "3648b", (40, 0, 0), I), 2, [("3647", "3648b", (38, 0, 0), I), ("3647", "3648b", (36, 0, 0), I)]),
    "bevel gears at a right angle": (("6589", "6589", (17, 0, 17), (0, 0, -1, 0, 1, 0, 1, 0, 0)), 2, [
        ("6589", "6589", (15, 0, 17), (0, 0, -1, 0, 1, 0, 1, 0, 0)), ("6589", "6589", (15, 0, 15), (0, 0, -1, 0, 1, 0, 1, 0, 0))]),
    "worm and gear": (("3648b", "4716", (0, -40, 0), (0, 0, 1, 0, -1, 0, 1, 0, 0)), 2, [
        ("3648b", "4716", (0, -38, 0), (0, 0, 1, 0, -1, 0, 1, 0, 0)), ("3648b", "4716", (0, -36, 0), (0, 0, 1, 0, -1, 0, 1, 0, 0))]),
    "torch in a hand": (("3820", "3959", (0, -12.6, -12.1), HAND), None, [
        ("3820", "3959", (2, -12.6, -12.1), HAND), ("3820", "3959", (0, -12.6, -10.1), HAND), ("3820", "3959", (0, -16.6, -12.1), HAND)]),
    "right leg on a stud": (("3005", "3816", (10, -28, 0), I), 1, [
        ("3005", "3816", (12, -28, 0), I), ("3005", "3816", (10, -26, 0), I), ("3005", "3816", (10, -28, 4), I)]),
    "left leg on a stud": (("3005", "3817", (-10, -28, 0), I), 1, [
        ("3005", "3817", (-12, -28, 0), I), ("3005", "3817", (-10, -26, 0), I)]),
    "stud under a right wedge": (("3005", "41747", (20, -24, -10), I), 1, [
        ("3005", "41747", (22, -24, -10), I), ("3005", "41747", (20, -22, -10), I), ("3005", "41747", (28, -24, -10), I)]),
    "stud under a left wedge": (("3005", "41748", (-20, -24, -10), I), 1, [
        ("3005", "41748", (-22, -24, -10), I), ("3005", "41748", (-20, -22, -10), I)]),
    "stud under the tip of a curved slope": (("3005", "50967", (0, -24, 130), I), 1, [
        ("3005", "50967", (0, -24, 132), I), ("3005", "50967", (2, -24, 130), I), ("3005", "50967", (0, -22, 130), I)]),
    "studs under a cylinder": (("3004", "30360", (0, -10, -20), Z90), 1, [
        ("3004", "30360", (0, -10, -22), Z90), ("3004", "30360", (2, -10, -20), Z90), ("3004", "30360", (0, -8, -20), Z90)]),
}


def overlaps(r):
    return [x for x in r["reasons"] if x["code"] == "overlap"]


@pytest.mark.parametrize("name", CASES)
def test_a_known_place_passes(name):
    good, groups, _ = CASES[name]
    r = check(pair(*good))
    assert not r["overlaps"], r["reasons"]
    assert sum(r["tight_joints"].values()) == 1
    if groups:
        assert r["groups"]["count"] == groups


@pytest.mark.parametrize("name,wrong", [(n, w) for n, c in CASES.items() for w in c[2]], ids=str)
def test_the_same_parts_off_that_place_are_refused(name, wrong):
    r = check(pair(*wrong))
    assert r["overlaps"] == 1 and not r["ok"], r


def test_a_stick_holds_at_any_angle():
    for degrees in (0, 45, 75, -60):
        r = check(pair("4592", "4593", (0, 0, 0), lean(degrees)))
        assert r["ok"] and r["groups"]["count"] == 1, degrees
    assert check(pair("4592", "4593", (0, -4, 0)))["groups"]["count"] == 2


def test_meshing_gears_do_not_hold_each_other():
    assert check(pair("4019", "4019", (0, 40, 0)))["reasons"][0]["code"] == "separate_groups"


# --- sure and possible ------------------------------------------------------------------------------------------------

ARM = (0.985, -0.17, 0, 0.17, 0.985, 0, 0, 0, 1)


def test_an_overlap_of_one_ldu_is_only_possible():
    """15 authors draw the arm at 9 LDU, where it fits; 3 draw it at 8."""
    assert not check(pair("973", "3818", (-15.5, 9, 0), ARM))["overlaps"]
    r = check(pair("973", "3818", (-15.5, 8, 0), ARM))
    (o,) = overlaps(r)
    assert o["sure"] is False and r["possible_overlaps"] == r["overlaps"] == 1 and not r["ok"]
    assert "cannot tell" in o["detail"]


def test_bricks_pressed_into_each_other():
    r = check(pair("3001", "3001", (0, -23, 0)))
    assert not r["ok"] and overlaps(r)[0]["sure"] is False and r["possible_overlaps"] == 1
    for y in (-22, -20, -12):
        r = check(pair("3001", "3001", (0, y, 0)))
        assert r["verdict"] == "failed" and overlaps(r)[0]["sure"] and r["possible_overlaps"] == 0
    for x in (78, 76, 40):
        assert check(pair("3001", "3001", (x, 0, 0)))["verdict"] == "failed"


def test_two_parts_in_one_place_are_no_doubt():
    """Their surfaces coincide, so a depth measured from the surface is 0."""
    for part in ("3001", "3069b", "3062b", "3626b", "2780"):
        for at in ((0, 0, 0), (0.1, 0, 0), (0, 0.3, 0)):
            assert overlaps(check(pair(part, part, at)))[0]["sure"], (part, at)


def test_a_model_with_doubts_only():
    """Two bricks side by side on one, the second turned by 4 degrees on its stud, so that its corner presses."""
    r = check("1 4 0 0 0 1 0 0 0 1 0 0 0 1 3001.dat\n1 4 -10 -24 10 1 0 0 0 1 0 0 0 1 3005.dat\n"
              "1 4 10 -24 10 0.99756 0 0.06976 0 1 0 -0.06976 0 0.99756 3005.dat\n")
    assert r["verdict"] == "doubtful" and not r["ok"] and r["overlaps"] == r["possible_overlaps"] == 1, r["reasons"]


def test_the_verdict_is_in_every_answer():
    assert check(pair("3001", "3001", (0, -24, 0)))["verdict"] == "passed"
    assert check("")["verdict"] == "failed"
    assert check(pair("3001", "3001", (0, -400, 0)))["verdict"] == "failed"     # two groups: no doubt about that
    both = pair("3001", "3001", (0, -23, 0)) + "1 4 0 10 0 1 0 0 0 1 0 0 0 1 3001.dat\n"
    r = check(both, {"reasons": 1})
    assert r["verdict"] == "failed" and r["possible_overlaps"] < r["overlaps"]


# --- two parts the library turned ------------------------------------------------------------------------------------

def test_a_frame_drawn_before_the_library_turned_it():
    """As in the 4 sets with 2780 at this place: pins in the end holes, which lie along z the old way."""
    old = "1 4 0 0 0 0 0 1 0 1 0 -1 0 0 32531.dat\n1 0 40 10 -20 1 0 0 0 1 0 0 0 1 2780.dat\n1 0 40 10 20 1 0 0 0 1 0 0 0 1 2780.dat\n"
    new = "1 4 0 0 0 1 0 0 0 1 0 0 0 1 32531.dat\n1 0 40 10 -20 1 0 0 0 1 0 0 0 1 2780.dat\n1 0 40 10 20 1 0 0 0 1 0 0 0 1 2780.dat\n"
    results = [check(old), check(new)]
    assert all(r["ok"] for r in results), [r["reasons"] for r in results]
    assert sorted(len(r["notes"]) for r in results) in ([0, 0], [0, 1])
    beside = "1 4 0 0 0 1 0 0 0 1 0 0 0 1 {0}.dat\n1 4 0 0 {1} 1 0 0 0 1 0 0 0 1 32018.dat\n"
    r = check(beside.format("32532", 70))       # the old way the frame ends at z 60, so the beam lies beside it
    assert not r["overlaps"] and "turned" in r["notes"][0]
    assert not check(beside.format("32532", 90))["notes"]
    assert check(beside.format("32532", 60))["overlaps"] == 1      # wrong either way


# --- a heap of parts in one place ------------------------------------------------------------------------------------

def test_a_heap_stops_early():
    r = check("1 4 0 0 0 1 0 0 0 1 0 0 0 1 3001.dat\n" * 3000)
    assert [x["code"] for x in r["reasons"]] == ["too_many_overlaps"] and not r["ok"] and r["parts"] == 3000
    assert "20,000" in r["reasons"][0]["detail"] and r["verdict"] == "failed"
    assert r["timing_ms"]["total"] < 10_000


def test_the_heap_limit_is_a_setting():
    heap = "1 4 0 0 0 1 0 0 0 1 0 0 0 1 3005.dat\n" * 12      # 66 pairs
    assert check(heap, {"pairs": 65})["reasons"][0]["code"] == "too_many_overlaps"
    assert check(heap, {"pairs": 66})["overlaps"] == 66
    assert check(heap, {"pairs": None})["overlaps"] == 66
