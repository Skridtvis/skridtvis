"""One list of joints (kit/known_joints) for the check and for the kit's own check (kit/checks): there is no second copy, both answer alike on
every joint of the list and beside it, and a place confirmed by a real build counts only as it was built."""
import math
import sys
from pathlib import Path

import pytest

from check import check
from conftest import ROOT
from kit_path import KIT
import hands  # noqa: F401  (loads the kit)
import checks
import known_joints
from known_joints.assemblies import ROWS, example

sys.path.insert(0, str(ROOT / "tests" / "check"))
from test_known import CASES, pair  # noqa: E402

PAIRS = [(f"{r.kind} {r.a}/{r.b}", text) for r in ROWS if (text := example(r))] + [(n, pair(*c[0])) for n, c in CASES.items()]
# The kit's own rule for a bar in a clip on one line is wider (2.1 LDU, by another measure) than the check's (0.4): the only cause of a difference.
KIT_ALONE = {("torch in a hand", 0, ""), ("figure 6260/6266", 2, "x"), ("figure 6260/6266", -2, "x"), ("figure 6260/6266", 4, "x"), ("figure 6260/6266", -4, "x"),
             ("figure, torso on hips 92241/92248", -2, "y"), ("figure, head on torso 92241/92198", 4, "y")}


def both(text, folder):
    file = folder / "m.ldr"
    file.write_text(text)
    kit, hand = checks.Model.load(str(file)), check(text)
    kit.joints()
    return (bool(kit.real), len(kit.components())), (bool(hand["overlaps"]), hand["groups"]["count"]), kit, hand


def moved(text, axis, by):
    a, b = text.splitlines()
    w = b.split()
    w[2 + axis] = f"{float(w[2 + axis]) + by:.6g}"
    return f"{a}\n{' '.join(w)}\n"


def test_there_is_no_second_list():
    ours = {f.name for f in (ROOT / "check").glob("*.*")}
    assert not ours & {f.name for f in (KIT / "known_joints").glob("*.*")} - {"__init__.py"}
    assert Path(known_joints.__file__).parent == KIT / "known_joints"
    assert sys.modules["check"].examine is sys.modules["known_joints.joints"].examine
    assert sys.modules["check"].holding is known_joints.holding is sys.modules["checks"].known_joints.holding
    assert len(PAIRS) == 241


def test_both_judge_the_joints_of_the_list_alike(tmp_path):
    other = {(name, 0, "") for name, text in PAIRS for k, h, *_ in [both(text, tmp_path)] if k != h}
    assert other == {x for x in KIT_ALONE if not x[1]}


@pytest.mark.parametrize("off", [2, 4, 8])
def test_beside_its_place_too(off, tmp_path):
    other, refused = set(), 0
    for name, text in PAIRS:
        for axis in range(3):
            for by in (off, -off):
                k, h, *_ = both(moved(text, axis, by), tmp_path)
                refused += k[0]
                if k != h:
                    other.add((name, by, "xyz"[axis]))
                    assert not k[0] and h[0]
    assert other == {x for x in KIT_ALONE if abs(x[1]) == off}
    assert refused > 1100      # of 1,446: most places beside a joint are overlaps, and stay so


@pytest.mark.parametrize("degrees", [x / 2 for x in range(176, 200)])
def test_the_stick_past_flat(degrees, tmp_path):
    for sign in (1, -1):
        c, s = math.cos(math.radians(degrees)), sign * math.sin(math.radians(degrees))
        k, h, *_ = both(pair("4592", "4593", (0, 0, 0), (1, 0, 0, 0, round(c, 6), round(s, 6), 0, round(-s, 6), round(c, 6))), tmp_path)
        assert k == h == (degrees > 90.5, 1)


# ---------------------------------------------------------------- confirmed by a real build: 26287 between two 6636

def line(part, at, turn):
    return f"1 4 {' '.join(f'{v:.6g}' for v in (*at, *turn))} {part}.dat\n"


def about_z(d):
    c, s = math.cos(math.radians(d)), math.sin(math.radians(d))
    return (c, -s, 0, s, c, 0, 0, 0, 1)


RIGHT, LEFT = (0, 1, 0, 0, 0, 1, 1, 0, 0), (0, -1, 0, 0, 0, -1, 1, 0, 0)   # the faces look at each other along x, the tiles stand along z
AXLE = (0, 0, -1, 0, 1, 0, 1, 0, 0)


def scene(joiner="26287", at=(0, 0, 0), turn=0, right=8.0, left=8.0, axle=0, axle_part="32062", tile="6636", tiles="rl"):
    return (line(joiner, at, about_z(turn)) + ("" if axle is None else line(axle_part, (at[0], at[1], at[2] + 30), tuple(
                sum(about_z(axle)[3 * i + k] * AXLE[3 * k + j] for k in range(3)) for i in range(3) for j in range(3))))
            + (line(tile, (right, 4, 8), RIGHT) if "r" in tiles else "") + (line(tile, (-left, 4, 8), LEFT) if "l" in tiles else ""))


def test_the_place_itself(tmp_path):
    k, h, kit, hand = both(scene(), tmp_path)
    assert k == h == (False, 3)                                            # no fault, and not joined: joiner with axle, tile, tile
    assert hand["tight_joints"] == {known_joints.CONFIRMED: 2}
    assert [w for _, _, w in kit.known] == [known_joints.CONFIRMED] * 2
    rows = checks.RULES["K-KNOWN"].fn(kit, {})
    assert [r["severity"] for r in rows] == ["P3"] and "holds in real parts x2" in rows[0]["detail"]
    assert not checks.RULES["K-COLLIDE"].fn(kit, {})


@pytest.mark.parametrize("turn", [90, 180])
def test_any_two_of_its_flats(turn, tmp_path):
    assert both(scene(turn=turn, axle=turn), tmp_path)[:2] == ((False, 3),) * 2


def test_in_another_order_and_another_place(tmp_path):
    assert both("".join(reversed(scene().splitlines(keepends=True))), tmp_path)[:2] == ((False, 3),) * 2
    assert both(scene(at=(0.003, 0, 12)), tmp_path)[:2] == ((False, 3),) * 2     # along the tiles, and a file's rounding


WRONG = {
    "1 LDU off to one side": dict(at=(1, 0, 0)), "0.2 LDU off to one side": dict(at=(0.2, 0, 0)),
    "one tile 1 LDU nearer": dict(right=7), "one tile 1 LDU further": dict(left=9), "deeper, both sides": dict(right=7.9, left=7.9), "a wider gap": dict(right=8.15, left=8.15),
    "turned 5 degrees with its axle": dict(turn=5, axle=5), "turned 10 degrees with its axle": dict(turn=10, axle=10), "no axle": dict(axle=None),
    "one tile only": dict(tiles="r"),
    "another joiner": dict(joiner="59443"), "a joiner of its shape": dict(joiner="26287", tile="4162"),
}


@pytest.mark.parametrize("name", WRONG)
def test_anything_else_is_an_overlap(name, tmp_path):
    k, h, kit, hand = both(scene(**WRONG[name]), tmp_path)
    assert k[0] and h[0], (k, h)
    assert known_joints.CONFIRMED not in hand["tight_joints"] and not kit.known


def test_a_pair_alone_never_counts():
    """The hands place parts pair by pair: they stay strict."""
    import bricklayer as bl
    from check import _placement
    from check.ldraw import read
    P = [_placement(bl.Element(p.part, bl.Color.WHITE), p.part, p.position, p.rotation) for p in read(scene(), 9).placed]
    assert known_joints.kind(P[0], P[2]) is None and not checks.interlock.explained(P[0], P[2])
    assert known_joints.confirmed(P, 0, 2) == known_joints.confirmed(P, 3, 0) == known_joints.CONFIRMED
