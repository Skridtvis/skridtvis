# SPDX-License-Identifier: Apache-2.0
"""part knowledge read from the open LDraw library.

For each part we resolve its geometry recursively and derive, in lattice units:
the body bounding box (studs excluded), its height in plates, and where its top
studs are. Nothing here is hand-typed per part, so any lattice-aligned part in
the library can be used by the compiler without a table entry.

Units: 1 stud = 20 LDU, 1 plate = 8 LDU. LDraw's -Y is up.
"""
import hashlib
import json
import math
import os
import re
from functools import lru_cache

# The LDraw library is an input the user supplies: SKRIDTVIS_LDRAW names the folder that holds its `parts/` and `p/`.
# When it is unset LIB is a path that cannot exist, so a module that never reads the library still imports, and
# the first read of a part says what to do (`need_library`).
_UNSET_LIB = os.path.join(os.sep, "skridtvis-ldraw-folder-is-not-set")
LIB = os.environ.get("SKRIDTVIS_LDRAW") or _UNSET_LIB
LIBRARY_HELP = ("set the environment variable SKRIDTVIS_LDRAW to the folder of the LDraw parts library, the one that "
                "holds the `parts` and `p` folders (download the complete library from "
                "https://library.ldraw.org/library/updates/complete.zip and unzip it; the folder is `ldraw`)")


def need_library():
    """Raise a clear error when no LDraw library folder is set."""
    if LIB == _UNSET_LIB:
        raise RuntimeError("the LDraw parts library is not set: " + LIBRARY_HELP)


LIBRARY_MARKER = "LDConfig.ldr"      # the colour table every LDraw library carries at its top


def check_library():
    """Raise a clear error unless SKRIDTVIS_LDRAW is set and names an LDraw library: a folder holding the library's
    `parts` and `p` folders and its colour table `LDConfig.ldr` at the top. A wrong folder would otherwise read every
    part as unknown and check nothing."""
    need_library()
    missing = [d for d in ("parts", "p") if not os.path.isdir(os.path.join(LIB, d))]
    if missing:
        raise RuntimeError(f"SKRIDTVIS_LDRAW is {LIB}, which has no {' and no '.join(missing)} folder: " + LIBRARY_HELP)
    if not os.path.isfile(os.path.join(LIB, LIBRARY_MARKER)):
        raise RuntimeError(f"SKRIDTVIS_LDRAW is {LIB}, which has no {LIBRARY_MARKER} at its top, so it is not an LDraw "
                           f"library: " + LIBRARY_HELP)


def _stem(part):
    """A part name without its `.dat` extension, in any case (LDraw names are case-insensitive)."""
    return part[:-4] if part[-4:].lower() == ".dat" else part


def _dat(part):
    """A part name with its extension written `.dat`, whatever case it was given in."""
    return _stem(part) + ".dat"


_HERE = os.path.dirname(os.path.abspath(__file__))


@lru_cache(maxsize=None)
def code_key(*modules):
    """the key every on-disk cache is filed under: a hash of the source of the engine modules that produce it
    (`modules`, names in skridtvis/), of every file in skridtvis/conn_overrides/ (the tables the engine reads), and of the LDraw
    library's real path, with stamps of both libraries' contents. The caches live beside the library and every engine pointed at that library (a symlinked
    `ldraw` folder too) shares the folder, so a cache written by one engine version must never be read by another: a
    changed producer gives a new key, and the old cache is simply not found (never deleted here)."""
    h = hashlib.sha256()
    for m in sorted(set(modules)):
        with open(os.path.join(_HERE, m + ".py"), "rb") as f:
            h.update(b"module\0" + m.encode() + b"\0" + f.read() + b"\0")
    od = os.path.join(_HERE, "conn_overrides")
    for name in sorted(os.listdir(od)) if os.path.isdir(od) else ():
        path = os.path.join(od, name)
        if os.path.isfile(path):
            with open(path, "rb") as f:
                h.update(b"table\0" + name.encode() + b"\0" + f.read() + b"\0")
    h.update(b"library\0" + os.path.realpath(LIB).encode())
    h.update(b"stamp\0" + library_stamp().encode())
    h.update(b"shadow\0" + shadow_stamp().encode())
    return h.hexdigest()[:16]


def _folder_stamp(root):
    """a stamp of what a library folder holds: a hash over every file of its `parts/`, `parts/s/`, `p/`, `p/48/` and
    `p/8/`, by name, size and modification time. A file changed in place changes its size or its time, so the caches
    keyed on this are not read across two library versions, even when the count of files and the newest time stay the
    same (an update unzipped over an older one keeps the archive's own file times). Reading the files' contents
    instead would cost about 5 seconds a process on a cold disk; a file rewritten with the same size and time back
    is the one change this does not see. "none" when no file is found."""
    h = hashlib.sha256()
    n = 0
    for sub in ("parts", os.path.join("parts", "s"), "p", os.path.join("p", "48"), os.path.join("p", "8")):
        try:
            with os.scandir(os.path.join(root, sub)) as it:
                entries = sorted((e.name, e) for e in it)
        except OSError:
            continue
        for name, e in entries:
            try:
                if not e.is_file(follow_symlinks=True):
                    continue
                st = e.stat()
            except OSError:
                continue
            h.update(f"{sub}/{name}\0{st.st_size}\0{st.st_mtime_ns}\n".encode("utf-8", "surrogateescape"))
            n += 1
    return f"{n}:{h.hexdigest()[:16]}" if n else "none"


@lru_cache(maxsize=None)
def library_stamp():
    """the stamp (`_folder_stamp`) of the LDraw library folder. "none" when the folder is absent."""
    return _folder_stamp(LIB)


@lru_cache(maxsize=None)
def shadow_stamp():
    """the same stamp for the LDCad shadow library folder (`SKRIDTVIS_SHADOW`): the connector rows the caches read come from
    it, so a new shadow library gives new caches. "none" when it is not set or absent."""
    root = os.environ.get("SKRIDTVIS_SHADOW") or ""
    return _folder_stamp(root) if root else "none"


PARTINFO_PRODUCERS = ("ldraw",)
LATTICE_PRODUCERS = ("ldraw", "mesh")
CACHE = os.path.join(os.path.dirname(LIB), f"skridtvis-partinfo-cache.{code_key(*PARTINFO_PRODUCERS)}.json")

# Primitives that are a top stud (male, pointing up in part space).
TOP_STUDS = {"stud.dat", "stud2.dat", "stud2a.dat", "stud6.dat", "stud6a.dat", "stud10.dat",
             "stud15.dat", "studa.dat", "stud-logo.dat", "stud-logo2.dat", "stud-logo3.dat",
             "stud-logo4.dat", "stud-logo5.dat", "stud2-logo.dat", "stud2-logo2.dat",
             "stud2-logo3.dat", "stud2-logo4.dat", "stud2-logo5.dat"}

I3 = (1, 0, 0, 0, 1, 0, 0, 0, 1)


# Where a reference is looked for, as LDraw itself does: in `parts/`, then in `p/`. A subfolder is reached only by
# a reference that names it (`s/3039s01.dat` is `parts/s/`, `48/4-4cyli.dat` is `p/48/`). A bare `stud.dat` is never
# taken from `p/48/` or `p/8/` (a high or low resolution namesake of a different shape) or from `parts/s/` when the
# file itself is lost: it is missing, and said so.
SEARCH_FOLDERS = ("parts", "p")


def _present(path):
    """True when `path` is a file with something in it: an empty file is a lost file, not a part."""
    try:
        return os.path.isfile(path) and os.path.getsize(path) > 0
    except OSError:
        return False


def find_in(root, name):
    """The path of reference `name` in the library folder `root` (`SEARCH_FOLDERS`), or None when it is not there,
    is empty, or would leave the folder."""
    name = name.replace("\\", "/").lower()
    if _escapes(name):
        return None             # a reference that would leave the library folder is no part of it
    for sub in SEARCH_FOLDERS:
        p = os.path.join(root, sub, name)
        if _present(p):
            return p
    return None


def _find(name):
    need_library()
    return find_in(LIB, name)


_MISSING = {}
_HEIGHT = {}
MAX_NEST = 12       # the walks below stop a file tree this deep (`_walk`, `mesh.walk_triangles`): deeper is not drawn


def _refs(path):
    out = []
    for ln in _lines(path):
        t = ln.split()
        if len(t) >= 15 and t[0] == "1":
            out.append(" ".join(t[14:]).replace("\\", "/").lower())
    return out


def _height(key):
    """The number of levels below a file in its own tree (0 for a file that references nothing), memoized."""
    if key in _HEIGHT:
        return _HEIGHT[key]
    _HEIGHT[key] = 0            # a file that references itself adds nothing
    path = _find(key)
    h = 0
    if path:
        for sub in _refs(path):
            if _find(sub) is not None:
                h = max(h, 1 + _height(sub))
    _HEIGHT[key] = h
    return h


def missing_refs(name):
    """What the walks would leave out of a part's shape, as a sorted tuple: each file its tree references (its
    subparts and primitives, all the way down) that the library does not hold, and a note when the tree is nested
    deeper than the walks go (MAX_NEST). Empty for a part whose shape reads whole. A library with files missing (a
    partial copy, a failed unzip) would otherwise draw the part without them, without a word."""
    key = name.replace("\\", "/").lower()
    if key in _MISSING:
        return _MISSING[key]
    _MISSING[key] = ()          # a file that references itself adds nothing
    path = _find(key)
    gaps = set()
    if path:
        for sub in _refs(path):
            if _find(sub) is None:
                gaps.add(sub)
            else:
                gaps.update(g for g in missing_refs(sub) if not g.startswith("("))
    if _height(key) > MAX_NEST:
        gaps.add(f"(its file tree is nested more than {MAX_NEST} levels deep; the deeper levels are not drawn)")
    _MISSING[key] = tuple(sorted(gaps))
    return _MISSING[key]


def _escapes(name):
    """True for a part reference that is absolute, names a drive, or climbs out with `..` (a model file is
    untrusted input: its references must stay inside the library)."""
    return name.startswith("/") or (len(name) > 1 and name[1] == ":") or ".." in name.split("/")


def _mul(a, b):
    return tuple(sum(a[r * 3 + k] * b[k * 3 + c] for k in range(3)) for r in range(3) for c in range(3))


def _app(m, v):
    return tuple(m[r * 3] * v[0] + m[r * 3 + 1] * v[1] + m[r * 3 + 2] * v[2] for r in range(3))


@lru_cache(maxsize=None)
def _lines(path):
    with open(path, encoding="utf-8", errors="replace") as f:
        return f.read().splitlines()


def _walk(name, m, o, acc, depth=0):
    """Accumulate body points and stud positions of `name` placed by (m, o)."""
    if depth > 12:
        return
    base = os.path.basename(name.replace("\\", "/")).lower()
    if base in TOP_STUDS:
        up = _app(m, (0, -1, 0))
        if up[1] < -0.9:  # stud points up in the part's frame
            acc["studs"].append(o)
        return
    path = _find(name)
    if not path:
        acc["missing"].add(name)
        return
    for ln in _lines(path):
        t = ln.split()
        if not t:
            continue
        if t[0] == "1" and len(t) >= 15:
            v = list(map(float, t[2:14]))
            so = _app(m, v[0:3])
            so = (so[0] + o[0], so[1] + o[1], so[2] + o[2])
            _walk(" ".join(t[14:]), _mul(m, tuple(v[3:12])), so, acc, depth + 1)
        elif t[0] in ("3", "4"):
            n = 3 if t[0] == "3" else 4
            v = list(map(float, t[2:2 + 3 * n]))
            for i in range(n):
                p = _app(m, v[i * 3:i * 3 + 3])
                acc["pts"].append((p[0] + o[0], p[1] + o[1], p[2] + o[2]))


def title(part):
    """The part's title, its file's first line. the first line only, never the whole file: a search by name
    reads the titles of every part the sets use (3,198 files, 52 MB read whole and kept, for one `find 'dome'`)."""
    p = _find(_dat(part))
    if not p:
        return None
    with open(p, encoding="utf-8", errors="replace") as f:
        return f.readline().rstrip("\r\n")[2:].strip()


def _is_obsolete(t):
    return bool(t) and (t.startswith("~") or "obsolete" in t.lower())


def current_of(part, _depth=0):
    """the current library part for an obsolete one: the part an alias file is (one sub-file line), or the
    part of the same number with a letter whose title is this title without its marks; followed through a chain of
    obsolete aliases. None when the library names none."""
    num = _stem(part)
    t = title(num)
    if not _is_obsolete(t) or _depth > 4:
        return None
    p = _find(num + ".dat")
    if p:
        subs = [ln.split() for ln in _lines(p) if ln.startswith("1 ")]
        if len(subs) == 1 and len(subs[0]) >= 15 and "\\" not in subs[0][14] and "/" not in subs[0][14]:
            c = _stem(subs[0][14])
            ct = title(c)
            if ct and not _is_obsolete(ct):
                return c
            if ct:
                got = current_of(c, _depth + 1)
                if got:
                    return got
    want = re.sub(r"\s*\(obsolete\)\s*$", "", t.lstrip("~=_| "), flags=re.I).strip().lower()
    base = re.sub(r"[a-z]$", "", num)
    for suf in "abcdefgh":
        c = base + suf
        if c == num:
            continue
        ct = title(c)
        if ct and not _is_obsolete(ct) and ct.strip().lower() == want:
            return c
    return None


def obsolete(part):
    """None for a current part; else a sentence for `find` and `card`: the library marks this part obsolete
    (its title begins with "~" or says Obsolete), and the current part when the library names one (`current_of`)."""
    t = title(part)
    if not _is_obsolete(t):
        return None
    if t.lower().startswith("~moved to"):
        return f"moved in the library: {t[1:]}"
    cur = current_of(part)
    what = "obsolete in the library (its title " + ("begins with ~" if t.startswith("~") else "says Obsolete") + ")"
    return what + (f"; the current part is {cur} ({title(cur)})" if cur else "; the library names no current part")


# The two on-disk caches below (part info and lattice records) live beside the library, where anyone who can write
# that folder could plant a file. So a cache file is trusted entry by entry: each record carries a seal made with this
# user's own secret (`solid.seal`) over the cache file's name (which holds `code_key`: the producing code and stamps
# of both libraries) and the record itself. A record whose seal does not prove itself is not read, and is computed
# again instead; without a secret nothing is read from or written to disk. Files are written whole, through a
# temporary file of an unpredictable name in the same folder (`solid.write_whole`).
_CACHE_SEAL = "skridtvis ldraw cache"


def _entry_fields(path, key, rec):
    return (_CACHE_SEAL, os.path.basename(path), key, json.dumps(rec, sort_keys=True))


def _read_sealed(path):
    """{key: record} of the entries of cache file `path` whose seal proves them; {} for anything else."""
    from . import solid     # imported here: solid imports this module
    if solid.cache_secret() is None:
        return {}
    try:
        with open(path) as f:
            data = json.load(f)
    except (OSError, ValueError):
        return {}
    if not isinstance(data, dict):
        return {}
    out = {}
    for k, e in data.items():
        if (isinstance(e, dict) and isinstance(e.get("r"), dict)
                and solid.sealed(e.get("s"), *_entry_fields(path, k, e["r"]))):
            out[k] = e["r"]
    return out


def _write_sealed(path, cache):
    """Write `cache` ({key: record}) to `path`, each record sealed; nothing when there is no secret to seal with."""
    from . import solid
    entries = {}
    for k, r in cache.items():
        memo = _SEALS.get((path, k))
        mark = memo[1] if memo is not None and memo[0] is r else solid.seal(*_entry_fields(path, k, r))
        if mark is None:
            return
        _SEALS[(path, k)] = (r, mark)
        entries[k] = {"r": r, "s": mark}
    try:
        solid.write_whole(path, json.dumps(entries).encode("utf-8"))
    except OSError:
        pass


_LOADED = set()     # the cache files already read into memory, by path
_SEALS = {}         # (path, key) -> (the record object, its seal): a record is sealed once, not on every write


def _load_cache():
    return _read_sealed(CACHE)


def _info_cache():
    """The part-info cache in memory, its file read (sealed entries only) the first time it is asked for."""
    if CACHE not in _LOADED:
        _LOADED.add(CACHE)
        for k, r in _load_cache().items():
            _cache.setdefault(k, r)
    return _cache


_cache = {}


def info(part):
    """Body bbox (LDU, part frame) and top-stud positions for a part, cached on disk."""
    key = _dat(part)
    cache = _info_cache()
    if key in cache:
        return cache[key]
    acc = {"pts": [], "studs": [], "missing": set()}
    _walk(key, I3, (0, 0, 0), acc)
    if not acc["pts"]:
        raise ValueError(f"no geometry for {key} (missing: {sorted(acc['missing'])[:5]})")
    xs, ys, zs = zip(*acc["pts"])
    r = {"title": title(key), "min": [min(xs), min(ys), min(zs)], "max": [max(xs), max(ys), max(zs)],
         "studs": [[round(s[0], 2), round(s[1], 2), round(s[2], 2)] for s in acc["studs"]],
         "missing": sorted(acc["missing"])}
    cache[key] = r
    _write_sealed(CACHE, cache)
    return r


def colours():
    """LDraw colour name -> code, from LDConfig.ldr."""
    out = {}
    for ln in _lines(os.path.join(LIB, "LDConfig.ldr")):
        t = ln.split()
        if len(t) > 4 and t[0] == "0" and t[1] == "!COLOUR":
            out[t[2].lower()] = int(t[4])
    return out


_alias_memo = {}


def alias_pose(part):
    """the turn and offset a '~Moved to X' file puts its target at, composed down a chain of moves, as
    (target, R, d) with R and d the target's pose in the alias's frame; None when the part is not moved or every
    move is an identity. `canonical()` drops this pose, which is right for the engine's own designs (they name the
    target) but wrong for a model that names the alias: 3464, 3139 and 30028 are moved with a quarter turn about y
    (30028 also 5 LDU over), so the sets' wheels read turned against their rims."""
    name = _stem(part)
    key = name.lower()
    if key in _alias_memo:
        return _alias_memo[key]
    R, d, cur, moved = I3, (0.0, 0.0, 0.0), name, False
    for _ in range(5):
        t = title(cur) or ""
        if not t.startswith("~Moved to "):
            break
        nxt = t[len("~Moved to "):].strip()
        path = _find(cur + ".dat")
        step = None
        if path:
            for ln in _lines(path):
                tk = ln.split()
                if len(tk) >= 15 and tk[0] == "1" and tk[14].lower().replace(".dat", "") == nxt.lower():
                    v = list(map(float, tk[2:14]))
                    step = (tuple(v[3:12]), tuple(v[0:3]))
                    break
        if step is None:
            break
        sp = _app(R, step[1])
        d = (d[0] + sp[0], d[1] + sp[1], d[2] + sp[2])
        R = _mul(R, step[0])
        cur, moved = nxt, True
    out = None
    if moved and (any(abs(a - b) > 1e-6 for a, b in zip(R, I3)) or any(abs(x) > 1e-6 for x in d)):
        out = (cur, R, d)
    _alias_memo[key] = out
    return out


def canonical(part):
    """Follow LDraw's '~Moved to X' redirects: '3023' -> '3023b'. Returns the name without .dat (an extension in
    any case: '3001.DAT' -> '3001')."""
    name = _stem(part)
    moved = False
    for _ in range(5):
        t = title(name) or ""
        if not t.startswith("~Moved to "):
            break
        moved = True
        name = t[len("~Moved to "):].strip()
    if moved and "(Obsolete)" in (title(name) or ""):
        # a redirect onto an obsolete mould (3660 -> 3660a) means the current mould is a later letter of
        # the same number (3660b); take the latest one that is neither obsolete nor moved
        stem = re.match(r"^(.*\d)[a-z]$", name)
        if stem:
            for letter in "zyxwvutsrqponmlkjihgfedcb":
                cand = stem.group(1) + letter
                if cand <= name:
                    break
                ct = title(cand) or ""
                if ct and not ct.startswith("~"):
                    return cand
    return name


# ---------------------------------------------------------------------------
# The lattice's own part record.
#
# `info()` and `TOP_STUDS` above are not changed (`conn` and other readers depend on
# them). `lattice_info()` is the record `lattice.py` reads instead: the same walk with
# its own stud set, the claimed outline snapped to the grid, the cells the body
# fills over its whole height and the level each top stud stands on. It has its
# own cache file, and every entry carries LATTICE_RECORD_VERSION, so an entry written
# under an older rule is never used.
# ---------------------------------------------------------------------------

# System top-stud primitives beyond TOP_STUDS. Each was checked by title and by
# shape (a stud: radius 6, 4 LDU tall, from y -4 to 0, or a stud with a hole at its edge)
# and by its direct references in parts/ and parts/s/, all pointing up (the walk keeps only
# studs that point up, as for TOP_STUDS). studh is the primitive studhl and studhr draw.
# Left out on purpose: studx and studxa (cross studs, never up-pointing in any part:
# 0 of 32 direct references), the tube and Duplo and Scala studs (not System top studs).
_LATTICE_EXTRA_STUDS = {"studh.dat", "studhl.dat", "studhr.dat", "stud26.dat", "studel.dat",
                        "studp01.dat", "stud17.dat", "stud17a.dat", "stud9.dat", "stud13.dat"}
LATTICE_TOP_STUDS = frozenset(TOP_STUDS | _LATTICE_EXTRA_STUDS)

LATTICE_RECORD_VERSION = "s2b-3"
LATTICE_CACHE = os.path.join(os.path.dirname(LIB), f"skridtvis-lattice-cache.{code_key(*LATTICE_PRODUCERS)}.json")

# Claimed-cell test: a body triangle must overlap the cell shrunk by this much on
# every side. A wall's outer face sits 0.2 LDU inside the cell edge in LDraw, so the outer
# face alone never claims a cell; the inner face of the wall does.
CLAIM_SHRINK = 0.5
# a body edge within this many LDU of a multiple of 10 is already on the grid (LDraw
# shrinks a brick's walls by 0.1 to 0.2 LDU); only a farther edge is moved.
SNAP_KEEP = 0.5
STUD_OFF_KEEP = 0.25     # LDU: studs this far off their cells under a kept outline snap it
SNAP_STEP = 10.0
# A part must reach this many plates in height to sit on the plate lattice at all (a
# 4 LDU baseplate such as 3811 stays refused, as before S2).
MIN_SPAN_PLATES = 0.9
WHOLE_PLATE_TOL = 0.1          # a span within this many plates of a whole number is whole
STUD_LEVEL_TOL = 1.0           # LDU: a stud this close to a plate line stands on it

_YROT = {0: (1, 0, 0, 0, 1, 0, 0, 0, 1), 1: (0, 0, 1, 0, 1, 0, -1, 0, 0),
         2: (-1, 0, 0, 0, 1, 0, 0, 0, -1), 3: (0, 0, -1, 0, 1, 0, 1, 0, 0)}


def _walk_lattice(name, m, o, acc, depth=0):
    """Like `_walk`, but keeps the body's triangles (a quad as two) and uses LATTICE_TOP_STUDS."""
    if depth > 12:
        return
    base = os.path.basename(name.replace("\\", "/")).lower()
    if base in LATTICE_TOP_STUDS:
        up = _app(m, (0, -1, 0))
        if up[1] < -0.9:
            acc["studs"].append(o)
        return
    path = _find(name)
    if not path:
        acc["missing"].add(name)
        return
    for ln in _lines(path):
        t = ln.split()
        if not t:
            continue
        if t[0] == "1" and len(t) >= 15:
            v = list(map(float, t[2:14]))
            so = _app(m, v[0:3])
            so = (so[0] + o[0], so[1] + o[1], so[2] + o[2])
            _walk_lattice(" ".join(t[14:]), _mul(m, tuple(v[3:12])), so, acc, depth + 1)
        elif t[0] in ("3", "4"):
            n = 3 if t[0] == "3" else 4
            v = list(map(float, t[2:2 + 3 * n]))
            pts = []
            for i in range(n):
                p = _app(m, v[i * 3:i * 3 + 3])
                pts.append((p[0] + o[0], p[1] + o[1], p[2] + o[2]))
            acc["tris"].append((pts[0], pts[1], pts[2]))
            if n == 4:
                acc["tris"].append((pts[0], pts[2], pts[3]))


def _snap10(v):
    return math.floor(v / SNAP_STEP + 0.5 + 1e-9) * SNAP_STEP


def _clean(v):
    return int(v) if float(v).is_integer() else v


def _rot_pt(r, p):
    m = _YROT[r]
    return (m[0] * p[0] + m[2] * p[2], p[1], m[6] * p[0] + m[8] * p[2])


def _at_plate_line(s, ybot, nlev):
    k = (ybot - s[1]) / 8
    kr = round(k)
    return abs((ybot - s[1]) - 8 * kr) <= STUD_LEVEL_TOL and 0 <= kr <= nlev


def _align_outline(rt, rs, ybot, nlev):
    """(minx, minz, w, d, align) of the claimed outline of the turned triangles `rt`, with the
    turned studs `rs`."""
    xs = [p[0] for t in rt for p in t]
    zs = [p[2] for t in rt for p in t]
    rx0, rx1, rz0, rz1 = min(xs), max(xs), min(zs), max(zs)

    def on_grid(minx, minz, s):
        fx, fz = (s[0] - minx - 10) / 20, (s[2] - minz - 10) / 20
        return abs(fx - round(fx)) <= 0.05 and abs(fz - round(fz)) <= 0.05

    sx0, sx1, sz0, sz1 = (_snap10(rx0), _snap10(rx1), _snap10(rz0), _snap10(rz1))
    already = (abs(rx0 - sx0) <= SNAP_KEEP and abs(rx1 - sx1) <= SNAP_KEEP
               and abs(rz0 - sz0) <= SNAP_KEEP and abs(rz1 - sz1) <= SNAP_KEEP)
    if already:
        # an outline within SNAP_KEEP of the grid is kept as it is, unless that leaves the part's studs off
        # their cell centres by more than STUD_OFF_KEEP while the snapped outline puts every one on them (24866, the
        # flower plate: its petals reach 9.5 and 10.04 LDU, so its antistud landed 0.5 LDU off the stud under it)
        def off(minx, minz, st):
            fx, fz = (st[0] - minx - 10) / 20, (st[2] - minz - 10) / 20
            return 20 * max(abs(fx - round(fx)), abs(fz - round(fz)))
        line = [st for st in rs if _at_plate_line(st, ybot, nlev)]
        if line and max(off(rx0, rz0, st) for st in line) > STUD_OFF_KEEP \
                and max(off(sx0, sz0, st) for st in line) <= 0.01:
            return sx0, sz0, max(1, round((sx1 - sx0) / 20)), max(1, round((sz1 - sz0) / 20)), "snapped"
        return rx0, rz0, max(1, round((rx1 - rx0) / 20)), max(1, round((rz1 - rz0) / 20)), "raw"
    wid, dep = sx1 - sx0, sz1 - sz0
    whole = (wid > 0 and dep > 0 and (wid / 20) == round(wid / 20) and (dep / 20) == round(dep / 20))
    if whole and all(on_grid(sx0, sz0, s) for s in rs if _at_plate_line(s, ybot, nlev)):
        return sx0, sz0, round(wid / 20), round(dep / 20), "snapped"
    return rx0, rz0, max(1, round((rx1 - rx0) / 20)), max(1, round((rz1 - rz0) / 20)), "outline"


def _lattice_rot(tris, studs, r, ybot, nlev):
    """The record for one turn: outline, claimed cells, stud cells."""
    rt = [tuple(_rot_pt(r, p) for p in t) for t in tris]
    rs = [_rot_pt(r, s) for s in studs]
    minx, minz, w, d, align = _align_outline(rt, rs, ybot, nlev)

    # claimed cells: bucket each triangle into the cells its box can reach, then the exact test
    from .mesh import tri_box_overlap as _tri_box_overlap
    claim = set()
    for t in rt:
        bx0, bx1 = min(p[0] for p in t), max(p[0] for p in t)
        bz0, bz1 = min(p[2] for p in t), max(p[2] for p in t)
        t0, t1 = ybot - max(p[1] for p in t), ybot - min(p[1] for p in t)
        i0 = max(0, math.ceil((bx0 - minx - 20 + CLAIM_SHRINK) / 20))
        i1 = min(w - 1, math.floor((bx1 - minx - CLAIM_SHRINK) / 20))
        j0 = max(0, math.ceil((bz0 - minz - 20 + CLAIM_SHRINK) / 20))
        j1 = min(d - 1, math.floor((bz1 - minz - CLAIM_SHRINK) / 20))
        k0 = max(0, math.ceil((t0 - 8 + CLAIM_SHRINK) / 8))
        k1 = min(nlev - 1, math.floor((t1 - CLAIM_SHRINK) / 8))
        for i in range(i0, i1 + 1):
            for j in range(j0, j1 + 1):
                for k in range(k0, k1 + 1):
                    if (i, j, k) in claim:
                        continue
                    lo = (minx + 20 * i + CLAIM_SHRINK, ybot - 8 * (k + 1) + CLAIM_SHRINK,
                          minz + 20 * j + CLAIM_SHRINK)
                    hi = (minx + 20 * (i + 1) - CLAIM_SHRINK, ybot - 8 * k - CLAIM_SHRINK,
                          minz + 20 * (j + 1) - CLAIM_SHRINK)
                    if _tri_box_overlap(t, lo, hi):
                        claim.add((i, j, k))

    # a free cell is outside only if the open air above or at the four sides reaches it
    free = {(i, j, k) for i in range(w) for j in range(d) for k in range(nlev)} - claim
    seen = {c for c in free if c[2] == nlev - 1 or c[0] in (0, w - 1) or c[1] in (0, d - 1)}
    stack = list(seen)
    while stack:
        i, j, k = stack.pop()
        for c in ((i + 1, j, k), (i - 1, j, k), (i, j + 1, k), (i, j - 1, k), (i, j, k + 1), (i, j, k - 1)):
            if c in free and c not in seen:
                seen.add(c)
                stack.append(c)
    enclosed = free - seen
    claim |= enclosed

    on, off = [], 0
    for s in rs:
        if not _at_plate_line(s, ybot, nlev):
            off += 1
            continue
        fx, fz = (s[0] - minx - 10) / 20, (s[2] - minz - 10) / 20
        if abs(fx - round(fx)) > 0.05 or abs(fz - round(fz)) > 0.05:
            off += 1
            continue
        on.append((round(fx), round(fz), round((ybot - s[1]) / 8)))
    return {"minx": _clean(minx), "minz": _clean(minz), "w": w, "d": d, "align": align,
            "claim": sorted([list(c) for c in claim]), "enclosed": len(enclosed),
            "studs": [list(s) for s in dict.fromkeys(on)], "off": off}


def _lattice_compute(key):
    acc = {"tris": [], "studs": [], "missing": set()}
    _walk_lattice(key, I3, (0, 0, 0), acc)
    if not acc["tris"]:
        raise ValueError(f"no geometry for {key} (missing: {sorted(acc['missing'])[:5]})")
    pts = [p for t in acc["tris"] for p in t]
    xs, ys, zs = zip(*pts)
    y0, y1 = min(ys), max(ys)
    span = (y1 - y0) / 8
    base = {"v": LATTICE_RECORD_VERSION, "title": title(key),
            "min": [min(xs), y0, min(zs)], "max": [max(xs), y1, max(zs)],
            "missing": sorted(acc["missing"]), "span": span}
    if span < MIN_SPAN_PLATES:
        base["levels"] = 0
        base["why"] = f"{key[:-4]} is {y1 - y0:g} LDU tall"
        return base
    whole = abs(span - round(span)) <= WHOLE_PLATE_TOL
    nlev = round(span) if whole else math.ceil(span)
    ybot = 8 * round(y1 / 8) if abs(y1 - 8 * round(y1 / 8)) <= WHOLE_PLATE_TOL * 8 else y1
    tris = acc["tris"]
    lugs = 0
    if not whole and span > 1:
        tris, lugs = _drop_lugs(tris, acc["studs"], ybot, y1, span, nlev)
        if lugs:
            y0 = min(p[1] for t in tris for p in t)
            span = (y1 - y0) / 8
            whole = abs(span - round(span)) <= WHOLE_PLATE_TOL
            nlev = round(span) if whole else math.ceil(span)
    base.update({"levels": nlev, "whole": whole, "ybot": _clean(ybot), "rot": {}, "lugs": lugs,
                 "span": span})
    for r in range(4):
        base["rot"][str(r)] = _lattice_rot(tris, acc["studs"], r, ybot, nlev)
    return base


# a protrusion above the last whole plate line is a stud-like lug, and claims no cell, when it
# is no taller than a stud, stands at a stud position of the grid and is no wider than a stud.
LUG_MAX_HEIGHT = 4.0
LUG_MAX_WIDTH = 12.0
LUG_TOL = 0.1


def _drop_lugs(tris, studs, ybot, y1, span, nlev):
    """(the triangles without the stud-like lugs above the last whole plate line, how many lugs).
    A lug is a connected set of triangles (joined by shared vertices) wholly above that line."""
    line = ybot - 8 * math.floor(span + 1e-9)
    prot = [i for i, t in enumerate(tris) if min(p[1] for p in t) < line - 0.05]
    if not prot:
        return tris, 0
    parent = {i: i for i in prot}

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    seen = {}
    for i in prot:
        for p in tris[i]:
            key = (round(p[0], 2), round(p[1], 2), round(p[2], 2))
            if key in seen:
                parent[find(i)] = find(seen[key])
            else:
                seen[key] = i
    groups = {}
    for i in prot:
        groups.setdefault(find(i), []).append(i)
    # the grid the lugs are judged against is the one the whole part has at turn 0
    rt = [tuple(_rot_pt(0, p) for p in t) for t in tris]
    minx, minz, _w, _d, _a = _align_outline(rt, [_rot_pt(0, s) for s in studs], ybot, nlev)
    drop = set()
    count = 0
    for members in groups.values():
        pts = [p for i in members for p in tris[i]]
        top = min(p[1] for p in pts)
        bot = max(p[1] for p in pts)
        x0, x1 = min(p[0] for p in pts), max(p[0] for p in pts)
        z0, z1 = min(p[2] for p in pts), max(p[2] for p in pts)
        fx, fz = ((x0 + x1) / 2 - minx - 10) / 20, ((z0 + z1) / 2 - minz - 10) / 20
        if (bot <= line + 0.05 and line - top <= LUG_MAX_HEIGHT + LUG_TOL
                and x1 - x0 <= LUG_MAX_WIDTH + LUG_TOL and z1 - z0 <= LUG_MAX_WIDTH + LUG_TOL
                and abs(fx - round(fx)) <= 0.05 and abs(fz - round(fz)) <= 0.05):
            drop.update(members)
            count += 1
    if not drop:
        return tris, 0
    return [t for i, t in enumerate(tris) if i not in drop], count


def _load_lattice_cache():
    """The lattice records of the cache file whose seal proves them (see `_read_sealed`) and whose record version is
    the current one."""
    data = _read_sealed(LATTICE_CACHE)
    return {k: v for k, v in data.items() if v.get("v") == LATTICE_RECORD_VERSION}


def _lattice_cache():
    if LATTICE_CACHE not in _LOADED:
        _LOADED.add(LATTICE_CACHE)
        for k, r in _load_lattice_cache().items():
            _lat_cache.setdefault(k, r)
    return _lat_cache


_lat_cache = {}


def lattice_info(part):
    """The part record the lattice reads, cached on disk by part name and
    record version. A part under one plate tall has `levels` 0 and a `why`."""
    key = _dat(part)
    cache = _lattice_cache()
    rec = cache.get(key)
    if rec is not None and rec.get("v") == LATTICE_RECORD_VERSION:
        return rec
    rec = _lattice_compute(key)
    cache[key] = rec
    _write_sealed(LATTICE_CACHE, cache)
    return rec
