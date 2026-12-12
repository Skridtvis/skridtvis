# SPDX-License-Identifier: Apache-2.0
"""The headless check. A model file in, a JSON verdict out.

    from skridtvis.verdict import check_file
    v = check_file("model.ldr") # dict, schema "skridtvis.verdict/2"
    python3 -m skridtvis verdict model.ldr [--json] [--release DIR] [--schema 1]

No pictures, no network. Reads `.ldr` and `.mpd` (submodels flattened, their placements composed, the same walk
as `ldr_io.Model.flat`; how a file is read, and which block is the main model, is in `skridtvis/ldr_io.py`), and judges
the parts by their placements alone: an arbitrary file has no design (no ops, no cells, no joins), only parts,
colours and poses.

## Status and exit codes

Every verdict carries `status`, one of three words, and `ok`, true only for the first:

| status | when | exit code of `verdict` | first line |
|---|---|---|---|
| `ok` | no error, every part checked, no pass cut | 0 | `ok` |
| `not ok` | at least one error | 1 | `NOT OK` |
| `incomplete` | no error among what was checked, but at least one part was not checked (UNKNOWN_PART, NOT_READ) or a pass was cut | 3 | `INCOMPLETE` |

Exit code 2: the command failed or refused its input (no such file; a file with no readable part placement, such as
an empty file, plain text or binary data; two `0 FILE` blocks of one name; a submodel that places itself; a number
that does not read; more placements than the reader takes; parts that would make the pair checks work past a cap,
counted before the work is done (`_refuse_work`: parts too large or too crowded to weigh, a message that starts "not
read:"); a library folder that is not set or is not the library).
Nothing is printed on standard output then, and the reason goes to standard error.

## What a bare file can say, and how exactly

| code | severity | how it is read | exact or approximate |
|---|---|---|---|
| OVERLAP | error | the solid kernel (`skridtvis/solid.py`, voxels of the true meshes) between every pair of parts whose world boxes overlap, the same bar as the build (`solid.HIT_VOLUME`, coarse pitch); a pair joined by hinge fingers, or a seated pair (rules.md 1.10), within a per-pair allowance table, when the data carries one, is let through as the build lets it (without such a table the allowance is 0) | exact to the kernel for the coarse reading (its blind spots are in `limits`); the allowance is approximate (a bare file has no hinge angle, so the pair's largest allowance is used) |
| FAINT_OVERLAP | warning | a pair the coarse pitch reads under the bar (but not 0) and the fine pitch at `FAINT_VOLUME` or more; and, up to `FINE_CAP` pairs, a pair the coarse pitch reads 0, that no connector pair joins and where one part is off the grid | approximate: the build says SHALLOW_CROSSING (a warning) for such a pair when a joined part is in it and COLLISION when two lattice parts pass the bar at the fine pitch; a bare file cannot tell which, so it is a warning |
| FLOATING | error when no support was found for the group; warning when it stands on the floor or rests on or against another part that is held up in turn (a contact read `rests` or `unproven`, or an overlap) | groups of the connector graph (`conn.graph` over the world poses) of two parts or more, every group but the one standing piece below | exact to the connector data: a joint the data does not know splits a group |
| NOT_HELD | as FLOATING | a part with no connector pair meeting any neighbour (alone in the connector graph) | exact to the connector data |
| UNPROVEN_JOINT | warning | two parts in two different groups of the connector graph whose true meshes touch (one sits on the other within `CONTACT_TOL`, read on the meshes' own vertices, `touch.mesh_touch`) and whose contact `conn_contact` reads `unproven`: faces carrying connectors that could mate meet (or a part without connector rows sits on one), and nothing joins them. A contact inside one group is not read (it changes nothing about what holds it) | approximate: only contact along the vertical is read; side contact is not; the faces are read by boxes |
| UNKNOWN_PART | warning | a part the LDraw library does not have, a part embedded in the model file (a `0 FILE` block that declares itself a part, even one named like a library part: its own shape is not the library's, so it is not checked), a part the kernel finds no shape for, or (with `--release`) a part the release does not have: skipped, the rest is checked; the verdict is then `incomplete` | exact |
| NOT_READ | warning | a part or a pair a check could not read, with the cause: a placement matrix that is singular or not finite, or a failure of the library lookup, a file the part's shape references that the library lacks (an incomplete library), the part's connector data (a correction file that cannot be read), the overlap kernel, the contact reader or the allowance reader. The part or pair is skipped (the allowance: no allowance is given, the safe side); the verdict is then `incomplete` | exact |
| TIPS | error | the whole model's centre of mass (mesh volume as ABS) outside the hull of its floor contacts; read only when the model is one piece; a reading not made (the model in pieces, no part weighed, no floor contact found) or made without a part that could not be weighed is named in `limits` and makes the verdict `incomplete` | approximate: the model is read as one rigid body |

## Pieces and the floor

The floor is the lowest point of the whole model. Each group of the connector graph is a piece. One piece gets no
finding: the largest piece that reaches the floor (ties broken by its sorted part names and positions, never by the
order of the lines in the file). Every other piece is judged, the largest too: it stands when it reaches the floor
(a warning), it rests when one of its parts rests on, touches or overlaps a part outside it that is itself held up (a
chain of such contacts reaching a piece on the floor: two pieces off the floor that touch only each other hold each
other up no more than either holds itself) (a warning), and else no support was found for it (an error).

## Deterministic caps

No wall clock decides a result. Two passes are capped by counts of pairs, so the same file gives the same verdict on
any machine: `FINE_CAP` (pairs the coarse pitch reads 0 read again at the fine pitch) and `TOUCH_CAP` (pairs whose
meshes are read for contact). A cap that cuts a pass makes the verdict `incomplete`, says so in `notes` and in
`limits`, and a piece that would read "no support was found" only because what it rests on was not read is never an error: it
is a warning that says the contact reading was cut. `check_file(..., touch_budget=S, fine_budget=S)` adds an optional
wall-clock limit in seconds on top (a cut by it is the same `incomplete`); the command line sets none.

## Contacts that are not findings (schema 2)

Every contact between two groups is classified (`skridtvis/conn_contact.py`, rule in its docstring), and counted in
`contacts`:

- `unproven`: an UNPROVEN_JOINT, and the group rests on the other part for FLOATING and NOT_HELD (a warning).
- `rests`: one part lies on the other's face with no connector meeting (a plate on a tile, a brick on a tile). Not an
  issue of its own: it is the "rests on or against" of FLOATING and NOT_HELD (a warning, as before).
- `beside`: the two touch only side by side, or on faces no connector of either sits on. Not a finding, and it holds
  nothing up: a group whose only contacts are `beside` has no support (an error) unless a chain of contacts reaches a piece on the floor.

Schema 1 read every contact as an UNPROVEN_JOINT and every contact as holding its group up. `--schema 1`
(`check_file(..., schema=1)`) still gives that output, but for TIPS, which is an error in both schemas.

Not stated, because a bare file cannot give it: whether a hinge, clip or pin is set firm at its angle (the design's
`hold`), loads and moments on single joints, the build order, and anything the connector data does not describe (a
friction fit, a part wedged between two others). A group held only by such a fit reads FLOATING or NOT_HELD; that is
the data's gap, said, not hidden.

## Trust in the connector data

A joint holds a part whatever the trust in its data, but the verdict says which: only connectors the data marks
verified are verified data (rules.md 1.7). `unverified_joints` counts the part pairs joined only by connector pairs
that are not both verified. With --release the flag is the release's own `verified` on each snap. In the live data
the same rule is applied to each connector as the release cut applies it (`conn.is_stud_system`, a seated group,
`conn.pin_axle_verified`), with one difference: the live reading has no part's derived hollow-stud bores at hand, so a
joint on such a bore reads unverified live and verified from a release (the safe side).

Every verdict carries `limits`: the method's own blind spots (`LIMITS`), then, prefixed "this run:", what this run did
not check (parts skipped, passes cut).

## With --release DIR

The joints come from the release folder (`skridtvis/verdict_release.py`, read by `conn_release_check`, the JSON-only
reader). Still read live: the LDraw library (`SKRIDTVIS_LDRAW`: the meshes for the solid, the contact and the balance),
and the live connector data (`SKRIDTVIS_SHADOW`) for two things the release does not carry: the contact classifier
(`conn_contact`, which reads the faces' connector rows) and the allowance of a seated pair in an overlap
(rules.md 1.10). So `--release` needs
both library folders set, as the live check does, and stops with exit 2 when one is not. One rule of the engine is
not in the release reader's: the "four" edge (a stud-sized round part gripped between four studs, rules.md 1.9) is in
the rule text and the release checker's model vectors, but this reader does not apply it, so a model with one (four
1 x 1 rounds, say) reads those parts as separate pieces with --release and as joined without it.

## Codes a downstream editor may map to

A model editor with its own build gate can map these codes onto its own:

| gate code | here | why |
|---|---|---|
| OVERLAP | OVERLAP | the same question; this check reads solid in solid by volume (voxels of the true meshes, 1 LDU), an editor may read it by depth at 1.5 LDU. A pair is never waved through because a connector joins it |
| SEPARATE_PIECES | FLOATING (groups of two parts or more) and NOT_HELD (single parts) | a gate counts every piece but one; so do these two together, split by size |
| NOT_PROVEN | UNPROVEN_JOINT, UNKNOWN_PART, NOT_READ | a part absent from the data is UNKNOWN_PART; a contact the data cannot prove is UNPROVEN_JOINT (schema 2: only where connector faces meet; a part lying on a smooth face or beside another is not one); a part or pair a check failed on is NOT_READ |
| NO_BUILD_ORDER | none | not computed here either |
| codes about part supply | none | not geometry: a model check does not say |

## The output (schema skridtvis.verdict/2)

    {"schema": "skridtvis.verdict/2", "file": "model.ldr", "skridtvis_commit": null, "skridtvis_version": "...", "conn_release": {...},
     "parts": 12, "checked": 12, "pieces": 1, "joints": {"cyl": 11}, "status": "not ok", "ok": false,
     "counts": {"error": 1, "warning": 0, "note": 0},
     "contacts": {"unproven": 0, "rests": 0, "beside": 0}, "unverified_joints": 0, "limits": [...],
     "issues": [{"code": "OVERLAP", "severity": "error", "parts": [{"line": 4, "part": "3001", "colour": "4",
                 "pos": [0, -24, 0], "path": ""}, ...], "volume": 160.0, "text": "..."}],
     "seconds": 0.4}

`contacts` (schema 2 only) counts the contacts between groups by class. Volumes are given to whole LDU^3 and the
tipping margin to whole millimetres (the precision the voxel reading and the one density have). Issue order is
stable: by code (the order of `CODES`), then by the first part's line. A part is named by its line in the file
(1-based), its id, colour and world position; a part inside a submodel also carries `path` (the submodel chain) and
`via` (the lines that placed the chain).
"""
import json
import math
import os
import subprocess
import sys
import time

SCHEMA = "skridtvis.verdict/2"
SCHEMAS = {1: "skridtvis.verdict/1", 2: SCHEMA}
CODES = ("UNKNOWN_PART", "NOT_READ", "OVERLAP", "FLOATING", "NOT_HELD", "UNPROVEN_JOINT", "TIPS", "FAINT_OVERLAP")
SEVERITY_RANK = {"error": 0, "warning": 1, "note": 2}
STATUSES = ("ok", "not ok", "incomplete")
EXIT = {"ok": 0, "not ok": 1, "incomplete": 3}      # 2: the command failed or refused its input
SKIPS = ("UNKNOWN_PART", "NOT_READ")                # codes that leave a part or a pair unchecked

# Thresholds, the build's own where the build has one
CONN_TOL = 0.5          # LDU: conn.graph's own snap tolerance (the build's, `graph(tol=0.5)`), the stud tolerance
FAINT_VOLUME = 4.0      # LDU^3 at the fine pitch: the least crossing read as a shallow crossing
CONTACT_TOL = 0.5       # LDU: two meshes this near along the vertical touch
FLOOR_TOL = 0.5         # LDU: a part this near the lowest point stands on the floor
LATTICE = (10.0, 8.0)   # LDU: the half-stud grid in x and z, the plate grid in y (a lattice part's placement)
XZ_MIN = 1.0            # LDU: boxes must share this much in x and in z before a vertical contact is read
CELL_CAP = 2_000_000    # 40 LDU cells the parts' boxes fill (`mesh.cells`), counted from the boxes alone: past this a
                        # file is refused before one cell is filled (a part placed at a scale of 1,000 would fill
                        # billions); the 1,836 models of the LDraw Official Model Repository fill at most about 63,000
CROWD_CAP = 4_000_000   # pairs of parts sharing a 40 LDU cell (`mesh.crowding`): past this a file is refused before
                        # the pair checks run; the models of the LDraw Official Model Repository reach about 1.2 million
OVERLAP_WORK_CAP = 30_000_000  # samples the overlap kernel would read (`_overlap_work`): past this a file is refused
                                # before the pair checks run; the 1,836 models of the LDraw Official Model Repository
                                # reach about 6.4 million (the kernel reads about a million a second)
JOINT_WORK_CAP = 100_000_000    # connector pairs the joint reading would weigh (`_joint_work`): past this a file is
                                # refused before the pair checks run; those models reach about 45 million (the largest,
                                # 9,311 parts, about 35 s), and a few hundred bricks on one spot pass a billion
FINE_CAP = 2500         # pairs: the fine pitch on pairs the coarse one reads 0 stops after this many and says so
                        # (about 20 s on the largest model measured, the time of the wall-clock budget it replaces)
TOUCH_CAP = 2000        # pairs: the contact reading stops after this many mesh readings and says so (about 30 s)
RELEASE_REACH = 2.0     # LDU: with --release, part pairs whose boxes come this near are asked (conn's own hash reads
                        # its snaps' boxes; a snap never reaches past its part's box by more than the tolerance)
SINGULAR = 1e-9         # a placement matrix whose determinant is this near 0 places no solid part


def _hit_volume():
    from . import solid
    return solid.HIT_VOLUME


# ------------------------------------------------------------------------------------------------- provenance

def skridtvis_commit():
    """The package's git commit (short), '+dirty' when its own files differ from it; None when the package is not at
    the top of its own git checkout (an installed copy: a repository it merely sits inside is never reported)."""
    from . import provenance
    return provenance.package_commit(short=True)


def conn_release_info(release=None):
    """What connector data the verdict read: the live library (the shadow library's commit when it is a git checkout)
    or a release folder (its manifest's version)."""
    if release:
        man = os.path.join(release, "manifest.json")
        with open(man) as f:
            m = json.load(f)
        return {"source": "release", "version": m.get("version"), "dir": os.path.basename(os.path.abspath(release))}
    from . import conn
    out = {"source": "live", "version": None}
    try:
        sha = subprocess.run(["git", "-C", conn.SHADOW, "rev-parse", "--short", "HEAD"], capture_output=True,
                             text=True, timeout=10).stdout.strip()
        if sha:
            out["shadow_commit"] = sha
    except (OSError, subprocess.SubprocessError):
        pass
    return out


# ------------------------------------------------------------------------------------------------- reading

def read_model(path):
    """(model, [FlatPart], [(line, path, via)]) for a .ldr or .mpd: the flat parts exactly as `Model.flat` gives
    them, and beside each the 1-based line of its type-1 line in the file, the submodel chain, and the lines that
    placed that chain. The walk below is `Model.flat`'s own, in the same order, so the two lists line up."""
    import dataclasses
    from . import ldr_io
    m = ldr_io.Model(path)
    # names are case-insensitive: a reference written `3001.DAT` is checked as the part `3001.dat`
    flat = [fp if fp.part == ldr_io._ext_lower(fp.part) else dataclasses.replace(fp, part=ldr_io._ext_lower(fp.part))
            for fp in m.flat()]
    lines_of = {}
    for k, owner in enumerate(m._owners):
        if owner is not None:
            lines_of.setdefault(owner, []).append(k + 1)
    src = []

    def walk(name, path_, via, depth):
        nums = lines_of.get(name, [])
        for ln, no in zip(m.files[name], nums):
            t = ln.split()
            if len(t) < 15 or t[0] != "1":
                continue
            ref = " ".join(t[14:]).strip()
            if m.is_submodel(ref) and depth < 20:
                walk(ref.lower(), path_ + [ref], via + [no], depth + 1)
            else:
                src.append((no, "/".join(path_), via))

    walk(m.main.lower(), [], [], 0)
    if len(src) != len(flat):       # never expected; the lines are then unknown rather than wrong
        src = [(None, fp.path, []) for fp in flat]
    return m, flat, src


def _cause(e):
    return f"{type(e).__name__}: {e}"


def _lookup(fp):
    """(known, cause): whether the LDraw library has the part, and the cause when the lookup itself failed."""
    from . import ldraw
    try:
        canon = ldraw.canonical(fp.part)
        return ldraw._find(canon + ".dat") is not None, None
    except Exception as e:      # noqa: BLE001 - any failure is reported with its cause, never read as a fact
        return False, _cause(e)


def _shape_gaps(fp):
    """The files the part's shape references that the LDraw library does not hold (a library with files missing
    would draw the part without them, and its overlaps would go unseen); a failed reading is a gap too."""
    from . import ldraw
    try:
        return list(ldraw.missing_refs(ldraw.canonical(fp.part) + ".dat"))
    except (OSError, ValueError) as e:
        return [f"({_cause(e)})"]


def _conn_data(fp):
    """None when the part's connector data reads, else the cause (a correction file that cannot be read, say)."""
    from . import conn
    try:
        conn.points(fp.part)
    except (ValueError, OSError, KeyError, TypeError) as e:
        return _cause(e)
    return None


def _known(m, fp):
    """True when the LDraw library has the part (a failed lookup reads False; `check_file` reports its cause)."""
    return _lookup(fp)[0]


def _embedded(m, fp):
    """True for a part the model file carries itself (a `0 FILE` block that is a part, not a submodel)."""
    try:
        return bool(m._carried(fp.part))
    except (OSError, ValueError, AttributeError):
        return False


def _placed(fp):
    """None when the part's placement is usable, else why not: a matrix or position that is not finite, or a
    singular matrix (it places no solid part)."""
    vals = tuple(fp.R) + tuple(fp.pos)
    if not all(math.isfinite(float(x)) for x in vals):
        return "its placement has a number that is not finite"
    a, b, c, d, e, f, g, h, i = (float(x) for x in fp.R)
    det = a * (e * i - f * h) - b * (d * i - f * g) + c * (d * h - e * g)
    if not math.isfinite(det):
        return "its placement matrix is too large to read (its determinant is not a finite number)"
    if abs(det) < SINGULAR:
        return "its placement matrix is singular (it flattens the part)"
    return None


def _r3(v):
    return [round(float(x), 3) + 0.0 for x in v]


def _bare(part):
    p = part.replace("\\", "/")
    return p[:-4] if p.lower().endswith(".dat") else p


# ------------------------------------------------------------------------------------------------- the checks

def _boxes(flat, idx, failed=None):
    """{i: world box} of the parts `idx`; a part the kernel cannot box is left out, and with a dict `failed`,
    failed[i] is the cause."""
    from . import solid
    out = {}
    for i in idx:
        fp = flat[i]
        try:
            out[i] = solid.world_box(fp.part, fp.pos, fp.R)
        except (ValueError, OSError, KeyError) as e:
            if failed is not None:
                failed[i] = _cause(e)
            continue
    return out


def _on_lattice(fp):
    """True for a part placed as the build's lattice places one: stud up, a quarter turn about y, on the half-stud
    grid in x and z and the plate grid in y. The build reads the fine pitch only on pairs where one part is not."""
    R = fp.R
    if abs(R[4] - 1.0) > 1e-6 or any(abs(abs(v) - round(abs(v))) > 1e-6 for v in R):
        return False
    x, y, z = fp.pos
    return all(abs(c / LATTICE[k] - round(c / LATTICE[k])) < 1e-3 for k, c in ((0, x), (1, y), (0, z)))


def _overlaps(flat, boxes, joined=(), cap=None, budget=None, run=None, pairs=None):
    """[(a, b, volume, point, fine)] for pairs whose world boxes overlap: the coarse kernel, and again at the fine pitch
    a pair under the bar (but not 0), or one the coarse pitch reads 0 that no connector pair joins and where one part is
    off the lattice (`fine` True, the fine volume; the build's shallow pass reads the same pairs). Equal pairs (same
    parts, turns, whole-LDU offset) are read once.

    The fine reading of pairs the coarse pitch reads 0 stops after `cap` such readings (None: no cap), or after
    `budget` seconds (None: no clock). With a dict `run`: run["fine_cut"] is True when it stopped, run["fine_pairs"]
    the readings made, and run["failed"] gets [(a, b, what, cause)] for a pair a kernel failed on (skipped)."""
    from . import mesh, solid
    hit = solid.HIT_VOLUME
    memo = {}
    out = []
    t0 = time.time()
    fine_n = 0
    cut = False
    failed = run.setdefault("failed", []) if run is not None else []
    in_pairs = run.setdefault("in_pairs", set()) if run is not None else set()
    for i, j in (mesh.box_pairs(boxes) if pairs is None else pairs):
        in_pairs.update((i, j))
        a, b = flat[i], flat[j]
        d = tuple(b.pos[k] - a.pos[k] for k in range(3))
        key = None
        if all(float(x).is_integer() for x in a.pos + b.pos):
            key = (a.part, tuple(a.R), b.part, tuple(b.R), d)
            if key in memo:
                if memo[key][0] is not None:
                    vol, fine, rel = memo[key]
                    pt = tuple(rel[k] + a.pos[k] for k in range(3))
                    out.append((i, j, vol, pt, fine))
                continue
        try:
            vol, pts = solid.overlap(a.part, a.pos, a.R, b.part, b.pos, b.R, points=True)
        except (ValueError, OSError, KeyError) as e:
            failed.append((i, j, "the overlap kernel", _cause(e)))
            continue
        fine = False
        zero = vol == 0.0 and (i, j) not in joined and not (_on_lattice(a) and _on_lattice(b))
        if zero and (cut or (cap is not None and fine_n >= cap)
                     or (budget is not None and time.time() - t0 > budget)):
            zero, cut = False, True
            key = None                  # not read to the end: never memoised as read
        if zero:
            fine_n += 1
        if 0.0 < vol < hit or zero:
            try:
                fv = solid.fine_overlap(a.part, a.pos, a.R, b.part, b.pos, b.R)
            except (ValueError, OSError, KeyError) as e:
                failed.append((i, j, "the fine overlap kernel", _cause(e)))
                fv = 0.0
            if fv >= FAINT_VOLUME:
                vol, fine = fv, True
                pts = pts or [tuple((boxes[i][0][k] + boxes[i][1][k]) / 2 for k in range(3))]
        if vol >= FAINT_VOLUME and (vol >= hit or fine):
            c = tuple(sum(q[k] for q in pts) / len(pts) for k in range(3)) if pts else a.pos
            out.append((i, j, vol, c, fine))
            if key is not None:
                memo[key] = (vol, fine, tuple(c[k] - a.pos[k] for k in range(3)))
        elif key is not None:
            memo[key] = (None, None, None)
    if run is not None:
        run["fine_cut"] = cut
        run["fine_pairs"] = fine_n
    return out


def _allowed(flat, a, b, vol, kinds, failed=None):
    """The allowance for this pair from a per-pair allowance table, when the data carries one (0 without it): on a
    hinge, when the two are joined by hinge fingers (a bare file has no angle, so the largest allowance for the pair is
    taken, approximate), or for a seated pair joined by its seat (rules.md 1.10, `joint.seat_allowance`, exact to the
    pose). A failure of the allowance reader gives no allowance and, with a list `failed`, is said there."""
    from . import joint, ldraw
    if "gen" in kinds:
        fa, fb = flat[a], flat[b]
        try:
            allow = joint.seat_allowance(fa.part, fa.pos, fa.R, fb.part, fb.pos, fb.R)
        except (ValueError, OSError, KeyError) as e:
            allow = 0.0                 # no allowance: the safe side, and said
            if failed is not None:
                failed.append((a, b, "the allowance reader", _cause(e)))
        if allow and vol <= allow + 1e-6:
            return True
    if "finger" not in kinds:
        return False
    joint._pair_allowance(flat[a].part, flat[b].part, "finger", 0.0)      # loads the table
    h, m = ldraw.canonical(flat[a].part), ldraw.canonical(flat[b].part)
    best = 0.0
    for e in joint._ALLOW:
        if e and e.get("joint") == "finger" and {h, m} == {e.get("host"), e.get("member")}:
            best = max(best, float(e.get("volume", 0.0)))
    return vol <= best + 1e-6


def _graph(flat, idx, release=None, boxes=None, trust=None):
    """{(a, b): set of kinds} of the connector pairs that meet, over the parts `idx` at their world poses: conn's
    graph, or with `release` the release's reader over the pairs whose boxes come within reach. With a dict `trust`,
    trust[(a, b)] is True when at least one meeting pair is verified data (both snaps `verified` in the release; in
    the live data both connectors `_verified`, the release cut's own rule)."""
    from . import mesh
    sub = [mesh.flat_part(k, flat[i].part, flat[i].pos, flat[i].R) for k, i in enumerate(idx)]
    pairs = {}
    if release:
        from . import verdict_release
        r = RELEASE_REACH
        grown = {k: (tuple(boxes[i][0][q] - r for q in range(3)), tuple(boxes[i][1][q] + r for q in range(3)))
                 for k, i in enumerate(idx)}
        tr = {}
        for a, b, kind in verdict_release.edges(release, sub, mesh.box_pairs(grown), trust=tr):
            key = (idx[a], idx[b]) if idx[a] < idx[b] else (idx[b], idx[a])
            pairs.setdefault(key, set()).add(kind)
            if trust is not None:
                trust[key] = trust.get(key, False) or tr.get((a, b), False)
        return pairs
    from . import conn
    g = conn.graph(None, parts=sub, tol=CONN_TOL)
    for (a, b, kind, ca, cb) in g.edges:
        key = (idx[a], idx[b]) if idx[a] < idx[b] else (idx[b], idx[a])
        pairs.setdefault(key, set()).add(kind)
        if trust is not None:
            trust[key] = trust.get(key, False) or _trusted(sub[a].part, ca, sub[b].part, cb)
    return pairs


def _verified(part, c):
    """True when the live data marks this connector verified by the rule a release cut applies to it (rules.md 1.7):
    the stud-system test (`conn.is_stud_system`), a seated group, or a verified pin, pin hole, axle or axle hole
    (`conn.pin_axle_verified`). The part's derived hollow-stud bores are not at hand here, so a joint on one reads
    unverified live (the safe side; a release marks it verified)."""
    from . import conn, ldraw
    if c.kind == "gen":
        return c.group in conn.SEATED_GROUPS
    if conn.is_stud_system(c):
        return True
    return c.kind == "cyl" and bool(conn.pin_axle_verified(ldraw.canonical(part), c))


def _trusted(part_a, ca, part_b, cb):
    """True when the live data treats this meeting pair as verified data: both connectors `_verified`."""
    try:
        return bool(_verified(part_a, ca) and _verified(part_b, cb))
    except (ValueError, OSError, KeyError, TypeError):
        return False


LIMITS = (
    "a joint's strength, clutch and friction, and any load but the model's own weight",
    "whether a hinge, clip or pin is set firm at its angle",
    "side contact between parts (only contact along the vertical is read)",
    "parts embedded in the model file",
    "tipping of a model in more than one piece, and tipping of a model's parts against each other",
    "the build order",
    "trust in the connector data: only connectors the data marks verified are verified data (rules.md 1.7)",
    "overlap is read on voxels of the meshes (1 LDU; 2 or 4 LDU for a part too large for 64 million cells, which "
    "the run then names) with the cells next to a face left out: a crossing shallower than about 1 to 2 LDU, or a "
    "wall thinner than that, is not seen at the coarse pitch, and faces in contact read nothing",
    "the fine pitch (0.5 LDU) is not read on a pair the coarse pitch reads 0 when both parts sit on the stud and "
    "plate grid, or when a connector pair joins them",
    "holes are cut into each part's solid from its connector data before overlap is read: a hole the data places "
    "wrongly hides or shows an overlap",
    "weight is read as one density (ABS) for every part; volumes are given to whole LDU^3 and the tipping margin to "
    "whole millimetres",
)


def _joint_counts(pairs):
    """{kind: pairs of parts joined by at least one connector pair of that kind}: cyl (studs, bars, pins, axles and
    their holes), clip, finger (hinges), gen, sph (balls), four (a stud-sized part between four studs)."""
    out = {}
    for kinds in pairs.values():
        for k in kinds:
            out[k] = out.get(k, 0) + 1
    return dict(sorted(out.items()))


def _groups(idx, pairs):
    par = {i: i for i in idx}

    def find(x):
        while par[x] != x:
            par[x] = par[par[x]]
            x = par[x]
        return x
    for a, b in pairs:
        ra, rb = find(a), find(b)
        if ra != rb:
            par[max(ra, rb)] = min(ra, rb)
    out = {}
    for i in idx:
        out.setdefault(find(i), []).append(i)
    return sorted((sorted(g) for g in out.values()), key=lambda g: (-len(g), g[0]))


def _touches(flat, boxes, pairs, overlapping, budget=None, group_of=None, cap=None, run=None):
    """([(a, b, point)], cut): pairs whose true meshes touch along the vertical within CONTACT_TOL and that no
    connector pair joins and no overlap already names; with `group_of`, only pairs in two different groups of the
    connector graph (a contact inside one group changes nothing about what holds it). The reading stops (`cut` True)
    after `cap` mesh readings (None: no cap) or `budget` seconds (None: no clock). With a dict `run`,
    run["touch_pairs"] is the readings made and run["failed"] gets [(a, b, what, cause)] for a pair the contact
    kernel failed on (skipped)."""
    from . import mesh, touch
    t0 = time.time()
    grown = {i: (tuple(lo[k] - CONTACT_TOL for k in range(3)), tuple(hi[k] + CONTACT_TOL for k in range(3)))
             for i, (lo, hi) in boxes.items()}
    out, cut = [], False
    memo = {}
    n = 0
    failed = run.setdefault("failed", []) if run is not None else []
    for i, j in mesh.box_pairs(grown):
        if (i, j) in pairs or (i, j) in overlapping:
            continue
        if group_of is not None and group_of.get(i) == group_of.get(j):
            continue                # both held in one group already: the contact adds nothing to what holds them
        (lo1, hi1), (lo2, hi2) = boxes[i], boxes[j]
        if min(hi1[0], hi2[0]) - max(lo1[0], lo2[0]) < XZ_MIN or min(hi1[2], hi2[2]) - max(lo1[2], lo2[2]) < XZ_MIN:
            continue
        # mesh_touch moves its first part down onto the second: the upper one goes first (y is down)
        up, dn = (i, j) if lo1[1] + hi1[1] <= lo2[1] + hi2[1] else (j, i)
        a, b = flat[up], flat[dn]
        key = None
        if all(float(x).is_integer() for x in a.pos + b.pos):
            key = (a.part, tuple(a.R), b.part, tuple(b.R), tuple(b.pos[k] - a.pos[k] for k in range(3)))
        if key is not None and key in memo:
            got = memo[key]
        else:
            if (cap is not None and n >= cap) or (budget is not None and time.time() - t0 > budget):
                cut = True
                break
            n += 1
            try:
                got = touch.mesh_touch(a.part, a.pos, a.R, b.part, b.pos, b.R, window=CONTACT_TOL + 0.5)
            except (ValueError, OSError, KeyError) as e:
                failed.append((i, j, "the contact kernel", _cause(e)))
                got = None
            if got is not None:
                got = (got[0], tuple(got[1][k] - a.pos[k] for k in range(3)))
            if key is not None:
                memo[key] = got
        if got is not None and abs(got[0]) <= CONTACT_TOL:
            out.append((i, j, tuple(got[1][k] + a.pos[k] for k in range(3))))
    if run is not None:
        run["touch_pairs"] = n
    return out, cut


def _supported(groups, standing, rests):
    """{group: the part outside it it rests on} for every group held up through a chain of resting contacts that
    reaches a group standing on the floor (`standing`); a group that rests only on groups that reach nothing standing
    is not held up, however many of them touch each other. Breadth first from the standing groups, in the order of
    `rests` (sorted by part), so the part named does not depend on the order of the lines."""
    out = {}
    held = set(standing)
    frontier = sorted(held)
    while frontier:
        nxt = []
        for ga, gb, a, b in rests:
            for g, h, part in ((ga, gb, b), (gb, ga, a)):
                if h in held and g not in held and g not in nxt:
                    out[g] = part
                    nxt.append(g)
        held.update(nxt)
        frontier = nxt
    return out


def _tips(flat, idx, boxes, floor_y, gaps=None):
    """None when the model stands or when tipping could not be read, else the standing record of stand.stand (its
    centre of mass outside the hull of its floor contacts). With a list `gaps`, what the reading could not do is
    appended to it in words (parts it could not weigh, no weight at all, no floor contact found), so a reading that
    was not made is never taken for a model that stands."""
    from . import stand
    gaps = [] if gaps is None else gaps
    memo = {}
    items, weights, unweighed = [], [], []
    for i in idx:
        if i not in boxes:
            continue
        fp = flat[i]
        w = stand.weigh(fp.part, fp.pos, fp.R, memo)
        if w is None:
            unweighed.append(i)
            continue
        weights.append((w[0], w[1]))
        items.append((i, fp.part, fp.pos, fp.R, boxes[i]))
    if not weights:
        gaps.append("tipping was not read: no part could be weighed")
        return None
    if unweighed:
        gaps.append(f"tipping was read without {len(unweighed)} part(s) that could not be weighed (first: "
                    f"{_bare(flat[unweighed[0]].part)}), so the centre of mass may be off")
    _g, com = stand.total(weights)
    contacts = [(x, z) for (_i, x, z) in stand.floor_contacts(items, floor_y, FLOOR_TOL)]
    if not contacts:
        gaps.append("tipping was not read: no vertex of the parts' meshes was found on the floor")
        return None
    st = stand.stand(contacts, com, floor_y)
    return st if st["margin_mm"] < 0 else None


# ------------------------------------------------------------------------------------------------- the verdict

def _who(flat, src, i):
    no, path, via = src[i]
    fp = flat[i]
    d = {"line": no, "part": _bare(fp.part), "colour": str(fp.colour), "pos": _r3(fp.pos)}
    if path:
        d["path"] = path
        d["via"] = list(via)
    return d


def _name(flat, src, i):
    no, path, via = src[i]
    if no is None:
        return _bare(flat[i].part)
    if path:
        return f"{_bare(flat[i].part)} (line {no}, in {path} placed at line {'/'.join(map(str, via))})"
    return f"{_bare(flat[i].part)} (line {no})"


def _names(flat, src, ids, most=6):
    ws = [_name(flat, src, i) for i in ids[:most]]
    more = len(ids) - most
    return ", ".join(ws) + (f" and {more} more" if more > 0 else "")


def _classify(flat, touch, failed=None):
    """{(a, b): class} for the contacts (`conn_contact`): unproven, rests or beside. A contact the reader fails on
    reads `unproven` (the safe side) and, with a list `failed`, is said there with its cause."""
    from . import conn_contact
    reader = conn_contact.Reader()
    out = {}
    for a, b, _pt in touch:
        fa, fb = flat[a], flat[b]
        try:
            out[(a, b)] = reader.classify(fa.part, fa.pos, fa.R, fb.part, fb.pos, fb.R)[0]
        except (ValueError, OSError, KeyError) as e:
            out[(a, b)] = "unproven"
            if failed is not None:
                failed.append((a, b, "the contact reader", _cause(e)))
    return out


def _group_key(flat, g):
    """A key of a group that does not depend on the order of the lines: its sorted part names and positions."""
    return sorted((_bare(flat[i].part).lower(), tuple(_r3(flat[i].pos))) for i in g)


def _refuse_work(flat, known, boxes):
    """A ValueError (exit 2, the file not read) when the work the pair checks would do is past a cap, counted before any
    of it is done: the grid cells the parts' boxes fill (`CELL_CAP`), the pairs sharing a cell (`CROWD_CAP`), the
    samples the overlap kernel would read (`OVERLAP_WORK_CAP`) and the connector pairs the joint reading would weigh
    (`JOINT_WORK_CAP`). Each is a count, so the same file is refused on any machine. Returns the pairs of overlapping
    boxes (`mesh.box_pairs`), which the overlap pass reads next."""
    from . import mesh
    n = mesh.cells(boxes)
    if not math.isfinite(n):
        raise ValueError("not read: a part's placement puts it at a position or a size that is not a finite number: "
                         "refused")
    if n > CELL_CAP:
        raise ValueError(f"not read: the parts are too large to weigh: their boxes fill {n} cells of 40 LDU, more "
                         f"than {CELL_CAP} (a part placed with a very large scale, say): refused")
    crowd = mesh.crowding(boxes)
    if crowd > CROWD_CAP:
        raise ValueError(f"not read: the parts crowd into the same space: {crowd} pairs of parts would be weighed, "
                         f"more than {CROWD_CAP}: refused")
    pairs = mesh.box_pairs(boxes)
    work = _overlap_work(flat, boxes, pairs)
    if work > OVERLAP_WORK_CAP:
        raise ValueError(f"not read: the parts crowd into the same space: the overlap check would read about {work} "
                         f"samples, more than {OVERLAP_WORK_CAP}: refused")
    work = _joint_work(flat, [i for i in known if i in boxes])
    if work > JOINT_WORK_CAP:
        raise ValueError(f"not read: the parts' connectors crowd into the same space: the joint reading would weigh "
                         f"{work} pairs of connectors, more than {JOINT_WORK_CAP}: refused")
    return pairs


def _overlap_work(flat, boxes, pairs=None):
    """About how many samples the overlap kernel would read for these parts (`solid.overlap` on every pair of
    overlapping boxes, `pairs` when given): for each pair, each part's samples in proportion to the share of its box
    the two boxes have in common, a pair the kernel reads once (same parts, turns and whole-LDU offset) counted once."""
    from . import mesh, solid
    seen = set()
    counts = {}
    total = 0.0
    for i, j in (mesh.box_pairs(boxes) if pairs is None else pairs):
        a, b = flat[i], flat[j]
        if all(float(x).is_integer() for x in a.pos + b.pos):
            key = (a.part, tuple(a.R), b.part, tuple(b.R), tuple(b.pos[k] - a.pos[k] for k in range(3)))
            if key in seen:
                continue
            seen.add(key)
        (lo1, hi1), (lo2, hi2) = boxes[i], boxes[j]
        win = 1.0
        for k in range(3):
            win *= max(0.0, min(hi1[k], hi2[k]) - max(lo1[k], lo2[k]))
        for fp, (lo, hi) in ((a, boxes[i]), (b, boxes[j])):
            vol = (hi[0] - lo[0]) * (hi[1] - lo[1]) * (hi[2] - lo[2])
            count = counts.get(fp.part)
            if count is None:
                try:
                    count = solid.solid(fp.part).count
                except (ValueError, OSError, KeyError):
                    count = 0       # said by the pass itself, pair by pair
                counts[fp.part] = count
            total += count * (min(1.0, win / vol) if vol > 0.0 else 1.0)
    return int(total)


def _joint_work(flat, idx):
    """The connector pairs `conn.graph` would weigh for these parts: its own spatial hash (each connector's cells,
    `conn._bbox_cells`) filled here without weighing a pair, and every connector weighed against every other in
    each cell it shares. Pairs counted twice over (once per shared cell, once per direction): an upper bound."""
    from . import conn, mesh
    buckets = {}
    for k, i in enumerate(idx):
        try:
            cs = conn.world(mesh.flat_part(k, flat[i].part, flat[i].pos, flat[i].R))
        except (ValueError, OSError, KeyError, TypeError):
            continue            # the connector data that fails is said by the check itself
        for c in cs:
            x0, x1, y0, y1, z0, z1 = conn._bbox_cells(c, CONN_TOL)
            for x in range(x0, x1 + 1):
                for y in range(y0, y1 + 1):
                    for z in range(z0, z1 + 1):
                        buckets[(x, y, z)] = buckets.get((x, y, z), 0) + 1
    return sum(v * v for v in buckets.values())


def _refuse_read(path, m, flat):
    """A ValueError (the command refuses its input, exit 2) for a file the verdict cannot honestly read."""
    base = os.path.basename(path)
    if m.duplicates:
        names = ", ".join(sorted(set(m.duplicates)))
        raise ValueError(f"{base}: more than one `0 FILE` block is named {names}: which one a reference means is "
                         f"not clear, so the file is refused")
    if not flat:
        raise ValueError(f"{base}: no part placement could be read (no type 1 line in its main model): an empty "
                         f"file, or not an LDraw model; nothing was checked")


def check_file(path, release=None, touch_budget=None, schema=2, fine_budget=None, fine_cap=None, touch_cap=None):
    """The verdict on one .ldr or .mpd, as a dict (schema skridtvis.verdict/2, or /1 with `schema=1`). `release`: a
    connector release folder to read joints from instead of the live library. `fine_cap` and `touch_cap` (pairs,
    default `FINE_CAP` and `TOUCH_CAP`) cap the two capped passes; `fine_budget` and `touch_budget` (seconds, default
    None) add a wall-clock limit to them. A cut pass makes the verdict `incomplete`. Raises ValueError for a file it
    refuses (no placement, an ambiguous or circular file, a number that does not read) and RuntimeError for a library
    folder that is not set or not the library."""
    if schema not in SCHEMAS:
        raise ValueError(f"no verdict schema {schema}: 1 or 2")
    fine_cap = FINE_CAP if fine_cap is None else fine_cap
    touch_cap = TOUCH_CAP if touch_cap is None else touch_cap
    t0 = time.time()
    from . import ldraw
    ldraw.check_library()
    from . import conn
    conn.check_shadow()         # with --release too: the contact reader and the seated allowance read it
    m, flat, src = read_model(path)
    _refuse_read(path, m, flat)
    issues = []
    run = {"failed": []}

    def skip(i, code, words):
        issues.append({"code": code, "severity": "warning", "parts": [_who(flat, src, i)], "text": words})

    for _block, what in getattr(m, "unread", ()):
        issues.append({"code": "NOT_READ", "severity": "warning", "parts": [],
                       "text": f"{what}; the rest is checked without it."})
    known = []
    for i, fp in enumerate(flat):
        if _embedded(m, fp):
            skip(i, "UNKNOWN_PART", f"{_name(flat, src, i)} is a part embedded in the model file: embedded parts are "
                                    f"not checked (no overlap, no connectors, no weight), the rest is checked without "
                                    f"it.")
            continue
        why = _placed(fp)
        if why:
            skip(i, "NOT_READ", f"{_name(flat, src, i)} is not read: {why}; skipped, the rest is checked without it.")
            continue
        got, cause = _lookup(fp)
        if cause:
            skip(i, "NOT_READ", f"{_name(flat, src, i)} is not read: the library lookup failed ({cause}); skipped, "
                                f"the rest is checked without it.")
        elif not got:
            skip(i, "UNKNOWN_PART", f"{_name(flat, src, i)} is not in the LDraw library: skipped, the rest is checked "
                                    f"without it.")
        else:
            gaps = _shape_gaps(fp)
            bad = None if gaps else _conn_data(fp)
            if gaps:
                more = f" and {len(gaps) - 5} more" if len(gaps) > 5 else ""
                skip(i, "NOT_READ", f"{_name(flat, src, i)} is not read: the LDraw library lacks {len(gaps)} file(s) "
                                    f"its shape is drawn from ({', '.join(gaps[:5])}{more}), so the library may be "
                                    f"incomplete; skipped, the rest is checked without it.")
            elif bad:
                skip(i, "NOT_READ", f"{_name(flat, src, i)} is not read: its connector data cannot be read ({bad}); "
                                    f"skipped, the rest is checked without it.")
            else:
                known.append(i)
    nobox = {}
    boxes = _boxes(flat, known, nobox)
    from . import mesh
    box_pairs = _refuse_work(flat, known, boxes)
    idx = [i for i in known if i in boxes]
    for i in known:
        if i not in boxes:
            skip(i, "UNKNOWN_PART", f"{_name(flat, src, i)} has no shape the kernel can read ({nobox.get(i)}): "
                                    f"skipped.")
    times = {}
    t = time.time()
    if release:
        from . import verdict_release
        for k in verdict_release.unknown(release, [flat[i] for i in idx]):
            i = idx[k]
            skip(i, "UNKNOWN_PART", f"{_name(flat, src, i)} is not in the connector release: it joins nothing.")
    trust = {}
    pairs = _graph(flat, idx, release, boxes, trust) if idx else {}
    times["joints"] = round(time.time() - t, 3)

    t = time.time()
    said = []
    ov = _overlaps(flat, boxes, pairs, cap=fine_cap, budget=fine_budget, run=run,
                   pairs=[(i, j) for i, j in box_pairs if i in boxes and j in boxes])
    times["overlap"] = round(time.time() - t, 3)
    hit = _hit_volume()
    overlapping = set()
    for a, b, vol, pt, fine in ov:
        if vol >= hit and not fine:
            if _allowed(flat, a, b, vol, pairs.get((a, b), ()), run["failed"]):
                continue
            overlapping.add((a, b))
            issues.append({"code": "OVERLAP", "severity": "error", "parts": [_who(flat, src, a), _who(flat, src, b)],
                           "volume": float(round(vol)), "at": _r3(pt),
                           "text": f"{_name(flat, src, a)} and {_name(flat, src, b)} overlap: {vol:.0f} LDU^3 of "
                                   f"solid inside solid."})
        else:
            overlapping.add((a, b))
            issues.append({"code": "FAINT_OVERLAP", "severity": "warning",
                           "parts": [_who(flat, src, a), _who(flat, src, b)], "volume": float(round(vol)),
                           "at": _r3(pt),
                           "text": f"{_name(flat, src, a)} and {_name(flat, src, b)} cross faintly: {vol:.0f} "
                                   f"LDU^3 at the fine pitch, under the bar ({hit:g}) at the coarse one."})

    floor_y = max((boxes[i][1][1] for i in idx), default=0.0)

    def on_floor(i):
        return boxes[i][1][1] >= floor_y - FLOOR_TOL

    groups = _groups(idx, pairs) if idx else []
    group_of = {i: k for k, g in enumerate(groups) for i in g}
    t = time.time()
    touch, touch_cut = _touches(flat, boxes, pairs, overlapping, touch_budget, group_of, cap=touch_cap, run=run) \
        if len(groups) > 1 else ([], False)
    cls = _classify(flat, touch, run["failed"]) if schema >= 2 else {(a, b): "unproven" for a, b, _pt in touch}
    times["contact"] = round(time.time() - t, 3)
    fine_cut = bool(run.get("fine_cut"))
    cut = fine_cut or touch_cut
    leans = {}          # group -> the first part outside it that one of its parts rests on, touches or overlaps
    beside = {}         # group -> the first part outside it that one of its parts touches only side by side
    rests = []          # (group, group, part of the first, part of the second): contacts that can carry weight
    for a, b in sorted([(a, b) for a, b, _pt in touch] + sorted(overlapping)):
        if group_of.get(a) != group_of.get(b):
            into = beside if cls.get((a, b)) == "beside" else leans
            into.setdefault(group_of[a], b)
            into.setdefault(group_of[b], a)
            if into is leans:
                rests.append((group_of[a], group_of[b], a, b))
    for a, b, pt in touch:
        if cls[(a, b)] != "unproven":
            continue
        issues.append({"code": "UNPROVEN_JOINT", "severity": "warning",
                       "parts": [_who(flat, src, a), _who(flat, src, b)], "at": _r3(pt),
                       "text": f"{_name(flat, src, a)} and {_name(flat, src, b)} touch, but no connector pair "
                               f"joins them: one stands on the other by its weight only." if schema < 2 else
                               f"{_name(flat, src, a)} and {_name(flat, src, b)} touch where their connectors could "
                               f"mate, but no connector pair joins them: a misplaced part or a gap in the connector "
                               f"data."})
    for a, b, what, cause in run["failed"]:
        issues.append({"code": "NOT_READ", "severity": "warning", "parts": [_who(flat, src, a), _who(flat, src, b)],
                       "text": f"{_name(flat, src, a)} and {_name(flat, src, b)} were not read by {what} ({cause}): "
                               f"that pair is not checked there."})

    supported = _supported(groups, [k for k, g in enumerate(groups) if any(on_floor(i) for i in g)], rests)

    def where(k, members):
        if any(on_floor(i) for i in members):
            return "warning", "it stands on the floor"
        if k in supported:
            return "warning", (f"it rests on or against {_name(flat, src, supported[k])}, held by no connector, and "
                               f"what it rests on is held up in turn")
        if cut:
            which = " and ".join(w for w, c in (("the contact reading", touch_cut), ("the fine overlap pass", fine_cut))
                                 if c)
            return "warning", (f"it reaches neither the floor nor, as far as was read, a part that is held up; {which} "
                               f"was cut before every pair was read, so what holds it up is not known")
        if k in leans:
            return "error", (f"no support was found for it: it rests on or against {_name(flat, src, leans[k])}, but "
                             f"no chain of parts from there reaches the floor")
        if k in beside:
            return "error", (f"no support was found for it: it reaches neither the floor nor a part that does (it only "
                             f"touches {_name(flat, src, beside[k])} side by side)")
        return "error", "no support was found for it: it reaches neither the floor nor a part that does"
    if len(idx) > 1:
        standing = [k for k, g in enumerate(groups) if any(on_floor(i) for i in g)] or list(range(len(groups)))
        base = min(standing, key=lambda k: (-len(groups[k]), _group_key(flat, groups[k])))
        for k, g in enumerate(groups):
            if k == base:
                continue
            sev, words = where(k, g)
            if len(g) > 1:
                issues.append({"code": "FLOATING", "severity": sev, "parts": [_who(flat, src, i) for i in g],
                               "groups": len(groups),
                               "text": f"{len(g)} parts are joined to each other and to nothing else "
                                       f"({_names(flat, src, g)}); the model is in {len(groups)} pieces, and "
                                       f"{words}."})
            else:
                issues.append({"code": "NOT_HELD", "severity": sev, "parts": [_who(flat, src, g[0])],
                               "text": f"{_name(flat, src, g[0])} meets no neighbour by any connector pair; "
                                       f"{words}."})
    t = time.time()
    tip_gaps = []               # what the tipping reading left out or could not do: never a silent "it stands"
    st = _tips(flat, idx, boxes, floor_y, tip_gaps) if len(groups) == 1 else None
    times["balance"] = round(time.time() - t, 3)
    if len(groups) > 1:
        said.append(f"tipping was not read: the model is in {len(groups)} pieces, and it is read only as one rigid "
                    f"body")
        tip_gaps.append(f"tipping was not read: the model is in {len(groups)} pieces, and it is read only as one "
                        f"rigid body")
    if st is not None:
        margin = float(round(st["margin_mm"]))
        issues.append({"code": "TIPS", "severity": "error", "parts": [], "margin_mm": margin,
                       "toward": st["toward"],
                       "text": f"the model's centre of mass is about {-margin:g} mm outside what it stands on: it "
                               f"tips over toward {st['toward']}."})

    order = {c: k for k, c in enumerate(CODES)}
    issues.sort(key=lambda d: (order[d["code"]], [(p["line"] or 0) for p in d["parts"]]))
    counts = {s: sum(1 for d in issues if d["severity"] == s) for s in ("error", "warning", "note")}
    this_run = []
    unchecked = len(flat) - len(idx)
    if unchecked:
        this_run.append(f"this run: {unchecked} of {len(flat)} parts were not checked (UNKNOWN_PART, NOT_READ)")
    elif any(d["code"] in SKIPS for d in issues):
        this_run.append("this run: some parts or pairs were not fully checked (UNKNOWN_PART, NOT_READ)")
    if run["failed"]:
        this_run.append(f"this run: {len(run['failed'])} pair(s) a check failed on were not read (NOT_READ)")
    from . import solid as _solid
    read = {}                   # the solids of the parts whose overlap was read (each in a pair of touching boxes)
    for i in sorted(run.get("in_pairs", ())):
        if flat[i].part not in read:
            try:
                read[flat[i].part] = _solid.solid(flat[i].part)
            except (ValueError, OSError):
                pass            # a part whose solid fails is already said, pair by pair (NOT_READ)
    coarse = sorted((p, s.pitch) for p, s in read.items() if s.pitch > 1.0)
    if coarse:
        names = ", ".join(f"{p} at {g:g} LDU" for p, g in coarse[:5]) + (" and more" if len(coarse) > 5 else "")
        this_run.append(f"this run: {len(coarse)} part(s) too large for a 1 LDU grid were read on a coarser one "
                        f"({names}): a wall under about three cells thick reads no overlap there")
    hollow = sorted(p for p, s in read.items() if not s.count)
    if hollow:
        names = ", ".join(hollow[:5]) + (" and more" if len(hollow) > 5 else "")
        this_run.append(f"this run: {len(hollow)} part(s) have no cell deep inside their solid ({names}), so no "
                        f"overlap with them can be read")
    scaled = [i for i in idx if not _solid.is_rotation(flat[i].R)]
    if scaled:
        this_run.append(f"this run: {len(scaled)} part(s) are placed with a scaled or sheared matrix (first: "
                        f"{_name(flat, src, scaled[0])}): their overlap is read through the matrix's true inverse, "
                        f"their connectors as if the part were not scaled")
    for words in tip_gaps:
        this_run.append(f"this run: {words}")
    if fine_cut:
        why = f"after {run.get('fine_pairs', 0)} pairs"
        said.append(f"the fine pitch on pairs the coarse pitch reads 0 was cut {why}: FAINT_OVERLAP may be incomplete")
        this_run.append(f"this run: the fine pitch on pairs the coarse pitch reads 0 was cut {why}")
    if touch_cut:
        why = f"after {run.get('touch_pairs', 0)} pairs"
        said.append(f"the contact reading was cut {why}: UNPROVEN_JOINT may be incomplete, and a piece that reaches "
                    f"nothing read is a warning, not an error")
        this_run.append(f"this run: the contact reading was cut {why}")
    if counts["error"]:
        status = "not ok"
    elif this_run:
        status = "incomplete"
    else:
        status = "ok"
    from . import provenance
    out = {"schema": SCHEMAS[schema], "file": os.path.basename(path), "skridtvis_commit": skridtvis_commit(),
           "skridtvis_version": provenance.version(),
           "conn_release": conn_release_info(release), "parts": len(flat), "checked": len(idx),
           "pieces": len(groups), "joints": _joint_counts(pairs),
           "unverified_joints": sum(1 for k in pairs if not trust.get(k)),
           "status": status, "ok": status == "ok", "counts": counts,
           "issues": issues, "limits": list(LIMITS) + this_run}
    if schema >= 2:
        out["contacts"] = {c: sum(1 for v in cls.values() if v == c) for c in ("unproven", "rests", "beside")}
    if said:
        out["notes"] = said
    out["seconds"] = round(time.time() - t0, 3)
    out["times"] = times
    return out


VOLATILE = ("skridtvis_commit", "skridtvis_version", "seconds", "times", "conn_release")


def stable(v):
    """The verdict without what changes from run to run or commit to commit (for golden files)."""
    return {k: val for k, val in v.items() if k not in VOLATILE}


HEAD = {"ok": "ok", "not ok": "NOT OK", "incomplete": "INCOMPLETE"}


def lines(v):
    """The verdict in plain lines."""
    status = v.get("status") or ("ok" if v["ok"] else "not ok")
    out = [f"{v['file']}: {HEAD[status]}, {v['parts']} parts ({v['checked']} checked), "
           f"{v['pieces']} piece{'s' if v['pieces'] != 1 else ''}, {v['counts']['error']} errors, "
           f"{v['counts']['warning']} warnings, {v['counts']['note']} notes, {v['seconds']:g} s"]
    for d in v["issues"]:
        out.append(f"  {d['severity'].upper():7} {d['code']}: {d['text']}")
    for n in v.get("notes", ()):
        out.append(f"  note: {n}")
    if v.get("unverified_joints"):
        out.append(f"  note: {v['unverified_joints']} part pair(s) are joined only by connector data that is not "
                   f"verified (only connectors the data marks verified are, rules.md 1.7)")
    if v.get("limits"):
        out.append("  not checked: " + "; ".join(v["limits"]))
    who = v.get("skridtvis_commit") or v.get("skridtvis_version") or "version unknown"
    cr = v["conn_release"]
    out.append(f"  skridtvis {who}, connector data: {cr.get('source')}"
               f" {cr.get('version') or cr.get('shadow_commit') or ''}".rstrip())
    return out


def main(argv=None):
    """`skridtvis verdict`: exit 0 ok, 1 not ok, 3 incomplete, 2 the command failed or refused its input."""
    import argparse
    ap = argparse.ArgumentParser(prog="skridtvis verdict", description="a model file in, a verdict out (exit 0 ok, 1 not "
                                 "ok, 3 incomplete, 2 the command failed or refused its input)")
    ap.add_argument("file", help="an .ldr or .mpd")
    ap.add_argument("--json", action="store_true", help="print the verdict as JSON")
    ap.add_argument("--release", default=None, help="read connector data from this release folder")
    ap.add_argument("--schema", type=int, choices=sorted(SCHEMAS), default=2,
                    help="2 (default): contacts classified; 1: the earlier output, every contact an UNPROVEN_JOINT")
    a = ap.parse_args(argv)
    if not os.path.isfile(a.file):
        print(f"skridtvis verdict: no such file: {a.file}", file=sys.stderr)
        return 2
    try:
        v = check_file(a.file, release=a.release, schema=a.schema)
    except (OSError, ValueError, RuntimeError) as e:
        print(f"skridtvis verdict: {e}", file=sys.stderr)
        return 2
    except RecursionError as e:
        print(f"skridtvis verdict: the file nests too deep to read: {e}", file=sys.stderr)
        return 2
    except Exception as e:      # noqa: BLE001 - any other failure is the command failing (2), never a finding (1)
        print(f"skridtvis verdict: internal error: {type(e).__name__}: {e}", file=sys.stderr)
        return 2
    if a.json:
        print(json.dumps(v, indent=1))
    else:
        print("\n".join(lines(v)))
    return EXIT[v["status"]]
