"""Which parts are joined, and which of the groups that are not joined at least touch.

`joined` is BrickWright's own answer for less work. A connector that meets no connector of another part it can mate with
cannot join anything, so it is dropped with a few sorted arrays before BrickWright makes an object of it. 1,000 of the largest
baseplates have 2.3 million of them, which took 9 s and 1.3 GB. Meeting any connector is not enough: 110 baseplates laid in one
place meet each other's studs everywhere, stud cannot mate with stud, and BrickWright's own sweep over those pairs grew with the
square of the copies, past 1.5 GB.
"""
from __future__ import annotations

import re
from functools import lru_cache
from itertools import compress
from operator import attrgetter

import bricklayer as bl
import fcl
import numpy as np

from bricklayer.geometry import collision
from bricklayer.geometry.collision import POSE_CACHE_SIZE, pose_resting, relative_pose
from bricklayer.geometry.connections import _active_sliding_types, mating_rule
from bricklayer.geometry.spatial import STUDS_PER_BRICK

from bricklayer.modeling import build as sdk_build  # its `mated` is BrickWright's own with the kit's loose arm and hand joints added

from known_joints.known import name_of  # kit/known_joints, by way of check/corrections.py

STUD = 20.0      # LDU
CELL = 8.0        # LDU; far above BrickWright's tolerance of 0.2 and 0.24 LDU, below the space between two studs
TOUCH = 1.0       # LDU between BrickWright's shapes, which leave 0.5 between two parts that touch as drawn. The assemblies
                  # of the LDraw library are up to 0.9 apart here.
MOST_LOOKS = 50_000  # pairs of neighbours looked at for touching; past it the rest count as not touching, and that is said
ONE_PASS_MOST = 4_000  # points: up to this many, _shared asks its four grids in one pass (a quarter of the numpy calls,
                       # which is what a small scan costs; the hands' scans have up to about 1,400); above it one grid at a
                       # time, as before, so a large check needs no more memory than it did

_position, _type = attrgetter("position"), attrgetter("type")


@lru_cache(maxsize=4096)
def _points(part: str):
    """(the part's connectors, their points in LDU, their types) in the part's own BrickWright frame."""
    cs = sorted(bl.Element(part, bl.Color.WHITE).connectors, key=lambda c: (c.type.name, float(c.position.x), float(c.position.y), float(c.position.z)))
    at = np.array([[float(v) for v in c.position.to_stud_units()] for c in cs]).reshape(-1, 3) * STUD
    return cs, at, tuple(c.type for c in cs)


def count_points(placements) -> int:
    return sum(len(_points(p.content.ldraw_id)[0]) for p in placements)


def joined(placements) -> tuple[tuple[int, int], ...]:
    """Index pairs of placements that BrickWright's connectors join: the mated() its own model reads, same answer."""
    known = [_points(p.content.ldraw_id) for p in placements]
    parts = {id(k): k for k in known}.values()
    types = sorted({t for part in parts for t in part[2]}, key=lambda t: t.name)
    kind_of = {t: n for n, t in enumerate(types)}
    kinds_of = {id(k): np.array([kind_of[t] for t in k[2]], int) for k in parts}
    sizes = np.array([len(k[0]) for k in known], int)
    owner = np.repeat(np.arange(len(known)), sizes)
    start = np.concatenate([[0], np.cumsum(sizes)])
    world = np.empty((start[-1], 3))
    kinds = np.empty(start[-1], int)
    for n, (p, k) in enumerate(zip(placements, known)):
        if len(k[0]):
            t = p.pose.translation
            turn = np.array([[float(v) for v in row] for row in p.pose.rotation.entries])
            world[start[n]:start[n + 1]] = k[1] @ turn.T + [float(v) * STUD for v in t.to_stud_units()]
            kinds[start[n]:start[n + 1]] = kinds_of[id(k)]
    meets = _kept(world, owner, kinds, types)
    groups = []
    for n, (p, k) in enumerate(zip(placements, known)):
        keep = np.flatnonzero(meets[start[n]:start[n + 1]]) if len(k[0]) else ()
        groups.append([k[0][i].transformed(p.pose) for i in keep])
    return sdk_build.mated(groups).pairs


def mateable(groups) -> list[list]:
    """The connector groups handed in (one per part, in a shared frame), each with only the connectors kept that mated()
    could pair, the very objects in their order. mated() of the result is mated() of the groups: the same pairs, the same
    connectors in use. The hands' model asks this in front of BrickWright's own scan of the whole model."""
    groups = [list(g) for g in groups]
    sizes = [len(g) for g in groups]
    flat = [c for g in groups for c in g]
    if not flat:
        return groups
    of_type = list(map(_type, flat))
    types = sorted(set(of_type), key=lambda t: t.name)
    kind_of = {t: n for n, t in enumerate(types)}
    kinds = np.fromiter(map(kind_of.__getitem__, of_type), int, len(flat))
    owner = np.repeat(np.arange(len(groups)), sizes)
    keep = _kept(_world(flat), owner, kinds, types)
    out, n = [], 0
    for g, s in zip(groups, sizes):
        k = keep[n:n + s]
        n += s
        out.append(g if k.all() else list(compress(g, k.tolist())))
    return out


def _world(connectors) -> np.ndarray:
    """The connectors' points in LDU: the floats of `c.position.to_stud_units()` times STUD, bit for bit. That vector is
    (x, y, z * STUDS_PER_BRICK), each a float as soon as it meets one, so x, y and z are read and z is scaled in the array,
    without a vector made per connector. (The parts' cached local points of `joined`, turned by the pose, do not serve
    here: nothing leads from a connector of the model back to its point in the part, and the SDK turns some poses with a
    round trip of z through bricks, which would have to be copied operation by operation.)"""
    world = np.array([(p.x, p.y, p.z) for p in map(_position, connectors)], float).reshape(-1, 3)
    world[:, 2] *= STUDS_PER_BRICK
    world *= STUD
    return world


def _kept(world, owner, kinds, types) -> np.ndarray:
    """Which points mated() must see: those with a point of another owner close by that theirs can mate with, and every
    point of a type that slides (it can mate away from its own point; mated() looks along its reach)."""
    sliding = _active_sliding_types(set(types))
    slides = np.array([t in sliding for t in types], bool)
    return _shared(world, owner, kinds, _partners(types)) | slides[kinds]


def _partners(types) -> list[frozenset[int]]:
    """For each type (by its place in `types`), the places of the types it can mate with. Asked of BrickWright's own
    mating_rule, the one mated() asks, every call: rules are registered at run time, so a table kept here could fall
    behind them."""
    return [frozenset(m for m, u in enumerate(types) if mating_rule(t, u) is not None) for t in types]


def _shared(points, owner, kinds, partners) -> np.ndarray:
    """Which points have a point of another owner close by whose kind theirs can mate with. Four grids, each shifted by a
    quarter cell: two points closer than that lie in one cell of at least one of them, as each axis can part them in one
    grid only. `kinds` gives each point's kind, `partners[kind]` the kinds it mates with. Up to ONE_PASS_MOST points the
    four grids are asked in one pass, a cell of one grid never equal to a cell of another; the answer is the same."""
    n = len(points)
    out = np.zeros(n, bool)
    if not n:
        return out
    keys = [_cell_keys(np.floor(points / CELL + k / 4).astype(np.int64)) for k in range(4)]
    # Kinds with the same partners are asked about together: on most models that is a handful of passes, not one per kind.
    asking: dict[frozenset[int], list[int]] = {}
    for kind, mates in enumerate(partners):
        if mates:
            asking.setdefault(mates, []).append(kind)
    pick = np.zeros(len(partners), bool)
    for grids in ([keys] if n <= ONE_PASS_MOST else [[k] for k in keys]):
        m = len(grids)
        key = _one_numbering(grids)
        own, kind = (owner, kinds) if m == 1 else (np.tile(owner, m), np.tile(kinds, m))
        hit = np.zeros(m * n, bool)
        for mates, mine in asking.items():
            pick[:] = False
            pick[mine] = True
            a = np.flatnonzero(pick[kind])
            pick[:] = False
            pick[list(mates)] = True
            b = np.flatnonzero(pick[kind])
            if not len(a) or not len(b):
                continue
            # the cells that hold a partner point, each with the lowest and highest owner among its partner points
            order = b[np.argsort(key[b], kind="stable")]
            cells = key[order]
            begin = np.flatnonzero(np.concatenate([[True], np.diff(cells) != 0]))
            cells, lo, hi = cells[begin], np.minimum.reduceat(own[order], begin), np.maximum.reduceat(own[order], begin)
            at = np.minimum(np.searchsorted(cells, key[a]), len(cells) - 1)
            there = cells[at] == key[a]
            # a partner of another owner: two owners among the partners there, or one that is not this point's own
            hit[a] |= there & ((lo[at] != hi[at]) | (lo[at] != own[a]))
        out |= hit.reshape(m, n).any(axis=0)
    return out


def _one_numbering(keys) -> np.ndarray:
    """The cell numbers of several grids end to end, renumbered so that cells of different grids never share a number."""
    if len(keys) == 1:
        return keys[0]
    m = len(keys)
    if min(int(k.min()) for k in keys) >= 0 and max(int(k.max()) for k in keys) < 2 ** 60:  # a key wrapped below 0 (points past the int64 edge) takes the sorting path
        return np.concatenate([k * m + j for j, k in enumerate(keys)])
    rows = np.stack([np.repeat(np.arange(m), len(keys[0])), np.concatenate(keys)], axis=1)
    return np.unique(rows, axis=0, return_inverse=True)[1].reshape(-1)


def _cell_keys(cell) -> np.ndarray:
    """One number per cell, equal exactly when the cells are. The cells counted row by row across the model's span; a span
    too wide for one number (only far-flung points have one) is numbered by sorting. A hash would do for most models, but
    a hash lets unlike cells share a number, which keeps points that meet nobody."""
    cell = cell - cell.min(axis=0)
    span = cell.max(axis=0) + 1
    if float(span[0]) * float(span[1]) * float(span[2]) < 2.0 ** 62:
        return (cell[:, 0] * span[1] + cell[:, 1]) * span[2] + cell[:, 2]
    return np.unique(cell, axis=0, return_inverse=True)[1].reshape(-1)


# ---------------------------------------------------------------- touching
# Parts whose name and joints are ordinary: studs, clips, bars and holes, all of which the part data knows. Two of them that only touch do not
# hold each other. Anything that also turns, rolls, snaps or is pressed in is left in doubt.
_PLAIN = re.compile(r"(Brick|Plate|Baseplate|Tile|Slope Brick|Wedge|Bracket) ")
_MORE = re.compile(r"Hinge|Turntable|Wheel|Magnet|Electric|Train|Spring|Rock|Door|Window|Pneumatic|Click|Ball|Socket|Towball|Complete|Assembly|Half|Holder")
_STUDS = {"stud", "open_stud", "antistud", "tube", "post", "bar", "clip", "pin_hole", "axle_hole"}


@lru_cache(maxsize=None)
def plain_brick(part: str) -> bool:
    name, types = name_of(part), {t.name for t in _points(part)[2]}
    return bool(_PLAIN.match(name)) and not _MORE.search(name) and bool(types) and types <= _STUDS


@lru_cache(maxsize=POSE_CACHE_SIZE)
def _touch(a, b, pose: bytes) -> bool:
    pose_resting(b, pose)
    return (bool(fcl.collide(a.static, b.resting, fcl.CollisionRequest(), fcl.CollisionResult()))
            or fcl.distance(a.static, b.resting, fcl.DistanceRequest(), fcl.DistanceResult()) <= TOUCH)


def touching(parts, bodies, group) -> tuple[list[tuple[int, int]], bool]:
    """Pairs of parts through which separate groups touch, one for each two bunches they bring together, and whether all
    neighbours were looked at. Two plain bricks do not count. `group` gives the group of every part."""
    top = list(range(max(group) + 1))

    def root(k):
        while top[k] != k:
            top[k] = k = top[top[k]]
        return k

    lo, hi = collision._world_bounds(bodies)
    found, looks = [], 0
    for i, j in collision._candidate_pairs(lo - TOUCH / 2, hi + TOUCH / 2):
        x, y = root(group[i]), root(group[j])
        if x == y or plain_brick(parts[i]) and plain_brick(parts[j]):
            continue
        looks += 1
        if looks > MOST_LOOKS:
            return sorted(found), False
        if _touch(bodies[i].collider, bodies[j].collider, relative_pose(bodies[i], bodies[j])):
            top[y] = x
            found.append((i, j))
    return sorted(found), True
