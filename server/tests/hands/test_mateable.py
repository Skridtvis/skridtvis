"""check/meet.py `mateable`, held to the way it worked before its points were read cheaply and its four grids asked in one
pass: the same connectors kept, the very objects in their order, on every scan of the recorded builds, of random, grown
and ball drafts, of turned and free parts, and of baseplates. The yardstick is mateable and _shared as they were
then, copied below; it is not to be edited."""
import random
from fractions import Fraction

import numpy as np
import pytest
from conftest import BUILDS, full_run, ops_of
from test_engine import random_ops
from test_regional import _ball_ops

import bricklayer as bl
from bricklayer.geometry.linalg import Mat3
from bricklayer.geometry.spatial import Pose, Position
from bricklayer.modeling.placement import Placement
from check import meet
from hands import Draft, Limits

L = Limits(ops_per_call=1000, seconds=900)


# ------------------------------------------------------------------ the yardstick: the plain, slow way
def _before(groups):
    groups = [list(g) for g in groups]
    flat = [c for g in groups for c in g]
    if not flat:
        return groups
    types = sorted({c.type for c in flat}, key=lambda t: t.name)
    kind_of = {t: n for n, t in enumerate(types)}
    kinds = np.array([kind_of[c.type] for c in flat], int)
    owner = np.repeat(np.arange(len(groups)), [len(g) for g in groups])
    world = np.array([[float(v) for v in c.position.to_stud_units()] for c in flat]).reshape(-1, 3) * meet.STUD
    keep = _kept_before(world, owner, kinds, types)
    out, n = [], 0
    for g in groups:
        out.append([c for c, k in zip(g, keep[n:n + len(g)].tolist()) if k])
        n += len(g)
    return out


def _kept_before(world, owner, kinds, types):
    sliding = meet._active_sliding_types(set(types))
    slides = np.array([t in sliding for t in types], bool)
    return _shared_before(world, owner, kinds, meet._partners(types)) | slides[kinds]


def _shared_before(points, owner, kinds, partners):
    out = np.zeros(len(points), bool)
    if not len(points):
        return out
    keys = [meet._cell_keys(np.floor(points / meet.CELL + k / 4).astype(np.int64)) for k in range(4)]
    asking = {}
    for kind, mates in enumerate(partners):
        if mates:
            asking.setdefault(mates, []).append(kind)
    for mates, mine in asking.items():
        a = np.flatnonzero(np.isin(kinds, mine))
        b = np.flatnonzero(np.isin(kinds, list(mates)))
        if not len(a) or not len(b):
            continue
        for key in keys:
            order = b[np.argsort(key[b], kind="stable")]
            cells = key[order]
            begin = np.flatnonzero(np.concatenate([[True], np.diff(cells) != 0]))
            cells, lo, hi = cells[begin], np.minimum.reduceat(owner[order], begin), np.maximum.reduceat(owner[order], begin)
            at = np.minimum(np.searchsorted(cells, key[a]), len(cells) - 1)
            there = cells[at] == key[a]
            out[a] |= there & ((lo[at] != hi[at]) | (lo[at] != owner[a]))
    return out


def _old_points(connectors):
    return np.array([[float(v) for v in c.position.to_stud_units()] for c in connectors]).reshape(-1, 3) * meet.STUD


# ------------------------------------------------------------------ helpers
def _same(groups):
    """mateable's answer is the yardstick's: the same objects, in the same order, group by group."""
    got, want = meet.mateable(groups), _before(groups)
    assert len(got) == len(want) == len(groups)
    assert [[id(c) for c in g] for g in got] == [[id(c) for c in g] for g in want]
    return sum(map(len, want)), sum(map(len, groups))


def _scans(monkeypatch, calls, limits=L):
    """Every scan mateable is handed while the calls run, each call read back from the stored draft (a cold load)."""
    seen, real = [], meet.mateable

    def spy(groups):
        groups = [list(g) for g in groups]
        seen.append(groups)
        return real(groups)
    monkeypatch.setattr(meet, "mateable", spy)
    data = None
    for ops in calls:
        d = Draft.loads(data, limits) if data else Draft(limits)
        d.run(ops)
        data = d.dumps()
    monkeypatch.undo()
    return seen, data


def _all_same(scans):
    assert scans
    kept = handed = 0
    for groups in scans:
        k, h = _same(groups)
        kept, handed = kept + k, handed + h
    return kept, handed


def _cut(ops, n):
    return [ops[round(len(ops) * k / n):round(len(ops) * (k + 1) / n)] for k in range(n)]


def _turn(rnd):
    """A rotation matrix off the grid."""
    q, r = np.linalg.qr(np.array([[rnd.gauss(0, 1) for _ in range(3)] for _ in range(3)]))
    q = q * np.sign(np.diag(r))
    if np.linalg.det(q) < 0:
        q[:, 0] = -q[:, 0]
    return Mat3.from_array(q)


# ------------------------------------------------------------------ the points
def test_the_points_are_those_of_to_stud_units_bit_for_bit():
    """meet._world gives the floats of the per-connector read it replaces, to the last bit (signed zeros included), on
    every connector of the recorded builds, on parts turned off the grid and moved off it, and on positions held as int,
    Fraction, huge and negative zero."""
    flat = []
    for name in BUILDS:
        m = Draft.loads(full_run(name)[0]).r.m
        flat += [c for leaf in m.flattened_placements for c in leaf.connectors]
    rnd = random.Random(7)
    for part in ("3001", "3700", "87994", "22890", "14419", "4085c", "3024"):
        el = bl.Element(part, bl.Color.WHITE)
        for pose in (Pose(_turn(rnd), Position(rnd.uniform(-50, 50), rnd.uniform(-50, 50), rnd.uniform(-9, 9))),
                     Pose(bl.Rotation.DEG_90.matrix, Position(3, 4, Fraction(5, 3))),
                     Pose(bl.Rotation.DEG_270.matrix, Position(Fraction(1, 3), -0.0, 2)),
                     Pose(Mat3.IDENTITY, Position(10 ** 15, -(10 ** 12), Fraction(10 ** 13, 3))),
                     Pose(_turn(rnd), Position(1e9 + 0.37, -3.7e5, 1e-9))):
            flat += list(Placement(el, pose).connectors)
    flat += [c.transformed(Pose(bl.Rotation.DEG_180.matrix, Position(0, 0, 0))) for c in bl.Element("3001", bl.Color.WHITE).connectors]
    got, want = meet._world(flat), _old_points(flat)
    assert got.dtype == want.dtype and got.shape == want.shape == (len(flat), 3)
    assert got.tobytes() == want.tobytes()


# ------------------------------------------------------------------ the kept connectors, scan by scan
@pytest.mark.parametrize("calls", [1, 20, "op"])
@pytest.mark.parametrize("name", BUILDS)
def test_recorded_builds_keep_what_they_kept(name, calls, monkeypatch):
    """Every scan of a recorded build, cut in calls, each call a cold load; then the whole model read back."""
    ops = ops_of(name)
    cuts = [[op] for op in ops] if calls == "op" else _cut(ops, calls)
    scans, data = _scans(monkeypatch, cuts)
    _all_same(scans)
    m = Draft.loads(data, L).r.m
    kept, handed = _same([leaf.connectors for leaf in m.flattened_placements])
    assert 0 < kept < handed


@pytest.mark.parametrize("seed", range(6))
def test_random_drafts_keep_what_they_kept(seed, monkeypatch):
    """Searches of every kind at random places (turned parts, refusals, removals), in four calls."""
    _all_same(_scans(monkeypatch, _cut(random_ops(seed, 40), 4))[0])


@pytest.mark.parametrize("seed", range(3))
def test_ball_drafts_keep_what_they_kept(seed, monkeypatch):
    """Ball joints turned to any angle, off the grid."""
    _all_same(_scans(monkeypatch, _cut(_ball_ops(seed), 3))[0])


def test_a_grown_draft_keeps_what_it_kept(monkeypatch):
    """500 bricks and plates in courses that bind, then a search on top: the cold load of a large ordinary model."""
    ops, h, k = [], 0, 0
    while len(ops) < 500:
        part, high = ("3020", 1) if k % 4 == 3 else ("3001", 3)
        for j in range(5):
            for i in range(5):
                if len(ops) < 500:
                    ops.append({"op": "put", "part": part, "at": [4 * i + 2 * (k % 2), 2 * j, h]})
        h, k = h + high, k + 1
    scans, data = _scans(monkeypatch, _cut(ops, 3) + [[{"op": "attach", "part": "3001", "near": [3, 1, h + 1.75], "aim": {"up": [0, 0, 1]}}]])
    _all_same(scans)
    m = Draft.loads(data, L).r.m
    kept, handed = _same([leaf.connectors for leaf in m.flattened_placements])  # the whole model's scan
    assert handed > 5000 and 0 < kept < handed


def test_baseplates_keep_what_they_kept(monkeypatch):
    """40 baseplates 4186 on one spot (stud meets stud everywhere, nothing of them mates), then bricks on them."""
    scans, _ = _scans(monkeypatch, [[{"op": "put", "part": "4186", "at": [0, 0, 0]} for _ in range(40)],
                                    [{"op": "attach", "part": "3001", "on": "p1_4186", "near": [2, 2, 1]},
                                     {"op": "stack", "part": "3001", "on": "p41_3001"},
                                     {"op": "put", "part": "4186", "at": [0, 0, 0]}]])
    kept, handed = _all_same(scans)
    assert handed > 40 * 2000 and kept < handed / 10


@pytest.mark.parametrize("seed", range(4))
def test_turned_and_free_parts_keep_what_they_kept(seed):
    """Parts placed freely: off-grid turns, the four quarter turns, coincident copies, jitter on both sides of
    BrickWright's tolerance and of the 2 LDU borders of the grids; as the model's frozensets and as ordered lists."""
    rnd = random.Random(seed)
    parts = ["3001", "3024", "3700", "87994", "4085c", "22890", "14419", "3023b", "6141", "3937", "3938", "32062", "4186"]
    places = []
    for i in range(60):
        el = bl.Element(rnd.choice(parts[:-1] if i else parts), bl.Color.WHITE)
        if places and rnd.random() < .3:  # a copy of an earlier one, maybe a hair off
            pose = rnd.choice(places).pose
            off = rnd.choice([0, 0.0099, 0.01, 0.0101, 0.1, 0.4, 1e-9])
            pose = Pose(pose.rotation, pose.translation + Position(off, rnd.choice([0, off]), 0))
        elif rnd.random() < .4:
            pose = Pose(_turn(rnd), Position(rnd.uniform(0, 6), rnd.uniform(0, 6), rnd.uniform(0, 4)))
        else:
            pose = Pose(rnd.choice(list(bl.Rotation)[:4]).matrix,
                        Position(rnd.randrange(6) + rnd.choice([0, .5]), rnd.randrange(6), Fraction(rnd.randrange(12), 3)))
        places.append(Placement(el, pose))
    groups = [p.connectors for p in places]
    _same(groups)
    _same([sorted(g, key=lambda c: (c.type.name, float(c.position.x), float(c.position.y), float(c.position.z))) for g in groups])
    _same([[]] + groups[:5] + [[]] + groups[5:])


def test_empty_and_lone_groups():
    assert meet.mateable([]) == [] and meet.mateable([[], []]) == [[], []]
    one = list(bl.Element("3001", bl.Color.WHITE).connectors)
    _same([one]), _same([[], one, []])


# ------------------------------------------------------------------ _shared alone, at its edges
def _cloud(rnd, n, owners, nkinds, spread, borders):
    """n points (LDU): on the 2 LDU borders of the grids, a hair either side of them, or anywhere; a few far out."""
    pts = np.empty((n, 3))
    for i in range(n):
        for j in range(3):
            v = 2.0 * rnd.randrange(-spread, spread) if rnd.random() < borders else rnd.uniform(-2 * spread, 2 * spread)
            pts[i, j] = rnd.choice([v, v, np.nextafter(v, np.inf), np.nextafter(v, -np.inf), v + 0.2, v - 0.19])
    owner = np.sort(np.array([rnd.randrange(owners) for _ in range(n)]))
    kinds = np.array([rnd.randrange(nkinds) for _ in range(n)])
    partners = []
    for t in range(nkinds):
        partners.append(frozenset(u for u in range(nkinds) if rnd.random() < .35))
    return pts, owner, kinds, partners


@pytest.mark.parametrize("one_pass", [True, False])
@pytest.mark.parametrize("seed", range(40))
def test_shared_answers_as_before(seed, one_pass, monkeypatch):
    """Point clouds on and around the grids' borders, crowded and sparse, in one pass and grid by grid."""
    monkeypatch.setattr(meet, "ONE_PASS_MOST", 10 ** 9 if one_pass else 0)
    rnd = random.Random(seed)
    n = rnd.choice([1, 2, 7, 60, 400, 3000])
    pts, owner, kinds, partners = _cloud(rnd, n, rnd.choice([1, 2, 5, 50]), rnd.choice([1, 3, 8]), rnd.choice([2, 10, 200]), .7)
    want = _shared_before(pts, owner, kinds, partners)
    assert np.array_equal(meet._shared(pts, owner, kinds, partners), want)


@pytest.mark.parametrize("far", ["past 2**60", "past one number", "near the int64 end"])
@pytest.mark.parametrize("one_pass", [True, False])
def test_shared_answers_as_before_over_wide_spans(far, one_pass, monkeypatch):
    """Far-flung points: cell numbers past 2**60 (renumbered by sorting when the grids are joined), and spans past one
    number (_cell_keys sorts), with crowds of close points at both ends."""
    monkeypatch.setattr(meet, "ONE_PASS_MOST", 10 ** 9 if one_pass else 0)
    rnd = random.Random(len(far))
    pts, owner, kinds, partners = _cloud(rnd, 300, 20, 3, 5, .7)
    if far == "past 2**60":
        pts[::3] += 8 * 2 ** 20.4
    else:
        d = 1e15 if far == "past one number" else 1e18
        pts[::3] += d
        pts[2::5, 2] -= d
    keys = [meet._cell_keys(np.floor(pts / meet.CELL + k / 4).astype(np.int64)) for k in range(4)]
    if far == "past 2**60":
        assert max(int(k.max()) for k in keys) >= 2 ** 60  # the joined numbering's sorting path is the one taken
    else:
        assert max(int(k.max()) for k in keys) < len(pts)  # _cell_keys numbered by sorting
    want = _shared_before(pts, owner, kinds, partners)
    assert want.any() and not want.all()
    assert np.array_equal(meet._shared(pts, owner, kinds, partners), want)


@pytest.mark.parametrize("far", [-1e20, -1e300, -np.inf])
@pytest.mark.parametrize("axis", [0, 2])
def test_shared_keeps_no_extra_point_past_the_int64_edge(far, axis, monkeypatch):
    """A point past the int64 edge (cast saturates, the cell numbers wrap below 0) must not share a joined number with
    cell 0 of its grid: two lone points of owner 0 at the origin and one of owner 1 far off keep nothing, as before."""
    monkeypatch.setattr(meet, "ONE_PASS_MOST", 10 ** 9)
    pts = np.array([[0.0, 0.0, 0.0], [1.0, 1.0, 1.0], [0.0, 0.0, 0.0]])
    pts[2, axis] = far
    owner, kinds, partners = np.array([0, 0, 1]), np.zeros(3, int), [frozenset({0})]
    with np.errstate(all="ignore"):
        want = _shared_before(pts, owner, kinds, partners)
        got = meet._shared(pts, owner, kinds, partners)
    assert not want.any()
    assert np.array_equal(got, want)


# ------------------------------------------------------------------ the change in place (fails when it is undone)
def test_mateable_makes_no_vector_per_connector(monkeypatch):
    """The point of the change: no Position.to_stud_units() per connector in front of BrickWright's own pass."""
    m = Draft.loads(full_run("crab")[0]).r.m
    groups = [leaf.connectors for leaf in m.flattened_placements]
    made, real = [], Position.to_stud_units

    def count(self):
        made.append(1)
        return real(self)
    monkeypatch.setattr(Position, "to_stud_units", count)
    meet.mateable(groups)
    assert sum(map(len, groups)) > 100 and made == []


def test_small_scans_ask_the_four_grids_in_one_pass(monkeypatch):
    """Up to ONE_PASS_MOST points the four grids are numbered together and asked once; above it, one at a time."""
    joined, real = [], meet._one_numbering

    def spy(keys):
        joined.append(len(keys))
        return real(keys)
    monkeypatch.setattr(meet, "_one_numbering", spy)
    m = Draft.loads(full_run("crab")[0]).r.m
    groups = [leaf.connectors for leaf in m.flattened_placements]
    meet.mateable(groups)
    assert joined == [4]
    joined.clear()
    monkeypatch.setattr(meet, "ONE_PASS_MOST", 10)
    _same(groups)
    assert joined == [1, 1, 1, 1]
