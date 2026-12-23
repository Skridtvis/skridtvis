"""The kit's own check (kit/checks) and the hands' check judge the control stick in its base alike, at every angle and beside its place."""
import math

import pytest

from check import check
from conftest import ROOT  # noqa: F401  (sets the path)
import hands  # noqa: F401  (loads the kit)
import checks

PLACES = [((0, 0, 0), d) for d in range(-120, 121, 15)] + [((0, -2, 0), d) for d in (0, 60, 90, 105)] + [
    (at, d) for d in (0, 70) for at in ((0, -4, 0), (0, -1, 0), (0, 1, 0), (0, 2, 0), (2, 0, 0))]


@pytest.mark.parametrize("at,degrees", PLACES, ids=str)
def test_the_control_stick(at, degrees, tmp_path):
    c, s = math.cos(math.radians(degrees)), math.sin(math.radians(degrees))
    text = f"1 4 0 0 0 1 0 0 0 1 0 0 0 1 4592.dat\n1 4 {at[0]} {at[1]} {at[2]} 1 0 0 0 {c:.6f} {s:.6f} 0 {-s:.6f} {c:.6f} 4593.dat\n"
    file = tmp_path / "m.ldr"
    file.write_text(text)
    kit, hand = checks.Model.load(str(file)), check(text)
    joints = kit.joints()
    assert bool(kit.real) == bool(hand["overlaps"])
    assert len(kit.components()) == hand["groups"]["count"]
    assert sum(joints.values()) <= 1  # one joint, also where the shapes rub
    if at == (0, 0, 0):
        assert joints and bool(kit.real) == (abs(degrees) > 90)
