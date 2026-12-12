# SPDX-License-Identifier: Apache-2.0
"""skridtvis/conn_release_check.py: the release
checker. `python3 -m skridtvis conn release --check DIR`.

Reloads a release **using only the JSON** (manifest.json, parts/*.json,
vectors.json): no LDraw, no `skridtvis/conn.py` matcher internals. This is the
stand-in for a consumer's own reader in another language; if this module's own
from-scratch reimplementation of the release rule's meet rule cannot pass the vectors
from the files alone, a consumer's from-scratch reimplementation cannot either,
and the release itself (not this checker) is what needs fixing.

The rule and its numbers are rules.md's (shipped in the release). This
module restates the constants by hand and never imports `skridtvis/conn.py`, so
it cannot inherit a code change the text did not make; it is still written
by the same author as conn.py and follows it function by function, so it is
not an independent reader: a reader written from rules.md alone is the
stronger test. It holds one epsilon at every threshold, the 2x2-centre
exception for S 16 only, ties and part-pair freedom by construction,
fingers per the text, the axle radius and cyl/clip group, the null-freedom
guard, and refuses unknown refs.
"""
import argparse
import json
import math
import os
import sys

# ---------------------------------------------------------------------------
# Tolerances (rules.md section 0; restated by hand, see the module docstring).
# ---------------------------------------------------------------------------
_OVERLAP_MIN = 1.0
_RADIUS_TOL = 1.0
_CLIP_RADIUS_TOL = 1.5
_CENTRE_SOCKET_R = 16.0  # the System 2x2 centre socket, exactly
_EXACT_TOL = 0.01
_JUMPER_STUD_R = 6.0
_FGR_TOUCH = 0.01
_COS_TOL = 0.99
_DEFAULT_TOL = 0.5
_COAXIAL_DEDUPE_TOL = 2.0  # conn.py's own constant
# one epsilon at every threshold (rules.md section 0): lengths and
# radii in the permissive direction by _EPS_LEN, cosines by _EPS_COS.
_EPS_LEN = 1e-6
_EPS_COS = 1e-9


# ---------------------------------------------------------------------------
# Small linear algebra (row-major 3x3, LDraw convention), written fresh:
# this module must never import `skridtvis.conn` or `skridtvis.ldraw`.
# ---------------------------------------------------------------------------

def _mat_mul(a, b):
    return tuple(sum(a[r * 3 + k] * b[k * 3 + c] for k in range(3)) for r in range(3) for c in range(3))


def _mat_app(m, v):
    return tuple(m[r * 3] * v[0] + m[r * 3 + 1] * v[1] + m[r * 3 + 2] * v[2] for r in range(3))


def _axis(R):
    v = _mat_app(R, (0.0, -1.0, 0.0))
    n = math.sqrt(sum(x * x for x in v))
    if n < 1e-9:
        return (0.0, 0.0, 0.0)
    return tuple(x / n for x in v)


def _dist(a, b):
    return math.sqrt(sum((a[i] - b[i]) ** 2 for i in range(3)))


def _along_across(pa, pb, axis):
    d = tuple(pb[i] - pa[i] for i in range(3))
    along = sum(d[i] * axis[i] for i in range(3))
    r = tuple(d[i] - along * axis[i] for i in range(3))
    return abs(along), math.sqrt(sum(x * x for x in r))


def _axes_aligned(Ra, Rb):
    a, b = _axis(Ra), _axis(Rb)
    return abs(sum(a[i] * b[i] for i in range(3))) >= _COS_TOL - _EPS_COS


# ---------------------------------------------------------------------------
# Loading a release, world-placing its snaps.
# ---------------------------------------------------------------------------

def _release_name(ref):
    n = ref.lower()
    if n.endswith(".dat"):
        n = n[:-4]
    return n.replace("\\", "__").replace("/", "__")


def release_path(root, rel):
    """The path of `rel`, a file name the release itself lists (in its manifest or SHA256SUMS), inside the release
    folder `root`. A release is untrusted input: a name that is not a plain relative path (absolute, a drive, a
    backslash, a `..` step, empty) or that resolves outside the folder (through a link) is refused with ValueError,
    never opened."""
    if not isinstance(rel, str) or not rel or "\\" in rel or "\0" in rel:
        raise ValueError(f"the release names a file that is not a plain relative path: {rel!r}")
    if os.path.isabs(rel) or rel.startswith("/") or (len(rel) > 1 and rel[1] == ":") or ".." in rel.split("/"):
        raise ValueError(f"the release names a file outside its folder: {rel!r}")
    path = os.path.join(root, rel)
    top = os.path.realpath(root)
    if os.path.commonpath([top, os.path.realpath(path)]) != top:
        raise ValueError(f"the release names a file outside its folder: {rel!r}")
    return path


class Release:
    def __init__(self, root):
        with open(os.path.join(root, "manifest.json"), encoding="utf-8") as f:
            self.manifest = json.load(f)
        self.root = root
        self._parts = {}

    def knows(self, ref):
        """is `ref` a key of the manifest index at all?"""
        return _release_name(ref) in self.manifest["index"]

    def part(self, ref):
        """The part JSON for `ref` (an LDraw ref like '3023.dat'), resolved
        through the manifest's own index (moved-to included), or None if
        the ref is unknown or has no file."""
        key = _release_name(ref)
        entry = self.manifest["index"].get(key)
        if entry is None or entry.get("file") is None:
            return None
        if entry["file"] not in self._parts:
            with open(release_path(self.root, entry["file"]), encoding="utf-8") as f:
                self._parts[entry["file"]] = json.load(f)
        return self._parts[entry["file"]]


def world_snaps(placement, part_json):
    """[dict] -- one per entry in `part_json["snaps"]`, each the resolved
    shape dict plus its own world `pos`/`R`, after applying
    `placement` ({"pos": [x,y,z], "rot": [9 numbers]})."""
    pR = tuple(placement["rot"])
    pPos = tuple(placement["pos"])
    out = []
    for snap in part_json["snaps"]:
        idx = snap[0]
        local_pos = tuple(snap[1:4])
        shape = part_json["shapes"][idx]
        local_ori = tuple(snap[4]) if len(snap) > 4 else tuple(shape["ori"])
        wp = _mat_app(pR, local_pos)
        wp = tuple(wp[i] + pPos[i] for i in range(3))
        wR = _mat_mul(pR, local_ori)
        out.append(dict(shape, pos=wp, R=wR, owner=_release_name(part_json["ref"])))
    return out


# ---------------------------------------------------------------------------
# The meet rule, reimplemented from scratch (mirrors own
# stated rules; see this module's own docstring on where the numbers come
# from).
# ---------------------------------------------------------------------------

def _shape_family(v):
    v = (v or "").upper()
    if v in ("_L", "L_"):
        return "R"
    return v


def _secs_intervals(secs, center):
    if not secs:
        return []
    total = sum(s[2] for s in secs)
    off = -total / 2.0 if center else 0.0
    out = []
    for (variant, radius, length) in secs:
        out.append((variant, radius, off, off + length))
        off += length
    return out


def _project_intervals(secs, center, R, pos, ref_pos, ref_axis):
    axis_c = _axis(R)
    dot = sum(axis_c[i] * ref_axis[i] for i in range(3))
    sign = 1.0 if dot >= 0 else -1.0
    s = sum((pos[i] - ref_pos[i]) * ref_axis[i] for i in range(3))
    out = []
    for (variant, radius, lo, hi) in _secs_intervals(secs, center):
        p1, p2 = s + sign * lo, s + sign * hi
        out.append((variant, radius, min(p1, p2), max(p1, p2)))
    return out


def _section_fit(fem_variant, fem_radius, male_variant, male_radius):
    ff, mf = _shape_family(fem_variant), _shape_family(male_variant)
    if ff == "A":
        return mf == "A" and abs(male_radius - fem_radius) <= _RADIUS_TOL + _EPS_LEN
    if ff == "S":
        if abs(male_radius - fem_radius) <= _RADIUS_TOL + _EPS_LEN:
            return True
        return (abs(fem_radius - _CENTRE_SOCKET_R) <= _EXACT_TOL and mf in ("R", "A")
                and abs(male_radius - _JUMPER_STUD_R) <= _RADIUS_TOL + _EPS_LEN)
    if ff == "R":
        return mf in ("R", "S", "A") and abs(male_radius - fem_radius) <= _RADIUS_TOL + _EPS_LEN
    return False


def _clip_fit(_fv, fem_radius, _mv, male_radius):
    return abs(male_radius - fem_radius) <= _CLIP_RADIUS_TOL + _EPS_LEN


def _best_fit_section(fem, male, ref_axis, fit_fn):
    """Returns `(fem_family, male_family, overlap)`: both
    families (mirrors `conn.py`'s own `_best_fit_section`, extended the
    same way for the same reason: the roll check only fires for A-in-A or
    S-male-in-S-female, never an ordinary round stud in an S antistud)."""
    fivals = _project_intervals(fem["secs"], fem["center"], fem["R"], fem["pos"], fem["pos"], ref_axis)
    mivals = _project_intervals(male["secs"], male["center"], male["R"], male["pos"], fem["pos"], ref_axis)
    best = None
    best_fam = None
    best_male_fam = None
    for (fv, fr, flo, fhi) in fivals:
        for (mv, mr, mlo, mhi) in mivals:
            if not fit_fn(fv, fr, mv, mr):
                continue
            ov = min(fhi, mhi) - max(flo, mlo)
            # greater by more than EPS_LEN; a tie within EPS_LEN
            # keeps the first pair in secs order.
            if best is None or ov > best + _EPS_LEN:
                best = ov
                best_fam = _shape_family(fv)
                best_male_fam = _shape_family(mv)
    return best_fam, best_male_fam, best


def _perp_ref(R, axis):
    """ mirrors `conn.py`'s own `_perp_ref`."""
    for col in ((R[0], R[3], R[6]), (R[2], R[5], R[8])):
        d = col[0] * axis[0] + col[1] * axis[1] + col[2] * axis[2]
        perp = (col[0] - d * axis[0], col[1] - d * axis[1], col[2] - d * axis[2])
        n = math.sqrt(perp[0] * perp[0] + perp[1] * perp[1] + perp[2] * perp[2])
        if n > 1e-6:
            return (perp[0] / n, perp[1] / n, perp[2] / n)
    return None


_ROLL_TOL_DEG = math.degrees(math.acos(_COS_TOL))


def _roll_step90_ok(fem, male, axis, tol_deg=_ROLL_TOL_DEG):
    """ mirrors `conn.py`'s own `_roll_step90_ok`."""
    ra, rb = _perp_ref(fem["R"], axis), _perp_ref(male["R"], axis)
    if ra is None or rb is None:
        return True
    cos_t = max(-1.0, min(1.0, ra[0] * rb[0] + ra[1] * rb[1] + ra[2] * rb[2]))
    cross = (ra[1] * rb[2] - ra[2] * rb[1], ra[2] * rb[0] - ra[0] * rb[2], ra[0] * rb[1] - ra[1] * rb[0])
    sin_t = cross[0] * axis[0] + cross[1] * axis[1] + cross[2] * axis[2]
    angle = math.degrees(math.atan2(sin_t, cos_t)) % 90.0
    off = min(angle, 90.0 - angle)
    return math.cos(math.radians(off)) >= math.cos(math.radians(tol_deg)) - _EPS_COS
def _fgr_intervals(fingers):
    seq = fingers["seq"]
    total = sum(seq)
    off = -total / 2.0
    out = []
    g = fingers["gender"]
    for w in seq:
        out.append((g, off, off + w))
        off += w
        g = "F" if g == "M" else "M"
    return out


def _fingers_interleave(a, b):
    axis = _axis(a["R"])
    ia = _fgr_intervals(a["fingers"])
    axis_b = _axis(b["R"])
    sign = 1.0 if sum(axis[i] * axis_b[i] for i in range(3)) >= 0 else -1.0
    s = sum((b["pos"][i] - a["pos"][i]) * axis[i] for i in range(3))
    ib = []
    for (g, lo, hi) in _fgr_intervals(b["fingers"]):
        p1, p2 = s + sign * lo, s + sign * hi
        ib.append((g, min(p1, p2), max(p1, p2)))
    total_overlap = 0.0
    for (ga, alo, ahi) in ia:
        for (gb, blo, bhi) in ib:
            ov = min(ahi, bhi) - max(alo, blo)
            if ov <= _FGR_TOUCH + _EPS_LEN:
                continue
            if ga == gb:  # same gender, either gender, refuses
                return False
            total_overlap += ov
    return total_overlap >= _OVERLAP_MIN - _EPS_LEN
def _gen_size_ok(a, b):
    if not (a.get("match") == "size" or b.get("match") == "size"):
        return True
    ra = a["bounding"][1] if a.get("bounding") and a["bounding"][0] == "sph" else None
    rb = b["bounding"][1] if b.get("bounding") and b["bounding"][0] == "sph" else None
    if ra is None or rb is None:
        return True
    return abs(ra - rb) <= _RADIUS_TOL + _EPS_LEN


def _gen_seat_ok(a, b, tol):
    """rules.md 1.8 (0.2.0): two gen points meet within `tol`; when one row's `seat` names the other's part (by
    release name), the other sits within `tol` of that row's axis line at a signed distance along it inside
    [lo, hi], each end widened by `tol`."""
    sa, sb = a.get("seat") or {}, b.get("seat") or {}
    s = a if b.get("owner") in sa else (b if a.get("owner") in sb else None)
    if s is None:
        return _dist(a["pos"], b["pos"]) <= tol + _EPS_LEN
    o = b if s is a else a
    axis = _axis(s["R"])
    d = [o["pos"][n] - s["pos"][n] for n in range(3)]
    along = sum(d[n] * axis[n] for n in range(3))
    across = math.sqrt(sum((d[n] - along * axis[n]) ** 2 for n in range(3)))
    lo, hi = s["seat"][o["owner"]][:2]
    # rules.md 1.11: a third item is a wheel mount pair's placement allowance across the axis, read in that group only
    lim = max(tol, s["seat"][o["owner"]][2]) if len(s["seat"][o["owner"]]) > 2 and s["group"] == "wheelmount" else tol
    return across <= lim + _EPS_LEN and lo - tol - _EPS_LEN <= along <= hi + tol + _EPS_LEN


TYRE_SEAT_GROUP = "tyreseat"
WHEEL_MOUNT_GROUP = "wheelmount"


def _tyre_seat_ok(a, b):
    """rules.md 1.10: in the group `tyreseat` the two axes line up (either way round, COS_TOL) and the two
    `bounding` cyl radii (the rim's seat, the tyre's bore) agree within RADIUS_TOL; a row without a cyl radius
    does not seat."""
    if not _axes_aligned(a["R"], b["R"]):
        return False
    ba, bb = a.get("bounding") or [None], b.get("bounding") or [None]
    if ba[0] != "cyl" or bb[0] != "cyl" or len(ba) < 2 or len(bb) < 2:
        return False
    return abs(ba[1] - bb[1]) <= _RADIUS_TOL + _EPS_LEN


def _mount_ok(a, b):
    """rules.md 1.11: a wheel mount meets the tyre seat's two gates, and a keyed bore (a fourth `bounding` item "A")
    takes only a keyed carrier."""
    if not _tyre_seat_ok(a, b):
        return False
    fem, male = (a, b) if a["gender"] == "F" else (b, a)

    def keyed(x):
        bd = x.get("bounding") or []
        return len(bd) > 3 and str(bd[3]).upper() == "A"
    return not keyed(fem) or keyed(male)


def _gen_turn_ok(a, b):
    """rules.md 1.8 (0.2.0): when one gen row carries `turns`, the other row's frame read in that row's frame
    (R_s transposed times R_o) must be one of them within the axis tolerance: the cosine of the angle between,
    (trace - 1) / 2, at least COS_TOL."""
    s = a if a.get("turns") else (b if b.get("turns") else None)
    if s is None:
        return True
    o = b if s is a else a
    R = s["R"]
    st = (R[0], R[3], R[6], R[1], R[4], R[7], R[2], R[5], R[8])
    q = _mat_mul(st, o["R"])
    for t in s["turns"]:
        tr = sum(t[n] * q[n] for n in range(9))
        if (tr - 1.0) / 2.0 >= _COS_TOL - _EPS_COS:
            return True
    return False


_STOP_TOL = 0.5      # rules.md 1.12


def _past_stop(fem, male, axis):
    """rules.md 1.12: the largest overlap along the axis of a male section inside a female section narrower than
    itself by more than RADIUS_TOL (0 when none)."""
    fi = _project_intervals(fem["secs"], fem["center"], fem["R"], fem["pos"], fem["pos"], axis)
    mi = _project_intervals(male["secs"], male["center"], male["R"], male["pos"], fem["pos"], axis)
    worst = 0.0
    for (_fv, fr, flo, fhi) in fi:
        for (_mv, mr, mlo, mhi) in mi:
            if mr > fr + _RADIUS_TOL + _EPS_LEN:
                worst = max(worst, min(fhi, mhi) - max(flo, mlo))
    return worst


def snaps_match(a, b, tol=_DEFAULT_TOL):
    """Do world snaps `a` and `b` meet? Mirrors `conn.py`'s own
    `_snaps_match`, reimplemented from scratch against only the JSON
    schema's own fields."""
    if a["kind"] == "cyl" and b["kind"] == "cyl":
        if a["gender"] is None or b["gender"] is None or a["gender"] == b["gender"]:
            return False
        if a["group"] != b["group"]:  # two absent groups are equal
            return False
        if not _axes_aligned(a["R"], b["R"]):
            return False
        fem, male = (a, b) if a["gender"] == "F" else (b, a)
        axis = _axis(fem["R"])
        fam, male_fam, ov = _best_fit_section(fem, male, axis, _section_fit)
        if ov is None or ov < _OVERLAP_MIN - _EPS_LEN:
            return False

        if fam == "A" or (fam == "S" and male_fam == "S"):
            if not _roll_step90_ok(fem, male, axis):
                return False
        _, across = _along_across(a["pos"], b["pos"], axis)
        if across > tol + _EPS_LEN:
            return False
        # rules.md 1.12, the stop: between two shapes shipped verified with the word pin or axle, no male section
        # may lie inside a female section narrower than itself by more than RADIUS_TOL (a pin's collar, an axle's
        # stop), by more than STOP_TOL (0.5 LDU)
        if all(x.get("verified") and x.get("word") in ("pin", "axle") for x in (fem, male)) \
                and _past_stop(fem, male, axis) > _STOP_TOL + _EPS_LEN:
            return False
        return True

    if {a["kind"], b["kind"]} == {"cyl", "clip"}:
        cyl, clip = (a, b) if a["kind"] == "cyl" else (b, a)
        if cyl["gender"] != "M":
            return False
        if cyl["group"] != clip["group"]:
            return False
        if not _axes_aligned(cyl["R"], clip["R"]):
            return False
        axis = _axis(clip["R"])
        _fam, _male_fam, ov = _best_fit_section(clip, cyl, axis, _clip_fit)
        if ov is None or ov < _OVERLAP_MIN - _EPS_LEN:
            return False
        _, across = _along_across(cyl["pos"], clip["pos"], axis)
        return across <= tol + _EPS_LEN

    if a["kind"] == "finger" and b["kind"] == "finger":
        if a["group"] != b["group"]:
            return False
        if not _axes_aligned(a["R"], b["R"]):
            return False
        _, across = _along_across(a["pos"], b["pos"], _axis(a["R"]))
        if across > tol + _EPS_LEN:
            return False
        return _fingers_interleave(a, b)

    if a["kind"] == "gen" and b["kind"] == "gen":
        if a["group"] != b["group"]:
            return False
        if a["gender"] is None or b["gender"] is None or a["gender"] == b["gender"]:
            return False
        if not _gen_seat_ok(a, b, tol):   # 0.2.0 (rules.md 1.8): a row's `seat` widens the reach along its axis
            return False
        if not _gen_turn_ok(a, b):        # 0.2.0 (rules.md 1.8): a row's `turns` fixes the partner's turn
            return False
        if a["group"] == TYRE_SEAT_GROUP and not _tyre_seat_ok(a, b):   # rules.md 1.10: a tyre seat
            return False
        if a["group"] == WHEEL_MOUNT_GROUP and not _mount_ok(a, b):     # rules.md 1.11: a wheel mount
            return False
        g = str(a["group"] or "")
        if (g == "tyre" or g.startswith("rim")) and not _axes_aligned(a["R"], b["R"]):   # rules.md 1.10: tyre rows
            return False
        return _gen_size_ok(a, b)

    if a["kind"] == "sph" and b["kind"] == "sph":
        if a["gender"] is None or b["gender"] is None or a["gender"] == b["gender"]:
            return False
        return _dist(a["pos"], b["pos"]) <= tol + _EPS_LEN

    return False


def freedom(a, b):
    """Mirrors `conn.py`'s own `freedom()`. uses the same
    best-fit selection the meet itself uses (`_best_fit_section`, tie
    handling identical), not a second copy of the loop; `rotate` is
    `"step90"` exactly when the roll check applies to this pair (female
    A with male A, or female S with male S), `"free"` otherwise."""
    if a["kind"] == "cyl" and b["kind"] == "cyl":
        if a["gender"] is None or b["gender"] is None or a["gender"] == b["gender"]:
            return {"rotate": "locked", "slide": None}
        fem, male = (a, b) if a["gender"] == "F" else (b, a)
        axis = _axis(fem["R"])
        fam, male_fam, ov = _best_fit_section(fem, male, axis, _section_fit)
        rotate = "step90" if (fam == "A" or (fam == "S" and male_fam == "S")) else "free"
        slide = None
        if (a["slide"] or b["slide"]) and ov is not None:
            reach = max(0.0, ov - _OVERLAP_MIN)
            slide = [-reach, reach]
        return {"rotate": rotate, "slide": slide}

    if {a["kind"], b["kind"]} == {"cyl", "clip"}:
        cyl, clip = (a, b) if a["kind"] == "cyl" else (b, a)
        axis = _axis(clip["R"])
        _fam, _male_fam, ov = _best_fit_section(clip, cyl, axis, _clip_fit)
        slide = None
        if (a["slide"] or b["slide"]) and ov is not None:
            reach = max(0.0, ov - _OVERLAP_MIN)
            slide = [-reach, reach]
        return {"rotate": "free", "slide": slide}

    return {"rotate": "locked", "slide": None}


# ---------------------------------------------------------------------------
# Running the vectors.
# ---------------------------------------------------------------------------

_ROTATE_RANK = {"free": 0, "step90": 1, "locked": 2}


def _most_constrained(answers):
    """rotate ranks locked over step90 over free; slide is None
    when locked or when any edge's slide is None, else the intersection."""
    rotate = max((a["rotate"] for a in answers), key=lambda r: _ROTATE_RANK[r])
    if rotate == "locked" or any(a["slide"] is None for a in answers):
        return {"rotate": rotate, "slide": None}
    return {"rotate": rotate,
            "slide": [max(a["slide"][0] for a in answers), min(a["slide"][1] for a in answers)]}


def pair_freedom(edge_snap_pairs):
    """Part-pair freedom (rules.md section 3): a single edge reads straight
    off `freedom()`; two or more read `locked` the moment one lies on a
    different axis, or a parallel axis more than 0.5 LDU away, from the
    first edge's lower-part snap; otherwise the most constrained
    of the single-edge answers, whatever the edge order."""
    if not edge_snap_pairs:
        return None
    if len(edge_snap_pairs) == 1:
        a, b = edge_snap_pairs[0]
        return freedom(a, b)
    a0, b0 = edge_snap_pairs[0]
    ref_axis, ref_pos = _axis(a0["R"]), a0["pos"]
    for (a, _b) in edge_snap_pairs[1:]:
        ax = _axis(a["R"])
        if abs(sum(ax[n] * ref_axis[n] for n in range(3))) < _COS_TOL - _EPS_COS:
            return {"rotate": "locked", "slide": None}
        d = [a["pos"][n] - ref_pos[n] for n in range(3)]
        along = sum(d[n] * ref_axis[n] for n in range(3))
        perp = math.sqrt(sum((d[n] - along * ref_axis[n]) ** 2 for n in range(3)))
        if perp > _DEFAULT_TOL + _EPS_LEN:
            return {"rotate": "locked", "slide": None}
    return _most_constrained([freedom(a, b) for (a, b) in edge_snap_pairs])


def _match_male_fem(world, match):
    """`(male, fem)` snap dicts for one `(i, pid, j, qid)` match, or `None`
    for a kind this rule does not apply to (finger/gen/sph have no
    coaxial-duplicate concept, the release rule's own edge-multiplicity note, section
    6)."""
    i, pid, j, qid = match
    a, b = world[i][pid], world[j][qid]
    if a["kind"] == "cyl" and b["kind"] == "cyl":
        return (a, b) if a["gender"] == "M" else (b, a)
    if {a["kind"], b["kind"]} == {"cyl", "clip"}:
        return (a, b) if a["kind"] == "cyl" else (b, a)
    return None


def one_contact_one_edge(world, matches):
    """("one contact, one edge"), reimplemented from scratch
    against the JSON-only world snaps this module reads: mirrors conn.py's
    own `_one_contact_one_edge` exactly (same constant, same clustering
    rule). When one male snap meets several coaxial female snaps of the
    same other part (a near-duplicate the shadow library states twice, at
    slightly different lengths or from opposite ends -- 3062b's own
    real example, the model vector below), only the female with the
    greatest along-axis overlap against that male keeps its edge.

    Groups `matches` (`[(i, pid, j, qid), ...]`, `i`/`j` part indices,
    `pid`/`qid` snap indices) by `(part i, part j, the male snap's own
    identity)`. Within a group, clusters by axis-aligned SPAN OVERLAP
    between the female snaps (`_project_intervals`, not raw point
    distance -- two coaxial duplicates are commonly declared from opposite
    ends, `pos` values far apart): female axes must align (`|cos| >=
    0.99`), sit within `_COAXIAL_DEDUPE_TOL` (2.0 LDU) across that axis,
    and their own secs intervals, projected onto it, must actually
    overlap. Any cluster with more than one member keeps only the one with
    the greatest overlap against the shared male (`_best_fit_section`, the
    same selection `snaps_match` itself used)."""
    by_male = {}
    for match in matches:
        pair = _match_male_fem(world, match)
        if pair is None:
            continue
        male, fem = pair
        i, pid, j, qid = match
        fem_key = (j, qid) if world[j][qid] is fem else (i, pid)
        by_male.setdefault((i, j, id(male)), []).append((match, fem, male, fem_key))

    drop = set()
    for group in by_male.values():
        if len(group) < 2:
            continue
        # clusters form in female snap-id order, each against its
        # lowest-id member; a tie on overlap (within _EPS_LEN) keeps the
        # lower snap id, whatever order the matches arrived in.
        group = [(m, f, ml) for (m, f, ml, _k) in sorted(group, key=lambda it: it[3])]
        clusters = []  # [(rep_fem, [(match, fem, male), ...])]
        for item in group:
            _match, fem, _male = item
            axis = _axis(fem["R"])
            placed = False
            for rep_fem, members in clusters:
                rep_axis = _axis(rep_fem["R"])
                if abs(sum(rep_axis[n] * axis[n] for n in range(3))) < _COS_TOL - _EPS_COS:
                    continue
                _along, across = _along_across(rep_fem["pos"], fem["pos"], rep_axis)
                if across > _COAXIAL_DEDUPE_TOL + _EPS_LEN:
                    continue
                rep_ivals = _project_intervals(rep_fem["secs"], rep_fem["center"],
                                                rep_fem["R"], rep_fem["pos"], rep_fem["pos"], rep_axis)
                fem_ivals = _project_intervals(fem["secs"], fem["center"],
                                                fem["R"], fem["pos"], rep_fem["pos"], rep_axis)
                spans_overlap = any(
                    min(rhi, fhi) - max(rlo, flo) > _EPS_LEN
                    for (_rv, _rr, rlo, rhi) in rep_ivals
                    for (_fv, _fr, flo, fhi) in fem_ivals
                )
                if not spans_overlap:
                    continue
                members.append(item)
                placed = True
                break
            if not placed:
                clusters.append((fem, [item]))
        for _rep_fem, members in clusters:
            if len(members) < 2:
                continue
            best_match, best_ov = None, None
            for (match, fem, male) in members:
                axis = _axis(fem["R"])
                if fem["kind"] == "cyl" and male["kind"] == "cyl":
                    _fam, _mf, ov = _best_fit_section(fem, male, axis, _section_fit)
                else:
                    _fam, _mf, ov = _best_fit_section(fem, male, axis, _clip_fit)
                if ov is None:
                    ov = float("-inf")
                if best_ov is None or ov > best_ov + _EPS_LEN:
                    best_ov, best_match = ov, match
            for (match, _fem, _male) in members:
                if match != best_match:
                    drop.add(match)

    if not drop:
        return matches
    return [m for m in matches if m not in drop]


def _place_all(release, placements):
    """`(world, error)`: world snaps per placement, or an error naming the
    first ref the release does not know (rules.md, "a ref absent
    from the index is not in the release"; a reader refuses it rather than
    running the case with an empty part). A ref in the index with
    `file: null` is known and has no snaps."""
    world = []
    for p in placements:
        if not release.knows(p["ref"]):
            return None, f"unknown ref {p['ref']!r}: not in the release index"
        part = release.part(p["ref"])
        world.append(world_snaps(p, part) if part else [])
    return world, None


def _slide_agrees(got, want):
    """(the release rule, rules.md section 4): a slide range agrees with a vector's
    when both are null, or each end is within EPS_LEN of the vector's. The
    vector's floats are one order of arithmetic, not the only right one."""
    if got is None or want is None:
        return got is None and want is None
    return (len(got) == len(want) == 2
            and all(abs(g - w) <= _EPS_LEN for g, w in zip(got, want)))


def run_pair_case(release, case):
    """Brute-force every matching snap pair between the two placed parts
    (mirrors `graph()`'s own edge-finding, restricted to one pair), and
    compares the exact edge SET against `expect["pairs"]` -- not just
    whether the expected ones still match, so an unplanned extra match (a
    planted wrong vector, or a real matcher regression) is caught too."""
    placements = case["placements"]
    world, err = _place_all(release, placements)
    if err:
        return False, err
    if len(world) != 2:
        return False, f"a pair case must place exactly 2 parts, got {len(world)}"

    raw_matches = []
    for pid, a in enumerate(world[0]):
        for qid, b in enumerate(world[1]):
            if snaps_match(a, b):
                raw_matches.append((0, pid, 1, qid))
    matches = one_contact_one_edge(world, raw_matches)
    matches = matches + four_edges(world, matches)      # 0.2.0, rules.md 1.9
    found_pairs = [((i, pid), (j, qid)) for (i, pid, j, qid) in matches]
    found_set = {frozenset([tuple(a), tuple(b)]) for (a, b) in found_pairs}

    expect_pairs = case["expect"].get("pairs") or []
    expect_set = {frozenset([tuple(a), tuple(b)]) for (a, b) in expect_pairs}

    if found_set != expect_set:
        missing = expect_set - found_set
        extra = found_set - expect_set
        return False, f"pairs mismatch: missing={sorted(map(sorted, missing))} extra={sorted(map(sorted, extra))}"

    # the expected freedom is always compared, null included
    # (before: `if want and ...` skipped a null expectation silently).
    want = case["expect"].get("freedom")
    if expect_pairs:
        edge_snaps = [(world[a[0]][a[1]], world[b[0]][b[1]]) for (a, b) in found_pairs]
        fr = pair_freedom(edge_snaps)
        if fr["slide"] is not None and fr["slide"][0] > fr["slide"][1]:
            return False, f"inverted slide range: {fr['slide']} (rules.md section 3 clamps at 0)"
        if want is None or fr["rotate"] != want["rotate"] or not _slide_agrees(fr["slide"], want["slide"]):
            return False, f"freedom mismatch: got {fr}, want {want}"
    elif want is not None:
        return False, f"freedom mismatch: no edge, but the vector expects {want}"
    return True, "ok"


# ---------------------------------------------------------------------------
# 0.2.0: the four-stud rule, the join's turn rule, the per-word vectors.
# ---------------------------------------------------------------------------

_FOUR_DIAG = 10.0 * math.sqrt(2.0)
_FOUR_TOL = 0.75


def _stud_like(c):
    if c["kind"] != "cyl" or not c.get("secs"):
        return False
    rs = [x for x in c["secs"] if len(x) > 2 and x[0] == "R"]
    return bool(rs) and all(abs(x[1] - 6.0) <= 0.6 for x in rs) and sum(x[2] for x in rs) <= 5.0 + 1e-6


def _antistud_like(c):
    if c["kind"] != "cyl" or c["gender"] != "F" or not c.get("secs"):
        return False
    s0 = c["secs"][0]
    return len(s0) > 2 and s0[0] in ("R", "S") and abs(s0[1] - 6.0) <= 0.6


def four_edges(world, matches):
    """rules.md 1.9 (0.2.0, the engine): a stud-sized antistud that meets no connector, whose mouth sits at
    the base of four parallel studs of ONE other part (each pointing into the mouth, at most 0.75 LDU along its
    axis from the mouth and 10 sqrt 2 LDU across, within 0.75), their centre within 0.75 LDU of the mouth, is
    joined to that part by an edge of kind four, unless the two parts already share an edge. The edge is written
    (antistud, the first of the four studs in snap order). Returns matches `(i, pid, j, qid)`, i < j."""
    used = set()
    joined = set()
    for (i, pid, j, qid) in matches:
        used.add((i, pid))
        used.add((j, qid))
        joined.add((min(i, j), max(i, j)))
    out = []
    for gi, snaps in enumerate(world):
        for fid, f in enumerate(snaps):
            if (gi, fid) in used or not _antistud_like(f):
                continue
            ax = _axis(f["R"])
            by_part = {}
            for hi, hs in enumerate(world):
                if hi == gi:
                    continue
                for sid, st in enumerate(hs):
                    if st["gender"] != "M" or not _stud_like(st) or not _axes_aligned(f["R"], st["R"]):
                        continue
                    sa = _axis(st["R"])
                    if sum(ax[n] * sa[n] for n in range(3)) < 0:
                        continue
                    al, ac = _along_across(f["pos"], st["pos"], ax)
                    if al <= _FOUR_TOL and abs(ac - _FOUR_DIAG) <= _FOUR_TOL:
                        by_part.setdefault(hi, []).append((sid, st))
            for hi, ss in sorted(by_part.items()):
                if len(ss) < 4:
                    continue
                cx = [sum(st["pos"][n] for _s, st in ss) / len(ss) for n in range(3)]
                if _dist(cx, f["pos"]) > _FOUR_TOL:
                    continue
                if (min(gi, hi), max(gi, hi)) in joined:
                    continue
                sid = ss[0][0]
                out.append((gi, fid, hi, sid) if gi < hi else (hi, sid, gi, fid))
    return out


def _is_ball(c):
    return c["kind"] == "sph" or (c["kind"] == "gen" and bool(c.get("bounding")) and c["bounding"][0] == "sph")


def _a_overlap(fem, male, axis):
    """rules.md 7: some cross (A) section of the female overlaps some cross section of the male by at
    least OVERLAP_MIN along the axis."""
    fi = _project_intervals(fem["secs"], fem["center"], fem["R"], fem["pos"], fem["pos"], axis)
    mi = _project_intervals(male["secs"], male["center"], male["R"], male["pos"], fem["pos"], axis)
    for (fv, _fr, flo, fhi) in fi:
        if _shape_family(fv) != "A":
            continue
        for (mv, _mr, mlo, mhi) in mi:
            if _shape_family(mv) == "A" and min(fhi, mhi) - max(flo, mlo) >= _OVERLAP_MIN - _EPS_LEN:
                return True
    return False


def _same_line(edge_snaps):
    a0 = _axis(edge_snaps[0][0]["R"])
    p0 = edge_snaps[0][0]["pos"]
    for (a, b) in edge_snaps[1:]:
        for c in (a, b):
            ax = _axis(c["R"])
            if abs(abs(sum(ax[n] * a0[n] for n in range(3))) - 1.0) > 1e-3:
                return False
            if _along_across(p0, c["pos"], a0)[1] > _DEFAULT_TOL + _EPS_LEN:
                return False
    return True


def turn_rule(edge_snaps, four=False, click=False):
    """rules.md 7 (0.2.0): the join's turn rule for the edges between two parts."""
    if not edge_snaps:
        return None
    if len(edge_snaps) > 1 and not _same_line(edge_snaps):
        return {"rule": "fixed"}
    a, b = edge_snaps[0]
    kinds = {a["kind"], b["kind"]}
    if four:
        return {"rule": "free", "about": "axis"}
    if kinds == {"cyl"}:
        for (x, y) in edge_snaps:
            if freedom(x, y)["rotate"] == "step90":
                return {"rule": "steps", "about": "axis", "step": 90.0}
            fem, male = (x, y) if x["gender"] == "F" else (y, x)
            if _a_overlap(fem, male, _axis(fem["R"])):
                return {"rule": "steps", "about": "axis", "step": 90.0}
        return {"rule": "free", "about": "axis"}
    if kinds == {"cyl", "clip"}:
        return {"rule": "free", "about": "axis"}
    if kinds == {"finger"}:
        if click:
            return {"rule": "detents", "about": "axis", "step": 22.5, "held_within": 1.0}
        return {"rule": "free", "about": "axis"}
    if _is_ball(a) or _is_ball(b):
        return {"rule": "ball", "about": "point"}
    if kinds == {"gen"}:
        s = a if a.get("turns") else (b if b.get("turns") else None)
        if s is not None:
            return {"rule": "turns", "about": "axis", "turns": s["turns"]}
        return {"rule": "free", "about": "axis"}
    return {"rule": "free", "about": "axis"}


def finger_turn_deg(a, b):
    """rules.md 7: the turn from finger row a's local X axis to row b's, right-handed about a's axis, [0, 360)."""
    t = _axis(a["R"])

    def proj(R):
        v = (R[0], R[3], R[6])
        d = sum(v[n] * t[n] for n in range(3))
        w = [v[n] - d * t[n] for n in range(3)]
        m = math.sqrt(sum(x * x for x in w)) or 1.0
        return [x / m for x in w]
    xa, xb = proj(a["R"]), proj(b["R"])
    cr = (xa[1] * xb[2] - xa[2] * xb[1], xa[2] * xb[0] - xa[0] * xb[2], xa[0] * xb[1] - xa[1] * xb[0])
    return math.degrees(math.atan2(sum(cr[n] * t[n] for n in range(3)), sum(xa[n] * xb[n] for n in range(3)))) % 360.0


def _turn_agrees(got, want):
    if got is None or want is None:
        return got is None and want is None
    if got.get("rule") != want.get("rule") or got.get("step") != want.get("step"):
        return False
    if want.get("rule") == "turns":
        return all(abs(x - y) <= 1e-6 for t, u in zip(got["turns"], want["turns"]) for x, y in zip(t, u))
    return True


def run_join_case(release, case):
    """A per-word vector (0.2.0, `vectors.json` `joins`): the meeting pairs as a pair case (the four rule
    included), conn's freedom, the join's turn rule, and a click hinge's held. `holds` (no solid in solid) is
    the engine's answer from the meshes; the data cannot check it and this reader does not try."""
    world, err = _place_all(release, case["placements"])
    if err:
        return False, err
    raw = [(0, pid, 1, qid) for pid, a in enumerate(world[0]) for qid, b in enumerate(world[1]) if snaps_match(a, b)]
    matches = one_contact_one_edge(world, raw)
    fours = four_edges(world, matches)
    found = {frozenset([(i, p), (j, q)]) for (i, p, j, q) in matches + fours}
    want = {frozenset([tuple(a), tuple(b)]) for (a, b) in (case["expect"].get("pairs") or [])}
    if found != want:
        return False, f"pairs mismatch: missing={sorted(map(sorted, want - found))} extra={sorted(map(sorted, found - want))}"
    edge_snaps = [(world[i][p], world[j][q]) for (i, p, j, q) in matches + fours]
    if matches or fours:
        fr = pair_freedom(edge_snaps)
        w = case["expect"].get("freedom")
        if w is None or fr["rotate"] != w["rotate"] or not _slide_agrees(fr["slide"], w["slide"]):
            return False, f"freedom mismatch: got {fr}, want {w}"
    parts = [release.part(p["ref"]) or {} for p in case["placements"]]
    click = any(p.get("click") for p in parts)
    tr = turn_rule(edge_snaps, four=bool(fours) and not matches, click=click)
    if not _turn_agrees(tr, case["expect"].get("turn")):
        return False, f"turn mismatch: got {tr}, want {case['expect'].get('turn')}"
    if "held" in case["expect"]:
        fg = [(a, b) for (a, b) in edge_snaps if a["kind"] == "finger"]
        d = finger_turn_deg(*fg[0])
        off = d - round(d / 22.5) * 22.5
        if (abs(off) <= 1.0) != case["expect"]["held"]:
            return False, f"held mismatch: finger turn {d:.3f}, want held {case['expect']['held']}"
    return True, "ok" + ("" if case["expect"].get("holds", True) or not (matches or fours) else
                         " (meets; the engine's solid test refuses it, not checkable from the data)")


def run_model_case(release, case):
    placements = case["placements"]
    world, err = _place_all(release, placements)
    if err:
        return False, err
    raw_matches = []
    for i in range(len(world)):
        for j in range(i + 1, len(world)):
            for pid, a in enumerate(world[i]):
                for qid, b in enumerate(world[j]):
                    if snaps_match(a, b):
                        raw_matches.append((i, pid, j, qid))
    matches = one_contact_one_edge(world, raw_matches)
    matches = matches + four_edges(world, matches)      # 0.2.0, rules.md 1.9
    found = {frozenset([(i, pid), (j, qid)]) for (i, pid, j, qid) in matches}
    expect = set()
    for edge in case["expect"]["edges"]:
        (pi, pid), (qi, qid) = edge
        expect.add(frozenset([(pi, pid), (qi, qid)]))
    if found != expect:
        missing = expect - found
        extra = found - expect
        return False, f"edge mismatch: missing={sorted(map(sorted, missing))} extra={sorted(map(sorted, extra))}"
    return True, "ok"


def _is_orthonormal(M, tol=1e-3):
    """ is `M` a proper rotation/reflection (every column
    unit length, every pair of columns perpendicular)? Mirrors `conn.py`'s
    own `_is_orthonormal`."""
    cols = ((M[0], M[3], M[6]), (M[1], M[4], M[7]), (M[2], M[5], M[8]))
    for c in cols:
        n = math.sqrt(c[0] * c[0] + c[1] * c[1] + c[2] * c[2])
        if abs(n - 1.0) > tol:
            return False
    for i in range(3):
        for j in range(i + 1, 3):
            if abs(sum(cols[i][k] * cols[j][k] for k in range(3))) > tol:
                return False
    return True


def _det3(M):
    return (M[0] * (M[4] * M[8] - M[5] * M[7])
            - M[1] * (M[3] * M[8] - M[5] * M[6])
            + M[2] * (M[3] * M[7] - M[4] * M[6]))


def _is_proper_rotation(M, tol=1e-3):
    """(the release rule: "ori is always a proper rotation"):
    orthonormal AND determinant >= -tol (a reflection, determinant -1, is
    no longer accepted here, unlike the weaker check -- a quaternion,
    which is what a real consumer (a 3D engine) turns `ori` into, has no
    representation for a reflection at all)."""
    return _is_orthonormal(M, tol) and _det3(M) >= -tol


def check_orthonormal_ori(release_dir):
    """+ "--check rejects any [ori] that isn't
    [orthonormal]" and, any with determinant < 0 too, not only
    non-orthonormal ones. Walks every distinct part file the manifest's own
    index names (a moved ref's own file is checked once, not once per
    alias), checking every shape's own `ori` and every snap's own ori
    OVERRIDE (the optional 5th tuple element, the release rule section 4: "an instance
    whose orientation differs from its shape's carries its own ori as a
    fifth item"). Returns `(ok, bad)`, `bad` a list of `(file, what, ori,
    reason)`."""
    with open(os.path.join(release_dir, "manifest.json"), encoding="utf-8") as f:
        manifest = json.load(f)
    seen_files = set()
    bad = []

    def check_one(fname, what, ori):
        if not _is_orthonormal(ori):
            bad.append((fname, what, ori, "not orthonormal"))
        elif _det3(ori) < -1e-3:
            bad.append((fname, what, ori, "determinant < 0 (not a proper rotation)"))

    for entry in manifest["index"].values():
        fname = entry.get("file")
        if not fname or fname in seen_files:
            continue
        seen_files.add(fname)
        with open(release_path(release_dir, fname), encoding="utf-8") as fh:
            part = json.load(fh)
        for idx, shape in enumerate(part["shapes"]):
            check_one(fname, f"shape {idx}", tuple(shape["ori"]))
        for snap in part["snaps"]:
            if len(snap) > 4:
                check_one(fname, f"snap {snap[0]} override", tuple(snap[4]))
    return (len(bad) == 0), bad


def check(release_dir):
    """(ok, report). Never raises on a broken release: what cannot be read is a failure with its cause. A run that
    checked no vector case does not pass."""
    lines = [f"conn release --check {release_dir}"]
    n_pass = n_fail = 0
    try:
        from .conn_release_files import check_files
    except ImportError:           # run as a script: the module sits beside this file
        from conn_release_files import check_files
    files_ok, files_lines = check_files(release_dir)
    lines += files_lines
    n_pass += files_ok
    n_fail += not files_ok

    try:
        ortho_ok, bad = check_orthonormal_ori(release_dir)
        msg = "every ori is a proper rotation" if ortho_ok else f"{len(bad)} bad ori"
    except (OSError, ValueError, KeyError, IndexError, TypeError) as e:
        ortho_ok, bad, msg = False, [], f"the part files cannot be read ({type(e).__name__}: {e})"
    lines.append(f"  [{'PASS' if ortho_ok else 'FAIL'}] proper rotation ori: {msg}")
    for (fname, what, ori, reason) in bad[:10]:
        lines.append(f"    {fname} {what}: {ori} ({reason})")
    n_pass += ortho_ok
    n_fail += not ortho_ok

    try:
        release = Release(release_dir)
        with open(os.path.join(release_dir, "vectors.json"), encoding="utf-8") as f:
            vectors = json.load(f)
        if not isinstance(vectors, dict):
            raise ValueError("vectors.json is not a JSON object")
    except (OSError, ValueError) as e:
        lines.append(f"  [FAIL] vectors: cannot be read ({e})")
        lines.append(f"{n_pass} passed, {n_fail + 1} failed, {n_pass + n_fail + 1} total; 0 vector cases checked")
        return False, "\n".join(lines)

    n_cases = 0
    for what, run, label in (("pairs", run_pair_case, lambda c: f"pair {c.get('name')}"),
                             ("joins", run_join_case, lambda c: f"join {c.get('word')} {c.get('name')}"),
                             ("models", run_model_case, lambda c: f"model {c.get('name')}")):
        for case in vectors.get(what) or []:
            n_cases += 1
            try:
                ok, msg = run(release, case)
            except (OSError, ValueError, KeyError, IndexError, TypeError, ZeroDivisionError) as e:
                ok, msg = False, f"the case cannot be run on this release ({type(e).__name__}: {e})"
            lines.append(f"  [{'PASS' if ok else 'FAIL'}] {label(case)}: {msg}")
            n_pass += ok
            n_fail += not ok
    if n_cases == 0:
        lines.append("  [FAIL] vectors: no case to check (a run that checked nothing does not pass)")
        n_fail += 1
    lines.append(f"{n_pass} passed, {n_fail} failed, {n_pass + n_fail} total; {n_cases} vector cases checked")
    return n_fail == 0, "\n".join(lines)


def unreadable(release_dir):
    """None when `release_dir` is a folder holding a manifest that reads as a JSON object, else why not. A release
    that cannot be read at all is refused input (exit 2), not a release that failed its checks (exit 1)."""
    if not os.path.isdir(release_dir):
        return "no such folder" if not os.path.exists(release_dir) else "not a folder"
    try:
        with open(os.path.join(release_dir, "manifest.json"), encoding="utf-8") as f:
            manifest = json.load(f)
    except (OSError, ValueError) as e:
        return f"manifest.json cannot be read ({type(e).__name__}: {e})"
    if not isinstance(manifest, dict):
        return "manifest.json is not a JSON object"
    return None


def run_cli(release_dir, prog):
    """The command's answer: the report and 0 when every check passes, 1 when one fails; 2 and a message on stderr
    when the release cannot be read at all."""
    why = unreadable(release_dir)
    if why:
        print(f"{prog}: cannot read the release {release_dir}: {why}", file=sys.stderr)
        return 2
    ok, report = check(release_dir)
    print(report)
    return 0 if ok else 1


def main(argv):
    ap = argparse.ArgumentParser(prog="skridtvis conn release --check")
    ap.add_argument("dir")
    args = ap.parse_args(argv)
    return run_cli(args.dir, ap.prog)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
