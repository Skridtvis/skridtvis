"""Parts that hold each other although the part data knows no joint between them, and groups that touch or do not.

The good poses are those of the LDraw library's own assemblies (the file is named) or of official sets; each has wrong
variants that must not count as joined.
"""
import json
import math
from pathlib import Path

import pytest

from check import check

I = (1, 0, 0, 0, 1, 0, 0, 0, 1)


def line(part, at=(0, 0, 0), turn=I):
    return f"1 4 {' '.join(map(str, at))} {' '.join(map(str, turn))} {part}.dat\n"


def about(axis, degrees):
    c, s = round(math.cos(math.radians(degrees)), 6), round(math.sin(math.radians(degrees)), 6)
    return {"x": (1, 0, 0, 0, c, -s, 0, s, c), "y": (c, 0, s, 0, 1, 0, -s, 0, c), "z": (c, -s, 0, s, c, 0, 0, 0, 1)}[axis]


# name: (first part at the origin, second part, [good places], [wrong places])
CASES = {
    "turntable, 3403c01": ("3403", "3404", [((0, 0, 0), I), ((0, 0, 0), about("y", 37))],
                           [((0, -3, 0), I), ((4, 0, 0), I), ((0, 0, 0), about("x", 15))]),
    "glass in a train window, 4033c01": ("4033", "4034", [((0, 0, 0), I)], [((0, -60, 0), I), ((0, 0, -4), I), ((0, 0, 0), about("y", 15))]),
    "figure hips and legs, 92820": ("92248", "92252", [((0, 47.4, -2.7), I)], [((0, 51.4, -2.7), I), ((3, 47.4, -2.7), I)]),
    "figure torso and arm, 92456": ("92241", "92244", [((11, 0, 0), I), ((11, 0, 0), about("x", 60))],
                                    [((14, 0, 0), I), ((11, 3, 0), I), ((11, 0, 0), about("z", 20))]),
    "minifigure hand in its arm": ("3818", "3820", [((-5.2, 18.8, -10.3), (1, 0, 0, 0, 0.7071, -0.7071, 0, 0.7071, 0.7071))],
                                   [((-5.2, 21.8, -13.3), (1, 0, 0, 0, 0.7071, -0.7071, 0, 0.7071, 0.7071)), ((-5.2, 18.8, -10.3), I)]),
    "helmet on a head": ("3626b", "2446", [((0, 0, 0), I), ((0, 0, 0), about("y", 30))], [((0, -4, 0), I), ((0, 0, 4), I)]),
    "visor on a helmet": ("2446", "2447", [((0, 0, 0), I), ((0, 1.9, 4.6), about("x", -45))], [((0, 0, -4), I)]),
    # the next three as official sets write them
    "tyre on a rim, 4624c03": ("4624", "3139", [((0, 0, 0), (0, 0, -1, 0, 1, 0, 1, 0, 0)), ((0, 0, 0), (0, 0, 1, 0, 1, 0, -1, 0, 0))],
                               [((0, 0, 0), I), ((0, 0, 4), (0, 0, -1, 0, 1, 0, 1, 0, 0)), ((0, 4, 0), (0, 0, -1, 0, 1, 0, 1, 0, 0))]),
    "end of a hose": ("752", "755", [((0, 0, 0), (1, 0, 0, 0, -1, 0, 0, 0, -1)), ((0, 0, 0), (-1, 0, 0, 0, -1, 0, 0, 0, 1))],
                      [((0, -5, 0), (1, 0, 0, 0, -1, 0, 0, 0, -1)), ((0, 0, 0), about("x", 160))]),
    "hinge plates, turned": ("313", "314e", [((0, 0, 0), I), ((0, 0, 0), about("x", -15)), ((0, 0, 0), about("x", -45))],
                             [((4, 0, 0), I), ((0, 0, 0), about("y", 15))]),
}


def groups(r):
    return r["groups"]["count"]


@pytest.mark.parametrize("name", [n for n in CASES if CASES[n][2]])
def test_a_known_assembly_is_one_group(name):
    a, b, good, _ = CASES[name]
    for at, turn in good:
        r = check(line(a) + line(b, at, turn))
        assert groups(r) == 1, (at, turn, r["reasons"])
        swapped = check(line(b, at, turn) + line(a))
        assert groups(swapped) == 1


@pytest.mark.parametrize("name", [n for n in CASES if CASES[n][3]])
def test_off_its_place_it_does_not_count(name):
    a, b, _, wrong = CASES[name]
    for at, turn in wrong:
        r = check(line(a) + line(b, at, turn))
        assert groups(r) == 2 and not r["ok"], (at, turn)


def test_every_listed_joint_passes_at_its_place_and_not_beside_it():
    """Each entry against itself: at its own place one group; 2 LDU off, or tilted by 15 degrees, two."""
    from known_joints.assemblies import ROWS, example
    assert len(ROWS) > 100
    for row in ROWS:
        good, off = example(row), example(row, off=2.0)
        if good is None:
            continue
        assert groups(check(good)) == 1, row
        if groups(check(off)) != 2:     # the part data may know this joint at a place near by
            assert False, (row, check(off)["reasons"])


def test_prints_count_as_their_plain_part():
    r = check(line("3626bp01") + line("2446"))
    assert groups(r) == 1


# --- groups that touch ------------------------------------------------------------------------------------------------

def reason(r):
    (x,) = [x for x in r["reasons"] if x["code"] == "separate_groups"]
    return x


def test_parts_that_touch_without_a_known_joint_are_doubtful():
    """A rock in two halves (30294c01 of the LDraw library): nothing is known about how they hold."""
    r = check(line("30293") + line("30294", (0, 64, 0)))
    assert r["verdict"] == "doubtful" and r["ok"] is False and groups(r) == 2
    x = reason(r)
    assert x["sure"] is False and "no joint known" in x["detail"] and "may still hold" in x["detail"] and x["lines"] == [1, 2]
    assert r["groups"]["touching"] == 1 and r["groups"]["sizes"] == [1, 1]
    json.dumps(r)


def test_parts_that_touch_nothing_fail():
    r = check(line("30293") + line("30294", (0, -60, 0)))
    assert r["verdict"] == "failed" and reason(r)["sure"] is True and r["groups"]["touching"] == 0


def test_one_loose_part_is_enough():
    r = check(line("30293") + line("30294", (0, 64, 0)) + line("3005", (200, 0, 0)))
    assert r["verdict"] == "failed" and groups(r) == 3
    x = reason(r)
    assert x["sure"] is True and x["lines"] == [3] and "touch nothing" in x["detail"] and "may still hold" in x["detail"]


@pytest.mark.parametrize("text", [
    line("3005") + line("3005", (20, 0, 0)), line("3001") + line("3001", (80, 0, 0)), line("3020") + line("3069b", (50, 0, 0))])
def test_plain_bricks_side_by_side_do_not_hold(text):
    """All their joints are known, so there is no doubt: they only touch."""
    r = check(text)
    assert r["verdict"] == "failed" and "only touch" in reason(r)["detail"]


def test_a_chain_of_touches_is_followed():
    """Rock on rock; a brick beside a brick that is fixed to nothing else."""
    text = line("30293") + line("30294", (0, 64, 0)) + line("30293", (200, 0, 0)) + line("30294", (200, 64, 0))
    r = check(text)
    assert r["verdict"] == "failed" and r["groups"]["touching"] == 2     # two rocks, far from each other


def test_an_overlap_stays_a_failure():
    r = check(line("30293") + line("30293", (5, 0, 0)))
    assert r["verdict"] == "failed"


# --- large plates -----------------------------------------------------------------------------------------------------

def test_the_shortcut_for_joints_finds_what_brickwright_finds():
    """Connectors that meet nobody are left out before BrickWright compares them."""
    from pathlib import Path

    import bricklayer as bl
    from bricklayer.geometry.connections import mated

    from check import _placement
    from check.ldraw import read
    from check.meet import joined
    for f in sorted((Path(__file__).parent / "models").glob("*.ldr")):
        placed = [_placement(bl.Element(p.part, bl.Color.WHITE), p.part, p.position, p.rotation) for p in read(f.read_text(), None).placed]
        assert set(joined(placed)) == set(mated([p.connectors for p in placed]).pairs), f.name


def test_a_field_of_baseplates_costs_little():
    """Each has 1,024 studs; 300 of them took 2.8 s and 590 MB."""
    field = "".join(line("3811", (960 * (k % 50), 0, 960 * (k // 50))) for k in range(300))
    check(line("3811"))
    r = check(field)
    assert groups(r) == 300 and r["timing_ms"]["total"] < 2000


def _placed(text):
    import bricklayer as bl

    from check import _placement
    from check.ldraw import read
    return [_placement(bl.Element(p.part, bl.Color.WHITE), p.part, p.position, p.rotation) for p in read(text, None).placed]


def _doubled(text):
    """Every part twice in its own place: every kind of connector then meets a copy of itself."""
    return "".join(x + x if x.startswith("1 ") else x for x in text.splitlines(keepends=True))


def _handed(monkeypatch):
    """What joined() hands BrickWright's mated(): the groups, kept in a list."""
    from check import meet
    handed, real = [], meet.sdk_build.mated
    monkeypatch.setattr(meet.sdk_build, "mated", lambda groups: handed.append(groups) or real(groups))
    return handed


def test_the_filter_hands_brickwright_every_joint_and_little_else(monkeypatch):
    """The models, each doubled in place, and baseplates laid on doubled bricks. Every connector BrickWright joins
    unfiltered is handed to it, the answer is the same, and no connector is handed without a connector of another part
    of a kind it can mate with within a cell (sliding kinds excepted, as they mate from afar)."""
    import numpy as np
    from bricklayer.geometry.connections import _active_sliding_types, mated, mating_rule

    from check.meet import CELL, STUD, joined

    def seen(matings, groups):
        return {(n, c.type.name, tuple(round(float(v), 3) for v in c.position.to_stud_units()))
                for n, g in enumerate(groups) for c in g if c in matings.connectors}

    models = sorted((Path(__file__).parent / "models").glob("*.ldr"))
    texts = {f.name: f.read_text() for f in models}
    texts |= {f"{f.name}, doubled": _doubled(f.read_text()) for f in models}
    texts |= {f"{f.name}, doubled, on baseplates": line("4186") * 3 + _doubled(f.read_text()) for f in models[:3]}
    handed = _handed(monkeypatch)
    for name, text in texts.items():
        placed = _placed(text)
        whole = [p.connectors for p in placed]
        plain = mated(whole)
        handed.clear()
        assert set(joined(placed)) == set(plain.pairs), name
        lean = handed[-1]
        assert seen(mated(lean), lean) == seen(plain, whole), name

        flat = [(n, c) for n, g in enumerate(lean) for c in g]
        sliding = _active_sliding_types({c.type for g in whole for c in g})
        every = [(n, c) for n, g in enumerate(whole) for c in g]
        at = np.array([[float(v) for v in c.position.to_stud_units()] for _, c in every]).reshape(-1, 3) * STUD
        who = np.array([n for n, _ in every])
        for n, c in flat:
            if c.type in sliding:
                continue
            here = np.array([float(v) for v in c.position.to_stud_units()]) * STUD
            near = np.flatnonzero((np.abs(at - here) < CELL + 1e-6).all(axis=1) & (who != n))
            assert any(mating_rule(c.type, every[m][1].type) is not None for m in near), (name, c.type.name)


def test_baseplates_in_one_place_cost_little(monkeypatch):
    """110 baseplates 4186 laid in one place: each has 2,304 studs and nothing else, stud cannot mate with stud, so
    BrickWright is handed no connector at all. Handed every stud that meets another, as it once was, its sweep held
    2,304 x 110 x 109 / 2 pairs of them, about 2 GB, and the cloud's workers stopped."""
    import tracemalloc

    from check import meet
    handed, real = [], meet.sdk_build.mated
    # count before asking BrickWright, so a filter that lets the studs through fails here and does not fill the memory
    monkeypatch.setattr(meet.sdk_build, "mated", lambda groups: handed.append(sum(map(len, groups))) or real(groups if handed[-1] < 1000 else []))
    placed = _placed(line("4186") * 110)
    meet.joined(placed[:2])
    tracemalloc.start()
    try:
        assert meet.joined(placed) == ()
        peak = tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()
    assert handed[-1] == 0
    assert peak < 50 * 2**20, f"{peak / 2**20:.0f} MB"


def test_too_many_connection_points_stop_the_check():
    field = "".join(line("3811", (960 * k, 0, 0)) for k in range(4))
    r = check(field, {"points": 4000})
    assert [x["code"] for x in r["reasons"]] == ["too_many_points"] and r["verdict"] == "failed"
    assert check(field, {"points": None})["groups"]["count"] == 4
