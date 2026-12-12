# SPDX-License-Identifier: Apache-2.0
"""skridtvis/conn_release.py: `conn release OUT_DIR [--version V]`.

Builds the static, versioned connection-database release that
`conn_rules.md` specifies, for consumers of it. Stdlib only, like the
rest of `skridtvis/`.

Reads only the LDCad shadow library and the LDraw parts library (both public,
CC-BY-SA-4.0/CC-BY-4.0, nothing proprietary): `skridtvis/conn.py`
already enforces that at the source-resolution layer, this module only calls
into it.

## The release folder

    manifest.json # metadata and the index
    parts/<name>.json # one file per part that has any snap
    rules.md # copied verbatim from skridtvis/conn_rules.md (the project's own rule text)
    vectors.json # the shared test cases (skridtvis/conn_vectors.py)
    ATTRIBUTION.md # CC-BY-SA-4.0 notice

## Atomic write

`release(out_dir, version)` builds the whole tree in a fresh temp directory
created BESIDE `out_dir` (same parent, so the final `os.rename` is one
filesystem move, never a copy), then renames it into place in one step; a
failure partway through leaves `out_dir` untouched and deletes the temp
directory. `out_dir` itself IS the version folder of the release layout (the
caller decides its path, e.g. `.../conn-release/0.1.0/`); if it already
exists, this refuses outright rather than overwriting a version once cut.

## Per-shape JSON and the dedup/id contract vectors.json relies on

A part's own `shapes` list is deduplicated on everything BUT its own `ori`
(the release format: "shapes stored once... an instance whose orientation
differs from its shape's carries its own ori as a fifth item" -- the first
instance met becomes the shape's own canonical `ori`). `kind == "gen"`
shapes carry `bounding` (from the Conn's own `secs`, this module's internal
encoding of SNAP_GEN's `bounding` attribute) and null `secs`; `kind ==
"finger"` shapes carry `fingers` (`seq` plus the starting `gender`) and null
`secs`; `kind == "sph"` shapes read their own radius into `bounding` too (no
separate concept for a sphere's "profile" exists, and this keeps a
consumer's `bounding` handling uniform for every round-ish non-axial kind).
Every other kind (`cyl`, `clip`) carries `secs` and null `bounding`/`fingers`.

**A snap's own `id` is its index in `snaps` (the release format: "stable within a
version").** This module preserves `conn.points(name)`'s own iteration
order exactly when building `snaps` -- one entry appended per Conn, in that
order, with only the SHAPE (not the position/instance) deduplicated -- so a
snap's id here is always the same index a fresh `conn.points(name)` (or
`conn.world(flatpart)`, which maps 1:1 over the same list) would give that
same Conn. `skridtvis/conn_vectors.py` depends on this to translate a real
`conn.graph()` match back into the id the release files themselves would
carry, without hand-counting.
"""
import argparse
import json
import os
import re
import shutil
import sys
import tempfile
import time

from . import conn, ldraw

CC_BY_SA = "CC-BY-SA-4.0"


# ---------------------------------------------------------------------------
# The name rule (normative; the index keys of the manifest).
# ---------------------------------------------------------------------------

def release_name(ref):
    """the release's own name rule, used identically by the index and by
    every per-part file name: lowercase, a trailing `.dat` stripped, then
    every path separator (`\\` or `/`) replaced by `__`. `3001.DAT` ->
    `3001`; `s\\3001s01.dat` -> `s__3001s01`."""
    n = ref.lower()
    if n.endswith(".dat"):
        n = n[:-4]
    return n.replace("\\", "__").replace("/", "__")


# ---------------------------------------------------------------------------
# Moved-to and alias resolution with an explicit loop guard.
# `ldraw.canonical()` (a bounded 5-step walk, no cycle DETECTION, only a
# depth cap) is not reused here on purpose: the release's own index needs to
# tell "this ref, resolved" apart from "this ref sits on a real cycle",
# which a silent depth cap cannot do.
#
# the library DOES carry alias headers, 495 of them (`=`-titled,
# `!LDRAW_ORG Part Alias` or `Shortcut Alias`, one type-1 line), e.g. 64289
# "=Technic Beam 9", an alias of 40490. An alias resolves to its single type-1 target, recorded as
# `alias_of`, exactly like `moved_to`.
#
# a redirect's target is read from the redirect file's own single
# type-1 line when it has one (`s\32005s01.dat`), not from its title,
# because four subpart titles omit the `s\` prefix (`~Moved to 32005s01`)
# and resolved to a wrong key (two orphan files, two dead refs).
# ---------------------------------------------------------------------------

_IDENTITY = (0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0)


def _strip_dat(name):
    return name[:-4] if name.lower().endswith(".dat") else name


def _ref_file_lines(bare):
    path = ldraw._find(bare + ".dat")
    return ldraw._lines(path) if path else None


def _org_line(lines):
    for ln in (lines or [])[:30]:
        if "!LDRAW_ORG" in ln:
            return ln.strip()
    return ""


def _single_type1(lines):
    """The one type-1 line of `lines` as `(12 floats, name)`, or None when
    the file has none or more than one."""
    found = []
    for ln in lines or []:
        t = ln.split()
        if t and t[0] == "1":
            found.append(t)
            if len(found) > 1:
                return None
    if len(found) != 1 or len(found[0]) < 15:
        return None
    t = found[0]
    try:
        vals = tuple(float(x) for x in t[2:14])
    except ValueError:
        return None
    return vals, " ".join(t[14:]).strip()


def redirect_of(bare):
    """`(relation, target_bare)` for one hop: `("moved_to", ...)` for a
    `~Moved to` title, `("alias_of", ...)` for an `=`-titled file whose
    `!LDRAW_ORG` line says `Alias` and whose single type-1 line is an
    identity placement, else `(None, None)`. The target is the redirect
    file's own type-1 name when it has exactly one, otherwise the
    title's text."""
    title = ldraw.title(bare) or ""
    lines = _ref_file_lines(bare)
    one = _single_type1(lines)
    if title.startswith("~Moved to "):
        if one is not None:
            return "moved_to", _strip_dat(one[1])
        return "moved_to", _strip_dat(title[len("~Moved to "):].strip())
    # an obsolete alias is titled "~=..." (4106, 41861, 30124, 15556, 70793,
    # 88415): still an alias of its one type-1 target.
    bare_title = title[1:] if title.startswith("~=") else title
    if bare_title.startswith("=") and "Alias" in _org_line(lines) and one is not None:
        vals, target = one
        if all(abs(a - b) <= 1e-6 for a, b in zip(vals, _IDENTITY)):
            return "alias_of", _strip_dat(target)
    return None, None


def resolve_ref(bare_name):
    """Follow `bare_name`'s redirect chain (moved-to and alias hops alike).
    Returns `(final, chain, relation)`: `chain` the names visited before
    `final`, `relation` the first hop's kind (`"moved_to"`/`"alias_of"`,
    None when `bare_name` is not a redirect). On a cycle returns `(None,
    visited, relation)`, `visited` ending with the repeated name."""
    seen = []
    cur = bare_name
    relation = None
    while True:
        if cur in seen:
            return None, seen + [cur], relation
        seen.append(cur)
        rel, target = redirect_of(cur)
        if rel is None:
            return cur, seen[:-1], relation
        if relation is None:
            relation = rel
        cur = target


def moved_pose(bare):
    """`(R, d)`, the pose a `~Moved to` file `bare` puts its target at (composed down a chain of moves, `R` 9 numbers
    row-major, `d` 3), when that pose is not the identity; None otherwise. 30028 is moved to 30028b turned a quarter
    about y and 5 LDU over: its target's snaps are not its own until that pose is applied."""
    pose = ldraw.alias_pose(bare)
    if pose is None:
        return None
    _target, R, d = pose
    return tuple(float(v) for v in R), tuple(float(v) for v in d)


def moved_part_dict(target_dict, ref, R, d):
    """The part JSON of a `~Moved to` ref whose move is not the identity: its target's shapes, and every snap placed
    by the move (`pos` R.p + d, `ori` R.ori, made a proper rotation), so a reader that places `ref` reads the snaps where the part is. The
    shapes are kept as they are; a snap whose turned `ori` differs from its shape's carries its own (section 4 of
    the release layout: an instance whose orientation differs from its shape's)."""
    shapes = target_dict["shapes"]
    snaps = []
    for snap in target_dict["snaps"]:
        idx = snap[0]
        p = ldraw._app(R, tuple(snap[1:4]))
        ori = tuple(snap[4]) if len(snap) > 4 else tuple(shapes[idx]["ori"])
        entry = [idx] + [_num(p[i] + d[i]) for i in range(3)]
        # a move may mirror (76 to u9053, 6540 to 6540a): the turned `ori` is re-encoded as a proper rotation, as
        # every snap's is (`_proper_rotation`)
        turned = [_num(v) for v in _proper_rotation(ldraw._mul(R, ori))]
        if turned != shapes[idx]["ori"]:
            entry.append(turned)
        snaps.append(entry)
    out = dict(target_dict)
    out["ref"] = ref if ref.lower().endswith(".dat") else ref + ".dat"
    out["snaps"] = snaps
    return out


def resolve_moved(bare_name):
    """`(final, chain)`: `resolve_ref` without the relation."""
    final, chain, _rel = resolve_ref(bare_name)
    return final, chain


# ---------------------------------------------------------------------------
# Per-shape / per-part JSON.
# ---------------------------------------------------------------------------

def _num(x):
    """a number as the release writes it, at full float precision
    (`json` writes Python's `repr`, which round-trips exactly), never
    rounded, so a JSON reader and `conn.py` compare the same numbers; only
    `-0.0` is normalised to `0.0`. Rounding to 4 decimals would be an error of up to 5e-5 LDU, 50 times
    `EPS_LEN`: 10679's verified socket would move 1.6e-5 along its axis, and a stud at exactly 1.0 LDU of overlap
    that meets in `conn.py` would be refused from the JSON."""
    r = float(x)
    if r == 0.0:
        r = 0.0
    return r


def _det3(M):
    return (M[0] * (M[4] * M[8] - M[5] * M[7])
            - M[1] * (M[3] * M[8] - M[5] * M[6])
            + M[2] * (M[3] * M[7] - M[4] * M[6]))


def _proper_rotation(M):
    """(the release format: "ori is always a proper rotation"):
    `conn.py`'s own internal Conn.R stays orthonormal at determinant +-1
    (a genuine reflection, e.g. a tube axis Y-mirrored relative to a plain
    top stud, is real geometry and conn.py's own matcher reads it correctly
    either way -- the fix only ever asked for orthonormal, not
    proper). The RELEASE, read by a consumer that turns `ori` into a
    quaternion (a 3D engine), needs determinant +1 always: a quaternion
    has no representation for a reflection, so a det -1 matrix silently
    becomes garbage there. The canonical fix (the words): when
    determinant < 0, negate the local X column. This is a pure re-encoding
    of the SAME physical orientation for the release's own consumers, not a
    correction to conn.py's own geometry: `conn.py`'s matcher never reads
    the X column's sign for any meet or freedom decision (checked
    directly) -- only the Y column (the snap's own axis, `_axis()`'s own
    read) for alignment and overlap, and, for the roll check (A-in-A or
    S-male-in-S-female), the X column modulo 90 degrees, which negating X
    shifts by exactly 180 degrees (a multiple of 90), leaving every
    roll-check answer unchanged. Clips and fingers have no roll check at
    all (rules.md), so this never touches them either."""
    if _det3(M) >= 0:
        return M
    return (-M[0], M[1], M[2], -M[3], M[4], M[5], -M[6], M[7], M[8])


def _shape_dict(c, tube_conns=(), stud_places=(), bores=(), part=None):
    """the release's own per-shape JSON for one Conn (everything but its
    position, which lives on the snap).

    Extends the release format's illustrative schema example with one field it does not
    show but the meet rule genuinely needs to ship: `match` (SNAP_GEN's own
    `match="size"` attribute, the gen-gen size gate -- `conn.py`'s own
    module docstring: "not in the published [LDCad] grammar page but
    load-bearing shadow-library data"). Without it a consumer reading only
    this JSON could not tell 53585-into-14704 (wrong ball size, refused)
    from a real ball joint (same group/gender, size ignored) apart -- the release format's
    own example simply did not enumerate every field a real shape carries.

    `tube_conns`: the part's own `_derive_tube_conns`
    candidates, threaded through to `conn.is_stud_system` so its own
    geometric "hollow-stud bore" provenance check (85861's own bore, e.g.)
    can run; see that function's own docstring."""
    verified = conn.is_stud_system(c, tube_conns, stud_places, bores)  # rules.md 1.7, since 0.1.1
    stud_system = bool(verified)      # the connector word reads the stud system's verification only (conn_kinds.word_of)
    if c.kind == "gen" and c.group in conn.SEATED_GROUPS:
        # rules.md 1.10: a tyre seat ships verified; every pair it names carries its join vectors in vectors.json,
        # whose build refuses a pair the engine does not answer as a verified seat must; a wheel
        # mount the same (rules.md 1.11)
        verified = True
    if part is not None and c.kind == "cyl" and conn.pin_axle_verified(part[0], c):
        # rules.md 1.12: a Technic pin, pin hole, axle or axle hole verified per row against the rows' model poses and
        # the part's LDraw geometry; every pair the list names carries its join vectors, whose
        # build refuses a pair the engine does not answer as a verified pair must
        verified = True
    secs = None
    bounding = None
    fingers = None
    if c.kind == "gen":
        if c.secs:
            shape0 = c.secs[0]
            # a wheel mount's keyed flag ("A", rules.md 1.11) is the one word a bounding carries after its numbers
            bounding = [shape0[0]] + [n if isinstance(n, str) else _num(n) for n in shape0[1:]]
    elif c.kind == "sph":
        if c.secs:
            bounding = ["sph", _num(c.secs[0][1])]
    else:
        if c.secs:
            secs = [[s[0]] + [_num(n) for n in s[1:]] for s in c.secs]
    if c.kind == "finger":
        fingers = {"seq": [_num(w) for w in c.seq], "gender": c.gender}
    out = {
        "kind": c.kind,
        "gender": c.gender,
        "ori": [_num(n) for n in _proper_rotation(c.R)],
        "secs": secs,
        "caps": c.caps,
        "center": bool(c.center),
        "slide": bool(c.slide),
        "group": c.group,
        "bounding": bounding,
        "fingers": fingers,
        "match": c.match,
        "verified": bool(verified),
    }
    if part is not None:
        out.update(_c6_fields(c, part, stud_system))
    return out


def _c6_fields(c, part, verified=False):
    """The fields 0.2.0 adds to every shape, from `skridtvis/conn_kinds.py`:
    `source`, `ldcad`, `licence` (provenance per row), `role` and `word` (the seven connector words of rules.md
    section 6 and an eighth), `turn` (the row's turn rule), and, on a gen row a hand patch wrote, `seat` (per partner part, the
    signed range along the row's axis the sets seat it at, keys in the release's name rule; on a wheel mount a
    third item may follow, the pair's placement allowance across the axis, rules.md 1.11) and `turns` (the
    relative turns the partner may sit at, 9 numbers each, row-major)."""
    from . import conn_kinds
    name, pinfo, click = part
    source, ldcad = conn_kinds.row_source(c, pinfo)
    role = conn_kinds.role_of(c, name)
    return {
        "source": source,
        "ldcad": bool(ldcad),
        "licence": conn_kinds.LICENCE,
        "role": role,
        "word": conn_kinds.word_of(role, c, verified),
        "turn": conn_kinds.turn_of(c, click and c.kind == "finger"),
        "seat": ({release_name(k): [_num(x) for x in v] for k, v in sorted(c.seat.items())}
                 if c.seat else None),
        "turns": [[_num(v) for v in t] for t in c.turns] if c.turns else None,
    }


def _shape_dedup_key(shape):
    """Every field of `_shape_dict` except `ori` (module docstring: two
    instances of the same shape at different orientations still dedupe to
    one shape entry; the odd-one-out instance carries its own `ori` on the
    snap instead)."""
    d = dict(shape)
    d.pop("ori")
    return json.dumps(d, sort_keys=True)


# the 0.2.0 fields (source, licence, word, turn, seat, turns, the part's patch block). On by default;
# a test may turn it off to compare the release format's shape of a file.
C6_FIELDS = [True]


def part_release_data(name, model=None, unverify=False, held=None):
    """`(part_dict, coverage)` for `name` (the release's own per-part JSON,
    `ref` given as the caller's own `name` plus `.dat`). `part_dict["snaps"]`
    preserves `conn.points(name, model=model)`'s own order exactly -- see
    the module docstring's own id contract.

    `unverify` ships every shape `verified: false` (a Duplo or
    Scala part, `duplo_scala_keys`); `held`, if a list, receives one short
    description per snap the provenance rule would otherwise have
    verified."""
    pts = conn.points(name, model=model)
    cov = conn.coverage(name, model=model)
    tube_conns = conn._derive_tube_conns(name, model)
    stud_places = conn._stud_placements(name, model)
    bores = conn._stud2a_bores(name, model)  # 0.1.1: the open hollow-stud bores
    part = None
    if C6_FIELDS[0]:
        from . import conn_kinds
        part = (name, conn_kinds.patch_info(ldraw.canonical(name)), conn_kinds.is_click_part(name))
    shapes = []
    shape_index = {}
    snaps = []
    for c in pts:
        shape = _shape_dict(c, tube_conns, stud_places, bores, part)
        if unverify and shape["verified"]:
            shape["verified"] = False
            if held is not None:
                held.append(c.gender + " " + ", ".join(
                    f"{v} {r:g} {ln:g}" for (v, r, ln) in (shape["secs"] or [])))
        key = _shape_dedup_key(shape)
        idx = shape_index.get(key)
        if idx is None:
            idx = len(shapes)
            shape_index[key] = idx
            shapes.append(shape)
        entry = [idx] + [_num(v) for v in c.pos]
        canonical_ori = shapes[idx]["ori"]
        this_ori = [_num(v) for v in _proper_rotation(c.R)]
        if this_ori != canonical_ori:
            entry.append(this_ori)
        snaps.append(entry)
    ref = name if name.lower().endswith(".dat") else name + ".dat"
    out = {"ref": ref, "coverage": cov, "shapes": shapes, "snaps": snaps}
    if part is not None and part[1] is not None:
        pi = part[1]
        out["patch"] = {"file": pi["file"], "kind": pi["kind"], "rounds": pi["rounds"], "sets": pi["sets"],
                        "added": pi["added"], "dropped": pi["dropped"], "note": pi["note"]}
    if part is not None and part[2]:
        out["click"] = True
    return out, cov


# ---------------------------------------------------------------------------
# The library-wide index.
# ---------------------------------------------------------------------------

def _iter_ldraw_refs(ldraw_root):
    """Every ref under `parts/` and `parts/s/` (the release layout: "every part in
    the LDraw parts/ folder plus parts/s/ -- sub-parts are refs too"), as
    LDraw itself names them (`3001.dat`, `s\\3001s01.dat`)."""
    out = []
    parts_dir = os.path.join(ldraw_root, "parts")
    for fn in sorted(os.listdir(parts_dir)):
        p = os.path.join(parts_dir, fn)
        if fn.lower().endswith(".dat") and os.path.isfile(p):
            out.append(fn)
    s_dir = os.path.join(parts_dir, "s")
    if os.path.isdir(s_dir):
        for fn in sorted(os.listdir(s_dir)):
            if fn.lower().endswith(".dat") and os.path.isfile(os.path.join(s_dir, fn)):
                out.append("s\\" + fn)
    return out


_REAL_ITER_LDRAW_REFS = _iter_ldraw_refs  # the whole library, even when a test narrows the build

_DS_CACHE = {}


def duplo_scala_keys(ldraw_root):
    """`{release key: "Duplo" | "Scala" | "Quatro"}` for every part and
    subpart of the library whose snaps ship unverified in v0.1.0: a file
    whose LDraw title names Duplo, Scala or Quatro, and every subpart (`s\\`)
    referenced only by such files (transitively; a subpart nothing
    references is not included). Read over the whole library, not the refs
    a build happens to list, since "used only by" is a fact about the
    library. Cached per `ldraw_root`."""
    if ldraw_root in _DS_CACHE:
        return _DS_CACHE[ldraw_root]
    parts_dir = os.path.join(ldraw_root, "parts")
    files = [fn for fn in os.listdir(parts_dir) if fn.lower().endswith(".dat")]
    s_dir = os.path.join(parts_dir, "s")
    if os.path.isdir(s_dir):
        files += ["s\\" + fn for fn in os.listdir(s_dir) if fn.lower().endswith(".dat")]
    fam = {}
    users = {}
    for ref in files:
        key = release_name(ref)
        path = os.path.join(parts_dir, ref.replace("\\", os.sep))
        try:
            lines = ldraw._lines(path)
        except OSError:
            continue
        title = lines[0][2:] if lines and lines[0].startswith("0 ") else ""
        for f in OUT_OF_SCOPE_FAMILIES:  # Quatro takes the same hold
            if f.lower() in title.lower():
                fam[key] = f
                break
        for ln in lines:
            t = ln.split()
            if len(t) >= 15 and t[0] == "1":
                target = release_name(" ".join(t[14:]).strip())
                if target.startswith("s__"):
                    users.setdefault(target, set()).add(key)
    changed = True
    while changed:
        changed = False
        for sub, who in users.items():
            if sub in fam or not who or not all(u in fam for u in who):
                continue
            kinds = {fam[u] for u in who}
            fam[sub] = _subpart_family(kinds)
            changed = True
    _DS_CACHE[ldraw_root] = fam
    return fam


_OOS_CACHE = {}

# The families that are out of the project's scope (a scope decision), by the one rule below (the title test, third-party
# keywords, subparts, redirects, the manifest counts). Duplo, Scala and
# Quatro share it; there is no second path for any of them.
OUT_OF_SCOPE_FAMILIES = ("Duplo", "Scala", "Quatro")


def _zero_counts():
    return {f: {"index_keys": 0, "part_files": 0} for f in OUT_OF_SCOPE_FAMILIES}


def _subpart_family(kinds):
    """The family of a subpart every user of which is out of scope: the one
    family they share. A subpart shared only by out-of-scope parts of two or
    three kinds is counted once, under the FIRST of them in
    `OUT_OF_SCOPE_FAMILIES` order (Duplo, then Scala, then Quatro): Duplo and
    Scala mixed is Duplo; Scala and Quatro mixed is
    Scala (the library has no such subpart)."""
    return min(kinds, key=OUT_OF_SCOPE_FAMILIES.index)


def _names_family_as_itself(title, fam):
    """True when the LDraw `title` names `fam` (Duplo or Scala) other than
    only after " with ": "Duplo Brick 2 x 2", "~Sunroof for Duplo Arch", but
    not "Tile 2 x 2 Round with Scala Flower Pattern" (a System tile with a
    Scala print) or "Brick 1 x 1 x 2/3 Round with Scala Base"."""
    low = title.lower()
    w = fam.lower()
    i = low.find(w)
    if i < 0:
        return False
    cut = low.find(" with ")
    return cut < 0 or i < cut


# Three Scala-line parts whose LDraw titles do not name Scala, so the title
# test cannot reach them and is not widened to guess. One explicit table,
# part number to family, each entry carrying the evidence that makes it that
# family (the part file's own title and header lines), read by the same
# scope rule as the title test (`out_of_scope_keys`). An entry without
# evidence, or with a family the rule does not know, fails at import.
EXPLICIT_FAMILY = {
    "271": {
        "family": "Scala",
        "evidence": ("LDraw parts/271.dat, title \"Plate  2 x  2 with Hinges\", header line "
                     "\"0 !KEYWORDS Rebrickable 312c, Scala, wristband, wristlet\""),
    },
    "6923": {
        "family": "Scala",
        "evidence": ("LDraw parts/6923.dat, title \"Tile  8 x 20 x  0.667 with Curved Ends\", "
                     "header line \"0 !KEYWORDS Scala\""),
    },
    "6934": {
        "family": "Scala",
        "evidence": ("LDraw parts/6934.dat, title \"Tile  3 x  6\", header line "
                     "\"0 !KEYWORDS BrickLink 6934a, Rebrickable 6934a, Scala\""),
    },
}


def _validate_explicit_family(table):
    """Raise ValueError for an entry with no evidence, a family the scope
    rule does not know, or a malformed key (checked at import)."""
    for key, ent in table.items():
        if not isinstance(key, str) or not key.strip() or key != key.strip().lower():
            raise ValueError(f"EXPLICIT_FAMILY: bad part key {key!r}")
        if key.endswith(".dat"):
            raise ValueError(f"EXPLICIT_FAMILY[{key!r}]: a release key has no .dat suffix, so this entry "
                             "would never match")
        if key.startswith(("s\\", "s/", "s__")):
            raise ValueError(f"EXPLICIT_FAMILY[{key!r}]: a subpart goes by its users, never by a table entry")
        if not isinstance(ent, dict) or ent.get("family") not in OUT_OF_SCOPE_FAMILIES:
            raise ValueError(f"EXPLICIT_FAMILY[{key!r}]: family must be one of {OUT_OF_SCOPE_FAMILIES}")
        ev = ent.get("evidence")
        if not isinstance(ev, str) or not ev.strip():
            raise ValueError(f"EXPLICIT_FAMILY[{key!r}]: evidence is required and must not be empty")
        if not re.search(r'"[^"]*[A-Za-z0-9][^"]*"', ev):
            raise ValueError(f"EXPLICIT_FAMILY[{key!r}]: evidence must quote the header line, keyword "
                             "or catalogue name (a quoted string with text between the quotes)")


_validate_explicit_family(EXPLICIT_FAMILY)


def check_explicit_family(ldraw_root, table=None):
    """At build, every table entry must be a part of this
    library that the title rule does NOT already decide (such an entry is
    inert, and the title wins). Raises ValueError naming the key."""
    table = EXPLICIT_FAMILY if table is None else table
    for key in table:
        path = os.path.join(ldraw_root, "parts", key + ".dat")
        if not os.path.isfile(path):
            raise ValueError(f"EXPLICIT_FAMILY[{key!r}]: no such part in the library ({path})")
        lines = ldraw._lines(path)
        title = lines[0][2:] if lines and lines[0].startswith("0 ") else ""
        if any(_names_family_as_itself(title, f) for f in OUT_OF_SCOPE_FAMILIES) \
                or _third_party_family(title, lines):
            raise ValueError(f"EXPLICIT_FAMILY[{key!r}]: the title rule already decides this part "
                             f"({title!r}); the entry would do nothing")


def _third_party_family(title, lines):
    """A part
    from another maker (LDraw marks it with a title beginning "|") whose
    `!KEYWORDS` name Duplo is Duplo-scale, and Duplo for the engine's purposes
    (the Hubelino marble run, t43100 to t43355); Scala likewise."""
    t = title.lstrip("~=_ ")
    if not t.startswith("|"):
        return None
    kw = " ".join(ln.split("!KEYWORDS", 1)[1] for ln in lines[:40] if "!KEYWORDS" in ln).lower()
    for f in OUT_OF_SCOPE_FAMILIES:
        if f.lower() in kw.replace(",", " ").split():
            return f
    return None


def out_of_scope_keys(ldraw_root):
    """Duplo and Scala are out of the project's scope: `{release key: "Duplo" | "Scala"}` for every part and
    subpart that leaves the release. A part (not `s\\`): its LDraw title
    names Duplo or Scala as itself (`_names_family_as_itself`), or it is
    another maker's part keyworded Duplo or Scala (`_third_party_family`). A subpart (`s\\`): every part that uses it is out of
    scope (a subpart any kept part uses stays, whatever its
    title, e.g. s__61898s01 "~Sheet Plastic Duplo Hole" of the System
    sheets); one nothing uses goes by its own title. Transitive. A System
    part whose title names Scala only after "with" (4150pf1, 4150pf2,
    33286) is not one, and stays. Cached per `ldraw_root`."""
    if ldraw_root in _OOS_CACHE:
        return _OOS_CACHE[ldraw_root]
    parts_dir = os.path.join(ldraw_root, "parts")
    files = [fn for fn in os.listdir(parts_dir) if fn.lower().endswith(".dat")]
    s_dir = os.path.join(parts_dir, "s")
    if os.path.isdir(s_dir):
        files += ["s\\" + fn for fn in os.listdir(s_dir) if fn.lower().endswith(".dat")]
    fam = {}
    by_title = {}
    users = {}
    subs = set()
    for ref in files:
        key = release_name(ref)
        path = os.path.join(parts_dir, ref.replace("\\", os.sep))
        try:
            lines = ldraw._lines(path)
        except OSError:
            continue
        title = lines[0][2:] if lines and lines[0].startswith("0 ") else ""
        f_title = None
        for f in OUT_OF_SCOPE_FAMILIES:
            if _names_family_as_itself(title, f):
                f_title = f
                break
        f_title = f_title or _third_party_family(title, lines)
        f_title = f_title or (EXPLICIT_FAMILY.get(key) or {}).get("family")
        if key.startswith("s__"):
            subs.add(key)
            if f_title:
                by_title[key] = f_title
        elif f_title:
            fam[key] = f_title
        for ln in lines:
            t = ln.split()
            if len(t) >= 15 and t[0] == "1":
                target = release_name(" ".join(t[14:]).strip())
                if target.startswith("s__"):
                    users.setdefault(target, set()).add(key)
    for sub in subs:
        if not users.get(sub) and sub in by_title:
            fam[sub] = by_title[sub]
    changed = True
    while changed:
        changed = False
        for sub, who in users.items():
            if sub in fam or not who or not all(u in fam for u in who):
                continue
            kinds = {fam[u] for u in who}
            fam[sub] = _subpart_family(kinds)
            changed = True
    _OOS_CACHE[ldraw_root] = fam
    return fam


def removed_by_scope(key, final_key, oos):
    """The family a ref leaves the release with, or None:
    its own key, or the end of its redirect chain, is out of scope (a
    `~Moved to` redirect to a Duplo part goes with it: 2301 to 2301b). The
    one reading `build_index_and_parts` and `out_of_scope_counts` share."""
    return oos.get(final_key) or oos.get(key)


def out_of_scope_counts(ldraw_root):
    """What leaving Duplo and Scala out removes from a
    release of the whole library, `{family: {"index_keys", "part_files"}}`,
    read the way `build_index_and_parts` reads it: an index key goes when
    it, or the end of its redirect chain, is out of scope; a part file goes
    when that out-of-scope part has a snap."""
    oos = out_of_scope_keys(ldraw_root)
    out = _zero_counts()
    files = set()
    for ref in _REAL_ITER_LDRAW_REFS(ldraw_root):
        key = release_name(ref)
        bare = _strip_dat(ref)
        final, _chain, _rel = resolve_ref(bare)
        final_key = release_name(final) if final else key
        gone = removed_by_scope(key, final_key, oos)
        if not gone:
            continue
        out[gone]["index_keys"] += 1
        fk = final_key if final_key in oos else key
        if fk not in files:
            files.add(fk)
            if conn.points(final if final_key in oos else bare):
                out[gone]["part_files"] += 1
    return out


def build_index_and_parts(ldraw_root, progress=None, stats=None):
    """`(index, part_files, counts)`. `index`: `{release_name(ref): entry}`
    for every ref `_iter_ldraw_refs` finds, `entry` per the release layout
    (`file`, `coverage`, `snaps`, and `moved_to` or `alias_of`, or a
    `reason` on a loop or on a redirect whose target is not a ref of this
    release). `part_files`: `{release_name(canonical_name): part_dict}`, one
    entry per DISTINCT canonical part that has at least one snap (a
    redirect's own file is its target's, never duplicated, except for a `~Moved to` whose move is not the identity:
    that ref gets its own file, its target's snaps placed by the move). `counts`:
    `{"parts": ..., "with_snaps": ..., "by_kind": {...}}` -- `by_kind`
    counts individual SNAPS (not shapes) by `Conn.kind` across every part
    file written.

    `stats`, if a dict, receives `derived_parts` (the sorted keys of every
    part file carrying at least one engine-derived snap, for ATTRIBUTION.md), `alias_refs` and `moved_refs` (counts),
    `moved_posed` (moved refs whose move turns or shifts the target, each given its own part file), and
    `redirects_outside` (redirects whose target is not in this release)."""
    refs = _iter_ldraw_refs(ldraw_root)
    ref_keys = {release_name(r) for r in refs}
    index = {}
    part_files = {}
    resolved_cache = {}
    with_snaps = 0
    by_kind = {}
    derived_parts = set()
    n_alias = n_moved = n_outside = n_moved_posed = 0
    oos = out_of_scope_keys(ldraw_root)  # not in the release
    # what the plain title match still holds unverified, now only
    # the System parts that name Scala after "with" (and their subparts).
    ds_keys = {k: v for k, v in duplo_scala_keys(ldraw_root).items() if k not in oos}
    removed = _zero_counts()
    removed_files = set()
    held_unverified = {}
    stud2a_outcomes = {}
    bore_meas = {}
    occupied = {}

    for i, ref in enumerate(refs):
        if progress and i % 2000 == 0:
            progress(i, len(refs))
        key = release_name(ref)
        bare = _strip_dat(ref)
        if bare in resolved_cache:
            final, chain, relation = resolved_cache[bare]
        else:
            final, chain, relation = resolve_ref(bare)
            resolved_cache[bare] = (final, chain, relation)

        if final is None:
            index[key] = {
                "file": None, "coverage": "none", "snaps": 0,
                "reason": "circular redirect chain: " + " -> ".join(chain),
            }
            continue

        final_key = release_name(final)
        # a Duplo or Scala ref, or a redirect to one, is not
        # in the release at all (no index entry, no part file).
        gone = removed_by_scope(key, final_key, oos)
        if gone:
            removed[gone]["index_keys"] += 1
            fk = final_key if final_key in oos else key
            if fk not in removed_files:
                removed_files.add(fk)
                if conn.points(final if final_key in oos else bare):
                    removed[gone]["part_files"] += 1
            continue
        if final != bare and final_key not in ref_keys:
            # a redirect to something that is not a ref of this
            # release (s\logolegos02 -> the p/ primitive logo-lego-2): known,
            # no file, and no `moved_to` naming a key that does not exist.
            index[key] = {
                "file": None, "coverage": "none", "snaps": 0,
                "reason": f"{relation or 'redirect'} {final}, which is not in parts/ or parts/s/",
            }
            n_outside += 1
            continue

        if final_key not in part_files:
            held = []
            part_dict, cov = part_release_data(final, unverify=final_key in ds_keys, held=held)
            if held:
                held_unverified[final_key] = held
            if part_dict["snaps"]:
                part_files[final_key] = part_dict
                pts = conn.points(final)
                for c in pts:
                    by_kind[c.kind] = by_kind.get(c.kind, 0) + 1
                if any(c.source == "derived" for c in pts):
                    derived_parts.add(final_key)
                if conn._stud2a_placements(final):  # 0.1.1: hollow-stud bores
                    stud2a_outcomes[final_key] = conn.stud2a_bore_outcomes(final)
                # what the bore measurement did to this part
                meas = _bore_measurements(final, pts)
                if meas:
                    bore_meas[final_key] = meas
                # verified joints a shortcut already occupies
                if _is_shortcut(final):
                    occ = occupied_joint_snaps(final, part_files[final_key])
                    if occ:
                        occupied[final_key] = occ
        else:
            cov = conn.coverage(final)

        n_snaps = len(part_files[final_key]["snaps"]) if final_key in part_files else 0
        pose = moved_pose(bare) if relation == "moved_to" and n_snaps else None
        if pose is not None:
            # a move that turns or shifts its target: the ref gets its own part file, the target's snaps placed
            # by the move, never a bare `moved_to` that would read them turned against the part
            part_files[key] = moved_part_dict(part_files[final_key], bare, *pose)
            index[key] = {"file": f"parts/{key}.json", "coverage": cov, "snaps": n_snaps}
            n_moved_posed += 1
            with_snaps += 1
            for c in conn.points(final):
                by_kind[c.kind] = by_kind.get(c.kind, 0) + 1
            if final_key in derived_parts:
                derived_parts.add(key)
            continue
        entry = {
            "file": (f"parts/{final_key}.json" if n_snaps else None),
            "coverage": cov,
            "snaps": n_snaps,
        }
        if final != bare:
            entry[relation] = final_key
            if relation == "alias_of":
                n_alias += 1
            else:
                n_moved += 1
        index[key] = entry
        if n_snaps:
            with_snaps += 1

    if stats is not None:
        stats["derived_parts"] = sorted(derived_parts)
        stats["alias_refs"] = n_alias
        stats["moved_refs"] = n_moved
        stats["moved_posed"] = n_moved_posed
        stats["redirects_outside"] = n_outside
        stats["duplo_scala"] = {k: (ds_keys[k], v) for k, v in held_unverified.items()}
        stats["stud2a"] = stud2a_outcomes
        stats["out_of_scope"] = removed
        stats["bore_measurements"] = bore_meas
        stats["occupied_joints"] = occupied
    counts = {"parts": len(index), "with_snaps": with_snaps, "by_kind": by_kind}
    return index, part_files, counts


# ---------------------------------------------------------------------------
# the release-wide self-coincidence check.
# ---------------------------------------------------------------------------

# Parts whose own data holds a verified female at the position of an
# (unverified) male, checked by hand and exempted by name, never by rule
# (rules.md 1.7 lists them). The male ships unverified in every one, so no
# verified-verified pair can form inside the part; `build` re-checks that
# and refuses the exemption the day one of those males becomes verified.
# The first three: the LDCad shadow file of 3048a declares
# `SNAP_CYL [gender=M] [caps=one] [secs=S 6 4] [pos=0 24 0] [grid=C 2 1 20 0]`,
# a male at the underside of a part titled "without Bottom Stud"; 3048b
# inherits it through its 3048a reference and declares its own real
# anti-stud (`gender=F`, same pos, same grid) on top. 304826 and 4195004 are
# obsolete colour variants that reference 3048.dat (moved to 3048b).
# The rest: caught when the check became the rule as written
# (any male at the position, whatever its section). In each the male is the
# part's own outside profile, declared from the same base point as the
# socket it surrounds: an antenna, bottle or utensil body read as a bar for
# clips, or a snap-stud tube's outside wall.
SELF_COINCIDENCE_EXEMPT = {
    "3048b": "3048a's shadow declares a male S 6 4 at the underside, inherited",
    "304826": "colour variant of 3048 (moved to 3048b)",
    "4195004": "colour variant of 3048 (moved to 3048b)",
    "27261": "shadow declares M R 6 5 and F S 6 4 at (+-10, 8, 0), the 3048b pattern",
    "23945": "hourglass end: F R 6 5 socket inside its own M R 8 5 outside (clip bar)",
    "23945p01": "hourglass end: F R 6 5 socket inside its own M R 8 5 outside (clip bar)",
    "s__23945s01": "hourglass end: F R 6 5 socket inside its own M R 8 5 outside (clip bar)",
    "2569": "antenna base: F R 6 4 socket inside its own M [R 8 8, R 4 24, R 2 152] body",
    "30322": "antenna base: F R 6 4 socket inside its own M [R 8 8, R 4 24, R 2 120] body",
    "3144": "antenna base: F R 6 20 socket inside its own M [R 8 5, R 10 19, ...] body",
    "s__3144s01": "antenna base: F R 6 20 socket inside its own M [R 8 5, R 10 19, ...] body",
    "3957b": "antenna base: F R 6 5 socket inside its own M [R 8 8, R 6 4, R 4 84] body",
    "38799": "saucer hollow stud: F R 6 5 socket inside its own M [R 8 5, R 14 3, R 6 4] body",
    "s__38799s01": "saucer hollow stud: F R 6 5 socket inside its own M [R 8 5, R 14 3, R 6 4] body",
    "64644": "telescope end: F R 6 6 socket inside its own M [R 8 8, R 6 14, ...] body",
    "95228": "bottle base: F R 6 5 socket inside its own M [R 8 5, R 10 22, ...] body",
    "95228p01": "bottle base: F R 6 5 socket inside its own M [R 8 5, R 10 22, ...] body",
    "s__95228s01": "bottle base: F R 6 5 socket inside its own M [R 8 5, R 10 22, ...] body",
    "35443": "snap stud: derived R 6 tube bore inside the stud18a tube's own M [R 7 2, _L 8 2]",
    "60474": "snap stud: R 6 8 bore inside the stud18a tube's own M [L_ 7.5 2, R 7 2]",
    "72024": "snap stud: derived R 6 tube bore inside the stud18a tube's own M [R 7 2, _L 8 2]",
    "74611": "snap stud: derived R 6 tube bore inside the stud18a tube's own M [R 7 2, _L 8 2]",
    "89523": "snap stud: derived R 6 tube bore inside the stud18a tube's own M [R 7 2, _L 8 2]",
    "32316": "odd beam: centre pin hole at the midpoint of its own crane-arm rail M S 10 (body as a slide bar)",
    "32524": "odd beam: centre pin hole at the midpoint of its own crane-arm rail M S 10 (body as a slide bar)",
    "32525": "odd beam: centre pin hole at the midpoint of its own crane-arm rail M S 10 (body as a slide bar)",
    "40490": "odd beam: centre pin hole at the midpoint of its own crane-arm rail M S 10 (body as a slide bar)",
    "41239": "odd beam: centre pin hole at the midpoint of its own crane-arm rail M S 10 (body as a slide bar)",
    "32278": "odd beam: centre pin hole at the midpoint of its own crane-arm rail M S 10 (body as a slide bar)",
}


def _fam(v):
    v = (v or "").upper()
    return "R" if v in ("_L", "L_") else v


_SAME_POS_TOL = 0.5 + 1e-6  # ACROSS_TOL + EPS_LEN (rules.md section 0)


def self_coincident_verified_females(part):
    """`[(female snap id, male snap id)]` for every VERIFIED female `cyl`
    snap of `part` (a release part dict) at the same position as any male
    `cyl` snap of the same part, verified or not (rules.md 1.7, as the text
    states it): the two snap positions within `ACROSS_TOL +
    EPS_LEN` (0.5 LDU), whatever their axes or sections.

    The check asks for nothing more than the position: neither the same axis direction nor sections of one
    family, so 27261's `F S 6 4` at the position of its own `M R 6 5` is found (S is not R). A phantom socket
    inside a part's own stud (the 6032 and 6042) is the case the rule was
    written for; the build then refuses unless the part is a shortcut or
    named in `SELF_COINCIDENCE_EXEMPT` with every coinciding male
    unverified."""
    snaps = []
    for sid, snap in enumerate(part["snaps"]):
        shape = part["shapes"][snap[0]]
        snaps.append((sid, shape, tuple(snap[1:4])))
    hits = []
    for (fid, fs, fp) in snaps:
        if fs["kind"] != "cyl" or fs["gender"] != "F" or not fs["verified"]:
            continue
        for (mid, ms, mp) in snaps:
            if ms["kind"] != "cyl" or ms["gender"] != "M":
                continue
            if sum((fp[n] - mp[n]) ** 2 for n in range(3)) ** 0.5 <= _SAME_POS_TOL:
                hits.append((fid, mid))
    return hits


def exempt_hits_ok(part, hits):
    """an exemption holds only while every male a verified
    female coincides with ships unverified, so no verified-to-verified pair
    can form inside the part. A verified coinciding male voids it."""
    return all(not part["shapes"][part["snaps"][mid][0]]["verified"] for (_fid, mid) in hits)


def _is_shortcut(bare):
    return "Shortcut" in _org_line(_ref_file_lines(bare))


# ---------------------------------------------------------------------------
# the bore measurement's effect, and the occupied joints.
# ---------------------------------------------------------------------------

def _bore_measurements(name, pts):
    """For one part's final snaps, a list of
    `(snap id, what)` for every hollow-stud bore the measurement changed or
    refused: "refused_blocked" (a declared bore the part's geometry fills),
    "refused_through" (a declared bore open at its far end that runs past
    its stud), "shortened" (a verified declared bore shipped shallower than
    declared), "caps_none" / "caps_one" (a verified declared bore whose caps
    the measurement changed), "derived_caps_none" (a derived bore open at
    its far end), "derived_shortened" (a derived bore shallower than its
    stud's walled length)."""
    out = []
    states = None
    for sid, c in enumerate(pts):
        if c.bore is not None:
            verdict, caps, length, dlen, dcaps, clear, mcaps = c.bore
            if verdict == "refused":
                if len(c.secs) == 2:
                    out.append((sid, "refused_composite"))
                else:
                    out.append((sid, "refused_blocked" if not conn._bore_deep_enough(clear)
                                else "refused_through"))
                continue
            if length < dlen - conn._EPS_LEN:
                out.append((sid, "shortened"))
            if caps != dcaps:
                out.append((sid, "caps_" + caps))
        elif c.source == "derived" and conn._is_bore_shape(c):
            if c.caps == "none":
                out.append((sid, "derived_caps_none"))
            if states is None:
                states = [st for st in conn._stud2a_bore_states(name, pts) if st[2] == "open"]
            for st in states:
                if conn._dist(st[3].pos, c.pos) <= conn._EXACT_TOL:
                    if st[4] < sum(x[2] for x in st[3].secs) - conn._EPS_LEN:
                        out.append((sid, "derived_shortened"))
                    break
    return out


# how far past a stud's tip (in front of a bore's mouth) another
# sub-part's surface still occupies the joint. A mating anti-stud needs the
# stud's whole height and the room above it; the palm tree's next trunk
# segment closes 2.0 LDU over its stud's tip.
_OCC_FRONT = 2.5


class _Placed:
    """A sub-part of a shortcut, placed as its type-1 line places it (the
    three attributes `conn.world` reads)."""
    __slots__ = ("part", "R", "pos")

    def __init__(self, part, R, pos):
        self.part, self.R, self.pos = part, R, pos


def occupied_joint_snaps(bare, part_dict):
    """the verified snaps of shortcut `bare` (its release part dict)
    at a joint the assembly itself already occupies: a verified snap that
    meets, by rules.md section 1 (`conn.graph` over the shortcut's leaf
    parts, `conn._shortcut_leaves`, each placed as composed), a snap of
    ANOTHER of its sub-parts (a hat's anti-stud on a head's stud), and a
    verified hollow-stud bore whose mouth is the tip of such an occupied
    stud (the head's bore under the hat); and, by geometry, a verified
    hollow-stud bore (single `R 4` female) with a surface of another
    sub-part within 3.6 LDU of its axis from `_OCC_FRONT` in front of its
    mouth to its depth (a palm tree's next trunk segment), or a verified
    stud (single `R 6` male) with a surface of another sub-part within 5.6
    LDU of its axis from its base to `_OCC_FRONT` past its tip (the 6141
    blaster ammunition pressed against its trigger). Snap ids, sorted."""
    # the sub-parts are the Shortcut's LEAF parts,
    # descending through any Shortcut it places (30187c03 places 30187c02,
    # in which the head and its helmet sit), each placed as composed.
    placed = [_Placed(lf[0].replace("/", "\\"), lf[1], lf[2])
              for lf in conn._shortcut_leaves(bare) if lf[0] is not None]
    if len(placed) < 2:
        return []
    try:
        g = conn.graph(None, parts=placed)
    except Exception:  # an unreadable sub-part: count nothing for this file
        return []
    met = []
    for (_i, _j, kind, ci, cj) in g.edges:
        if kind == "cyl":
            met.extend((ci, cj))
    occ = set()
    males = []
    for sid, sn in enumerate(part_dict["snaps"]):
        sh = part_dict["shapes"][sn[0]]
        if sh["kind"] != "cyl" or not sh["verified"]:
            continue
        pos = sn[1:4]
        for c in met:
            if c.gender == sh["gender"] and conn._dist(c.pos, pos) <= conn._EXACT_TOL:
                occ.add(sid)
                if c.gender == "M":
                    males.append(c)
                break
    for sid, sn in enumerate(part_dict["snaps"]):
        sh = part_dict["shapes"][sn[0]]
        if (sid in occ or sh["kind"] != "cyl" or sh["gender"] != "F" or not sh["verified"]
                or not sh["secs"] or len(sh["secs"]) != 1 or not _near(sh["secs"][0][1], 4.0)):
            continue
        pos = sn[1:4]
        for m in males:
            ax = conn._axis(m.R)
            _along, across = conn._along_across(m.pos, pos, ax)
            if across > conn._EXACT_TOL:
                continue
            spans = conn._project_intervals(m, m.pos, ax)
            lo, hi = min(x[2] for x in spans), max(x[3] for x in spans)
            t = sum((pos[n] - m.pos[n]) * ax[n] for n in range(3))
            if lo - conn._EXACT_TOL <= t <= hi + conn._EXACT_TOL:
                occ.add(sid)
                break
    # by geometry: another sub-part's surface in the bore or on the stud
    worlds = None
    tri_cache = {}
    for sid, sn in enumerate(part_dict["snaps"]):
        sh = part_dict["shapes"][sn[0]]
        if sid in occ or sh["kind"] != "cyl" or not sh["verified"] or not sh["secs"] \
                or len(sh["secs"]) != 1 or _fam(sh["secs"][0][0]) != "R":
            continue
        r0, L = sh["secs"][0][1], sh["secs"][0][2]
        if sh["gender"] == "F" and _near(r0, 4.0):
            lo, hi, rp = -_OCC_FRONT, L, conn._BORE_PROBE_R
        elif sh["gender"] == "M" and _near(r0, 6.0):
            lo, hi, rp = conn._BORE_MOUTH_TOL, L + _OCC_FRONT, 5.6
        else:
            continue
        if worlds is None:
            worlds = [conn.world(p) for p in placed]
        pos = sn[1:4]
        own = {k for k, wl in enumerate(worlds)
               if any(c.gender == sh["gender"] and conn._dist(c.pos, pos) <= conn._EXACT_TOL
                      for c in wl)}
        tris = []
        for k, p in enumerate(placed):
            if k in own:
                continue
            if k not in tri_cache:
                tri_cache[k] = [
                    tuple(x for q in range(3) for x in
                          (lambda w: (w[0] + p.pos[0], w[1] + p.pos[1], w[2] + p.pos[2]))(
                              ldraw._app(p.R, tri[3 * q:3 * q + 3])))
                    for tri in conn._part_triangles(p.part)]
            tris.extend(tri_cache[k])
        ax = _snap_axis(part_dict, sn)
        if conn._bore_blocked_depth(tris, pos, ax, hi, r=rp, lo=lo) is not None:
            occ.add(sid)
    return sorted(occ)


def occupied_joint_census(ldraw_root):
    """The manifest's `occupied_joints_in_shortcuts`
    figures for a release of the whole library, read the way the build reads
    them (every ref, the removal by scope, one per distinct final part, the
    same `occupied_joint_snaps`, the same per-distinct-part count), without
    writing a release: `(snaps, parts)`. Slow (every Shortcut's graph)."""
    oos = out_of_scope_keys(ldraw_root)
    occ = {}
    seen = set()
    for ref in _REAL_ITER_LDRAW_REFS(ldraw_root):
        key = release_name(ref)
        final, _chain, _rel = resolve_ref(_strip_dat(ref))
        if final is None:
            continue
        fk = release_name(final)
        if removed_by_scope(key, fk, oos) or fk in seen:
            continue
        seen.add(fk)
        if not _is_shortcut(final):
            continue
        part, _cov = part_release_data(final)
        if part["snaps"]:
            got = occupied_joint_snaps(final, part)
            if got:
                occ[fk] = got
    lim = _occupied_joint_limits(occ, {k for k in occ if colour_variant_of(k) is None})
    return lim["snaps"], lim["parts"]


def _occupied_joint_limits(occupied, keyset):
    per = {k: v for k, v in occupied.items() if k in keyset}
    parts = sorted(per)
    ex = [p for p in ("979", "980", "4719c02", "15396c02", "2518c01", "2536c01", "15391c02",
                      "23922c02", "15403c02") if p in per]
    ex += [p for p in parts if p not in ex][: max(0, 10 - len(ex))]
    return {
        "what": ("verified snaps at a joint a shortcut assembly already occupies: in a file whose "
                 "LDRAW_ORG line says Shortcut, a verified snap that meets (rules.md section 1) a "
                 "snap of another of the shortcut's leaf parts (every file it places, through "
                 "nested Shortcuts, each placed as composed: a hat's anti-stud on a head's stud, "
                 "a palm tree's next trunk segment, 30187c03's helmet inside 30187c02), and a verified hollow-stud bore at the tip of such a stud (the head's "
                 "bore under the hat). A v0.1.0 class, enlarged by 0.1.1's derived bores and "
                 "studs; named and counted here, decided in 0.1.2. Also counted, "
                 "by geometry with no snap meeting: a verified hollow-stud bore with a surface of "
                 "another sub-part within 3.6 LDU of its axis from 2.5 LDU in front of its mouth "
                 "to its depth, and a verified stud with one within 5.6 LDU of its axis from its "
                 "base to 2.5 LDU past its tip (the 6141 ammunition pressed against the trigger "
                 "in 15391c02, 23922c02 and 15403c02). Not caught by either test, and so not "
                 "counted: a joint whose neighbour stands further off, such as five of 2518c01's "
                 "six trunk-segment hollow studs, whose next segment hangs on a ball joint 6.6 "
                 "LDU above the stud's tip (collision, which is a consumer's own geometry)"),
        "snaps": sum(len(v) for v in per.values()),
        "parts": len(parts),
        "examples": ex,
    }


def _bore_measurement_summary(meas, keyset):
    what = {
        "refused_blocked": "declared bores the part's own geometry fills (verified false)",
        "refused_through": ("declared bores open at the far end that run past their own stud "
                            "(verified false; the through-bore rule)"),
        "refused_composite": ("item 3 composite bores [R 6, R 4] with a surface within 3.6 LDU of "
                              "their axis somewhere along them (verified false)"),
        "shortened": "verified declared bores shipped at their measured depth, shallower than declared",
        "caps_none": "verified declared bores relabelled caps none (open at the far end)",
        "caps_one": "verified declared bores relabelled caps one (closed within 6 LDU of their end)",
        "derived_caps_none": "derived bores open at the far end (caps none), verified",
        "derived_shortened": "derived bores shallower than their stud's walled length, verified",
    }
    out = {"what": ("What measuring every hollow-stud bore against the "
                    "part's full geometry did, per distinct part (rules.md 1.7, how a bore is "
                    "measured)")}
    for k, w in what.items():
        parts = sorted(key for key, lst in meas.items() if key in keyset and any(x[1] == k for x in lst))
        snaps = sum(1 for key, lst in meas.items() if key in keyset for x in lst if x[1] == k)
        out[k] = {"what": w, "snaps": snaps, "parts": len(parts), "examples": parts[:8]}
    return out


# ---------------------------------------------------------------------------
# what still ships unverified, counted, for the manifest.
# ---------------------------------------------------------------------------

def _near(x, t):
    return abs(x - t) <= 0.01


def colour_variant_of(key):
    """the release name of the part `key` is a colour variant of,
    or None. A `Physical_Colour` file with exactly one type-1 line (e.g.
    3005741, "~_Plate 1 x 1 Round Trans Red", one reference to 4073, which
    is moved to 6141; the target is resolved like any redirect) is the
    same physical part as its target, drawn in a fixed colour; a patterned
    `Physical_Colour` part (6141p01, nine type-1 lines) is not."""
    bare = key.replace("__", "/")
    lines = _ref_file_lines(bare)
    if "Physical_Colour" not in _org_line(lines):
        return None
    one = _single_type1(lines)
    if one is None:
        return None
    final, _chain, _rel = resolve_ref(_strip_dat(one[1]))  # 3005741 -> 4073 -> 6141
    return release_name(final if final is not None else _strip_dat(one[1]))


def distinct_part_keys(part_files):
    """the part-file keys that count as distinct parts: every key
    except a colour variant (`colour_variant_of`), which is counted with its
    target, never again on its own."""
    return sorted(k for k in part_files if colour_variant_of(k) is None)


def known_limitations(part_files, duplo_scala=None, stud2a=None, bore_meas=None, occupied=None,
                      out_of_scope=None):
    """Counts of real stud-like shapes that ship `verified: false`, by
    class, with a few example refs each ("list what still ships
    unverified in the manifest as a known v0.x limitation, with counts").
    counted per distinct part (`distinct_part_keys`), so a
    colour variant of 6141 does not count 6141's stud again."""
    classes = {
        "unverified_single_r64_males": (
            "male cyl, exactly R 6 4, not verified: hand-declared studs with no primitive id "
            "that do not sit on a stud-family primitive placement (e.g. truncated studs "
            "drawn from generic cylinder primitives)"),
        "unverified_composite_males_with_r64": (
            "male cyl with more than one section, one of them R 6 4 (6141/4073 Plate 1 x 1 "
            "Round: [R 10 3, R 6 4]): verified is one flag per shape, so a composite is not "
            "verified even where its R 6 4 section is a real stud. Since 0.1.1 a two-section, "
            "not centred composite whose R 6 4 section spans a stud primitive exactly (the 6141 "
            "family) carries that stud as a separate derived snap, verified (rules.md 1.7 item "
            "1); the composite shape itself still ships unverified and is still counted here. "
            "stud_verified_beside counts those; the rest (centred Technic pins such as 4274, and "
            "longer profiles: hilts, bottles, a telescope) still have no verified stud"),
        "unverified_composite_females_r6_or_s6_first": (
            "female cyl with more than one section, the first R 6 or S 6 (4733's underside "
            "[S 6 20, R 4 8]): not the plain single-section anti-stud the rule verifies"),
    }
    acc = {k: {"snaps": 0, "parts": set()} for k in classes}
    keys = distinct_part_keys(part_files)
    for key in keys:
        part = part_files[key]
        for snap in part["snaps"]:
            sh = part["shapes"][snap[0]]
            if sh["kind"] != "cyl" or sh["verified"] or not sh["secs"]:
                continue
            secs = sh["secs"]
            r64 = [_fam(v) == "R" and _near(r, 6.0) and _near(l, 4.0) for (v, r, l) in secs]
            cls = None
            if sh["gender"] == "M" and len(secs) == 1 and r64[0]:
                cls = "unverified_single_r64_males"
            elif sh["gender"] == "M" and len(secs) > 1 and any(r64):
                cls = "unverified_composite_males_with_r64"
            elif (sh["gender"] == "F" and len(secs) > 1 and _fam(secs[0][0]) in ("R", "S")
                  and _near(secs[0][1], 6.0)):
                cls = "unverified_composite_females_r6_or_s6_first"
            if cls:
                acc[cls]["snaps"] += 1
                acc[cls]["parts"].add(key)
    out = {}
    for k, what in classes.items():
        parts = sorted(acc[k]["parts"])
        ex = [p for p in ("6141", "4733", "3665a", "4215a") if p in acc[k]["parts"]]
        ex += [p for p in parts if p not in ex][: max(0, 8 - len(ex))]
        out[k] = {"what": what, "snaps": acc[k]["snaps"], "parts": len(parts), "examples": ex}
    # 0.1.1: the composite males of this class whose stud ships as a
    # verified single-section snap beside them (a verified R 6 4 male of the
    # part at the composite's R 6 4 section base, on its axis): since 0.1.1
    # the 6141 family, by derivation; a few carried one in 0.1.0 already.
    beside = {"snaps": 0, "parts": set()}
    for key in keys:
        part = part_files[key]
        for snap in part["snaps"]:
            sh = part["shapes"][snap[0]]
            if (sh["kind"] != "cyl" or sh["gender"] != "M" or sh["verified"] or not sh["secs"]
                    or len(sh["secs"]) < 2 or sh["center"]):
                continue
            if _composite_stud_is_derived_beside(part, snap):
                beside["snaps"] += 1
                beside["parts"].add(key)
    bex = [p for p in ("6141",) if p in beside["parts"]]
    bex += [p for p in sorted(beside["parts"]) if p not in bex][:7]
    out["unverified_composite_males_with_r64"]["stud_verified_beside"] = {
        "what": ("composites of this class whose R 6 4 section also has a verified "
                 "single-section R 6 4 stud of the same part at the same place and axis: since "
                 "0.1.1 the 6141 family, whose stud the engine derives (rules.md 1.7 item 1); the "
                 "count includes composites that already carried such a stud in 0.1.0"),
        "snaps": beside["snaps"], "parts": len(beside["parts"]), "examples": bex}
    out["hollow_stud_bores_unverified"] = _hollow_stud_bore_limits(
        stud2a or {}, set(keys) - set((duplo_scala or {}).keys()))
    out["hollow_stud_bores_measured"] = _bore_measurement_summary(bore_meas or {}, set(keys))
    out["occupied_joints_in_shortcuts"] = _occupied_joint_limits(occupied or {}, set(keys))
    out["counted"] = (
        "per distinct part: a Physical_Colour file with a single type-1 line (a colour "
        "variant) is counted with the part it draws, never again on its own")
    # a known limit, not fixed: three System parts whose title
    # names a Scala print or base after "with" are held unverified (the safe
    # direction). Since they are the only parts the hold keeps:
    # Duplo and Scala parts themselves are not in the release (out_of_scope).
    keyset = set(keys)
    held = {}
    for key, (_family, descs) in sorted((duplo_scala or {}).items()):
        if key in keyset:
            held[key] = descs
    stray = {"4150pf1": "Tile 2 x 2 Round with Scala Red Flower and Blue Center Pattern",
             "4150pf2": "Tile 2 x 2 Round with Scala Flower Pattern",
             "33286": "Brick 1 x 1 x 2/3 Round with Scala Base"}
    stray_here = {k: held[k] for k in stray if k in held}
    out["title_match_holds_system_parts"] = {
        "what": ("System parts whose LDraw title names a Scala print or base after \"with\": "
                 "they stay in the release (they are not Scala parts), and the title hold "
                 "still ships their real stud snaps unverified (safe direction; 4150 and "
                 "4150pf3, the same tile, stay verified) until the project rules otherwise"),
        "parts": sorted(stray_here),
        "snaps": sum(len(v) for v in stray_here.values()),
        "titles": {k: stray[k] for k in sorted(stray_here)},
    }
    oos = out_of_scope or _zero_counts()
    out["out_of_scope"] = {
        "what": ("Duplo, Scala and Quatro (scope decisions of the project) are "
                 "out of the engine's scope and are "
                 "not in this release: no index key, no part file, for any part whose LDraw "
                 "title names Duplo, Quatro or Scala as itself (not only after \"with\"), any other "
                 "maker's part keyworded Duplo, Quatro or Scala (the Hubelino marble run), any subpart "
                 "every user of which is out (one a kept part uses stays), the three Scala-line parts "
                 "named in an explicit evidence table (271, 6923, 6934; their LDraw titles "
                 "do not say Scala, their headers carry the keyword), and any redirect or "
                 "alias to one. A placement of such "
                 "a ref is refused like any ref absent from the index (rules.md section 4). "
                 "Counted as removed by this build"),
        "Duplo": dict(oos["Duplo"]),
        "Scala": dict(oos["Scala"]),
        "Quatro": dict(oos["Quatro"]),
    }
    kinds = {sh["kind"] for p in part_files.values() for sh in p["shapes"]}
    vkinds = {sh["kind"] for p in part_files.values() for sh in p["shapes"] if sh.get("verified")}
    out["never_verified_by_design"] = (
        "Which shapes are verified is decided by rules.md 1.7 alone (verified_note counts them). Kinds of shape with "
        f"no verified snap in this release: {', '.join(sorted(kinds - vkinds)) or 'none'}. Duplo and Scala parts are "
        "not in the release at all (out_of_scope), nor are Quatro parts")
    return out


def _snap_axis(part, snap):
    ori = snap[4] if len(snap) > 4 else part["shapes"][snap[0]]["ori"]
    return (-ori[1], -ori[4], -ori[7])


def _composite_stud_is_derived_beside(part, snap):
    """0.1.1: does `part` carry a verified single-section `R 6 4` male on
    this composite male's axis, at the base of its `R 6 4` section?"""
    sh = part["shapes"][snap[0]]
    ax = _snap_axis(part, snap)
    off = 0.0
    for (v, r, ln) in sh["secs"]:
        if _fam(v) == "R" and _near(r, 6.0) and _near(ln, 4.0):
            base = [snap[1 + n] + off * ax[n] for n in range(3)]
            for other in part["snaps"]:
                osh = part["shapes"][other[0]]
                if (osh["kind"] == "cyl" and osh["gender"] == "M" and osh["verified"]
                        and osh["secs"] and len(osh["secs"]) == 1
                        and _near(osh["secs"][0][1], 6.0) and _near(osh["secs"][0][2], 4.0)
                        and sum((other[1 + n] - base[n]) ** 2 for n in range(3)) ** 0.5 <= 0.01
                        and sum(a * b for a, b in zip(_snap_axis(part, other), ax)) >= 0.99):
                    return True
        off += ln
    return False


_BORE_REASONS = {
    "covered": (
        "a female the part declares covers the bore but is not read as it, or is read and "
        "refused (rules.md 1.7 item 3): a composite (4070's front hollow stud, inside its "
        "[R 4 8, S 6 12] headlight channel; 3062b's top stud, inside its [R 6 20, R 4 8] "
        "underside channel), a centred through-hole (4733's side studs, R 4 28), a through-bore "
        "that runs on past its stud (89678's R 4 24 through a Technic pin; 3661's R 4 7), or a "
        "bore declared elsewhere than the tip (the 3665 family from the stud's base, a "
        "through-hole from below). The engine derives no second bore where one is declared, so a pin "
        "in such a stud is a real contact 0.1.1 does not verify"),
    "no_stud": (
        "the stud itself is not a verified stud the part states (rules.md 1.7 items 2 to 4): "
        "the shadow library cleared it (e.g. to redeclare it as part of a longer shape), or the "
        "part's stud there is one the engine derives (a fallback stud: 60636, 60636p03, s__60636s01, "
        "s__2557s01, s__6051s01), whose bore 0.1.1 does not read"),
    "filled": "a male of the part lies in the bore (a bar or a whip), so it is not open",
    "blocked": (
        "the part's own geometry fills the bore (a surface within 3.6 LDU of its axis less than "
        "1.0 LDU deep, rules.md 1.7's measurement): 189c01's metal contact tubes, 30346's and "
        "71613's lens, parts with no snap of their own"),
    "scaled": "the stud2a placement is scaled across (X or Z), so it is not a System-size bore",
}


def _hollow_stud_bore_limits(stud2a, keyset):
    """0.1.1: per distinct part, the `stud2a.dat` hollow studs whose bore ships
    no verified female, by reason (`conn.stud2a_bore_outcomes`), and, for
    the record, how many are verified."""
    out = {"what": (
        "hollow studs drawn with stud2a.dat whose R 4 bore ships no verified female. The "
        "shadow library declares the bore for stud2.dat but leaves it to each part for "
        "stud2a.dat; since 0.1.1 the engine derives it, or reads the part's own declaration at the "
        "tip, as rules.md 1.7 items 1 and 3 state. Counted per stud2a placement, per distinct "
        "part (the System parts the Scala title hold keeps are not repeated here)"),
        "verified": {"derived": 0, "declared": 0}}
    per = {}
    for key, outcomes in stud2a.items():
        if key not in keyset:
            continue
        for oc in outcomes:
            if oc in ("derived", "declared"):
                out["verified"][oc] += 1
            else:
                per.setdefault(oc, {"studs": 0, "parts": set()})
                per[oc]["studs"] += 1
                per[oc]["parts"].add(key)
    for oc, why in _BORE_REASONS.items():
        got = per.get(oc, {"studs": 0, "parts": set()})
        parts = sorted(got["parts"])
        ex = [p for p in ("4070", "3062b", "4733", "3665a", "89678", "4274", "60636", "79435",
                          "189c01", "30346") if p in got["parts"]]
        ex += [p for p in parts if p not in ex][: max(0, 8 - len(ex))]
        out[oc] = {"what": why, "studs": got["studs"], "parts": len(parts), "examples": ex}
    return out


def verified_counts(part_files):
    m = f = 0
    for part in part_files.values():
        for snap in part["snaps"]:
            sh = part["shapes"][snap[0]]
            if sh["verified"]:
                if sh["gender"] == "M":
                    m += 1
                elif sh["gender"] == "F":
                    f += 1
    return {"M": m, "F": f}


# ---------------------------------------------------------------------------
# Manifest metadata and ATTRIBUTION.md.
# ---------------------------------------------------------------------------

def _provenance():
    from . import provenance
    return provenance


def _package_commit(repo_dir):
    """the commit of the package's own checkout, never that of a repository it is merely installed inside"""
    return _provenance().package_commit(repo_dir)


def _shadow_identity(shadow_root):
    """What identifies the shadow library a release was cut from: a hash of its files' content
    (`provenance.tree_hash`, the same for two unpackings of one download whatever their dates), their number, and
    the git commit only when the folder is the top level of its own git checkout (null otherwise; `git_dirty` says
    whether that checkout had uncommitted changes)."""
    prov = _provenance()
    digest, n = prov.tree_hash(shadow_root)
    sha, dirty = prov.git_top_commit(shadow_root)
    out = {"content_sha256": digest, "files": n, "git_commit": sha}
    if sha:
        out["git_dirty"] = dirty
    return out


def _ldraw_release(ldraw_root):
    """the newest `!LDRAW_ORG ... UPDATE YYYY-MM` across
    `parts/` (with `parts/s/`) and `p/` (with `p/48/`, `p/8/`), as
    `YYYY-MM`. Not `LDConfig.ldr`'s own date, which can be older than the newest parts the library holds."""
    newest = ""
    for sub in ("parts", os.path.join("parts", "s"), "p", os.path.join("p", "48"), os.path.join("p", "8")):
        d = os.path.join(ldraw_root, sub)
        if not os.path.isdir(d):
            continue
        for fn in os.listdir(d):
            if not fn.lower().endswith(".dat"):
                continue
            try:
                lines = ldraw._lines(os.path.join(d, fn))
            except OSError:
                continue
            for ln in lines[:30]:
                if "!LDRAW_ORG" in ln:
                    if "UPDATE" in ln:
                        upd = ln.split("UPDATE", 1)[1].strip()[:7]
                        if len(upd) == 7 and upd > newest:
                            newest = upd
                    break
    return newest or "unknown"


ATTRIBUTION_TEMPLATE = """# Attribution

This release is derived data, licensed under the Creative Commons
Attribution-ShareAlike 4.0 International licence (CC-BY-SA-4.0):
https://creativecommons.org/licenses/by-sa/4.0/legalcode
(summary: https://creativecommons.org/licenses/by-sa/4.0/). A copy or an
adaptation of this release is shared under the same licence, with this
attribution kept and the changes made stated.

## Licensor

- This release, and the project's own contribution to it (the corrections,
  the rows the engine derives, the rule text `rules.md`, the test vectors
  `vectors.json` and the manifest), is made by the skridtvis project.
  Copyright 2026 WLWYB Global Kft.
- It is licensed under CC BY-SA 4.0 by that holder for the project's own
  contribution, and passed on under the same licence for the material of the
  sources below, whose creators keep their own copyright.

## Disclaimer of warranties

This release, and the material of every source below, is offered as-is and
as-available, without warranties of any kind, as section 5 (Disclaimer of
Warranties and Limitation of Liability) of the CC BY-SA 4.0 legal code says
(https://creativecommons.org/licenses/by-sa/4.0/legalcode#s5); a copy of this
release keeps this notice. Its connector rows describe how parts are meant to
join; they are not a safety or strength assessment.

## Sources

## LDCad Shadow Library

- Creator: Roland Melkert and contributors. Copyright (c) Roland Melkert and
  contributors.
- Work: the LDCad Shadow Library, https://github.com/RolandMelkert/LDCadShadowLibrary
- Licence: CC BY-SA 4.0, https://creativecommons.org/licenses/by-sa/4.0/
- The copy this release was cut from: the manifest's `shadow_library` (a
  hash of its files' content, and its git commit when it was cut from a git
  checkout).
- Changes made: the library's `!LDCAD SNAP_*` meta lines (on a part's own
  shadow file or inherited through its LDraw subfile tree) are parsed and
  re-expressed in this release's own JSON schema, one shape per row; those
  rows carry `source` `shadow`. The engine's own rows listed under "What the
  engine derived itself" below are built beside them. A correction file may
  copy a shadow row, or write its row in a shadow row's values (its note
  says which); those rows carry `ldcad` true, whatever their `source`, and
  are the library's content too. No other content of the library is
  included.

## LDraw Parts Library

- Creator: LDraw.org and the part authors and contributors each part file
  names. They are credited by reference: each part file names its author on
  its `0 Author:` line and its later contributors on its `0 !HISTORY` lines,
  in the LDraw update the manifest's `ldraw_release` names, and this release
  names no one in their place. A copy of this release keeps this reference.
  The parts whose own geometry a row of this release was measured or derived
  from are the parts listed at the end of this file and the parts whose rows
  carry `source` `patch:hand`.
- Work: the LDraw.org Parts Library, https://library.ldraw.org/ (see also
  https://www.ldraw.org/).
- Licence: each part file carries its own licence line, CC BY 2.0
  (https://creativecommons.org/licenses/by/2.0/) or CC BY 4.0
  (https://creativecommons.org/licenses/by/4.0/).
- The library update this release was cut from: the manifest's
  `ldraw_release`.
- Used for: the part index (every ref under `parts/` and `parts/s/`), a
  part's own subfile tree (to inherit a child's shadow-declared snaps up
  through scale/mirror-aware transforms), moved-to redirects (`~Moved to`
  titles) and alias files (`=` titles, `Part Alias` / `Shortcut Alias`), the
  primitive placements the derivations below read, and a part's own geometry
  where a row is measured or read from it (the clear depth of a hollow-stud
  bore, and the rows a hand correction wrote from the meshes, `source`
  `patch:hand`).
- Changes made: the rows whose `source` is `derived`, and the measured rows
  above, are derived from the part files' content, so they are a
  modification of it; they are measurements and positions, never a copy of a
  part file, a mesh or a triangle, none of which is included.
{sets_section}
## Trademarks

LDraw(TM) is a trademark owned and licensed by the Estate of James Jessiman.
LEGO(R) is a trademark of the LEGO Group of companies which does not sponsor,
authorize or endorse this project. DUPLO, TECHNIC, QUATRO, SCALA and the
other LEGO Group names used to describe parts are trademarks of the LEGO
Group. Hubelino is a trademark of its owner. This project is not affiliated
with, sponsored or endorsed by the LEGO Group, LDraw.org, or the author of
LDCad and the LDCad Shadow Library.

## What the engine derived itself

Five derivations produce snaps that no Shadow Library meta line states.
Each shape in the per-part JSON names its own `source` (rules.md
section 6): `derived` marks these, `shadow` the Shadow Library's own rows,
and `override`, `patch:<tag>` and `sets` the corrections. The parts that
carry at least one derived snap are also listed at the end of this file.

1. **Underside tubes**. The open-tube
   primitives `stud4.dat`, `stud4a.dat` and `stud18a.dat` carry no female
   snap of their own in the Shadow Library: `stud4.dat`'s own `SNAP_CYL`
   is commented out there (its note: "Needs multi matching feature to
   prevent unwanted snapping when combined with e.g. plates"),
   `stud4a.dat` has no snap meta, and `stud18a.dat` states only a live
   MALE, `SNAP_CYL [gender=M] [caps=one] [secs=R 7 2 _L 8 2]` (the tube's
   outside). Where no existing female already covers the cavity, the engine
   derives one female `cyl` snap, `R 6`, per tube instance, its length the
   primitive's 4 LDU scaled by the Y scale of its own reference chain.
   A tube scaled across (its X and Z scale unequal beyond 2 percent, or
   its bore not of radius 6 within 1.0 LDU; the only ones in the LDraw
   library are in Duplo parts, which are not in this release) is not an
   anti-stud and derives nothing.
   Other tube primitives do carry a live female in the Shadow Library and
   are not derived: `stud4o.dat`, `stud4od.dat` and `stud16.dat` declare
   `SNAP_CYL [ID=aStud] [gender=F] [caps=A] [secs=R 6 4]`.
2. **Fallback studs and anti-studs** (the geometric fallback). A part for
   which the Shadow Library and inheritance give nothing at all gets one
   `R 6` snap per upward-facing stud primitive (male, the System top-stud
   primitives `stud.dat`, `stud2.dat`, `stud2a.dat` and their family) or
   open-tube primitive (female: `stud4.dat`, `stud4a.dat`, `stud18a.dat`
   only) found in its tree, its length the primitive's 4 LDU scaled by
   the Y scale of its reference chain; a female only where the tube is of
   System size, as in item 1.
3. **Hollow-stud bores**. The Shadow Library declares the bore of
   `stud2.dat` (`SNAP_CYL [ID=studO] [gender=F] [caps=one] [secs=R 4 4]
   [pos=0 -4 0] [ori=1 0 0 0 -1 0 0 0 -1]`) and, by its own note, leaves
   the bore of `stud2a.dat` to each part. At every `stud2a.dat` placement of
   System size whose stud the part itself keeps as a stud, whose bore holds
   none of the part's own males, which the part's own geometry (every
   triangle and quad of its subfile tree) leaves clear at least 1.0 LDU
   deep, and which no female of the part already covers, the engine derives that
   same bore: one female `cyl` snap, `R 4`, at the stud's tip, pointing in,
   its length the measured clear depth, never more than the primitive's
   4 LDU scaled by the Y scale of its reference chain, `caps=none` when it
   is open at its far end (rules.md 1.7, how a bore is measured).
   The same measurement decides whether a hollow-stud
   bore the Shadow Library declares is verified, at what depth and with
   which `caps`; that is a reading of declared data, not a derivation.
4. **The stud of a two-section composite male**. Where a part's
   own shadow declares a stud together with the body under it as one shape
   (6141's `[R 10 3, R 6 4]`) and the stud section spans a stud primitive's
   placement exactly, the engine derives the stud as its own male snap, `R 6 4`.
5. **A named composite's anti-stud section**. For the one
   composite shape the engine has checked by hand (4070's `[R 4 8, S 6 12]`),
   the `S 6 12` end section, the brick's back opening, is derived as its
   own female snap from the mouth inward, in the eight files of the 4070
   family only (keyed by part, never by profile).

Nothing else in this release is the engine's own invention.

## Generated

version {version}, {created}

## Parts carrying engine-derived snaps

{n_derived} part files (release names):

```
{derived}
```
"""


SETS_SECTION = """
## LDraw Official Model Repository

- Creator: the model authors each model file names on its `0 Author:` line,
  listed with their files in `omr-models.json` beside this file (the credit
  list of the models the `sets` rows were read from).
- Work: the LDraw.org Official Model Repository, https://library.ldraw.org/omr
- Licence: each model file carries its own licence line, CC BY 2.0
  (https://creativecommons.org/licenses/by/2.0/) or CC BY 4.0
  (https://creativecommons.org/licenses/by/4.0/).
- The material read from those models in this release is every shape whose
  `source` is `sets`, with the seats and turns those shapes carry (the poses
  in which the models seat one part in another). No other `source` carries
  material read from them.
- Changes made: an aggregation of part-pair relative poses read from the
  models. No model file and no placement list of a model is included.
"""

OMR_CREDITS = "omr-models.json"


def has_sets(part_files):
    """does the cut hold a shape whose `source` is `sets` (material read from models of the LDraw Official Model Repository)? Read from the part files."""
    from .conn_release_files import has_sets as _has
    return _has(part_files)


def copy_credits(skridtvis_repo, release_dir):
    """The credit list of the models the `sets` rows were read from (skridtvis/data/omr-models.json) goes into a release
    that holds such rows (`has_sets`), beside ATTRIBUTION.md, which names it. Such a cut cannot be made without the list; a cut
    without set material neither needs nor writes it."""
    src = os.path.join(skridtvis_repo, "skridtvis", "data", OMR_CREDITS)
    if not os.path.isfile(src):
        raise FileNotFoundError(f"the cut holds shapes whose source is sets, and the credit list of the models those rows were read from "
                                f"is missing: {src}")
    shutil.copyfile(src, os.path.join(release_dir, OMR_CREDITS))


def write_attribution(path, version, created, derived_parts=(), sets=False):
    """ATTRIBUTION.md; the set-model section only when `sets` (the cut holds shapes whose source is `sets`)."""
    derived = list(derived_parts)
    lines = []
    for i in range(0, len(derived), 10):
        lines.append(", ".join(derived[i:i + 10]))
    with open(path, "w", encoding="utf-8") as f:
        f.write(ATTRIBUTION_TEMPLATE.format(version=version, created=created,
                                            n_derived=len(derived),
                                            derived="\n".join(lines) if lines else "(none)",
                                            sets_section=SETS_SECTION if sets else ""))


VERIFIED_RULE = (
    "One rule decides `verified` on every shape: rules.md 1.7 (shipped beside this manifest), with the sections it "
    "names. This manifest does not restate it; verified_note counts what it verified in this release.")


def verified_note(part_files):
    """The manifest's sentence on what is verified, computed from the part files of this cut, so its numbers are
    the manifest's own counts (`conn_release_files.recount`)."""
    from .conn_release_files import recount
    rc = recount({}, part_files)
    v = rc["counts_by_word"]["verified_snaps_by_word"]
    total = sum(v.values())
    by_source, by_kind = {}, {}
    pin_axle = {}
    for key, part in part_files.items():
        for snap in part["snaps"]:
            sh = part["shapes"][snap[0]]
            if not sh.get("verified"):
                continue
            by_source[sh.get("source", "?")] = by_source.get(sh.get("source", "?"), 0) + 1
            by_kind[sh["kind"]] = by_kind.get(sh["kind"], 0) + 1
            if sh.get("word") in ("pin", "axle"):
                pin_axle.setdefault(key, set()).add(sh["word"] + (" hole" if sh.get("gender") == "F" else ""))

    def table(d):
        return ", ".join(f"{k} {d[k]}" for k in sorted(d)) or "none"
    pa = "; ".join(f"{k} ({', '.join(sorted(pin_axle[k]))})" for k in sorted(pin_axle, key=lambda k: (len(k), k)))
    unverified_kinds = sorted({sh["kind"] for p in part_files.values() for sh in p["shapes"]} - set(by_kind))
    return (
        "`verified` is decided by rules.md 1.7 (verified_rule); this note restates no part of it. In this release "
        f"{total} snaps are verified ({rc['verified_counts']['M']} male, {rc['verified_counts']['F']} female): by "
        f"word {table(v)}; by kind {table(by_kind)}; by source {table(by_source)}. Kinds with no verified snap: "
        f"{', '.join(unverified_kinds) or 'none'}. The parts carrying a verified pin or axle row: {pa or 'none'}. "
        "These counts are counts_by_word.verified_snaps_by_word and verified_counts, computed from the part files; "
        "they count snaps (a shape placed twice on one part counts twice), not parts and not shapes. Every other "
        "snap ships verified false. vectors.json carries, per word, placements the engine joins and placements it "
        "refuses, captured from the engine's own answers at the cut.")


def word_manifest(part_files):
    """What 0.2.0's manifest adds. Counts by word, by source and by licence
    basis (snaps, not shapes), the seven words and the eighth, the turn rules, the verified statement per word,
    and the list of hand correction files the release carries."""
    from . import conn_kinds
    by_word = {w: 0 for w in conn_kinds.WORDS}
    by_word_parts = {w: 0 for w in conn_kinds.WORDS}
    by_source = {}
    ldcad = {"true": 0, "false": 0}
    verified_by_word = {w: 0 for w in conn_kinds.WORDS}
    turn_rules = {}
    patches = {}
    for key, part in part_files.items():
        seen = set()
        for snap in part["snaps"]:
            sh = part["shapes"][snap[0]]
            w = sh.get("word", "other")
            by_word[w] += 1
            seen.add(w)
            by_source[sh.get("source", "?")] = by_source.get(sh.get("source", "?"), 0) + 1
            ldcad["true" if sh.get("ldcad", True) else "false"] += 1
            if sh.get("verified"):
                verified_by_word[w] += 1
            r = (sh.get("turn") or {}).get("rule", "?")
            turn_rules.setdefault(w, {})
            turn_rules[w][r] = turn_rules[w].get(r, 0) + 1
        for w in seen:
            by_word_parts[w] += 1
        if part.get("patch"):
            pi = part["patch"]
            patches[key] = {"file": pi["file"], "rounds": pi["rounds"], "sets": pi["sets"],
                            "added": pi["added"], "dropped": pi["dropped"]}
    return {
        "contract_revision": "7",
        "words": {w: conn_kinds.WORD_NOTES[w] for w in conn_kinds.WORDS},
        "counts_by_word": {"snaps_by_word": by_word, "parts_by_word": by_word_parts,
                      "snaps_by_source": dict(sorted(by_source.items())), "snaps_ldcad": ldcad,
                      "verified_snaps_by_word": verified_by_word, "turn_rules_by_word": turn_rules},
        "verified_words": sorted(w for w, n in verified_by_word.items() if n),
        "verified_note": verified_note(part_files),
        "engine_checked_words": ["stud", "bar", "clip", "pin", "axle", "hinge", "ball"],
        "licence_rows": (
            "Every shape carries `licence` (CC-BY-SA-4.0 for every row) and `ldcad` (true when LDCad Shadow "
            "Library data is under the row: every `shadow` row, every `derived` row (a twin copies a shadow row's "
            "sections; tubes and bores are deduplicated against shadow rows), and the correction rows copied from a "
            "shadow row or written in its values). A pure patch, override or sets row (`ldcad` false) is the "
            "engine's own reading of LDraw geometry (CC BY 2.0 or CC BY 4.0, as each part file says) or of models "
            "of the LDraw Official Model Repository; it ships under CC-BY-SA-4.0, the release's one licence."),
        "sources": {
            "shadow": "the LDCad shadow library, inherited rows included",
            "derived": "the engine's own rows derived at the named part (tubes, hollow-stud bores, stud and section twins)",
            "override": "a full hand override (conn_overrides/<part>.json): the part had no usable data",
            "patch:<tag>": "an add row of a hand correction file (conn_overrides/<part>.patch.json), <tag> is hand "
                           "(written by hand from the LDraw meshes, measured or read: the part's own, or the part "
                           "placed against other parts; or from a shadow row it copies, then `ldcad` true; the file's note says which) or scan "
                           "(tools/conn_gap_scan.py)",
            "sets": "an add row the user built with the mining tools in tools/ from models of the LDraw Official Model "
                    "Repository: the models' pose, "
                    "checked with the solid test",
        },
        "turn_rules": {
            "free": "turns freely about the row's axis",
            "steps": "turns about the axis in steps of `step` degrees (an axle or axle hole: 90)",
            "detents": "turns freely but clicks at multiples of `step` degrees (a click hinge, 22.5, an outside "
                       "figure); within `held_within` degrees of one the joint is held (rules.md 7)",
            "turns": "sits only at the listed relative turns (a pane in its frame, read from the sets)",
            "ball": "turns every way about the point (a ball joint)",
            "fixed": "(a pair answer, rules.md 7: two or more joints off one axis hold the pair)",
        },
        "patches": dict(sorted(patches.items())),
    }


class DuplicateRows(ValueError):
    """The cut holds correction rows equal to a row their part already has (a correction the library has since
    made itself, now stale). The cut refuses; the rows are in `rows`."""

    def __init__(self, rows):
        self.rows = rows
        super().__init__(f"refused: {len(rows)} correction row(s) repeat a row their part already has; "
                         "remove them from the correction files")


def _row_text(c):
    return (f"{getattr(c, 'kind', '?')} {getattr(c, 'gender', '?')} at "
            f"{[round(v, 3) for v in getattr(c, 'pos', ())]} {getattr(c, 'secs', '')}")


def duplicate_rows_in(index):
    """conn.duplicate_rows() narrowed to the parts this cut holds (`index`, release names)."""
    return [d for d in conn.duplicate_rows() if release_name(d[0]) in index]


def cut_provenance(skridtvis_repo, shadow_root, ldraw_root):
    """What a cut was made from. `skridtvis_commit` is the commit of the package's own git checkout, null when the
    package was not cut from one (`skridtvis_tree_dirty` then absent); `skridtvis_source` hashes the package's files either
    way; `shadow_library` identifies the shadow library by content (`_shadow_identity`)."""
    prov = _provenance()
    sha, dirty = prov.git_top_commit(skridtvis_repo)
    out = {
        "skridtvis_commit": sha,
        "skridtvis_version": prov.version(),
        "skridtvis_source": prov.source_hash(os.path.join(skridtvis_repo, "skridtvis")),
        "shadow_library": _shadow_identity(shadow_root),
        "ldraw_release": _ldraw_release(ldraw_root),
    }
    if sha:
        out["skridtvis_tree_dirty"] = dirty
    return out


def _finish(release_dir, manifest, part_files):
    """The last steps every release takes, a cut or a mini release alike: the counts the manifest states are
    recomputed from the part files (`conn_release_files.recount`, the definition the checker compares against),
    SHA256SUMS is written over every file, its hash goes into the manifest, the manifest is written, and the
    folder must then pass the checker's file checks, or nothing is published."""
    from . import conn_release_files as rf
    by_file = {f"parts/{k}.json": v for k, v in part_files.items()}
    rc = rf.recount(manifest["index"], by_file)
    if manifest.get("counts") is not None and manifest["counts"] != rc["counts"]:
        raise ValueError(f"the build's counts {manifest['counts']} differ from its part files' {rc['counts']}")
    manifest["counts"] = rc["counts"]
    manifest["verified_counts"] = rc["verified_counts"]
    manifest["verified_kinds"] = rc["verified_kinds"]
    manifest["sha256sums"] = rf.write_sums(release_dir)
    with open(os.path.join(release_dir, "manifest.json"), "w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=2, sort_keys=True)
    ok, lines = rf.check_files(release_dir)
    if not ok:
        raise ValueError("the release fails its own file checks:\n" + "\n".join(lines))


def seal(release_dir, version=None, about=None, skridtvis_repo=None, shadow_root=None, ldraw_root=None, rules_text=None,
         record_source=True):
    """Make a folder holding a manifest with an `index`, its `parts/` and a `vectors.json` (a mini release of a few
    parts, a test fixture) a whole release by the same last steps as a cut: rules.md, ATTRIBUTION.md, the set-model
    credit list when set material ships, the licence, the provenance, the counts, SHA256SUMS. The part files are read
    as they are; every shape must already carry its `source` and `licence`. `rules_text`, when given, is written as
    rules.md in place of the package's rule text (a test fixture's stand-in). `record_source` False writes
    `skridtvis_commit` and `skridtvis_source` null (a fixture that travels with the package names no build of it). Returns
    the manifest."""
    skridtvis_repo = skridtvis_repo or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    with open(os.path.join(release_dir, "manifest.json"), encoding="utf-8") as f:
        manifest = json.load(f)
    index = manifest["index"]
    part_files = {}
    for entry in index.values():
        fn = entry.get("file")
        if fn and fn not in part_files:
            with open(os.path.join(release_dir, fn), encoding="utf-8") as f:
                part_files[fn] = json.load(f)
    by_key = {fn[len("parts/"):-len(".json")]: p for fn, p in part_files.items()}
    if rules_text is None:
        shutil.copyfile(os.path.join(skridtvis_repo, "skridtvis", "conn_rules.md"), os.path.join(release_dir, "rules.md"))
    else:
        with open(os.path.join(release_dir, "rules.md"), "w", encoding="utf-8", newline="\n") as f:
            f.write(rules_text)
    sets = has_sets(by_key)
    if sets:
        copy_credits(skridtvis_repo, release_dir)
    created = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    derived = sorted(k for k, p in by_key.items() if any(sh.get("source") == "derived" for sh in p["shapes"]))
    write_attribution(os.path.join(release_dir, "ATTRIBUTION.md"), version or manifest.get("version"), created,
                      derived, sets=sets)
    manifest["version"] = version or manifest.get("version")
    manifest["created"] = created
    manifest["licence"] = CC_BY_SA
    manifest["verified_rule"] = VERIFIED_RULE
    if about:
        manifest["about"] = about
    manifest["counts"] = None
    manifest.update(cut_provenance(skridtvis_repo, shadow_root or conn.SHADOW, ldraw_root or ldraw.LIB))
    if not record_source:
        manifest.update({"skridtvis_commit": None, "skridtvis_source": None})
        manifest.pop("skridtvis_tree_dirty", None)
    if all("word" in sh for p in by_key.values() for sh in p["shapes"]):
        manifest.update(word_manifest(by_key))
    _finish(release_dir, manifest, by_key)
    return manifest


# ---------------------------------------------------------------------------
# The release build, atomic.
# ---------------------------------------------------------------------------

def build(out_dir, version="0.1.0", ldraw_root=None, shadow_root=None,
          skridtvis_repo=None, progress=None):
    """Builds the whole release tree into a fresh temp directory beside
    `out_dir`, then renames it into place. Refuses if `out_dir` already
    exists (never overwrites a cut version). Returns the manifest dict."""
    ldraw_root = ldraw_root or ldraw.LIB
    shadow_root = shadow_root or conn.SHADOW
    skridtvis_repo = skridtvis_repo or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

    if os.path.exists(out_dir):
        raise FileExistsError(f"refusing to overwrite an existing version folder: {out_dir}")
    check_explicit_family(ldraw_root)  # no inert entry in the evidence table

    parent = os.path.dirname(os.path.abspath(out_dir.rstrip(os.sep))) or "."
    os.makedirs(parent, exist_ok=True)
    tmp_dir = tempfile.mkdtemp(prefix=".conn-release-build-", dir=parent)
    try:
        os.makedirs(os.path.join(tmp_dir, "parts"), exist_ok=True)

        stats = {}
        index, part_files, counts = build_index_and_parts(ldraw_root, progress=progress, stats=stats)
        dups = duplicate_rows_in(index)
        if dups:
            raise DuplicateRows(dups)

        # refuse to write a release in which a verified
        # female of a part coincides with a male of the same part (shortcut
        # assemblies aside, where one sub-part's stud legitimately sits in
        # another's socket; and the hand-checked SELF_COINCIDENCE_EXEMPT).
        phantoms = []
        for key, part_dict in part_files.items():
            hits = self_coincident_verified_females(part_dict)
            if not hits or _is_shortcut(_strip_dat(part_dict["ref"])):
                continue
            if key in SELF_COINCIDENCE_EXEMPT and exempt_hits_ok(part_dict, hits):
                continue
            phantoms.append((key, hits))
        if phantoms:
            raise ValueError(
                "verified female coincides with a male of the same part (a phantom socket "
                f"inside the part's own stud) in {len(phantoms)} part(s): {phantoms[:20]}")

        for key, part_dict in part_files.items():
            with open(os.path.join(tmp_dir, "parts", f"{key}.json"), "w", encoding="utf-8") as f:
                json.dump(part_dict, f, indent=2, sort_keys=True)

        from . import conn_vectors
        vectors = conn_vectors.build_vectors()
        with open(os.path.join(tmp_dir, "vectors.json"), "w", encoding="utf-8") as f:
            json.dump(vectors, f, indent=2, sort_keys=True)

        rules_src = os.path.join(skridtvis_repo, "skridtvis", "conn_rules.md")
        shutil.copyfile(rules_src, os.path.join(tmp_dir, "rules.md"))
        sets = has_sets(part_files)
        if sets:
            copy_credits(skridtvis_repo, tmp_dir)

        created = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        write_attribution(os.path.join(tmp_dir, "ATTRIBUTION.md"), version, created,
                          stats.get("derived_parts", ()), sets=sets)

        manifest = {
            "version": version,
            "created": created,
            "licence": CC_BY_SA,
            "alias_of_note": (
                f"The LDraw library holds alias files: {stats.get('alias_refs', 0)} index "
                "entries are `=`-titled `Part Alias` or `Shortcut Alias` files with a single "
                "identity type-1 line, recorded as alias_of (the target's release name) and "
                "pointing at the target's file; "
                f"{stats.get('moved_refs', 0)} entries are `~Moved to` redirects, recorded as "
                "moved_to. Both resolve transitively; a redirect's target is read from the "
                "redirect file's own type-1 line. A redirect whose target is not a ref of this "
                f"release ({stats.get('redirects_outside', 0)} here) has file null and a reason."
            ),
            "verified_rule": VERIFIED_RULE,
            "known_limitations": known_limitations(part_files, stats.get("duplo_scala"),
                                                   stats.get("stud2a"),
                                                   stats.get("bore_measurements"),
                                                   stats.get("occupied_joints"),
                                                   stats.get("out_of_scope")),
            "counts": counts,
            "index": index,
        }
        manifest.update(cut_provenance(skridtvis_repo, shadow_root, ldraw_root))
        if C6_FIELDS[0]:
            manifest.update(word_manifest(part_files))
        _finish(tmp_dir, manifest, part_files)

        os.rename(tmp_dir, out_dir)
    except BaseException:
        shutil.rmtree(tmp_dir, ignore_errors=True)
        raise
    return manifest


# ---------------------------------------------------------------------------
# CLI: python3 -m skridtvis conn release OUT_DIR [--version V] [--check DIR]
# ---------------------------------------------------------------------------

def _cli_release(argv):
    ap = argparse.ArgumentParser(prog="skridtvis conn release")
    ap.add_argument("out_dir", nargs="?", help="the release folder to build")
    ap.add_argument("--version", default=None, help="the release's version (default: the package's own version)")
    ap.add_argument("--check", metavar="DIR", default=None,
                     help="reload a release from DIR (JSON only) and run every vector")
    ap.add_argument("--quiet", action="store_true")
    ap.add_argument("--jobs", type=int, default=1,
                    help="warm the per-part connection cache in N worker processes first (the build itself is "
                         "unchanged and single-process)")
    args = ap.parse_args(argv)

    if args.check:
        from . import conn_release_check
        return conn_release_check.run_cli(args.check, "skridtvis conn release --check")

    if not args.out_dir:
        print("skridtvis conn release: OUT_DIR is required (or pass --check DIR)", file=sys.stderr)
        return 2

    def progress(i, total):
        if not args.quiet:
            print(f"  ...{i}/{total} refs", file=sys.stderr)

    if args.jobs > 1 and args.out_dir and not os.path.exists(args.out_dir):
        warm(args.jobs)
    try:
        manifest = build(args.out_dir, version=args.version or _provenance().version(), progress=progress)
    except FileExistsError as e:
        print(f"skridtvis conn release: {e}", file=sys.stderr)
        return 2
    except DuplicateRows as e:
        for part, row, twin in e.rows:
            print(f"skridtvis conn release: {part}: a correction row repeats a row the part already has "
                  f"({_row_text(row)}, the same as {_row_text(twin)})", file=sys.stderr)
        print(f"skridtvis conn release: {e}", file=sys.stderr)
        return 2

    counts = manifest["counts"]
    print(f"wrote {args.out_dir}")
    print(f"  version:     {manifest['version']}")
    print(f"  parts:       {counts['parts']}")
    print(f"  with_snaps:  {counts['with_snaps']}")
    print(f"  by_kind:     {counts['by_kind']}")
    return 0


def _warm_shard(args):
    refs = args
    from . import conn_kinds
    for r in refs:
        final, _c, _r = resolve_ref(_strip_dat(r))
        if final:
            conn.points(final)
            conn._derive_tube_conns(final, None)
            conn._stud_placements(final, None)
            conn._stud2a_bores(final, None)
            for c in conn.points(final):
                if conn_kinds._needs_bottom(c):
                    conn_kinds.part_bottom(final)
                    break
    return (dict(conn._cache), dict(conn._stud_place_cache), dict(conn._stud2a_cache),
            dict(conn_kinds._bottom_memo), conn.duplicate_rows())


def start_method():
    """'forkserver' where the platform has it, else 'spawn'. Never 'fork': a forked worker copies a parent that may
    hold threads and a large warm cache (several GB on a whole library), which is unsafe and multiplies memory. A
    worker started either way imports the package afresh and is handed its refs, so it warms the same parts."""
    import multiprocessing
    return "forkserver" if "forkserver" in multiprocessing.get_all_start_methods() else "spawn"


def warm(jobs, refs=None):
    """Fill conn's per-part caches (and the bottoms the card words need) in `jobs` worker processes, merged into
    this process, so the single-process build reads them warm. The refs are listed here and handed to the workers,
    so a worker started fresh (the spawn start method) warms the same refs as a forked one. Returns the start
    method used."""
    import multiprocessing
    from . import conn_kinds
    refs = list(_iter_ldraw_refs(ldraw.LIB) if refs is None else refs)
    method = start_method()
    ctx = multiprocessing.get_context(method)
    with ctx.Pool(jobs) as pool:
        for c1, c2, c3, b, dups in pool.map(_warm_shard, [refs[i::jobs] for i in range(jobs)]):
            # a worker read the correction files; what it found stale is the cut's to refuse
            conn._DUPLICATES.extend(d for d in dups if d not in conn._DUPLICATES)
            for k, v in c1.items():
                conn._cache.setdefault(k, v)
            for k, v in c2.items():
                conn._stud_place_cache.setdefault(k, v)
            for k, v in c3.items():
                conn._stud2a_cache.setdefault(k, v)
            for k, v in b.items():
                conn_kinds._bottom_memo.setdefault(k, v)
    return ctx.get_start_method()


def main(argv):
    return _cli_release(argv)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
