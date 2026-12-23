"""The hands decide which connectors mate with the mated() the SDK's own model reads,
`bricklayer.modeling.build.mated`, which a kit may put its own in place of. The skill's kit does
(kit/figure_joints.py): a minifigure's arm or hand peg holds in its socket up to 1 LDU beside it, as LDraw files put
them (0.9 LDU for an arm, 0.46 for a hand). The SDK's own model then holds those pairs, so the hands must too: in
LeanBuild._mating, in `_ready` (a draft read back) and in `_sync` (parts laid after the read-back).

These tests put a stand-in over it, the rule of figure_joints.py in short,
and take it out again. Each test names the fault it is there to catch; each fails on the
engine when the three routes call connections.mated or connectors_mate directly."""
import math

import pytest

import bricklayer as bl
from bricklayer.geometry import connections
from bricklayer.geometry.connections import Matings, mate_pose
from bricklayer.modeling import build
from check import meet
from hands.engine import Hands, LeanBuild

PEGS = {"shoulder_peg": "shoulder_socket", "wrist_peg": "wrist_socket"}
LOOSE = 1.0  # LDU, as figure_joints.py


def _at(c):
    p = c.position.to_stud_units()
    return tuple(20 * float(getattr(p, k)) for k in "xyz")


def _loose_mated(plain):
    """A kit's mated(): the SDK's pairs, and a peg of an arm or a hand in its socket up to LOOSE apart (axes within 3 degrees)."""
    def mated(groups):
        found = plain(groups)
        pairs, used = set(found.pairs), set(found.connectors)
        flat = [(n, c) for n, g in enumerate(groups) for c in g]
        for n, a in flat:
            for m, b in flat:
                if m != n and PEGS.get(a.type.name) == b.type.name and math.dist(_at(a), _at(b)) <= LOOSE:
                    turn = abs(sum(float(getattr(a.axis, k)) * float(getattr(b.axis, k)) for k in "xyz"))
                    if turn > math.cos(math.radians(3.0)):
                        pairs.add((min(m, n), max(m, n))); used |= {a, b}
        return Matings(tuple(sorted(pairs)), frozenset(used))
    return mated


@pytest.fixture
def kit_mated(monkeypatch):
    """The SDK's model reads a kit's mated(), as it does once the kit is imported."""
    monkeypatch.setattr(build, "mated", _loose_mated(connections.mated))


def _conn(pid, kind):
    return [c for c in bl.Element(pid, bl.Color.WHITE).connectors if c.type.name == kind]


def _shift(pose, ldu):
    return bl.Pose(pose.rotation, pose.translation + bl.Position.from_stud_units(bl.Vec3(*(v / 20 for v in ldu))))


def _figure(arm=(0.9, 0, 0), hand=(0, 0, 0.46)):
    """[(element, pose)] of a torso 973, an arm 3818 and a hand 3820, the arm and hand pegs `arm` and `hand` LDU beside their sockets."""
    m = bl.LegoBuild()
    m.add_raw(bl.Element("973", bl.Color.RED), name="torso")
    sock = [c for c in m.named("torso").connectors if c.type.name == "shoulder_socket"][0]
    m.add_raw(bl.Element("3818", bl.Color.RED), _shift(mate_pose(_conn("3818", "shoulder_peg")[0], sock), arm), name="arm")
    ws = [c for c in m.named("arm").connectors if c.type.name == "wrist_socket"][0]
    m.add_raw(bl.Element("3820", bl.Color.YELLOW), _shift(mate_pose(_conn("3820", "wrist_peg")[0], ws), hand), name="hand")
    return [(leaf.content, leaf.pose) for leaf in m.flattened_placements]


def _model(cls, parts):
    m = cls()
    for e, p in parts:
        m.add_raw(e, p)
    return m


def _truth(m):
    """What the SDK's own model holds: build.mated over every connector of every part."""
    return build.mated([leaf.connectors for leaf in m.flattened_placements])


def _hands(parts, one_by_one=False):
    h = Hands()
    for k, (e, p) in enumerate(parts):
        h.m.add_raw(e, p, name=f"p{k}")
        if one_by_one:
            h._sync()
    h._sync()
    return h


# ---------------------------------------------------------------- the stand-in is what the fault needs
def test_the_stand_in_pairs_the_loose_pegs_and_the_sdk_does_not(kit_mated):
    m = _model(bl.LegoBuild, _figure())
    assert sorted(bl.LegoBuild._mating.func(m).pairs) == [(0, 1), (1, 2)]  # the SDK's own model, the kit's mated() in place
    assert connections.mated([leaf.connectors for leaf in m.flattened_placements]).pairs == ()


# ---------------------------------------------------------------- the three routes
def test_lean_mating_reads_the_kits_mated(kit_mated):
    """Fault: LeanBuild._mating calls connections.mated, not the model's build.mated (0 pairs where the SDK's model has 2)."""
    m = _model(LeanBuild, _figure())
    got, want = m._mating, _truth(m)
    assert sorted(got.pairs) == [(0, 1), (1, 2)]
    assert got.pairs == want.pairs and set(got.connectors) == set(want.connectors)
    assert len(m.connected_components) == 1  # the model's own query reads it: one piece, as in the SDK's model


def test_ready_reads_the_kits_mated(kit_mated):
    """Fault: Hands._ready (a draft read back) calls connections.mated: the pegs' sockets stay free."""
    h = _hands(_figure())
    assert h._base == 3
    h._ready(range(h._base))
    assert h._used == set(_truth(h.m).connectors) and len(h._used) == 4


@pytest.mark.parametrize("first", [0, 1, 2])
def test_ready_by_region_reads_the_kits_mated(kit_mated, first):
    """Fault as above, through the regional route: one part brought to state 2 at a time."""
    h = _hands(_figure())
    truth = set(_truth(h.m).connectors)
    for i in (first, *[j for j in range(3) if j != first]):
        h._ready([i])
        for j in range(3):
            mine = {c for c in h._conns(h._seen[j]) if c in h._used}
            assert mine == ({c for c in h._conns(h._seen[j]) if c in truth} if h._state[j] == 2 else set())


def test_later_parts_read_the_kits_mated(kit_mated):
    """Fault: `_sync` pairs a part laid after the read-back by connectors_mate alone: a peg 0.9 LDU loose is left out."""
    h = _hands(_figure(), one_by_one=True)
    assert h._base == 1
    h._ready(range(h._base))
    assert h._used == set(_truth(h.m).connectors) and len(h._used) == 4


def test_free_leaves_out_a_loose_socket(kit_mated):
    """The answer an op sees: the torso's shoulder socket that holds the arm is not free, as in the kit's own robot."""
    h = _hands(_figure())
    socks = [c for n, c in h.free(types=["shoulder_socket"])]
    assert len(socks) == 1  # of two sockets, the one that holds the arm is in use


# ---------------------------------------------------------------- the SDK's own answers stay
@pytest.mark.parametrize("arm,hand,pairs", [((0, 0, 0), (0, 0, 0), [(0, 1), (1, 2)]), ((0.9, 0, 0), (0, 0, 0.46), [])])
def test_without_a_kits_mated_the_answers_are_the_sdks(monkeypatch, arm, hand, pairs):
    """With BrickWright's own mated() (a kit that puts none in place), a peg beside its socket holds nothing."""
    monkeypatch.setattr(build, "mated", connections.mated)
    parts = _figure(arm, hand)
    m = _model(LeanBuild, parts)
    assert sorted(m._mating.pairs) == pairs == sorted(_truth(m).pairs)
    for one in (False, True):
        h = _hands(parts, one_by_one=one)
        h._ready(range(h._base))
        assert h._used == set(_truth(h.m).connectors)


@pytest.mark.parametrize("seed", range(6))
def test_mateable_keeps_pegs_up_to_loose_apart(seed):
    """Guard: the lean filter in front of mated() keeps a peg and its socket at any offset up to LOOSE, so a kit's mated()
    sees them (the filter keeps a point with a partner kind within a quarter of its 8 LDU cell)."""
    import random
    rnd = random.Random(seed)
    for _ in range(20):
        v = [rnd.gauss(0, 1) for _ in range(3)]
        r = rnd.uniform(0, LOOSE) / math.sqrt(sum(x * x for x in v))
        parts = _figure(arm=tuple(x * r for x in v), hand=tuple(x * r * 0.5 for x in reversed(v)))
        groups = [leaf.connectors for leaf in _model(bl.LegoBuild, parts).flattened_placements]
        kept = {c.type.name for g in meet.mateable(groups) for c in g}
        assert {"shoulder_peg", "shoulder_socket", "wrist_peg", "wrist_socket"} <= kept
