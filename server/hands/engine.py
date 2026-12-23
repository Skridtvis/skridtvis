"""Hands: the kit's robot (kit/robot.py, kit/slicekit.py, both unchanged), with the same answers for less work, and
held to the check: a place the check calls an overlap is not taken (point 5, the one difference in the result).

What is different from the kit, and why the rest of the result stays the same:

1. Order. The kit sorts connectors by rounded values; two connectors that round alike come out in an order that depends
   on memory addresses. Here the exact values break the tie, so the same ops give the same model in every process.
2. attach() scores all poses of a pair of connectors at once with numpy (approximate), and then computes exactly, with
   the SDK's own functions, only the poses that can be next in line. The order, the poses placed, the log lines and the
   refusals are the kit's. Anything the approximation cannot decide is decided by the exact computation.
3. Used connectors and collisions are kept up to date part by part instead of recomputed over the whole model.
4. Limits: a deadline and a cap on the poses of one op, so one op cannot run for ever.
5. The kit excuses any overlap up to 2.1 LDU of a clip and a bar, a pin or an axle and a hole that lie on one line, and
   measures it too low where a bar runs into the closed end of a tube. Here such an overlap must also be one the check
   allows (`fits`). When it is not, attach() also tries the same place slid along the joint in steps of 0.05 stud (1 LDU),
   looks further down the line than `tries`, and refuses with the reason when nothing fits. Where the kit's place
   passes the check, it is taken as before.

tests/hands/test_engine.py holds this class against the unchanged kit on the recorded builds,
tests/hands/test_against_check.py against the check.
"""
from __future__ import annotations

import dataclasses
import heapq
import itertools
import math
import os
import sys
import time
import weakref
from collections import Counter
from functools import cached_property, lru_cache

import numpy as np

from kit_path import HERE, KIT as _KIT

KIT = str(_KIT)
for _p in (str(HERE), KIT):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import robot as kit  # noqa: E402  (kit/robot.py)
from slicekit import Slice  # noqa: E402  (kit/slicekit.py: put, turn, pose on top of the robot)
from checks import interlock  # noqa: E402
from known_joints import joints as judge  # noqa: E402  (kit/known_joints: the check's own judgment of two parts that overlap)
from check import meet  # noqa: E402  (which connectors can mate with a close neighbour)

import bricklayer as bl  # noqa: E402
from bricklayer.geometry import collision as sdk_collision  # noqa: E402
from bricklayer.geometry.connections import (  # noqa: E402
    JointKind, MIN_SLIDE_OVERLAP, connectors_mate, mate_pose, mated, mating_rule, mounting_pose)
from bricklayer.geometry.spatial import BUILD_TOLERANCE  # noqa: E402
from bricklayer.ldraw import conversion as sdk_conversion  # noqa: E402
from bricklayer.modeling import build as sdk_build  # noqa: E402  (its `mated` is the one the SDK's own model reads; a kit may put its own there)
from bricklayer.modeling.placement import Placement  # noqa: E402

EPS = 1e-5        # far above the error of the numpy scores (the SDK takes axes as unit vectors within 1e-6)
FINE = [round(sign * 0.05 * k, 2) for k in range(1, 5) for sign in (1, -1)]  # studs: between two of the kit's quarter steps
MOST_BENT = 40    # places of one search that are slid by FINE
ANGLES = 2        # a place refused at this many angles: the other angles there are left for last
MOST_LATER = 2000
MOST_TRIES = 900  # looked at when the kit's place does not pass the check; the most `tries` can ask for
BOUND_EPS = 1e-6  # LDU: boxes closer than this to touching are left to the SDK's own sweep


class OutOfTime(ValueError):
    """The time for this call is spent."""


def fits(a, b):
    """Whether an overlap of two placed parts is a joint doing its work: for the kit's rule and for the check's."""
    return interlock.explained(a, b) and _passes(a, b)


def _passes(a, b) -> bool:
    """The check's verdict on two parts, `a` placed first. A test holds it against `examine`, which the check itself asks."""
    return judge.kind(a, b) is not None


def _exact(c):
    p, a, s = c.position, c.axis, c.side
    return tuple(float(v) for v in (p.x, p.y, p.z, a.x, a.y, a.z, s.x, s.y, s.z, c.length or 0))


def ordered(conns):
    """The kit's connector order, with the exact values as the last word."""
    def key(c):
        return (c.type.name, tuple(round(float(v), 3) for v in kit._kit(c.position)),
                tuple(round(float(getattr(c.axis, k)), 3) for k in "xyz"), round(float(c.length or 0), 3), _exact(c))
    return sorted(conns, key=key)


def listed(part_id):
    """A part's connectors in the order `src_pick` counts them, from 0 (the kit's part(), ties broken)."""
    conns = kit.el(part_id, "white").connectors
    return sorted(conns, key=lambda c: (c.type.name, tuple(kit._kit(c.position)), _exact(c)))


@lru_cache(maxsize=4096)
def _part_connectors(part_id):
    return tuple(ordered(kit.el(part_id, "white").connectors))


@lru_cache(maxsize=32)
def _mounting_table(joint, both_stud, clicks, sc_len, hc_len, step, slides, flips, swings):
    """The kit's list of mountings for a pair of connectors, with their turns (in the joint's frame) and slides."""
    class C:  # the only things _mountings reads from a connector
        def __init__(self, name, length):
            self.type = type("T", (), {"name": name})
            self.length = length
    kind = "stud" if both_stud else "-"
    its = "hinge_2_" if clicks else kind  # a click hinge holds every 22.5 degrees
    mts = Slice._mountings(None, joint, C(kind, sc_len), C(its, hc_len), step, slides, flips, swings)
    n = len(mts)
    if mts == [None]:
        return mts, np.eye(3)[None], np.zeros(1)
    ang = np.radians(np.array([m.angle for m in mts], dtype=float))
    c, s = np.cos(ang), np.sin(ang)
    Z = np.zeros((n, 3, 3))
    Z[:, 0, 0] = c; Z[:, 0, 1] = -s; Z[:, 1, 0] = s; Z[:, 1, 1] = c; Z[:, 2, 2] = 1
    if joint is JointKind.BALL:
        sx = np.array([m.swing_x for m in mts], dtype=float)
        sy = np.array([m.swing_y for m in mts], dtype=float)
        h = np.hypot(sx, sy)
        safe = np.where(h == 0, 1, h)
        x, y = sx / safe, sy / safe
        c, s = np.cos(np.radians(h)), np.sin(np.radians(h))
        d = 1 - c
        S = np.zeros((n, 3, 3))
        S[:, 0, 0] = c + x * x * d; S[:, 0, 1] = x * y * d; S[:, 0, 2] = y * s
        S[:, 1, 0] = x * y * d; S[:, 1, 1] = c + y * y * d; S[:, 1, 2] = -x * s
        S[:, 2, 0] = -y * s; S[:, 2, 1] = x * s; S[:, 2, 2] = c
        L = S @ Z
    else:  # flip = half a turn about the side, which is the frame's x
        L = Z.copy()
        fl = np.array([m.flip for m in mts], dtype=bool)
        L[fl, :, 1:] *= -1
    return mts, L, np.array([float(m.offset) for m in mts])


def _hashable(v):
    return tuple(v) if isinstance(v, (list, tuple, range)) else v


PAD = 1e-4  # studs: far above the float drift between a connector box worked out here and the SDK's own points; only widens


def _finite(near, radius):
    """Whether a search region is three plain numbers and a radius that a box can be measured against."""
    try:
        return len(near) == 3 and all(math.isfinite(float(v)) for v in (*near, radius)) and not isinstance(radius, bool)
    except (TypeError, ValueError):
        return False


@lru_cache(maxsize=4096)
def _local_box(part_id):
    """(centre, half size) of a part's connector points in its own frame, studs, and their largest reach (the SDK's
    `_reach`, the hands' scan's): from the part's own data, no connector placed. None when it has no connector."""
    cs = kit.el(part_id, "white").connectors
    if not cs:
        return None
    at = np.array([kit._studs(c.position) for c in cs])
    lo, hi = at.min(axis=0), at.max(axis=0)
    return (lo + hi) / 2, (hi - lo) / 2, max(max(float(c.length), 0.2) for c in cs)


def _connector_boxes(placements):
    """Per placement: the lowest and highest point its connectors can have in the world (studs, padded by PAD), and its
    largest reach. A placement without connectors gets an empty box (lo above hi: far from everything) and reach 0."""
    n = len(placements)
    lo, hi, reach = np.full((n, 3), np.inf), np.full((n, 3), -np.inf), np.zeros(n)
    rows, mid, half, turn, move = [], [], [], [], []
    for i, p in enumerate(placements):
        box = _local_box(p.content.ldraw_id)
        if box is None:
            continue
        rows.append(i)
        mid.append(box[0])
        half.append(box[1])
        reach[i] = box[2]
        turn.append([[float(v) for v in row] for row in p.pose.rotation.entries])
        move.append(kit._studs(p.pose.translation))
    if rows:
        R = np.array(turn)
        c = np.einsum("nij,nj->ni", R, np.array(mid)) + np.array(move)
        h = np.einsum("nij,nj->ni", np.abs(R), np.array(half)) + PAD
        lo[rows], hi[rows] = c - h, c + h
    return lo, hi, reach


def kit_mated(groups):
    """The mated() the SDK's own model reads (`bricklayer.modeling.build.mated`), looked up at every call. BrickWright's
    own, unless a kit has put its own in place: the skill's kit does (kit/figure_joints.py: a
    minifigure's arm or hand peg holds up to 1 LDU beside its socket). Every whole scan of the hands goes through here,
    so that the hands hold the pairs the kit's own model holds (tests/hands/test_kit_mated.py)."""
    return sdk_build.mated(groups)


def _mate(a, b) -> bool:
    """Whether two connectors mate, for the part-by-part bookkeeping: connectors_mate, as before; and where a kit has put
    its own mated() in place, also a pair that the kit's mated() adds to BrickWright's own (it is asked only then, and
    only of a pair connectors_mate refuses). With BrickWright's own mated() this is connectors_mate alone."""
    if connectors_mate(a, b):
        return True
    if sdk_build.mated is mated:
        return False
    return bool(sdk_build.mated([[a], [b]]).pairs) and not mated([[a], [b]]).pairs


class LeanBuild(bl.LegoBuild):
    """The SDK's model, whose one scan for mated connectors (`_mating`, which `connectors`, `connected_components` and
    the kit's `stack` and `free` all read) is handed only the connectors that can mate with a close neighbour of another
    part (check/meet.py `mateable`). mated() still decides every pair, so its answer is the same; 110 baseplates laid in
    one place no longer cost BrickWright a sweep over every pair of their studs. The mated() is the one the SDK's model
    reads (`kit_mated`), so a kit's own takes part as in the SDK's model. `_mating` is a private name of the SDK:
    tests/hands/test_draft.py fails if it is gone or no longer what the model's own queries read."""

    @cached_property
    def _mating(self):
        return kit_mated(meet.mateable([leaf.connectors for leaf in self.flattened_placements]))


class Hands(Slice):
    def __init__(self, title="model", max_poses=400_000):
        super().__init__(title)
        self.m = LeanBuild()  # in place of the kit's bl.LegoBuild(), still empty
        self.max_poses = max_poses
        self.deadline = None  # time.monotonic() value
        self._pick = None
        self._world = weakref.WeakKeyDictionary()  # placement -> its connectors in order
        self._reset_tracking()

    # ---------------------------------------------------------------- limits and names
    def _tick(self):
        if self.deadline is not None and time.monotonic() > self.deadline:
            raise OutOfTime("the time for this call is spent")

    def _name(self, name, part):
        """The kit's names (p<number>_<part>), never one that is already taken."""
        while True:
            n = super()._name(name, part)
            if name or n not in self.m.names:
                return n

    # ---------------------------------------------------------------- what is kept part by part
    # The parts read in at a cold load ("base" parts) get their connectors built, and which of them are in use worked
    # out, only when a query can reach them. A base part is in one of three states: 0
    # nothing built; 1 its connectors built (`_conns`, the very objects of `Placement.connectors`); 2 built and which of
    # them are in use known (in `_used`). Every part's collision body and box stay built at once (`_touching`, `_ncoll`).
    # A part is left out of a query only when the box of its connector points (padded by PAD) proves that no connector
    # of it can pass the query's own exact test; every test that is made is today's, on today's objects, so the answers
    # are those of building everything. Parts placed after the cold load ("later" parts) are kept as before.
    LAZY = True  # False: every base part is brought to state 2 at the cold load (the eager way; the tests' yardstick)

    def _reset_tracking(self):
        self._seen = []       # the placements the fields below describe, in order
        self._base = 0        # how many of them came in one go; later ones can be taken back one by one
        self._used = set()    # connectors that hold another part (of base parts: only of those at state 2)
        self._newly = []      # per later part: the connectors it brought into _used
        self._clash = []      # per later part: real collisions with the parts before it (None = not asked yet)
        self._cpos, self._creach, self._clist, self._cend = np.zeros((0, 3)), np.zeros(0), [], []  # of later parts
        self._lo, self._hi, self._bodies = np.zeros((0, 3)), np.zeros((0, 3)), []
        self._at = {}         # id(base placement) -> its index
        self._state = np.zeros(0, dtype=np.int8)
        self._blo, self._bhi, self._breach = np.zeros((0, 3)), np.zeros((0, 3)), np.zeros(0)  # base connector boxes, reach
        self._pools = {}      # tuple of base indices -> their connectors for the scan (see _pool)

    def _conns(self, p):
        got = self._world.get(p)
        if got is None:
            got = self._world[p] = ordered(p.connectors)
        return got

    def _push_bodies(self, new):
        self._bodies.extend(p.collision_body for p in new)
        lo, hi = sdk_collision._world_bounds(self._bodies[-len(new):])
        self._lo, self._hi = np.concatenate([self._lo, lo]), np.concatenate([self._hi, hi])

    def _push_later(self, p):
        cs = self._conns(p)
        self._clist.extend(cs)
        self._cend.append(len(self._clist))
        if cs:
            self._cpos = np.concatenate([self._cpos, np.array([kit._studs(c.position) for c in cs])])
            self._creach = np.concatenate([self._creach, np.array([max(float(c.length), 0.2) for c in cs])])
        self._push_bodies([p])

    def _load_base(self, now):
        """The cold load: bodies and boxes of all parts, connector boxes of all; connectors of none (LAZY)."""
        self._push_bodies(now)
        self._seen = list(now)
        self._base = n = len(now)
        self._at = {id(p): i for i, p in enumerate(now)}
        if self.LAZY and all(isinstance(p.content, bl.Element) for p in now):
            self._state = np.zeros(n, dtype=np.int8)
            self._blo, self._bhi, self._breach = _connector_boxes(now)
        else:  # the eager way: the whole model's scan, every base part in every region
            self._state = np.full(n, 2, dtype=np.int8)
            self._blo, self._bhi, self._breach = np.full((n, 3), -np.inf), np.full((n, 3), np.inf), np.zeros(n)
            self._used = set(self.m._mating.connectors)

    def _ready(self, want):
        """Bring base parts (indices) to state 2: their connectors in use put into _used. Every base part that could
        hold a partner of one of them is built first, and the SDK's own scan (through the lean filter) is run over
        those parts only; it decides each pair as over the whole model, so it finds the same connectors in use."""
        want = np.unique(np.asarray(want, dtype=int))
        want = want[self._state[want] < 2]
        if not len(want):
            return
        if len(want) == self._base:
            need = done = np.arange(self._base)
        else:
            need = np.flatnonzero(self._partners(want).any(axis=0) | np.isin(np.arange(self._base), want))
            # every part of the scan whose own partners all take part in it gets its use known too, from the same scan
            done = need[~(self._partners(need) & ~np.isin(np.arange(self._base), need)).any(axis=1)]
            done = done[self._state[done] < 2]
        groups = [self._conns(self._seen[j]) for j in need.tolist()]
        self._state[need] = np.maximum(self._state[need], 1)
        busy = kit_mated(meet.mateable(groups)).connectors
        for i in done.tolist():
            self._used.update(c for c in self._conns(self._seen[i]) if c in busy)
        self._state[done] = 2

    def _partners(self, rows):
        """[row, base part]: whether a connector of the base part can mate with one of the row's part (the scan's bound:
        the two parts' connector boxes within their largest reaches and 0.02 studs, as `_sync` compares connectors)."""
        out = np.zeros((len(rows), self._base), dtype=bool)
        for k in range(0, len(rows), 256):
            w = rows[k:k + 256]
            gap = np.maximum(np.maximum(self._blo[None] - self._bhi[w][:, None], self._blo[w][:, None] - self._bhi[None]), 0)
            out[k:k + 256] = np.linalg.norm(gap, axis=2) <= self._breach[w][:, None] + self._breach[None] + 0.02 + PAD
        return out

    def _around(self, lo, hi, reach):
        """Base parts whose connector box can come within `reach` (studs) of the box lo..hi."""
        gap = np.maximum(np.maximum(self._blo - hi, lo - self._bhi), 0)
        return np.flatnonzero(np.linalg.norm(gap, axis=1) <= reach + PAD)

    def _pool(self, region):
        """The connectors of base parts `region` for the scan: (their points in studs, their reach, where each part's
        connectors end, the parts' ordered connectors). Kept per region: a search tries many parts at one spot."""
        key = tuple(region)
        got = self._pools.get(key)
        if got is None:
            conns = [self._conns(self._seen[j]) for j in region]
            flat = [c for cs in conns for c in cs]
            got = self._pools[key] = (np.array([kit._studs(c.position) for c in flat]).reshape(-1, 3),
                                      np.array([max(float(c.length), 0.2) for c in flat]),
                                      np.cumsum([len(cs) for cs in conns], dtype=int), conns)
        return got

    def _sync(self):
        """Bring the kept fields in line with the model."""
        now = self.m._placements
        k = 0
        for a, b in zip(self._seen, now):
            if a is not b:
                break
            k += 1
        if k < self._base or (k == 0 and now):  # an old part went: start again from the whole model
            self._reset_tracking()
            self._load_base(list(now))
            return
        while len(self._seen) > k:
            self._seen.pop()
            self._used -= self._newly.pop()
            self._clash.pop()
            self._cend.pop()
            self._bodies.pop()
        if len(self._lo) > k:
            e = self._cend[-1] if self._cend else 0
            del self._clist[e:]
            self._cpos, self._creach = self._cpos[:e], self._creach[:e]
            self._lo, self._hi = self._lo[:k], self._hi[:k]
        for p in now[k:]:
            e = self._cend[-1] if self._cend else 0
            self._push_later(p)
            found = set()
            if len(self._clist) > e:
                pos, reach = self._cpos[e:], self._creach[e:]
                # the base parts this part's connectors can reach: their use known before it is compared
                region = self._around(pos.min(axis=0), pos.max(axis=0), float(reach.max()) + self._breach + 0.02)
                self._ready(region)
                ppos, preach, ends, conns = self._pool(region.tolist())
                cpos, creach, nb = np.concatenate([ppos, self._cpos[:e]]), np.concatenate([preach, self._creach[:e]]), len(ppos)
                for j in range(e, len(self._clist)):
                    d = np.linalg.norm(cpos - self._cpos[j], axis=1)
                    for i in np.flatnonzero(d <= creach + self._creach[j] + 0.02).tolist():
                        if i >= nb:
                            c = self._clist[i - nb]
                        else:
                            at = int(np.searchsorted(ends, i, side="right"))
                            c = conns[at][i - (int(ends[at - 1]) if at else 0)]
                        if _mate(c, self._clist[j]):
                            found.update((c, self._clist[j]))
            found -= self._used
            self._used |= found
            self._newly.append(found)
            self._clash.append(None)
            self._seen.append(p)

    def _touching(self, p, n):
        """Indices of the first n parts whose meshes overlap placement p (the SDK's test)."""
        body = p.collision_body
        lo, hi = sdk_collision._world_bounds([body])
        gap = np.maximum(self._lo[:n] - hi[0], lo[0] - self._hi[:n]).max(axis=1) if n else np.zeros(0)
        out = []
        for i in np.flatnonzero(gap <= BOUND_EPS).tolist():
            if sdk_collision._intersects(self._bodies[i], body):
                if gap[i] >= -BOUND_EPS:  # boxes that just touch: only the SDK's own sweep can say
                    return [a for a, b in sdk_collision.colliding_pairs([*self._bodies[:n], body]) if b == n]
                out.append(i)
        return out

    def _ncoll(self):
        """Real collisions among the parts placed since the model was read in, for the kit's before and after
        comparisons (they only ever ask whether a part added at the end brought a new one)."""
        self._tick()
        self._sync()
        for k, v in enumerate(self._clash):
            if v is None:
                n = self._base + k
                self._clash[k] = sum(not fits(self._seen[i], self._seen[n])
                                     for i in self._touching(self._seen[n], n))
        return sum(self._clash)

    # ---------------------------------------------------------------- the search
    def free(self, hosts=None, types=None, near=None, radius=None):
        """The kit's free(); with `near` and `radius` (studs) only base parts whose connectors can lie within `radius` of
        `near` are looked at, which leaves out only connectors that that filter would drop."""
        self._sync()
        names = self.m.names
        if hosts is None:
            if near is not None and _finite(near, radius):
                at = np.array(near, dtype=float)
                self._ready(self._around(at, at, float(radius)).tolist())
            else:
                self._ready(range(self._base))
            state, at = self._state, self._at
            sel = [(n, p) for n, p in names.items() if id(p) not in at or state[at[id(p)]] == 2]
        else:
            sel = [(h, self._placed(h)) for h in ([hosts] if isinstance(hosts, str) else hosts)]
            self._ready([self._at[id(p)] for _, p in sel if id(p) in self._at])
        return [(n, c) for n, p in sel for c in self._conns(p)
                if (not types or c.type.name in types)
                and (c not in self._used or float(c.length) >= kit.REUSE.get(c.type.name, 1e9))]

    def _pairs(self, content, hosts, near, radius, src, host_types):
        """(host name, host connector, part connector, rule) in the kit's order."""
        hostc = self.free(hosts, host_types, near, radius)
        if near is not None:
            hostc = [(n, c) for n, c in hostc if kit._dist(kit._studs(c.position), near) <= radius]
        srcc = [c for c in _part_connectors(content.ldraw_id) if not src or c.type.name in src]
        if self._pick is not None:
            allc = listed(content.ldraw_id)
            pick = [self._pick] if isinstance(self._pick, int) else self._pick
            if any(not 0 <= i < len(allc) for i in pick):
                raise ValueError(f"src_pick {self._pick}: {content.ldraw_id} has connectors 0 to {len(allc) - 1}")
            want = {id(allc[i]) for i in pick}
            srcc = [c for c in srcc if id(c) in want]
        for hn, hc in hostc:
            self._tick()
            for sc in srcc:
                rule = mating_rule(sc.type, hc.type)
                if rule is not None:
                    yield hn, hc, sc, rule

    def _table(self, joint, sc, hc, step, slides, flips, swings):
        both = sc.type.name in kit.STUDLIKE and hc.type.name in kit.STUDLIKE
        make = _mounting_table
        if joint is JointKind.BALL:  # the one joint whose list can get out of hand: count before making it
            n = (5 if swings is None else len(swings)) ** 2 * math.ceil(360 / (step or 45))
            self._too_many(n)
            if n > 20_000:
                make = _mounting_table.__wrapped__  # too big to keep
        return make(joint, both, hc.type.name.startswith("hinge_2_"), float(sc.length), float(hc.length), step,
                               _hashable(slides), _hashable(flips), _hashable(swings))

    def _too_many(self, n):
        if n > self.max_poses:
            raise ValueError(f"this search has more than {self.max_poses} poses: name the host with `on`, give `src` and "
                             f"`host_types`, use a smaller `radius`, a larger `step`, or fewer `swings` and `slides`")

    @staticmethod
    def _exactly(content, rest, hc, sc, joint, mt):
        """The exact placement (what the SDK's connect_placement gives), or None when the joint does not hold it."""
        try:
            pose = rest if mt is None else mounting_pose(mt, hc, joint).compose(rest)
        except ValueError:
            return None
        if joint in (JointKind.CYLINDRICAL, JointKind.PRISMATIC) and mt and mt.offset:
            if not connectors_mate(sc.transformed(pose), hc):
                return None
        return Placement(content, pose)

    def _candidates(self, content, hosts, near, radius, src, host_types, step, slides, flips, swings):
        """As the kit's (reach and chain use it); the resting pose of a pair is computed once, not once per mounting."""
        n = 0
        for hn, hc, sc, rule in self._pairs(content, hosts, near, radius, src, host_types):
            mts = self._table(rule.joint, sc, hc, step, slides, flips, swings)[0]
            n += len(mts)
            self._too_many(n)
            try:
                rest = mate_pose(sc, hc)
            except ValueError:
                continue
            for mt in mts:
                pl = self._exactly(content, rest, hc, sc, rule.joint, mt)
                if pl is not None:
                    yield pl, hn, hc, sc, rule.joint, mt

    def attach(self, part, col="light_bluish_gray", on=None, near=None, aim=None, *, src=None, host_types=None,
               step=None, slides=None, flips=None, swings=None, radius=3.0, w_aim=2.0, name=None, tries=60,
               max_err=None, dry=False, must=None, must_deg=20.0, src_pick=None):
        """The kit's attach: same arguments, same result, same messages, except where the kit's place is one the check
        refuses (see point 5 at the top)."""
        content = kit.el(part, col)
        if not src and not host_types and src_pick is None and slides is None and swings is None:
            src = self._by_hinge(part, content, on, near, aim, dict(step=step, flips=flips, radius=radius, w_aim=w_aim,
                                                                   tries=tries, max_err=max_err, must=must, must_deg=must_deg))
        near_s = kit._from_kit(near) if near is not None else None
        cosmin = math.cos(math.radians(must_deg))
        for i in [] if src_pick is None else [src_pick] if isinstance(src_pick, int) else src_pick:
            if not 0 <= i < len(content.connectors):
                raise ValueError(f"attach {part}: the part has no connector number {i}: it has {len(content.connectors)}, "
                                 f"counted from 0; part(\"{content.ldraw_id}\") lists them")
        self._pick = src_pick
        try:
            blocks, total = [], 0
            for hn, hc, sc, rule in self._pairs(content, on, near_s, radius, src, host_types):
                mts, L, off = self._table(rule.joint, sc, hc, step, slides, flips, swings)
                total += len(mts)
                self._too_many(total)
                try:
                    rest = mate_pose(sc, hc)
                except ValueError:
                    continue
                blocks.append((hn, hc, sc, rule.joint, mts, rest, *self._approx(
                    content, rest, hc, sc, rule.joint, L, off, near_s, aim, w_aim, must, cosmin)))
        finally:
            self._pick = None

        def exact(b, k):
            hn, hc, sc, joint, mts, rest = blocks[b][:6]
            return self._exactly(content, rest, hc, sc, joint, mts[k])

        def meets(pl):
            return not must or all(self._cos(pl, k, v) >= cosmin for k, v in must.items())

        count = skipped = 0
        score, where = [], []
        for b, blk in enumerate(blocks):
            s, holds, ok = blk[6:]
            for k in np.flatnonzero((holds == 2) | (ok == 2)).tolist():  # too close to call: ask the exact pose
                pl = exact(b, k)
                holds[k] = pl is not None
                ok[k] = pl is not None and meets(pl)
            keep = np.flatnonzero((holds == 1) & (ok == 1))
            count += len(keep)
            skipped += int(((holds == 1) & (ok == 0)).sum())
            score.append(s[keep])
            where += [(b, k) for k in keep.tolist()]
        if not count and skipped:
            raise ValueError(f"attach {part}: {skipped} poses on {on}, none meets must={must} within {must_deg:g} degrees")
        if not count:
            raise ValueError(f"attach {part}: no free compatible connector on {on} within {radius} studs of {near} "
                             f"(radius is counted from `near` to the HOST's connector; the centre of a long part is far from its joint: raise radius, or check host_types)")
        score = np.concatenate(score)
        order = np.argsort(score, kind="stable").tolist()

        heap, best, i, over = [], None, 0, False

        def in_line(most):
            """(score, rank, which slide, index, placement, mounting), exact and in the kit's order, computed as far as they
            are asked for, up to the score `most` (None: to the end). A second call goes on where the first one stopped."""
            nonlocal best, i, over
            while True:
                while i < count and (not heap or score[order[i]] <= heap[0][0] + EPS):
                    j = order[i]
                    i += 1
                    pl = exact(*where[j])
                    if pl is not None:
                        heapq.heappush(heap, (self._score(pl, near_s, aim, w_aim), j, 0, j, pl, blocks[where[j][0]][4][where[j][1]]))
                if not heap:
                    return
                if best is None:
                    best = heap[0][0]
                if most is not None and heap[0][0] > most:
                    over = True
                    return
                yield heapq.heappop(heap)

        def slid(j, mt):
            """The same place, moved along its joint by a part of a quarter stud, and from the middle also further than
            the two studs the kit looks at, where the joint holds that."""
            hn, hc, sc, joint, mts, rest = blocks[where[j][0]][:6]
            if mt is None or joint not in (JointKind.CYLINDRICAL, JointKind.PRISMATIC):
                return
            most = int((max(float(sc.length), 0.2) + max(float(hc.length), 0.2)) / 0.25) + 1 if not mt.offset else 0
            for d in [*FINE, *(sign * 0.25 * k for k in range(9, most) for sign in (1, -1))]:
                new = dataclasses.replace(mt, offset=float(mt.offset) + d)
                pl = self._exactly(content, rest, hc, sc, joint, new)
                if pl is not None and meets(pl):
                    yield pl, new

        name = self._name(name, content)
        line = in_line(max_err)
        first = list(itertools.islice(line, 1))
        if over:
            raise ValueError(f"attach {part}: no pose near the asked place: the best of {count} poses on {on} is {best:.2f} off "
                             f"(studs, with the aim error), max_err allows {max_err:g}. Nothing was hit: move `near`, take another host or joint part, or raise max_err")
        if name in self.m.names:
            raise ValueError(f"a part named {name!r} already exists")
        self._sync()
        n = len(self._seen)
        seen, hits, tried = set(), set(), 0
        clash = []  # places the kit's rule takes and the check does not: (index, mounting, part run into)
        stuck, later = Counter(), []  # how often that came up at one spot of a joint; the other angles there wait till the end
        for sc_, rank, bent, j, pl, mt in itertools.chain(first, line, later):
            spot = clash and mt and (where[j][0], mt.flip, round(float(mt.offset), 3))
            if spot and stuck[spot] >= ANGLES and bent >= 0:
                if len(later) < MOST_LATER:
                    later.append((sc_, rank, -1, j, pl, mt))
                continue
            key = kit._posekey(pl.pose)
            if key in seen:
                continue
            seen.add(key)
            if bent <= 0:
                tried += 1
            if tried > tries and (not clash or tried > (60 if dry else MOST_TRIES)):
                break
            self._tick()
            touch = self._touching(pl, n)
            if any(not interlock.explained(self._seen[i], pl) for i in touch):
                if tried <= 3 and bent <= 0:
                    hits.update(self.m.name_of(self._seen[i]) for i in touch)
                continue
            into = next((self._seen[i] for i in touch if not _passes(self._seen[i], pl)), None)
            if into is not None:
                stuck[where[j][0], mt and mt.flip, round(float(mt.offset), 3) if mt else 0] += 1
                if bent <= 0:
                    if slides is None and len(clash) < MOST_BENT:
                        for m, (pl2, mt2) in enumerate(slid(j, mt), 1):
                            # of two equally near places: a small slide first, then the kit's own places, then the far slides
                            after = 0 if abs(mt2.offset - mt.offset) < 0.25 else count
                            heapq.heappush(heap, (self._score(pl2, near_s, aim, w_aim), j + after, m, j, pl2, mt2))
                    clash.append((j, mt, into))
                continue
            hn, hc, sc, joint = blocks[where[j][0]][:4]
            if mt and touch and bent <= 0 and (kit._hollow(hc, self._conns(self._placed(hn))) or kit._hollow(sc, content.connectors)):
                sc_, pl, mt = self._stood_higher(blocks[where[j][0]], where[j][1], (sc_, pl, mt), n, exact, where[j][0],
                                                 lambda q: self._score(q, near_s, aim, w_aim), max_err)
            if dry:
                return sc_, hn, sc.type.name, hc.type.name, mt
            self.m.add_raw(content, pl.pose, name=name)
            how = f"{sc.type.name} on {hn}'s {hc.type.name} ({joint.name.lower()}"
            if mt:
                how += f", angle {mt.angle:g}" + (", flipped" if mt.flip else "") + (f", slide {mt.offset:g}" if mt.offset else "")
                if joint is JointKind.BALL:
                    how += f", swing {mt.swing_x:g}/{mt.swing_y:g}"
            how += f"), off target by {sc_:.2f}"
            if clash:
                how += f"; moved, because in the first place tried it would run into {self.m.name_of(clash[0][2])}"
            self.log.append(f"{name}: {how}")
            self.last = {"name": name, "err": sc_, "host": hn, "joint": joint.name, "mount": mt}
            return name
        if clash:
            raise ValueError(self._nothing_fits(part, clash, slides, slid, n, (src or host_types) and not self._deciding and dict(
                col=col, on=on, near=near, aim=aim, radius=radius, must=must, must_deg=must_deg, max_err=max_err, name=name, tries=tries)))
        more = self._past(in_line(None), seen, n, max_err, tries) if over else ""
        own = f" (its host {on} among them: those poses run into the host itself)" if isinstance(on, str) and on in hits else ""
        raise ValueError(f"attach {part}: {count} poses on {on}, every one of the best {tried} collides or is too far (best error {best:.2f}); "
                         f"the nearest poses hit: {sorted(hits) or 'parts the kit cannot name'}{own}{more}")

    def _past(self, line, seen, n, max_err, tries):
        """The end of a refusal when the search stopped at max_err: the nearest place past it that hits nothing, as the kit names
        it. Here the place must also pass the check, or the caller would be sent to a place that is refused."""
        looked = 0
        for sc_, _, _, _, pl, _ in line:
            key = kit._posekey(pl.pose)
            if sc_ <= max_err or key in seen:
                continue
            seen.add(key)
            looked += 1
            self._tick()
            if all(fits(self._seen[i], pl) for i in self._touching(pl, n)):
                return (f". Past max_err a pose hits nothing: {sc_:.2f} off, its centre at {kit._kit(pl.center)}: move `near` there (the centre of a part turned sideways is"
                        f" its box's, often a plate or two from where its studs meet), or raise max_err to {math.ceil(sc_ * 100) / 100:g}")
            if looked >= tries:
                break
        return ""

    def _holds(self, pl, n):
        """How many of the first n parts the placement pl would hold to: the pairs the kit's own mated() would add."""
        cs = ordered(pl.connectors)
        if not cs:
            return 0
        at = np.array([kit._studs(c.position) for c in cs])
        near = self._around(at.min(axis=0), at.max(axis=0), max(max(float(c.length), 0.2) for c in cs) + self._breach + 0.02).tolist()
        groups = [self._conns(self._seen[i]) for i in [*near, *range(self._base, n)]]
        if near:
            self._state[near] = np.maximum(self._state[near], 1)
        return sum(b == len(groups) for _, b in kit_mated(meet.mateable([*groups, cs])).pairs)

    def _stood_higher(self, block, k, won, n, exact, b, score, max_err):
        """The kit's `_clear`: a peg in a hollow stud that overlaps as a joint often only stands too deep. The same joint at the
        same angle, up to a quarter stud along the peg, when nothing overlaps there and it holds to as many parts. Else `won`."""
        mts, holds, ok = block[4], block[7], block[8]
        mt, near = won[2], []
        for q, m in enumerate(mts):
            if holds[q] == 1 and ok[q] == 1 and (m.angle, m.flip) == (mt.angle, mt.flip) and 0 < abs(m.offset - mt.offset) <= 0.25:
                pl = exact(b, q)
                s = pl and score(pl)
                if pl is not None and (max_err is None or s <= max_err):
                    near.append((round(abs(m.offset - mt.offset), 6), s, q, pl, m))
        held = self._holds(won[1], n) if near else 0
        for _, s, _, pl, m in sorted(near, key=lambda c: c[:3]):
            self._tick()
            if not self._touching(pl, n) and self._holds(pl, n) >= held:
                return s, pl, m
        return won

    def _nothing_fits(self, part, clash, slides, slid, n, wider):
        """The refusal when the only places left are ones the check calls an overlap, with what to try instead."""
        j, mt, into = clash[0]
        why = f"attach {part}: the joint would hold, but every place tried there pushes the part into {self.m.name_of(into)}. Try "
        if slides is not None:
            for pl, new in slid(j, mt):
                if all(fits(self._seen[i], pl) for i in self._touching(pl, n)):
                    return why + f"slides [{new.offset:g}], where it fits, or leave slides out."
            why += "to leave slides out, "
        if wider:  # the kinds of joint were given: does another kind fit?
            try:
                _, _, mine, its, _ = self.attach(part, dry=True, **wider)
                return why + f"src [\"{mine}\"] with host_types [\"{its}\"], where it fits."
            except OutOfTime:
                raise
            except ValueError:
                pass
        return why + "another connector of either part (src, host_types, src_pick), another direction (aim), or another part."

    @staticmethod
    def _approx(content, rest, hc, sc, joint, L, off, near, aim, w_aim, must, cosmin):
        """For every mounting: score, whether the joint holds (1, 0, 2 = too close to call), whether `must` is met."""
        F = hc.frame.array
        R0 = rest.rotation.array
        turn = F @ L @ F.T                      # the mounting's turn in the world
        n = len(off)
        s = np.zeros(n)
        if near is not None:
            at = np.array(kit._studs(hc.position))
            lo, hi = content.bounding_box
            mid = (np.array(kit._studs(lo)) + np.array(kit._studs(hi))) / 2
            c0 = R0 @ mid + np.array(kit._studs(rest.translation))
            axis = np.array([float(hc.axis.x), float(hc.axis.y), float(hc.axis.z)])
            s += np.linalg.norm(turn @ (c0 - at) + at + off[:, None] * axis - np.array(near), axis=1)
        own = lambda k: R0 @ (kit.LOCAL[k] if isinstance(k, str) else kit.bl.Vec3(*k)).array  # noqa: E731
        for k, v in (aim or {}).items():
            s += w_aim * (1 - turn @ own(k) @ np.array(kit._norm(v)))
        ok = np.ones(n, dtype=int)
        for k, v in (must or {}).items():
            d = turn @ own(k) @ np.array(kit._norm(v)) - cosmin
            ok = np.where((np.abs(d) <= EPS) & (ok > 0), 2, np.where(d < 0, 0, ok))
        holds = np.ones(n, dtype=int)
        if joint in (JointKind.CYLINDRICAL, JointKind.PRISMATIC):
            d = max(float(sc.length), 0.2) + max(float(hc.length), 0.2) - np.abs(off) - (MIN_SLIDE_OVERLAP - BUILD_TOLERANCE)
            holds = np.where(off == 0, 1, np.where(np.abs(d) <= EPS, 2, d > 0))
        return s, holds, ok


def trim_caches(limit=200_000):
    """The caches below grow with every new angle ever tried; a server that lives long empties them now and then.
    They only save time: nothing in them changes a result."""
    if sdk_conversion.rotation_to_ldraw.cache_info().currsize > limit:
        sdk_conversion.rotation_to_ldraw.cache_clear()
    for kept in (interlock._cache, judge._kinds):
        if len(kept) > limit:
            kept.clear()
