# SPDX-License-Identifier: Apache-2.0
"""Where two parts' true meshes first touch along the vertical: `mesh_touch`, read on the meshes' own vertices
against the other's triangles, both ways. Stdlib only."""
from . import joint, solid

MESH_WINDOW = 4.5    # LDU: how far the true meshes may move the coarse stop, up or down (the coarse step is 4)


def _world_tris(part, pos, R):
    out = []
    for t in solid._tris(part):
        out.append(tuple(tuple(pos[k] + joint._app(R, v)[k] for k in range(3)) for v in t[:3]))
    return out


def _crossings(tris, x, z):
    """The y of every triangle the vertical line through (x, z) passes through."""
    ys = []
    for (a, b, c, lo, hi) in tris:
        if not (lo[0] <= x <= hi[0] and lo[1] <= z <= hi[1]):
            continue
        d = (b[0] - a[0]) * (c[2] - a[2]) - (c[0] - a[0]) * (b[2] - a[2])
        if abs(d) < 1e-12:
            continue
        u = ((x - a[0]) * (c[2] - a[2]) - (c[0] - a[0]) * (z - a[2])) / d
        v = ((b[0] - a[0]) * (z - a[2]) - (x - a[0]) * (b[2] - a[2])) / d
        # strictly inside: a point on a triangle's edge (a wheel's flange root on the rail's inner corner) is beside
        # the surface, not under it, and counting it would make the parity read it as inside
        if u <= 1e-4 or v <= 1e-4 or u + v >= 1 - 1e-4:
            continue
        ys.append(a[1] + u * (b[1] - a[1]) + v * (c[1] - a[1]))
    return ys


def _boxed(tris):
    return [(a, b, c, (min(a[0], b[0], c[0]), min(a[2], b[2], c[2])), (max(a[0], b[0], c[0]), max(a[2], b[2], c[2])))
            for a, b, c in tris]


def _first_touch(verts, tris, down, window=None, where=None):
    """How far `verts` move (down when `down`, y is down) until one first meets the surface `tris`; negative when one
    is already inside it (an odd number of crossings ahead of it the other way): how far back it must go. None when
    none meets it within MESH_WINDOW."""
    best = None
    seen = set()
    for v in verts:
        key = (round(v[0], 3), round(v[1], 3), round(v[2], 3))
        if key in seen:
            continue
        seen.add(key)
        ys = _crossings(tris, v[0], v[2])
        if not ys:
            continue
        ahead = sorted((y - v[1]) if down else (v[1] - y) for y in ys)
        behind = [-s for s in ahead if s < -1e-6]
        front = [s for s in ahead if s >= -1e-6]
        if len(behind) % 2 == 1:            # inside the other: back out to the nearest surface behind it
            d = -min(behind)
        elif front:
            d = front[0]
        else:
            continue
        if abs(d) <= (MESH_WINDOW if window is None else window) and (best is None or d < best):
            best = d
            if where is not None:
                where[:] = [v]
    return best


def mesh_touch(part, pos, R, hpart, hpos, hR, window=None):
    """(d, point) for one part over a held one: how far it moves down (negative: up) until the true meshes
    first touch, both ways, and the world point where they do; None when they do not within `window`."""
    hlo, hhi = solid.world_box(hpart, hpos, hR)
    blo, bhi = solid.world_box(part, pos, R)
    if not (blo[0] < hhi[0] and bhi[0] > hlo[0] and blo[2] < hhi[2] and bhi[2] > hlo[2]):
        return None
    ht, bt = _world_tris(hpart, hpos, hR), _world_tris(part, pos, R)
    w1, w2 = [], []
    d1 = _first_touch([v for t in bt for v in t if hlo[0] - 1 <= v[0] <= hhi[0] + 1 and hlo[2] - 1 <= v[2] <= hhi[2] + 1],
                      _boxed(ht), True, window, w1)
    d2 = _first_touch([v for t in ht for v in t if blo[0] - 1 <= v[0] <= bhi[0] + 1 and blo[2] - 1 <= v[2] <= bhi[2] + 1],
                      _boxed(bt), False, window, w2)
    got = [(d, w[0]) for d, w in ((d1, w1), (d2, w2)) if d is not None and w]
    return min(got) if got else None
