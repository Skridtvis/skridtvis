"""Left and right mean one thing everywhere, and put, base, stack and turn set a part's studs on the grid."""
import json
import math
import re

import pytest

import hands  # noqa: F401  (loads the kit)
import robot as kit
import slicekit
from check import check
from conftest import ROOT
from hands.draft import Draft
from kit_path import KIT

WAYS = {"up": (0, 0, 1), "down": (0, 0, -1), "front": (0, -1, 0), "back": (0, 1, 0), "left": (-1, 0, 0), "right": (1, 0, 0)}


def built(*ops):
    d = Draft()
    out = d.run(list(ops))
    assert out["ok"], out["log"]
    return d


def points(d, name, side):
    """Where a placed part's own side points, by its turn alone."""
    v = WAYS[side]
    R = d.r.m.named(name).pose.rotation.entries
    return tuple(round(sum(float(R[i][k]) * v[k] for k in range(3)), 6) + 0.0 for i in range(3))


# ---------------------------------------------------------------- sides
def test_every_table_of_the_kit_has_the_same_sides():
    from checks import wayin
    assert slicekit.DIRS == WAYS == kit.WAYS == wayin.SIDES
    assert {k: (float(v.x), float(v.y), float(v.z)) for k, v in kit.LOCAL.items()} == WAYS
    assert {k: (*v, 0) for k, v in kit.SIDES.items()} == {k: v for k, v in WAYS.items() if not v[2]}


@pytest.mark.parametrize("side", WAYS)
def test_a_word_is_its_direction_in_turn_and_pose(side):
    front = "up" if side not in ("up", "down") else "front"
    for op, at in (("turn", "at"), ("pose", "centre")):
        word, way = (built({"op": op, "part": "3024", "up": u, "front": front, at: [0, 0, 0]}).ldr() for u in (side, WAYS[side]))
        assert word == way


def test_the_reported_call():
    """turn with up "left": the top of the plate points to -x, the side `about` calls left."""
    d = built({"op": "turn", "part": "3024", "colour": "red", "up": "left", "front": "up", "at": [0, 0, 0], "name": "a"})
    assert points(d, "a", "up") == WAYS["left"]
    from server.words import ABOUT
    assert "-x is left, +x is right" in ABOUT and "-x is left, +x is right" in (ROOT / "hands" / "OPS.md").read_text()


@pytest.mark.parametrize("side", ("left", "right", "front", "back"))
def test_attach_aims_the_side_it_names(side):
    """An upright brick aimed with its own side at that side of the model is not turned; put at rot 0 has the same sides."""
    d = built({"op": "put", "part": "3003", "at": [0, 0, 0], "name": "core"},
              {"op": "attach", "part": "3004", "on": "core", "near": [1, .5, 4.75], "aim": {"up": [0, 0, 1], side: list(WAYS[side])}, "name": "a"})
    assert points(d, "a", side) == WAYS[side] and d.r.axis("a", side) == WAYS[side] and points(d, "a", "left") == WAYS["left"]


def test_a_pair_has_its_left_part_at_the_smaller_x():
    from server.words import ABOUT
    ops = [json.loads(m) for m in re.findall(r"^\{.*\}$", ABOUT, re.M)]
    pair = next(o for o in ops if o["op"] == "attach_pair")
    d = built(next(o for o in ops if o.get("name") == "core"), pair)
    assert d.r.where("eye_L")["center"][0] < pair["axis_x"] < d.r.where("eye_R")["center"][0]


# ---------------------------------------------------------------- the grid
def studs(d, name):
    return [kit._studs(c.position) for c in d.r.m.named(name).connectors if c.type.name in ("stud", "open_stud", "antistud") and abs(float(c.axis.z)) > .99]


def in_cells(at):
    return all(math.isclose((v - .5) % 1, 0, abs_tol=.002) or math.isclose((v - .5) % 1, 1, abs_tol=.002) for p in at for v in p[:2])


@pytest.mark.parametrize("rot", range(4))
@pytest.mark.parametrize("part", ["79393", "22385", "3831", "4761", "11212", "3068b", "25269"])
def test_put_sets_the_studs_in_the_cells(part, rot):
    d = built({"op": "put", "part": part, "at": [2, 3, 1], "rot": rot, "name": "a"})
    assert in_cells(studs(d, "a"))
    half = built({"op": "put", "part": part, "at": [2.5, 3, 1], "rot": rot, "name": "a"})
    assert [[round(b - a, 6) for a, b in zip(p, q)] for p, q in zip(sorted(studs(d, "a")), sorted(studs(half, "a")))] == [[.5, 0, 0]] * len(studs(d, "a"))


@pytest.mark.parametrize("rot, place", [(0, "0 -8 60"), (1, "0 -8 0"), (2, "60 -8 0"), (3, "60 -8 60")])
def test_the_round_corner_tile(rot, place):
    """79393: its corner lies where that of a plain 3 x 3 plate lies, in all four turns, and it holds on such a plate without an overlap."""
    one = built({"op": "put", "part": "79393", "at": [0, 0, 0], "rot": rot}).ldr()
    assert " ".join(one.split()[2:5]) == place
    d = built({"op": "put", "part": "11212", "at": [0, 0, 0]}, {"op": "put", "part": "79393", "at": [0, 0, 1], "rot": rot})
    v = check(d.ldr())
    assert v["ok"] and v["groups"]["count"] == 1, v["reasons"]


@pytest.mark.parametrize("part", ["12891", "3957a", "33291"])
def test_a_part_wider_than_its_stud_stands_on_the_grid(part):
    """The seagull, the antenna and the flower plate were on the grid before: `at` is the corner of the cell of their stud, not of their outline."""
    for rot in range(4):
        at = [c.position for c in built({"op": "put", "part": part, "at": [0, 0, 0], "rot": rot, "name": "a"}).r.m.named("a").connectors
              if c.type.name in ("tube", "antistud", "open_stud", "stud") and abs(float(c.axis.z)) > .99]
        assert at and all(math.isclose(float(p.x), .5, abs_tol=.002) and math.isclose(float(p.y), .5, abs_tol=.002) for p in at)


def test_only_a_part_off_the_grid_gets_another_cell():
    """Where even one upright stud or stud hole stands on whole or half studs from BrickWright's own cell, that cell stays."""
    import grid_cells
    from bricklayer.geometry.base import alignment_box_of
    from bricklayer.ldraw import partdata
    for part in ("3001", "3024", "3040b", "87087", "15068", "3957a", "33291", "27925", "4612", "32348", "2420"):
        rec = partdata.record(part)
        assert kit.el(part).alignment_box == alignment_box_of(rec.connector_set, rec.bounding_box), part
    assert (KIT / "grid_cells.py").is_file() and grid_cells.misses([], (0, 0)) is False
