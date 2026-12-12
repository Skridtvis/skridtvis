# SPDX-License-Identifier: Apache-2.0
"""a part's mass and centre of mass, read from its true LDraw triangles.

The volume is measured by shooting parallel rays through the part along one axis, one ray per column of a
grid of `pitch` LDU, and adding the lengths each ray spends inside the mesh (between its 1st and 2nd crossing,
3rd and 4th, and so on). A hollow part is hollow in the mesh (the inside of a brick is open below, its tubes are
tubes), so it is measured hollow. Each of the three axes gives its own reading; a ray with an odd number of
crossings (an open or doubled face) is dropped from that axis; the axes that dropped fewest are trusted, and of
those the middle volume is kept, so one axis spoiled by a bad face does not decide. The centre of mass comes from the same intervals.

What this knows and what it does not: one density for every part (ABS, `DENSITY`), so a rubber tyre, a
transparent part (polycarbonate, about 1.2) and a metal axle are all weighed as ABS; the stud logo and other detail
LDraw does not draw are not weighed; a printed or stickered part weighs as its plain mould. Checked against the
weights people publish for common parts.

Results are kept in memory and on disk (one small JSON file per part, in a folder keyed by `ldraw.code_key`, its
name carrying a hash of the library files the part is drawn from), beside the LDraw library's other caches. A file is
read only when its seal proves it was written by this user for this code, this part and those files (the seal of
`solid.seal`); any other file is measured again instead. Files are written whole or not at all.
"""
import json
import math
import os
import re

from . import ldraw

DENSITY = 1.05                  # g/cm^3, ABS (published 1.03 to 1.07)
LDU_MM = 0.4
CM3_PER_LDU3 = (LDU_MM / 10.0) ** 3
MAX_COLUMNS = 40_000            # a bigger face is shot at a wider pitch
JIT = (0.0137, 0.0071, 0.0113)

CACHE_DIR = os.path.join(os.environ.get("SKRIDTVIS_MASS_CACHE",
                                        os.path.join(os.path.dirname(ldraw.LIB), "skridtvis-mass-cache")),
                         ldraw.code_key("mass", "mesh", "ldraw"))
_mem = {}


def _axis(tris, k, lo, hi, pitch):
    """(volume LDU^3, first moments (3), rays kept, rays dropped) along axis k."""
    u, v = [(1, 2), (0, 2), (0, 1)][k]
    p = pitch
    while True:
        nu = int(math.ceil((hi[u] - lo[u]) / p)) + 1
        nv = int(math.ceil((hi[v] - lo[v]) / p)) + 1
        if nu * nv <= MAX_COLUMNS:
            break
        p *= 1.5
    ou, ov = lo[u] + JIT[u] - 0.5 * p, lo[v] + JIT[v] - 0.5 * p
    cols = {}
    for a, b, c in tris:
        au, av, bu, bv, cu, cv = a[u], a[v], b[u], b[v], c[u], c[v]
        det = (bu - au) * (cv - av) - (cu - au) * (bv - av)
        if abs(det) < 1e-12:
            continue
        i0 = max(0, int(math.ceil((min(au, bu, cu) - ou) / p - 0.5)))
        i1 = min(nu - 1, int(math.floor((max(au, bu, cu) - ou) / p - 0.5)))
        if i1 < i0:
            continue
        j0 = max(0, int(math.ceil((min(av, bv, cv) - ov) / p - 0.5)))
        j1 = min(nv - 1, int(math.floor((max(av, bv, cv) - ov) / p - 0.5)))
        if j1 < j0:
            continue
        ak, bk, ck = a[k], b[k], c[k]
        inv = 1.0 / det
        for i in range(i0, i1 + 1):
            pu = ou + (i + 0.5) * p
            for j in range(j0, j1 + 1):
                pv = ov + (j + 0.5) * p
                w1 = ((pu - au) * (cv - av) - (cu - au) * (pv - av)) * inv
                if w1 < 0.0 or w1 > 1.0:
                    continue
                w2 = ((bu - au) * (pv - av) - (pu - au) * (bv - av)) * inv
                if w2 < 0.0 or w1 + w2 > 1.0:
                    continue
                cols.setdefault((i, j), []).append(ak + w1 * (bk - ak) + w2 * (ck - ak))
    area = p * p
    vol = 0.0
    m = [0.0, 0.0, 0.0]
    kept = dropped = 0
    for (i, j), ws in cols.items():
        ws.sort()
        ded = []
        for w in ws:            # a ray through an edge two triangles share crosses once, not twice
            if ded and w - ded[-1] < 1e-4:
                continue
            ded.append(w)
        if len(ded) % 2:
            dropped += 1
            continue
        kept += 1
        pu = ou + (i + 0.5) * p
        pv = ov + (j + 0.5) * p
        for q in range(0, len(ded), 2):
            s, e = ded[q], ded[q + 1]
            L = (e - s) * area
            vol += L
            m[k] += (e * e - s * s) * 0.5 * area
            m[u] += L * pu
            m[v] += L * pv
    return vol, m, kept, dropped


def _measure(part, pitch=1.0):
    from . import mesh
    tris = mesh.part_triangles(None, ldraw.canonical(part))
    if not tris:
        raise ValueError(f"no triangles for {part}")
    lo = [min(t[q][k] for t in tris for q in range(3)) for k in range(3)]
    hi = [max(t[q][k] for t in tris for q in range(3)) for k in range(3)]
    reads = [_axis(tris, k, lo, hi, pitch) for k in range(3)]
    # the axes that dropped the fewest rays (an odd count: a face open or doubled along that ray) are trusted
    # first; of those, the middle volume (of two, the first)
    least = min(r[3] for r in reads)
    trust = sorted((k for k in range(3) if reads[k][3] == least), key=lambda k: reads[k][0])
    vol, m, _kept, _dropped = reads[trust[(len(trust) - 1) // 2]]
    if vol <= 0.0:
        cen = [(lo[k] + hi[k]) / 2.0 for k in range(3)]
    else:
        cen = [m[k] / vol for k in range(3)]
    return {"v": 1, "ldu3": vol, "grams": vol * CM3_PER_LDU3 * DENSITY, "centre": cen,
            "axes_ldu3": [r[0] for r in reads], "dropped": [r[3] for r in reads], "lo": lo, "hi": hi}


VERSION = 2


def _path(canon):
    from . import solid
    return os.path.join(CACHE_DIR, re.sub(r"[^A-Za-z0-9_.-]", "_", canon) + f".{solid.inputs_digest(canon)[:24]}"
                        f".{VERSION}.json")


def _seal_fields(canon, rec):
    from . import solid
    return ("mass", VERSION, os.path.basename(CACHE_DIR), canon, solid.inputs_digest(canon),
            json.dumps(rec, sort_keys=True))


def _read(path, canon):
    """The cached record at `path` when it proves itself (its seal), else None."""
    from . import solid
    with open(path, encoding="utf-8") as f:
        doc = json.load(f)
    if not isinstance(doc, dict) or doc.get("v") != VERSION or doc.get("part") != canon:
        return None
    rec = doc.get("rec")
    if not isinstance(rec, dict) or not solid.sealed(doc.get("seal"), *_seal_fields(canon, rec)):
        return None
    return rec


def _write(path, canon, rec):
    """Write the record to `path`, sealed; nothing is written when there is no secret to seal it with."""
    from . import solid
    mark = solid.seal(*_seal_fields(canon, rec))
    if mark is None:
        return
    doc = {"v": VERSION, "part": canon, "rec": rec, "seal": mark}
    solid.write_whole(path, json.dumps(doc, sort_keys=True).encode("utf-8"))


def props(part):
    """{"grams", "centre" (part frame, LDU), "ldu3", "axes_ldu3", "dropped"} for a library part."""
    canon = ldraw.canonical(part)
    got = _mem.get(canon)
    if got is not None:
        return got
    path = None
    try:
        path = _path(canon)
        got = _read(path, canon)
    except (OSError, ValueError, KeyError, TypeError):
        got = None
    if got is None:
        got = _measure(canon)
        if path is not None:
            try:
                _write(path, canon, got)
            except OSError:
                pass
    _mem[canon] = got
    return got


def grams(part):
    return props(part)["grams"]
