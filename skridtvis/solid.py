# SPDX-License-Identifier: Apache-2.0
"""the solid-overlap kernel. Geometry is the judge.

Two parts at any world poses overlap when solid of one lies inside solid of the other. "Solid" is
read from the part's true LDraw triangles, by a point-in-solid test (six half-ray
parity votes, four needed, so an open or overlapping mesh still reads sensibly), but computed once
per part on a voxel grid instead of once per query point:

- per axis, every column of the grid is shot by one ray; its sorted crossings give, for every cell
  centre on it, the parity of the crossings below and above (two of the six votes);
- the three axes' votes are added cell by cell with big-integer arithmetic (no numpy, the engine is
  stdlib only), and a cell is inside when it has at least four votes;
- a cell is *deep* when it and its six neighbours one cell away are inside (an erosion by one cell,
  done with shifts of the same big integer).

A query between parts A and B takes A's deep cells on every second grid line (the samples), puts
each into B's frame and asks whether the nearest cell centre of B is deep; and the same the other
way round. A hit therefore means a point at least about one LDU inside A lies at least about one
LDU inside B: a real interpenetration deeper than about 1.1 to 2 LDU. Faces in contact read
nothing, at any angle (worked out in the notes of `overlap`). The volume reported is the larger of
the two directions' hit counts times the sample cell volume.

Grids are cached in memory and on disk (`SKRIDTVIS_SOLID_CACHE`, default beside the LDraw library's
other caches), so a warm pair costs only the sample loop. A cache file is trusted only when it proves itself
(`seal`): its name carries a hash of every library file the part's shape is drawn from (`inputs_digest`), its folder
the hash of the code that made it (`ldraw.code_key`), and its header a seal over all of that and its own cells, made
with a secret only this user can read. A file planted by anyone else, or left by another library or engine, is not
read; it is built again instead. Files are written whole or not at all (a temporary file of an unpredictable name in
the same folder, then renamed over).
"""
import hashlib
import hmac
import json
import math
import os
import re
import tempfile
import zlib

from . import ldraw

VERSION = "3"
JIT = (0.0137, 0.0071, 0.0113)          # off the LDraw grid, so a ray never runs along an edge
MAX_CELLS = 64_000_000                  # a bigger part is gridded at 2 LDU (or 4) instead of 1, and a wall under
                                        # about 3 cells thick then has no deep cell and reads no overlap; at 6,000,000
                                        # a 1 x 1 brick through panel 15626's wall read 0 (320 LDU^3 at 1 LDU). Every
                                        # part of the 2026-10 library the sample models use fits at 1 LDU (the largest,
                                        # boat hull 20033, 56 million cells: about 3 s and 0.6 GB once, then cached)
PAD = 2                                 # empty cells around the part's box
HIT_VOLUME = 16.0                       # LDU^3: two samples or more is solid in solid (see notes)

SOLID_PRODUCERS = ("solid", "mesh", "ldraw")
# one folder per producing engine (ldraw.code_key), so another engine's grids are never read
CACHE_DIR = os.path.join(os.environ.get("SKRIDTVIS_SOLID_CACHE",
                                        os.path.join(os.path.dirname(ldraw.LIB), "skridtvis-solid-cache")),
                         ldraw.code_key(*SOLID_PRODUCERS))

_solids = {}
_INSIDE = bytes(1 if v >= 4 else 0 for v in range(256))
_ONE = re.compile(b"\x01")


class Solid:
    """A part's voxel solid in its own frame. `deep` is one byte per cell, x fastest, then y, then z;
    `pitch` LDU per cell; cell (i, j, k) has its centre at `origin + (i + .5, j + .5, k + .5) * pitch
    + JIT`. `lo`, `hi` the triangle box. `samples` {block: [(x, y, z)]} of local points (deep cells
    on every second grid line), blocked by 8 cells for the window a query reads."""
    __slots__ = ("part", "pitch", "origin", "n", "deep", "lo", "hi", "samples", "count", "block")



def _tris(part):
    from . import mesh
    return mesh.part_triangles(None, ldraw.canonical(part))


def _votes_axis(tris, k, origin, n, p, strides):
    """One axis's two votes per cell, as a bytearray (0, 1 or 2 per cell)."""
    u, v = [(1, 2), (0, 2), (0, 1)][k]
    out = bytearray(n[0] * n[1] * n[2])
    cols = {}
    ou, ov, ok = origin[u] + JIT[u], origin[v] + JIT[v], origin[k] + JIT[k]
    for a, b, c in tris:
        au, av, bu, bv, cu, cv = a[u], a[v], b[u], b[v], c[u], c[v]
        det = (bu - au) * (cv - av) - (cu - au) * (bv - av)
        if abs(det) < 1e-12:
            continue
        i0 = max(0, int(math.ceil((min(au, bu, cu) - ou) / p - 0.5)))
        i1 = min(n[u] - 1, int(math.floor((max(au, bu, cu) - ou) / p - 0.5)))
        if i1 < i0:
            continue
        j0 = max(0, int(math.ceil((min(av, bv, cv) - ov) / p - 0.5)))
        j1 = min(n[v] - 1, int(math.floor((max(av, bv, cv) - ov) / p - 0.5)))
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
                w = ak + w1 * (bk - ak) + w2 * (ck - ak)
                key = (i, j)
                lst = cols.get(key)
                if lst is None:
                    cols[key] = [w]
                else:
                    lst.append(w)
    su, sv, sk = strides[u], strides[v], strides[k]
    nk = n[k]
    for (i, j), ws in cols.items():
        ws.sort()
        total = len(ws)
        base = i * su + j * sv
        # cells with centre t: below = number of ws < t
        prev = 0
        for m in range(total + 1):
            # interval of cell indices whose centres lie between ws[m-1] and ws[m]
            hi_w = ws[m] if m < total else None
            if hi_w is None:
                t1 = nk
            else:
                t1 = int(math.ceil((hi_w - ok) / p - 0.5))
                t1 = min(max(t1, 0), nk)
            t0 = prev
            if t1 > t0:
                vote = (m & 1) + ((total - m) & 1)
                if vote:
                    s = base + t0 * sk
                    out[s:base + (t1 - 1) * sk + 1:sk] = bytes((vote,)) * (t1 - t0)
            prev = max(prev, t1)
    return out


def _build(part, pitch=1.0):
    tris = _tris(part)
    if not tris:
        raise ValueError(f"no triangles for {part}")
    lo = [min(t[q][k] for t in tris for q in range(3)) for k in range(3)]
    hi = [max(t[q][k] for t in tris for q in range(3)) for k in range(3)]
    p = pitch
    while True:
        n = [int(math.ceil((hi[k] - lo[k]) / p)) + 2 * PAD for k in range(3)]
        if n[0] * n[1] * n[2] <= MAX_CELLS or p >= 4:
            break
        p *= 2
    origin = [lo[k] - PAD * p for k in range(3)]
    strides = (1, n[0], n[0] * n[1])
    total = n[0] * n[1] * n[2]
    acc = 0
    for k in range(3):
        acc += int.from_bytes(_votes_axis(tris, k, origin, n, p, strides), "little")
    votes = acc.to_bytes(total, "little")
    inside = int.from_bytes(votes.translate(_INSIDE), "little")
    mask = (1 << (8 * total)) - 1
    deep = inside
    for s in strides:
        deep &= (inside >> (8 * s)) & (inside << (8 * s))
    deep &= mask
    s = Solid()
    s.part, s.pitch, s.origin, s.n = ldraw.canonical(part), p, tuple(origin), tuple(n)
    s.deep = deep.to_bytes(total, "little")
    s.lo, s.hi = tuple(lo), tuple(hi)
    _sample(s)
    return s


def _sample(s):
    nx, ny, _nz = s.n
    sy, sz = nx, nx * ny
    p = s.pitch
    step = 2 if p <= 1.0 else 1
    blocks = {}
    count = 0
    ox, oy, oz = (s.origin[k] + JIT[k] + 0.5 * p for k in range(3))
    for m in _ONE.finditer(s.deep):
        idx = m.start()
        k, r = divmod(idx, sz)
        j, i = divmod(r, sy)
        if i % step or j % step or k % step:
            continue
        key = (i >> 3, j >> 3, k >> 3)
        pt = (ox + i * p, oy + j * p, oz + k * p)
        b = blocks.get(key)
        if b is None:
            blocks[key] = [pt]
        else:
            b.append(pt)
        count += 1
    s.samples = blocks
    s.count = count
    s.block = 8 * p
    return s


# ------------------------------------------------------------------------------------ trusted caches

def _user_cache_root():
    """The user's own cache folder for skridtvis: skridtvis under $XDG_CACHE_HOME, or else ~/.cache/skridtvis."""
    base = os.environ.get("XDG_CACHE_HOME") or os.path.join(os.path.expanduser("~"), ".cache")
    return os.path.join(base, "skridtvis")


_SECRET = []


def cache_secret():
    """This user's secret for sealing cache files (32 random bytes in `cache-seal.key` in the user's own cache folder,
    made on first use, readable by the user only), or None when it cannot be had safely: the file is not the user's
    own, others may read or write it, or the folder cannot be written. Without it no cache file is read or written:
    everything is built in memory instead, which is slower and never wrong."""
    if _SECRET:
        return _SECRET[0]
    key = None
    nofollow = getattr(os, "O_NOFOLLOW", 0)
    try:
        root = _user_cache_root()
        os.makedirs(root, mode=0o700, exist_ok=True)
        path = os.path.join(root, "cache-seal.key")
        try:
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | nofollow, 0o600)
            with os.fdopen(fd, "wb") as f:
                f.write(os.urandom(32))
        except FileExistsError:
            pass
        fd = os.open(path, os.O_RDONLY | nofollow)
        with os.fdopen(fd, "rb") as f:
            st = os.fstat(f.fileno())
            data = f.read()
        own = not hasattr(os, "getuid") or (st.st_uid == os.getuid() and not st.st_mode & 0o077)
        if own and len(data) == 32:
            key = data
    except OSError:
        key = None
    _SECRET.append(key)
    return key


def seal(*fields):
    """The seal (hex) over `fields` (bytes or str) with this user's secret; None when there is no secret."""
    key = cache_secret()
    if key is None:
        return None
    mac = hmac.new(key, digestmod=hashlib.sha256)
    for x in fields:
        b = x if isinstance(x, bytes) else str(x).encode("utf-8")
        mac.update(str(len(b)).encode("ascii") + b":" + b)
    return mac.hexdigest()


def sealed(want, *fields):
    """True when `want` is the seal over `fields` (compared in constant time)."""
    got = seal(*fields)
    return got is not None and isinstance(want, str) and hmac.compare_digest(got, want)


_INPUTS = {}


def inputs_digest(canon):
    """A hash (hex) of every library file the part's shape is drawn from: each reference as written, the file it
    resolves to (its path in the library, or that it is missing) and that file's lines, in the order the walk meets
    them, the walk `mesh.walk_triangles` makes. A changed, added or lost file changes it."""
    got = _INPUTS.get(canon)
    if got is not None:
        return got
    h = hashlib.sha256()
    seen = set()

    def walk(name, depth):
        key = name.replace("\\", "/").lower()
        h.update(b"ref\0" + key.encode("utf-8") + b"\0")
        if depth > ldraw.MAX_NEST or key in seen:
            return
        seen.add(key)
        path = ldraw._find(key)
        if not path:
            h.update(b"missing\0")
            return
        h.update(os.path.relpath(path, ldraw.LIB).replace(os.sep, "/").encode("utf-8") + b"\0")
        lines = ldraw._lines(path)
        for ln in lines:
            h.update(ln.encode("utf-8", "replace") + b"\n")
        for ln in lines:
            t = ln.split()
            if len(t) >= 15 and t[0] == "1":
                walk(" ".join(t[14:]), depth + 1)
    walk(canon if canon.lower().endswith((".dat", ".ldr")) else canon + ".dat", 0)
    got = _INPUTS[canon] = h.hexdigest()
    return got


def write_whole(path, data):
    """Write `data` (bytes) to `path` whole or not at all: into a temporary file of an unpredictable name in the same
    folder (made for this user only, never following a link), then renamed over `path`. The folder is made for this
    user only when it is missing."""
    folder = os.path.dirname(path)
    os.makedirs(folder, mode=0o700, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=folder, prefix=".tmp-", suffix=".part")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise


def _cache_path(canon):
    safe = re.sub(r"[^A-Za-z0-9_.-]", "_", canon)
    return os.path.join(CACHE_DIR, f"{safe}.{inputs_digest(canon)[:24]}.{VERSION}.solid")


_MAGIC = b"solid-grid\n"


def _seal_fields(canon, rec, body):
    return ("solid", VERSION, os.path.basename(CACHE_DIR), canon, inputs_digest(canon),
            json.dumps(rec, sort_keys=True), body)


def _read_cache(path, canon):
    """The cached Solid at `path`, or None. The file is a header line of JSON (numbers only) and the zlib-compressed
    cells; nothing in it is executed, and a file that does not prove itself (no seal, or a seal that does not match
    this user's secret, this code, this part, the library files it is drawn from and its own cells) or does not add
    up (wrong size, wrong fields) is not used."""
    with open(path, "rb") as f:
        data = f.read()
    if not data.startswith(_MAGIC):
        return None
    head, _nl, body = data[len(_MAGIC):].partition(b"\n")
    rec = json.loads(head.decode("ascii"))
    if not isinstance(rec, dict) or rec.get("v") != VERSION or rec.get("part") != canon:
        return None
    if not sealed(rec.pop("seal", None), *_seal_fields(canon, rec, body)):
        return None
    n = tuple(int(x) for x in rec["n"])
    deep = zlib.decompress(body)
    if len(n) != 3 or len(deep) != n[0] * n[1] * n[2]:
        return None
    s = Solid()
    s.part, s.pitch, s.origin, s.n = canon, float(rec["pitch"]), tuple(float(x) for x in rec["origin"]), n
    s.deep = deep
    s.lo, s.hi = tuple(float(x) for x in rec["lo"]), tuple(float(x) for x in rec["hi"])
    return s


def _write_cache(path, s):
    """Write the Solid to `path`, sealed; nothing is written when there is no secret to seal it with."""
    rec = {"v": VERSION, "part": s.part, "pitch": s.pitch, "origin": list(s.origin), "n": list(s.n),
           "lo": list(s.lo), "hi": list(s.hi)}
    body = zlib.compress(s.deep, 1)
    mark = seal(*_seal_fields(s.part, rec, body))
    if mark is None:
        return
    rec["seal"] = mark
    write_whole(path, _MAGIC + json.dumps(rec, sort_keys=True).encode("ascii") + b"\n" + body)


def solid(part):
    """The part's Solid, from memory, the disk cache, or built (and cached)."""
    canon = ldraw.canonical(part)
    got = _solids.get(canon)
    if got is not None:
        return got
    s = None
    path = None
    try:
        path = _cache_path(canon)
        if os.path.exists(path):
            s = _read_cache(path, canon)
            if s is not None:
                _sample(s)
    except (OSError, KeyError, TypeError, zlib.error, ValueError, UnicodeDecodeError):
        s = None
    if s is None:
        s = _build(canon)
        if path is not None:
            try:
                _write_cache(path, s)
            except OSError:
                pass
    _clear_holes(s)
    _solids[canon] = s
    return s


# an axle hole or pin hole is cleared where a seated axle or pin stands, by the connection data. A gear's teeth
# and hub drawn as overlapping closed meshes (3647, 4019) flip the parity votes at the hole's centre, so the grid read
# its middle 8 LDU as solid and a seated axle crossed it (32 LDU^3, both gears). The hole's core is empty in every
# part: inside 2.5 LDU of an axle hole's axis (the cross's arms are 2.25 LDU half wide, its corners start 3.2 out) and
# inside a round hole's radius (an axle's arms reach 6 LDU in a pin hole of radius 6, and a part's own deep cells
# start about 1 LDU behind its wall), along the hole's own length. An axle hole's four arms are cleared too (2 LDU
# either side of the arm's line, out to 5.5 LDU; the arms of an axle reach 5.6 to 6 and the meshes of 3647 and 4019
# draw their hole's arms a little short, which the fine grid read at the arms' tips).
HOLE_CORE = {"axlehole": 2.5}
CLEAR_HOLES = True       # off only to measure what the clearing changes (probe sweeps)
ARM_HALF, ARM_OUT = 2.0, 5.5


def _hole_cores(canon):
    from . import conn, joint
    out = []
    try:
        rows = joint.rows(canon)
    except Exception:       # no connection data: nothing to clear
        return out
    for r in rows:
        c = r.c
        if c.kind != "cyl" or c.gender != "F" or r.role not in ("axlehole", "pinhole"):
            continue
        secs = [x for x in c.secs if len(x) > 2]
        if not secs:
            continue
        iv = conn._secs_intervals(secs, c.center)
        lo, hi = min(x[2] for x in iv), max(x[3] for x in iv)
        rad = HOLE_CORE.get(r.role) or min(x[1] for x in iv)
        if rad <= 0.5:
            continue
        arms = None
        if r.role == "axlehole":
            arms = ((c.R[0], c.R[3], c.R[6]), (c.R[2], c.R[5], c.R[8]))     # the hole's own x and z: its arms
        ax = tuple(conn._axis(c.R))
        lo, hi = _bore_run(canon, tuple(c.pos), ax, lo, hi, max(rad, ARM_OUT if arms else rad))
        out.append((tuple(c.pos), ax, lo, hi, rad, arms))
    return out


# a hole's line runs on through empty space past the hole's ends (a rim's hub, 15038, is open past its axle hole
# and its round bore), and the parity votes there can read voxels on the line as solid where no face is near (15038:
# 32 LDU^3 on its axis 4 to 8 LDU past each end of its hub, with no vertex nearer than 56 LDU). The core is run on past
# each end, a LDU at a time up to BORE_RUN, while no face of the part crosses the line and no vertex stands within the
# core's reach of it: space no face bounds is not solid.
BORE_RUN = 24.0


def _bore_run(canon, c, a, lo, hi, reach):
    try:
        tris = _tris(canon)
    except (ValueError, OSError):
        return lo, hi
    cross, near = [], []
    r2 = (reach + 2.0) ** 2
    for tri in tris:
        for v in tri:
            d = (v[0] - c[0], v[1] - c[1], v[2] - c[2])
            t = d[0] * a[0] + d[1] * a[1] + d[2] * a[2]
            if (lo - BORE_RUN - 1 <= t <= lo) or (hi <= t <= hi + BORE_RUN + 1):
                if d[0] * d[0] + d[1] * d[1] + d[2] * d[2] - t * t <= r2:
                    near.append(t)
        # the line c + t a against the triangle (Moller-Trumbore)
        p0, p1, p2 = tri
        e1 = (p1[0] - p0[0], p1[1] - p0[1], p1[2] - p0[2])
        e2 = (p2[0] - p0[0], p2[1] - p0[1], p2[2] - p0[2])
        h = (a[1] * e2[2] - a[2] * e2[1], a[2] * e2[0] - a[0] * e2[2], a[0] * e2[1] - a[1] * e2[0])
        det = e1[0] * h[0] + e1[1] * h[1] + e1[2] * h[2]
        if abs(det) < 1e-9:
            continue
        f = 1.0 / det
        sv = (c[0] - p0[0], c[1] - p0[1], c[2] - p0[2])
        u = f * (sv[0] * h[0] + sv[1] * h[1] + sv[2] * h[2])
        if u < -1e-6 or u > 1 + 1e-6:
            continue
        q = (sv[1] * e1[2] - sv[2] * e1[1], sv[2] * e1[0] - sv[0] * e1[2], sv[0] * e1[1] - sv[1] * e1[0])
        v_ = f * (a[0] * q[0] + a[1] * q[1] + a[2] * q[2])
        if v_ < -1e-6 or u + v_ > 1 + 1e-6:
            continue
        cross.append(f * (e2[0] * q[0] + e2[1] * q[1] + e2[2] * q[2]))
    stops_hi = [t for t in cross + near if t > hi + 0.5]
    stops_lo = [t for t in cross + near if t < lo - 0.5]
    new_hi = min(min(stops_hi, default=hi + BORE_RUN) - 1.0, hi + BORE_RUN)
    new_lo = max(max(stops_lo, default=lo - BORE_RUN) + 1.0, lo - BORE_RUN)
    return min(lo, new_lo), max(hi, new_hi)


def _clear_holes(s):
    cores = _hole_cores(s.part) if CLEAR_HOLES else []
    if not cores:
        return s
    nx, ny, nz = s.n
    p = s.pitch
    o = tuple(s.origin[k] + JIT[k] + 0.5 * p for k in range(3))
    deep = None
    for (c, a, lo, hi, rad, arms) in cores:
        reach = ARM_OUT if arms else rad
        ends = [tuple(c[k] + t * a[k] for k in range(3)) for t in (lo, hi)]
        blo = [min(e[k] for e in ends) - reach - p for k in range(3)]
        bhi = [max(e[k] for e in ends) + reach + p for k in range(3)]
        rng = [range(max(0, int((blo[k] - o[k]) / p)), min(s.n[k], int((bhi[k] - o[k]) / p) + 2)) for k in range(3)]
        for k_ in rng[2]:
            z = o[2] + k_ * p
            for j in rng[1]:
                y = o[1] + j * p
                base = nx * j + nx * ny * k_
                for i in rng[0]:
                    x = o[0] + i * p
                    d = (x - c[0], y - c[1], z - c[2])
                    t = d[0] * a[0] + d[1] * a[1] + d[2] * a[2]
                    if t < lo or t > hi:
                        continue
                    q = d[0] * d[0] + d[1] * d[1] + d[2] * d[2] - t * t
                    hit = q <= rad * rad
                    if not hit and arms and q <= ARM_OUT * ARM_OUT:
                        u = d[0] * arms[0][0] + d[1] * arms[0][1] + d[2] * arms[0][2]
                        w = d[0] * arms[1][0] + d[1] * arms[1][1] + d[2] * arms[1][2]
                        hit = abs(u) <= ARM_HALF or abs(w) <= ARM_HALF
                    if hit and s.deep[base + i]:
                        if deep is None:
                            deep = bytearray(s.deep)
                        deep[base + i] = 0
    if deep is not None:
        s.deep = bytes(deep)
        _sample(s)
    return s


# ------------------------------------------------------------------------------------ pose maths

def _app(m, v):
    return (m[0] * v[0] + m[1] * v[1] + m[2] * v[2], m[3] * v[0] + m[4] * v[1] + m[5] * v[2],
            m[6] * v[0] + m[7] * v[1] + m[8] * v[2])


def _tr(m):
    return (m[0], m[3], m[6], m[1], m[4], m[7], m[2], m[5], m[8])


def _mul(a, b):
    return tuple(sum(a[3 * i + k] * b[3 * k + j] for k in range(3)) for i in range(3) for j in range(3))


def _det(m):
    return (m[0] * (m[4] * m[8] - m[5] * m[7]) - m[1] * (m[3] * m[8] - m[5] * m[6])
            + m[2] * (m[3] * m[7] - m[4] * m[6]))


def _orthonormal(m, tol=1e-6):
    p = _mul(m, _tr(m))
    return all(abs(p[k] - (1.0 if k in (0, 4, 8) else 0.0)) <= tol for k in range(9))


def _inv(m):
    """The inverse of a placement matrix: its transpose for a rotation or a mirror (the common case, read exactly as
    before), else the true inverse, so a scaled or sheared placement (legal LDraw) maps world points into the part's
    frame correctly. A singular matrix never reaches here (`verdict` refuses it)."""
    if _orthonormal(m):
        return _tr(m)
    d = _det(m)
    c = (m[4] * m[8] - m[5] * m[7], m[2] * m[7] - m[1] * m[8], m[1] * m[5] - m[2] * m[4],
         m[5] * m[6] - m[3] * m[8], m[0] * m[8] - m[2] * m[6], m[2] * m[3] - m[0] * m[5],
         m[3] * m[7] - m[4] * m[6], m[1] * m[6] - m[0] * m[7], m[0] * m[4] - m[1] * m[3])
    return tuple(x / d for x in c)


def is_rotation(m, tol=0.01):
    """True for a rotation or a mirror, a matrix written to a few decimals included (M times its transpose within
    `tol` of the identity); False for a scaled or sheared placement."""
    return _orthonormal(m, tol)


def _scale(m):
    """The volume factor of a placement: 1 for a rotation or a mirror, and for one written with rounded numbers
    (|det| within 1 percent of 1: a matrix written to three or four decimals is a rotation, not a scaling), else
    |det| for a scaled one."""
    d = abs(_det(m))
    return 1.0 if abs(d - 1.0) <= 0.01 else d


def world_box(part, pos, R):
    """(lo, hi) world box of the part's triangles at a pose (any rotation)."""
    s = solid(part)
    return box_of(s.lo, s.hi, pos, R)


def box_of(lo, hi, pos, R):
    pts = [_app(R, (x, y, z)) for x in (lo[0], hi[0]) for y in (lo[1], hi[1]) for z in (lo[2], hi[2])]
    return (tuple(min(q[k] for q in pts) + pos[k] for k in range(3)),
            tuple(max(q[k] for q in pts) + pos[k] for k in range(3)))


def _one_way(sa, Ra, pa, sb, Rb, pb, win, want_points=False, stop=None):
    """Hits of A's samples deep inside B, A at (Ra, pa), B at (Rb, pb), reading only A's sample
    blocks that reach the world window `win` (lo, hi)."""
    RbT = _inv(Rb)
    M = _mul(RbT, Ra)
    d = (pa[0] - pb[0], pa[1] - pb[1], pa[2] - pb[2])
    t = _app(RbT, d)
    # the window in A's frame
    RaT = _inv(Ra)
    wl, wh = box_of(win[0], win[1], _app(RaT, (-pa[0], -pa[1], -pa[2])), RaT)
    bs = sa.block
    o = [sa.origin[k] + JIT[k] for k in range(3)]
    # the window's blocks, clamped to A's own grid: a placement with a large scale or a near-flat one maps the window
    # into A's frame many times over, and the loop below must never run past the blocks A has
    top = [(sa.n[k] - 1) // 8 for k in range(3)]
    b0 = [max(0, _block(wl[k], o[k], bs, top[k])) for k in range(3)]
    b1 = [_block(wh[k], o[k], bs, top[k]) for k in range(3)]
    m0, m1, m2, m3, m4, m5, m6, m7, m8 = M
    t0, t1, t2 = t
    p = sb.pitch
    ox, oy, oz = (sb.origin[k] + JIT[k] for k in range(3))
    nx, ny, nz = sb.n
    sy, sz = nx, nx * ny
    deep = sb.deep
    inv = 1.0 / p
    hits = 0
    pts = [] if want_points else None
    samples = sa.samples
    for bi in range(b0[0], b1[0] + 1):
        for bj in range(b0[1], b1[1] + 1):
            for bk in range(b0[2], b1[2] + 1):
                blk = samples.get((bi, bj, bk))
                if not blk:
                    continue
                for (x, y, z) in blk:
                    lx = m0 * x + m1 * y + m2 * z + t0
                    i = int((lx - ox) * inv)
                    if i < 0 or i >= nx or lx < ox:
                        continue
                    ly = m3 * x + m4 * y + m5 * z + t1
                    j = int((ly - oy) * inv)
                    if j < 0 or j >= ny or ly < oy:
                        continue
                    lz = m6 * x + m7 * y + m8 * z + t2
                    k = int((lz - oz) * inv)
                    if k < 0 or k >= nz or lz < oz:
                        continue
                    if deep[i + j * sy + k * sz]:
                        hits += 1
                        if want_points:
                            pts.append(_add(_app(Ra, (x, y, z)), pa))
                        if stop is not None and hits >= stop:
                            return hits, pts
    return hits, pts


def _block(x, o, bs, top):
    """The block index of coordinate `x` on a grid of blocks `bs` wide from `o`, clamped to -1 .. top + 1 (one past
    either end, so a window wholly outside the grid still reads as empty; a coordinate far outside, or not a number,
    never makes an index further out)."""
    f = (x - o) / bs
    if not f >= 0.0:            # negative, or not a number
        return -1
    return int(math.floor(min(f, top + 1.0)))


def _add(a, b):
    return (a[0] + b[0], a[1] + b[1], a[2] + b[2])


def sample_volume(s):
    p = s.pitch * (2 if s.pitch <= 1.0 else 1)
    return p * p * p


def overlap(part_a, pos_a, R_a, part_b, pos_b, R_b, points=False, stop=None):
    """Solid-in-solid volume (LDU^3) of two parts at world poses, the larger of the two directions;
    with `points`, also the world points of the hits ([], [] when none).

    Why contact reads zero: a sample of A is a cell centre whose six neighbours one cell away are all
    inside A, so it lies at least 1/sqrt(3) LDU (a face at the worst angle) and for an axis-aligned
    face 1 LDU inside A; the cell of B it lands in has the same property in B, and the sample is at
    most sqrt(3)/2 LDU from that cell's centre. Two faces in contact put the sample on A's side and
    the centre on B's side of the shared plane, at least 2/sqrt(3) apart, more than sqrt(3)/2: no hit.
    A hit needs roughly 1.1 LDU of real interpenetration or more."""
    sa, sb = solid(part_a), solid(part_b)
    ba = box_of(sa.lo, sa.hi, pos_a, R_a)
    bb = box_of(sb.lo, sb.hi, pos_b, R_b)
    lo = tuple(max(ba[0][k], bb[0][k]) for k in range(3))
    hi = tuple(min(ba[1][k], bb[1][k]) for k in range(3))
    if any(hi[k] <= lo[k] for k in range(3)):
        return (0.0, []) if points else 0.0
    win = (lo, hi)
    h1, p1 = _one_way(sa, R_a, pos_a, sb, R_b, pos_b, win, points, stop)
    if stop is not None and h1 >= stop and not points:
        return h1 * sample_volume(sa) * _scale(R_a)
    h2, p2 = _one_way(sb, R_b, pos_b, sa, R_a, pos_a, win, points, stop)
    v = max(h1 * sample_volume(sa) * _scale(R_a), h2 * sample_volume(sb) * _scale(R_b))
    if points:
        return v, (p1 or []) + (p2 or [])
    return v


def collides(part_a, pos_a, R_a, part_b, pos_b, R_b, limit=HIT_VOLUME):
    """(bool, volume): is there solid in solid of at least `limit` LDU^3."""
    v = overlap(part_a, pos_a, R_a, part_b, pos_b, R_b)
    return v >= limit, v


def inside_cells(part, pos, R):
    """World points of the part's samples (deep inside its solid), for carving and pictures."""
    s = solid(part)
    out = []
    for blk in s.samples.values():
        for q in blk:
            out.append(_add(_app(R, q), pos))
    return out


# ------------------------------------------------------------------------------------ the fine pass

FINE_PITCH = 0.5
FINE_HIT = 4.0                          # LDU^3 at the fine pitch: four samples (each 1 LDU^3)
GRAZE = 1.0                             # LDU into a stud's side a rim round a ring of studs may touch
_fine = {}


def fine_solid(part):
    """The part's Solid at FINE_PITCH (memory only; built on demand for the pairs that need it)."""
    canon = ldraw.canonical(part)
    got = _fine.get(canon)
    if got is None:
        got = _clear_holes(_build(canon, FINE_PITCH))
        _fine[canon] = got
    return got


def fine_overlap(part_a, pos_a, R_a, part_b, pos_b, R_b, window=None, points=False):
    """Solid in solid at FINE_PITCH: sees interpenetration from about 0.6 to 1 LDU deep, where `overlap`
    needs about 1.1 to 2. `window` (lo, hi) limits the samples read (a joint's neighbourhood)."""
    sa, sb = fine_solid(part_a), fine_solid(part_b)
    ba = box_of(sa.lo, sa.hi, pos_a, R_a)
    bb = box_of(sb.lo, sb.hi, pos_b, R_b)
    lo = [max(ba[0][k], bb[0][k]) for k in range(3)]
    hi = [min(ba[1][k], bb[1][k]) for k in range(3)]
    if window is not None:
        lo = [max(lo[k], window[0][k]) for k in range(3)]
        hi = [min(hi[k], window[1][k]) for k in range(3)]
    if any(hi[k] <= lo[k] for k in range(3)):
        return (0.0, []) if points else 0.0
    win = (tuple(lo), tuple(hi))
    h1, p1 = _one_way(sa, R_a, pos_a, sb, R_b, pos_b, win, points)
    h2, p2 = _one_way(sb, R_b, pos_b, sa, R_a, pos_a, win, points)
    v = max(h1 * sample_volume(sa) * _scale(R_a), h2 * sample_volume(sb) * _scale(R_b))
    return (v, (p1 or []) + (p2 or [])) if points else v


def _studs_world(part, pos, R):
    """[(base point, unit axis out of the part)] of the part's studs at a world pose."""
    from . import joint
    out = []
    try:
        rs = joint.rows(part)
    except Exception:
        return out
    for r in rs:
        if r.role != "stud":
            continue
        base = tuple(pos[k] + _app(R, r.c.pos)[k] for k in range(3))
        out.append((base, _app(R, r.out)))
    return out


def four_studs(part, pos, R, point, tol=1.0):
    """the base points of the four studs of `part` (at a world pose) that grip a "four" joint at `point`: the
    studs 14.14 LDU from it, across their own axis. A tube or round bottom held between them touches them by design
    (a 4 x 4 dish's centre tube is a hair wider than the gap, as a brick's tube is), so the thin-crossing pass leaves
    those four alone the way it leaves a joint's own connectors alone."""
    out = []
    for base, ax in _studs_world(part, pos, R):
        d = tuple(point[k] - base[k] for k in range(3))
        along = sum(d[k] * ax[k] for k in range(3))
        across = math.sqrt(max(0.0, sum(v * v for v in d) - along * along))
        if abs(along) <= 4.5 and abs(across - 10.0 * math.sqrt(2.0)) <= tol:
            out.append(base)
    return out


def stud_crossings(part_a, pos_a, R_a, part_b, pos_b, R_b, skip=(), skip_tol=2.0):
    """the thin crossings: solid in solid at FINE_PITCH inside the studs of either part that are not the
    joint's own (`skip`: world points of the joints between them). A plate's skirt turned over a neighbouring
    stud crosses it by 1 to 2 LDU, under what `overlap` can see; read at the fine pitch, and only in the
    stud's own little box, it shows, while the joint's own connectors (modelled in contact, or a hair into
    each other) are left alone. Returns (volume, [stud base points crossed]).

    a ring grip: a round part's rim round a ring of studs (the 4 x 4 dish 3960 centred on a 4 x 4 round plate,
    its rim 0.6 LDU into the outer eight studs by the meshes) touches every stud of the ring the same shallow way. When
    four or more studs of one part are crossed by the other, all at one distance (within 1 LDU) from the other's own
    up axis and none deeper than GRAZE into the stud's side, the rim grips them and nothing is counted. One stud grazed
    alone (a plate's skirt turned over a neighbour) is still a crossing."""
    sa, sb = solid(part_a), solid(part_b)
    ba = box_of(sa.lo, sa.hi, pos_a, R_a)
    bb = box_of(sb.lo, sb.hi, pos_b, R_b)
    total, where = 0.0, []
    for (studs, other, opos, oR) in ((_studs_world(part_a, pos_a, R_a), bb, pos_b, R_b),
                                     (_studs_world(part_b, pos_b, R_b), ba, pos_a, R_a)):
        hits = []
        for base, ax in studs:
            if any(math.dist(base, q) <= skip_tol for q in skip):
                continue
            tip = tuple(base[k] + 4.0 * ax[k] for k in range(3))
            lo = tuple(min(base[k], tip[k]) - (6.0 if abs(ax[k]) < 0.9 else 0.0) for k in range(3))
            hi = tuple(max(base[k], tip[k]) + (6.0 if abs(ax[k]) < 0.9 else 0.0) for k in range(3))
            if any(hi[k] <= other[0][k] or lo[k] >= other[1][k] for k in range(3)):
                continue
            v, pts = fine_overlap(part_a, pos_a, R_a, part_b, pos_b, R_b, window=(lo, hi), points=True)
            if v >= FINE_HIT:
                shallow = True
                for q in pts:
                    d = tuple(q[k] - base[k] for k in range(3))
                    along = sum(d[k] * ax[k] for k in range(3))
                    rad = math.sqrt(max(0.0, sum(c * c for c in d) - along * along))
                    if rad < 6.0 - GRAZE - 0.15 or along > 4.0:
                        shallow = False
                        break
                hits.append((base, v, shallow))
        if len(hits) >= 4 and all(h[2] for h in hits):
            up = _app(oR, (0.0, -1.0, 0.0))
            rads = []
            for base, _v, _s in hits:
                d = tuple(base[k] - opos[k] for k in range(3))
                along = sum(d[k] * up[k] for k in range(3))
                rads.append(math.sqrt(max(0.0, sum(c * c for c in d) - along * along)))
            if max(rads) - min(rads) <= 2.0:
                continue
        for base, v, _s in hits:
            total += v
            where.append(base)
    return total, where
