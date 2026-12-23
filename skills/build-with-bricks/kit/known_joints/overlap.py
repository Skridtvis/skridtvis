"""How deep, and where, two placed parts overlap.

BrickWright only answers yes or no. To tell a pin's friction ridge from a pin pushed in too far, the overlap itself
has to be measured. The measurement starts at the triangles where the two surfaces cross and spreads over each part's
surface for as long as it stays inside the other part, so it costs little when the overlap is small. Every triangle
reached is sampled about every SPACING LDU. A sample's depth is its distance to the nearest surface of the other part.
Everything is in the first part's own LDraw frame, in LDU (1 LDU is 0.4 mm).

The meshes are BrickNet's: every surface is set back 0.25 LDU, so a depth here is about 0.5 LDU less than in the
LDraw drawings.
"""
from __future__ import annotations

import time
from contextlib import contextmanager
from dataclasses import dataclass
from functools import lru_cache

import fcl
import numpy as np

from bricklayer.geometry.collision import pose_resting

SPACING = 1.0
CAP = 2.0  # beyond this a depth is only known to be at least this


class TimeUp(Exception):
    """The time given with time_limit() ran out in the middle of a measurement."""


_until: list = [None]


@contextmanager
def time_limit(until):
    """Within it a measurement that is still going on at `until` (time.monotonic) breaks off with TimeUp. None: no limit, as everywhere else."""
    before, _until[0] = _until[0], until
    try:
        yield
    finally:
        _until[0] = before


def _tick():
    if _until[0] is not None and time.monotonic() > _until[0]:
        raise TimeUp


@dataclass(frozen=True)
class Overlap:
    points: np.ndarray  # (n, 3) samples of one part that lie inside the other
    depths: np.ndarray  # (n,) how deep each one lies, at most CAP
    whole: bool         # False when the measurement stopped early, at a sample deeper than asked about

    @property
    def depth(self) -> float:
        return float(self.depths.max()) if len(self.depths) else 0.0


class Surface:
    """A part's mesh, ready to be walked over: its triangles and which of them touch each other."""

    def __init__(self, mesh):
        self.tris = mesh.vertices[mesh.faces]
        # corners at the same place count as one, whatever the mesh says: some meshes have open seams
        _, same = np.unique(np.round(mesh.vertices, 2), axis=0, return_inverse=True)
        corners = same.reshape(-1)[mesh.faces]
        order = np.argsort(corners.reshape(-1), kind="stable")
        self._owner = order // 3
        self._start = np.searchsorted(corners.reshape(-1)[order], np.arange(corners.max() + 2))
        self._corners = corners
        sides = np.sort(np.concatenate([corners[:, [0, 1]], corners[:, [1, 2]], corners[:, [2, 0]]]), axis=1)
        sides = sides[sides[:, 0] != sides[:, 1]]
        self.closed = bool(np.all(np.unique(sides, axis=0, return_counts=True)[1] % 2 == 0))

    def around(self, triangles) -> np.ndarray:
        found = [self._owner[self._start[c]:self._start[c + 1]] for c in np.unique(self._corners[triangles])]
        return np.unique(np.concatenate(found)) if found else np.empty(0, int)


@lru_cache(maxsize=512)
def surface(collider) -> Surface:
    return Surface(collider.mesh)


def measure(a, b, pose: bytes, stop: float = CAP, cap: float = CAP, sure: bool = False) -> Overlap:
    """The overlap of two colliders, b placed in a's frame by `pose` (BrickWright's relative_pose).

    Stops as soon as a sample deeper than `stop` is found. With an infinite `stop` depth does not matter: it is not
    measured, and every sample gets 0. Depths are told up to `cap`; one that reads `cap` is at least that.
    `sure` leaves out the samples that only the slow way of inside() can place: the depth is then at least what is found, and found much sooner.
    """
    v = np.frombuffer(pose)
    rotation, shift = v[:9].reshape(3, 3), v[9:]
    pose_resting(b, pose)
    result = fcl.CollisionResult()
    fcl.collide(a.static, b.resting, fcl.CollisionRequest(num_max_contacts=200_000, enable_contact=True), result)
    hits = np.array([(c.b1, c.b2) for c in result.contacts], int).reshape(-1, 2)
    sa, sb = surface(a), surface(b)
    tris_a, tris_b = sa.tris, sb.tris @ rotation.T + shift
    points, depths = [], []
    whole = True
    for mine, tris, its, other, first in ((sa, tris_a, sb, tris_b, hits[:, 0]), (sb, tris_b, sa, tris_a, hits[:, 1])):
        for p, d in _walk(mine, tris, other, np.unique(first), its.closed, stop < float("inf"), cap, sure):
            points.append(p)
            depths.append(d)
            if len(d) and d.max() > stop:
                whole = False
                break
        if not whole:
            break
    if not points:
        return Overlap(np.empty((0, 3)), np.empty(0), whole)
    return Overlap(np.concatenate(points), np.concatenate(depths), whole)


def _walk(mine: Surface, tris, other, todo, closed, deep=True, cap=CAP, sure=False):
    """Samples of `tris` inside `other`, ring by ring out from the triangles in `todo`."""
    done = np.zeros(len(tris), bool)
    lo, hi = other.min((0, 1)), other.max((0, 1))
    while len(todo):
        done[todo] = True
        p, owner = _samples(tris[todo], lo, hi)
        # triangles that meet share samples: look at one per half SPACING, and tell the others
        _, one, same = np.unique(np.round(p * (2 / SPACING)).astype(np.int64), axis=0, return_index=True, return_inverse=True)
        p = p[one]
        in_it = np.zeros(len(p), bool)
        # a few first: a deep overlap is usually seen at once, and the rest need not be looked at
        for part in (slice(0, None, 9), np.arange(len(p)) % 9 != 0):
            in_it[part] = votes(p[part], other, closed) == 3 if sure else inside(p[part], other, closed)
            found = p[part][in_it[part]]
            if len(found):
                yield found, _distance(found, other, cap) if deep else np.zeros(len(found))
        if not in_it.any():
            return
        ring = mine.around(todo[np.unique(owner[in_it[same.reshape(-1)]])])
        todo = ring[~done[ring]]


def _samples(tris, lo, hi):
    """Corners plus an even spread of points over each triangle, kept to the box, with the triangle each came from."""
    longest = np.linalg.norm(tris - np.roll(tris, 1, axis=1), axis=2).max(1)
    steps = np.clip(np.ceil(longest / SPACING).astype(int), 1, 1000)
    out, owner = [np.empty((0, 3))], [np.empty(0, int)]
    for n in np.unique(steps):
        w = _spread(int(n))
        which = np.nonzero(steps == n)[0]
        for k in range(0, len(which), 64):
            p = np.einsum("kc,tcd->tkd", w, tris[which[k:k + 64]])
            keep = np.all((p >= lo) & (p <= hi), axis=2)
            out.append(p[keep])
            owner.append(which[k:k + 64][np.nonzero(keep)[0]])
    return np.concatenate(out), np.concatenate(owner)


@lru_cache(maxsize=256)
def _spread(n: int) -> np.ndarray:
    i, j = np.meshgrid(np.arange(n + 1), np.arange(n + 1), indexing="ij")
    keep = i + j <= n
    u, v = i[keep] / n, j[keep] / n
    return np.stack([1 - u - v, u, v], 1)


def inside(points, tris, closed=False) -> np.ndarray:
    """Which points lie inside a mesh. One ray from each point tells, when the mesh is closed.

    Otherwise three rays are cast from each point. When they do not agree, the mesh leaks there (the long pins 6558 and 32054
    have more than 300 open edges), and the winding number, which a small gap hardly changes, decides.
    """
    said = votes(points, tris, closed)
    out = said == 3
    split = np.nonzero((said == 1) | (said == 2))[0]
    for k in range(0, len(split), 128):
        out[split[k:k + 128]] = _winding(points[split[k:k + 128]], tris) > 0.5
    return out


def votes(points, tris, closed=False) -> np.ndarray:
    """How many of three rays say that a point lies inside: 3 inside, 0 outside, 1 or 2 where the mesh leaks. A closed mesh needs one ray: 3 or 0."""
    if not len(points):
        return np.zeros(0, int)
    if closed:
        return _odd(points, tris).astype(int) * 3
    return sum(_odd(points[:, turn], tris[:, :, turn]).astype(int) for turn in ([0, 1, 2], [1, 2, 0], [2, 0, 1]))


def _patches(values, size):
    """Indices of `values` (n, k) in groups that lie close together, so each group meets few triangles."""
    cells = np.floor(values / size).astype(np.int64)
    _, group = np.unique(cells, axis=0, return_inverse=True)
    group = group.reshape(-1)
    order = np.argsort(group, kind="stable")
    return np.split(order, np.nonzero(np.diff(group[order]))[0] + 1)


def _odd(points, tris) -> np.ndarray:
    """Which points have an odd number of surfaces beyond them along x."""
    odd = np.zeros(len(points), bool)
    # a ray through an edge would be counted twice, so every ray is moved a hair off the drawing grid
    y, z = points[:, 1] + 1.37e-5, points[:, 2] + 2.11e-5
    lo, hi = tris.min(1), tris.max(1)
    ahead = hi[:, 0] >= points[:, 0].min()
    tris, lo, hi = tris[ahead], lo[ahead], hi[ahead]
    for s in _patches(points[:, 1:], 4.0):
        _tick()
        ys, zs = y[s], z[s]
        t = tris[(lo[:, 1] <= ys.max()) & (hi[:, 1] >= ys.min()) & (lo[:, 2] <= zs.max()) & (hi[:, 2] >= zs.min())]
        x0, y0, z0 = t[:, 0].T
        x1, y1, z1 = t[:, 1].T
        x2, y2, z2 = t[:, 2].T
        det = (y1 - y0) * (z2 - z0) - (y2 - y0) * (z1 - z0)
        flat = np.abs(det) < 1e-12
        det = np.where(flat, 1, det)
        py, pz = ys[:, None] - y0, zs[:, None] - z0
        u = (py * (z2 - z0) - pz * (y2 - y0)) / det
        v = (pz * (y1 - y0) - py * (z1 - z0)) / det
        hit = (u >= 0) & (v >= 0) & (u + v <= 1) & ~flat
        hit &= x0 + u * (x1 - x0) + v * (x2 - x0) > points[s, 0, None]
        odd[s] = hit.sum(1) % 2 == 1
    return odd


def _winding(points, tris) -> np.ndarray:
    """How many times the mesh wraps around each point: 1 inside, 0 outside, in between at a gap. A few points at a time and coordinate by coordinate:
    the numbers then stay in the processor's own memory, which is several times faster."""
    out = np.empty(len(points))
    corners = [[tris[:, k, d] for d in range(3)] for k in range(3)]
    for n in range(0, len(points), 8):
        _tick()
        p = points[n:n + 8]
        a, b, c = ([v - p[:, d, None] for d, v in enumerate(corner)] for corner in corners)
        la, lb, lc = (np.sqrt(x * x + y * y + z * z) for x, y, z in (a, b, c))
        num = a[0] * (b[1] * c[2] - b[2] * c[1]) + a[1] * (b[2] * c[0] - b[0] * c[2]) + a[2] * (b[0] * c[1] - b[1] * c[0])
        den = la * lb * lc + _dot(a, b) * lc + _dot(b, c) * la + _dot(c, a) * lb
        out[n:n + 8] = np.abs(np.arctan2(num, den).sum(1)) / (2 * np.pi)
    return out


def _dot(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _distance(points, tris, cap=CAP) -> np.ndarray:
    """Distance from each point to the nearest triangle, at most `cap`."""
    out = np.full(len(points), cap)
    lo, hi = tris.min(1) - cap, tris.max(1) + cap
    for s in _patches(points, 4.0):
        _tick()
        p = points[s]
        near = tris[np.all((lo <= p.max(0)) & (hi >= p.min(0)), axis=1)]
        if len(near):
            out[s] = np.minimum(cap, np.sqrt(_squared(p, near).min(1)))
    return out


def _squared(p, t) -> np.ndarray:
    """Squared distance of every point to every triangle."""
    a, b, c = t[:, 0], t[:, 1], t[:, 2]
    n = np.cross(b - a, c - a)
    nn = np.einsum("td,td->t", n, n)
    flat = nn < 1e-12
    nn = np.where(flat, 1, nn)
    best = np.full((len(p), len(t)), np.inf)
    over = np.ones((len(p), len(t)), bool) & ~flat
    for s, e in ((a, b), (b, c), (c, a)):
        d = e - s
        ps = p[:, None] - s[None]
        along = np.clip(np.einsum("ptd,td->pt", ps, d) / np.maximum(np.einsum("td,td->t", d, d), 1e-12), 0, 1)
        r = ps - along[..., None] * d
        best = np.minimum(best, np.einsum("ptd,ptd->pt", r, r))
        over &= np.einsum("ptd,td->pt", ps, np.cross(n, d)) >= 0
    h = np.einsum("ptd,td->pt", p[:, None] - a[None], n)
    return np.where(over, np.minimum(best, h * h / nn), best)
