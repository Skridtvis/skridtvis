"""no_area.py: a face without area is no surface.

Many collision meshes hold faces whose three corners lie on one line (11211: 16 of 514). Where that line runs along the faces beside it, such a face adds
nothing. But the collision test can call it a hit with a face of another part that lies in the same plane some way off: for two such faces it has no
direction left in which to see the gap. Two 11211 end to end, one a plate higher, were a collision as soon as the pair was tilted (level, their boxes do not
touch and the faces are never compared). Here these faces are left out when a part's mesh is first read. A line that no sound face covers stays (a few
parts, 4262: it runs across a gap in the mesh), so nothing a part could be hit on is lost.
robot.py and kit_read.py import this before they read a part; nothing else has to call it."""
from functools import cached_property
from bricklayer.ldraw.meshes import Mesh
from bricklayer.ldraw.partdata import PartRecord

THIN = 1e-6  # LDU: a face lower than this has no area. Measured: at 1e-9 the false hits are gone already
COVERED = 1e-3  # LDU: so near to a sound face a line lies on it


def _off(q, t):
    """Distance of the point q to each of the triangles t, in LDU; q may also be one point for each triangle."""
    import numpy as np
    n = np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0]); n = n / np.linalg.norm(n, axis=1)[:, None]
    d = ((q - t[:, 0]) * n).sum(1); foot = q - d[:, None] * n; inside = np.ones(len(t), bool); side = np.full(len(t), np.inf)
    for i in range(3):
        a, e = t[:, i], t[:, (i + 1) % 3] - t[:, i]
        inside &= (np.cross(e, foot - a) * n).sum(1) >= 0
        s = np.clip(((q - a) * e).sum(1) / (e * e).sum(1), 0, 1); side = np.minimum(side, np.linalg.norm(a + s[:, None] * e - q, axis=1))
    return np.where(inside, np.abs(d), side)


def _covered(a, b, t):
    """Whether the triangles t cover the whole line from a to b. One triangle covers one unbroken stretch of it: from where the cover
    ends, go on with the triangle that reaches furthest, till the end or till none goes on."""
    import numpy as np
    s, way = 0., b - a
    while len(t):
        on = t[_off(a + way * s, t) <= COVERED]
        if not len(on): return False
        if (_off(b, on) <= COVERED).any(): return True
        lo, hi = np.full(len(on), s), np.ones(len(on))
        for _ in range(40):
            mid = (lo + hi) / 2; ok = _off(a + way * mid[:, None], on) <= COVERED; lo, hi = np.where(ok, mid, lo), np.where(ok, hi, mid)
        if lo.max() <= s + 1e-9: return False
        s = float(lo.max())
    return False


def sound(mesh):
    """The mesh without its faces without area, as far as sound faces cover their lines; the same object when nothing goes."""
    import numpy as np
    if mesh is None or not len(mesh.faces):
        return mesh
    p = mesh.vertices[mesh.faces]; length = np.linalg.norm(p - np.roll(p, 1, 1), axis=2)
    keep = np.linalg.norm(np.cross(p[:, 1] - p[:, 0], p[:, 2] - p[:, 0]), axis=1) / np.maximum(length.max(1), 1e-12) >= THIN
    if keep.all() or not keep.any():
        return mesh
    good = p[keep]; lo, hi = good.min(1) - COVERED, good.max(1) + COVERED
    sides = {frozenset((int(f[i]), int(f[i - 1]))) for f in mesh.faces[keep] for i in range(3)}
    for k in np.where(~keep)[0]:
        i = int(length[k].argmax()); a, b = p[k, i], p[k, i - 1]
        if frozenset((int(mesh.faces[k, i]), int(mesh.faces[k, i - 1]))) in sides:
            continue  # its longest side is a side of a sound face
        keep[k] = not _covered(a, b, good[((lo <= np.maximum(a, b)) & (hi >= np.minimum(a, b))).all(1)])
    return mesh if keep.all() else Mesh(mesh.vertices, mesh.faces[keep])


def _mend():
    old = PartRecord.__dict__["collision_mesh"]
    if getattr(old, "sound", False):
        return
    read = getattr(old, "fget", None) or old.func
    new = cached_property(lambda self: sound(read(self))); new.sound = True
    new.__set_name__(PartRecord, "collision_mesh"); PartRecord.collision_mesh = new


_mend()
