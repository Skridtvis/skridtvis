"""brought: the milder answer for a model that a person brings. Never for one that was built here.

Finished models hold small faults of drawing: a figure sunk into a stud, a part placed by eye. In a model that somebody brings such a place
is no reason to refuse it. Both checks have a switch of this name, off unless it is given, and both ask this file: which overlaps still fail,
how they are measured, and which parts Studio draws in another place. There is no second copy of these numbers.

An overlap FAILS when one of these holds, and is a place to look at when none does:
  it is deeper than DEEP;
  the two share more than SHARE of the smaller part, counted on the fine grid of shared();
  it is the same part twice in one place (twice()).
Depths are between BrickWright's shapes, about 0.5 LDU less than in the drawings: DEEP is 1 mm here, 1.2 mm as drawn.

Loose parts never fail a brought model: loose.py says which are places to look at, and which nothing holds.
habits.py reads two habits of such files as they are meant.

Measuring a pair stops as soon as its answer is certain. With a time limit the pairs that were not measured are named: then no model passes.
"""
from __future__ import annotations

from collections import OrderedDict
from dataclasses import dataclass

import numpy as np

from bricklayer.geometry.collision import relative_pose

from .confirmed import confirmed
from .joints import examine
from .known import BACK, TURNED
from .overlap import TimeUp, _tick, _winding, measure, surface, time_limit, votes

DEEP = 2.5     # LDU
SHARE = 0.20   # of the smaller part
LISTED = 40    # places written out; the rest is counted
MM = 0.4       # one LDU
SAID = "deeper than 1 mm, more than a fifth of the smaller part inside the other, or the same part twice in one place"


@dataclass(frozen=True)
class Place:
    """An overlap that no joint accounts for, in a brought model."""
    i: int
    j: int
    fails: bool
    depth: float   # LDU, exact up to DEEP; beyond it only "at least"
    share: float   # of the smaller part; 0 when it was not needed: the depth or the doubling had decided, or it is surely no more than SHARE
    twice: bool
    over: bool = False   # share is only "at least", more than SHARE: the count stopped there

    def says(self) -> str:
        """How bad it is, in words, to be written behind "A overlaps B"."""
        if self.twice:
            return "the same part twice in one place"
        if self.depth > DEEP:
            return f"more than {DEEP:g} LDU (1 mm) deep"
        deep = f"{self.depth:.1f} LDU ({self.depth * MM:.1f} mm) deep" if self.depth >= 0.05 else "less than 0.1 LDU deep"
        return deep + (f", {'more than ' if self.over else ''}{SHARE if self.over else self.share:.0%} of the smaller part inside the other" if self.fails else "")


def twice(a, b) -> bool:
    """Whether two placed parts are the same part in the same place, turned the same way."""
    p, q = a.collision_body, b.collision_body
    return bool(a.content.ldraw_id == b.content.ldraw_id and np.abs(p.translation - q.translation).max() < 2
                and np.abs(p.rotation - q.rotation).max() < 0.1)


_seen: OrderedDict = OrderedDict()
_filled: OrderedDict = OrderedDict()


def _keep(store, key, make, most):
    if key in store:
        store.move_to_end(key)
        return store[key]
    out = store[key] = make()
    while len(store) > most:
        store.popitem(last=False)
    return out


def depth(p, q) -> float:
    """How deep two placed bodies run into each other, in LDU: exact up to DEEP, and some number above it when it is more."""
    a, b = p.collider, q.collider
    pose = relative_pose(p, q)

    def make():
        # a mesh that leaks is slow to measure: when what is surely inside is deep enough already, that is the answer
        for sure in ((False,) if surface(a).closed and surface(b).closed else (True, False)):
            # rounded to a thousandth, so that a depth of DEEP itself does not fail
            deep = round(measure(a, b, pose, DEEP + 0.0005, DEEP + 1, sure).depth, 3)
            if deep > DEEP:
                break
        return deep
    return _keep(_seen, ("depth", a, b, pose), make, 20_000)


def shared(p, q) -> tuple[float, bool]:
    """(the part of the smaller one that lies inside the other, 0 to 1; whether that is exact). The smaller one's own box is filled with some 30,000
    points, 0.5 to 2 LDU apart; a coarser grid reads far too much on a thin part. When it is not exact, the count stopped because the side of SHARE
    was certain: the number is then a bound, above SHARE at least that much, else at most."""
    if np.prod(p.collider.hi - p.collider.lo) >= np.prod(q.collider.hi - q.collider.lo):
        p, q = q, p
    a, b = p.collider, q.collider
    pose = relative_pose(p, q)
    return _keep(_seen, ("share", a, b, pose), lambda: _share(a, b, pose), 20_000)


def _some(points, other) -> np.ndarray:
    """The points to try against a mesh: all of them, and only for the few very large and detailed parts, where that would take minutes, an even
    scatter of them."""
    s = surface(other)
    most = max(5_000, int((1e10 if s.closed else 3e8) // len(s.tris)))
    if len(points) <= most:
        return points
    return points[np.sort(np.random.default_rng(0).choice(len(points), most, replace=False))]


SLOW = 3e7     # points times triangles: from here on it is worth stopping before the whole count


def _share(a, b, pose) -> tuple[float, bool]:
    v = np.frombuffer(pose)
    other = surface(b).tris @ v[:9].reshape(3, 3).T + v[9:]
    box = other.min((0, 1)), other.max((0, 1))
    room = float(np.prod(np.clip(np.minimum(box[1], a.hi) - np.maximum(box[0], a.lo), 0, None)))
    if surface(a).closed and room < 0.8 * SHARE * _volume(a):   # even the whole of the space they have in common would not be enough
        return round(room / _volume(a), 4), False
    points, unsure = _keep(_filled, a, lambda: _fill(a), 256)
    if len(unsure):
        points = _settle_fill(a, points, unsure, b, other, box)
        if isinstance(points, tuple):
            return points
    points = points[:, :3]
    near = points[_within(points, box)]
    if len(near) <= SHARE * len(points):
        return round(len(near) / max(1, len(points)), 4), False
    some = _some(near, b)
    part = len(near) / max(1, len(some)) / max(1, len(points))
    said = np.concatenate([votes(some[k:k + 40_000], other, surface(b).closed) for k in range(0, len(some), 40_000)])
    n, split = int((said == 3).sum()), some[(said == 1) | (said == 2)]
    slow = len(split) * len(other) > SLOW
    for k in range(0, len(split), 128):
        if slow and n * part > SHARE:
            return round(n * part, 4), False
        if (n + len(split) - k) * part <= SHARE:
            return round((n + len(split) - k) * part, 4), False
        n += int((_winding(split[k:k + 128], other) > 0.5).sum())
    return round(n * part, 4), True


def _within(points, box):
    return np.all((points >= box[0]) & (points <= box[1]), axis=1)


def _volume(a) -> float:
    """The volume of a closed mesh."""
    t = surface(a).tris
    return abs(float(np.einsum("ti,ti->t", t[:, 0], np.cross(t[:, 1], t[:, 2])).sum()) / 6)


def _fill(a) -> tuple[np.ndarray, np.ndarray]:
    """The points of the grid that lie inside a part, and those that only the slow way can place: where its mesh leaks."""
    tris, closed = surface(a).tris, surface(a).closed
    lo, hi = tris.min((0, 1)), tris.max((0, 1))
    step = float(np.clip((np.prod(np.maximum(hi - lo, 1)) / 30_000) ** (1 / 3), 0.5, 2.0))
    n = np.maximum(1, np.ceil((hi - lo) / step).astype(int))
    grid = np.stack(np.meshgrid(*(lo[k] + (np.arange(n[k]) + 0.5) * (hi[k] - lo[k]) / n[k] for k in range(3)), indexing="ij"), -1).reshape(-1, 3)
    grid = _some(grid, a)
    said = np.concatenate([votes(grid[k:k + 40_000], tris, closed) for k in range(0, len(grid), 40_000)])
    split = (said == 1) | (said == 2)
    # the order of the grid is kept with the points, so that a fill settled later is the same as one settled at once
    order = np.arange(len(grid))
    return np.column_stack([grid, order])[said == 3], np.column_stack([grid, order])[split]


def _settle_fill(a, points, unsure, b, other, box):
    """The fill of a part whose mesh leaks, settled; or (share, False) at once, when the answer is the same whatever the unsure points are."""
    sure, may = points[:, :3], unsure[:, :3]
    if len(may) * len(surface(a).tris) > SLOW:
        s, m = sure[_within(sure, box)], may[_within(may, box)]
        most = (len(s) + len(m)) / max(1, len(sure) + len(m))
        if most <= SHARE:
            return round(most, 4), False
        if len(s) and len(s) == len(_some(s, b)):
            in_s, in_m = (votes(x, other, surface(b).closed) for x in (s, m))
            most = ((in_s > 0).sum() + (in_m > 0).sum()) / max(1, len(sure) + (in_m > 0).sum())
            least = (in_s == 3).sum() / max(1, len(sure) + len(may))
            if most <= SHARE or least > SHARE:
                return round(float(most if most <= SHARE else least), 4), False
    keep = np.concatenate([_winding(may[k:k + 128], surface(a).tris) > 0.5 for k in range(0, len(may), 128)])
    whole = np.concatenate([points, unsure[keep]])
    whole = whole[np.argsort(whole[:, 3], kind="stable")]
    _filled[a] = whole, unsure[:0]
    return whole[:, :3]


def judge(placements, i: int, j: int) -> Place:
    """How the overlap of the parts i and j counts, when no joint accounts for it."""
    p, q = placements[i].collision_body, placements[j].collision_body
    if twice(placements[i], placements[j]):
        return Place(i, j, True, 0.0, 0.0, True)
    deep = depth(p, q)
    if deep > DEEP:
        return Place(i, j, True, deep, 0.0, False)
    part, exact = shared(p, q)
    return Place(i, j, part > SHARE, deep, part if exact or part > SHARE else 0.0, False, part > SHARE and not exact)


def _work(placements, i, j) -> float:
    """How long a pair is likely to take: the triangles of both, and far longer where a mesh leaks."""
    s = [surface(placements[k].collision_body.collider) for k in (i, j)]
    return sum(len(x.tris) * (1 if x.closed else 100) for x in s)


def places(placements, crossing, seen=None, until=None) -> tuple[list[Place], dict[str, int], list[tuple[int, int]]]:
    """(the overlaps that no joint accounts for, worst first; the kinds of joint that account for the others, with their number; the pairs that were
    not measured because the time was over). `until`: when that is, by time.monotonic(); None, no limit. The quick pairs are measured first.
    Once it is over no further pair is begun: the first steps of thousands of them take longer than what comes after has."""
    seen = {} if seen is None else seen
    found, known, todo, left = [], {}, [], []
    quick = (lambda pairs: sorted(pairs, key=lambda e: _work(placements, *e))) if until is not None else list
    with time_limit(until):
        for i, j in quick(crossing):
            try:
                _tick()
                how = (examine(placements[i], placements[j], relative_pose(placements[i].collision_body, placements[j].collision_body), seen).allowed
                       or confirmed(placements, i, j))
            except TimeUp:
                left.append((i, j))
                continue
            if how:
                known[i, j] = how
            else:
                todo.append((i, j))
        for i, j in quick(todo):
            try:
                _tick()
                found.append(judge(placements, i, j))
            except TimeUp:
                left.append((i, j))
    allowed: dict[str, int] = {}
    for e in crossing:
        if e in known:
            allowed[known[e]] = allowed.get(known[e], 0) + 1
    return sorted(found, key=lambda f: (not f.fails, not f.twice, -f.depth, -f.share, f.i, f.j)), allowed, sorted(left)


# Parts that a drawing in Studio counts from another place than the LDraw library does. A model from there carries them off by as much, and they
# seem to run into what they sit on. A part is in this list only when the turn and the shift were measured, drawing against drawing.
#   part: (quarter turns about the part's own y, shift in LDU, why)
# A place t, R of the file becomes t + R shift, R turn. An overlap alone does not decide: see settle().
STUDIO = {
    "79491": (2, (10, -8, 10), "Studio counts this round corner plate from its middle and its foot, the LDraw library from one stud and the top"),
    "70681": (0, (0, 0, 20), "Studio counts this curved slope from one stud further along than the LDraw library"),
    "28192": (3, (-10, -24, 0), "models from Studio may count this slope from its middle and its foot, the LDraw library from its back half and the top"),
}


def _quarter(n) -> np.ndarray:
    c, s = [(1, 0), (0, 1), (-1, 0), (0, -1)][n % 4]
    return np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]], float)


def settle(placements, crossing, cross, move, joined, parts=None):
    """Reads parts of STUDIO, and those the LDraw library turned (known.TURNED), where the file means them.

    All parts of one number are moved together, and only when they run into others as they stand, into fewer when moved, and at least one then holds
    to something, and no fewer than before. So a part that is simply in the wrong place stays there. `cross(placements, those)` gives the
    crossing pairs those parts are in (None: too many), `move(k, shift, turn)` the part k placed anew, `joined(placements)` the pairs that hold.
    `parts`: only these numbers. Returns (placements, crossing, [(part, how many)])."""
    told = []
    for part in sorted({p.content.ldraw_id for p in placements} & set(parts or (*STUDIO, *TURNED))):
        mine = {k for k, p in enumerate(placements) if p.content.ldraw_id == part}
        rest = [(i, j) for i, j in crossing if i not in mine and j not in mine]
        now = len(crossing) - len(rest)
        if not now:
            continue
        turn, shift = (BACK, np.zeros(3)) if part in TURNED else (_quarter(STUDIO[part][0]), np.array(STUDIO[part][1], float))
        there = [move(k, shift, turn) if k in mine else p for k, p in enumerate(placements)]
        then = cross(there, mine)
        if then is None or len(then) >= now:
            continue
        if part in STUDIO:
            held = lambda ps: len({k for pair in joined(ps) for k in pair} & mine)  # noqa: E731
            if held(there) < max(1, held(placements)):
                continue
        placements, crossing = there, sorted(rest + then)
        told.append((part, len(mine)))
    return placements, crossing, told


def told(part: str, n: int) -> str:
    """What the answer says about a part that settle() moved."""
    if part in TURNED:
        return f"{part}.dat is read turned by 90 degrees, as the LDraw library had it before {TURNED[part]}."
    return f"{part}.dat (x{n}) is read at the place Studio means: {STUDIO[part][2]}."
