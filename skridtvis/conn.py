# SPDX-License-Identifier: Apache-2.0
"""The connection database.

Gives every LDraw part its connection points ("snaps": studs, anti-studs, clips,
bars, technic pins/holes, axles, ball joints, generic connectors) and every model
its connection graph, built from those snaps in world space.

Sources, in precedence order (own numbering, and the `source`
tag a Conn carries):

  1. `skridtvis/conn_overrides/`: corrections, one file per part (`conn_overrides/README.md`).
     A full override, `<part>.json` (`source="override"`), replaces sources 2-4 for that
     part; a patch, `<part>.patch.json`, drops and adds rows on top of what sources 2-4
     give, and what it does not drop stays.
  2. The LDCad shadow library (the folder `$SKRIDTVIS_SHADOW`): snap metas in a same-named shadow file,
     `source="shadow"`.
  3. Inheritance: a part with no shadow file of its own still gets every snap its
     LDraw subfile tree brings in, recursively, each one carrying whatever `source`
     tag it was actually defined under (so a plain brick's top studs still read
     `source="shadow"`, because that is where stud.dat's own meta line lives; only
     the *part* is said to be covered by inheritance, via `coverage()`, never the
     individual Conn).
  4. Derived fallback, only when 1-3 give a part nothing at all: geometric stud/
     anti-stud primitive detection, `source="derived"`. It finds only studs and
     anti-studs, nothing else, so a novel custom part whose only feature is e.g. a
     clip gets nothing here and reads `coverage() == "none"`.

`coverage(part_name)` is a part-level classification, distinct from any one Conn's
`source`: `"override"`/`"shadow"` if the part has its own override/shadow file,
`"inherited"` if it has neither but still got something through its children,
`"derived"` if even that was empty and the geometric fallback found something,
`"none"` if nothing was found anywhere.

## The LDCad snap meta grammar

Implemented from LDCad's documentation of its meta commands,
https://www.melkert.net/LDCad/tech/meta (read 2026-09-25). What follows paraphrases
that grammar and quotes a few of its sentences, each marked as a quote.

A line `0 !LDCAD SNAP_XXX [k=v] [k=v] ...` is an active meta; `0 //!LDCAD ...` is
commented out and ignored. Attribute keys are matched case-
insensitively (`ID=` and `id=` both appear in real shadow files for the same
property; every attribute is lower-cased on parse).

- **SNAP_CLEAR** `[id=string]`: drops every snap gathered for the current part
  *so far* whose `id` matches (or, with no `id`, drops everything gathered so
  far), before any later meta lines in the same shadow file add more. Since a
  part's shadow file is a separate document from its LDraw geometry (never
  interleaved line-by-line with it), "gathered so far" is modelled as: every
  snap inherited from this part's own type-1 children, in file order, forms the
  starting accumulator; the shadow file's own meta lines are then replayed on
  top of it top to bottom, so an own-file SNAP_CLEAR *can* remove snaps that
  came from a child primitive (this is explicitly the documented use case: an
  axle-hole primitive used decoratively inside a bigger shape, cf. 3673.dat's
  own `SNAP_CLEAR` before it redefines the pin's two cylinders).
- **SNAP_INCL** `[ID=] [ref=] [pos=] [ori=] [scale=] [grid=]`: adds another
  shadow file's own snap set (not the referenced file's inherited ones -- "non
  recursively" is read here as "does not itself re-walk that file's LDraw
  children", only its own shadow meta lines), transformed by `pos`/`ori` (and,
  with `grid`, once per grid cell). `scale` is parsed but not applied (see
  Limitations). If `ID` is given, every Conn this SNAP_INCL produces is
  re-tagged with that id, so a later, higher-level SNAP_CLEAR can drop the
  whole included set as one unit, per the spec's own wording for that property.
- **SNAP_CYL** `[id=] [group=] [gender=male] [caps=one] [secs=] [center=false]
  [slide=false] [pos=] [ori=] [scale=none] [mirror=cor] [grid=]`: a cylindrical
  hole or pin. `secs` is a sequence of `shapeVariant radius length` triples
  along the shape's local -Y axis (`R` round, `A` axle, `S` square, `_L`/`L_`
  radius-flex extensions of the previous/next block, folded into the `R`
  family for matching purposes here). `caps` is stored as given; this module
  does not model insertion depth from it (see Limitations).
- **SNAP_CLP** `[ID=] [radius=4.0] [length=8.0] [pos=] [ori=] [center=]
  [slide=] [scale=none] [mirror=none]`: a clip. Clips have no `gender`
  attribute in the grammar; they are always female and only ever tested
  against a male SNAP_CYL, in the spec's words ("Clips are always of
  the female gender and will be tested against male cylinder shapes"). Stored
  here as `kind="clip"`, `gender="F"`, `secs=[("R", radius, length)]` so the
  same secs-shaped matching code that handles cylinders can compare a clip's
  radius against a bar's.
- **SNAP_FGR** `[ID=] [group=] [genderOfs=male] [seq=] [radius=] [center=]
  [pos=] [ori=] [scale=none] [mirror=none]`: interlocking fingers (hinges).
  The spec tests finger shapes only among themselves. This module matches two
  finger snaps on opposite `genderOfs`, aligned axis and close position, whose
  `seq` widths interleave (see Limitations).
- **SNAP_GEN** `[ID=] [group=] [gender=male] [pos=] [ori=] [bounding=]
  [scale=none] [mirror=none]`: an oddly-shaped connector (electric plugs,
  window glass, ball joints). "Matching is done only among generic metas
  themselves based on the group name alone" (spec) -- **including when `group`
  is absent on both sides**: an ungrouped SNAP_GEN is its own default bucket
  and must still match another ungrouped one (this is the real-world case for
  every ball-joint primitive in the shadow library, e.g. joint8ball.dat /
  joint8socket1.dat, neither of which carries a `group` attribute at all).
  Requiring a *truthy* group on both sides, rather than plain equality
  (`None == None` included), is a bug this module deliberately avoids: it
  would silently disconnect every ball joint in the checked models. `group` is an
  optional field of `Conn` (default `None`), after the ten positional ones.
  `bounding` (`pnt` / `box x y z` / `cube s` / `cyl r l` / `sph r`) is parsed
  into `secs` as `[(shape, *numbers)]` and used only for a coarse distance
  margin (see Limitations), never true shape-overlap.
- **SNAP_SPH** (deprecated by LDCad in favour of SNAP_GEN `bounding=sph`, and
  not used by the shadow library today; read anyway, as `kind="sph"`): gender-opposite, distance-only match,
  no axis requirement (the spec: "orientation ... currently unused for
  matching").

### `grid`, generalised

The published page documents only a 2-axis grid: `[C] Xcnt [C] Zcnt Xstep
Zstep` (e.g. `C 4 C 2 20 20` for a stud's 4x2 grid). Real shadow-library data
(e.g. 2583.dat, 64566.dat, 30056s01.dat, several dozen more) contains grids
that do not parse under that grammar without losing tokens, such as
`grid=1 2 1 0 -76 0` (six raw tokens, no `C` markers at all). Counting exactly
2 count-fields and 2 step-fields cannot consume six tokens; the pattern only
resolves as **3** count-fields and **3** step-fields: `Xcnt Ycnt Zcnt Xstep
Ystep Zstep`, i.e. the same grammar with the (usually implicit, always-1,
never-stepped) Y axis spelled out. This module infers which arity applies from
the token count alone: let `nC` be the number of literal `C` tokens and
`total` the token count; `n = (total - nC) / 2` (always an integer across
every grid string found in this library); `n == 2` reads the documented
(X, Z) form, `n == 3` reads (X, Y, Z). A grid string that does not satisfy
this (non-integer `n`, or `n` outside {2, 3}) is treated as unparseable and
falls back to a single ungridded cell at `pos`, never a crash.

## Matching (`Graph.graph`, `_snaps_match`)

Two snaps meet when their kind/gender are
compatible, their axes are parallel or antiparallel within tolerance, their
*shapes* overlap along that shared axis by at least the minimum insertion
(not their origins, and never touching end to end), across-axis offset is
within tolerance, and their `secs` profiles actually fit each other (family
*and* radius). Concretely, by kind pair:

- **cyl-cyl** (stud/anti-stud, pin/pin-hole, axle/axle-hole): opposite
  gender; axis alignment `|cos| >= 0.99` (about 8 degrees, loose enough for a
  real model export's floating-point noise). Each side's `secs` blocks are laid
  out as cumulative intervals along the axis (`_secs_intervals`, honouring
  `center`); every female/male section pair is tested with `_section_fit`
  (the R/S/A rule -- see its docstring for the exact per-family radius
  rule, since it is asymmetric and keyed on the *female's* family, not a
  simple set intersection); the largest overlap among the pairs that fit at
  all (`_cyl_overlap`, via the shared `_best_fit_section`) must be >=
  `_OVERLAP_MIN` (1.0 LDU, the SAME fixed minimum whether or not either
  side sets `slide` -- slide is residual freedom once connected,
  never a gap allowance, so touching end to end never meets). Across-axis
  offset <= `tol`.
- **cyl-clip** (a bar into a clip): the cylinder must be male; axis aligned;
  overlap (`_clip_overlap`, via `_best_fit_section` and `_clip_fit`) >=
  `_OVERLAP_MIN`, using only the male secs SECTION that is itself within
  `_CLIP_RADIUS_TOL` (1.5 LDU) of the clip's own radius (fixes the old
  bug of gating on the largest section of the whole male bar, which refused
  every clip for a bar with any wider stop or stud end elsewhere on its own
  profile); same across-axis rule.
- **finger-finger** : `group` fields equal (including both
  `None`); axis aligned; across-axis position within `tol`; then
  `_fingers_interleave`: each side's own `seq` widths are laid out as
  alternating-gender intervals ALWAYS centred on `pos` (`_fgr_intervals`,
  regardless of the Conn's own `center` flag -- real shadow-library hinge
  data never states `center=true` even though every real hinge pair's own
  frames are concentric; a non-centred layout only coincidentally meshes),
  starting from its own `genderOfs` (the spec's own wording, "the gender of
  the first finger of the shape" -- not a claim about how the *other* side's
  comb must be labelled, which real click-hinge data contradicts: both halves
  of an actual LDraw hinge pair can and do declare the same `genderOfs`); the
  two combs mesh when no same-gender pair of segments (either gender) collides by more than `_FGR_TOUCH` (0.01 LDU: real interleaving
  teeth commonly land exactly boundary-to-boundary, a few thousandths of an
  LDU of float noise from the composed transform chain) and the summed
  opposite-gender overlap is at least `_OVERLAP_MIN`.
- **gen-gen**: `group` fields equal (including both `None`), opposite
  gender, position within the same fixed `tol` as every other kind (not
  a loosened multiple of it), and, when either side declares `match="size"`
  (a real shadow-library attribute -- the shadow library's own ball-joint
  snippets, not in the published grammar page -- seen on every ball-joint
  SNAP_GEN this module has data for), `_gen_size_ok`: the two `bounding`
  sizes (sph radius only; other bounding shapes are not gated, a documented
  gap) must also be within `_RADIUS_TOL`.
- **sph-sph**: opposite gender, no axis check, distance within the same fixed
  `tol` (was `tol + 0.5 * max(radius)`).

Caps play no part in any of this: SNAP_CYL/CLP's `caps` attribute is
parsed and stored, never read by the matcher. Collision (would this insertion
actually clash with some OTHER part's geometry) is out of scope for this
module entirely -- a downstream consumer's job, not the connection database's.

## What the matcher cannot yet handle

- No true interference/radius-fit modelling for technic pins into beam holes:
  a friction pin's oversized ridge and a beam hole's constriction are, by
  design, a radius *mismatch* smaller than the `_RADIUS_TOL`; this
  module still cannot tell a genuine but very loose fit from a coincidental
  near-miss between two same-family, same-radius-class cylinders that were
  never meant to mate.
- SNAP_FGR interleaving is read off each side's own `seq` widths along
  the shared axis, alternating gender from `genderOfs`; it is a documented
  judgement call (the LDCad spec gives no cross-comb matching rule at all,
  confirmed against the published page directly), not a verified reading of
  LDCad's own internal algorithm, and it still does not model finger *radius*
  (bevel) fit, only width and axial position.
- The derived fallback (source 4) only ever finds studs and anti-studs
  and the targeted tube
  derivation only ever runs for its own six named parts; a wholly custom part
  whose only real feature is a clip, pin, or generic connector gets nothing
  from either and reads `coverage() == "none"`.
- SNAP_INCL's own `scale` attribute (a second, separate `scale`, on the
  SNAP_INCL meta line itself, not on the included snaps) is parsed but never
  applied to the included geometry's positions; the scale/mirror rule only
  covers ordinary type-1 subfile inheritance.
- Residual freedom (`freedom`/`Graph.freedom`) is only modelled for
  cyl-cyl and cyl-clip pairs; finger, gen and sph pairs read the conservative
  default (`{"rotate": "locked", "slide": None}`).
- Edge dedupe: identical-shape duplicate snaps on a single part are collapsed, but the edges are still one row per matched snap PAIR, so a
  part pair with several compatible snaps (e.g. 2780's two half-pin snaps
  plus its whole-pin snap, all meeting the same hole) still gives several
  edges; `Graph.part_edges()` collapses those to one row per part pair for a
  consumer that wants contacts, not individual snap matches.
- A cyclic subfile reference (A includes B includes A) is guarded by seeding
  the memo cache with an empty placeholder before recursing, so it cannot
  infinite-loop, but the cycle itself silently contributes nothing rather
  than being reported as a library defect.
- Embedded-part resolution is per-model, keyed by a per-model token (`_model_key`, never an address); it does not
  also strip BrickLink/Rebrickable print-suffix variants (e.g. `3069bpb856`)
  down to their base part when the exact suffixed name has no library or
  embedded part entry of its own (about 79 parts across the checked models);
  such a part reads as having no snaps.

## Tolerances, stated once

`_OVERLAP_MIN = 1.0` (the minimum along-axis section overlap for a
cyl-cyl or cyl-clip pair; a pair at exactly 1.0 meets, the comparison is
`< _OVERLAP_MIN`); axis alignment `|cos| >= 0.99` (about 8 degrees);
across-axis `tol` (the `graph(tol=...)` parameter, default and release value
0.5 LDU, used identically for cyl/clip/finger/gen/sph); `_FGR_TOUCH = 0.01`
(the float touch allowance); `_RADIUS_TOL = 1.0` (the "equal
radius" window, reused by the `match="size"` gate); `_CLIP_RADIUS_TOL = 1.5`
(the clip's own, separate, wider radius gate). every one of
these thresholds carries one epsilon in the permissive direction,
`_EPS_LEN = 1e-6` on lengths and radii and `_EPS_COS = 1e-9` on cosines
(see `_axes_aligned`). `graph(tol=...)` stays a
parameter for experiments; the release and every vector in this module's own
test suite use the default. Known, accepted false negatives at this
tolerance are not loosened for: stud pairs 0.5-1.5 LDU off across in a
model file stay refused, and the calibration report lists them as file
imprecision, not a matcher gap.

## The graph (`graph`)

Built with a spatial hash (cell size 20 LDU, matching a stud's own spacing)
rather than all-pairs, so a several-thousand-part model graphs in well under
30 s. A Conn is registered in every cell its own
*shape* crosses (`_bbox_cells`, the axis-aligned bounding box of its secs
extent, padded by `tol`), not only the single cell around its `pos` -- a long
bar or axle's matching region can be 30-60+ LDU from its own origin, entirely
outside the old fixed +-1 (later +-3) cell radius around that single point.
Each unordered pair of Conns sharing at least one cell is tested exactly once
(the outer loop only ever looks at candidates with a strictly higher index).
"""
import argparse
import dataclasses
import itertools
import json
import math
import os
import re
import sys
import weakref
from dataclasses import dataclass

from . import ldraw

# The LDCad shadow library is an input the user supplies: SKRIDTVIS_SHADOW names its folder (the one holding `p/` and
# `parts/`). Unset, SHADOW is a path that cannot exist and the first read says what to do.
_UNSET_SHADOW = os.path.join(os.sep, "skridtvis-shadow-folder-is-not-set")
SHADOW = os.environ.get("SKRIDTVIS_SHADOW") or _UNSET_SHADOW
SHADOW_HELP = ("set the environment variable SKRIDTVIS_SHADOW to the folder of the LDCad shadow library, the one that "
               "holds the `p` and `parts` folders (see the README for where to get it)")
OVERRIDES_DIR = os.path.join(os.path.dirname(__file__), "conn_overrides")

_MAX_DEPTH = 12
_CELL = 20.0

KIND_MAP = {
    "SNAP_CYL": "cyl",
    "SNAP_CLP": "clip",
    "SNAP_FGR": "finger",
    "SNAP_GEN": "gen",
    "SNAP_SPH": "sph",
}

# Reused from ldraw.py's own top-stud detection (source 4, derived fallback).
STUD_PRIMS = ldraw.TOP_STUDS
# Open-tube anti-stud primitives. Best-effort, not exhaustive (Limitations, above):
# these are the common LDraw primitive names for a plain 4-post anti-stud tube.
# `stud3.dat` and `stud3a.dat` left this set (they are the underside
# MALE pin primitives; s/2566s01 and s/2566bs01 shipped a verified `F R 6 20`
# inside a solid pin from them), and so did `stud17a.dat` (a top stud, inert
# here). The set is now the open-tube family only, the same three
# names `TUBE_PRIMS` uses.
ANTISTUD_PRIMS = {"stud4.dat", "stud4a.dat", "stud18a.dat"}
DERIVED_STUD_SECS = [("R", 6.0, 4.0)]
DERIVED_ANTISTUD_SECS = [("R", 6.0, 4.0)]


def _xz_radius_scale(M):
    """the factor a composed reference `M` scales a primitive's
    radius by, or None when that primitive is not of System size under
    `M`. `M`'s local X and Z columns must have one length (a round bore,
    not an ellipse; equal within `_SCALE_TOL`, the same relative tolerance
    the scale reading uses, since LDraw matrices written to 3 or 4
    decimals leave a rotated column 0.9999 long), and the effective radius,
    6 times that length, must be 6 within `_RADIUS_TOL + _EPS_LEN`.
    98220's centre tube (`stud4.dat` under `-2 0 0 0 -17 0 0 0 -2`) is a
    Duplo bore of radius 12, not an anti-stud, and gets nothing. A caller
    that passes the gate derives its snap at the nominal radius 6: the gate
    decides whether the primitive is a System anti-stud, not its size."""
    sx, _sy, sz = _scale_factors(M)
    if abs(sx - sz) > _SCALE_TOL * max(1.0, sx, sz):
        return None
    if abs(6.0 * sx - 6.0) > _RADIUS_TOL + _EPS_LEN:
        return None
    return sx


@dataclass
class Conn:
    kind: str        # 'cyl' | 'clip' | 'finger' | 'gen' | 'sph'
    gender: object   # 'M' | 'F' | None
    pos: tuple        # 3 floats, LDU, part frame
    R: tuple          # 9 floats, row-major, LDraw convention (same as ldraw._mul/_app)
    secs: list        # [(shapeVariant, *floats)], meaning depends on kind (see module docstring)
    caps: object      # 'none' | 'one' | 'two' | 'A' | 'B' | None
    grid: object      # None, or the (dx, dy, dz) local offset this Conn's grid cell was expanded from
    slide: bool
    id: object        # the meta's own `id`/`ID` attribute, or None
    source: str       # 'override' | 'shadow' | 'derived'
    group: object = None   # SNAP_GEN/SNAP_CYL/SNAP_FGR's optional `group`; see module docstring
    center: bool = False    # whether `secs` (or SNAP_FGR's `seq`) is
                             # centred on `pos` rather than starting at it; load-bearing for shape-overlap
                             # matching.
    seq: tuple = ()  # SNAP_FGR only: each finger's own width, in file order, starting from
                      # the meta's own `genderOfs`. Empty for every other kind.
    scale: str = "none"   # the meta's own `scale` attribute
                           # ('none'/'YOnly'/'ROnly'/'YandR', LDCad's own default 'none'),
                           # governing whether THIS Conn survives being inherited through a
                           # scaled type-1 reference one level further up, and how its own
                           # `secs`/`seq` numbers are rescaled when it does. Kept on the Conn
                           # (not consumed once) because a chain of nested scaled references
                           # re-tests the same declared permission at every level.
    match: object = None   # SNAP_GEN's optional `match` attribute ('size' seen in real data;
                            # not in the published grammar page but load-bearing shadow-library
                            # data). None (not stated) means group/gender
                            # alone decide a gen-gen match.
    mirror: str = "cor"   # the meta's own `mirror` attribute
                           # ('none'/'cor'; when the meta does not state it, LDCad's own default
                           # for its kind: 'cor' for a cylinder, "corrected by flipping one of
                           # the radius axis'", 'none' for a clip, fingers, a generic snap and a
                           # sphere). This module's own secs/seq data
                           # never encodes an off-axis handedness for `cor` to actually flip
                           # (every kind here is round, axial, or a plain width sequence), so
                           # 'cor' is a documented no-op; 'none' still has to drop the Conn when
                           # a mirrored reference is detected, same as scale='none' does.
    bore: object = None   # 0.1.1,: set only on a part's own DECLARED
                          # single-section R 4 female that rules.md 1.7 reads as a hollow-stud
                          # bore (stud2.dat's own `studO` bore, or one declared at the mouth of
                          # an open stud2a.dat bore), after measuring it against the part's full
                          # geometry: "ok" (verified; `secs` and `caps` are the measured ones) or
                          # "refused" (not verified; `secs` and `caps` as declared). None on
                          # every other Conn. Set at depth 0 only, never inherited.
    seat: object = None   # gen only, from a patch row: {partner part: (lo, hi)}, the signed range (LDU) along
                          # this row's own axis at which that partner's gen may sit, the spread measured for that
                          # one pair (6015 seated 5 or 6 LDU onto 6014, say). None, or a partner not named: the
                          # fixed 0.5 LDU point match.
    turns: object = None  # gen only, from a patch row: the relative turns (9-float R, partner row in this row's
                          # frame) at which the partner may sit (a pane in its frame). None: any.
    owner: object = None  # the canonical part a world() Conn belongs to (a `seat` is per partner part). None
                          # on part-frame rows from points().


_META_RE = re.compile(r"^0\s+(//)?!LDCAD\s+(SNAP_\w+)\s*(.*)$")
_ATTR_RE = re.compile(r"\[(\w+)=([^\]]*)\]")


def _parse_attrs(s):
    return {m.group(1).lower(): m.group(2).strip() for m in _ATTR_RE.finditer(s)}


def _parse_meta_line(line):
    """(kind_token, attrs) for an active `0 !LDCAD SNAP_XXX ...` line, or None for
    anything else, including a commented `0 //!LDCAD ...` line (the spec: commented out, so ignored)."""
    m = _META_RE.match(line.strip())
    if not m:
        return None
    if m.group(1):  # the '//' comment prefix
        return None
    return m.group(2).upper(), _parse_attrs(m.group(3))


def _parse_vec(s, default=(0.0, 0.0, 0.0)):
    if not s:
        return default
    try:
        t = [float(x) for x in s.split()]
    except ValueError:
        return default
    if len(t) != 3:
        return default
    return tuple(t)


def _parse_matrix(s, default=ldraw.I3):
    if not s:
        return default
    try:
        t = [float(x) for x in s.split()]
    except ValueError:
        return default
    if len(t) != 9:
        return default
    return tuple(t)


def _parse_bool(s, default=False):
    if s is None:
        return default
    return s.strip().lower() == "true"


def _parse_float(s, default=0.0):
    try:
        return float(s)
    except (TypeError, ValueError):
        return default


def _parse_secs(s):
    """'R 6 20 R 4 4' -> [('R', 6.0, 20.0), ('R', 4.0, 4.0)], in blocks of
    (shapeVariant, radius, length); a trailing incomplete block is dropped."""
    if not s:
        return []
    t = s.split()
    out = []
    i = 0
    while i + 3 <= len(t):
        try:
            out.append((t[i].upper(), float(t[i + 1]), float(t[i + 2])))
        except ValueError:
            break
        i += 3
    return out


def _parse_bounding(s):
    """SNAP_GEN's `bounding`: 'box x y z' / 'cube s' / 'cyl r l' / 'sph r' / 'pnt'
    -> [(shape, *floats)]. Never crashes on a malformed string."""
    t = s.split()
    if not t:
        return [("pnt",)]
    shape = t[0].lower()
    nums = []
    for tok in t[1:]:
        try:
            nums.append(float(tok))
        except ValueError:
            pass
    return [(shape,) + tuple(nums)]


def _parse_grid(s):
    """See module docstring, "grid, generalised". Returns a list of (dx, dy, dz)
    local offsets (to be rotated by the meta's own `ori` and added to `pos`), or
    None if the string does not parse (caller then uses a single ungridded cell)."""
    if not s:
        return None
    toks = s.split()
    if not toks:
        return None
    n_c = sum(1 for t in toks if t.upper() == "C")
    n_data = len(toks) - n_c
    if n_data <= 0 or n_data % 2 != 0:
        return None
    n = n_data // 2
    if n not in (2, 3):
        return None
    i = 0
    axes = []
    for _ in range(n):
        centered = False
        if i < len(toks) and toks[i].upper() == "C":
            centered = True
            i += 1
        if i >= len(toks):
            return None
        try:
            cnt = int(float(toks[i]))
        except ValueError:
            return None
        i += 1
        if cnt < 1:
            return None
        axes.append((centered, cnt))
    steps = []
    for _ in range(n):
        if i >= len(toks):
            return None
        try:
            steps.append(float(toks[i]))
        except ValueError:
            return None
        i += 1
    per_axis = []
    for (centered, cnt), step in zip(axes, steps):
        if centered:
            per_axis.append([(-(cnt - 1) / 2.0 + k) * step for k in range(cnt)])
        else:
            per_axis.append([k * step for k in range(cnt)])
    cells = []
    if n == 2:
        for ox in per_axis[0]:
            for oz in per_axis[1]:
                cells.append((ox, 0.0, oz))
    else:
        for ox in per_axis[0]:
            for oy in per_axis[1]:
                for oz in per_axis[2]:
                    cells.append((ox, oy, oz))
    return cells


def _conn_from_meta(kind_token, attrs, source):
    """One SNAP_CYL/CLP/FGR/GEN/SPH meta line's attrs -> [Conn], one per grid cell
    (or a single one if there is no grid)."""
    kind = KIND_MAP.get(kind_token)
    if kind is None:
        return []
    pos0 = _parse_vec(attrs.get("pos"))
    # a shadow meta's own hand-typed `ori=` (found live in
    # the full-library release build: several real parts, e.g. 30187c02,
    # 980, 979, an oblique Technic connector's own angled orientation,
    # declare an `ori` only precise to a few decimal places, up to ~0.1 off
    # true orthonormality) is orthonormalized on read, same as any composed
    # matrix -- this represents the identical rotation, only numerically
    # cleaned, never a scale-folding concern (a bare `ori=` attribute is
    # never itself scaled; the `scale=` is a separate attribute).
    ori = _orthonormalize(_parse_matrix(attrs.get("ori")))
    cid = attrs.get("id")
    group = attrs.get("group") or None
    slide = _parse_bool(attrs.get("slide"))
    center = _parse_bool(attrs.get("center"))
    seq = ()
    scale = (attrs.get("scale") or "none").strip()
    # LDCad's own defaults: `cor` for a cylinder, `none` for a clip, fingers, a generic snap and a sphere, which are
    # then dropped under a mirrored reference unless the meta says otherwise
    mirror = (attrs.get("mirror") or ("cor" if kind == "cyl" else "none")).strip()
    match = attrs.get("match") or None

    if kind == "cyl":
        gender = _gender(attrs.get("gender"), default="M")
        caps = attrs.get("caps", "one")
        secs = _parse_secs(attrs.get("secs", ""))
        if not secs:
            return []
    elif kind == "clip":
        gender = "F"
        caps = None
        radius = _parse_float(attrs.get("radius"), 4.0)
        length = _parse_float(attrs.get("length"), 8.0)
        secs = [("R", radius, length)]
    elif kind == "finger":
        gender = _gender(attrs.get("genderofs"), default="M")
        caps = None
        radius = _parse_float(attrs.get("radius"), 0.0)
        raw_seq = attrs.get("seq", "")
        seq = tuple(_parse_float(tok, 0.0) for tok in raw_seq.split())
        total = sum(seq)
        secs = [("FGR", radius, total)]
    elif kind == "gen":
        gender = _gender(attrs.get("gender"), default="M")
        caps = None
        secs = _parse_bounding(attrs.get("bounding", ""))
    elif kind == "sph":
        gender = _gender(attrs.get("gender"), default="M")
        caps = None
        secs = [("R", _parse_float(attrs.get("radius"), 0.0), 0.0)]
    else:
        return []

    cells = _parse_grid(attrs.get("grid")) if attrs.get("grid") else None
    if cells is None:
        cells = [(0.0, 0.0, 0.0)]

    out = []
    for (dx, dy, dz) in cells:
        off = ldraw._app(ori, (dx, dy, dz))
        p = (pos0[0] + off[0], pos0[1] + off[1], pos0[2] + off[2])
        out.append(Conn(kind, gender, p, ori, secs, caps,
                         (dx, dy, dz) if attrs.get("grid") else None,
                         slide, cid, source, group, center, seq, scale, match, mirror))
    return out


def _gender(raw, default="M"):
    if not raw:
        return default
    g = raw.strip().upper()
    if g.startswith("M"):
        return "M"
    if g.startswith("F"):
        return "F"
    return None


# ---------------------------------------------------------------------------
# Part-frame resolution: overrides, shadow + inheritance, derived fallback.
# ---------------------------------------------------------------------------

def _norm(name):
    n = name.replace("\\", "/").strip()
    if not n.lower().endswith(".dat"):
        n = n + ".dat"
    return n.lower()


def _find_in(root, name):
    n = _norm(name)
    if ldraw._escapes(n):
        return None             # absolute, a drive, or climbing out with `..`: no file of the library, never read
    return ldraw.find_in(root, n)


_SHADOW_OK = {}


def _looks_like_shadow(root):
    """True when `root` is the LDCad shadow library: a `parts` or `p` folder whose files carry the library's own
    `!LDCAD SNAP_` meta lines, and no `LDConfig.ldr` at the top (that file marks the LDraw parts library itself)."""
    if root in _SHADOW_OK:
        return _SHADOW_OK[root]
    ok = False
    if not os.path.isfile(os.path.join(root, "LDConfig.ldr")):
        seen = 0
        for sub in ("parts", "p"):
            d = os.path.join(root, sub)
            if not os.path.isdir(d):
                continue
            for fn in sorted(os.listdir(d)):
                if not fn.lower().endswith(".dat"):
                    continue
                seen += 1
                try:
                    with open(os.path.join(d, fn), encoding="utf-8", errors="replace") as f:
                        if "!LDCAD SNAP_" in f.read(65536):
                            ok = True
                            break
                except OSError:
                    continue
                if seen >= 400:
                    break
            if ok or seen >= 400:
                break
    _SHADOW_OK[root] = ok
    return ok


# A whole shadow library, checked three ways: both folders are there; the stud, axle and pin primitives every brick
# reads its connectors through are there, each carrying its snap line; and the folders hold close to the number of
# files a whole library holds. The reference is the shadow library of 2026-12 (3,349 part files and 87 primitives);
# a folder may hold up to SHADOW_TOLERANCE fewer of each than that (an older whole library, or one a little behind)
# and still pass, while half a library, or any larger cut, is refused. Empty files are not counted. A library that
# grows past the reference passes; when it shrinks by more than the tolerance, the reference counts here are updated
# together with the library pin.
SHADOW_KEY_PRIMITIVES = ("stud.dat", "stud2.dat", "stud3.dat", "stud4.dat", "axlehole.dat", "connect.dat")
SHADOW_REFERENCE_PARTS = 3349
SHADOW_REFERENCE_PRIMITIVES = 87
SHADOW_TOLERANCE = 0.10
SHADOW_MIN_PARTS = int(math.ceil(SHADOW_REFERENCE_PARTS * (1 - SHADOW_TOLERANCE)))
SHADOW_MIN_PRIMITIVES = int(math.ceil(SHADOW_REFERENCE_PRIMITIVES * (1 - SHADOW_TOLERANCE)))
_SHADOW_WHOLE = {}


def _count_dat(folder):
    """how many non-empty `.dat` files `folder` holds (an empty file is no part)."""
    n = 0
    for fn in os.listdir(folder):
        if fn.lower().endswith(".dat"):
            try:
                if os.path.getsize(os.path.join(folder, fn)) > 0:
                    n += 1
            except OSError:
                pass
    return n


def _shadow_gap(root):
    """None when `root` holds a whole shadow library by the checks above, else what is missing (a partial copy reads
    confident, wrong connector data: a part without its rows reads as held by nothing)."""
    if root in _SHADOW_WHOLE:
        return _SHADOW_WHOLE[root]
    gap = None
    missing = [d for d in ("parts", "p") if not os.path.isdir(os.path.join(root, d))]
    if missing:
        gap = f"it has no {' and no '.join(missing)} folder"
    else:
        lost = []
        for fn in SHADOW_KEY_PRIMITIVES:
            try:
                with open(os.path.join(root, "p", fn), encoding="utf-8", errors="replace") as f:
                    if "!LDCAD SNAP_" not in f.read():
                        lost.append(fn)
            except OSError:
                lost.append(fn)
        n_parts = _count_dat(os.path.join(root, "parts"))
        n_prims = _count_dat(os.path.join(root, "p"))
        if lost:
            gap = f"the primitive(s) {', '.join(lost)} are missing from its p folder or carry no snap line"
        elif n_parts < SHADOW_MIN_PARTS or n_prims < SHADOW_MIN_PRIMITIVES:
            gap = (f"it holds {n_parts} part files and {n_prims} primitives, fewer than the "
                   f"{SHADOW_MIN_PARTS} and {SHADOW_MIN_PRIMITIVES} a whole library holds (the reference "
                   f"{SHADOW_REFERENCE_PARTS} and {SHADOW_REFERENCE_PRIMITIVES}, less "
                   f"{int(SHADOW_TOLERANCE * 100)} percent)")
    _SHADOW_WHOLE[root] = gap
    return gap


def check_learned():
    """Raise a clear error when SKRIDTVIS_CONN_LEARNED is set but this package has no reader for learned rows (the module
    that writes them is not part of it): the variable would otherwise change the data without a word."""
    if LEARNED_PATH and not _learned_supported():
        raise RuntimeError("SKRIDTVIS_CONN_LEARNED is set, but this package does not read learned connection rows; "
                           "unset SKRIDTVIS_CONN_LEARNED and run again")


def _learned_supported():
    return False


def check_shadow():
    """Raise a clear error unless SKRIDTVIS_SHADOW is set and names the LDCad shadow library (a `parts` or `p` folder
    whose files carry `!LDCAD SNAP_` meta lines; the LDraw parts library itself is refused by its `LDConfig.ldr`).
    Also refuses a set SKRIDTVIS_CONN_LEARNED this package cannot read (`check_learned`)."""
    check_learned()
    if SHADOW == _UNSET_SHADOW:
        raise RuntimeError("the LDCad shadow library is not set: " + SHADOW_HELP)
    if not any(os.path.isdir(os.path.join(SHADOW, d)) for d in ("parts", "p")):
        raise RuntimeError(f"SKRIDTVIS_SHADOW is {SHADOW}, which has no parts or p folder: " + SHADOW_HELP)
    if not _looks_like_shadow(SHADOW):
        why = ("it holds LDConfig.ldr, so it is the LDraw parts library" if
               os.path.isfile(os.path.join(SHADOW, "LDConfig.ldr")) else "none of its part files carries an "
               "!LDCAD SNAP_ meta line")
        raise RuntimeError(f"SKRIDTVIS_SHADOW is {SHADOW}, which is not the LDCad shadow library ({why}): " + SHADOW_HELP)
    gap = _shadow_gap(SHADOW)
    if gap:
        raise RuntimeError(f"SKRIDTVIS_SHADOW is {SHADOW}, which is not a whole LDCad shadow library ({gap}); a partial "
                           f"copy gives wrong connector data: " + SHADOW_HELP)


def _shadow_path(name):
    if SHADOW == _UNSET_SHADOW:
        raise RuntimeError("the LDCad shadow library is not set: " + SHADOW_HELP)
    return _find_in(SHADOW, name)


# ---------------------------------------------------------------------------
# scale/mirror inheritance for a snap crossing one level of
# a type-1 subfile reference, and duplicate-snap collapse.
# ---------------------------------------------------------------------------

_SCALE_TOL = 0.02  # relative tolerance on a column-vector length reading as "1.0"


def _scale_factors(M):
    """The length of each column of `M` (module docstring's row-major 9-tuple
    convention, same as `ldraw._app`/`_mul`): where the child's own local X/Y/Z
    axis maps to under this reference, which is exactly the per-axis scale
    factor a diagonal-in-the-child's-own-frame scale (any LDraw non-uniform
    scaled subfile reference) leaves behind, regardless of whatever rotation is
    layered on top (a rotation cannot change a vector's length)."""
    sx = math.sqrt(M[0] * M[0] + M[3] * M[3] + M[6] * M[6])
    sy = math.sqrt(M[1] * M[1] + M[4] * M[4] + M[7] * M[7])
    sz = math.sqrt(M[2] * M[2] + M[5] * M[5] + M[8] * M[8])
    return sx, sy, sz


def _norm3(v):
    n = math.sqrt(v[0] * v[0] + v[1] * v[1] + v[2] * v[2])
    return None if n < 1e-9 else (v[0] / n, v[1] / n, v[2] / n)


def _cross3(a, b):
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def _orthonormalize(M):
    """ the release rule: every `ori` this module ever stores on a Conn must be
    a proper rotation (orthonormal, determinant +-1) -- the scale a
    reference's own matrix carries (the permitted `y`/`r` kinds's
    own tube-derivation transform) belongs in `secs`/`pos`, which the
    callers already fold it into (`_scale_secs`, and the tube's own length
    scale), never in the stored orientation.

    Gram-Schmidt, not a naive per-column length divide (an earlier version of this
    fix): dividing each column by its own length only fixes column
    LENGTH, not mutual perpendicularity, so it silently passed through any
    input that was not already near-perfectly orthogonal apart from a clean
    scale -- found live in the full-library release build: several real
    parts' own shadow-declared `ori=` for an angled connector (30187c02,
    980, 979, an oblique Technic joint) is only precise to a few decimal
    places, up to ~0.1 off true orthonormality, which the naive divide left
    uncorrected. This version keeps the Y column's own direction exactly
    (normalized only) -- Y is this module's own snap axis, `_axis()`'s own
    `_app(R, (0,-1,0))`, so preserving it exactly changes
    nothing about what any snap's own axis reads as; X is then the
    component of the input's own X column perpendicular to that Y,
    normalized; Z is `sign * (X cross Y)`, `sign` read off the ORIGINAL
    matrix's own determinant so a genuine reflection (the tube axis
    Y-mirrored relative to a plain top stud, determinant -1) stays a
    reflection, never silently corrected to a rotation. If X is degenerate
    (parallel to Y, or Y itself is degenerate), Z is asked for the same way
    instead; if every column is degenerate, `M` is returned unchanged (a
    malformed reference this module would already have produced garbage
    positions from)."""
    cx = (M[0], M[3], M[6])
    cy = (M[1], M[4], M[7])
    cz = (M[2], M[5], M[8])
    det = (M[0] * (M[4] * M[8] - M[5] * M[7])
           - M[1] * (M[3] * M[8] - M[5] * M[6])
           + M[2] * (M[3] * M[7] - M[4] * M[6]))
    sign = -1.0 if det < 0.0 else 1.0

    yn = _norm3(cy)
    if yn is not None:
        dx = cx[0] * yn[0] + cx[1] * yn[1] + cx[2] * yn[2]
        xn = _norm3((cx[0] - dx * yn[0], cx[1] - dx * yn[1], cx[2] - dx * yn[2]))
        if xn is None:
            dz = cz[0] * yn[0] + cz[1] * yn[1] + cz[2] * yn[2]
            zn = _norm3((cz[0] - dz * yn[0], cz[1] - dz * yn[1], cz[2] - dz * yn[2]))
            if zn is None:
                return M
            xn = tuple(sign * v for v in _cross3(yn, zn))
        zn = tuple(sign * v for v in _cross3(xn, yn))
        return (xn[0], yn[0], zn[0], xn[1], yn[1], zn[1], xn[2], yn[2], zn[2])

    xn = _norm3(cx)
    if xn is not None:
        zn = _norm3((cz[0] - (cz[0] * xn[0] + cz[1] * xn[1] + cz[2] * xn[2]) * xn[0],
                     cz[1] - (cz[0] * xn[0] + cz[1] * xn[1] + cz[2] * xn[2]) * xn[1],
                     cz[2] - (cz[0] * xn[0] + cz[1] * xn[1] + cz[2] * xn[2]) * xn[2]))
        if zn is not None:
            yn = tuple(sign * v for v in _cross3(zn, xn))
            return (xn[0], yn[0], zn[0], xn[1], yn[1], zn[1], xn[2], yn[2], zn[2])

    return M


def _is_orthonormal(M, tol=1e-3):
    """ the release rule: is `M` already a proper rotation/reflection (every
    column unit length, every pair of columns perpendicular)? Used by
    `conn_release_check.py`'s own `--check` to refuse a non-orthonormal
    `ori` anywhere in a release, and by this module's own tests."""
    cols = ((M[0], M[3], M[6]), (M[1], M[4], M[7]), (M[2], M[5], M[8]))
    for c in cols:
        n = math.sqrt(c[0] * c[0] + c[1] * c[1] + c[2] * c[2])
        if abs(n - 1.0) > tol:
            return False
    for i in range(3):
        for j in range(i + 1, 3):
            dot = sum(cols[i][k] * cols[j][k] for k in range(3))
            if abs(dot) > tol:
                return False
    return True


def _scale_kind(sx, sy, sz):
    """('none'|'y'|'r'|'other', sy_factor, sr_factor): the LDCad spec's own
    three recognised scale shapes (module docstring's `scale` field, from
    https://www.melkert.net/LDCad/tech/meta, fetched 2026-09-25) -- "limited to
    the Y-axis", "limited to the cylinder's radius... done symmetrical" (X and
    Z scaled equally, Y untouched) -- or 'other' (any scaling that is neither,
    e.g. X and Z scaled unequally, or scaled together with Y): the spec is
    explicit that 'other' is never inherited under any of `none`/`YOnly`/
    `ROnly`/`YandR`, so this module never tries to apply a combined Y-and-R
    factor at once."""
    def near1(v):
        return abs(v - 1.0) <= _SCALE_TOL

    def neareq(a, b):
        return abs(a - b) <= _SCALE_TOL * max(1.0, a, b)

    if near1(sx) and near1(sy) and near1(sz):
        return "none", 1.0, 1.0
    if near1(sx) and near1(sz):
        return "y", sy, 1.0
    if neareq(sx, sz) and near1(sy):
        return "r", 1.0, (sx + sz) / 2.0
    return "other", 1.0, 1.0


_SCALE_PERMIT = {
    "none": {"none"},
    "yonly": {"none", "y"},
    "ronly": {"none", "r"},
    "yandr": {"none", "y", "r"},
}


def _scale_permits(declared, skind):
    """Does a Conn's own declared `scale` attribute permit it to survive being
    inherited through a reference whose own scale reads as `skind`?"""
    key = (declared or "none").strip().lower()
    return skind in _SCALE_PERMIT.get(key, _SCALE_PERMIT["none"])


def _is_mirrored(M):
    """Determinant sign of the 3x3 reference matrix: negative means a
    reflection (mirroring) is baked into this level's transform."""
    det = (M[0] * (M[4] * M[8] - M[5] * M[7])
           - M[1] * (M[3] * M[8] - M[5] * M[6])
           + M[2] * (M[3] * M[7] - M[4] * M[6]))
    return det < 0.0


def _mirror_permits(declared, mirrored):
    if not mirrored:
        return True
    return (declared or "cor").strip().lower() != "none"


def _scale_secs(secs, sy, sr):
    """Rescale a Conn's own `secs` (module docstring: `(shapeVariant, radius,
    length)` triples, length measured along the axis) by the Y (length) and R
    (radius) factors a permitted scaled reference applies. A no-op tuple
    (`(shape, *nums)`, e.g. SNAP_GEN's `bounding`) with fewer than 3 elements
    only has its own first numeric slot (index 1, "radius"/"size") rescaled by
    `sr`, since it has no separate length slot; this is an approximation for
    non-cyl/clip kinds (module docstring, Limitations) but matches every real
    scaled-reference case this module has data for (all cyl/clip)."""
    if sy == 1.0 and sr == 1.0:
        return secs
    out = []
    for tup in secs:
        if len(tup) >= 3:
            out.append((tup[0], tup[1] * sr, tup[2] * sy) + tuple(tup[3:]))
        elif len(tup) == 2:
            out.append((tup[0], tup[1] * sr))
        else:
            out.append(tup)
    return out


_DUP_TOL = 0.01  # LDU


def _merge_conn(a, b):
    """ `a` and `b` are the same physical snap by the own
    key (same kind/gender/secs/position/axis) but were declared or reached
    two different ways (an inherited copy and the part's own shadow line,
    e.g., or two inheritance paths to the same primitive). Keep-first
    dropped whichever attribute only the SECOND copy carried -- real
    measured data: 14417 loses its own `match=size` (a
    real shadow-library declaration on its own SNAP_GEN line) to a bare
    inherited ball-joint primitive that declares no `match` at all;
    3829c01 loses `slide=true` the same way. The merge keeps every
    attribute EITHER side carries, `a` (the earlier, keep-first winner)
    as the base, since `id`/`group`/`caps`/`center`/`seq`/`match`/`scale`/
    `mirror` never conflict between two real duplicates in this library
    (they differ only by one side stating something the other leaves at
    its own default), so "prefer the truthy one" is never a real choice
    between two different true facts."""
    return dataclasses.replace(
        a,
        caps=a.caps if a.caps is not None else b.caps,
        slide=a.slide or b.slide,
        id=a.id or b.id,
        group=a.group or b.group,
        center=a.center or b.center,
        seq=a.seq or b.seq,
        match=a.match or b.match,
    )


def _dedupe_conns(conns):
    """(keep the richer merge, not just
    the first copy): two snaps of the same shape, position (within 0.01
    LDU) and axis are one snap -- real duplication from redundant inheritance
    paths reaching the same primitive more than once (e.g. 3003's own anti-stud
    corners, reached both directly and via a doubled SNAP_INCL/subfile route).
    O(n^2) in the part's own snap count (a few dozen at most), run once per
    part and cached same as everything else in this module."""
    out = []
    for c in conns:
        axis = _axis(c.R)
        dup_at = None
        for idx, o in enumerate(out):
            if o.kind != c.kind or o.gender != c.gender or o.secs != c.secs:
                continue
            if _dist(o.pos, c.pos) > _DUP_TOL:
                continue
            oaxis = _axis(o.R)
            if (abs(axis[0] - oaxis[0]) > 0.01 or abs(axis[1] - oaxis[1]) > 0.01
                    or abs(axis[2] - oaxis[2]) > 0.01):
                continue
            dup_at = idx
            break
        if dup_at is None:
            out.append(c)
        else:
            out[dup_at] = _merge_conn(out[dup_at], c)
    return out


# the per-model caches below were
# keyed by an address, and CPython hands a freed object's address to the next
# object of its size, so a new model could be given a freed model's embedded parts
# resolution. A model now gets a token from a counter that only goes up. The
# map from model to token is by IDENTITY, never equality (two distinct models
# that compare equal get two tokens; an unhashable model is accepted): it is
# keyed by the address while the model is alive, but every slot holds a weak
# reference to the model whose finaliser removes the slot, and the token's
# entries from the caches, before the address can be reused, so a slot is only
# ever read for the object that made it (checked again at read). The map holds
# no strong reference to a model, and a dead model's entries are freed.
_model_slots = {}  # address of a live model -> (weakref to it, its token)
_model_counter = itertools.count(1)


class ModelNotWeaklyReferenceable(TypeError):
    """conn keys its per-model caches by a token held through a weak reference
    to the model, so a model must support weak references (a plain class
    instance, or a `__slots__` class that lists `__weakref__`)."""


def _slot_address(obj):
    """The address that names a slot of `_model_slots` while its object lives.
    Used only there, where the weak reference guards it; never in a cache key."""
    return id(obj)


def _model_key(model):
    """None for the bare system library, else the model's own never-reused token."""
    if model is None:
        return None
    ident = _slot_address(model)
    got = _model_slots.get(ident)
    if got is not None and got[0]() is model:
        return got[1]
    tok = next(_model_counter)
    try:
        ref = weakref.ref(model, lambda r, ident=ident, tok=tok: _model_gone(ident, tok))
    except TypeError:
        raise ModelNotWeaklyReferenceable(
            f"conn needs a model it can reference weakly (a plain class instance, or a "
            f"__slots__ class that lists __weakref__); {type(model).__name__} cannot be") from None
    _model_slots[ident] = (ref, tok)
    return tok


def _model_gone(ident, tok):
    """A model was collected: free its slot and every cache entry made for it
    (the five per-model caches, `_tri_file_cache`, and the grids and blocked
    depths computed on its triangle tuples). Bare-library entries stay."""
    cur = _model_slots.get(ident)
    if cur is not None and cur[1] == tok:
        del _model_slots[ident]
    tuples = set()
    for cache in (_cache, _stud_place_cache, _stud2a_cache, _leaf_cache, _geo_cache, _tri_file_cache):
        for k in [k for k in cache if k[-1] == tok]:
            v = cache.pop(k)
            if cache is _tri_file_cache:
                tuples.add(id(v))
            elif cache is _geo_cache:
                tuples.update(id(t) for t in v.leaves)
                tuples.update(id(t) for pair in v._split.values() for t in pair)
    if tuples:
        for i in tuples:
            _tri_grid_cache.pop(i, None)
        for k in [k for k in _blocked_cache if k[0] in tuples]:
            del _blocked_cache[k]


_cache = {}


def _apply_shadow_file(path, acc):
    """Replay one shadow file's own meta lines (SNAP_CLEAR / SNAP_INCL / SNAP_xxx)
    on top of `acc` (a starting list of Conns, e.g. this part's own inherited set),
    top to bottom, per the module docstring's SNAP_CLEAR ordering rule."""
    acc = list(acc)
    for ln in ldraw._lines(path):
        parsed = _parse_meta_line(ln)
        if parsed is None:
            continue
        kind_token, attrs = parsed
        if kind_token == "SNAP_CLEAR":
            cid = attrs.get("id")
            if cid:
                acc = [c for c in acc if c.id != cid]
            else:
                acc = []
            continue
        if kind_token == "SNAP_INCL":
            ref = attrs.get("ref")
            if not ref:
                continue
            rpath = _shadow_path(ref)
            if not rpath:
                continue
            ref_conns = _apply_shadow_file(rpath, [])
            pos0 = _parse_vec(attrs.get("pos"))
            ori = _parse_matrix(attrs.get("ori"))
            cid = attrs.get("id")
            cells = _parse_grid(attrs.get("grid")) if attrs.get("grid") else None
            if cells is None:
                cells = [(0.0, 0.0, 0.0)]
            for (dx, dy, dz) in cells:
                off = ldraw._app(ori, (dx, dy, dz))
                base = (pos0[0] + off[0], pos0[1] + off[1], pos0[2] + off[2])
                for c in ref_conns:
                    p = ldraw._app(ori, c.pos)
                    p = (p[0] + base[0], p[1] + base[1], p[2] + base[2])
                    R2 = _orthonormalize(ldraw._mul(ori, c.R))  # the release rule
                    new_id = cid if cid else c.id
                    acc.append(Conn(c.kind, c.gender, p, R2, c.secs, c.caps, c.grid,
                                     c.slide, new_id, c.source, c.group, c.center, c.seq,
                                     c.scale, c.match, c.mirror))
            continue
        if kind_token in KIND_MAP:
            acc.extend(_conn_from_meta(kind_token, attrs, source="shadow"))
    return acc


def _load_override(canon):
    """[Conn], or None if no override file exists for this part."""
    key = canon.replace("/", "_")
    path = os.path.join(OVERRIDES_DIR, key + ".json")
    if not os.path.isfile(path):
        return None
    data = _read_correction(path)
    out = []
    for e in data.get("conns", []):
        src = _row_from(e, path)
        out.append(Conn(
            kind=e["kind"],
            gender=e.get("gender"),
            pos=tuple(e.get("pos", (0.0, 0.0, 0.0))),
            R=_orthonormalize(tuple(e.get("R", ldraw.I3))),
            secs=[tuple(s) for s in e.get("secs", [])],
            caps=e.get("caps"),
            grid=tuple(e["grid"]) if e.get("grid") else None,
            slide=bool(e.get("slide", False)),
            id=e.get("id"),
            source="sets" if src == "sets" else "override",
            group=e.get("group"),
            center=bool(e.get("center", False)),
            seq=tuple(e.get("seq", ())),
        ))
    return out


def _resolve_path(name, model):
    """ a part file's path, read through a specific model's own
    embedded parts first (a thin wrapper's own geometry lives only there,
    never in the system library under that name), then the system library, via
    `ldr_io.Model.find`. `model=None` (the default) is exactly `ldraw._find`, unaware of any model's own embedded
    parts."""
    if model is not None:
        return model.find(name)
    return ldraw._find(name)


def _derived_fallback(name, model=None):
    """Source 4: geometric stud/anti-stud primitive detection, independent of any
    shadow data. See module docstring, "What the matcher cannot yet handle"."""
    found = []

    def walk(nm, M, o, d):
        if d > _MAX_DEPTH:
            return
        base = os.path.basename(nm.replace("\\", "/")).lower()
        if base in STUD_PRIMS or base in ANTISTUD_PRIMS:
            axis = ldraw._app(M, (0.0, -1.0, 0.0))
            if axis[1] < -0.9:
                found.append(("M" if base in STUD_PRIMS else "F", o, M))
            return
        path = _resolve_path(nm if nm.endswith(".dat") else nm + ".dat", model)
        if not path:
            return
        for ln in ldraw._lines(path):
            t = ln.split()
            if not t or t[0] != "1" or len(t) < 15:
                continue
            try:
                v = list(map(float, t[2:14]))
            except ValueError:
                continue
            so = ldraw._app(M, v[0:3])
            so = (so[0] + o[0], so[1] + o[1], so[2] + o[2])
            walk(" ".join(t[14:]).strip(), ldraw._mul(M, tuple(v[3:12])), so, d + 1)

    walk(_norm(name), ldraw.I3, (0.0, 0.0, 0.0), 0)
    out = []
    for gender, pos, M in found:
        secs = DERIVED_STUD_SECS if gender == "M" else DERIVED_ANTISTUD_SECS
        # `M` is the raw composed walk matrix and may carry
        # a scale (found live in the full-library release build: a subpart
        # reaching a stud primitive through a Y-scale-5 chain, shipping
        # ori=[1,0,0,0,5,0,0,0,1], determinant 5 -- the same bug the own
        # tube derivation had before its own fix, in this OLDER, separate
        # fallback path that fix never touched). Same treatment: fold the
        # scale into secs, store a proper rotation.
        _sx, sy, _sz = _scale_factors(M)
        if gender == "F" and _xz_radius_scale(M) is None:
            # a derived female only on a System-size bore, the same
            # X/Z-scale gate the tube derivation applies.
            continue
        secs2 = [(variant, radius, length * sy) for (variant, radius, length) in secs]
        R = _orthonormalize(M)
        out.append(Conn("cyl", gender, pos, R, secs2, "one", None, False, None, "derived", None))
    return out


# Generalised ("a general rule, not a
# whitelist"): every part's own underside "open tube" (the wide anti-stud
# cavity a 2xN plate/brick grips a pushed-up stud with) gets a derived
# female snap. stud4.dat, the real primitive there, has its own SNAP_CYL
# meta permanently commented out in the shadow library itself ("Needs multi
# matching feature to prevent unwanted snapping when combined with e.g.
# plates" -- stud4.dat's own shadow file), so the ordinary shadow +
# inheritance path (sources 2-3) finds nothing there for any part, for any
# part that has one. Kept here, by name, only as the six parts
# checked by hand (`TestUndersideTubeDerived`'s own
# "all six" control): the list gates nothing in `_compute`, so any other part
# with a real open tube gets one too.
TUBE_FEMALE_PARTS = {"3020.dat", "3021.dat", "3795.dat", "3031.dat", "3001.dat", "87079.dat"}

# the open-TUBE primitive family only. `stud3.dat`/
# `stud3a.dat` are deliberately NOT here (and no longer in
# `ANTISTUD_PRIMS` either, which once included them): those two are the underside
# single-post MALE pin primitive (the scale-inheritance controls, e.g.
# 3010's `id="stud3"` pins), not a wide female tube: read as tubes they would
# give 3710 three female R6 snaps at its pin positions. So tube derivation uses
# its own narrower set, never `ANTISTUD_PRIMS`.
# `stud17a.dat` left this set. It is "Stud Open For Octagonal
# Parts without Base Edges", a TOP stud (its shadow file is `SNAP_INCL
# stud2a`), not an underside tube; deriving a female from it planted a
# verified phantom anti-stud inside each top stud of 6032 and 6042.
TUBE_PRIMS = {"stud4.dat", "stud4a.dat", "stud18a.dat"}

# "no duplicate where the shadow already gives one" -- the
# ACROSS-axis tolerance (LDU) a derived tube's own axis line may sit from an
# already-resolved female cyl snap's own axis line before the two count as
# the same physical cavity. A real antistud and a derived tube reading of
# the very same cavity are commonly declared from OPPOSITE ends of the tube
# (3003's own real S16 sits at its far mouth, y=24; the derived tube's own
# `pos` sits at its near end, y=4 -- 20 LDU apart along the axis, exactly
# coincident across it), so this check compares axis-aligned SPAN overlap
# (`_project_intervals`, the same machinery `_best_fit_section` uses),
# never raw point distance, which a 20 LDU along-axis gap would always fail.
_TUBE_DUP_TOL = 2.0


def _tube_already_covered(conns, tube_conn):
    """True when some existing FEMALE cyl snap in `conns` already spans the
    same physical cavity, along the same axis line, as `tube_conn` (
    an earlier version)."""
    axis = _axis(tube_conn.R)
    t_ivals = _project_intervals(tube_conn, tube_conn.pos, axis)
    for c in conns:
        if c.kind != "cyl" or c.gender != "F":
            continue
        caxis = _axis(c.R)
        if abs(sum(axis[n] * caxis[n] for n in range(3))) < 0.99:
            continue
        _along, across = _along_across(tube_conn.pos, c.pos, axis)
        if across > _TUBE_DUP_TOL:
            continue
        c_ivals = _project_intervals(c, tube_conn.pos, axis)
        for (_tv, _tr, tlo, thi) in t_ivals:
            for (_cv, _cr, clo, chi) in c_ivals:
                if min(thi, chi) - max(tlo, clo) > 0.0:
                    return True
    return False


def _derive_tube_conns(name, model=None):
    """[Conn], `source="derived"`: one female anti-stud per underside-tube
    primitive instance found in `name`'s own subfile tree (
    an earlier version; every part, and the derived section's own length
    scaled by the real, composed Y-scale the primitive sits under, not a
    fixed 4 LDU). Unlike `_derived_fallback`'s own stud/anti-stud walk
    (which only ever accepts a primitive whose local -Y axis maps to world
    "up", the convention a *top* stud is placed under), these tube
    primitives are placed Y-mirrored relative to a plain top stud (real
    data: 3020.dat's own `stud4.dat` references use `1 0 0 0 -1 0 0 0 1`),
    so the axis gate here accepts either sign -- up or down.

    `_scale_factors(M)` reads the real
    Y-scale the composed reference chain applies to the primitive's own
    local frame, and the derived section's own nominal length (4 LDU, the
    primitive's own real depth) is scaled by it before the Conn is built --
    a tube inside a full-height brick (3001, own Y-scale 5, real depth 20)
    is not the same as a tube inside a single plate (3020, own Y-scale 1,
    real depth 4). The earlier code used the primitive's own nominal length
    unscaled, which put 3001's own three derived tubes at their own
    ceiling (y 4 to 8) instead of spanning the tube's real 20 LDU depth (y
    4 to 24), so a stud seated at 3001's own real depth never connected.

    Only matches a `TUBE_PRIMS` instance reached by walking INTO a
    reference (depth >= 1), never the part actually being asked about
    (depth 0): `_compute` no longer gates this call by a whitelist, so it
    now runs for every part, including, in principle, `stud4.dat` itself if
    something ever asks `points("stud4")` directly -- which must not derive
    a snap onto itself."""
    found = []

    def walk(nm, M, o, d):
        if d > _MAX_DEPTH:
            return
        base = os.path.basename(nm.replace("\\", "/")).lower()
        if d > 0 and base in TUBE_PRIMS:
            axis = ldraw._app(M, (0.0, -1.0, 0.0))
            if abs(axis[1]) > 0.9:
                found.append((o, M))
            return
        path = _resolve_path(nm if nm.endswith(".dat") else nm + ".dat", model)
        if not path:
            return
        for ln in ldraw._lines(path):
            t = ln.split()
            if not t or t[0] != "1" or len(t) < 15:
                continue
            try:
                v = list(map(float, t[2:14]))
            except ValueError:
                continue
            so = ldraw._app(M, v[0:3])
            so = (so[0] + o[0], so[1] + o[1], so[2] + o[2])
            walk(" ".join(t[14:]).strip(), ldraw._mul(M, tuple(v[3:12])), so, d + 1)

    walk(_norm(name), ldraw.I3, (0.0, 0.0, 0.0), 0)
    out = []
    for (pos, M) in found:
        _sx, sy, _sz = _scale_factors(M)
        # the tube's X and Z scale too, not only its Y scale. A
        # tube scaled across (98220's Duplo bore, radius 12) is not an
        # anti-stud, derives nothing, and so is never verified.
        if _xz_radius_scale(M) is None:
            continue
        secs = [(variant, radius, length * sy) for (variant, radius, length) in DERIVED_ANTISTUD_SECS]
        R = _orthonormalize(M)  # the scale (sy) is folded into secs above
        out.append(Conn("cyl", "F", pos, R, secs, "one", None, False, None, "derived", None))
    return out


# the System top-stud primitives a hand-declared stud snap may
# coincide with. `ldraw.TOP_STUDS` (stud, stud2, stud2a, the logo studs,
# studa, stud6/6a, the truncated stud10/stud15) plus `stud17.dat`/
# `stud17a.dat` (the octagonal-part studs) and `stud26.dat` (stud
# without logo, 925's own). Duplo, Quatro and Scala studs are not System
# studs and are not here.
STUD_FAMILY_PRIMS = frozenset(ldraw.TOP_STUDS) | {"stud17.dat", "stud17a.dat", "stud26.dat"}
_STUD_PRIM_R = 6.0
_STUD_PRIM_LEN = 4.0
_stud_place_cache = {}


def _stud_placements(name, model=None):
    """every stud-family primitive placement in `name`'s own
    subfile tree (depth >= 1), as `(origin, axis, length, radius)` in the
    part frame: `axis` the primitive's own -Y mapped and normalised, `length`
    its 4 LDU stud height times the reference chain's Y scale, `radius` its
    6 LDU radius times the X/Z scale (None when X and Z scale differ).
    Cached per part (and per calling model, like `_compute`)."""
    key = (_norm(name), _model_key(model))
    if key in _stud_place_cache:
        return _stud_place_cache[key]
    found = []

    def walk(nm, M, o, d):
        if d > _MAX_DEPTH:
            return
        base = os.path.basename(nm.replace("\\", "/")).lower()
        if d > 0 and base in STUD_FAMILY_PRIMS:
            sx, sy, sz = _scale_factors(M)
            axis = _norm3(ldraw._app(M, (0.0, -1.0, 0.0)))
            radius = _STUD_PRIM_R * sx if abs(sx - sz) <= 1e-6 else None
            if axis is not None:
                found.append((o, axis, _STUD_PRIM_LEN * sy, radius))
            return
        path = _resolve_path(nm if nm.endswith(".dat") else nm + ".dat", model)
        if not path:
            return
        for ln in ldraw._lines(path):
            t = ln.split()
            if not t or t[0] != "1" or len(t) < 15:
                continue
            try:
                v = list(map(float, t[2:14]))
            except ValueError:
                continue
            so = ldraw._app(M, v[0:3])
            so = (so[0] + o[0], so[1] + o[1], so[2] + o[2])
            walk(" ".join(t[14:]).strip(), ldraw._mul(M, tuple(v[3:12])), so, d + 1)

    walk(_norm(name), ldraw.I3, (0.0, 0.0, 0.0), 0)
    _stud_place_cache[key] = found
    return found


def _coincides_with_stud_placement(c, stud_places):
    """does male `c` sit exactly on a stud-family primitive
    placement? Same axis direction (dot >= AXIS_COS), `c.pos` on the
    primitive's axis line (within `_EXACT_TOL`), the primitive's radius 6
    (within `_EXACT_TOL`), and `c`'s own span along the axis inside the
    primitive's span (3665a's second stud: a `stud2a` placed at y 4 with Y
    scale 2 spans y 4 to -4; the declared `R 6 4` at y 0 spans 0 to -4)."""
    axis = _axis(c.R)
    length = sum(s[2] for s in c.secs)
    for (o, a, plen, prad) in stud_places:
        if prad is None or not _near(prad, _STUD_PRIM_R):
            continue
        if axis[0] * a[0] + axis[1] * a[1] + axis[2] * a[2] < _AXIS_COS - _EPS_COS:
            continue
        along, across = _along_across(o, c.pos, a)
        if across > _EXACT_TOL:
            continue
        signed = sum((c.pos[n] - o[n]) * a[n] for n in range(3))
        if signed < -_EXACT_TOL or signed + length > plen + _EXACT_TOL:
            continue
        return True
    return False


# ---------------------------------------------------------------------------
# 0.1.1: three real stud contacts 0.1.0 missed, each derived from
# the geometry that states it, each verified only where rules.md 1.7 says so.
# ---------------------------------------------------------------------------

# (1) The hollow stud's bore. `stud2a.dat` ("Stud Open without Base Edges")
# is `stud2.dat` without its base edges; both draw the same R 4 bore, 4 LDU
# deep, open at the stud's tip. The shadow library declares that bore for
# `stud2.dat` (`SNAP_CYL [ID=studO] [gender=F] [caps=one] [secs=R 4 4]
# [pos=0 -4 0] [ori=1 0 0 0 -1 0 0 0 -1]`, verified in v0.1.0 by rules.md
# 1.7 item 2) and not for `stud2a.dat`, whose shadow file says why: "parts
# using this still need to (optionally) add the hole part of the stud. This
# is not done here because in most parts it will extend beyond the stud."
# So a part either declares the bore itself (87087's `F R 4 20` at its side
# stud's tip, no id) or leaves it out. The engine reads the bore off the primitive,
# exactly where `stud2.dat`'s own line puts it.
STUD2A_PRIMS = frozenset({"stud2a.dat"})
_BORE_R = 4.0
_BORE_LEN = 4.0
_STUD2A_FLIP = (1.0, 0.0, 0.0, 0.0, -1.0, 0.0, 0.0, 0.0, -1.0)  # stud2.dat's own bore `ori`
_stud2a_cache = {}


def _stud2a_placements(name, model=None):
    """[(origin, M)] of every `stud2a.dat` placement in `name`'s own subfile
    tree (depth >= 1), `M` the composed reference matrix, in the part frame.
    Cached per part and calling model, like `_stud_placements`."""
    key = (_norm(name), _model_key(model))
    if key in _stud2a_cache:
        return _stud2a_cache[key]
    found = []

    def walk(nm, M, o, d):
        if d > _MAX_DEPTH:
            return
        base = os.path.basename(nm.replace("\\", "/")).lower()
        if d > 0 and base in STUD2A_PRIMS:
            found.append((o, M))
            return
        path = _resolve_path(nm if nm.endswith(".dat") else nm + ".dat", model)
        if not path:
            return
        for ln in ldraw._lines(path):
            t = ln.split()
            if not t or t[0] != "1" or len(t) < 15:
                continue
            try:
                v = list(map(float, t[2:14]))
            except ValueError:
                continue
            so = ldraw._app(M, v[0:3])
            so = (so[0] + o[0], so[1] + o[1], so[2] + o[2])
            walk(" ".join(t[14:]).strip(), ldraw._mul(M, tuple(v[3:12])), so, d + 1)

    walk(_norm(name), ldraw.I3, (0.0, 0.0, 0.0), 0)
    _stud2a_cache[key] = found
    return found


def _stud2a_bore_candidates(name, model=None):
    """[(origin, stud_axis, bore Conn)], one per `stud2a.dat` placement of
    System size: X and Z scale 1 within `_SCALE_TOL` (a bore of radius 4
    exactly as drawn). The bore is `stud2.dat`'s own declared one, placed
    by the same reference: `F R 4 (4 * Y scale)`, `caps=one`, at the stud's
    tip (`M` applied to (0, -4, 0)), its axis pointing back into the stud
    (`M` times `stud2.dat`'s `ori`), `source="derived"`."""
    out = []
    for (o, M) in _stud2a_placements(name, model):
        sx, sy, sz = _scale_factors(M)
        if abs(sx - 1.0) > _SCALE_TOL or abs(sz - 1.0) > _SCALE_TOL:
            continue
        axis = _norm3(ldraw._app(M, (0.0, -1.0, 0.0)))
        if axis is None:
            continue
        t = ldraw._app(M, (0.0, -_BORE_LEN, 0.0))
        tip = (o[0] + t[0], o[1] + t[1], o[2] + t[2])
        R = _orthonormalize(ldraw._mul(M, _STUD2A_FLIP))
        bore = Conn("cyl", "F", tip, R, [("R", _BORE_R, _BORE_LEN * sy)], "one", None, False,
                    None, "derived", None)
        out.append((o, axis, bore))
    return out


def _is_verified_stud_at(conns, o, axis, plen, tube_conns, stud_places):
    """True when `conns` holds a male that rules.md 1.7 verifies, its axis
    along `axis` (dot >= AXIS_COS), its `pos` on the primitive's axis line
    (across within `_EXACT_TOL`) and inside the primitive's own span, `o`
    to `o + plen * axis` (within `_EXACT_TOL`): the same placement reading
    as item 4's (3665a's rear stud: a `stud2a` at y 4 with Y scale 2 spans
    y 4 to -4, and its verified stud sits at y 0)."""
    for c in conns:
        if c.kind != "cyl" or c.gender != "M":
            continue
        a = _axis(c.R)
        if a[0] * axis[0] + a[1] * axis[1] + a[2] * axis[2] < _AXIS_COS - _EPS_COS:
            continue
        _along, across = _along_across(o, c.pos, axis)
        if across > _EXACT_TOL:
            continue
        signed = sum((c.pos[n] - o[n]) * axis[n] for n in range(3))
        if signed < -_EXACT_TOL or signed > plen + _EXACT_TOL:
            continue
        if is_stud_system(c, tube_conns, stud_places):
            return True
    return False


# A male section narrower than a stud (radius at most 5, a stud's 6 less
# RADIUS_TOL: a bar, a whip, an axle) lying along a bore's axis inside it
# fills the bore.
_BORE_FILL_R = 5.0
# How far a declared female's `pos` may sit from a bore's mouth and still
# be that bore (rules.md 1.7): `_EXACT_TOL`. Measured on this library: all
# 463 declared single-section R 4 females overlapping an open stud2a bore
# sit on its axis within 1e-6, and those declared at the tip sit on it.
_BORE_AXIS_TOL = 0.01


def _bore_filled(conns, bore):
    """True when a male of `conns` has a section of radius at most
    `_BORE_FILL_R` on the bore's axis line (across within `_TUBE_DUP_TOL`)
    whose span overlaps the bore's by more than `_EPS_LEN`: something of the
    part itself sits in the hole (79435's bar), so it is not open."""
    axis = _axis(bore.R)
    b_lo, b_hi = 0.0, sum(s[2] for s in bore.secs)
    for c in conns:
        if c.kind != "cyl" or c.gender != "M" or not c.secs:
            continue
        a = _axis(c.R)
        if abs(a[0] * axis[0] + a[1] * axis[1] + a[2] * axis[2]) < _AXIS_COS - _EPS_COS:
            continue
        _along, across = _along_across(bore.pos, c.pos, axis)
        if across > _TUBE_DUP_TOL:
            continue
        for (_v, r, lo, hi) in _project_intervals(c, bore.pos, axis):
            if r <= _BORE_FILL_R + _EPS_LEN and min(hi, b_hi) - max(lo, b_lo) > _EPS_LEN:
                return True
    return False


# ---------------------------------------------------------------------------
# 0.1.1,: a bore is read off the part's geometry, not
# off its snaps. the verification notes `_bore_filled`
# reads only the part's males, so a filler with no snap (30346's lens, a
# `4-8sphe.dat`) or one declared from the tip outward (189c01's contact tube,
# `u9067.dat`) passed. a declared bore's depth was the shadow library's,
# never measured (11203's stopper ring at 4 of a declared 8). `caps`
# on a derived bore said `one` whatever lay past its end.
#
# The measurement, stated in rules.md 1.7 ("How a bore is measured"): every
# triangle and quad (LDraw line types 3 and 4) of the part's full subfile
# tree, every primitive and subpart at any depth, with or without a snap,
# transformed into the part frame. A bore is `(mouth, axis, L)`: the
# mouth at the stud's tip, the axis pointing into the stud, the stated
# length L. Its **blocked depth** is the smallest `t` (distance from the
# mouth along the axis) at which any surface point lies strictly within
# `BORE_PROBE_R` of the axis, over `BORE_MOUTH_TOL <= t <= L +
# BORE_FAR_LEN`; none there reads as clear to the end of that window.
# Lines (types 2 and 5) are edges, not surfaces, and are not read.
# ---------------------------------------------------------------------------

# 3.6 LDU: a bore is R 4, and its own wall, drawn as a polygon, comes
# inside 4: a 16-segment `4-4cyli.dat` to 4 cos(11.25 deg) = 3.923, an
# 8-segment one to 4 cos(22.5 deg) = 3.696. 3.6 sits inside every wall this
# library draws and outside nothing a bar or pin could pass: 11203's stopper
# ring (`stud2s2e.dat`, inner radius 3.5), 189c01's contact tube (R 3 to
# R 4), 30346's lens (a sphere of radius 4 on the axis) all come inside it.
_BORE_PROBE_R = 3.6
# Geometry lying in the mouth's own plane (within 0.01 LDU of the tip) is
# not inside the bore: a headgear's disc closing a head's stud at depth 0
# is the occupied-joint class, counted in the manifest, not this rule.
_BORE_MOUTH_TOL = 0.01
# A bore is verified only when its measured clear depth is at least what
# rules.md 1.1 requires of any contact: OVERLAP_MIN (1.0 LDU; `_OVERLAP_MIN`
# below). A shallower one cannot hold a meeting pin at all.
_BORE_MIN_DEPTH = 1.0
# How far past a bore's shipped end the measurement looks to decide `caps`:
# clear for 6 LDU more (half a brick's width, more than a plate's height)
# reads as open at the far end, `caps=none`; anything closer, `caps=one`.
_BORE_FAR_LEN = 6.0

_tri_file_cache = {}
_refless = {}  # path -> True when the file places no subfile


def _reads_through_model(path):
    """Can reading `path`'s triangles depend on the model? Only if the file
    places another file (type 1), which is resolved through the model."""
    got = _refless.get(path)
    if got is None:
        got = _refless[path] = not any(ln[:2] == "1 " or ln[:2] == "1\t" for ln in ldraw._lines(path))
    return not got


def _file_triangles(path, model=None, depth=0):
    """Tuple of triangles (each a 9-tuple of floats) of the LDraw file at
    `path` and its whole subfile tree, in that file's own frame. Quads are
    split into two triangles. Memoised per file path, and per model when the
    file places subfiles (those resolve through the model,
    which can shadow a library file; a file with no placement reads the same
    for everyone and is shared)."""
    key = (path, _model_key(model) if _reads_through_model(path) else None)
    if key in _tri_file_cache:
        return _tri_file_cache[key]
    _tri_file_cache[key] = ()  # cycle guard
    out = []
    if depth <= _MAX_DEPTH:
        for ln in ldraw._lines(path):
            t = ln.split()
            if not t:
                continue
            if t[0] == "3" and len(t) >= 11:
                try:
                    out.append(tuple(map(float, t[2:11])))
                except ValueError:
                    pass
            elif t[0] == "4" and len(t) >= 14:
                try:
                    v = tuple(map(float, t[2:14]))
                except ValueError:
                    continue
                out.append(v[0:9])
                out.append(v[0:3] + v[6:12])
            elif t[0] == "1" and len(t) >= 15:
                try:
                    v = list(map(float, t[2:14]))
                except ValueError:
                    continue
                sub = " ".join(t[14:]).strip()
                sp = _resolve_path(sub if sub.lower().endswith(".dat") else sub + ".dat", model)
                if not sp:
                    continue
                M = tuple(v[3:12])
                o = v[0:3]
                for tri in _file_triangles(sp, model, depth + 1):
                    q = []
                    for k in range(3):
                        p = ldraw._app(M, tri[3 * k:3 * k + 3])
                        q.extend((p[0] + o[0], p[1] + o[1], p[2] + o[2]))
                    out.append(tuple(q))
    res = tuple(out)
    _tri_file_cache[key] = res
    return res


def _part_triangles(name, model=None):
    path = _resolve_path(_norm(name), model)
    return _file_triangles(path, model) if path else ()


def _clip_t(poly, lo, hi):
    """Clip a convex polygon of (t, u, w) points to lo <= t <= hi."""
    for (bound, keep_ge) in ((lo, True), (hi, False)):
        if not poly:
            return poly
        out = []
        n = len(poly)
        for k in range(n):
            a, b = poly[k], poly[(k + 1) % n]
            ina = a[0] >= bound if keep_ge else a[0] <= bound
            inb = b[0] >= bound if keep_ge else b[0] <= bound
            if ina:
                out.append(a)
            if ina != inb:
                s = (bound - a[0]) / (b[0] - a[0])
                out.append((bound, a[1] + s * (b[1] - a[1]), a[2] + s * (b[2] - a[2])))
        poly = out
    return poly


def _poly_within(poly, r):
    """True when the (u, w) projection of convex `poly` comes strictly
    within `r` of the origin (the bore's axis)."""
    if not poly:
        return False
    pts = [(p[1], p[2]) for p in poly]
    r2 = r * r
    for (u, w) in pts:
        if u * u + w * w < r2:
            return True
    n = len(pts)
    if n >= 3:
        # origin inside the projected polygon (either winding)
        sgn = 0
        inside = True
        for k in range(n):
            (ax, ay), (bx, by) = pts[k], pts[(k + 1) % n]
            cr = (bx - ax) * (0.0 - ay) - (by - ay) * (0.0 - ax)
            if abs(cr) < 1e-12:
                continue
            s = 1 if cr > 0 else -1
            if sgn == 0:
                sgn = s
            elif s != sgn:
                inside = False
                break
        if inside and sgn != 0:
            return True
    for k in range(n):
        (ax, ay), (bx, by) = pts[k], pts[(k + 1) % n]
        dx, dy = bx - ax, by - ay
        L2 = dx * dx + dy * dy
        if L2 <= 0.0:
            continue
        s = max(0.0, min(1.0, -(ax * dx + ay * dy) / L2))
        px, py = ax + s * dx, ay + s * dy
        if px * px + py * py < r2:
            return True
    return False


_TRI_CELL = 16.0
_tri_grid_cache = {}
_blocked_cache = {}


def _tri_grid(tris):
    """A spatial hash of `tris` (cells of `_TRI_CELL` LDU over each
    triangle's bounding box), memoised per triangle tuple. Only a speed-up:
    it never drops a triangle whose box meets the queried box."""
    key = id(tris)
    got = _tri_grid_cache.get(key)
    if got is not None and got[0] is tris:
        return got[1]
    cache = isinstance(tris, tuple)  # a file's memoised triangles; a list is a one-off
    grid = {}
    f = math.floor
    for k, t in enumerate(tris):
        x0, x1 = min(t[0], t[3], t[6]), max(t[0], t[3], t[6])
        y0, y1 = min(t[1], t[4], t[7]), max(t[1], t[4], t[7])
        z0, z1 = min(t[2], t[5], t[8]), max(t[2], t[5], t[8])
        for cx in range(int(f(x0 / _TRI_CELL)), int(f(x1 / _TRI_CELL)) + 1):
            for cy in range(int(f(y0 / _TRI_CELL)), int(f(y1 / _TRI_CELL)) + 1):
                for cz in range(int(f(z0 / _TRI_CELL)), int(f(z1 / _TRI_CELL)) + 1):
                    grid.setdefault((cx, cy, cz), []).append(k)
    if cache:
        _tri_grid_cache[key] = (tris, grid)
    return grid


def _tris_near(tris, mouth, ax, lo, hi, r):
    """The triangles of `tris` whose cells meet the box around the probe
    cylinder (the segment mouth + t * ax, lo <= t <= hi, widened by r)."""
    if len(tris) < 64:
        return tris
    a = [mouth[n] + lo * ax[n] for n in range(3)]
    b = [mouth[n] + hi * ax[n] for n in range(3)]
    if not isinstance(tris, tuple):  # a one-off list: a plain box filter
        x0, x1 = min(a[0], b[0]) - r, max(a[0], b[0]) + r
        y0, y1 = min(a[1], b[1]) - r, max(a[1], b[1]) + r
        z0, z1 = min(a[2], b[2]) - r, max(a[2], b[2]) + r
        return [t for t in tris
                if not (max(t[0], t[3], t[6]) < x0 or min(t[0], t[3], t[6]) > x1
                        or max(t[1], t[4], t[7]) < y0 or min(t[1], t[4], t[7]) > y1
                        or max(t[2], t[5], t[8]) < z0 or min(t[2], t[5], t[8]) > z1)]
    grid = _tri_grid(tris)
    f = math.floor
    rng = [range(int(f((min(a[n], b[n]) - r) / _TRI_CELL)), int(f((max(a[n], b[n]) + r) / _TRI_CELL)) + 1)
           for n in range(3)]
    idx = set()
    for cx in rng[0]:
        for cy in rng[1]:
            for cz in rng[2]:
                idx.update(grid.get((cx, cy, cz), ()))
    return [tris[k] for k in sorted(idx)]


def _bore_blocked_depth(tris, mouth, axis, hi, r=_BORE_PROBE_R, lo=_BORE_MOUTH_TOL):
    """The smallest t in [lo, hi] at which a surface of `tris` lies strictly
    within `r` of the line through `mouth` along unit `axis` (the bore's
    blocked depth), or None when nothing does. Exact to 1e-7 LDU (bisection
    per triangle on the clipped, projected triangle). Memoised per
    triangle tuple and query."""
    ckey = (id(tris), tuple(mouth), tuple(axis), hi, r, lo)
    got = _blocked_cache.get(ckey)
    if got is not None and got[0] is tris:
        return got[1]
    res = _bore_blocked_depth_raw(tris, mouth, axis, hi, r, lo)
    if isinstance(tris, tuple):
        _blocked_cache[ckey] = (tris, res)
    return res


def _bore_blocked_depth_raw(tris, mouth, axis, hi, r, lo):
    ax = _norm3(axis)
    tris = _tris_near(tris, mouth, ax, lo, hi, r)
    # an orthonormal pair across the axis
    ref = (1.0, 0.0, 0.0) if abs(ax[0]) < 0.9 else (0.0, 1.0, 0.0)
    e1 = _norm3((ref[1] * ax[2] - ref[2] * ax[1], ref[2] * ax[0] - ref[0] * ax[2],
                 ref[0] * ax[1] - ref[1] * ax[0]))
    e2 = (ax[1] * e1[2] - ax[2] * e1[1], ax[2] * e1[0] - ax[0] * e1[2], ax[0] * e1[1] - ax[1] * e1[0])
    mx, my, mz = mouth
    best = None
    for tri in tris:
        poly = []
        for k in range(3):
            dx, dy, dz = tri[3 * k] - mx, tri[3 * k + 1] - my, tri[3 * k + 2] - mz
            poly.append((dx * ax[0] + dy * ax[1] + dz * ax[2],
                         dx * e1[0] + dy * e1[1] + dz * e1[2],
                         dx * e2[0] + dy * e2[1] + dz * e2[2]))
        tmin = min(p[0] for p in poly)
        tmax = max(p[0] for p in poly)
        top = hi if best is None else min(hi, best)
        if tmax < lo or tmin > top:
            continue
        if min(p[1] for p in poly) >= r or max(p[1] for p in poly) <= -r \
                or min(p[2] for p in poly) >= r or max(p[2] for p in poly) <= -r:
            continue
        if not _poly_within(_clip_t(poly, lo, top), r):
            continue
        a, b = max(lo, tmin), top
        if _poly_within(_clip_t(poly, lo, a), r):
            best = a
            continue
        while b - a > 1e-7:
            m = 0.5 * (a + b)
            if _poly_within(_clip_t(poly, lo, m), r):
                b = m
            else:
                a = m
        best = b
    return best


# The mouth-plane exemption is for
# ANOTHER part's geometry, never the part's own. A Shortcut is read as its
# leaf parts (descending through any Shortcut it references, so a nested
# assembly's head and helmet are two leaves); the leaf whose wall forms the
# bore (a surface within `_BORE_WALL_R` of the axis between 0.01 and 1 LDU
# deep) owns it. The owner's geometry closes the bore from `-BORE_MOUTH_TOL`
# (the mouth plane counts: t1116's own 4-4disc lies in its stud's tip
# plane); every other leaf's only from `+BORE_MOUTH_TOL` (a hat's disc on a
# head's stud occupied-joint class). A part that is not a Shortcut
# is one leaf, all its own.
_BORE_WALL_R = 4.4
_leaf_cache = {}
_geo_cache = {}


def _is_shortcut_file(path):
    for ln in ldraw._lines(path)[:30]:
        if "!LDRAW_ORG" in ln:
            return "Shortcut" in ln
    return False


def _shortcut_leaves(name, model=None):
    """[(leaf name, M, o)]: the non-Shortcut files a Shortcut `name` places,
    descending through any Shortcut it references, each with its composed
    placement in `name`'s frame; `[(name, I3, origin)]` when `name` is not a
    Shortcut. The Shortcut's own type 3 and 4 lines, if any, form a leaf of
    their own, named `name` with a None placement."""
    key = (_norm(name), _model_key(model))
    if key in _leaf_cache:
        return _leaf_cache[key]
    path = _resolve_path(_norm(name), model)
    out = []
    if not path or not _is_shortcut_file(path):
        out = [(_norm(name)[:-4], ldraw.I3, (0.0, 0.0, 0.0))]
    else:
        def walk(p, M, o, d):
            own = False
            for ln in ldraw._lines(p):
                t = ln.split()
                if not t:
                    continue
                if t[0] in ("3", "4"):
                    own = True
                if t[0] != "1" or len(t) < 15:
                    continue
                try:
                    v = list(map(float, t[2:14]))
                except ValueError:
                    continue
                sub = " ".join(t[14:]).strip()
                sp = _resolve_path(sub if sub.lower().endswith(".dat") else sub + ".dat", model)
                if not sp:
                    continue
                so = ldraw._app(M, v[0:3])
                so = (so[0] + o[0], so[1] + o[1], so[2] + o[2])
                M2 = ldraw._mul(M, tuple(v[3:12]))
                if d < _MAX_DEPTH and _is_shortcut_file(sp):
                    walk(sp, M2, so, d + 1)
                else:
                    base = sub[:-4] if sub.lower().endswith(".dat") else sub
                    out.append((base, M2, so))
            if own:
                out.append((None, M, o, p))
        walk(path, ldraw.I3, (0.0, 0.0, 0.0), 0)
    _leaf_cache[key] = out
    return out


class _BoreGeo:
    """A part's geometry for the bore measurement, split by leaf (see
    `_shortcut_leaves`)."""

    def __init__(self, name, model=None):
        leaves = _shortcut_leaves(name, model)
        # weak: the global _geo_cache must not keep a freed model alive
        self._bare = model is None
        self._model_ref = weakref.ref(model) if model is not None else None
        self.placed = leaves
        self._leaf_conns = {}
        if len(leaves) == 1 and leaves[0][0] is not None and leaves[0][1] is ldraw.I3:
            self.leaves = [_part_triangles(name, model)]
        else:
            self.leaves = []
            for lf in leaves:
                if lf[0] is None:  # a Shortcut file's own faces
                    #: placed as that Shortcut is placed
                    # (at the top level the identity; one Shortcut deeper,
                    # the composed placement `walk` recorded with them).
                    _none, M, o, fpath = lf
                    own = []
                    for ln in ldraw._lines(fpath):
                        t = ln.split()
                        try:
                            if t and t[0] == "3" and len(t) >= 11:
                                own.append(tuple(map(float, t[2:11])))
                            elif t and t[0] == "4" and len(t) >= 14:
                                v = tuple(map(float, t[2:14]))
                                own.append(v[0:9])
                                own.append(v[0:3] + v[6:12])
                        except ValueError:
                            pass
                    placed = []
                    for tri in own:
                        pts = []
                        for k in range(3):
                            pp = ldraw._app(M, tri[3 * k:3 * k + 3])
                            pts.extend((pp[0] + o[0], pp[1] + o[1], pp[2] + o[2]))
                        placed.append(tuple(pts))
                    self.leaves.append(tuple(placed))
                    continue
                base, M, o = lf
                tris = _part_triangles(base, model)
                q = []
                for tri in tris:
                    pts = []
                    for k in range(3):
                        pp = ldraw._app(M, tri[3 * k:3 * k + 3])
                        pts.extend((pp[0] + o[0], pp[1] + o[1], pp[2] + o[2]))
                    q.append(tuple(pts))
                self.leaves.append(tuple(q))
        self._split = {}

    def _conns_of(self, k):
        """Leaf k's own snaps, placed in the Shortcut's frame."""
        if k not in self._leaf_conns:
            lf = self.placed[k]
            out = []
            if lf[0] is not None:
                base, M, o = lf
                model = None
                if not self._bare:
                    model = self._model_ref()
                    if model is None:
                        raise ReferenceError("_BoreGeo used after its model was collected: "
                                             "it will not answer from the bare library")
                for c in points(base, model):
                    pp = ldraw._app(M, c.pos)
                    out.append((c.gender, (pp[0] + o[0], pp[1] + o[1], pp[2] + o[2]),
                                c.secs[0][1] if c.secs and len(c.secs[0]) > 1 else None))
            self._leaf_conns[k] = out
        return self._leaf_conns[k]

    def split(self, mouth, axis, length, radius=_BORE_R):
        """(own, others): the owner leaves' triangles and the rest's. The
        owner is the leaf whose own snaps hold this female (same position
        within EXACT_TOL, same first-section radius): the leaf the snap came
        from. Failing that, the leaf whose surface forms the bore's wall
        (within `_BORE_WALL_R` of the axis, 0.01 to 1 LDU deep); failing
        that, every leaf."""
        if len(self.leaves) == 1:
            return self.leaves[0], ()
        owners = [k for k in range(len(self.leaves))
                  if any(g == "F" and r is not None and abs(r - radius) <= _EXACT_TOL
                         and _dist(pp, mouth) <= _EXACT_TOL for (g, pp, r) in self._conns_of(k))]
        if not owners:
            hi = min(length, 1.0)
            owners = [k for k, lt in enumerate(self.leaves)
                      if _bore_blocked_depth_raw(lt, mouth, _norm3(axis), hi, _BORE_WALL_R,
                                                 _BORE_MOUTH_TOL) is not None]
        if not owners:
            owners = list(range(len(self.leaves)))
        key = tuple(owners)
        if key not in self._split:
            own = tuple(t for k in owners for t in self.leaves[k])
            oth = tuple(t for k, lt in enumerate(self.leaves) if k not in owners for t in lt)
            self._split[key] = (own, oth)
        return self._split[key]


def _bore_geo(name, model=None):
    key = (_norm(name), _model_key(model))
    g = _geo_cache.get(key)
    if g is None:
        g = _geo_cache[key] = _BoreGeo(name, model)
    return g


def _measure_bore(tris, mouth, axis, length, others=()):
    """for one bore of stated `length`: `(shipped, caps)`.
    `tris` is the geometry of the leaf that owns the bore (a `_BoreGeo`, or
    plain triangles): it blocks from `-BORE_MOUTH_TOL`, the mouth plane
    included. `others`, another leaf's geometry inside a
    Shortcut, blocks only from `+BORE_MOUTH_TOL`. `shipped` is the bore's
    measured clear depth, never more than `length` (`length` itself when
    the blocked depth is within EXACT_TOL of it or beyond; otherwise the
    blocked depth rounded down to 0.01 LDU), and `caps` is "none" when
    nothing blocks it for `BORE_FAR_LEN` past `shipped` (open at the far
    end), else "one". The caller verifies the bore only when
    `shipped >= BORE_MIN_DEPTH - EPS_LEN`."""
    if isinstance(tris, _BoreGeo):
        tris, others = tris.split(mouth, axis, length)
    hi = length + _BORE_FAR_LEN
    d1 = _bore_blocked_depth(tris, mouth, axis, hi, lo=-_BORE_MOUTH_TOL)
    d2 = _bore_blocked_depth(others, mouth, axis, hi) if others else None
    ds = [x for x in (d1, d2) if x is not None]
    d = min(ds) if ds else None
    if d is None:
        return length, "none"
    if d >= length - _EXACT_TOL:
        return length, ("one" if d < length + _BORE_FAR_LEN else "none")
    return math.floor((d + 1e-6) * 100.0) / 100.0, "one"


def _bore_deep_enough(shipped):
    return shipped >= _BORE_MIN_DEPTH - _EPS_LEN


def _stud2a_bore_states(name, conns, model=None):
    """One entry per `stud2a.dat` placement of `name`, in placement order:
    `(o, M, state, bore)`. `state`: "scaled" (not of System size; `bore`
    None), "no_stud" (its stud is not a verified male of the part),
    "filled" (a male of the part lies in the bore, `_bore_filled`),
    "blocked" (the part's own geometry comes within `BORE_PROBE_R` of the
    axis less than OVERLAP_MIN deep: 189c01's contact tube, 30346's lens),
    "open" (else). `bore` is the candidate as `stud2.dat` declares its own,
    `F R 4 (4 x Y scale)` at the tip, pointing in, at its full walled
    length (the stud's length); for "open" and "blocked" the measured
    `(shipped, caps)` (`_measure_bore`) ride along as a 5th and 6th item."""
    cands = _stud2a_bore_candidates(name, model)
    by_origin = {}
    for (o, axis, bore) in cands:
        by_origin.setdefault(o, []).append((axis, bore))
    tubes = places = tris = None
    out = []
    for (o, M) in _stud2a_placements(name, model):
        got = by_origin.get(o)
        if not got:
            out.append((o, M, "scaled", None))
            continue
        axis, bore = got.pop(0)
        if tubes is None:
            tubes = _derive_tube_conns(name, model)
            places = _stud_placements(name, model)
        L = sum(sec[2] for sec in bore.secs)
        # the stud must be one the part itself states (rules.md 1.7
        # items 2 to 4), never a stud the engine derives: a fallback stud (60636,
        # s/2557s01) or a composite's derived stud (derived after the bores).
        stated = [c for c in conns if c.source != "derived"]
        if not _is_verified_stud_at(stated, o, axis, L, tubes, places):
            out.append((o, M, "no_stud", bore))
            continue
        if _bore_filled(conns, bore):
            out.append((o, M, "filled", bore))
            continue
        if tris is None:
            tris = _bore_geo(name, model)
        shipped, caps = _measure_bore(tris, bore.pos, _axis(bore.R), L)
        state = "open" if _bore_deep_enough(shipped) else "blocked"
        out.append((o, M, state, bore, shipped, caps))
    return out


def _open_stud2a_bores(name, conns, model=None):
    """[Conn]: the bores of `name`'s hollow studs that are stud-system,
    given the part's own final snaps `conns`: a System-size `stud2a.dat`
    placement whose stud is a verified stud of the part (the shadow
    library did not SNAP_CLEAR it, or redeclared it as a stud), whose bore
    no male of the part fills (`_bore_filled`) and whose bore the part's
    own geometry leaves clear at least OVERLAP_MIN deep. Each is the
    bore as the engine derives it: `secs` its measured clear depth, never more
    than the stud's walled length, `caps` measured."""
    out = []
    for st in _stud2a_bore_states(name, conns, model):
        if st[2] != "open":
            continue
        bore, shipped, caps = st[3], st[4], st[5]
        v, r, _ln = bore.secs[0]
        out.append(dataclasses.replace(bore, secs=[(v, r, shipped)], caps=caps))
    return out


def _stud2a_bores(name, model=None):
    """The context `is_stud_system` needs for rules.md 1.7's hollow-stud
    bore item: `_open_stud2a_bores` over the part's own final snaps. Not
    cached here (it reads `points`, whose cache tests clear; the walks under
    it are cached). The release passes it; a caller that does not gets only
    the derived bores, which are verified by their source. Since 
    a real part's declared bores carry their verdict on the Conn itself
    (`Conn.bore`), so this context decides only a Conn that has none."""
    return _open_stud2a_bores(name, points(name, model), model)


def _coincides_with_bore(c, bores):
    """True when female `c` is one of `bores` as the part itself declares
    it: `c.pos` at the bore's mouth, the stud's tip (within
    `_BORE_AXIS_TOL`), and its axis pointing into the stud like the bore's
    (dot >= AXIS_COS). That is `stud2.dat`'s own declaration, only of the
    part's chosen depth (87087's `F R 4 20` at its side stud's tip).

    Two other placements are NOT read as the bore and stay unverified: a
    bore declared from the stud's base outward (the 3665 family, 29115),
    which sits at the position of the part's own stud, the phantom socket
    rules.md 1.7 refuses; and one declared from below the stud, a
    through-hole running up into it (2417, 2599, 30284 and others), which
    is probably the bore but was not established here."""
    for b in bores:
        if _dist(c.pos, b.pos) > _BORE_AXIS_TOL:
            continue
        axis = _axis(b.R)
        a = _axis(c.R)
        if a[0] * axis[0] + a[1] * axis[1] + a[2] * axis[2] < _AXIS_COS - _EPS_COS:
            continue
        return True
    return False


def _is_bore_shape(c):
    """A female `cyl` of exactly one section, `R 4` (exact), not centred:
    the only shape rules.md 1.7 reads as a hollow-stud bore."""
    return (c.kind == "cyl" and c.gender == "F" and len(c.secs) == 1 and not c.center
            and _shape_family(c.secs[0][0]) == "R" and _near(c.secs[0][1], _BORE_R))


def _bore_verdict(tris, c, stud_len):
    """for one declared bore `c` whose stud's walled length is
    `stud_len`: `(ok, shipped, caps)`. rules.md 1.7, "the through-bore
    rule": a bore is verified when its measured clear depth is at least
    OVERLAP_MIN and, if it is open at its far end (`caps` measured
    "none"), it does not run past its own stud (`shipped <= stud_len`,
    within EXACT_TOL): then whatever meets it, from either end, sits in
    the stud's bore. A longer through-bore's far part is some other hole
    (89678's R 4 24 runs on through a Technic pin's core)."""
    L = c.secs[0][2]
    shipped, caps = _measure_bore(tris, c.pos, _axis(c.R), L)
    ok = _bore_deep_enough(shipped) and (caps == "one" or shipped <= stud_len + _EXACT_TOL)
    return ok, shipped, caps


def _read_declared_bores(name, conns, model=None):
    """`conns` with every declared hollow-stud bore measured and marked
    (`Conn.bore`), rules.md 1.7: a female of `_is_bore_shape` that is
    either `stud2.dat`'s own bore (`id` studO or studC, R 4; its stud is
    its own length) or declared at the mouth of a `stud2a.dat` bore whose
    stud is a verified stud of the part and which no male fills (its stud
    is that placement's walled length). An "ok" bore ships its measured
    depth and caps; a "refused" one ships as declared, unverified. Every
    other Conn is returned unchanged."""
    cands = None
    tris = None
    out = []
    for c in conns:
        if (c.kind == "cyl" and c.gender == "F" and len(c.secs) == 2 and not c.center
                and c.source != "derived" and _is_tube_profile(c.secs)):
            # item 3's composite hollow-stud bore ([R 6, R 4], 85861): the
            # sweep of found one filled (23986's teapot, a disc
            # across its R 6 channel at 4.33 and its lid at y 0). A
            # composite cannot be shortened section by section, so it is
            # verified only when nothing comes within BORE_PROBE_R of its
            # axis over its whole length (from 0.01 past its mouth to 0.01
            # short of its end).
            if tris is None:
                tris = _bore_geo(name, model)
            total = sum(sec[2] for sec in c.secs)
            own, oth = tris.split(c.pos, _axis(c.R), total, c.secs[0][1])
            d = _bore_blocked_depth(own, c.pos, _axis(c.R), total - _EXACT_TOL, lo=-_BORE_MOUTH_TOL)
            if d is None and oth:
                d = _bore_blocked_depth(oth, c.pos, _axis(c.R), total - _EXACT_TOL)
            if d is not None:
                out.append(dataclasses.replace(
                    c, bore=("refused", c.caps, total, total, c.caps, d, c.caps)))
                continue
            out.append(c)
            continue
        if not _is_bore_shape(c) or c.source == "derived":
            out.append(c)
            continue
        stud_len = None
        if (c.id or "").strip().lower() in _STUD_PRIM_IDS:
            stud_len = c.secs[0][2]
        else:
            if cands is None:
                cands = [st[3] for st in _stud2a_bore_states(name, conns, model)
                         if st[2] in ("open", "blocked")]
            for b in cands:
                if _coincides_with_bore(c, [b]):
                    stud_len = sum(sec[2] for sec in b.secs)
                    break
        if stud_len is None:
            out.append(c)
            continue
        if tris is None:
            tris = _bore_geo(name, model)
        ok, shipped, caps = _bore_verdict(tris, c, stud_len)
        # `bore`: (verdict, caps shipped, length shipped, length declared,
        # caps declared, measured clear depth, measured caps)
        declared = (c.secs[0][2], c.caps, shipped, caps)
        if ok:
            v, r, _ln = c.secs[0]
            out.append(dataclasses.replace(c, secs=[(v, r, shipped)], caps=caps,
                                           bore=("ok", caps, shipped) + declared))
        else:
            out.append(dataclasses.replace(c, bore=("refused", c.caps, c.secs[0][2]) + declared))
    return out


def stud2a_bore_outcomes(name, model=None):
    """For the release's known limitations: one outcome per `stud2a.dat`
    placement of `name`, in placement order. "derived" (the engine's bore is in
    the part's snaps), "declared" (a declared female is read as the bore and
    verified, rules.md 1.7 item 3), "covered" (a declared female covers the
    bore but is not read as it, or is read and refused: a composite, a
    centred through-hole, a through-bore running past its stud, or one
    declared elsewhere than the tip; nothing verified there), "no_stud" (the
    stud is not a verified stud of the part), "filled" (a male of the part
    lies in the bore), "blocked" (the part's own geometry fills the bore), "scaled" (not of System size)."""
    pts = points(name, model)
    tubes = _derive_tube_conns(name, model)
    places = _stud_placements(name, model)
    open_bores = _open_stud2a_bores(name, pts, model)
    out = []
    for st in _stud2a_bore_states(name, pts, model):
        state, bore = st[2], st[3]
        if state != "open":
            out.append(state)
        elif any(c.source == "derived" and c.gender == "F" and _dist(c.pos, bore.pos) <= _EXACT_TOL
                 and _is_bore_shape(c) for c in pts):
            out.append("derived")
        elif any(c.kind == "cyl" and c.gender == "F" and c.source != "derived"
                 and _coincides_with_bore(c, [bore]) and is_stud_system(c, tubes, places, open_bores)
                 for c in pts):
            out.append("declared")
        else:
            out.append("covered")
    return out


# (2) The stud of a two-section composite male. 6141
# draws its stud with `stud.dat` at the origin; its shadow file SNAP_CLEARs
# the inherited `studC` and redeclares the plate as `SNAP_CYL [gender=M]
# [caps=none] [secs=R 10 3 R 6 4] [slide=true] [pos=0 3 0]`: the body (R 10,
# y 3 to 0) and the stud (R 6, y 0 to -4) as one shape. `verified` is one
# flag per shape, so the composite ships unverified, and before 0.1.1 the
# stud with it. The stud section coincides exactly with the `stud.dat`
# placement: the engine derives the stud as its own snap there.
def _composite_stud_twins(conns, stud_places, tube_conns):
    """[Conn], `source="derived"`: a male `R 6 4`, `caps=one`, at every
    stud-family primitive placement of radius 6 and height 4 (`stud_places`)
    where no verified male of `conns` sits yet, and a male of `conns` with
    exactly two sections, not centred, has its SECOND section `R 6` spanning
    exactly that placement, from its base to its tip (every length within
    `_EXACT_TOL`). The derived stud takes that composite's own orientation.
    A centred composite (a Technic pin, 4274's `[_L 6.25 2, R 6 16, R 8 2,
    R 6 4]`) and a longer profile (a hilt, a bottle, a telescope: three or
    more sections) are not read this way."""
    out = []
    for (o, a, plen, prad) in stud_places:
        if prad is None or not _near(prad, _STUD_PRIM_R) or not _near(plen, _STUD_PRIM_LEN):
            continue
        if _is_verified_stud_at(conns, o, a, plen, tube_conns, stud_places):
            continue
        for c in conns:
            if (c.kind != "cyl" or c.gender != "M" or len(c.secs) != 2 or c.center
                    or _shape_family(c.secs[1][0]) != "R" or not _near(c.secs[1][1], _STUD_PRIM_R)):
                continue
            ax = _axis(c.R)
            if ax[0] * a[0] + ax[1] * a[1] + ax[2] * a[2] < _AXIS_COS - _EPS_COS:
                continue
            _along, across = _along_across(o, c.pos, a)
            if across > _EXACT_TOL:
                continue
            _v, _r, lo, hi = _project_intervals(c, o, a)[1]
            if not (_near(lo, 0.0) and _near(hi, plen)):
                continue
            out.append(Conn("cyl", "M", o, c.R, [("R", _STUD_PRIM_R, plen)], "one", None, False,
                            None, "derived", None))
            break
    return out


# (3) A composite female one of whose END sections is, by hand check, a
# System anti-stud at the composite's own mouth. Named, never inferred: the
# class "composite female whose first section is R 6 or S 6" holds 958 parts
# in v0.1.0, most of them Technic, bar and container channels, and it stays
# a known limitation.: each entry is keyed by PART, the files
# checked by hand, never by profile (verification a future part whose
# shadow declares the same profile must not get a verified twin unchecked).
# Each entry: the part names (bare, lowercase), the exact shape (secs within
# `_EXACT_TOL`, center, slide, caps), the END section that is the anti-stud
# (0 or -1), and the hand check. The engine derives that section as its own
# female, from the composite's mouth inward, `caps=one`, no slide, and lists
# it immediately BEFORE the composite, so that a stud meeting both (equal
# overlap) forms its edge with the derived snap by rules.md section 2's own
# tie-break (the lower snap id). Both the part and the shape must match.
SECTION_TWINS = (
    # Keyed by GEOMETRY FILE: a part
    # whose own file only points at one of these (one type-1 line, identity
    # placement, followed transitively: 4070's colour variants 407026 and
    # 4211044, its aliases 30069 and 35388, any later alias) inherits the
    # entry with no list to keep. 4070.dat itself, and its five sticker
    # variants, each 4070.dat plus stickers on its faces (none over the back
    # opening), checked by hand as files of their own.
    (frozenset({"4070", "4070d01", "4070d02", "4070d03", "4070d04", "4070dy0"}),
     (("R", 4.0, 8.0), ("S", 6.0, 12.0)), True, True, "none", -1,
     "4070 Brick 1 x 1 with Headlight: the shadow line `SNAP_CYL [gender=F] [caps=none] "
     "[secs=R 4 8 S 6 12] [center=true] [slide=true] [pos=0 10 0] [ori=1 0 0 0 0 1 0 -1 0]` "
     "runs along +Z from z -10 to 10: R 4 (z -10 to -2) is the front hollow stud's bore, "
     "S 6 (z -2 to 10) the brick's back opening. 4070.dat (UPDATE 2003-02) frames the back face "
     "z 10 with four quads (lines 64 to 67) that leave an opening x -6 to 6, y 4 to 16 (its edges "
     "lines 42 and 43); the channel behind it has side walls at x +-6 (lines 89, 90, 93, 94), the "
     "ceiling y 4 (line 39, z -2 to 10) and ends at the front wall z -2 (lines 71 to 74, around "
     "the R 4 hole): 12 x 12, 12 deep, a square anti-stud a stud enters from behind."),
)


_IDENTITY_12 = (0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0)


def _geometry_file(part, model=None):
    """The bare, lowercase name of the file whose geometry `part` is: its
    own file, or, while a file holds exactly one type-1 line and that line
    places its target at the identity (an alias, a Physical_Colour variant),
    that target's, transitively (a loop stops where it closes)."""
    name = os.path.basename(str(part).replace("\\", "/")).lower()
    if name.endswith(".dat"):
        name = name[:-4]
    seen = set()
    while name not in seen:
        seen.add(name)
        path = _resolve_path(name + ".dat", model)
        if not path:
            return name
        ones = []
        for ln in ldraw._lines(path):
            t = ln.split()
            if t and t[0] == "1":
                ones.append(t)
                if len(ones) > 1:
                    return name
        if len(ones) != 1 or len(ones[0]) < 15:
            return name
        try:
            vals = tuple(float(x) for x in ones[0][2:14])
        except ValueError:
            return name
        if any(abs(a - b) > 1e-6 for a, b in zip(vals, _IDENTITY_12)):
            return name
        nxt = os.path.basename(" ".join(ones[0][14:]).strip().replace("\\", "/")).lower()
        name = nxt[:-4] if nxt.endswith(".dat") else nxt
    return name


def _section_twin_spec(c, part=None, model=None):
    """The END index of the anti-stud section of `c` when `part`'s
    geometry file (`_geometry_file`) is one of an entry's files and `c` is
    that entry's exact shape; else None."""
    if c.kind != "cyl" or c.gender != "F" or part is None:
        return None
    bare = _geometry_file(part, model)
    for (parts, secs, center, slide, caps, end, why) in SECTION_TWINS:
        if bare not in parts:
            continue
        if (len(c.secs) != len(secs) or bool(c.center) != center or bool(c.slide) != slide
                or c.caps != caps):
            continue
        if all(_shape_family(v1) == _shape_family(v2) and _near(r1, r2) and _near(l1, l2)
               for ((v1, r1, l1), (v2, r2, l2)) in zip(c.secs, secs)):
            return end
    return None


def _with_section_twins(conns, part=None, model=None):
    """`conns` of `part` with, before every composite `SECTION_TWINS` names
    for that part's geometry file, its derived anti-stud section (see above)."""
    out = []
    for c in conns:
        end = _section_twin_spec(c, part, model)
        if end is not None:
            v, r, ln = c.secs[end]
            ivals = _secs_intervals(c.secs, c.center)
            ax = _axis(c.R)
            if end == -1:
                mouth = ivals[-1][3]
                R = _orthonormalize(ldraw._mul(c.R, _STUD2A_FLIP))  # axis reversed: inward
            else:
                mouth = ivals[0][2]
                R = c.R
            pos = (c.pos[0] + mouth * ax[0], c.pos[1] + mouth * ax[1], c.pos[2] + mouth * ax[2])
            out.append(Conn("cyl", "F", pos, R, [(v, r, ln)], "one", None, False, None,
                            "derived", None))
        out.append(c)
    return out


def _compute(name, depth=0, model=None):
    # The cache key includes whether this is a depth-0 (top-level, "the part actually
    # being asked about") lookup, distinctly from a depth>0 (recursive subfile) one:
    # the derived fallback below only ever fires at depth 0, so a primitive resolved
    # first as a recursive child (e.g. stud4.dat, met while resolving 3001) and later
    # asked about directly (unusual, but points("stud4") is not forbidden) must not
    # reuse that other call's cached result, and vice versa. It also includes the
    # calling model's identity: two different model files can define a same-named
    # CustomPart differently, and a bare system-library lookup (model=None) must
    # never be confused with, or reused by, a model-scoped one.
    norm = _norm(name)
    key = (norm, depth == 0, _model_key(model))
    if key in _cache:
        return _cache[key]
    guard = _cache[key] = {"conns": [], "coverage": "none"}  # cycle guard
    try:
        return _compute_part(norm, key, depth, model)
    except BaseException:
        # a failure (a correction file that cannot be read) must not leave the guard behind as the part's rows:
        # the next reader would get no rows and no word of why
        if _cache.get(key) is guard:
            del _cache[key]
        raise


def _compute_part(norm, key, depth, model):
    """`_compute`'s work for one part, under its cycle guard."""
    ov = _load_override(norm[:-4])
    if ov is not None:
        result = {"conns": ov, "coverage": "override"}
        _cache[key] = result
        return result

    inherited = []
    if depth < _MAX_DEPTH:
        gpath = _resolve_path(norm, model)
        if gpath:
            for ln in ldraw._lines(gpath):
                t = ln.split()
                if not t or t[0] != "1" or len(t) < 15:
                    continue
                sub = " ".join(t[14:]).strip()
                if not sub:
                    continue
                try:
                    v = list(map(float, t[2:14]))
                except ValueError:
                    continue
                pos0 = tuple(v[0:3])
                Rm = tuple(v[3:12])
                child = _compute(sub, depth + 1, model)
                # this level's own scale/mirror, tested once per
                # child (not per Conn -- the reference matrix is the same for all of
                # a child's snaps), then applied (permission gate, and, for a kept
                # Conn, its own secs/seq rescale) per Conn below.
                sx, sy, sz = _scale_factors(Rm)
                skind, sy_f, sr_f = _scale_kind(sx, sy, sz)
                mirrored = _is_mirrored(Rm)
                for c in child["conns"]:
                    if not _scale_permits(c.scale, skind):
                        continue
                    if not _mirror_permits(c.mirror, mirrored):
                        continue
                    p = ldraw._app(Rm, c.pos)
                    p = (p[0] + pos0[0], p[1] + pos0[1], p[2] + pos0[2])
                    R2 = _orthonormalize(ldraw._mul(Rm, c.R))  # the release rule
                    secs2 = _scale_secs(c.secs, sy_f, sr_f)
                    seq2 = tuple(w * sy_f for w in c.seq) if c.seq else c.seq
                    inherited.append(Conn(c.kind, c.gender, p, R2, secs2, c.caps, c.grid,
                                           c.slide, c.id, c.source, c.group, c.center, seq2,
                                           c.scale, c.match, c.mirror))

    spath = _shadow_path(norm)
    conns = _apply_shadow_file(spath, inherited) if spath else list(inherited)
    conns = _dedupe_conns(conns)
    coverage = "shadow" if spath else ("inherited" if inherited else "none")

    # generalised: every part, not a
    # six-part whitelist (`TUBE_FEMALE_PARTS` above is kept only as the
    # original six names the module's own tests still check by hand). Only
    # at depth 0 (the part actually being asked about), same restriction as
    # the derived fallback below and for the same reason: running this for
    # every intermediate primitive met while resolving a PARENT part (e.g. a
    # part's own child subfile that happens to reach the tube primitive
    # itself) would derive a snap for that child BEFORE the parent's own
    # shadow file (and any real antistud it declares there, e.g. 3003's own
    # S16) is even known, and that premature derivation would then flow
    # UP through ordinary inheritance -- already past the point where
    # `_tube_already_covered`'s own check on the parent's `conns` could ever
    # catch it (found and fixed while building this fix: 3003 was gaining a
    # spurious 5th "R" female alongside its real S16, from exactly this).
    if depth == 0:
        tube = _derive_tube_conns(norm, model)
        if tube:
            new_tube = [t for t in tube if not _tube_already_covered(conns, t)]
            if new_tube:
                conns = _dedupe_conns(conns + new_tube)
                if coverage == "none":
                    coverage = "derived"

        # 0.1.1 (see "0.1.1" above `_compute`), at depth 0 only, for the same
        # reason as the tubes. Each appends (or, for a section twin,
        # inserts) only; no snap that v0.1.0 shipped is removed or
        # reordered, except that a section twin moves its composite one id
        # later. (1) the open hollow-stud bores no female of the part
        # already covers ("as for tubes": a declared bore that covers one
        # is itself verified by coincidence instead, rules.md 1.7).
        if conns:
            # (0): the part's own declared hollow-stud
            # bores, measured against its full geometry and marked.
            conns = _read_declared_bores(norm, conns, model)
            bores = _open_stud2a_bores(norm, conns, model)
            new_bores = [b for b in bores if not _tube_already_covered(conns, b)]
            if new_bores:
                conns = _dedupe_conns(conns + new_bores)
            # (2) the stud of a two-section composite male (6141); the
            # dedupe merges it into any male already there.
            twins = _composite_stud_twins(conns, _stud_placements(norm, model), tube)
            if twins:
                conns = _dedupe_conns(conns + twins)
            # (3) the named composite females' anti-stud section, each
            # listed immediately before its composite.
            conns = _with_section_twins(conns, norm, model)

    # The derived fallback (source 4) only ever runs for the part actually being
    # asked about (depth 0), never for an intermediate primitive met along the way
    # (e.g. stud4.dat, whose own shadow entry the LDCad authors deliberately left
    # commented out -- see the shadow file's own //NOTE -- because it causes false
    # "anti-stud" hits wherever it is reused as plain filler geometry inside a
    # bigger shape). Applying it at every recursion level would override that
    # deliberate suppression and manufacture spurious snaps; own
    # framing ("every part its connection points") is about the named part, not
    # each subfile met while resolving it.
    if not conns and depth == 0:
        derived = _derived_fallback(norm, model)
        if derived:
            conns = derived
            coverage = "derived"

    if depth == 0:
        conns, coverage = _apply_patch(norm[:-4], conns, coverage)
        if LEARNED_PATH:
            check_learned()
            conns, coverage = _apply_learned(norm[:-4], conns, coverage)
    result = {"conns": conns, "coverage": coverage}
    _cache[key] = result
    return result


PROVENANCE = {"hand": "patch:hand", "scan": "patch:scan", "sets": "sets"}


def _row_from(e, path):
    """The `source` of one row of a correction file, read from its required structured field `from`: `hand`
    (written by hand; its file's note says from what: the LDraw meshes, measured or read (the part's own, or the
    part placed against other parts), or a shadow row it copies), `scan` (written by `tools/conn_gap_scan.py`) or
    `sets` (read by a mining tool from the poses models put the parts in). A row without it is refused."""
    got = e.get("from") if isinstance(e, dict) else None
    if got not in PROVENANCE:
        raise ValueError(f"{os.path.basename(path)}: a row has no valid provenance field `from` "
                         f"(one of {', '.join(PROVENANCE)}): {got!r}")
    return PROVENANCE[got]


def _read_correction(path):
    """The parsed correction file at `path`; a file that cannot be read or parsed is refused with its name (a broken
    data file is never skipped without a word)."""
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError) as e:
        raise ValueError(f"{os.path.basename(path)}: the correction file cannot be read: {e}") from e


def _patch_conn(e, source="patch"):
    return Conn(kind=e["kind"], gender=e.get("gender"), pos=tuple(e.get("pos", (0.0, 0.0, 0.0))),
                R=_orthonormalize(tuple(e.get("R", ldraw.I3))), secs=[tuple(x) for x in e.get("secs", [])],
                caps=e.get("caps"), grid=tuple(e["grid"]) if e.get("grid") else None,
                slide=bool(e.get("slide", False)), id=e.get("id"), source=source, group=e.get("group"),
                center=bool(e.get("center", False)), seq=tuple(e.get("seq", ())),
                seat={k: tuple(float(x) for x in v[:3]) for k, v in e["seat"].items()} if e.get("seat") else None,
                turns=tuple(tuple(float(x) for x in t) for t in e["turns"]) if e.get("turns") else None,
                match=e.get("match"))


def _apply_patch(canon, conns, coverage):
    """a patch file, `conn_overrides/<part>.patch.json`, corrects a part's computed rows without replacing them:
    `drop` removes the rows matching {gender, pos (within 0.5 LDU), kind}, `add` appends rows (written like an
    override's). Made by hand for a named fault or by `tools/conn_gap_scan.py --write` from the part's geometry."""
    path = os.path.join(OVERRIDES_DIR, canon.replace("/", "_") + ".patch.json")
    if not os.path.isfile(path):
        return conns, coverage
    data = _read_correction(path)
    out = list(conns)
    for d in data.get("drop", []):
        _row_from(d, path)
        out = [c for c in out if not ((d.get("gender") in (None, c.gender)) and (d.get("kind") in (None, c.kind))
                                      and (d.get("pos") is None or _dist(tuple(d["pos"]), c.pos) <= 0.5))]
    for e in data.get("add", []):
        row = _patch_conn(e, _row_from(e, path))
        twin = _duplicate_of(row, out)
        if twin is not None:
            _DUPLICATES.append((canon, row, twin))
        out.append(row)
    return out, coverage + "+patch"


# Rows a patch adds that the part already carries (same kind, gender, group, position within 0.5 LDU, axis and
# sections): an upstream library that later gained the row makes the patch row stale. Collected here, reported by
# `duplicate_rows()` and refused by the release cut.
_DUPLICATES = []


def _duplicate_of(row, rows):
    for c in rows:
        if (c.kind == row.kind and c.gender == row.gender and _dist(c.pos, row.pos) <= 0.5
                and all(abs(a - b) <= 1e-3 for a, b in zip(_axis(c.R), _axis(row.R)))
                and [tuple(x) for x in c.secs] == [tuple(x) for x in row.secs]):
            return c
    return None


def duplicate_rows():
    """[(part, patch row, the row it repeats)] met so far: patch rows equal to a row the part already has."""
    return list(_DUPLICATES)


# Learned rows: extra connector rows kept in their own file and read only when asked (`SKRIDTVIS_CONN_LEARNED=<file>`,
# or `use_learned(path)`; `check_learned` refuses the variable where nothing reads such rows). They only add rows, tagged
# `source="sets"`, after the patch files; a part with no learned row of its own takes its plain part's rows when it
# is a printed variant (3069bp01 takes 3069b's), since a print does not change the shape.
LEARNED_PATH = os.environ.get("SKRIDTVIS_CONN_LEARNED") or None
_learned = None
_PRINT_RE = re.compile(r"^(\d+[a-z]?)(p[a-z0-9]{1,4}|pat\d+|pr\d+)$")


def use_learned(path):
    """Read the learned rows from `path` (a conn-learned.json), or stop reading them (None). Clears the part cache."""
    global LEARNED_PATH, _learned
    LEARNED_PATH = path or None
    _learned = None
    _cache.clear()


def learned_rows(canon):
    """The learned row dicts for one part ([] when none or when learned rows are off)."""
    global _learned
    if not LEARNED_PATH:
        return []
    if _learned is None:
        try:
            with open(LEARNED_PATH, encoding="utf-8") as f:
                _learned = json.load(f).get("parts", {})
        except (OSError, ValueError):
            _learned = {}
    canon = canon[:-4] if canon.lower().endswith(".dat") else canon
    got = _learned.get(canon)
    if got is None:
        m = _PRINT_RE.match(canon)
        got = _learned.get(m.group(1)) if m else None
    return got or []


def _apply_learned(canon, conns, coverage):
    rows = learned_rows(canon)
    if not rows:
        return conns, coverage
    out = list(conns)
    for e in rows:
        c = _patch_conn(e)
        out.append(Conn(c.kind, c.gender, c.pos, c.R, c.secs, c.caps, c.grid, c.slide, c.id, "sets", c.group,
                        c.center, c.seq, c.scale, c.match, c.mirror, c.bore, c.seat, c.turns, c.owner))
    return out, coverage + "+sets"


def points(part_name, model=None):
    """[Conn], part frame, cached per canonical name (and, per calling
    model when `model` is given: a model's own embedded parts, read through
    `ldr_io.Model.find`, take precedence over the system library for that
    model's own lookups only). `model=None` is the documented, model-unaware
    signature."""
    canon = ldraw.canonical(part_name)
    return list(_compute(canon, 0, model)["conns"])


def coverage(part_name, model=None):
    canon = ldraw.canonical(part_name)
    return _compute(canon, 0, model)["coverage"]


def world(flatpart, model=None):
    """[Conn] for an ldr_io.FlatPart, transformed into world coordinates."""
    base = points(flatpart.part, model)
    out = []
    owner = ldraw.canonical(flatpart.part)
    for c in base:
        p = ldraw._app(flatpart.R, c.pos)
        p = (p[0] + flatpart.pos[0], p[1] + flatpart.pos[1], p[2] + flatpart.pos[2])
        R2 = ldraw._mul(flatpart.R, c.R)
        out.append(Conn(c.kind, c.gender, p, R2, c.secs, c.caps, c.grid, c.slide,
                         c.id, c.source, c.group, c.center, c.seq, c.scale, c.match, c.mirror,
                         c.bore, c.seat, c.turns, owner))
    return out


# ---------------------------------------------------------------------------
# Matching and the graph.
# ---------------------------------------------------------------------------

def _axis(R):
    v = ldraw._app(R, (0.0, -1.0, 0.0))
    n = math.sqrt(v[0] * v[0] + v[1] * v[1] + v[2] * v[2])
    if n < 1e-9:
        return (0.0, 0.0, 0.0)
    return (v[0] / n, v[1] / n, v[2] / n)


# One epsilon at every
# threshold, applied the same way everywhere, in this module and in the
# JSON-only checker alike. A placement built from trigonometry (a 90-degree
# turn has cos = 6.123233995736766e-17) lands a physical overlap of exactly
# 1.0 at 0.9999999999999996 or 1.0000000000000004 depending on the stud, so
# without it two readers of one rule disagree at every integer threshold.
# Lengths and radii get `_EPS_LEN` in the permissive direction
# (`ov >= OVERLAP_MIN - EPS`, `across <= tol + EPS`, `|dr| <= tol + EPS`);
# cosines get `_EPS_COS` (`|dot| >= AXIS_COS - EPS`).
_EPS_LEN = 1e-6
_EPS_COS = 1e-9
_AXIS_COS = 0.99


def _axes_aligned(Ra, Rb, cos_tol=_AXIS_COS):
    a, b = _axis(Ra), _axis(Rb)
    dot = a[0] * b[0] + a[1] * b[1] + a[2] * b[2]
    return abs(dot) >= cos_tol - _EPS_COS


def _along_across(pa, pb, axis):
    dx, dy, dz = pb[0] - pa[0], pb[1] - pa[1], pb[2] - pa[2]
    along = dx * axis[0] + dy * axis[1] + dz * axis[2]
    rx, ry, rz = dx - along * axis[0], dy - along * axis[1], dz - along * axis[2]
    across = math.sqrt(rx * rx + ry * ry + rz * rz)
    return abs(along), across


def _dist(pa, pb):
    return math.sqrt(sum((pa[i] - pb[i]) ** 2 for i in range(3)))


# the minimum overlap (LDU) two compatible secs sections
# must share along their common axis before a cyl/cyl or cyl/clip pair
# connects, stated once as a normative constant: "Minimum insertion is
# 1.0 LDU of section overlap along the axis, for every cylinder and clip
# kind. No measured pair is below 1.0." A pair at exactly 1.0 connects (the
# comparison below is `< _OVERLAP_MIN`, not `<=`); touching end to end
# (overlap 0, or a negative "gap") never meets, whether or not either side
# sets `slide` -- slide is residual freedom once connected, never a
# gap allowance, so it plays no part in this threshold at all any more.
_OVERLAP_MIN = 1.0

# "equal radius" tolerance for a male fitting a female R (or A) section,
# and for a male cylinder section fitting a female clip.
_RADIUS_TOL = 1.0

# the clip radius gate (kept at its earlier numeric value; only *which*
# male section it is applied to changed, not the number itself).
_CLIP_RADIUS_TOL = 1.5


def _shape_family(v):
    """`_L`/`L_` (SNAP_CYL's own "flexible radius-wise extension to the
    previous/next block") fold into the ordinary round family: they describe a
    taper on a shape that is otherwise R, never a distinct socket type of their
    own. `S` is kept distinct from `R` here: the two are
    still allowed to *meet* (see `_section_fit`, an earlier /S rule below), but
    which one is female now changes how much radius slack is allowed, so the
    two can no longer be silently folded into one family this early."""
    v = v.upper()
    if v in ("_L", "L_"):
        return "R"
    return v


# The 2x2-centre exception
# of `_section_fit` belongs to exactly one socket, the System 2x2 centre
# socket, `S` of radius 16. Any female `S` above 8.0 would
# let a System stud into the middle of a Duplo (S 12), Quatro (S 24) or
# container (S 26 to S 36) socket, or anywhere along a crane arm's slot.
_CENTRE_SOCKET_R = 16.0    # the one female-S radius that is "the 2x2 centre" kind
_JUMPER_STUD_R = 6.0       # ...that also takes a stud-class male at its centre
_EXACT_TOL = 0.01          # "exactly" a radius, for the centre socket and `verified`


def _section_fit(fem_variant, fem_radius, male_variant, male_radius):
    """Does a male secs section of
    `male_variant`/`male_radius` fit a female secs section of
    `fem_variant`/`fem_radius`?

    - into a female **S** (a plate/tile's shallow square socket): a male of
      any secs family whose radius is within `_RADIUS_TOL` of the socket's
      own -- the old "any smaller male" reading let a bar's own R4 section
      seat in a plain S6 anti-stud (verification report: 8 edges, each
      the only link of its pair, "not a joint on LDCad's data"). The one
      named exception is the System 2x2 centre socket, `S` of exactly
      `_CENTRE_SOCKET_R` (16; e.g. 3022's own S16): that one additionally takes a
      stud-class male (round family, `R`) or an axle (`A`) at the jumper
      radius `_JUMPER_STUD_R` -- the jumper technique and the "axle grips a
      2x2 tube" case ("nothing else of radius 6" -- the
      earlier code let ANY family at that radius through, since it never
      checked `mf` at all in this branch; an `S`-family male at the jumper
      radius, which is neither a stud nor an axle, is now refused).
    - into a female **R** (a round tube/hole): a male R, S or A of *equal*
      radius (within `_RADIUS_TOL`) -- a narrow pin rattling around in a wide
      hole, or a wide stud jammed half into a narrow one, are both refused.
    - into a female **A** (an axle-shaped hole): only a male A. Nothing round
      or square is ever a real axle fit, whatever its radius.

    This is asymmetric on purpose (a male's own family only matters for the R
    and A cases, never for S), and it is keyed on the *female's* family, which
    is why callers always pass the female section first."""
    ff = _shape_family(fem_variant)
    mf = _shape_family(male_variant)
    if ff == "A":
        # at its own radius too, not any axle into any axle
        # hole (a Technic A 6 into a Duplo A 9 or a driving ring's A 10).
        return mf == "A" and abs(male_radius - fem_radius) <= _RADIUS_TOL + _EPS_LEN
    if ff == "S":
        if abs(male_radius - fem_radius) <= _RADIUS_TOL + _EPS_LEN:
            return True
        # the 2x2 centre/tube socket admits a stud-class
        # (round family) male or an axle at the jumper radius -- nothing
        # else, whatever its own radius happens to read as. and
        # only the System centre socket, S 16 exactly, is that kind.
        return (abs(fem_radius - _CENTRE_SOCKET_R) <= _EXACT_TOL and mf in ("R", "A")
                and abs(male_radius - _JUMPER_STUD_R) <= _RADIUS_TOL + _EPS_LEN)
    if ff == "R":
        return mf in ("R", "S", "A") and abs(male_radius - fem_radius) <= _RADIUS_TOL + _EPS_LEN
    return False


# the shadow meta's own `id`/`ID` attribute value the
# recognised stud-family PRIMITIVES are declared under (checked directly
# against the shadow library, `$SKRIDTVIS_SHADOW/p/*.dat`): `stud.dat` declares
# `[ID=studC]` (a plain "closed" stud); `stud2.dat`/`stud2a.dat`/
# `stud17a.dat` (an open stud, with or without base edges) all declare
# `[ID=studO]` on BOTH halves of a hollow stud where they carry one (the
# male outer wall always; `stud2.dat`'s own female inner bore too -- e.g.
# 3700's own side attachment points). `_STUD3_IDS` is `stud3.dat`/
# `stud3a.dat`'s own `id`, the underside single-post pin.
_STUD_PRIM_IDS = {"studc", "studo"}
_STUD3_IDS = {"stud3", "stud3a"}
# `aStud` is the id the open-TUBE primitives
# themselves declare their anti-stud under (`stud4o.dat`, `stud4od.dat`,
# `stud16.dat`: `SNAP_CYL [ID=aStud] [gender=F] [caps=A] [secs=R 6 4]
# [scale=YOnly]`; no part file declares it, parts only SNAP_CLEAR it). an earlier version
# already named "the tube primitives" as stud-system provenance. Without
# this, the `caps=one` fallback would unverify every such tube (1,186 snaps
# in 1,014 parts in a census of the library, 3062b's socket among them), because
# the primitive declares `caps=A`.
_TUBE_PRIM_IDS = {"astud"}


def _coincides_with_any_tube(c, tube_conns):
    """True when `c`'s own axis-aligned span overlaps any of `tube_conns`
    (the "hollow-stud bore" provenance category, reusing
    the `_tube_already_covered` span-overlap test the other way
    around: there, an existing snap says "don't derive here"; here, an
    existing snap that already sits in that same cavity is itself
    tube-primitive provenance)."""
    for t in tube_conns:
        if _tube_already_covered([c], t):
            return True
    return False


def is_stud_system(c, tube_conns=(), stud_places=(), bores=()):
    """ "verified by provenance, never by radius alone."
    an earlier version of this function classified a shape from its own `secs`
    profile alone (family/radius/caps), which reads a Technic pin's own
    multi-section friction-ridge profile (3673, 2780, 4274: `_L 6.25 2 R 6
    16 R 8 4 R 6 16 _L 6.25 2` and similar) as "a stud" the moment ANY of
    its own sections lands near radius 6 -- exactly the "radius alone" bug
    an earlier version names. This version tests actual provenance: which real primitive,
    or which of the engine's own derivations, produced this specific Conn.

    `bores` (0.1.1): the part's own open hollow-stud bores
    (`_stud2a_bores(name, model)`), for the declared-bore reading of
    rules.md 1.7 item 3 (see the 0.1.1 block below); omitted, a declared
    bore reads False.

    `tube_conns`: the part's own tube-derivation candidates
    (`_derive_tube_conns(name, model)`, computed once per part by the
    caller and passed through -- `conn_release.py`'s own `part_release_data`
    does this) -- required to recognise the geometric "hollow-stud bore"
    case below; omitted (`()`), only the id-based and `source="derived"`
    checks apply.

    Provenance, in order:

    1. `source == "derived"`: every snap the engine derives itself -- the
       underside-tube female and the fallback's studs and anti-studs
       (source 4) alike; both derive only on a System-size
       primitive (X/Z scale gate) and the fallback's anti-stud set holds
       only the open-tube primitives. Since 0.1.1 also the open hollow-stud
       bore (`_open_stud2a_bores`), the stud of a two-section composite
       male (`_composite_stud_twins`) and a named composite's anti-stud
       section (`SECTION_TWINS`), each gated where it is derived.
    2. `id` in `_STUD_PRIM_IDS` (`studC`/`studO`, `stud.dat`/`stud2.dat`/
       `stud2a.dat`/`stud17a.dat`'s own declared id): a real stud-family
       primitive produced this Conn, whichever half of the pair it is (the
       male outer wall, radius 6, or `stud2.dat`'s own female inner bore,
       radius 4 -- both genders share one `id` by the shadow library's own
       convention, since SNAP_CLEAR groups a primitive's own related snaps
       by id).
    3. `id` in `_STUD3_IDS` (`stud3.dat`/`stud3a.dat`): the underside
       single-post pin primitive, radius 4 male.
    4. Geometric coincidence with a real open-tube primitive instance
       (`_coincides_with_any_tube`, `tube_conns`), for a FEMALE whose
       profile is `R 6`, optionally followed by `R 4` (`_is_tube_profile`,
       control 2), not centred (never a Technic hole):
       covers a part's own hand-declared hollow-stud
       bore that sits in the same cavity a `stud4*.dat`/`stud18a.dat` tube
       primitive occupies (85861's own bore, `secs=[R 6 5, R 4 7]`,
       `caps=none`). A female with an `A` section, another radius or a
       third section in that cavity (3941's `[R 6 4, A 6 20]` axle bore,
       its `R 16 20`) is not verified by coincidence.
    5. Nothing above matched, and `c.gender == "M"`: never stud-system.
       A Technic pin's own multi-section profile has no stud-family id and
       does not coincide with any tube primitive, so it reads `False`,
       whatever radius one of its own interior sections carries.
    6. Female, none of the above: the shadow library's own per-part antistud
       declaration: exactly one
       section, `R 6`, `S 6` or `S 16` within `_EXACT_TOL` (0.01), with
       `caps=one`, no `slide`, no `group`, not `center`. A Technic hole,
       a grouped socket, a Duplo, Quatro or container socket, or an R 5 /
       R 7 arm socket is never stud-system.

    Anything else (axle `A` at any radius; `clip`/`finger`/`gen`/`sph`
    kinds) reads `verified: false` -- correctly for v0.x:
    only `cyl` studs and anti-studs are verified in this release."""
    if c.kind != "cyl" or not c.secs:
        return False
    if c.gender not in ("M", "F"):
        return False

    # a declared hollow-stud bore carries the
    # verdict of its own measurement (`_read_declared_bores`). Read only on
    # the shape the verdict was given for, its caps and length included (a
    # copy changed into another shape, e.g. centred or relabelled, is
    # decided by the rules below as before).
    if (c.bore is not None and _is_bore_shape(c) and c.caps == c.bore[1]
            and abs(c.secs[0][2] - c.bore[2]) <= _EPS_LEN):
        return c.bore[0] == "ok"
    if (c.bore is not None and c.bore[0] == "refused" and len(c.secs) == 2
            and c.caps == c.bore[1] and abs(sum(sec[2] for sec in c.secs) - c.bore[2]) <= _EPS_LEN):
        return False  # item 3's composite bore, filled (see `_read_declared_bores`)

    if c.source == "derived":
        return True

    # every radius below is exact within `_EXACT_TOL`,
    # never `_RADIUS_TOL` (a census of the library found no primitive-id snap at
    # any other radius, so this changes no flag and states the real rule).
    prim_id = (c.id or "").strip().lower()
    single = len(c.secs) == 1
    variant, radius, _length = c.secs[0]
    fam = _shape_family(variant)
    if prim_id in _STUD_PRIM_IDS and single and fam == "R" and (
            _near(radius, 6.0) or _near(radius, 4.0)):
        return True
    if prim_id in _STUD3_IDS and single and c.gender == "M" and fam == "R" and _near(radius, 4.0):
        return True
    if prim_id in _TUBE_PRIM_IDS and single and c.gender == "F" and fam == "R" and _near(radius, 6.0):
        return True

    # item 3 never reaches a Technic hole. 3709a, 3709c and
    # s/3709as02 declare their vertical Technic holes as `R 6 24`, centred,
    # caps none, passing through a `stud4a` tube; a stud does enter them, but
    # a Technic hole is never verified. A centred female is not a tube's
    # anti-stud. (Not `slide`: dishes, hollow-stud plates and minifig heads
    # declare real anti-stud bores with slide, and they stay verified.)
    if (c.gender == "F" and _is_tube_profile(c.secs) and not c.center
            and tube_conns and _coincides_with_any_tube(c, tube_conns)):
        return True

    # 0.1.1 (rules.md 1.7 item 3, second paragraph): a part's own declared
    # hollow-stud bore. A female of exactly one section, `R 4` (exact), not
    # centred, lying in the bore of one of the part's open `stud2a.dat`
    # studs (`bores`, from `_stud2a_bores`): 87087's side stud `F R 4 20`.
    # A through-bore (`caps=none`) only when it does not run past its stud
    # (89678's `R 4 24` runs on through a Technic pin's core: refused).
    # The same reading as item 3's tube coincidence, and the reason the
    # derivation above does not add a second bore where the part declares one.
    # the through-bore rule, for a Conn that carries no
    # measured verdict: blind (`caps=one`) as declared, or open at the far
    # end but no longer than the open bore it sits in (its stud).
    if (c.gender == "F" and single and fam == "R" and _near(radius, _BORE_R) and not c.center
            and bores):
        for b in bores:
            if _coincides_with_bore(c, [b]) and (
                    c.caps == "one" or _length <= sum(sec[2] for sec in b.secs) + _EXACT_TOL):
                return True

    if c.gender == "M":
        # a hand-declared stud, exactly `R 6 4 caps=one` with no
        # slide, group or centring, sitting on a stud-family primitive
        # placement of the part's own tree (`stud_places`, from
        # `_stud_placements`). A composite profile (6141's `[R 10 3, R 6
        # 4]`) is never verified this way: `verified` is one flag per
        # shape, and the rest of such a profile is not a stud (6141's also
        # carries `slide=true`, whose freedom rules.md leaves unverified).
        return (len(c.secs) == 1 and _shape_family(c.secs[0][0]) == "R"
                and _near(c.secs[0][1], _STUD_PRIM_R) and _near(c.secs[0][2], _STUD_PRIM_LEN)
                and c.caps == "one" and not c.slide and c.group is None and not c.center
                and bool(stud_places) and _coincides_with_stud_placement(c, stud_places))

    return _is_plain_antistud(c)


def _near(x, target):
    return abs(x - target) <= _EXACT_TOL


def _is_tube_profile(secs):
    """the only female profiles tube coincidence may
    verify: `R 6`, optionally followed by `R 4` (85861's hollow-stud bore,
    `[R 6 5, R 4 7]`). Never a profile with an `A` section (3941's and
    6032's axle bores, `[R 6 4, A 6 20]`), never another radius (3941's
    `R 16 20` sits around the same tube), never a third section (6067's
    `[R 6 8, R 4 8, R 6 12]`)."""
    if not secs or len(secs) > 2:
        return False
    v0, r0 = _shape_family(secs[0][0]), secs[0][1]
    if v0 != "R" or not _near(r0, 6.0):
        return False
    if len(secs) == 2:
        v1, r1 = _shape_family(secs[1][0]), secs[1][1]
        return v1 == "R" and _near(r1, 4.0)
    return True


def _is_plain_antistud(c):
    """the female fallback, the shadow library's own
    hand-declared per-part anti-stud. Admits only `caps=one`, `slide`
    false, no `group`, not `center`, a single section that is `R 6`, `S 6`
    or `S 16`, radius exact within `_EXACT_TOL` (never `_RADIUS_TOL`).
    Everything the verification census found behind the old fallback fails
    one of these: Technic holes (slide, centred, caps none), grouped
    sockets (crane arms, gear rack housings, masts), Duplo, Quatro and
    container sockets (S 12 to S 40), and R 5 / R 7 arm and animal
    sockets."""
    if c.kind != "cyl" or c.gender != "F" or len(c.secs) != 1:
        return False
    if c.caps != "one" or c.slide or c.group is not None or c.center:
        return False
    variant, radius, _length = c.secs[0]
    fam = _shape_family(variant)
    if fam == "R":
        return _near(radius, 6.0)
    if fam == "S":
        return _near(radius, 6.0) or _near(radius, _CENTRE_SOCKET_R)
    return False


def _secs_intervals(secs, center):
    """[(variant, radius, lo, hi)], cumulative along the shape's own axis
    (module docstring: "along the shape's local -Y axis", i.e. this Conn's own
    `_axis(R)` direction), lo/hi in LDU offsets from `pos`. Non-centred (the
    default): the sequence starts at `pos` and
    extends forward. Centred (`center=true`, load-bearing for e.g. 2540's
    own bar, `SNAP_CYL [secs=R 4 12] [center=true]`): the whole sequence is
    centred on `pos` instead."""
    total = sum(s[2] for s in secs)
    off = -total / 2.0 if center else 0.0
    out = []
    for (variant, radius, length) in secs:
        out.append((variant, radius, off, off + length))
        off += length
    return out


def _project_intervals(c, ref_pos, ref_axis):
    """`c`'s own secs intervals (see `_secs_intervals`), projected onto
    `ref_axis` as offsets from `ref_pos`: this is what lets two Conns whose own
    `pos` values disagree (the whole point) be compared on one shared line.
    `ref_axis` is assumed already validated parallel-or-antiparallel to `c`'s
    own axis by the caller (`_axes_aligned`); the sign of that alignment is
    resolved here so a shape whose own axis points the "wrong" way along
    `ref_axis` still projects the right way round."""
    axis_c = _axis(c.R)
    dot = axis_c[0] * ref_axis[0] + axis_c[1] * ref_axis[1] + axis_c[2] * ref_axis[2]
    sign = 1.0 if dot >= 0 else -1.0
    s = sum((c.pos[i] - ref_pos[i]) * ref_axis[i] for i in range(3))
    out = []
    for (variant, radius, lo, hi) in _secs_intervals(c.secs, c.center):
        p1, p2 = s + sign * lo, s + sign * hi
        out.append((variant, radius, min(p1, p2), max(p1, p2)))
    return out


def _best_fit_section(fem, male, ref_axis, fit_fn):
    """The (fem_family, male_family, overlap) of whichever `fem`/`male`
    secs-section pair both (a) satisfies `fit_fn(fem_variant, fem_radius,
    male_variant, male_radius)` and (b) has the largest along-axis overlap
    among the pairs that do. `(None, None, None)` if no section pair fits at
    all (a plain family/radius mismatch, regardless of position); the
    returned overlap may still be <= 0 (aligned and radius-compatible, but
    not actually touching -- the "floating above a stud" case).
    Shared by `_cyl_overlap`, `_clip_overlap`, `_snaps_match`'s own roll
    check, and the `freedom()`, which all need to know not
    just the winning overlap but which *shapes* won it -- an earlier version needs BOTH
    families (a female A only ever meets a male A per `_section_fit` itself,
    but a female S meets a male of several families, only one of which,
    male S, is itself "square" and needs the roll check)."""
    fivals = _project_intervals(fem, fem.pos, ref_axis)
    mivals = _project_intervals(male, fem.pos, ref_axis)
    best = None
    best_fam = None
    best_male_fam = None
    for (fv, fr, flo, fhi) in fivals:
        for (mv, mr, mlo, mhi) in mivals:
            if not fit_fn(fv, fr, mv, mr):
                continue
            ov = min(fhi, mhi) - max(flo, mlo)
            # a later pair replaces the winner only when its
            # overlap is greater by more than EPS_LEN; within EPS_LEN the
            # first pair in secs order keeps it. Two equal overlaps (2825's
            # [A 6 10, R 6 10] around an axle) differ by rounding under a
            # turned frame, and a strict `>` let the noise pick the family.
            if best is None or ov > best + _EPS_LEN:
                best = ov
                best_fam = _shape_family(fv)
                best_male_fam = _shape_family(mv)
    return best_fam, best_male_fam, best


def _cyl_overlap(fem, male, ref_axis):
    """For the cyl/cyl pair: the largest along-axis overlap among
    only those secs-section pairs that also *fit* per `_section_fit`. `None`
    if no section pair fits at all."""
    _fam, _male_fam, ov = _best_fit_section(fem, male, ref_axis, _section_fit)
    return ov


def _clip_fit(_fem_variant, fem_radius, _male_variant, male_radius):
    """ the clip radius gate, applied per candidate male
    section (fixing the old bug of gating on the largest section of the
    *whole* male cylinder, which refused every clip for a bar with any wider
    stop or stud end elsewhere on its own profile). A clip has no family rule
    of its own (module docstring: tested against any male cylinder shape),
    only this radius window."""
    return abs(male_radius - fem_radius) <= _CLIP_RADIUS_TOL + _EPS_LEN


def _clip_overlap(clip, male, ref_axis):
    """For the cyl/clip pair: the largest along-axis overlap among
    only those (clip section, male section) pairs whose radii are within the
    clip's own gate -- so a bar with e.g. a stud end can still clip by its own
    R4 shaft section even though its stud end (R6) would fail the gate."""
    _fam, _male_fam, ov = _best_fit_section(clip, male, ref_axis, _clip_fit)
    return ov


# the float allowance two finger teeth may touch by
# (share an axis boundary to floating-point noise) without counting as a real
# overlap/collision.
_FGR_TOUCH = 0.01


def _fgr_intervals(c):
    """[(gender, lo, hi)] for a finger Conn's own `seq`, cumulative along its
    axis exactly like `_secs_intervals` (real hinge data, e.g. 60596's
    door-frame seq `2 132 2` against 60616a's door seq `132`: both are stacked
    along the pivot barrel, the same axis the axis-alignment check already
    uses, not spread sideways across it), alternating gender starting from
    `c.gender` (SNAP_FGR's own `genderOfs`, "the gender of the first finger of
    the shape"). the comb is always laid out
    centred on `pos`, regardless of the Conn's own `center` flag -- the
    spec's own worked SNAP_FGR example carries `[center=true]`, but real
    shadow-library hinge data never states it explicitly even though every
    real hinge pair's own frames are concentric (44301b and 44302 both place
    their own comb at local (30,2,0)): a comb that started at `pos` instead
    would only coincidentally mesh with its real partner (centred, a click hinge
    pair would mesh only with 44302 placed 4 LDU away from where it really sits)."""
    widths = c.seq if c.seq else tuple(s[2] for s in c.secs)
    total = sum(widths)
    off = -total / 2.0
    out = []
    g = c.gender
    for w in widths:
        out.append((g, off, off + w))
        off += w
        g = "F" if g == "M" else "M"
    return out


def _fingers_interleave(a, b):
    """Two finger combs mesh when, wherever their own segments
    overlap along the shared axis by more than the `_FGR_TOUCH` float
    allowance, no pair of segments has the same gender (M-vs-M
    or F-vs-F; two real teeth occupying the
    same space -- a physical collision, and the only thing a comb's own
    internal gender alternation is actually for: LDCad's spec gives no
    cross-comb gender rule at all, and real data has both sides of a genuine
    click-hinge pair declaring the same `genderOfs`), and there is real
    overlap somewhere (so two combs that merely share an axis and position but
    never actually reach each other still don't connect). The touch allowance
    matters because two real interleaving teeth commonly land exactly
    boundary-to-boundary (a male-male "collision" measured
    at 0.0001 to 0.007 LDU is float noise from the composed transform chain,
    not a real overlap)."""
    axis = _axis(a.R)
    ia = _fgr_intervals(a)
    axis_b = _axis(b.R)
    dot = axis[0] * axis_b[0] + axis[1] * axis_b[1] + axis[2] * axis_b[2]
    sign = 1.0 if dot >= 0 else -1.0
    s = sum((b.pos[i] - a.pos[i]) * axis[i] for i in range(3))
    ib = []
    for (g, lo, hi) in _fgr_intervals(b):
        p1, p2 = s + sign * lo, s + sign * hi
        ib.append((g, min(p1, p2), max(p1, p2)))

    # two teeth of the SAME gender,
    # either gender, overlapping by more than `_FGR_TOUCH` refuse the pair
    # (F against F included);
    # the combs meet when the summed OPPOSITE-gender overlap is at least
    # `_OVERLAP_MIN - _EPS_LEN` (before: strictly greater than 1.0).
    total_overlap = 0.0
    for (ga, alo, ahi) in ia:
        for (gb, blo, bhi) in ib:
            ov = min(ahi, bhi) - max(alo, blo)
            if ov <= _FGR_TOUCH + _EPS_LEN:
                continue
            if ga == gb:
                return False
            total_overlap += ov
    return total_overlap >= _OVERLAP_MIN - _EPS_LEN


def _gen_size_ok(a, b):
    """ when either side declares `match="size"`, the two
    gen snaps' own `bounding` sizes must be compatible too, not just group and
    gender -- real shadow-library data (14417 into 92911, a wrong-size ball
    into a much bigger socket) would otherwise connect on group+gender alone.
    Only `sph` bounding shapes carry a comparable single "size" number in this
    module's data (module docstring: `secs` for `gen` is `[(shape, *nums)]`);
    any other/missing bounding shape has nothing to compare, so it is not
    gated (documented gap, matches every real `match=size` case seen, which is
    always a ball joint)."""
    if not (a.match == "size" or b.match == "size"):
        return True
    ra = a.secs[0][1] if a.secs and a.secs[0][0] == "sph" and len(a.secs[0]) > 1 else None
    rb = b.secs[0][1] if b.secs and b.secs[0][0] == "sph" and len(b.secs[0]) > 1 else None
    if ra is None or rb is None:
        return True
    return abs(ra - rb) <= _RADIUS_TOL + _EPS_LEN


def _gen_seat_ok(a, b, tol):
    """two gen points meet within `tol`, or, when one row carries a `seat` naming the other's part, the other
    sits within `tol` of that row's axis line at a signed distance along it inside [lo, hi] (each end widened by
    `tol`). The seat is measured per tyre and rim pair (by a mining tool in `tools/`), never a global
    loosening."""
    s = a if (a.seat and b.owner in a.seat) else (b if (b.seat and a.owner in b.seat) else None)
    if s is None:
        return _dist(a.pos, b.pos) <= tol + _EPS_LEN
    o = b if s is a else a
    axis = _axis(s.R)
    d = (o.pos[0] - s.pos[0], o.pos[1] - s.pos[1], o.pos[2] - s.pos[2])
    along = d[0] * axis[0] + d[1] * axis[1] + d[2] * axis[2]
    _al, across = _along_across(s.pos, o.pos, axis)
    lo, hi = s.seat[o.owner][:2]
    # a wheel mount's placement allowance (rules.md 1.11): a third item is how far off the axis the sets put that
    # rim on that carrier row; read in the group wheelmount only, for that pair only
    lim = max(tol, s.seat[o.owner][2]) if len(s.seat[o.owner]) > 2 and s.group == WHEEL_MOUNT_GROUP else tol
    return across <= lim + _EPS_LEN and lo - tol - _EPS_LEN <= along <= hi + tol + _EPS_LEN


# A tyre seat (rules.md 1.10): a gen pair in this group. The male row sits on the rim's axis with `seat` naming
# each tyre measured there; the female row sits at the tyre's centre on its axis. Both carry
# `bounding` `cyl <radius> <width>`: the rim's seat radius, the tyre's bore radius, read from LDraw geometry.
TYRE_SEAT_GROUP = "tyreseat"
# A wheel mount (rules.md 1.11): a rim, wheel or hub on what carries it (an axle, a pin, a wheel holder's pin), a gen
# pair in this group. The male row sits on the carrier's axis with `seat` naming each rim measured there;
# the female row sits at the rim's centre on its axis. Both carry `bounding` `cyl <radius> <length>` (the
# carrier's radius, the bore's), with a fourth item "A" on a cross-shaped bore or an axle (keyed). A keyed bore
# takes only a keyed carrier and carries the quarter `turns` it may sit at; a round bore takes either and turns freely.
WHEEL_MOUNT_GROUP = "wheelmount"
SEATED_GROUPS = (TYRE_SEAT_GROUP, WHEEL_MOUNT_GROUP)


def _tyre_group(g):
    """a group a tyre sits on a rim by: the tyre seat's, the engine's older `tyre`, LDCad's `rim<d>_<w>`."""
    return g == TYRE_SEAT_GROUP or g == "tyre" or str(g or "").startswith("rim")


def _cyl_radius(c):
    return float(c.secs[0][1]) if c.secs and c.secs[0][0] == "cyl" and len(c.secs[0]) > 1 else None


def _tyre_seat_ok(a, b):
    """the two gates a tyre seat adds to the generic rule (`_gen_seat_ok` gives the point or the seat range): the
    two axes line up, either way round (conn's AXIS_COS; rotation about the axis is free), and the bore radius is
    the seat radius within RADIUS_TOL. A row without a cyl radius does not seat."""
    if not _axes_aligned(a.R, b.R):
        return False
    ra, rb = _cyl_radius(a), _cyl_radius(b)
    if ra is None or rb is None:
        return False
    return abs(ra - rb) <= _RADIUS_TOL + _EPS_LEN


def _cyl_keyed(c):
    return bool(c.secs and c.secs[0][0] == "cyl" and len(c.secs[0]) > 3 and str(c.secs[0][3]).upper() == "A")


def _mount_ok(a, b):
    """the wheel mount's gates beyond the tyre seat's (rules.md 1.11): a keyed (cross) bore takes only a keyed
    carrier (an axle); a round bore takes a round or a keyed one."""
    if not _tyre_seat_ok(a, b):
        return False
    fem = a if a.gender == "F" else b
    male = b if fem is a else a
    return not _cyl_keyed(fem) or _cyl_keyed(male)


def _gen_turn_ok(a, b):
    """when one gen row carries `turns`, the other row's frame, read in that row's frame, must be one of them
    within the axis tolerance (about 8 degrees): a pane sits in its frame only the ways the sets put it."""
    s = a if a.turns else (b if b.turns else None)
    if s is None:
        return True
    o = b if s is a else a
    st = (s.R[0], s.R[3], s.R[6], s.R[1], s.R[4], s.R[7], s.R[2], s.R[5], s.R[8])
    q = ldraw._mul(st, o.R)
    for t in s.turns:
        # cos of the angle of t^T q: (trace - 1) / 2
        tr = sum(t[r * 3 + k] * q[r * 3 + k] for r in range(3) for k in range(3))
        if (tr - 1.0) / 2.0 >= _AXIS_COS - _EPS_COS:
            return True
    return False


def _perp_ref(R, axis):
    """ a unit vector perpendicular to `axis`, giving each
    Conn its own fixed "roll" reference direction (the shared axis alone
    carries no notion of rotation ABOUT itself). Built from `R`'s own local
    X column (the first), projected onto the plane perpendicular to `axis`
    and re-normalised; falls back to the local Z column (the third) if X is
    degenerate (parallel to `axis`, so its own projection would be zero)."""
    for col in ((R[0], R[3], R[6]), (R[2], R[5], R[8])):
        d = col[0] * axis[0] + col[1] * axis[1] + col[2] * axis[2]
        perp = (col[0] - d * axis[0], col[1] - d * axis[1], col[2] - d * axis[2])
        n = math.sqrt(perp[0] * perp[0] + perp[1] * perp[1] + perp[2] * perp[2])
        if n > 1e-6:
            return (perp[0] / n, perp[1] / n, perp[2] / n)
    return None


# the angular tolerance a relative roll may miss an exact
# 90-degree step by, in degrees, the same angular window `_axes_aligned`'s
# own default `cos_tol` (0.99, about 8.11 degrees) allows for axis alignment
# -- "the same angular tolerance as AXIS_COS" (the words).
_ROLL_TOL_DEG = math.degrees(math.acos(_AXIS_COS))


def _roll_step90_ok(fem, male, axis, tol_deg=_ROLL_TOL_DEG):
    """ for an axle in an axle hole (A in A), or a square
    peg in a square socket (S male in S female), the male's own rotation
    about the shared axis, relative to the female's, must land within
    `tol_deg` of a multiple of 90 degrees -- a real Technic axle (a
    cross-section with 4-fold symmetry) or square peg only ever seats at
    quarter turns; nothing round-on-round (R or S female taking an R male)
    needs this at all, which is why this is called only when the WINNING
    section pair's own families need it (see `_snaps_match`), never
    unconditionally. `True` if either side's own roll reference is
    degenerate (an axis-aligned local frame this module cannot read a roll
    from) -- refusing a real match on missing data would be worse than not
    checking at all."""
    ra, rb = _perp_ref(fem.R, axis), _perp_ref(male.R, axis)
    if ra is None or rb is None:
        return True
    cos_t = max(-1.0, min(1.0, ra[0] * rb[0] + ra[1] * rb[1] + ra[2] * rb[2]))
    cross = (ra[1] * rb[2] - ra[2] * rb[1], ra[2] * rb[0] - ra[0] * rb[2], ra[0] * rb[1] - ra[1] * rb[0])
    sin_t = cross[0] * axis[0] + cross[1] * axis[1] + cross[2] * axis[2]
    angle = math.degrees(math.atan2(sin_t, cos_t)) % 90.0
    off = min(angle, 90.0 - angle)
    # compared as a cosine, like the axis check, with the same
    # `_EPS_COS`: within `tol_deg` of a 90-degree step exactly when
    # cos(off) >= cos(tol_deg) - EPS.
    return math.cos(math.radians(off)) >= math.cos(math.radians(tol_deg)) - _EPS_COS


# Technic pins, pin holes, axles and axle holes verified per row (rules.md 1.12): the `cyl` shapes, named per part,
# whose every measured placement joins by the rule or is explained, and whose sections the part's LDraw geometry
# draws at their radius. The list and its evidence are in this file, when the data carries one.
PIN_AXLE_VERIFIED_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "pin-axle-verified.json")
_PAV = {}


def _pav_key(part, c):
    canon = ldraw.canonical(part).lower() if part else ""
    canon = canon[:-4] if canon.endswith(".dat") else canon
    secs = tuple((str(s[0]), round(float(s[1]), 3), round(float(s[2]), 3)) for s in (c.secs or ()))
    return (canon, c.gender, secs, bool(c.center), bool(c.slide), str(c.caps), c.group)


def pin_axle_rows(path=None):
    """{key: row} of the verified pin and axle shapes (rules.md 1.12), read once from `PIN_AXLE_VERIFIED_FILE`."""
    path = path or PIN_AXLE_VERIFIED_FILE
    if path not in _PAV:
        rows = {}
        if os.path.isfile(path):
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
            for r in data.get("rows", []):
                key = (r["part"], r["gender"], tuple((str(s[0]), round(float(s[1]), 3), round(float(s[2]), 3))
                                                    for s in r["secs"]),
                       bool(r["center"]), bool(r["slide"]), str(r["caps"]), r.get("group"))
                rows[key] = r
        _PAV[path] = rows
    return _PAV[path]


def pin_axle_verified(part, c):
    """True when `c`, a `cyl` row of `part`, is a verified pin, pin hole, axle or axle hole (rules.md 1.12)."""
    if c.kind != "cyl" or not c.secs:
        return False
    return _pav_key(part, c) in pin_axle_rows()


# rules.md 1.12: how far (LDU) a wider male section may lie inside a narrower female one before the stop refuses
# the pair: the same placement slack as ACROSS_TOL (model files put fully seated pins up to 0.2 LDU past their
# collar, from the precision of the files)
_STOP_TOL = 0.5


def stop_applies(c):
    """True for a `cyl` row the release ships `verified` with the word pin or axle (rules.md 1.12, the stop): a row
    of the verified pin and axle list, or a derived fallback stud longer than a stud (radius 6, one round section
    over 5 LDU long: the scaled studs of s\\2557s01 and s\\6051s01, which the card calls pin, rules.md 1.7)."""
    if c.kind != "cyl" or not c.secs:
        return False
    if (c.source == "derived" and c.gender == "M" and len(c.secs) == 1 and _shape_family(c.secs[0][0]) == "R"
            and abs(float(c.secs[0][1]) - 6.0) <= 0.6 and float(c.secs[0][2]) > 5.0):
        return True
    return pin_axle_verified(c.owner, c)


def _past_stop(fem, male, axis):
    """How far (LDU) a male section lies inside a female section narrower than itself by more than RADIUS_TOL, the
    largest such overlap along the axis (rules.md 1.12, the stop): a pin's collar or an axle's stop pushed into the
    core of the hole. 0 when none does."""
    fi = _project_intervals(fem, fem.pos, axis)
    mi = _project_intervals(male, fem.pos, axis)
    worst = 0.0
    for (_fv, fr, flo, fhi) in fi:
        for (_mv, mr, mlo, mhi) in mi:
            if mr > fr + _RADIUS_TOL + _EPS_LEN:
                worst = max(worst, min(fhi, mhi) - max(flo, mlo))
    return worst


def _snaps_match(a, b, tol):
    """See module docstring, "Matching"."""
    if a.kind == "cyl" and b.kind == "cyl":
        if a.gender is None or b.gender is None or a.gender == b.gender:
            return False
        # `group` honoured for cyl exactly as for gen and
        # finger (two absent groups are equal; LDCad restricts matching to
        # one group).
        if a.group != b.group:
            return False
        if not _axes_aligned(a.R, b.R):
            return False
        fem, male = (a, b) if a.gender == "F" else (b, a)
        axis = _axis(fem.R)
        fam, male_fam, ov = _best_fit_section(fem, male, axis, _section_fit)
        # one fixed minimum, slide or not (slide is
        # residual freedom once connected, never a gap allowance).
        if ov is None or ov < _OVERLAP_MIN - _EPS_LEN:
            return False
        # A-in-A (always, per `_section_fit`'s own family
        # rule: a female A only ever fits a male A) or S-in-S (only when the
        # male side is ALSO square, not an ordinary round stud in an S
        # antistud, which stays free -- `freedom()`'s own "S is physically
        # round" reading is unchanged) needs its own rotation about the
        # shared axis checked too, not just overlap and across-axis offset.
        if fam == "A" or (fam == "S" and male_fam == "S"):
            if not _roll_step90_ok(fem, male, axis):
                return False
        _, across = _along_across(a.pos, b.pos, axis)
        if across > tol + _EPS_LEN:
            return False
        # two rows shipped verified with the word pin or axle (rules.md 1.12): a male section wider than the female
        # section it lies in (a pin's collar, an axle's stop) stops it; it may not lie inside by more than STOP_TOL
        if _past_stop(fem, male, axis) > _STOP_TOL + _EPS_LEN and stop_applies(fem) and stop_applies(male):
            return False
        return True

    if {a.kind, b.kind} == {"cyl", "clip"}:
        cyl, clip = (a, b) if a.kind == "cyl" else (b, a)
        if cyl.gender != "M":
            return False
        if cyl.group != clip.group:
            return False
        if not _axes_aligned(cyl.R, clip.R):
            return False
        axis = _axis(clip.R)
        # the radius gate is now applied per candidate male
        # section inside `_clip_overlap`/`_clip_fit`, not to the largest
        # section of the whole male cylinder.
        ov = _clip_overlap(clip, cyl, axis)
        if ov is None or ov < _OVERLAP_MIN - _EPS_LEN:
            return False
        _, across = _along_across(cyl.pos, clip.pos, axis)
        return across <= tol + _EPS_LEN

    if a.kind == "finger" and b.kind == "finger":
        if a.group != b.group:
            return False
        if not _axes_aligned(a.R, b.R):
            return False
        _, across = _along_across(a.pos, b.pos, _axis(a.R))
        if across > tol + _EPS_LEN:
            return False
        return _fingers_interleave(a, b)

    if a.kind == "gen" and b.kind == "gen":
        if a.group != b.group:
            return False
        if a.gender is None or b.gender is None or a.gender == b.gender:
            return False
        # the same fixed across-axis tolerance as
        # every other kind, not a loosened multiple of it. a row with a
        # `seat` widens only the along-axis reach, to the sets' own spread.
        if not _gen_seat_ok(a, b, tol):
            return False
        if not _gen_turn_ok(a, b):
            return False
        # a tyre seat: the axes line up and the bore meets the seat radius; any tyre row: the axes line up
        # (rules.md 1.10)
        if a.group == TYRE_SEAT_GROUP and not _tyre_seat_ok(a, b):
            return False
        # a wheel mount: the same two gates, and a keyed bore only on a keyed carrier (rules.md 1.11)
        if a.group == WHEEL_MOUNT_GROUP and not _mount_ok(a, b):
            return False
        if _tyre_group(a.group) and not _axes_aligned(a.R, b.R):
            return False
        return _gen_size_ok(a, b)

    if a.kind == "sph" and b.kind == "sph":
        if a.gender is None or b.gender is None or a.gender == b.gender:
            return False
        # "centre tolerance 0.5 LDU for gen and sph
        # alike" -- the fixed `tol`, not a radius-scaled formula.
        return _dist(a.pos, b.pos) <= tol + _EPS_LEN

    return False


def freedom(conn_i, conn_j):
    """ the residual freedom two already-matched Conns leave
    a part pair, `{"rotate": "free"|"step90"|"locked", "slide": None|(lo, hi)}`.

    `rotate` comes from BOTH families of whichever secs section pair
    actually won the match (cyl-cyl via `_section_fit`, cyl-clip via
    `_clip_fit`, both through `_best_fit_section`), the same selection the
    meet itself uses (`_snaps_match`'s own the roll check), never a second
    copy of that loop: `"step90"` exactly when the roll check applies to
    this pair -- female `A` (which per `_section_fit`
    only ever meets a male `A`), or female `S` meeting a male `S` (a real
    square peg, not an ordinary round stud); `"free"` otherwise (female `R`
    with anything, since a round hole never constrains roll; female `S`
    meeting a male `R` or `A`, an ordinary stud or axle end spinning freely
    in a plate's own shallow socket). A female `S` is not "free" whatever the
    male: an S male in an S female meets only at 90-degree steps, so it
    cannot rotate freely. Finger, gen and sph pairs are not
    modelled here (module docstring, Limitations) and read `"locked"`/
    `None`, the conservative default.

    `slide` is `None` unless either Conn sets `slide=True`, in which case it
    is the actual along-axis reach (LDU, signed, symmetric) the pair can still
    move before dropping below the minimum insertion -- "as the data
    gives it", not a fixed number: `ov - _OVERLAP_MIN` where `ov` is the
    winning section pair's own current overlap."""
    if conn_i.kind == "cyl" and conn_j.kind == "cyl":
        if conn_i.gender is None or conn_j.gender is None or conn_i.gender == conn_j.gender:
            return {"rotate": "locked", "slide": None}
        fem, male = (conn_i, conn_j) if conn_i.gender == "F" else (conn_j, conn_i)
        axis = _axis(fem.R)
        fam, male_fam, ov = _best_fit_section(fem, male, axis, _section_fit)
        # step90 exactly when the roll check itself
        # applies to this pair -- female A (only ever meets a male A) or
        # female S meeting a male S (a real square peg, not an ordinary
        # round stud). Female R with anything, or female S meeting a male
        # R or A, stays free: a round hole never constrains roll, and an
        # ordinary stud or axle end spins freely in a plate's own shallow S
        # socket. Control: 3005 on 3005 (a round stud, family R, into an S
        # antistud) is free, not step90; a synthetic S-male in an S-female
        # is step90 (no real part in this library has an S-family male).
        rotate = "step90" if (fam == "A" or (fam == "S" and male_fam == "S")) else "free"
        slide = None
        if (conn_i.slide or conn_j.slide) and ov is not None:
            reach = max(0.0, ov - _OVERLAP_MIN)
            slide = (-reach, reach)
        return {"rotate": rotate, "slide": slide}

    if {conn_i.kind, conn_j.kind} == {"cyl", "clip"}:
        cyl, clip = (conn_i, conn_j) if conn_i.kind == "cyl" else (conn_j, conn_i)
        axis = _axis(clip.R)
        _fam, _male_fam, ov = _best_fit_section(clip, cyl, axis, _clip_fit)
        slide = None
        if (conn_i.slide or conn_j.slide) and ov is not None:
            reach = max(0.0, ov - _OVERLAP_MIN)
            slide = (-reach, reach)
        return {"rotate": "free", "slide": slide}  # a clip's own section is always round

    return {"rotate": "locked", "slide": None}


_ROTATE_RANK = {"free": 0, "step90": 1, "locked": 2}


def _most_constrained(answers):
    """the most constrained of several single-edge freedom
    answers over one axis line: `rotate` by `_ROTATE_RANK`; `slide` is
    `None` when the answer is locked or any edge's slide is `None`,
    otherwise the intersection of the ranges."""
    rotate = max((a["rotate"] for a in answers), key=lambda r: _ROTATE_RANK[r])
    if rotate == "locked" or any(a["slide"] is None for a in answers):
        return {"rotate": rotate, "slide": None}
    lo = max(a["slide"][0] for a in answers)
    hi = min(a["slide"][1] for a in answers)
    return {"rotate": rotate, "slide": (lo, hi)}


@dataclass
class Graph:
    nodes: list
    edges: list  # [(i, j, kind, conn_i, conn_j)], i < j

    def part_edges(self):
        """ one entry per (i, j) PART pair, collapsing the
        possibly several snap-pair edges the dedupe still allows a single
        part pair to hold (e.g. 2780's two half-pin snaps plus its whole-pin
        snap in one Technic hole can give up to 3 edges for one pair of
        parts). `[((i, j), [(kind, conn_i, conn_j), ...]), ...]`, sorted by
        (i, j), for consumers that want contacts rather than individual snap
        matches."""
        seen = {}
        for (i, j, k, ci, cj) in self.edges:
            seen.setdefault((i, j), []).append((k, ci, cj))
        return sorted(seen.items())

    def freedom(self, i, j):
        """ the residual freedom the (i, j) part pair has,
        or `None` if they share no edge. A single edge reads straight off
        `freedom(conn_i, conn_j)`. Two or more: "locked when two or more edges
        of that pair lie on different axes or on parallel axes more than 0.5
        LDU apart" -- checked pairwise against the first edge's own axis and
        position (the first edge's lower-part snap, male or female).

        when every edge lies on that one axis line, the pair's
        answer is the MOST CONSTRAINED of the single-edge answers, not the
        first edge's: `rotate` ranks locked over step90 over free; `slide`
        is `None` if any edge's is `None`, otherwise the intersection of the
        ranges, so the answer never depends on edge order."""
        edges_ij = [(k, ci, cj) for (a, b, k, ci, cj) in self.edges if {a, b} == {i, j}]
        if not edges_ij:
            return None
        if len(edges_ij) == 1:
            _k, ci, cj = edges_ij[0]
            return freedom(ci, cj)
        _k0, ci0, cj0 = edges_ij[0]
        ref_axis, ref_pos = _axis(ci0.R), ci0.pos
        for (_k, ci, _cj) in edges_ij[1:]:
            ax = _axis(ci.R)
            dot = sum(ax[n] * ref_axis[n] for n in range(3))
            if abs(dot) < _AXIS_COS - _EPS_COS:
                return {"rotate": "locked", "slide": None}
            d = [ci.pos[n] - ref_pos[n] for n in range(3)]
            along = sum(d[n] * ref_axis[n] for n in range(3))
            perp = math.sqrt(sum((d[n] - along * ref_axis[n]) ** 2 for n in range(3)))
            if perp > 0.5 + _EPS_LEN:
                return {"rotate": "locked", "slide": None}
        return _most_constrained([freedom(ci, cj) for (_k, ci, cj) in edges_ij])

    def components(self):
        parent = {idx: idx for idx in self.nodes}

        def find(x):
            while parent[x] != x:
                parent[x] = parent[parent[x]]
                x = parent[x]
            return x

        def union(a, b):
            ra, rb = find(a), find(b)
            if ra != rb:
                parent[ra] = rb

        for (i, j, _k, _ci, _cj) in self.edges:
            union(i, j)
        groups = {}
        for idx in self.nodes:
            groups.setdefault(find(idx), []).append(idx)
        return sorted((sorted(g) for g in groups.values()), key=len, reverse=True)

    def isolated(self):
        deg = {idx: 0 for idx in self.nodes}
        for (i, j, _k, _ci, _cj) in self.edges:
            deg[i] += 1
            deg[j] += 1
        return sorted(idx for idx in self.nodes if deg.get(idx, 0) == 0)


def _bbox_cells(c, tol):
    """ the range of spatial-hash cells `c`'s own SHAPE
    occupies, not just the single cell around its origin -- a 60 or 80 LDU bar
    or axle's matching region can sit far from its own `pos`, and the old
    single-cell-plus-small-radius registration never found it. `secs`-less
    kinds (finger/gen/sph) fall back to a single point (their own matching
    reach is already loose-tolerance/distance-based, not shape-length-based)."""
    # Only cyl/clip secs follow the (variant, radius, length) convention
    # `_secs_intervals` assumes; finger/gen/sph's own matching is already
    # position/distance-based (not shape-length-based), so they bucket as a
    # single point.
    if c.kind in ("cyl", "clip") and c.secs:
        axis = _axis(c.R)
        ivals = _secs_intervals(c.secs, c.center)
        lo = min(iv[2] for iv in ivals)
        hi = max(iv[3] for iv in ivals)
    elif c.kind == "gen" and c.seat:   # a seated gen reaches along its axis
        axis = _axis(c.R)
        lo = min(r[0] for r in c.seat.values())
        hi = max(r[1] for r in c.seat.values())
    else:
        axis = (0.0, 0.0, 0.0)
        lo = hi = 0.0
    p0 = (c.pos[0] + lo * axis[0], c.pos[1] + lo * axis[1], c.pos[2] + lo * axis[2])
    p1 = (c.pos[0] + hi * axis[0], c.pos[1] + hi * axis[1], c.pos[2] + hi * axis[2])
    pad = tol
    xs, ys, zs = (p0[0], p1[0]), (p0[1], p1[1]), (p0[2], p1[2])
    cx0, cx1 = math.floor((min(xs) - pad) / _CELL), math.ceil((max(xs) + pad) / _CELL)
    cy0, cy1 = math.floor((min(ys) - pad) / _CELL), math.ceil((max(ys) + pad) / _CELL)
    cz0, cz1 = math.floor((min(zs) - pad) / _CELL), math.ceil((max(zs) + pad) / _CELL)
    return int(cx0), int(cx1), int(cy0), int(cy1), int(cz0), int(cz1)


# the across-axis tolerance (LDU) two female snaps' own
# axis lines may sit apart and still be considered for the "same contact"
# clustering below (the "a 4L bar through two clips 60 LDU apart
# connects to both" control stays two edges because their own SPANS, not
# just their axis lines, never overlap -- see the docstring below).
_COAXIAL_DEDUPE_TOL = 2.0


def _one_contact_one_edge(edges, order=None):
    """ "when one male snap meets several coaxial female
    snaps of the same other part, only the one with the greatest overlap
    forms the edge." Real cause: near-duplicate female snaps an earlier version's
    own 0.01 LDU exact-duplicate collapse does not catch, because they
    differ in secs length or axis direction (3062b's own R6 20 socket plus
    an inherited stud4od R6 20 at the same spot, approached from opposite
    ends -- 20 LDU apart in `pos`, same as the tube/antistud duplicate
    problem, so raw point distance cannot be the test either; 37352's R6 6
    and R6 7; 61678's S6 4 and S6 8) -- a stud seated there independently
    matches every one of them, each becoming its own edge (191 such doubled
    contacts across the checked models).

    Groups edges by (part i, part j, the male Conn's own identity) --
    `id()`, since within one `graph()` call every world Conn is a distinct
    object even where two parts carry geometrically identical shapes --
    then, within a group, clusters by axis-aligned SPAN overlap between the
    female Conns themselves (`_project_intervals`, the same machinery
    `_best_fit_section` and the `_tube_already_covered` use), never
    raw point distance: two female snaps whose own secs intervals, projected
    onto a shared axis, actually overlap are the same physical cavity,
    whatever their own `pos` says; two clips 60 LDU apart on one bar's own
    axis line do not (each clip's own interval is a few LDU wide around its
    own `pos`), so the long-bar control stays two edges. Any cluster with
    more than one edge keeps only the one with the greatest along-axis
    overlap against the male (recomputed the same way `_snaps_match` itself
    computed it).

    by construction rather than by iteration order: `order`
    maps `id(Conn)` to the Conn's global index in `graph()`'s own
    `all_conns` (parts in model order, each part's snaps in snap-id order),
    so sorting by it is sorting by snap id within one part. Each group's
    females are clustered in that order, each cluster against its
    lowest-id member; within a cluster the greatest overlap wins and a tie
    within `_EPS_LEN` goes to the lower snap id."""
    if order is None:
        order = {}
    by_male = {}
    for idx, (i, j, k, ci, cj) in enumerate(edges):
        if k == "cyl":
            male, fem = (ci, cj) if ci.gender == "M" else (cj, ci)
        elif k == "clip":
            male, fem = (ci, cj) if ci.kind == "cyl" else (cj, ci)
        else:
            continue
        by_male.setdefault((i, j, id(male)), []).append((idx, fem, male, k))

    drop = set()
    for group in by_male.values():
        if len(group) < 2:
            continue
        group = sorted(group, key=lambda it: (order.get(id(it[1]), 0), it[0]))
        clusters = []  # [(rep_fem, [(idx, fem, male, k), ...])]
        for item in group:
            _idx, fem, _male, _k = item
            axis = _axis(fem.R)
            placed = False
            for rep_fem, members in clusters:
                rep_axis = _axis(rep_fem.R)
                dot = abs(sum(rep_axis[n] * axis[n] for n in range(3)))
                if dot < _AXIS_COS - _EPS_COS:
                    continue
                _along, across = _along_across(rep_fem.pos, fem.pos, rep_axis)
                if across > _COAXIAL_DEDUPE_TOL + _EPS_LEN:
                    continue
                rep_ivals = _project_intervals(rep_fem, rep_fem.pos, rep_axis)
                fem_ivals = _project_intervals(fem, rep_fem.pos, rep_axis)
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
            best_idx, best_ov = None, None
            for idx, fem, male, k in members:
                axis = _axis(fem.R)
                ov = _cyl_overlap(fem, male, axis) if k == "cyl" else _clip_overlap(fem, male, axis)
                if ov is None:
                    ov = float("-inf")
                if best_ov is None or ov > best_ov + _EPS_LEN:
                    best_ov, best_idx = ov, idx
            for idx, _fem, _male, _k in members:
                if idx != best_idx:
                    drop.add(idx)

    if not drop:
        return edges
    return [e for idx, e in enumerate(edges) if idx not in drop]


def graph(model, parts=None, tol=0.5):
    """Graph over `parts` (default model.flat()), matching every pair of world
    Conns from different parts via a spatial hash (module docstring, "The graph")."""
    if parts is None:
        parts = model.flat()
    n = len(parts)
    all_conns = []  # (part_idx, Conn)
    for i, p in enumerate(parts):
        for c in world(p, model=model):
            all_conns.append((i, c))

    ranges = [None] * len(all_conns)
    buckets = {}
    for k, (_i, c) in enumerate(all_conns):
        cx0, cx1, cy0, cy1, cz0, cz1 = _bbox_cells(c, tol)
        ranges[k] = (cx0, cx1, cy0, cy1, cz0, cz1)
        for cx in range(cx0, cx1 + 1):
            for cy in range(cy0, cy1 + 1):
                for cz in range(cz0, cz1 + 1):
                    buckets.setdefault((cx, cy, cz), []).append(k)

    edges = []
    for k, (i, c) in enumerate(all_conns):
        cx0, cx1, cy0, cy1, cz0, cz1 = ranges[k]
        cands = set()
        for cx in range(cx0, cx1 + 1):
            for cy in range(cy0, cy1 + 1):
                for cz in range(cz0, cz1 + 1):
                    cands.update(buckets.get((cx, cy, cz), ()))
        for k2 in sorted(cands):  # snap-id order, never set order
            if k2 <= k:
                continue
            i2, c2 = all_conns[k2]
            if i2 == i:
                continue
            if _snaps_match(c, c2, tol):
                lo, hi = (i, i2) if i < i2 else (i2, i)
                lc, hc = (c, c2) if i < i2 else (c2, c)
                edges.append((lo, hi, lc.kind, lc, hc))

    order = {id(c): k for k, (_i, c) in enumerate(all_conns)}
    edges = _one_contact_one_edge(edges, order)
    edges += _four_stud_edges(all_conns, edges)
    return Graph(list(range(n)), edges)


# a stud-sized part between four studs. Real sets put a 1 x 1 round plate (6141) in the middle of a 2 x 2 round
# plate (4032a, 9 sets) or round brick (3941, 7 sets), half a stud off the grid both ways: its round bottom is gripped
# by the four studs around it, a friction hold that no single connector pair describes. The rule, once, here: a
# stud-sized antistud (radius 6) that meets no connector, whose mouth sits at the base of four parallel studs of ONE
# other part, the four at the corners of a 20 LDU square centred on it, is joined to that part by an edge of kind
# "four". Whether the guest really fits there is the solid test's to judge (a square 1 x 1 plate's walls run into the
# studs and the checker says COLLISION); conn only says the four studs are there.
FOUR_DIAG = 10.0 * math.sqrt(2.0)
FOUR_TOL = 0.75


def _stud_like(c):
    if c.kind != "cyl" or not c.secs:
        return False
    rs = [s for s in c.secs if len(s) > 2 and str(s[0]) == "R"]
    return bool(rs) and all(abs(float(s[1]) - 6.0) <= 0.6 for s in rs) and sum(s[2] for s in rs) <= 5.0 + 1e-6


def _antistud_like(c):
    if c.kind != "cyl" or c.gender != "F" or not c.secs:
        return False
    s0 = c.secs[0]
    return len(s0) > 2 and str(s0[0]) in ("R", "S") and abs(float(s0[1]) - 6.0) <= 0.6


def four_stud_centres(conns):
    """[(point, R of one corner stud)] the centres of every 20 LDU square of four parallel stud-like male connectors
    (`conns` in one frame). Used for a part's `between` places (the card) and by the graph rule above."""
    studs = [c for c in conns if c.gender == "M" and _stud_like(c)]
    out = []
    seen = set()
    for i, a in enumerate(studs):
        ax = _axis(a.R)
        for b in studs[i + 1:]:
            if not _axes_aligned(a.R, b.R) or sum(ax[k] * _axis(b.R)[k] for k in range(3)) < 0:
                continue
            al, ac = _along_across(a.pos, b.pos, ax)
            if al > FOUR_TOL or abs(ac - 2.0 * FOUR_DIAG) > FOUR_TOL:
                continue          # a and b must be diagonal corners: 28.28 LDU apart
            mid = tuple((a.pos[k] + b.pos[k]) / 2.0 for k in range(3))
            key = tuple(round(x * 2) for x in mid)
            if key in seen:
                continue
            others = [c for c in studs if c is not a and c is not b and _axes_aligned(a.R, c.R)
                      and _dist(c.pos, mid) <= FOUR_DIAG + FOUR_TOL and abs(_dist(c.pos, mid) - FOUR_DIAG) <= FOUR_TOL
                      and _along_across(mid, c.pos, ax)[0] <= FOUR_TOL]
            if len(others) >= 2:
                seen.add(key)
                out.append((mid, a.R))
    return out


def _four_stud_edges(all_conns, edges):
    used = set()
    joined = set()
    for (i, j, _k, ci, cj) in edges:
        used.add(id(ci))
        used.add(id(cj))
        joined.add((i, j))
    fem = [(i, c) for (i, c) in all_conns if id(c) not in used and _antistud_like(c)]
    if not fem:
        return []
    cell = 10.0
    studs = {}
    for (i, c) in all_conns:
        if c.gender == "M" and _stud_like(c):
            key = tuple(int(math.floor(c.pos[k] / cell)) for k in range(3))
            studs.setdefault(key, []).append((i, c))
    out = []
    for (gi, f) in fem:
        ax = _axis(f.R)
        key = tuple(int(math.floor(f.pos[k] / cell)) for k in range(3))
        by_part = {}
        for dx in (-2, -1, 0, 1, 2):
            for dy in (-2, -1, 0, 1, 2):
                for dz in (-2, -1, 0, 1, 2):
                    for (hi, s) in studs.get((key[0] + dx, key[1] + dy, key[2] + dz), ()):
                        if hi == gi or not _axes_aligned(f.R, s.R):
                            continue
                        sa = _axis(s.R)
                        if sum(ax[k] * sa[k] for k in range(3)) < 0:
                            continue      # the stud must point into the mouth, as a seated stud does
                        al, ac = _along_across(f.pos, s.pos, ax)
                        if al <= FOUR_TOL and abs(ac - FOUR_DIAG) <= FOUR_TOL:
                            by_part.setdefault(hi, []).append(s)
        for hi, ss in by_part.items():
            if len(ss) < 4:
                continue
            cx = [sum(s.pos[k] for s in ss) / len(ss) for k in range(3)]
            if _dist(cx, f.pos) > FOUR_TOL:
                continue
            lo, hi2 = (gi, hi) if gi < hi else (hi, gi)
            if (lo, hi2) in joined:
                continue          # already joined by ordinary connectors (a brick's tube between the studs below)
            lc, hc = (f, ss[0]) if gi < hi else (ss[0], f)
            out.append((lo, hi2, "four", lc, hc))
    return out


# ---------------------------------------------------------------------------
# CLI: python3 -m skridtvis conn points|graph|calibrate ...
# ---------------------------------------------------------------------------

def _fmt_conn(c):
    axis = _axis(c.R)
    return (f"{c.kind:6} {c.gender or '-':1} pos=({c.pos[0]:.2f},{c.pos[1]:.2f},{c.pos[2]:.2f}) "
            f"axis=({axis[0]:.2f},{axis[1]:.2f},{axis[2]:.2f}) caps={c.caps or '-'} "
            f"grid={'yes' if c.grid is not None else '-'} slide={c.slide} "
            f"id={c.id or '-'} group={c.group or '-'} source={c.source} secs={c.secs}")


def _cli_points(argv):
    ap = argparse.ArgumentParser(prog="skridtvis conn points")
    ap.add_argument("part")
    args = ap.parse_args(argv)
    conns = points(args.part)
    cov = coverage(args.part)
    if not conns and ldraw._find(ldraw.canonical(args.part) + ".dat") is None:
        print(f"skridtvis conn points: {args.part} is not in the LDraw library", file=sys.stderr)
        return 2    # refused input, as every other command (1 is kept for "the model has an error")
    print(f"{args.part}: coverage={cov}, {len(conns)} snap(s)")
    for c in conns:
        print("  " + _fmt_conn(c))
    return 0


def _cli_graph(argv):
    ap = argparse.ArgumentParser(prog="skridtvis conn graph")
    ap.add_argument("model")
    ap.add_argument("--json", dest="json_out", default=None)
    ap.add_argument("--tol", type=float, default=0.5)
    args = ap.parse_args(argv)

    from . import ldr_io
    m = ldr_io.Model(args.model)
    parts = m.flat()
    g = graph(m, parts=parts, tol=args.tol)
    comps = g.components()
    isolated = g.isolated()

    print(f"parts:      {len(parts)}")
    print(f"edges:      {len(g.edges)}")
    print(f"components: {len(comps)}")
    if comps:
        print(f"  largest:  {len(comps[0])} part(s)")
    print(f"isolated:   {len(isolated)}")
    for idx in isolated[:20]:
        print(f"  #{idx} {parts[idx].part}")
    if len(isolated) > 20:
        print(f"  ... and {len(isolated) - 20} more")

    if args.json_out:
        data = {
            "parts": [{"idx": p.idx, "part": p.part, "colour": p.colour, "path": p.path}
                      for p in parts],
            "edges": [[i, j, k, list(ci.pos), list(cj.pos)] for (i, j, k, ci, cj) in g.edges],
            "components": comps,
            "isolated": isolated,
        }
        with open(args.json_out, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
    return 0


def _iter_model_files(root):
    from . import ldr_io
    exts = ldr_io.model_extensions()
    out = []
    for dirpath, _dirs, files in os.walk(root):
        for fn in files:
            if fn.lower().endswith(exts):
                out.append(os.path.join(dirpath, fn))
    return sorted(out)


def calibrate(designs_dir, out_path, extra_designs=None):
    """Runs graph() over every model file under designs_dir (the `calibrate` command).
    Returns the report text (also written to out_path). `extra_designs`, if given, is a
    list of (label, callable) each producing extra markdown appended verbatim at the end
    (used by the calling CLI for one-off design-specific sections)."""
    from . import ldr_io

    files = _iter_model_files(designs_dir)
    per_design = []
    cov_totals = {"override": 0, "shadow": 0, "inherited": 0, "derived": 0, "none": 0}
    edge_total = 0
    isolated_with_snaps = {}   # part name -> count of isolated instances
    isolated_no_snaps = {}
    isolated_total = {}

    for path in files:
        rel = os.path.relpath(path, designs_dir)
        try:
            m = ldr_io.Model(path)
            parts = m.flat()
        except Exception as e:
            per_design.append({"name": rel, "error": str(e)})
            continue
        try:
            g = graph(m, parts=parts)
        except Exception as e:
            per_design.append({"name": rel, "error": f"graph failed: {e}"})
            continue

        n = len(parts)
        with_snap = 0
        n_with_edge = len({i for (i, j, _k, _ci, _cj) in g.edges} | {j for (i, j, _k, _ci, _cj) in g.edges})
        comps = g.components()
        largest_share = (len(comps[0]) / n) if (n and comps) else 0.0
        isolated = set(g.isolated())

        for idx, p in enumerate(parts):
            # coverage is
            # counted THROUGH this design's own file (its embedded parts included),
            # not the model-unaware `coverage(name)`, which mislabels every
            # part a model's own embedded parts resolve as "none".
            c = coverage(p.part, model=m)
            cov_totals[c] = cov_totals.get(c, 0) + 1
            if c != "none":
                with_snap += 1
            if idx in isolated:
                isolated_total[p.part] = isolated_total.get(p.part, 0) + 1
                if c == "none":
                    isolated_no_snaps[p.part] = isolated_no_snaps.get(p.part, 0) + 1
                else:
                    isolated_with_snaps[p.part] = isolated_with_snaps.get(p.part, 0) + 1

        edge_total += len(g.edges)
        per_design.append({
            "name": rel, "parts": n, "with_snap": with_snap, "with_edge": n_with_edge,
            "components": len(comps), "largest_share": largest_share,
        })

    ok_designs = [d for d in per_design if "error" not in d]
    calibrate.failed = len(per_design) - len(ok_designs)   # models that could not be read or graphed
    total_parts = sum(d["parts"] for d in ok_designs)
    total_with_snap = sum(d["with_snap"] for d in ok_designs)
    total_with_edge = sum(d["with_edge"] for d in ok_designs)
    mean_largest_share = (sum(d["largest_share"] for d in ok_designs) / len(ok_designs)
                           if ok_designs else 0.0)

    # both tables below are built from the classification
    # already made per part-INSTANCE, through that instance's own model (the
    # loop above), never from a second, model-unaware `coverage(name)` call on
    # the bare part name -- a name can be "no snaps" in one model file's embedded parts
    # and resolved fine in another, so a name-only classification lies.
    top_isolated = sorted(isolated_total.items(), key=lambda kv: kv[1], reverse=True)[:30]
    top_no_snaps = sorted(isolated_no_snaps.items(), key=lambda kv: kv[1], reverse=True)[:30]

    lines = []
    lines.append("# CONN-CALIBRATION")
    lines.append("")
    lines.append(f"Connection calibration run over `{designs_dir}` ({len(files)} design file(s), "
                 f"{len(ok_designs)} graphed cleanly, {len(files) - len(ok_designs)} failed to load/graph).")
    lines.append("")
    lines.append("## Aggregate")
    lines.append("")
    lines.append(f"- total parts across the designs: {total_parts}")
    lines.append(f"- parts with any snap: {total_with_snap} ({total_with_snap / total_parts * 100:.1f}%)"
                 if total_parts else "- total parts across the designs: 0")
    lines.append(f"  - by source: override={cov_totals.get('override', 0)}, "
                 f"shadow={cov_totals.get('shadow', 0)}, inherited={cov_totals.get('inherited', 0)}, "
                 f"derived={cov_totals.get('derived', 0)}, none={cov_totals.get('none', 0)}")
    lines.append(f"- parts with at least one edge: {total_with_edge} "
                 f"({total_with_edge / total_parts * 100:.1f}%)" if total_parts else "")
    lines.append(f"- total edges: {edge_total}")
    lines.append(f"- mean largest-component share (largest component / parts, averaged per design): "
                 f"{mean_largest_share * 100:.1f}%")
    lines.append("")
    lines.append("## The 30 part names most often isolated")
    lines.append("")
    lines.append("Two different findings, never merged: a part with snaps that met "
                 "nothing is a placement fact or a matcher bug; a part with no snaps at all is a data gap.")
    lines.append("")
    lines.append("| part | times isolated | has snaps (matcher/placement) | no snaps (data gap) |")
    lines.append("|---|---:|---|---|")
    for name, cnt in top_isolated:
        with_cnt = isolated_with_snaps.get(name, 0)
        none_cnt = isolated_no_snaps.get(name, 0)
        lines.append(f"| {name} | {cnt} | {with_cnt if with_cnt else ''} "
                     f"| {none_cnt if none_cnt else ''} |")
    lines.append("")
    lines.append("## The 30 part names most often with no snaps at all (data gaps)")
    lines.append("")
    lines.append("| part | times isolated with no snaps |")
    lines.append("|---|---:|")
    for name, cnt in top_no_snaps:
        lines.append(f"| {name} | {cnt} |")
    lines.append("")
    lines.append("## Per-design")
    lines.append("")
    lines.append("| design | parts | with snap | with edge | components | largest share |")
    lines.append("|---|---:|---:|---:|---:|---:|")
    for d in per_design:
        if "error" in d:
            lines.append(f"| {d['name']} | ERROR: {d['error']} | | | | |")
            continue
        lines.append(f"| {d['name']} | {d['parts']} | {d['with_snap']} | {d['with_edge']} | "
                     f"{d['components']} | {d['largest_share'] * 100:.1f}% |")
    lines.append("")

    if extra_designs:
        for label, fn in extra_designs:
            lines.append(f"## {label}")
            lines.append("")
            lines.extend(fn())
            lines.append("")

    text = "\n".join(lines) + "\n"
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(text)
    return text


def _cli_calibrate(argv):
    ap = argparse.ArgumentParser(prog="skridtvis conn calibrate")
    ap.add_argument("dir")
    ap.add_argument("--out", required=True)
    args = ap.parse_args(argv)
    calibrate(args.dir, args.out)
    print(f"wrote {args.out}")
    if calibrate.failed:
        print(f"{calibrate.failed} model(s) could not be read or graphed; see the report", file=sys.stderr)
        return 1
    return 0


def main(argv):
    argv = list(argv)
    usage = ("usage: skridtvis conn <points|graph|calibrate|release> ...\n"
             "  points PART        the connector rows of one part\n"
             "  graph MODEL        the connector graph of a model\n"
             "  calibrate DIR      the connector graph of every model in a folder, as a report\n"
             "  release OUT        cut a connection release (release --check DIR checks one)")
    if not argv:
        print(usage, file=sys.stderr)
        return 2
    if argv[0] in ("-h", "--help", "help"):
        print(usage)
        return 0
    cmd, rest = argv[0], argv[1:]
    if cmd == "points":
        return _cli_points(rest)
    if cmd == "graph":
        return _cli_graph(rest)
    if cmd == "calibrate":
        return _cli_calibrate(rest)
    print(f"skridtvis conn: unknown subcommand {cmd!r}", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
