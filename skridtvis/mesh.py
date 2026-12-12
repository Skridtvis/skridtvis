# SPDX-License-Identifier: Apache-2.0
"""Triangles, vertices and boxes of LDraw parts: the small geometry the connection layer and `verdict` read.

Stdlib only. Every function reads the LDraw library through `ldraw` (SKRIDTVIS_LDRAW); nothing is drawn.

    part_triangles(model, part)   # [(p, q, r)] in the part's own frame (embedded parts first through model.find)
    part_mesh(part)               # [(triangle, lo, hi)], each triangle with its box
    vertices(part)                # the part's distinct true vertices
    walk_triangles(name, m, o, acc)   # the walk behind part_triangles
    tri_box_overlap(tri, lo, hi)  # separating-axis test of a triangle against a box
    box_pairs(boxes)              # pairs of world boxes that overlap
    cells(boxes)                  # the grid cells box_pairs would fill, counted without filling them
    crowding(boxes)               # an upper bound of box_pairs' work, read before it is done
    flat_part(idx, part, pos, R)  # an `ldr_io.FlatPart` at a pose
"""
import math

from . import ldraw


def walk_triangles(name, m, o, acc, depth=0):
    """Mirrors ldraw._walk's own traversal (same recursion, same matrix
    composition) but collects triangles instead of a bounding box: every
    type-3 line as one triangle, every type-4 as two. Unlike ldraw._walk, a
    stud sub-part is walked into, not excluded: a part's own sideways or
    downward studs (a door's "Stud Handle") have no other representation."""
    if depth > 12:
        return
    path = ldraw._find(name)
    if not path:
        return
    for ln in ldraw._lines(path):
        t = ln.split()
        if not t:
            continue
        if t[0] == "1" and len(t) >= 15:
            v = list(map(float, t[2:14]))
            so = ldraw._app(m, v[0:3])
            so = (so[0] + o[0], so[1] + o[1], so[2] + o[2])
            walk_triangles(" ".join(t[14:]), ldraw._mul(m, tuple(v[3:12])), so, acc, depth + 1)
        elif t[0] in ("3", "4"):
            n = 3 if t[0] == "3" else 4
            v = list(map(float, t[2:2 + 3 * n]))
            pts = []
            for i in range(n):
                p = ldraw._app(m, v[i * 3:i * 3 + 3])
                pts.append((p[0] + o[0], p[1] + o[1], p[2] + o[2]))
            acc.append((pts[0], pts[1], pts[2]))
            if n == 4:
                acc.append((pts[0], pts[2], pts[3]))


_TRI_CACHE = {}


def part_triangles(model, part):
    """A part's triangles in its own frame, resolved through model.find (embedded parts first)."""
    key = (getattr(model, "custom", None), part.lower())
    if key not in _TRI_CACHE:
        acc = []
        orig = ldraw._find
        ldraw._find = model.find if model is not None else orig
        try:
            # a part-declared block can be named "*.ldr" (LDraw allows any
            # extension on a `0 FILE` name); appending ".dat" to any name that
            # does not already end in ".dat" used to make such a block draw
            # nothing, reading as geometry-less to a caller like validate_ldr.
            name = part if part.lower().endswith((".dat", ".ldr")) else part + ".dat"
            walk_triangles(name, ldraw.I3, (0.0, 0.0, 0.0), acc)
        finally:
            ldraw._find = orig
        _TRI_CACHE[key] = acc
    return _TRI_CACHE[key]


_mesh_cache = {}


def part_mesh(part):
    """[(triangle, lo, hi)] of a part's own triangles in its frame (studs and hollows included), read once."""
    c = ldraw.canonical(part)
    if c not in _mesh_cache:
        out = []
        for tri in part_triangles(None, c):
            out.append((tri, tuple(min(v[k] for v in tri) for k in range(3)),
                        tuple(max(v[k] for v in tri) for k in range(3))))
        _mesh_cache[c] = out
    return _mesh_cache[c]


_verts = {}


def vertices(part):
    canon = ldraw.canonical(part)
    got = _verts.get(canon)
    if got is None:
        seen = set()
        for tri in part_triangles(None, canon):
            for v in tri[:3]:
                seen.add(tuple(v))
        got = _verts[canon] = list(seen)
    return got


def tri_box_overlap(tri, lo, hi):
    """Separating-axis test: does the triangle `tri` (three points) meet the
    closed box [lo, hi]? The 13 axes are the box's 3 face normals, the
    triangle's normal, and the 9 cross products of box and triangle edges.
    Symmetric under negating or swapping axes, as `_bin_compiled` needs."""
    c = ((lo[0] + hi[0]) * 0.5, (lo[1] + hi[1]) * 0.5, (lo[2] + hi[2]) * 0.5)
    h = ((hi[0] - lo[0]) * 0.5, (hi[1] - lo[1]) * 0.5, (hi[2] - lo[2]) * 0.5)
    v = [(q[0] - c[0], q[1] - c[1], q[2] - c[2]) for q in tri]
    e = [(v[1][0] - v[0][0], v[1][1] - v[0][1], v[1][2] - v[0][2]),
         (v[2][0] - v[1][0], v[2][1] - v[1][1], v[2][2] - v[1][2]),
         (v[0][0] - v[2][0], v[0][1] - v[2][1], v[0][2] - v[2][2])]
    axes = [(1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0)]
    n = (e[0][1] * e[1][2] - e[0][2] * e[1][1], e[0][2] * e[1][0] - e[0][0] * e[1][2],
         e[0][0] * e[1][1] - e[0][1] * e[1][0])
    tests = axes + [n]
    for u in axes:
        for ed in e:
            tests.append((u[1] * ed[2] - u[2] * ed[1], u[2] * ed[0] - u[0] * ed[2],
                          u[0] * ed[1] - u[1] * ed[0]))
    for ax in tests:
        if abs(ax[0]) + abs(ax[1]) + abs(ax[2]) == 0.0:
            continue
        ps = [q[0] * ax[0] + q[1] * ax[1] + q[2] * ax[2] for q in v]
        r = h[0] * abs(ax[0]) + h[1] * abs(ax[1]) + h[2] * abs(ax[2])
        if min(ps) > r or max(ps) < -r:
            return False
    return True


CELL_LIMIT = 2_000_000      # grid cells (40 LDU) the boxes of one call may fill: past this `crowding` answers
                            # infinity and `box_pairs` refuses, before one cell is filled. A box placed with a large
                            # scale would otherwise fill billions; the 1,836 models of the LDraw Official Model
                            # Repository fill at most about 63,000


def cells(boxes, cell=40.0):
    """The number of (box, cell) entries `box_pairs` and `crowding` would make for these boxes, counted from the boxes'
    extents alone, without filling one cell; infinity when a box has a coordinate that is not finite."""
    total = 0
    for lo, hi in boxes.values():
        if not all(math.isfinite(v) for v in tuple(lo) + tuple(hi)):
            return math.inf
        n = 1
        for k in range(3):
            n *= int(hi[k] // cell) - int(lo[k] // cell) + 1
        total += n
    return total


def crowding(boxes, cell=40.0):
    """The number of pairs `box_pairs` would weigh for these boxes (pairs sharing one of its 40 LDU cells), counted
    from the cells' occupancy without forming a pair: an upper bound of the pair work, read before it is done.
    Infinity, at once, when the boxes would fill more than `CELL_LIMIT` cells (or a box is not finite)."""
    if cells(boxes, cell) > CELL_LIMIT:
        return math.inf
    grid = {}
    for lo, hi in boxes.values():
        for x in range(int(lo[0] // cell), int(hi[0] // cell) + 1):
            for z in range(int(lo[2] // cell), int(hi[2] // cell) + 1):
                for y in range(int(lo[1] // cell), int(hi[1] // cell) + 1):
                    grid[(x, z, y)] = grid.get((x, z, y), 0) + 1
    return sum(k * (k - 1) // 2 for k in grid.values())


def box_pairs(boxes):
    """Pairs (i, j), i < j, whose world boxes overlap (not only touch). A grid of 40 LDU cubes (in height too: a
    column of 20,000 bricks shares one cell across the ground and would be all pairs), so the cost follows the pairs
    that are there. Raises ValueError, before one cell is filled, when the boxes would fill more than `CELL_LIMIT`
    cells or a box is not finite."""
    cell = 40.0
    n = cells(boxes, cell)
    if n > CELL_LIMIT:
        raise ValueError(f"the parts' boxes are too large to pair: they would fill {n} cells of {cell:g} LDU, more "
                         f"than {CELL_LIMIT}")
    grid = {}
    for i, (lo, hi) in boxes.items():
        for x in range(int(lo[0] // cell), int(hi[0] // cell) + 1):
            for z in range(int(lo[2] // cell), int(hi[2] // cell) + 1):
                for y in range(int(lo[1] // cell), int(hi[1] // cell) + 1):
                    grid.setdefault((x, z, y), []).append(i)
    out = set()
    for ids in grid.values():
        for a in range(len(ids)):
            for b in range(a + 1, len(ids)):
                i, j = (ids[a], ids[b]) if ids[a] < ids[b] else (ids[b], ids[a])
                if (i, j) in out:
                    continue
                lo1, hi1 = boxes[i]
                lo2, hi2 = boxes[j]
                if all(lo2[k] < hi1[k] and hi2[k] > lo1[k] for k in range(3)):
                    out.add((i, j))
    return sorted(out)


def flat_part(idx, part, ldu, matrix):
    from .ldr_io import FlatPart
    return FlatPart(idx, ldraw.canonical(part) + ".dat", "1", tuple(float(v) for v in matrix),
                    tuple(float(v) for v in ldu), "")
