# SPDX-License-Identifier: Apache-2.0
"""True shapes in the stud-up lattice.

A lattice part claims the cells its body touches. A wedge plate, a round or quarter-round plate or
brick, a cut corner or a slope touches cells it fills only in part, and without this module nothing else could use
the rest of such a cell. Here every claimed cell is measured on the part's true solid (`skridtvis/solid.py`):
seen from above, how much of the cell's floor has the part's solid over it, at or above the cell's
bottom. A cell with free floor is *partial*.

Two lattice parts may then share a cell when it is partial for at least one of them and the solid test
finds no solid inside solid between the two. Nothing else changes: the first part keeps the cell in the
owner maps, a design that puts nothing into a partial cell never asks this module anything and builds
exactly as before, and a cell fully filled by both parts is still an OVERLAP.

The measure samples 8 x 8 columns on a 2 LDU pitch, 3 LDU inside the cell's edges (the solid's deep
cells sit 1 LDU inside a face, and a brick's wall stands 0.2 LDU inside the cell's edge), and calls a
cell partial when at least FREE_MIN of them have no solid over them.
"""
from . import ldraw, solid as solid_mod

FREE_MIN = 4                # of 64 columns: fewer free columns than this is a full cell
_STEPS = tuple(3.0 + 2.0 * i for i in range(8))
_partial = {}
_ROT = {0: (1, 0, 0, 0, 1, 0, 0, 0, 1), 1: (0, 0, 1, 0, 1, 0, -1, 0, 0),
        2: (-1, 0, 0, 0, 1, 0, 0, 0, -1), 3: (0, 0, -1, 0, 1, 0, 1, 0, 0)}


def _deep_at(s, p):
    o, pitch, n = s.origin, s.pitch, s.n
    i = int((p[0] - o[0] - solid_mod.JIT[0]) / pitch)
    j = int((p[1] - o[1] - solid_mod.JIT[1]) / pitch)
    k = int((p[2] - o[2] - solid_mod.JIT[2]) / pitch)
    if i < 0 or j < 0 or k < 0 or i >= n[0] or j >= n[1] or k >= n[2]:
        return False
    return bool(s.deep[i + j * n[0] + k * n[0] * n[1]])


def coverage(part, rot):
    """{(i, j, k): free columns of 64} for every claimed cell of the part at turn `rot` (lattice frame)."""
    canon = ldraw.canonical(part)
    from . import lattice
    rec, rr = lattice._record(canon, rot)
    s = solid_mod.solid(canon)
    m = _ROT[rot]
    ybot = rr.get("ybot", rec["ybot"])
    top = s.lo[1]
    out = {}
    for (i, j, k) in rr["claim"]:
        free = 0
        y_hi = ybot - 8 * k - 1.0          # the cell's bottom, 1 LDU up (the deep cells' own margin)
        for dx in _STEPS:
            for dz in _STEPS:
                xr, zr = rr["minx"] + 20 * i + dx, rr["minz"] + 20 * j + dz
                # back from the turned frame to the part's own: R^T applied to (xr, ., zr)
                xp, zp = m[0] * xr + m[6] * zr, m[2] * xr + m[8] * zr
                y = top
                hit = False
                while y <= y_hi:
                    if _deep_at(s, (xp, y, zp)):
                        hit = True
                        break
                    y += 1.0
                if not hit:
                    free += 1
        out[(i, j, k)] = free
    return out


def partial(part, rot):
    """The claimed cells (lattice frame of the part, (i, j, k)) the part fills only in part."""
    key = (ldraw.canonical(part), rot)
    got = _partial.get(key)
    if got is None:
        try:
            got = frozenset(c for c, f in coverage(part, rot).items() if f >= FREE_MIN)
        except (ValueError, OSError, KeyError):
            got = frozenset()
        _partial[key] = got
    return got


def _partial_world(p):
    return {(p.x + i, p.z + j, p.y + k) for (i, j, k) in partial(p.part, p.rot)}


def may_share(p, q, cells):
    """(bool, why): may lattice parts p and q both claim `cells`? Each cell must be partial for at least one
    of them, and their true solids must not overlap."""
    pp, pq = _partial_world(p), _partial_world(q)
    full = [c for c in cells if c not in pp and c not in pq]
    if full:
        return False, f"{len(full)} cell(s) both parts fill whole, e.g. {sorted(full)[:3]}"
    vol = solid_mod.overlap(p.part, tuple(p.ldu), _ROT[p.rot], q.part, tuple(q.ldu), _ROT[q.rot])
    if vol >= solid_mod.HIT_VOLUME:
        return False, f"they share {len(cells)} part-filled cell(s) and their true shapes overlap ({vol:.0f} LDU^3)"
    return True, ""
