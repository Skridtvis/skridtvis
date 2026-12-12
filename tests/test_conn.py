# SPDX-License-Identifier: Apache-2.0
"""Tests for skridtvis/conn.py, the connection layer.

Hand-made models with real part numbers (checked against
the LDraw library):

  - 3001 has 8 male studs on top and 8 female anti-studs underneath, positions exact;
  - a 2x4 brick on a 2x4 brick, offset by one stud: connected, with the right edge count;
  - the same, offset by 10 LDU: not connected;
  - a 1x1 plate on a 1x1 plate turned 90 degrees: connected;
  - a Technic pin in a Technic brick hole: connected;
  - a bar in a clip: connected;
  - a part inside a submodel (the reader's flattening): connected to its neighbour;
  - the SNAP_CLEAR and SNAP_INCL paths each exercised by one part that uses them.
"""
import dataclasses
import gc
import math
import os
import shutil
import dataclasses as _dc
import tempfile
import types
import unittest
import weakref
from unittest import mock

from skridtvis import conn, ldraw, ldr_io
from skridtvis.ldr_io import FlatPart, I3


def setUpModule():
    """Without both libraries every test here would fail on a missing folder: skip them, saying what to set."""
    missing = [v for v in ("SKRIDTVIS_LDRAW", "SKRIDTVIS_SHADOW") if not os.environ.get(v)]
    if missing:
        raise unittest.SkipTest("needs the LDraw and shadow libraries: set " + " and ".join(missing))


def _write_ldr(path, entries, submodels=None):
    """entries: [(colour, R, pos, part), ...] for the main model. submodels, if given,
    is {name: [(colour, R, pos, part), ...]}, each written as its own `0 FILE` block and
    referenced from the main model by a type-1 line the caller includes in `entries`
    (part == the submodel's own name)."""
    def block(es):
        lines = []
        for colour, R, pos, part in es:
            if not (part.lower().endswith(".dat") or part.lower().endswith(".ldr")):
                part = part + ".dat"
            vals = list(pos) + list(R)
            lines.append("1 " + colour + " " + " ".join(f"{v:.6f}" for v in vals) + " " + part)
        return lines

    # with submodels the main model is a `0 FILE` block of its own, as an MPD writes it (placements before the
    # first `0 FILE` belong to no block)
    lines = (["0 FILE " + os.path.basename(path)] if submodels else []) + ["0 Name: test", "0 Author: tests"]
    lines += block(entries)
    if submodels:
        for name, es in submodels.items():
            lines.append("0 FILE " + name)
            lines += block(es)
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")


def _write_wrapper_mpd(path):
    """A model that carries one part of its own: a thin wrapper whose geometry is one reference to 3024."""
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(["0 FILE main.ldr", "0 Name: test", "0 Author: tests",
                           "1 4 0 0 0 1 0 0 0 1 0 0 0 1 mce_wrap.dat",
                           "0 FILE mce_wrap.dat", "0 mce_wrap.dat (thin wrapper of 3024)",
                           "0 !LDRAW_ORG Unofficial_Part",
                           "1 4 0 0 0 1 0 0 0 1 0 0 0 1 3024.dat", ""]))


def _rot_y(deg):
    r = math.radians(deg)
    c, s = math.cos(r), math.sin(r)
    return (c, 0.0, s, 0.0, 1.0, 0.0, -s, 0.0, c)


def _rot_x(deg):
    r = math.radians(deg)
    c, s = math.cos(r), math.sin(r)
    return (1.0, 0.0, 0.0, 0.0, c, -s, 0.0, s, c)


class ConnTestCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="skridtvis_conn_test_")
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)

    def _path(self, name):
        return os.path.join(self.tmp, name)

    def _load(self, entries, submodels=None, name="a.ldr"):
        path = self._path(name)
        _write_ldr(path, entries, submodels)
        m = ldr_io.Model(path)
        parts = m.flat()
        return m, parts


class TestPointsPositionsExact(unittest.TestCase):
    """3001: 8 male top studs, 8 female per-stud anti-studs, positions exact,
    plus 3 derived female snaps in 3001's own underside
    tube (3001 is one of the six named tube parts; its own shadow data has
    nothing there, since stud4.dat's own SNAP_CYL is permanently commented
    out in the shadow library itself)."""

    def setUp(self):
        self.pts = conn.points("3001")

    def test_coverage_is_inherited(self):
        # 3001.dat itself carries no shadow file of its own; every snap comes up
        # through its subfile tree (s\3001s01.dat and, within it, stud.dat).
        self.assertEqual(conn.coverage("3001"), "inherited")

    def test_nineteen_snaps_total(self):
        self.assertEqual(len(self.pts), 19)

    def test_eight_male_top_studs_exact(self):
        studs = [c for c in self.pts if c.gender == "M"]
        self.assertEqual(len(studs), 8)
        for c in studs:
            self.assertEqual(c.kind, "cyl")
        got = {(c.pos[0], c.pos[1], c.pos[2]) for c in studs}
        want = {(x, 0.0, z) for x in (30.0, 10.0, -10.0, -30.0) for z in (10.0, -10.0)}
        self.assertEqual(got, want)

    def test_eight_female_antistuds_exact(self):
        anti = [c for c in self.pts if c.gender == "F" and c.source == "shadow"]
        self.assertEqual(len(anti), 8)
        for c in anti:
            self.assertEqual(c.kind, "cyl")
        got = {(c.pos[0], c.pos[1], c.pos[2]) for c in anti}
        want = {(x, 24.0, z) for x in (30.0, 10.0, -10.0, -30.0) for z in (10.0, -10.0)}
        self.assertEqual(got, want)

    def test_three_derived_tube_antistuds_exact(self):
        # one female snap per stud4.dat instance in 3001's
        # own underside tube, along its own centre line (y=4, z=0), at the
        # three positions between/under its own 8 top studs.
        # the derived length is scaled by the tube
        # primitive's own real Y-scale (3001, a full 24 LDU brick, scales it
        # by 5: the tube spans its own real 20 LDU depth, y=4 to y=24 -- not
        # the primitive's own nominal 4 LDU at the ceiling, the earlier bug).
        tube = [c for c in self.pts if c.gender == "F" and c.source == "derived"]
        self.assertEqual(len(tube), 3)
        for c in tube:
            self.assertEqual(c.kind, "cyl")
            self.assertEqual(c.secs, [("R", 6.0, 20.0)])
        got = {(c.pos[0], c.pos[1], c.pos[2]) for c in tube}
        want = {(x, 4.0, 0.0) for x in (20.0, 0.0, -20.0)}
        self.assertEqual(got, want)


class TestBrickOnBrick(ConnTestCase):
    """A 2x4 brick (3001) on a 2x4 brick, offset by one stud: connected, with the
    right edge count (6, since a 1-stud offset along the 4-length overlaps a 3x2
    patch of the two 4x2 stud grids: 3 * 2 = 6, out of a possible 8)."""

    def test_offset_one_stud_connects_with_six_edges(self):
        # A at the origin; B directly above (LDraw -Y is up, so "above" is a smaller
        # world Y), offset by one stud (20 LDU) in X so B's antistud grid overlaps
        # A's stud grid on 3 of its 4 columns.
        entries = [
            ("4", I3, (0.0, 0.0, 0.0), "3001"),
            ("4", I3, (20.0, -24.0, 0.0), "3001"),
        ]
        _m, parts = self._load(entries)
        g = conn.graph(_m, parts=parts)
        self.assertEqual(len(g.edges), 6)
        for (i, j, kind, _ci, _cj) in g.edges:
            self.assertEqual({i, j}, {0, 1})
            self.assertEqual(kind, "cyl")
        self.assertEqual(len(g.components()), 1)
        self.assertEqual(g.isolated(), [])

    def test_offset_ten_ldu_does_not_connect(self):
        entries = [
            ("4", I3, (0.0, 0.0, 0.0), "3001"),
            ("4", I3, (10.0, -24.0, 0.0), "3001"),
        ]
        _m, parts = self._load(entries)
        g = conn.graph(_m, parts=parts)
        self.assertEqual(g.edges, [])
        self.assertEqual(len(g.components()), 2)
        self.assertEqual(g.isolated(), [0, 1])


class TestPlateOnPlateTurned(ConnTestCase):
    """A 1x1 plate (3024) on a 1x1 plate turned 90 degrees: connected. 3024's own
    top stud is 'R' and its own underside anti-stud is 'S' (the plate/tile shallow
    socket profile); both a stud and a 90-degree turn about the vertical axis leave
    the connection point on-axis, so this also exercises the R/S family merge."""

    def test_connected(self):
        entries = [
            ("4", I3, (0.0, 0.0, 0.0), "3024"),
            ("4", _rot_y(90.0), (0.0, -8.0, 0.0), "3024"),
        ]
        _m, parts = self._load(entries)
        g = conn.graph(_m, parts=parts)
        # 3024's own shadow data doubles up its anti-stud (a real redundancy in the
        # shadow library itself, harmless: both copies sit at the same point), so this
        # checks connectivity rather than an exact edge count.
        self.assertTrue(g.edges)
        for (i, j, kind, _ci, _cj) in g.edges:
            self.assertEqual({i, j}, {0, 1})
            self.assertEqual(kind, "cyl")
        self.assertEqual(len(g.components()), 1)


class TestTechnicPinInHole(ConnTestCase):
    """A Technic pin (3673) in a Technic brick's hole (3700, via SNAP_INCL of
    connhole.dat): connected. Also exercises 3673's own SNAP_CLEAR path (it resets
    an inherited pin-tip primitive's info before redefining its two cylinders)."""

    def test_pin_and_hole_use_clear_and_incl(self):
        self.assertEqual(conn.coverage("3673"), "shadow")
        pin = conn.points("3673")
        self.assertEqual(len(pin), 2)  # SNAP_CLEAR wiped the inherited primitive info first

        self.assertEqual(conn.coverage("3700"), "shadow")
        hole = conn.points("3700")
        incl_kinds = {c.kind for c in hole if c.pos[1] == 10.0}
        self.assertIn("cyl", incl_kinds)  # connhole.dat's own snap, brought in via SNAP_INCL

    def test_connected(self):
        # 3700's peg hole (from SNAP_INCL connhole.dat, ori laying it on its side) sits
        # at local pos=(0,10,0) with its axis along local +Z (confirmed: conn.points
        # gives axis (0,0,1) there). The pin's own axis at its own origin is local +X
        # (its ori=(0 -1 0 1 0 0 0 0 1) gives axis (1,0,0)), so the pin is turned -90
        # degrees about Y to bring its axis onto +Z too, then placed at the hole's
        # world position.
        entries = [
            ("4", I3, (0.0, 0.0, 0.0), "3700"),
            ("4", _rot_y(-90.0), (0.0, 10.0, 0.0), "3673"),
        ]
        _m, parts = self._load(entries)
        g = conn.graph(_m, parts=parts)
        self.assertTrue(any({i, j} == {0, 1} for (i, j, _k, _ci, _cj) in g.edges))
        self.assertEqual(len(g.components()), 1)


class TestBarInClip(ConnTestCase):
    """A bar (4628, Tool Jack Handle) in a clip (4085c, Plate 1x1 w/ Clip Vertical,
    itself defined entirely via SNAP_INCL of 4085a.dat): connected."""

    def test_clip_uses_incl(self):
        self.assertEqual(conn.coverage("4085c"), "shadow")
        clip_conns = [c for c in conn.points("4085c") if c.kind == "clip"]
        # 4085c.dat's shadow file is a bare SNAP_INCL of 4085a.dat with no pos/ori
        # override, so its one clip meta from 4085a.dat comes through unmodified;
        # 4085a.dat's own inheritance chain duplicates it once more (same harmless
        # redundancy as 3024's anti-stud, above), so this checks presence/identity
        # rather than an exact count.
        self.assertTrue(clip_conns)
        for c in clip_conns:
            self.assertEqual(c.pos, (0.0, 4.0, -20.0))

    def test_connected(self):
        # 4085c's clip sits at local pos=(0,4,-20) (axis along Y). 4628's own male bar
        # sits at local pos=(0,-16.5,0), axis along Y too, so with no rotation on
        # either part their world centres coincide when 4628 is placed at
        # (0, 4-(-16.5), -20) = (0, 20.5, -20).
        entries = [
            ("4", I3, (0.0, 0.0, 0.0), "4085c"),
            ("4", I3, (0.0, 20.5, -20.0), "4628"),
        ]
        _m, parts = self._load(entries)
        g = conn.graph(_m, parts=parts)
        kinds = {(i, j): k for (i, j, k, _ci, _cj) in g.edges}
        self.assertIn((0, 1), kinds)
        self.assertEqual(kinds[(0, 1)], "clip")
        self.assertEqual(len(g.components()), 1)


class TestSubmodel(ConnTestCase):
    """A part inside a submodel (the reader's flattening): connected to its
    neighbour. Two 3001s, one in the main file and one inside a referenced submodel,
    stacked and aligned exactly like TestBrickOnBrick's own zero-offset case."""

    def test_part_in_submodel_connects(self):
        entries = [
            ("4", I3, (0.0, 0.0, 0.0), "3001"),
            ("4", I3, (0.0, -24.0, 0.0), "sub.ldr"),
        ]
        submodels = {"sub.ldr": [("4", I3, (0.0, 0.0, 0.0), "3001")]}
        _m, parts = self._load(entries, submodels=submodels)
        self.assertEqual(len(parts), 2)
        self.assertEqual(parts[1].path, "sub.ldr")
        g = conn.graph(_m, parts=parts)
        self.assertEqual(len(g.edges), 8)  # exact stack, no offset: all 8 studs meet
        self.assertEqual(len(g.components()), 1)


class TestGridParsing(unittest.TestCase):
    """The grid grammar generalisation (module docstring, "grid, generalised")."""

    def test_documented_2axis_centered(self):
        cells = conn._parse_grid("C 4 C 2 20 20")
        self.assertEqual(len(cells), 8)
        xs = sorted({round(c[0], 2) for c in cells})
        zs = sorted({round(c[2], 2) for c in cells})
        self.assertEqual(xs, [-30.0, -10.0, 10.0, 30.0])
        self.assertEqual(zs, [-10.0, 10.0])
        self.assertTrue(all(c[1] == 0.0 for c in cells))

    def test_undocumented_3axis_no_c(self):
        # Real shadow-library data (2583.dat) has this exact string.
        cells = conn._parse_grid("1 2 1 0 -76 0")
        self.assertEqual(len(cells), 2)
        ys = sorted(round(c[1], 2) for c in cells)
        self.assertEqual(ys, [-76.0, 0.0])
        for c in cells:
            self.assertEqual(c[0], 0.0)
            self.assertEqual(c[2], 0.0)

    def test_unparseable_grid_is_none(self):
        self.assertIsNone(conn._parse_grid("not a grid"))


# ---------------------------------------------------------------------------
# "Amendments after verification". Each class below is
# a control for one amendment: real part numbers, checked to FAIL on the code before the fix
# (the pre-amendment matcher) and PASS once the fix is applied. Where a control
# also doubles as one of the mutation bites, its docstring says so.
# ---------------------------------------------------------------------------

class TestAlongAxisIsShapeOverlap(ConnTestCase):
    """two cylinder snaps must meet when their SHAPES overlap along the
    shared axis, not when their origins coincide. Real parts, verification
    report section 1: "a Technic pin in a beam hole (origins 10 LDU apart)"."""

    def test_pin_in_hole_with_origins_10_ldu_apart_connects(self):
        # 3700's connhole sits at local pos=(0,10,0), axis local +Z (TestTechnicPinInHole).
        # Placing the pin (3673) 10 LDU further out along that same world +Z axis keeps
        # its own long shaft (secs R 6 16, the middle of its 40 LDU profile) physically
        # inside the hole's own R 6 16 middle section, even though the two snaps' own
        # origins are now 10 LDU apart: a real, seated connection an origin-distance
        # test cannot see.
        entries = [
            ("4", I3, (0.0, 0.0, 0.0), "3700"),
            ("4", _rot_y(-90.0), (0.0, 10.0, 10.0), "3673"),
        ]
        _m, parts = self._load(entries)
        g = conn.graph(_m, parts=parts)
        self.assertTrue(
            any({i, j} == {0, 1} and k == "cyl" for (i, j, k, _ci, _cj) in g.edges),
            "pin and hole should connect despite a 10 LDU origin offset (real overlap)",
        )
        self.assertEqual(len(g.components()), 1)

    def test_gap_beyond_stud_height_does_not_connect(self):
        # Two 3001s flush-stacked touch at a Y offset of -24 (TestBrickOnBrick). Pulling
        # the second brick 8 LDU further away (Y offset -32) leaves a real 8 LDU gap: the
        # 4 LDU stud can no longer reach the 20 LDU tube at all. Same origin-based test
        # would report "along = 32" either way and reject purely on distance; this control
        # instead checks that shape overlap itself goes negative and nothing connects.
        # Also an earlier version bite: dropping the along-axis check entirely makes this connect.
        entries = [
            ("4", I3, (0.0, 0.0, 0.0), "3001"),
            ("4", I3, (0.0, -32.0, 0.0), "3001"),
        ]
        _m, parts = self._load(entries)
        g = conn.graph(_m, parts=parts)
        self.assertEqual(g.edges, [])
        self.assertEqual(len(g.components()), 2)


class TestSearchCoversWholeSnapLength(ConnTestCase):
    """the spatial hash must find a match anywhere along a long shape's
    extent, not only in the +-1 cell around its own origin. Real parts:
    87994 (a 60 LDU bar) through two 4085c clips near its opposite ends."""

    def test_long_bar_connects_to_clips_near_both_ends(self):
        # 87994: male, pos=(0,30,0), axis local -Y, secs=R 4 60, CENTRED (occupies world
        # Y in [0, 60] when the part sits at the origin: the `center` field, load-bearing
        # here too). 4085c's own clip snap is offset (0,4,-20) from the part's own origin,
        # so each clip part is placed at z=+20 to bring its snap back onto the bar's
        # X=0,Z=0 centreline; the two parts sit at Y=0 and Y=52, putting their clip snaps
        # at world Y=4 and Y=56, near the bar's own two ends, 52 LDU apart. (The edge
        # tuple's own `kind` label reflects whichever side has the lower part index, not
        # which snap is which, so this checks the two matched Conns' own kinds directly.)
        entries = [
            ("4", I3, (0.0, 0.0, 0.0), "87994"),
            ("4", I3, (0.0, 0.0, 20.0), "4085c"),
            ("4", I3, (0.0, 52.0, 20.0), "4085c"),
        ]
        _m, parts = self._load(entries)
        g = conn.graph(_m, parts=parts)
        pairs = {(i, j) for (i, j, _k, ci, cj) in g.edges if {ci.kind, cj.kind} == {"cyl", "clip"}}
        self.assertIn((0, 1), pairs, "the bar should reach the near clip")
        self.assertIn((0, 2), pairs, "the bar should also reach the far clip, 52 LDU away")


class TestAxleInRoundHoleConnects(ConnTestCase):
    """an axle (secs family A) must be able to connect into a round hole
    (secs family R) of a compatible radius, the way LEGO axles actually mate
    with round Technic holes. Real parts: 3705 (Technic Axle 4L, secs A 6 80)
    into 3700's connhole (secs R 8 2 / R 6 16 / R 8 2), same placement as
    TestTechnicPinInHole's pin (exact origin coincidence, so this isolates the
    family rule from the overlap fix)."""

    def test_axle_in_round_hole_connects(self):
        entries = [
            ("4", I3, (0.0, 0.0, 0.0), "3700"),
            ("4", _rot_y(-90.0), (0.0, 10.0, 0.0), "3705"),
        ]
        _m, parts = self._load(entries)
        g = conn.graph(_m, parts=parts)
        self.assertTrue(
            any({i, j} == {0, 1} and k == "cyl" for (i, j, k, _ci, _cj) in g.edges),
            "an axle should connect into a round hole of matching radius",
        )


class TestFingerGenderOfsIsFirstFingerOnly(ConnTestCase):
    """SNAP_FGR's `genderOfs` names the gender of the FIRST finger in that
    comb, not the whole snap's own gender; two combs mesh when their fingers
    interleave without a male-vs-male collision, not when their genderOfs
    values are literally opposite (real click-hinge data has both sides
    declaring genderOfs=M: 44301b's own comb is a single M tooth of width 8;
    44302's is M 4 / F 8 / M 4, so 44301b's tooth seats in 44302's 8-wide gap)."""

    def test_click_hinge_halves_connect(self):
        # both parts' own frames place their comb at the
        # SAME local (30, 2, 0) -- the real, as-assembled placement is no
        # relative offset at all, not the 4 LDU shift the earlier module
        # needed to pass (verification report: "the click-hinge control
        # passes only because it places 44302 4 LDU away from where it really
        # sits on 44301b").
        entries = [
            ("4", I3, (0.0, 0.0, 0.0), "44301b"),
            ("4", I3, (0.0, 0.0, 0.0), "44302"),
        ]
        _m, parts = self._load(entries)
        g = conn.graph(_m, parts=parts)
        self.assertTrue(
            any({i, j} == {0, 1} and k == "finger" for (i, j, k, _ci, _cj) in g.edges),
            "the two click-hinge halves should mesh (finger edge)",
        )

    def test_two_identical_combs_at_the_same_spot_do_not_mesh(self):
        # Sanity check on the interleave logic itself, not before-after control:
        # two copies of the same comb, exactly coincident, have every tooth colliding
        # with the other copy's tooth (M vs M) rather than falling into a gap.
        entries = [
            ("4", I3, (0.0, 0.0, 0.0), "44302"),
            ("4", I3, (0.0, 0.0, 0.0), "44302"),
        ]
        _m, parts = self._load(entries)
        g = conn.graph(_m, parts=parts)
        self.assertFalse(
            any({i, j} == {0, 1} and k == "finger" for (i, j, k, _ci, _cj) in g.edges),
            "two identical, exactly-coincident combs should collide, not mesh",
        )


class TestRadiusRespectedForSSocket(ConnTestCase):
    """a female S-family socket only accepts a male up to its own radius,
    so the R/S family merge (kept, for the ordinary stud-into-plate case) stops
    being a licence for any radius at all. Real parts: 3024's own underside
    anti-stud (secs S 6 4) against 2489's single male stud (secs R 16 4, an
    oversized stud from a much bigger part): same axis, exact position
    coincidence (so this isolates the radius rule from the overlap fix)."""

    def test_oversized_stud_does_not_seat_in_undersized_s_socket(self):
        entries = [
            ("4", I3, (0.0, 0.0, 0.0), "3024"),
            ("4", I3, (0.0, 8.0, 0.0), "2489"),
        ]
        _m, parts = self._load(entries)
        g = conn.graph(_m, parts=parts)
        self.assertEqual(g.edges, [])


class TestEmbeddedPartsReadThroughModelFind(ConnTestCase):
    """a part that exists only in a model's own embedded part (a
    thin wrapper: its own geometry is just a type-1 reference to an ordinary
    library part) must be resolved through the reader's own `find` (embedded parts
    first, then the library), not `ldraw._find` alone, so it reads its wrapped
    part's real snaps instead of `coverage() == "none"`."""

    def test_wrapper_part_reads_wrapped_parts_snaps_only_with_model(self):
        path = self._path("wrap.mpd")
        _write_wrapper_mpd(path)

        m = ldr_io.Model(path)
        # Without model-awareness, the wrapper's own name resolves nowhere in the
        # system library: this is exactly the pre-fix (and still-default) behaviour.
        self.assertEqual(conn.coverage("mce_wrap.dat"), "none")
        # Read through the model's own embedded part, it inherits 3024's real snaps.
        self.assertEqual(conn.coverage("mce_wrap.dat", model=m), "inherited")
        pts = conn.points("mce_wrap.dat", model=m)
        self.assertTrue(pts)
        self.assertTrue(all(c.kind == "cyl" for c in pts))


class TestMatchControlBites(ConnTestCase):
    """controls that are not already covered above by earlier test.
    (The gender gate, the across-tolerance default, and the axis check each
    need their own dedicated bite; the along-axis and secs-family/radius and
    clip-radius bites are already covered by Test's own controls.)"""

    def test_same_gender_studs_do_not_connect(self):
        # Two 3001s with brick B rotated 180 about X so its TOP studs (also male)
        # face brick A's top studs at the same spot: family/axis/position all line
        # up, only gender differs. Bites "no gender check".
        entries = [
            ("4", I3, (0.0, 0.0, 0.0), "3001"),
            ("4", (1.0, 0.0, 0.0, 0.0, -1.0, 0.0, 0.0, 0.0, -1.0), (0.0, -4.0, 0.0), "3001"),
        ]
        _m, parts = self._load(entries)
        g = conn.graph(_m, parts=parts)
        self.assertEqual(g.edges, [])

    def test_three_ldu_across_offset_does_not_connect_at_default_tol(self):
        # Flush-stacked (along overlap perfect, per TestBrickOnBrick) but shifted 3 LDU
        # sideways: within a mutated tol=5 this would wrongly connect. Bites "tol 5".
        entries = [
            ("4", I3, (0.0, 0.0, 0.0), "3001"),
            ("4", I3, (3.0, -24.0, 0.0), "3001"),
        ]
        _m, parts = self._load(entries)
        g = conn.graph(_m, parts=parts)
        self.assertEqual(g.edges, [])

    def test_perpendicular_stud_does_not_connect(self):
        # Brick B turned 90 about Z so its own antistud opening points sideways
        # instead of down onto brick A's top stud, even though the two snaps'
        # positions still coincide. Bites "no axis check".
        entries = [
            ("4", I3, (0.0, 0.0, 0.0), "3001"),
            ("4", (0.0, 1.0, 0.0, -1.0, 0.0, 0.0, 0.0, 0.0, 1.0), (0.0, -30.0, 0.0), "3001"),
        ]
        _m, parts = self._load(entries)
        g = conn.graph(_m, parts=parts)
        self.assertEqual(g.edges, [])

    def test_round_stud_does_not_enter_axle_hole(self):
        # 32054's own female A-family "axle hole" (secs A 6 20) against a plain
        # 3001 top stud (secs R 6 4): family R, not A, so per the rule
        # ("into female A, only A") this must not connect. Bites "no secs-family
        # check" from the other direction (a female A wrongly accepting an R).
        entries = [
            ("4", I3, (0.0, 0.0, 0.0), "32054"),
            ("4", (0.0, 0.0, 1.0, 0.0, 1.0, 0.0, -1.0, 0.0, 0.0), (-30.0, 0.0, 0.0), "3001"),
        ]
        _m, parts = self._load(entries)
        g = conn.graph(_m, parts=parts)
        self.assertEqual(g.edges, [])

    def test_clip_rejects_a_much_larger_bar(self):
        # 4085c's clip (radius 4, secs R 4 8, centred) against 2489's radius-16
        # stud (secs R 16 4): placed so the two snaps' world positions coincide
        # exactly (clip snap at (0,4,-20), 2489 placed at that same point), so
        # the shapes genuinely overlap and only the radius gate stands between
        # them -- a real clip cannot grip a bar four times its own radius.
        # Bites "no clip radius gate".
        entries = [
            ("4", I3, (0.0, 0.0, 0.0), "4085c"),
            ("4", I3, (0.0, 4.0, -20.0), "2489"),
        ]
        _m, parts = self._load(entries)
        g = conn.graph(_m, parts=parts)
        self.assertEqual(g.edges, [])


# ---------------------------------------------------------------------------
# "Amendments after re-verification". Each
# control below is shown, when it was written, to fail on the code before the fix
# and pass after the fix. Real part numbers throughout.
# ---------------------------------------------------------------------------

class TestScaleInheritance(unittest.TestCase):
    """a snap's own `scale` attribute gates whether it survives being
    inherited through a scaled type-1 reference, and rescales its `secs`
    when it does. Real parts, read straight off `conn.points` (no assembly
    needed: this is entirely about a part's own resolved snap list)."""

    def setUp(self):
        conn._cache.clear()

    def test_stud3_underside_pins_on_3010_are_20_ldu(self):
        # stud3.dat's own SNAP_CYL declares `scale=YOnly`, secs R 4 4; 3010
        # (a 1x4 brick) references it through a chain whose own Y-scale
        # multiplies out to 5, so the real pin is 20 LDU, not 4.
        pins = [c for c in conn.points("3010") if c.id == "stud3"]
        self.assertEqual(len(pins), 3)
        for c in pins:
            self.assertEqual(c.secs, [("R", 4.0, 20.0)])

    def test_3062b_stud4od_is_20_ldu(self):
        # stud4od.dat: SNAP_CYL [ID=aStud] secs=R 6 4 [scale=YOnly]; 3062b's
        # own reference to it carries a Y-scale of 5.
        c = next(c for c in conn.points("3062b") if c.id == "aStud")
        self.assertEqual(c.secs, [("R", 6.0, 20.0)])

    def test_41677_axle_holes_are_10_ldu(self):
        # axlehol4.dat: SNAP_CYL [id=axleHole] secs=A 6 1 [scale=YOnly];
        # 41677's own two references each carry a Y-scale of 10.
        holes = [c for c in conn.points("41677") if c.id == "axleHole"]
        self.assertEqual(len(holes), 2)
        for c in holes:
            self.assertEqual(c.secs, [("A", 6.0, 10.0)])

    def test_no_spurious_male_stud_inside_3665a(self):
        # stud2a.dat's own SNAP_CYL declares no `scale` at all (default
        # 'none'); 3665a references it through a Y-scale of 2, which under
        # `scale='none'` must NOT be inherited at all -- unlike the fixed
        # earlier code, which kept it (with the wrong, unscaled secs).
        spurious = [c for c in conn.points("3665a")
                    if c.gender == "M" and c.pos == (0.0, 4.0, -20.0)]
        self.assertEqual(spurious, [])

    def test_3660a_stud3_pin_scaled(self):
        pins = [c for c in conn.points("3660a") if c.id == "stud3"]
        self.assertEqual(len(pins), 1)
        self.assertEqual(pins[0].secs, [("R", 4.0, 20.0)])


class TestDuplicateSnapsCollapse(unittest.TestCase):
    """two snaps of the same shape, position (within 0.01 LDU) and axis
    collapse to one. Real part: 3003 (2x2 brick), whose shadow data reaches
    each corner anti-stud through more than one inheritance path."""

    def test_3003_has_exactly_four_antistuds(self):
        conn._cache.clear()
        pts = conn.points("3003")
        anti = [c for c in pts if c.gender == "F" and c.secs and c.secs[0][0] == "R"]
        self.assertEqual(len(anti), 4)
        got = {c.pos for c in anti}
        want = {(x, 24.0, z) for x in (-10.0, 10.0) for z in (-10.0, 10.0)}
        self.assertEqual(got, want)

    def test_3024_antistud_collapses_to_one(self):
        conn._cache.clear()
        anti = [c for c in conn.points("3024") if c.gender == "F"]
        self.assertEqual(len(anti), 1)


class TestUndersideTubeDerived(ConnTestCase):
    """the six named 2xN parts get a derived female snap in their own
    underside tube (stud4.dat's own SNAP_CYL is permanently commented out in
    the shadow library). Real parts: 3020 (2x4 plate) and a plain 1x1 plate
    (3024) pushed up into its own centre tube."""

    def test_tube_case_connects(self):
        entries = [
            ("4", I3, (0.0, 0.0, 0.0), "3020"),
            ("4", I3, (0.0, 8.0, 0.0), "3024"),
        ]
        _m, parts = self._load(entries)
        g = conn.graph(_m, parts=parts)
        self.assertTrue(
            any({i, j} == {0, 1} for (i, j, _k, _ci, _cj) in g.edges),
            "a stud pushed into 3020's own underside tube should connect",
        )

    def test_stud_2ldu_off_tube_centre_does_not_connect(self):
        entries = [
            ("4", I3, (0.0, 0.0, 0.0), "3020"),
            ("4", I3, (2.0, 8.0, 0.0), "3024"),
        ]
        _m, parts = self._load(entries)
        g = conn.graph(_m, parts=parts)
        self.assertEqual(g.edges, [])

    def test_all_six_tube_parts_get_a_derived_female_snap(self):
        conn._cache.clear()
        for name in sorted(conn.TUBE_FEMALE_PARTS):
            tube = [c for c in conn.points(name)
                    if c.source == "derived" and c.gender == "F"]
            self.assertTrue(tube, f"{name} should carry at least one derived tube snap")


class TestCalibrateCoverageIsModelAware(unittest.TestCase):
    """A model's own embedded wrapper part
    must not be double-counted as a "no snaps" data gap by `calibrate`."""

    def test_wrapper_part_is_not_counted_as_no_snaps(self):
        tmp = tempfile.mkdtemp(prefix="skridtvis_conn_c12_")
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        _write_wrapper_mpd(os.path.join(tmp, "wrap.mpd"))
        out = os.path.join(tmp, "out.md")
        conn._cache.clear()
        text = conn.calibrate(tmp, out)
        self.assertIn("total parts across the designs: 1", text)
        self.assertIn("parts with any snap: 1 (100.0%)", text)
        self.assertIn("none=0", text)
        # the model-unaware read would have called this "no snaps" (a data
        # gap) in the isolated-parts table; it is really `inherited`,
        # through the model's own embedded part, so the "no snaps" table (data
        # gaps) must be empty, and its own row in the isolated table must
        # carry its count under "has snaps", not "no snaps".
        no_snaps_section = text.split("## The 30 part names most often with no snaps")[1]
        no_snaps_table = no_snaps_section.split("## Per-design")[0]
        self.assertNotIn("mce_wrap.dat", no_snaps_table)
        self.assertIn("| mce_wrap.dat | 1 | 1 |  |", text)


class TestMinimumInsertionIsOneLDU(ConnTestCase):
    """a section overlap of exactly 1.0 LDU connects; less than that
    does not. Real parts: two 3024 1x1 plates (stud and antistud both sit on
    the part's own centreline, so no X/Z alignment is needed)."""

    def test_quarter_ldu_overlap_does_not_connect(self):
        # 3024's own antistud sits 8 LDU below its own top (part height 8);
        # flush (full 4 LDU insertion onto another 3024's stud at the
        # origin) is world Y = -8. 3.75 LDU further up (less insertion):
        # overlap = 4 - 3.75 = 0.25.
        entries = [
            ("4", I3, (0.0, 0.0, 0.0), "3024"),
            ("4", I3, (0.0, -8.0 + 3.75, 0.0), "3024"),
        ]
        _m, parts = self._load(entries)
        g = conn.graph(_m, parts=parts)
        self.assertEqual(g.edges, [])

    def test_exactly_one_ldu_overlap_connects(self):
        # 3 LDU further up from flush: overlap = 4 - 3 = 1.0, exactly the
        # minimum (the comparison is `< _OVERLAP_MIN`, not `<=`).
        entries = [
            ("4", I3, (0.0, 0.0, 0.0), "3024"),
            ("4", I3, (0.0, -8.0 + 3.0, 0.0), "3024"),
        ]
        _m, parts = self._load(entries)
        g = conn.graph(_m, parts=parts)
        self.assertTrue(any({i, j} == {0, 1} for (i, j, _k, _ci, _cj) in g.edges))


class TestSlideIsNeverAGapAllowance(ConnTestCase):
    """touching end to end (overlap 0, or a gap) never meets, whether or
    not either side sets `slide`. Real parts: 3705 (a slide=true axle) butted
    against, or short of, 3700's own connhole (also slide=true)."""

    def test_pin_end_touching_antistud_mouth_does_not_connect(self):
        # 3673's own pin, whose long shaft ends exactly at the antistud
        # mouth of a 3024 plate placed just out of reach (0 overlap).
        pin = next(c for c in conn.points("3673") if c.kind == "cyl" and c.gender == "M")
        total = sum(s[2] for s in pin.secs)
        far = total / 2.0 if pin.center else total
        entries = [
            ("4", I3, (0.0, 0.0, 0.0), "3673"),
            ("4", I3, (pin.pos[0], pin.pos[1] - far - 4.0, pin.pos[2]), "3024"),
        ]
        _m, parts = self._load(entries)
        g = conn.graph(_m, parts=parts)
        self.assertEqual(g.edges, [])

    def test_axle_butted_against_hole_with_zero_overlap_does_not_connect(self):
        # connhole's own fitting section for an axle is its middle R6 16
        # block, centred: world Z range [10-8, 10+8] = [2, 18] (TestC3's own
        # placement, Z=0, sits the axle's 80 LDU centred profile astride
        # that whole range with huge overlap). Shifting the axle 48 LDU
        # along the shared Z axis puts its own near end (Z 48-40=8) exactly
        # at the hole's own far edge (18)... offset chosen so the two
        # centred profiles (16 wide, 80 wide) touch at zero overlap.
        entries = [
            ("4", I3, (0.0, 0.0, 0.0), "3700"),
            ("4", _rot_y(-90.0), (0.0, 10.0, 48.0), "3705"),
        ]
        _m, parts = self._load(entries)
        g = conn.graph(_m, parts=parts)
        self.assertEqual(g.edges, [])


class TestRadius(ConnTestCase):
    """the S-socket rule now requires equal radius (with the named
    "2x2 centre socket takes a stud-class male" exception); the R-family
    rule is unchanged (equal radius); the clip radius gate is applied to
    whichever male SECTION actually overlaps the clip."""

    def test_bar_r4_refused_by_plain_s6_socket(self):
        # 3024's own S6 anti-stud against 4628's R4 shaft (not the jumper
        # exception: 6 is not the centre radius, _CENTRE_SOCKET_R = 16).
        entries = [
            ("4", I3, (0.0, 0.0, 0.0), "3024"),
            ("4", I3, (0.0, 8.0 - 16.5, 0.0), "4628"),
        ]
        _m, parts = self._load(entries)
        g = conn.graph(_m, parts=parts)
        self.assertEqual(g.edges, [])

    def test_jumper_stud_seats_in_3022_centre_socket(self):
        # 3022's own S16 centre socket (radius 16, the "2x2 centre" kind)
        # takes 15573's own radius-6 jumper stud at its own centre.
        entries = [
            ("4", I3, (0.0, 0.0, 0.0), "3022"),
            ("4", I3, (0.0, 8.0, 0.0), "15573"),
        ]
        _m, parts = self._load(entries)
        g = conn.graph(_m, parts=parts)
        self.assertTrue(any({i, j} == {0, 1} and k == "cyl" for (i, j, k, _ci, _cj) in g.edges))

    def test_r_radius_mismatch_on_a_round_hole_refused(self):
        # 3665a's own shadow file directly declares a male R6 stud and a
        # female R4 hole at the SAME local point (0,0,-20); two coincident
        # copies of the part put that pair against each other.
        entries = [
            ("4", I3, (0.0, 0.0, 0.0), "3665a"),
            ("4", I3, (0.0, 0.0, 0.0), "3665a"),
        ]
        _m, parts = self._load(entries)
        g = conn.graph(_m, parts=parts)
        self.assertEqual(g.edges, [])

    def _far_offset(self, bar_name):
        bar = next(c for c in conn.points(bar_name) if c.kind == "cyl")
        total = sum(s[2] for s in bar.secs)
        return total / 2.0 if bar.center else total

    def test_78258_shaft_meets_clip_though_its_own_stop_would_not(self):
        # 78258: secs R4 16 / R6 8 / R4 16, centred -- a bar with a fat R6
        # stop in the middle. Placed so its own FAR end (well inside the
        # outer R4 section) meets the clip, not the R6 stop.
        clip = next(c for c in conn.points("4085c") if c.kind == "clip")
        far = self._far_offset("78258")
        entries = [
            ("4", I3, (0.0, 0.0, 0.0), "4085c"),
            ("4", I3, (clip.pos[0], clip.pos[1] + far, clip.pos[2]), "78258"),
        ]
        _m, parts = self._load(entries)
        g = conn.graph(_m, parts=parts)
        kinds = {(i, j): k for (i, j, k, _ci, _cj) in g.edges}
        self.assertIn((0, 1), kinds)
        self.assertEqual(kinds[(0, 1)], "clip")

    def test_3957b_shaft_meets_clip_though_its_own_head_would_not(self):
        # 3957b: secs R8 8 / R6 4 / R4 84 -- a long thin shaft off a wide
        # head; only the R4 shaft, not the R8/R6 head, fits an R4 clip.
        clip = next(c for c in conn.points("4085c") if c.kind == "clip")
        far = self._far_offset("3957b")
        entries = [
            ("4", I3, (0.0, 0.0, 0.0), "4085c"),
            ("4", I3, (clip.pos[0], clip.pos[1] + far, clip.pos[2]), "3957b"),
        ]
        _m, parts = self._load(entries)
        g = conn.graph(_m, parts=parts)
        kinds = {(i, j): k for (i, j, k, _ci, _cj) in g.edges}
        self.assertIn((0, 1), kinds)
        self.assertEqual(kinds[(0, 1)], "clip")


class TestFingersFixed(ConnTestCase):
    """Combs are always centred on `pos`; teeth may touch
    within a 0.01 LDU float allowance. Real parts and their REAL relative
    positions (not an offset chosen to make the old bug pass)."""

    def _mesh_at(self, part_a, part_b):
        conn._cache.clear()
        a = next(c for c in conn.points(part_a) if c.kind == "finger")
        b = next(c for c in conn.points(part_b) if c.kind == "finger")
        return tuple(a.pos[i] - b.pos[i] for i in range(3))

    def test_60596_door_frame_meshes_with_60616a_door(self):
        pos = self._mesh_at("60596", "60616a")
        entries = [
            ("4", I3, (0.0, 0.0, 0.0), "60596"),
            ("4", I3, pos, "60616a"),
        ]
        _m, parts = self._load(entries)
        g = conn.graph(_m, parts=parts)
        self.assertTrue(any({i, j} == {0, 1} and k == "finger" for (i, j, k, _ci, _cj) in g.edges))

    def test_4592_meshes_with_4593_lever(self):
        pos = self._mesh_at("4592", "4593")
        entries = [
            ("4", I3, (0.0, 0.0, 0.0), "4592"),
            ("4", I3, pos, "4593"),
        ]
        _m, parts = self._load(entries)
        g = conn.graph(_m, parts=parts)
        self.assertTrue(any({i, j} == {0, 1} and k == "finger" for (i, j, k, _ci, _cj) in g.edges))

    def test_hinge_shifted_by_one_tooth_does_not_mesh(self):
        # 44301b + 44302's own real mesh (both at the same origin, above) is
        # a positive control; shifted along their shared axis by 8 LDU (one
        # of 44302's own tooth widths), a tooth now collides.
        entries = [
            ("4", I3, (0.0, 0.0, 0.0), "44301b"),
            ("4", I3, (0.0, 0.0, 8.0), "44302"),
        ]
        _m, parts = self._load(entries)
        g = conn.graph(_m, parts=parts)
        self.assertFalse(any({i, j} == {0, 1} and k == "finger" for (i, j, k, _ci, _cj) in g.edges))

    def test_group_mismatch_does_not_mesh(self):
        # 44301b's own group is 'lckHng'; 60616a's is 'door'.
        entries = [
            ("4", I3, (0.0, 0.0, 0.0), "44301b"),
            ("4", I3, (0.0, 0.0, 0.0), "60616a"),
        ]
        _m, parts = self._load(entries)
        g = conn.graph(_m, parts=parts)
        self.assertFalse(any({i, j} == {0, 1} and k == "finger" for (i, j, k, _ci, _cj) in g.edges))


class TestGenAndSph(ConnTestCase):
    """`match="size"` gates a gen-gen match on bounding size too; the
    centre tolerance for gen and sph alike is the same fixed 0.5 LDU as
    every other kind."""

    def _mesh_at(self, part_a, part_b):
        a = next(c for c in conn.points(part_a) if c.kind == "gen")
        b = next(c for c in conn.points(part_b) if c.kind == "gen")
        return tuple(a.pos[i] - b.pos[i] for i in range(3))

    def test_wrong_size_ball_refused_by_match_size(self):
        # 14417 (bounding sph 8, match=size) into 92911 (bounding sph 24,
        # match=size): both declare match=size, sizes 16 LDU apart.
        conn._cache.clear()
        pos = self._mesh_at("92911", "14417")
        entries = [
            ("4", I3, (0.0, 0.0, 0.0), "92911"),
            ("4", I3, pos, "14417"),
        ]
        _m, parts = self._load(entries)
        g = conn.graph(_m, parts=parts)
        self.assertEqual(g.edges, [])

    def test_matching_size_ball_connects(self):
        conn._cache.clear()
        pos = self._mesh_at("22890", "14704")
        entries = [
            ("4", I3, (0.0, 0.0, 0.0), "22890"),
            ("4", I3, pos, "14704"),
        ]
        _m, parts = self._load(entries)
        g = conn.graph(_m, parts=parts)
        self.assertTrue(any({i, j} == {0, 1} and k == "gen" for (i, j, k, _ci, _cj) in g.edges))

    def test_ball_off_centre_by_1_9_ldu_does_not_connect(self):
        conn._cache.clear()
        pos = self._mesh_at("22890", "14704")
        pos = (pos[0] + 1.9, pos[1], pos[2])
        entries = [
            ("4", I3, (0.0, 0.0, 0.0), "22890"),
            ("4", I3, pos, "14704"),
        ]
        _m, parts = self._load(entries)
        g = conn.graph(_m, parts=parts)
        self.assertEqual(g.edges, [])

    def test_gender_mismatch_does_not_connect(self):
        conn._cache.clear()
        entries = [
            ("4", I3, (0.0, 0.0, 0.0), "22890"),
            ("4", I3, (0.0, 0.0, 0.0), "22890"),
        ]
        _m, parts = self._load(entries)
        g = conn.graph(_m, parts=parts)
        self.assertFalse(any(k == "gen" for (_i, _j, k, _ci, _cj) in g.edges))


class TestPartEdges(ConnTestCase):
    """`Graph.part_edges()` collapses to one entry per (i, j) part pair,
    even when that pair holds several snap-pair edges (real part: 2780, a
    Technic pin, whose two half-pin snaps plus whole-pin snap in one hole
    can give more than one edge against a single mating hole)."""

    def test_2780_into_3700_gives_one_part_pair_with_multiple_edges(self):
        entries = [
            ("4", I3, (0.0, 0.0, 0.0), "3700"),
            ("4", _rot_y(-90.0), (0.0, 10.0, 0.0), "2780"),
        ]
        _m, parts = self._load(entries)
        g = conn.graph(_m, parts=parts)
        self.assertGreater(len(g.edges), 1, "2780 should give more than one snap-pair edge here")
        pe = g.part_edges()
        pairs = [pair for (pair, _es) in pe]
        self.assertEqual(pairs, sorted(set(pairs)))
        self.assertEqual(len(pairs), len(set(pairs)))
        ((pair, es),) = [(p, e) for (p, e) in pe if p == (0, 1)]
        self.assertEqual(len(es), len(g.edges))


class TestFreedom(ConnTestCase):
    """residual freedom after a match. Real parts: 3005 (one stud,
    free), 3001 flush-stacked (locked, several parallel-but-apart edges),
    an axle in 32054's own axle hole (step90), a pin in 3700's own
    slide=true connhole (free, with a real slide range)."""

    def test_3005_on_3005_is_free(self):
        entries = [
            ("4", I3, (0.0, 0.0, 0.0), "3005"),
            ("4", I3, (0.0, -24.0, 0.0), "3005"),
        ]
        _m, parts = self._load(entries)
        g = conn.graph(_m, parts=parts)
        self.assertEqual(g.freedom(0, 1), {"rotate": "free", "slide": None})

    def test_3001_on_3001_flush_is_locked(self):
        entries = [
            ("4", I3, (0.0, 0.0, 0.0), "3001"),
            ("4", I3, (0.0, -24.0, 0.0), "3001"),
        ]
        _m, parts = self._load(entries)
        g = conn.graph(_m, parts=parts)
        self.assertEqual(g.freedom(0, 1)["rotate"], "locked")

    def test_axle_in_axle_hole_is_step90(self):
        entries = [
            ("4", I3, (0.0, 0.0, 0.0), "32054"),
            ("4", I3, (-30.0, 0.0, 0.0), "3705"),
        ]
        _m, parts = self._load(entries)
        g = conn.graph(_m, parts=parts)
        self.assertEqual(g.freedom(0, 1)["rotate"], "step90")

    def test_pin_in_slide_hole_is_free_with_a_slide_range(self):
        entries = [
            ("4", I3, (0.0, 0.0, 0.0), "3700"),
            ("4", _rot_y(-90.0), (0.0, 10.0, 0.0), "3673"),
        ]
        _m, parts = self._load(entries)
        g = conn.graph(_m, parts=parts)
        fr = g.freedom(0, 1)
        self.assertEqual(fr["rotate"], "free")
        self.assertIsNotNone(fr["slide"])
        lo, hi = fr["slide"]
        self.assertLess(lo, 0.0)
        self.assertGreater(hi, 0.0)


class TestReachControlBites(ConnTestCase):
    """The controls a verification found missing from the suite
    (98138 on a stud, 98138 floating 4 LDU above, an axle in a 1 LDU axle
    hole -- now 10 LDU after a fix, so this uses 32054's own 20 hole
    instead, which was never scaled)."""

    def test_98138_seats_on_a_stud(self):
        # 98138's own R6/4 antistud (closed end) is placed Y-mirrored in its
        # own part frame (axis local +Y, not the ordinary -Y), so flush
        # seating onto a 3024 stud at the origin is world Y = -8, not -4.
        entries = [
            ("4", I3, (0.0, 0.0, 0.0), "3024"),
            ("4", I3, (0.0, -8.0, 0.0), "98138"),
        ]
        _m, parts = self._load(entries)
        g = conn.graph(_m, parts=parts)
        self.assertTrue(any({i, j} == {0, 1} for (i, j, _k, _ci, _cj) in g.edges))

    def test_98138_floating_4ldu_above_does_not_connect(self):
        entries = [
            ("4", I3, (0.0, 0.0, 0.0), "3024"),
            ("4", I3, (0.0, -16.0, 0.0), "98138"),
        ]
        _m, parts = self._load(entries)
        g = conn.graph(_m, parts=parts)
        self.assertEqual(g.edges, [])

    def test_axle_in_a_round_axle_hole(self):
        entries = [
            ("4", I3, (0.0, 0.0, 0.0), "32054"),
            ("4", I3, (-30.0, 0.0, 0.0), "3705"),
        ]
        _m, parts = self._load(entries)
        g = conn.graph(_m, parts=parts)
        self.assertTrue(any({i, j} == {0, 1} for (i, j, _k, _ci, _cj) in g.edges))

    def test_family_matters_even_at_equal_radius(self):
        # a mutation that drops the family check but keeps the radius
        # gate must still be caught. Real secs data straight off the two
        # parts (32054's own axle-hole secs A 6 20, 3001's own top-stud secs
        # R 6 4 -- the SAME radius, 6), forced into exact axis/position
        # coincidence (white-box, same style as TestGridParsing) so only the
        # family gate stands between them.
        conn._cache.clear()
        fem = next(c for c in conn.points("32054") if c.kind == "cyl" and c.secs[0][0] == "A")
        male = next(c for c in conn.points("3001") if c.kind == "cyl" and c.gender == "M")
        male2 = dataclasses.replace(male, pos=fem.pos, R=fem.R)
        self.assertFalse(conn._snaps_match(fem, male2, 0.5))

    def test_clip_along_axis_check_bites_on_a_butted_bar(self):
        # a mutation that drops only the clip path's own along-axis
        # check (keeping the cyl-cyl one) must still be caught. 4628's own
        # shaft (R4, matches the clip's own radius gate) butted end to end
        # against 4085c's clip (0 overlap, same discipline as the
        # cyl-cyl case) -- only the overlap check stands between them.
        entries = [
            ("4", I3, (0.0, 0.0, 0.0), "4085c"),
            ("4", I3, (0.0, 2.5, -20.0), "4628"),
        ]
        _m, parts = self._load(entries)
        g = conn.graph(_m, parts=parts)
        self.assertEqual(g.edges, [])

    def test_reach_bites_on_a_far_long_bar(self):
        # a mutation that reverts the spatial hash to a single cell
        # around each Conn's own `pos` must still be caught. 32293 (Technic
        # Link 1x9, a real 140 LDU male bar, non-centred) placed so its OWN
        # registration point sits 140 LDU (7 cells, cell size 20) from where
        # its FAR end actually meets 3700's own connhole -- close enough
        # together that the existing bar-in-two-clips control (26 LDU) does
        # not, by itself, discriminate a one-cell reversion from the real
        # an earlier version fix (cell-boundary padding alone can bridge that distance).
        entries = [
            ("4", I3, (0.0, 0.0, 0.0), "3700"),
            ("4", I3, (0.0, 10.0, -150.0), "32293"),
        ]
        _m, parts = self._load(entries)
        g = conn.graph(_m, parts=parts)
        self.assertTrue(any({i, j} == {0, 1} for (i, j, _k, _ci, _cj) in g.edges))


# ---------------------------------------------------------------------------
# Data fixes from a re-verification. Every control here is shown to fail on the code before
# the fix first, then pass after the fix. Real part numbers throughout.
# ---------------------------------------------------------------------------

class TestTubeGeneralRuleNotWhitelist(ConnTestCase):
    """derive a tube snap from every underside-tube primitive a part
    references, applying the reference's own full transform including its Y
    scale -- not a fixed 4 LDU regardless of the tube's real depth, and not
    limited to a six-part whitelist."""

    def test_3001_tube_stud_connects_at_the_real_seat(self):
        # 3001 is a full 2x4 BRICK (24 LDU tall): its own underside tube runs
        # the whole depth, y=4 to y=24 in its own frame -- not 4 LDU at the
        # ceiling. A 1x1
        # plate (3024) pushed flush against 3001's own underside (world
        # y=24) seats its own male stud (world y=20..24) fully inside that
        # span.
        entries = [
            ("4", I3, (0.0, 0.0, 0.0), "3001"),
            ("4", I3, (0.0, 24.0, 0.0), "3024"),
        ]
        _m, parts = self._load(entries)
        g = conn.graph(_m, parts=parts)
        self.assertTrue(
            any({i, j} == {0, 1} for (i, j, _k, _ci, _cj) in g.edges),
            "a stud pushed flush into 3001's own underside tube should connect",
        )

    def test_3034_3832_3958_3002_3007_get_tube_snaps(self):
        # Re-verify 2's own named "48 other parts with open tubes" --
        # none of these five are in the old six-part whitelist.
        conn._cache.clear()
        for name in ("3034", "3832", "3958", "3002", "3007"):
            tube = [c for c in conn.points(name) if c.source == "derived" and c.gender == "F"]
            self.assertTrue(tube, f"{name} should carry at least one derived tube snap")

    def test_no_duplicate_where_3003_already_has_its_own_antistud(self):
        # 3003 (2x2 brick) carries its own shadow-declared S16 centre
        # antistud, at the very cavity a derived tube snap would otherwise
        # also occupy (the same tube, read from its far mouth instead of its
        # near end -- 20 LDU apart along the axis, coincident across it).
        # the "no duplicate where the shadow already gives one" must
        # not add a second, derived female snap on top of 3003's real one.
        conn._cache.clear()
        derived_female = [c for c in conn.points("3003") if c.source == "derived" and c.gender == "F"]
        self.assertEqual(derived_female, [],
            "3003's own real S16 already covers its tube; nothing should be derived on top")
        derived_female_3022 = [c for c in conn.points("3022") if c.source == "derived" and c.gender == "F"]
        self.assertEqual(derived_female_3022, [])


class TestKeepsRicherSnap(unittest.TestCase):
    """when a part's own snap duplicates an inherited one, the merged
    snap keeps every attribute either side carries -- the earlier keep-first
    policy silently dropped 14417's own `match=size` (its size gate goes
    quiet) and 3829c01's own `slide=true` on a bar."""

    def setUp(self):
        conn._cache.clear()

    def test_14417_ball_keeps_match_size(self):
        balls = [c for c in conn.points("14417") if c.kind == "gen" and c.match == "size"]
        self.assertTrue(balls, "14417's own ball snap should keep match=size after the duplicate merge")

    def test_3829c01_bar_keeps_slide(self):
        bars = [c for c in conn.points("3829c01")
                if c.kind == "cyl" and c.gender == "M" and c.secs and c.secs[0][1] == 4.0 and c.slide]
        self.assertTrue(bars, "3829c01's own bar snap should keep slide=true after the duplicate merge")


class TestOneContactOneEdge(ConnTestCase):
    """when one male snap meets several coaxial female snaps of the same
    other part (a near-duplicate the shadow library states twice, at
    slightly different lengths or from opposite ends), only the one with
    the greatest overlap forms the edge -- real cause, 3062b's own
    R6 20 socket plus an inherited stud4od R6 20 at the very same spot."""

    def test_stud_into_3062b_gives_one_edge_not_two(self):
        entries = [
            ("4", I3, (0.0, 0.0, 0.0), "3062b"),
            ("4", I3, (0.0, 24.0, 0.0), "3024"),
        ]
        _m, parts = self._load(entries)
        g = conn.graph(_m, parts=parts)
        stud_edges = [e for e in g.edges if {e[0], e[1]} == {0, 1}]
        self.assertEqual(len(stud_edges), 1,
            "a stud seated in 3062b's own coaxial duplicate sockets should give one edge, not two")

    def test_long_bar_through_two_separate_clips_still_gives_two_edges(self):
        # the control (TestSearchCoversWholeSnapLength), unaffected
        # by two clips genuinely far apart along one long bar's own axis
        # (87994, a 60 LDU centred bar, through two 4085c clips near its
        # opposite ends, 52 LDU apart) are two different contacts, not a
        # coaxial duplicate of one.
        entries = [
            ("4", I3, (0.0, 0.0, 0.0), "87994"),
            ("4", I3, (0.0, 0.0, 20.0), "4085c"),
            ("4", I3, (0.0, 52.0, 20.0), "4085c"),
        ]
        _m, parts = self._load(entries)
        g = conn.graph(_m, parts=parts)
        bar_edges = [e for e in g.edges if {e[2]} == {"clip"} or "clip" in (e[3].kind, e[4].kind)]
        pairs = {(e[0], e[1]) for e in bar_edges}
        self.assertEqual(pairs, {(0, 1), (0, 2)},
            "a long bar through two genuinely separate clips should still give two edges")


class TestIsStudSystem(unittest.TestCase):
    """"what 'verified' means, in code" -- `conn.is_stud_system`,
    derived from provenance (a stud-family primitive's own id, geometric
    coincidence with a tube primitive, or the engine's own derived source), never
    from a shape's own radius alone."""

    def setUp(self):
        conn._cache.clear()

    def test_ordinary_top_stud_is_verified(self):
        c = next(c for c in conn.points("3024") if c.gender == "M")
        self.assertTrue(conn.is_stud_system(c))

    def test_stud3_underside_pin_is_verified(self):
        c = next(c for c in conn.points("3010") if c.id == "stud3")
        self.assertTrue(conn.is_stud_system(c))

    def test_plain_r4_bar_with_no_stud3_id_is_not_verified(self):
        # the words: "a bar (R4, not stud3) is not in it." 3829c01's own
        # secs=[('R', 4.0, 6.0)] bar (id=None) is distinct from its own
        # secs=[('R', 4.0, 4.0)] stud3-family underside pin (id='stud3'),
        # which IS verified (test_stud3_underside_pin_is_verified, above).
        c = next(c for c in conn.points("3829c01")
                 if c.kind == "cyl" and c.gender == "M" and c.secs == [("R", 4.0, 6.0)])
        self.assertIsNone(c.id)
        self.assertFalse(conn.is_stud_system(c))

    def test_r6_antistud_is_verified(self):
        c = next(c for c in conn.points("3022") if c.gender == "F" and c.secs[0][0] == "R")
        self.assertTrue(conn.is_stud_system(c))

    def test_s6_antistud_is_verified(self):
        c = next(c for c in conn.points("3024") if c.gender == "F")
        self.assertTrue(conn.is_stud_system(c))

    def test_2x2_centre_socket_is_verified(self):
        c = next(c for c in conn.points("3022") if c.secs[0][1] == 16.0)
        self.assertTrue(conn.is_stud_system(c))

    def test_axle_hole_is_not_verified(self):
        c = next(c for c in conn.points("41677") if c.id == "axleHole")
        self.assertFalse(conn.is_stud_system(c))

    def test_finger_kind_is_not_verified(self):
        c = next(c for c in conn.points("60596") if c.kind == "finger")
        self.assertFalse(conn.is_stud_system(c))


class TestVerifiedByProvenance(unittest.TestCase):
    """(a review finding): `verified`
    must come from provenance, never from radius alone. earlier tested
    a shape's own `secs[-1]` after the fact, which read a Technic pin's own
    multi-section friction-ridge profile as "a stud" the moment one of its
    own interior sections landed near radius 6. Every control the earlier version itself
    names, real parts throughout."""

    def setUp(self):
        conn._cache.clear()

    def _all_verified(self, name):
        tube = conn._derive_tube_conns(name, None)
        return [conn.is_stud_system(c, tube) for c in conn.points(name)]

    def test_3673_technic_pin_not_verified(self):
        # secs = [_L 6.25 2, R 6 16, R 8 4, R 6 16, _L 6.25 2]: a friction
        # pin's own compound profile, no stud-family id, not tube-coincident.
        self.assertFalse(any(self._all_verified("3673")))

    def test_2780_technic_pin_not_verified(self):
        self.assertFalse(any(self._all_verified("2780")))

    def test_4274_technic_pin_not_verified(self):
        self.assertFalse(any(self._all_verified("4274")))

    def test_3700_pin_hole_not_verified(self):
        # The Technic round hole itself (id="connhole", secs = [R 8 2, R 6
        # 16, R 8 2]): three sections, no stud-family id, not tube-coincident.
        c = next(c for c in conn.points("3700") if c.id == "connhole")
        self.assertFalse(conn.is_stud_system(c))

    def test_30374_bar_not_verified(self):
        self.assertFalse(any(self._all_verified("30374")))

    def test_87994_bar_not_verified(self):
        self.assertFalse(any(self._all_verified("87994")))

    def test_3001_studs_antistuds_and_tubes_all_verified(self):
        tube = conn._derive_tube_conns("3001", None)
        pts = conn.points("3001")
        self.assertTrue(pts)
        for c in pts:
            self.assertTrue(conn.is_stud_system(c, tube),
                f"3001's own {c.gender} {c.kind} at {c.pos} (source={c.source}) should verify")

    def test_3010_underside_pins_verified(self):
        pins = [c for c in conn.points("3010") if c.id == "stud3"]
        self.assertEqual(len(pins), 3)
        for c in pins:
            self.assertTrue(conn.is_stud_system(c))

    def test_85861_bore_verified(self):
        # 85861's own hand-declared female (secs=[R 6 5, R 4 7], caps=none,
        # id=None) is not traceable to any primitive id; its own first
        # section (R 6 5) is exactly stud4.dat's own 4 LDU nominal depth
        # scaled by the real 1.25 Y-scale 85861's own reference carries --
        # geometric tube coincidence, not radius, is what verifies it.
        tube = conn._derive_tube_conns("85861", None)
        self.assertTrue(tube, "sanity: 85861 should have a coincident tube instance")
        bore = next(c for c in conn.points("85861") if c.gender == "F")
        self.assertTrue(conn.is_stud_system(bore, tube))
        self.assertFalse(conn.is_stud_system(bore),
            "without tube_conns, the geometric-coincidence provenance is unavailable")


class TestOrthonormalOri(unittest.TestCase):
    """(a review finding): every `ori` this module stores is
    a proper rotation (orthonormal, determinant +-1); scale is folded into
    `secs`/`pos` instead. 3001's own derived tube snaps, the named
    case, carried `[1,0,0,0,-5,0,0,0,1]` before the fix (determinant -5)."""

    def setUp(self):
        conn._cache.clear()

    def test_3001_tube_ori_is_unit_axis(self):
        tube = [c for c in conn.points("3001") if c.source == "derived"]
        self.assertEqual(len(tube), 3)
        for c in tube:
            self.assertTrue(conn._is_orthonormal(c.R), c.R)
            axis = conn._axis(c.R)
            n = sum(v * v for v in axis) ** 0.5
            self.assertAlmostEqual(n, 1.0, places=6)
            self.assertEqual(c.secs, [("R", 6.0, 20.0)])

    def test_every_ori_in_a_real_sample_is_orthonormal(self):
        # A sample spanning every provenance path an ori can come through:
        # plain shadow declaration scale/mirror inheritance (3010's own
        # scaled pins), SNAP_INCL (3673's own clear/incl path), and the own
        # tube derivation (3001, above).
        for name in ("3001", "3003", "3010", "3062b", "3665a", "3673", "85861"):
            for c in conn.points(name):
                self.assertTrue(conn._is_orthonormal(c.R), f"{name}: {c.pos} {c.R}")

    def test_gram_schmidt_fixes_hand_typed_shadow_ori(self):
        # naive per-column length division only
        # fixed a clean scale (a diagonal times a rotation); several real
        # parts' own shadow-declared ori for an oblique Technic connector
        # (30187c02, 980, 979) is hand-typed only to a few decimal places,
        # up to ~0.1 off true orthonormality in ways a length divide alone
        # cannot fix (the columns are not just scaled, they are slightly
        # non-perpendicular). Gram-Schmidt (keeping the Y/axis column
        # exact, only normalized) fixes it without moving any snap's own
        # axis direction at all.
        conn._cache.clear()
        for name in ("30187c02", "980", "979", "30228", "4719c02"):
            for c in conn.points(name):
                self.assertTrue(conn._is_orthonormal(c.R), f"{name}: {c.pos} {c.R}")

    def test_orthonormalize_preserves_y_axis_direction(self):
        M = (0.1333, 0.0919, 0.9838, -0.9649, 0.3423, 0.1022, -0.2264, -0.9351, 0.1472)
        R = conn._orthonormalize(M)
        self.assertTrue(conn._is_orthonormal(R))
        # the Y column (this module's own snap axis) is kept exact, only
        # normalized, not altered in direction.
        import math
        cy = (M[1], M[4], M[7])
        n = math.sqrt(sum(v * v for v in cy))
        want_y = tuple(v / n for v in cy)
        got_y = (R[1], R[4], R[7])
        for w, g in zip(want_y, got_y):
            self.assertAlmostEqual(w, g, places=6)

    def test_derived_fallback_ori_is_orthonormal(self):
        # found in the full-library trial release build:
        # `_derived_fallback` (source 4) stored the raw composed walk
        # matrix directly, unlike the tube derivation (already fixed),
        # so a stud reached through a scaled reference chain shipped a
        # scaled ori (s\2566bs01.dat: [1,0,0,0,5,0,0,0,1], determinant 5).
        #
        # CHANGED (not loosened): the
        # subject was s\2566bs01, whose only derived snap was a FEMALE made
        # from `stud3a.dat`, a male pin primitive, inside a solid pin. an earlier version
        # removes `stud3a.dat` from the anti-stud set, so that part now
        # has no snap at all (pinned below). The property itself, a
        # fallback snap reached through a Y-scaled chain ships an
        # orthonormal ori with the scale folded into secs, is kept on
        # s\2557s01: lines 172-173 place `stud2a.dat` under
        # `0 0 -1 0 2 0 1 0 0` (Y scale 2), nominal 4 LDU becomes 8.
        conn._cache.clear()
        pts = conn.points("s\\2557s01")
        self.assertTrue(pts)
        for c in pts:
            self.assertTrue(conn._is_orthonormal(c.R), c.R)
            self.assertEqual(c.source, "derived")
        self.assertEqual(pts[0].secs, [("R", 6.0, 8.0)])
        # the pin primitive no longer derives a female.
        self.assertEqual(conn.points("s\\2566bs01"), [])

    def test_orthonormalize_preserves_reflection_determinant(self):
        # A genuine Y-mirror (determinant -1 before AND after normalising)
        # must not be silently corrected to a rotation: the release rule's own words,
        # "determinant +1 or -1."
        M = (1.0, 0.0, 0.0, 0.0, -5.0, 0.0, 0.0, 0.0, 1.0)
        R = conn._orthonormalize(M)
        self.assertTrue(conn._is_orthonormal(R))
        det = (R[0] * (R[4] * R[8] - R[5] * R[7])
               - R[1] * (R[3] * R[8] - R[5] * R[6])
               + R[2] * (R[3] * R[7] - R[4] * R[6]))
        self.assertAlmostEqual(det, -1.0, places=6)


class TestAxleRollStep90(ConnTestCase):
    """(a review finding): A-in-A (and S-male-in-S-female,
    untested here for want of any real S-male part in this library) must
    also check rotation about the shared axis, to a 90-degree step, within
    the same angular tolerance `_axes_aligned` uses for the axis itself.
    32054 (an axle hole) and 3705 (a 4L Technic axle, secs A 6 80): with
    3705 placed at plain I3 its own axle axis already lies along world X
    (checked directly), so rolling the WHOLE part about world X rolls the
    axle about its own axis."""

    def test_axle_at_0_degrees_meets(self):
        entries = [
            ("4", I3, (0.0, 0.0, 0.0), "32054"),
            ("4", I3, (-30.0, 0.0, 0.0), "3705"),
        ]
        _m, parts = self._load(entries)
        g = conn.graph(_m, parts=parts)
        self.assertTrue(any({i, j} == {0, 1} for (i, j, _k, _ci, _cj) in g.edges))

    def test_axle_at_90_degrees_meets(self):
        entries = [
            ("4", I3, (0.0, 0.0, 0.0), "32054"),
            ("4", _rot_x(90.0), (-30.0, 0.0, 0.0), "3705"),
        ]
        _m, parts = self._load(entries)
        g = conn.graph(_m, parts=parts)
        self.assertTrue(any({i, j} == {0, 1} for (i, j, _k, _ci, _cj) in g.edges))

    def test_axle_at_45_degrees_does_not_meet(self):
        # the words: "the the release rule 'only the 90-degree step decides' case."
        entries = [
            ("4", I3, (0.0, 0.0, 0.0), "32054"),
            ("4", _rot_x(45.0), (-30.0, 0.0, 0.0), "3705"),
        ]
        _m, parts = self._load(entries)
        g = conn.graph(_m, parts=parts)
        self.assertEqual(g.edges, [])

    def test_round_stud_in_s_antistud_is_unaffected(self):
        # The roll check must never fire for an ordinary round stud (R
        # family) in an S antistud, only S-male-in-S-female: 3005 on 3005,
        # turned 37 degrees (not a multiple of 90), must still connect.
        entries = [
            ("4", I3, (0.0, 0.0, 0.0), "3005"),
            ("4", _rot_y(37.0), (0.0, -24.0, 0.0), "3005"),
        ]
        _m, parts = self._load(entries)
        g = conn.graph(_m, parts=parts)
        self.assertTrue(any({i, j} == {0, 1} for (i, j, _k, _ci, _cj) in g.edges))


class TestFreedomMatchesRollCheck(ConnTestCase):
    """(a review finding): freedom()'s own rotate answer
    must agree with the roll check that decided the match in the first
    place. an earlier version read "free" for EVERY female S regardless of the
    male's own family, contradicting an earlier version for a genuine S-male-in-S-female
    pair (which the meet itself only admits at 90-degree steps).

    Correction: the message named "3001's S6 antistud" for the
    round-stud control; 3001 is a full brick and its own real antistud is
    family R (R6 20, checked directly), not S. The real S6 antistud
    control in this library is 3005 (a round plate/tile), the same part
    TestAxleRollStep90's own S-antistud control already uses. Both 3001
    (R-in-R) and 3005 (R-in-S) are tested below; neither is affected by
    the fix, since only a male's OWN family of S triggers step90."""

    def test_synthetic_s_male_in_s_female_is_step90(self):
        # No real part in this library has an S-family male (checked
        # directly), so this one case is built by hand, per the own
        # instruction, from the same Conn fields a real shape dict would
        # carry -- real secs values (S 6 4), not an invented radius. Both
        # placed at the same point (same axis, non-centred): a full 4 LDU
        # section overlap, the same as a flush stud-into-antistud pair.
        male = conn.Conn("cyl", "M", (0.0, 0.0, 0.0), I3, [("S", 6.0, 4.0)],
                          "one", None, False, None, "shadow")
        fem = conn.Conn("cyl", "F", (0.0, 0.0, 0.0), I3, [("S", 6.0, 4.0)],
                         "one", None, False, None, "shadow")
        self.assertTrue(conn._snaps_match(male, fem, 0.5))
        self.assertEqual(conn.freedom(male, fem), {"rotate": "step90", "slide": None})

    def test_stud_in_3001_antistud_stays_free(self):
        # 3001's own antistud is family R (R6 20), not S -- free either way.
        # A single stud pair (not the full 8-stud flush stack, which locks
        # via Graph.freedom's own multi-edge rule): 3001's own first stud,
        # seated on a lone 3024 plate's antistud instead.
        male_c = next(c for c in conn.points("3001") if c.gender == "M")
        fem_c = next(c for c in conn.points("3024") if c.gender == "F")
        pos = tuple(male_c.pos[i] - fem_c.pos[i] for i in range(3))
        entries = [
            ("4", I3, (0.0, 0.0, 0.0), "3001"), ("4", I3, pos, "3024"),
        ]
        _m, parts = self._load(entries)
        g = conn.graph(_m, parts=parts)
        self.assertEqual(g.freedom(0, 1)["rotate"], "free")

    def test_stud_in_3005_s6_antistud_stays_free(self):
        entries = [
            ("4", I3, (0.0, 0.0, 0.0), "3005"), ("4", I3, (0.0, -24.0, 0.0), "3005"),
        ]
        _m, parts = self._load(entries)
        g = conn.graph(_m, parts=parts)
        self.assertEqual(g.freedom(0, 1)["rotate"], "free")

    def test_axle_in_axle_hole_stays_step90(self):
        entries = [
            ("4", I3, (0.0, 0.0, 0.0), "32054"), ("4", I3, (-30.0, 0.0, 0.0), "3705"),
        ]
        _m, parts = self._load(entries)
        g = conn.graph(_m, parts=parts)
        self.assertEqual(g.freedom(0, 1)["rotate"], "step90")

    def test_axle_in_round_hole_stays_free(self):
        entries = [
            ("4", I3, (0.0, 0.0, 0.0), "3700"), ("4", _rot_y(-90.0), (0.0, 10.0, 0.0), "3705"),
        ]
        _m, parts = self._load(entries)
        g = conn.graph(_m, parts=parts)
        self.assertEqual(g.freedom(0, 1)["rotate"], "free")


class TestJumperAdmitsStudOrAxleOnly(ConnTestCase):
    """the 2x2 centre/tube socket admits a stud-class male or an axle at
    the jumper radius -- nothing else of that same radius, even though
    the male's own family is checked in this branch too."""

    def test_axle_at_jumper_radius_fits(self):
        self.assertTrue(conn._section_fit("S", 16.0, "A", 6.0))

    def test_round_stud_at_jumper_radius_fits(self):
        self.assertTrue(conn._section_fit("S", 16.0, "R", 6.0))

    def test_square_family_at_jumper_radius_is_refused(self):
        # the words: "nothing else of radius 6." An S-family male at
        # the jumper radius is neither a stud nor an axle.
        self.assertFalse(conn._section_fit("S", 16.0, "S", 6.0))

    def test_axle_seats_in_3022s_centre_socket(self):
        # the axle case is kept (a re-verification's own "a ruling to write down,
        # not an error"): an axle (3705) turned so its own secs axis lines
        # up with 3022's own S16 centre-socket axis, seated in it.
        entries = [
            ("4", I3, (0.0, 0.0, 0.0), "3022"),
            ("4", (0.0, -1.0, 0.0, 1.0, 0.0, 0.0, 0.0, 0.0, 1.0), (0.0, 8.0, 0.0), "3705"),
        ]
        _m, parts = self._load(entries)
        g = conn.graph(_m, parts=parts)
        self.assertTrue(any({i, j} == {0, 1} for (i, j, _k, _ci, _cj) in g.edges))


class TestMirrorFingerGenGroupChecksBite(ConnTestCase):
    """"tests that bite" -- the mirror rule, the finger group check and
    the gen group check each fail a real test when removed (a re-verification:
    each was previously unbitten by anything in the suite, and removing any
    one of them changed 0 edges)."""

    def test_mirror_none_snap_is_dropped_through_a_mirrored_reference(self):
        # A CustomPart wrapper (the mechanism) referencing the real
        # numbered part 3818.dat (Minifig Arm Right), whose own shadow file
        # declares BOTH its own snaps `mirror=none`, through an X-flipped
        # (negative-determinant) transform. If the mirror gate were removed,
        # the wrapper would inherit 3818's own two snaps as well (mirrored);
        # with it, only the one Conn inherited from further down 3818's own
        # subfile tree (default mirror=cor, always permitted) survives.
        io_path = self._path("mirror.mpd")
        with open(io_path, "w", encoding="utf-8") as f:
            f.write("\n".join(["0 FILE main.ldr", "0 Name: test", "0 Author: tests",
                               "1 4 0 0 0 1 0 0 0 1 0 0 0 1 mce_mirror_wrap.dat",
                               "0 FILE mce_mirror_wrap.dat",
                               "0 mce_mirror_wrap.dat (X-flipped reference to a real part)",
                               "0 !LDRAW_ORG Unofficial_Part",
                               "1 16 0 0 0 -1 0 0 0 1 0 0 0 1 3818.dat", ""]))
        m = ldr_io.Model(io_path)
        conn._cache.clear()
        pts = conn.points("mce_mirror_wrap.dat", model=m)
        self.assertEqual(len(pts), 1,
            "3818's own two mirror=none snaps must not survive an X-flipped reference")
        self.assertEqual(pts[0].pos, (0.0, 0.0, 0.0))

    def test_finger_group_mismatch_refused(self):
        # 60596's own real finger snap (a door-frame comb), cloned with only
        # its own `group` changed and its `gender` (SNAP_FGR's own
        # genderOfs) flipped so the two combs WOULD interleave cleanly (a
        # direct probe of _snaps_match's own group line: with the same
        # gender the clone would also fail on the interleave test itself,
        # masking whether the group check is the thing doing the work).
        conn._cache.clear()
        a = next(c for c in conn.points("60596") if c.kind == "finger")
        b = dataclasses.replace(a, group="a-different-group",
                                 gender=("F" if a.gender == "M" else "M"))
        self.assertTrue(conn._fingers_interleave(a, b),
            "sanity: the clone should otherwise mesh")
        self.assertFalse(conn._snaps_match(a, b, 0.5),
            "a finger group mismatch must refuse the match even though it would otherwise mesh")

    def test_gen_group_mismatch_refused(self):
        # 14417's own real ball-joint snap, cloned with only its own `group`
        # changed and `gender` flipped (same reasoning as the finger case
        # above: an unflipped clone would also fail on the gender check).
        conn._cache.clear()
        a = next(c for c in conn.points("14417") if c.kind == "gen")
        b = dataclasses.replace(a, group="a-different-group",
                                 gender=("F" if a.gender == "M" else "M"))
        self.assertFalse(conn._snaps_match(a, b, 0.5),
            "a gen group mismatch must refuse the match even though gender/position/size all agree")



def _verified_map(name):
    """[(Conn, verified)] for `name`, with the part's own tube candidates
    passed through exactly as the release writer passes them."""
    tube = conn._derive_tube_conns(name, None)
    return [(c, conn.is_stud_system(c, tube)) for c in conn.points(name)]


class TestVerifiedMeansStudOrAntistud(unittest.TestCase):
    """the female
    fallback admits only a plain single-section anti-stud (caps=one, no
    slide, no group, not centred, R 6 or S 6 exactly, or S 16 exactly), and
    tube coincidence verifies only an R 6 (optionally followed by R 4)
    female. Negative controls are the report's own list, real parts."""

    def setUp(self):
        conn._cache.clear()

    def _females(self, name, pred):
        out = [(c, v) for (c, v) in _verified_map(name)
               if c.kind == "cyl" and c.gender == "F" and pred(c)]
        self.assertTrue(out, f"sanity: {name} should carry the shape under test")
        return out

    def _assert_none_verified(self, name, pred, what):
        for c, v in self._females(name, pred):
            self.assertFalse(v, f"{name}'s {what} {c.secs} at {c.pos} must not verify")

    def test_2351_crane_arm_hole_not_verified(self):
        self._assert_none_verified("2351", lambda c: c.slide, "Technic hole (slide)")

    def test_24505_gear_holes_not_verified(self):
        self._assert_none_verified("24505", lambda c: True, "gear hole")

    def test_2719_technic_plate_holes_not_verified(self):
        self._assert_none_verified("2719", lambda c: c.slide, "Technic hole")

    def test_389_technic_brick_hole_not_verified(self):
        self._assert_none_verified("389", lambda c: c.slide, "Technic hole")

    def test_18940_gear_rack_housing_not_verified(self):
        self._assert_none_verified("18940", lambda c: c.group, "grouped socket")

    def test_4066a_duplo_socket_not_verified(self):
        self._assert_none_verified("4066a", lambda c: c.secs[0][0] == "S", "Duplo S socket")

    def test_48201_quatro_socket_not_verified(self):
        self._assert_none_verified("48201", lambda c: True, "Quatro socket")

    def test_956_container_socket_not_verified(self):
        self._assert_none_verified("956", lambda c: c.secs[0][1] > 16.0, "container socket")

    def test_15526_arm_sockets_not_verified(self):
        self._assert_none_verified("15526", lambda c: abs(c.secs[0][1] - 5.0) < 0.01, "R 5 arm socket")

    def test_42608_r5_socket_not_verified(self):
        self._assert_none_verified("42608", lambda c: abs(c.secs[0][1] - 5.0) < 0.01, "R 5 socket")

    def test_6067_mast_socket_not_verified(self):
        self._assert_none_verified("6067", lambda c: c.group == "mast", "grouped S 16 socket")

    def test_3941_axle_bore_not_verified(self):
        self._assert_none_verified("3941", lambda c: any(s[0] == "A" for s in c.secs), "axle bore")

    def test_plain_antistuds_still_verified(self):
        # the positive side of the same rule: 3001's R 6, 3024's S 6, 3022's
        # and 3941's S 16 centre sockets, 85861's tube-coincident R 6 + R 4 (its two rows at its stud's foot). The row a
        # hand patch adds at the stud's tip, a bar standing in the open stud (R 4, 7 deep, y -4), is not a stud-system
        # row by provenance and rightly reads unverified: a bar there is checked by the engine, not by the stud rule.
        for name, pred in (("3001", lambda c: True), ("3024", lambda c: True),
                           ("3022", lambda c: c.secs[0][1] == 16.0),
                           ("3941", lambda c: c.secs == [("S", 16.0, 4.0)]),
                           ("85861", lambda c: c.pos[1] == 8)):
            for c, v in self._females(name, pred):
                self.assertTrue(v, f"{name}'s female {c.secs} at {c.pos} should verify")

    def test_tube_primitive_astud_sockets_stay_verified(self):
        # the tube primitives' own declaration (stud4o/stud4od/stud16,
        # id=aStud, caps=A): 3062b's socket (snap 1), 3941-family round
        # parts. Guard against the caps=one fallback swallowing them.
        c = conn.points("3062b")[1]
        self.assertEqual((c.id, c.caps, c.secs), ("aStud", "A", [("R", 6.0, 20.0)]))
        self.assertTrue(conn.is_stud_system(c, conn._derive_tube_conns("3062b", None)))

    def test_centre_socket_exception_is_system_16_only(self):
        # rules 1.2's 2x2-centre exception (a ruling): only an S
        # female of exactly 16 takes a stud-class male by the exception.
        self.assertTrue(conn._section_fit("S", 16.0, "R", 6.0))
        self.assertTrue(conn._section_fit("S", 16.0, "A", 6.0))
        for r in (10.0, 12.0, 24.0, 36.0):
            self.assertFalse(conn._section_fit("S", r, "R", 6.0), f"S {r} must not take a stud")
            self.assertFalse(conn._section_fit("S", r, "A", 6.0), f"S {r} must not take an axle")



class TestNoPhantomTubeInsideTopStuds(unittest.TestCase):
    """`stud17a.dat` ("Stud Open For Octagonal Parts", a top
    stud whose shadow file is `SNAP_INCL stud2a`) is not an underside tube.
    Deriving a tube female from it planted a verified phantom anti-stud
    inside each of 6032's and 6042's own top studs."""

    def setUp(self):
        conn._cache.clear()

    def test_stud17a_is_not_a_tube_primitive(self):
        self.assertNotIn("stud17a.dat", conn.TUBE_PRIMS)

    def _assert_no_derived_female_at_a_male(self, name):
        pts = conn.points(name)
        males = [c for c in pts if c.kind == "cyl" and c.gender == "M"]
        self.assertTrue(males, f"sanity: {name} has top studs")
        for f in pts:
            if f.kind != "cyl" or f.gender != "F" or f.source != "derived":
                continue
            for m in males:
                self.assertGreater(conn._dist(f.pos, m.pos), 0.5,
                    f"{name}: derived female at {f.pos} sits inside the male at {m.pos}")

    def test_6032_has_no_derived_female_inside_a_top_stud(self):
        self._assert_no_derived_female_at_a_male("6032")

    def test_6042_has_no_derived_female_inside_a_top_stud(self):
        self._assert_no_derived_female_at_a_male("6042")



def _rot_z_raw(deg):
    """A turn about Z built from cos/sin, keeping the raw float residue
    (cos 90 = 6.123233995736766e-17), the way a consumer building world
    matrices from quaternions does."""
    r = math.radians(deg)
    c, s = math.cos(r), math.sin(r)
    return (c, -s, 0.0, s, c, 0.0, 0.0, 0.0, 1.0)


class TestThresholdsCarryEpsilon(unittest.TestCase):
    """one epsilon at every threshold (EPS = 1e-6 LDU on lengths
    and radii, 1e-9 on cosines). Under a raw 90-degree frame a physical
    overlap of exactly 1.0 computes as 0.9999999999999996; it must still
    meet, and its 0.9 twin must still be refused."""

    def setUp(self):
        conn._cache.clear()

    def _meets(self, lift):
        from skridtvis.ldr_io import FlatPart
        R = _rot_z_raw(90.0)
        self.assertEqual(R[0], 6.123233995736766e-17)
        # 3024 on 3001's stud at local (-10, 0, 10), lifted `lift` above
        # flush (flush is y = -8; -Y is up): the stud spans y 0 to -4, the
        # 3024 anti-stud spans y (-8 - lift) + 8 up 4, so overlap = 4 - lift.
        local = (-10.0, -8.0 - lift, 10.0)
        off = ldraw._app(R, local)
        a = FlatPart(1, "3001.dat", "4", R, (0.0, 0.0, 0.0), "")
        b = FlatPart(2, "3024.dat", "4", R, off, "")
        return [(x, y) for x in conn.world(a) for y in conn.world(b)
                if conn._snaps_match(x, y, 0.5)]

    def test_one_ldu_overlap_meets_under_a_raw_turned_frame(self):
        self.assertEqual(len(self._meets(3.0)), 1)

    def test_point_nine_overlap_refused_under_a_raw_turned_frame(self):
        self.assertEqual(self._meets(3.1), [])

    def test_constants(self):
        self.assertEqual(conn._EPS_LEN, 1e-6)
        self.assertEqual(conn._EPS_COS, 1e-9)



class TestTieBreakAndPairFreedomByConstruction(ConnTestCase):
    """ties on overlap (within EPS) go to the female with the
    lower snap id, by construction (sorted candidates, clusters formed in
    snap-id order against their lowest-id member), not by a Python set's
    iteration order; part-pair freedom over coaxial edges that disagree
    takes the most constrained answer (locked over step90 over free)."""

    def _kept_3062b_female(self, n_pad):
        entries = [("4", I3, (0.0, 24.0, 0.0), "3024")]
        entries += [("4", I3, (1000.0 + 40.0 * i, 0.0, 0.0), "3024") for i in range(n_pad)]
        entries += [("4", I3, (0.0, 0.0, 0.0), "3062b")]
        m, parts = self._load(entries)
        conn._cache.clear()
        g = conn.graph(m, parts=parts)
        last = len(parts) - 1
        wl = conn.world(parts[last], model=m)
        return [next(q for q, c in enumerate(wl) if c == cj)
                for (i, j, _k, _ci, cj) in g.edges if (i, j) == (0, last)]

    def test_tie_goes_to_lower_snap_id_whatever_the_set_order(self):
        # 3062b's snap 1 (R 6 20) and snap 2 ([R 6 20, R 4 8]) are coaxial
        # and a stud pushed flush into the socket overlaps both by 4.0.
        # With 14 far-away padding plates before 3062b, the candidate set
        # iterates snap 2 first (found by search); the kept
        # female must still be snap 1.
        for n_pad in (0, 14, 30):
            self.assertEqual(self._kept_3062b_female(n_pad), [1], f"n_pad={n_pad}")

    def test_pair_freedom_most_constrained_over_coaxial_edges(self):
        # Two coaxial edges of one part pair, one step90 (axle in axle
        # hole), one free (axle in a round hole), built from real snaps:
        # the pair answer is step90 in either edge order.
        conn._cache.clear()
        axle = next(c for c in conn.points("3705") if c.kind == "cyl")
        ahole = next(c for c in conn.points("32054")
                     if c.kind == "cyl" and c.gender == "F" and c.secs[0][0] == "A")
        rhole = dataclasses.replace(ahole, secs=[("R", 6.0, ahole.secs[0][2])])
        self.assertEqual(conn.freedom(axle, ahole)["rotate"], "step90")
        self.assertEqual(conn.freedom(axle, rhole)["rotate"], "free")
        for order in ([ahole, rhole], [rhole, ahole]):
            g = conn.Graph([0, 1], [(0, 1, "cyl", axle, f) for f in order])
            self.assertEqual(g.freedom(0, 1)["rotate"], "step90", f"order {[f.secs for f in order]}")



class TestFingersFollowTheText(unittest.TestCase):
    """(ruling: the code changes to the text): two teeth of the
    same gender, either gender, overlapping by more than FGR_TOUCH refuse
    the pair; the combs meet when the summed opposite-gender tooth overlap
    is at least OVERLAP_MIN - EPS. Real finger snaps (60596's door-frame
    comb), cloned with only `seq`/`gender` changed."""

    def setUp(self):
        conn._cache.clear()
        self.base = next(c for c in conn.points("60596") if c.kind == "finger")

    def _comb(self, seq, gender):
        return dataclasses.replace(self.base, seq=tuple(seq), gender=gender)

    def test_female_teeth_overlapping_refuse(self):
        a, b = self._comb([10.0], "F"), self._comb([10.0], "F")
        self.assertFalse(conn._fingers_interleave(a, b))

    def test_exactly_one_ldu_opposite_gender_overlap_meets(self):
        a, b = self._comb([1.0], "M"), self._comb([1.0], "F")
        self.assertTrue(conn._fingers_interleave(a, b))

    def test_point_nine_opposite_gender_overlap_refused(self):
        a, b = self._comb([0.9], "M"), self._comb([0.9], "F")
        self.assertFalse(conn._fingers_interleave(a, b))

    def test_real_click_hinges_still_mesh(self):
        a = next(c for c in conn.points("60596") if c.kind == "finger")
        b = next(c for c in conn.points("60616a") if c.kind == "finger")
        self.assertTrue(conn._fingers_interleave(a, b))



class TestAxleRadiusAndCylGroup(unittest.TestCase):
    """an axle fits an axle hole only at its own radius
    (|r_m - r_f| <= RADIUS_TOL + EPS), and `group` is honoured for `cyl`
    and `clip` exactly as for gen and finger (two absent groups equal)."""

    def setUp(self):
        conn._cache.clear()

    def test_axle_radius_is_checked_in_an_axle_hole(self):
        self.assertTrue(conn._section_fit("A", 6.0, "A", 6.0))
        self.assertFalse(conn._section_fit("A", 9.0, "A", 6.0), "Technic axle in a Duplo A 9 hole")
        self.assertFalse(conn._section_fit("A", 10.0, "A", 6.0), "Technic axle in a driving ring's A 10")
        self.assertFalse(conn._section_fit("A", 6.0, "A", 4.0), "a train wheel's A 4 stub in an A 6 hole")

    def _stud_and_socket(self):
        stud = next(c for c in conn.points("3024") if c.gender == "M")
        sock = next(c for c in conn.points("3024") if c.gender == "F")
        # the socket brought onto the stud, flush (3024's socket sits at
        # local y 8, spanning 8 to 4; the stud spans 0 to -4)
        sock = dataclasses.replace(sock, pos=(0.0, 0.0, 0.0))
        return stud, sock

    def test_cyl_group_mismatch_refused(self):
        stud, sock = self._stud_and_socket()
        self.assertTrue(conn._snaps_match(stud, sock, 0.5), "sanity: ungrouped pair meets")
        self.assertFalse(conn._snaps_match(dataclasses.replace(stud, group="g1"), sock, 0.5))
        self.assertFalse(conn._snaps_match(stud, dataclasses.replace(sock, group="g1"), 0.5))
        self.assertTrue(conn._snaps_match(dataclasses.replace(stud, group="g1"),
                                          dataclasses.replace(sock, group="g1"), 0.5))

    def test_clip_group_mismatch_refused(self):
        bar = next(c for c in conn.points("4628") if c.kind == "cyl")
        clip = next(c for c in conn.points("4085c") if c.kind == "clip")
        clip = dataclasses.replace(clip, pos=bar.pos, R=bar.R)
        self.assertTrue(conn._snaps_match(bar, clip, 0.5), "sanity: ungrouped pair meets")
        self.assertFalse(conn._snaps_match(bar, dataclasses.replace(clip, group="g1"), 0.5))



class TestHandDeclaredStudsCoincidingWithAStudPrimitive(unittest.TestCase):
    """(first control, as ruled): a hand-declared male of exactly
    `R 6 4 caps=one` (no slide, no group, not centred) that coincides with
    a stud-family primitive placement in the part's own subfile tree is
    verified. Composite profiles are not verified (the format carries one
    `verified` per shape, not per section; see `is_stud_system`)."""

    def setUp(self):
        conn._cache.clear()

    def _v(self, name, idx):
        return dict(enumerate(v for (_c, v) in _verified_map_f8(name)))[idx]

    def test_3665a_second_top_stud(self):
        c = conn.points("3665a")[2]
        self.assertEqual((c.id, c.pos, c.secs), (None, (0.0, 0.0, -20.0), [("R", 6.0, 4.0)]))
        self.assertTrue(self._v("3665a", 2))

    def test_3660a_rear_studs(self):
        for i in (5, 6):
            self.assertTrue(self._v("3660a", i), f"3660a snap {i}")

    def test_925p0u_eight_studs(self):
        flags = [v for (c, v) in _verified_map_f8("925p0u") if c.gender == "M"]
        self.assertEqual(len(flags), 8)
        self.assertTrue(all(flags))

    def test_4215a_panel_end_studs_stay_unverified(self):
        # The negative side of the same control: 4215a's end studs at x
        # +-30 are drawn in s/4215as01.dat from generic primitives
        # (1-8cylo.dat, 1-8chrd.dat at (+-30, -4, 0), a truncated stud),
        # not a stud-family primitive, so nothing verifies them. Its two
        # middle studs (stud.dat at x +-10, id studC) are verified.
        for i in (9, 10):
            self.assertFalse(self._v("4215a", i), f"4215a snap {i}")
        for i in (3, 4):
            self.assertTrue(self._v("4215a", i), f"4215a snap {i}")

    def test_6032_top_studs(self):
        flags = [v for (c, v) in _verified_map_f8("6032") if c.gender == "M"]
        self.assertEqual(len(flags), 4)
        self.assertTrue(all(flags))

    def test_6141_composite_stud_profile_stays_unverified(self):
        c, v = _verified_map_f8("6141")[1]
        self.assertEqual(c.secs, [("R", 10.0, 3.0), ("R", 6.0, 4.0)])
        self.assertFalse(v)


def _verified_map_f8(name):
    tube = conn._derive_tube_conns(name, None)
    studs = conn._stud_placements(name, None)
    return [(c, conn.is_stud_system(c, tube, studs)) for c in conn.points(name)]


def _release_verified(name):
    """`verified` per snap id, exactly as the release computes it (with the
    part's own tube, stud-placement and hollow-stud-bore context)."""
    from skridtvis import conn_release
    part, _cov = conn_release.part_release_data(name)
    return [part["shapes"][sn[0]]["verified"] for sn in part["snaps"]]


def _near3(a, b, tol=1e-6):
    return all(abs(a[n] - b[n]) <= tol for n in range(3))


def _mat_t(M):
    return (M[0], M[3], M[6], M[1], M[4], M[7], M[2], M[5], M[8])


class Test011MissedContacts(ConnTestCase):
    """ "Toward 0.1.1":
    three real stud contacts 0.1.0 missed. CONTROLS fail on the code before the fix and pass
    here; GUARDS pass on both and exist to kill a mutant of the new code (each
    names the mutant it kills). Public LDraw parts only, placed by hand."""

    def setUp(self):
        super().setUp()
        conn._cache.clear()

    def _placed_edges(self, entries):
        m, parts = self._load(entries)
        g = conn.graph(m, parts=parts)
        out = []
        for (i, j, k, ci, cj) in g.edges:
            ids = []
            for idx, c in ((i, ci), (j, cj)):
                wc = conn.world(parts[idx], model=m)
                ids.append(next(n for n, w in enumerate(wc) if w == c))
            out.append((i, ids[0], j, ids[1], k, ci, cj))
        return parts, out

    # --- (1) 6141's top stud -------------------------------------------------

    def test_control_6141_derived_stud_on_its_stud_primitive(self):
        # 6141.dat line 27: stud.dat at the origin. Shadow line 11 folds the
        # stud into M [R 10 3, R 6 4]; 0.1.1 derives the stud on its own.
        pts = conn.points("6141")
        studs = [c for c in pts if c.gender == "M" and c.source == "derived"]
        self.assertEqual(len(studs), 1)
        s = studs[0]
        self.assertEqual(s.secs, [("R", 6.0, 4.0)])
        self.assertEqual(s.caps, "one")
        self.assertFalse(s.slide)
        self.assertTrue(_near3(s.pos, (0.0, 0.0, 0.0)))
        self.assertTrue(_near3(conn._axis(s.R), (0.0, -1.0, 0.0)))
        self.assertTrue(conn.is_stud_system(s))  # derived: verified without context

    def test_control_6141_family_carries_the_derived_stud(self):
        # a colour variant (3005741 -> 4073 -> 6141) and a shortcut that
        # contains 6141 (15391c02, the blaster with its projectile).
        for name in ("3005741", "15391c02"):
            derived = [c for c in conn.points(name) if c.gender == "M" and c.source == "derived"]
            self.assertEqual(len(derived), 1, name)
            self.assertTrue(conn.is_stud_system(derived[0]), name)

    def test_control_plate_on_6141_is_a_seat(self):
        # instr's own seat test: some edge of the pair has both snaps
        # stud-system, read with the bare call instr uses.
        _parts, edges = self._placed_edges([("4", I3, (0.0, 0.0, 0.0), "6141"),
                                            ("4", I3, (0.0, -8.0, 0.0), "3024")])
        self.assertTrue(edges)
        self.assertTrue(any(conn.is_stud_system(ci) and conn.is_stud_system(cj)
                            for (_i, _a, _j, _b, _k, ci, cj) in edges))

    def test_guard_6141_composite_itself_stays_unverified(self):
        self.assertFalse(_release_verified("6141")[1])

    def test_guard_centred_composite_gets_no_derived_stud(self):
        # kills: dropping `c.center` from the twin rule (4274's
        # [_L 6.25 2, R 6 16, R 8 2, R 6 4] is centred; its stud end sits
        # on a stud primitive, yet a Technic pin is never verified).
        self.assertFalse([c for c in conn.points("4274") if c.source == "derived"])
        self.assertFalse(any(_release_verified("4274")))

    def test_guard_longer_composites_get_no_derived_stud(self):
        # kills: dropping `len(c.secs) == 2`. A hilt (64567a, nine
        # sections), a bottle (95228, seven), a saucer (38799, three): each
        # has an R 6 4 section on a stud primitive, not established as a stud.
        for name in ("64567a", "95228", "38799"):
            self.assertFalse([c for c in conn.points(name)
                              if c.gender == "M" and c.source == "derived"], name)

    # --- (2) the hollow stud's bore (stud2a.dat) ----------------------------

    def test_control_87087_declared_bore_verified(self):
        # shadow line 9: F R 4 20 at (0,10,-14), the side stud's tip, axis +Z.
        c = conn.points("87087")[3]
        self.assertEqual(c.secs, [("R", 4.0, 20.0)])
        self.assertTrue(_near3(c.pos, (0.0, 10.0, -14.0)))
        self.assertTrue(_release_verified("87087")[3])

    def test_guard_87087_gets_no_second_bore(self):
        # kills: deriving a bore where the part declares one.
        self.assertEqual(len(conn.points("87087")), 4)
        self.assertFalse([c for c in conn.points("87087") if c.source == "derived"])

    def test_control_pin_in_87087_side_stud_both_verified(self):
        # 3710's middle pin into the side stud (a seat a model lost,
        # rebuilt on public parts): the edge's two snaps are verified as the
        # release computes them.
        parts, edges = self._placed_edges([("4", I3, (0.0, 0.0, 0.0), "87087"),
                                           ("4", _rot_x(90.0), (0.0, 10.0, -18.0), "3710")])
        self.assertEqual([(a, b) for (_i, a, _j, b, _k, _ci, _cj) in edges], [(3, 1)])
        self.assertTrue(_release_verified("87087")[3])
        self.assertTrue(_release_verified("3710")[1])

    def test_control_2453a_derived_bore(self):
        # 2453a.dat line 39: stud2a.dat at the origin, no bore declared.
        pts = conn.points("2453a")
        bores = [c for c in pts if c.gender == "F" and c.source == "derived"]
        self.assertEqual(len(bores), 1)
        b = bores[0]
        self.assertEqual(b.secs, [("R", 4.0, 4.0)])
        # CHANGED ("caps tells the truth"; the
        # 831 derived bores open at their far end are relabelled): 2453a's
        # bore runs on into the brick's hollow body, nothing within 6 LDU
        # past its 4 (was: "one"). Same strength, the ruled value.
        self.assertEqual(b.caps, "none")
        self.assertTrue(_near3(b.pos, (0.0, -4.0, 0.0)))  # the tip, as stud2.dat's own
        self.assertTrue(_near3(conn._axis(b.R), (0.0, 1.0, 0.0)))  # into the stud
        self.assertTrue(conn.is_stud_system(b))

    def test_control_scaled_stud2a_bore_spans_the_primitive(self):
        # s/2341s01.dat lines 46 and 49: stud2a at (0,4,+-20), Y scale 2,
        # spanning y 4 to -4; 2341's studs (shadow) sit at y 0, on that span.
        bores = sorted((c for c in conn.points("2341") if c.source == "derived"),
                       key=lambda c: c.pos[2])
        self.assertEqual(len(bores), 2)
        for b, z in zip(bores, (-20.0, 20.0)):
            self.assertEqual(b.secs, [("R", 4.0, 8.0)])
            self.assertTrue(_near3(b.pos, (0.0, -4.0, z)))

    def test_control_pin_in_derived_bore_is_a_seat(self):
        _parts, edges = self._placed_edges([("4", I3, (0.0, 0.0, 0.0), "2453a"),
                                            ("4", I3, (0.0, -8.0, 0.0), "3710")])
        self.assertEqual(len(edges), 1)
        _i, a, _j, b, _k, ci, cj = edges[0]
        self.assertEqual((a, b), (2, 1))
        self.assertTrue(conn.is_stud_system(ci) and conn.is_stud_system(cj))

    def test_guard_no_bore_where_the_stud_is_not_a_stud(self):
        # kills: dropping the verified-stud condition. 4274's stud end is a
        # stud2a.dat, but its shadow folds it into the pin's composite.
        self.assertEqual(conn.stud2a_bore_outcomes("4274"), ["no_stud"])

    def test_guard_no_bore_under_a_stud_that_ships_no_stud(self):
        # kills: dropping the verified-stud condition where nothing covers
        # the bore. 3536's four top studs are stud2a.dat scaled 1.25 in Y;
        # stud2a's own male states no `scale`, so it does not survive the
        # scaled reference and 3536's shadow declares none: no stud, no
        # bore (the missing studs themselves are outside 0.1.1).
        self.assertEqual(conn.stud2a_bore_outcomes("3536"), ["no_stud"] * 4)
        self.assertFalse([c for c in conn.points("3536") if c.source == "derived" and c.gender == "F"
                          and c.secs[0][1] == 4.0])

    def test_guard_no_bore_in_a_filled_stud(self):
        # kills: dropping `_bore_filled`. 79435's stud holds its own M R 4 4.
        self.assertIn("filled", conn.stud2a_bore_outcomes("79435"))
        self.assertFalse([c for c in conn.points("79435") if c.source == "derived"])

    def test_guard_bore_declared_from_the_base_not_read(self):
        # kills: loosening the tip test of `_coincides_with_bore`. 3665a's
        # rear stud declares F R 4 4 caps A at its base, (0,0,-20), the
        # position of its own verified stud (snap 2): rules.md 1.7 refuses
        # a verified female there, and no second bore is derived.
        flags = _release_verified("3665a")
        pts = conn.points("3665a")
        self.assertEqual(pts[3].secs, [("R", 4.0, 4.0)])
        self.assertTrue(_near3(pts[3].pos, pts[2].pos))
        self.assertFalse(flags[3])
        self.assertTrue(flags[2])
        self.assertFalse([c for c in pts if c.source == "derived"])

    def test_guard_blind_bore_declared_from_below_not_read(self):
        # kills: loosening the tip test of `_coincides_with_bore` for a
        # blind bore. 3754 (Brick 1 x 6 x 5): its shadow declares F R 4 124
        # caps one from the underside, y 120, grid C 6 1 20 0, up to the
        # top studs' tips at y -4. Three of its six top studs are stud2a.dat
        # (x -30, 10, 50): each long bore there is coaxial with an open bore
        # and overlaps it, but its mouth is not the stud's.
        pts = conn.points("3754")
        flags = _release_verified("3754")
        self.assertEqual(sorted(o[0] for (o, _M) in conn._stud2a_placements("3754")), [-30.0, 10.0, 50.0])
        long_bores = [n for n, c in enumerate(pts) if c.gender == "F" and c.secs == [("R", 4.0, 124.0)]]
        self.assertEqual(len(long_bores), 6)
        for n in long_bores:
            self.assertEqual(pts[n].caps, "one")
            self.assertAlmostEqual(pts[n].pos[1], 120.0)
            self.assertFalse(flags[n])
        self.assertEqual(conn.stud2a_bore_outcomes("3754"), ["covered"] * 3)

    def test_guard_through_bore_not_read_as_bore(self):
        # kills: dropping `c.caps == "one"`. 89678 (Technic Pin 1/2 with
        # Friction) declares F R 4 24 caps none at its stud's tip, on through
        # the pin's core to the shaft end: a verified male could enter that
        # far end. Its stud (M R 6 4, studO) stays verified, as in 0.1.0.
        pts = conn.points("89678")
        flags = _release_verified("89678")
        self.assertEqual((pts[2].secs, pts[2].caps), ([("R", 4.0, 24.0)], "none"))
        self.assertTrue(_near3(pts[2].pos, (4.0, 0.0, 0.0)))
        self.assertFalse(flags[2])
        self.assertTrue(flags[1])
        self.assertEqual(conn.stud2a_bore_outcomes("89678"), ["covered"])
        # the same declaration, blind, is read as the bore
        bore = conn._stud2a_bores("89678")
        self.assertTrue(conn.is_stud_system(dataclasses.replace(pts[2], caps="one"), (), (), bore))

    def test_guard_centred_through_hole_not_read_as_bore(self):
        # kills: dropping `not c.center` from the declared-bore reading.
        # 4733's side studs sit on R 4 28 centred through-holes.
        pts = conn.points("4733")
        flags = _release_verified("4733")
        holes = [n for n, c in enumerate(pts) if c.gender == "F" and c.center]
        self.assertEqual(len(holes), 2)
        for n in holes:
            self.assertFalse(flags[n])
        self.assertEqual(set(conn.stud2a_bore_outcomes("4733")), {"covered"})

    # --- (3) 4070, the headlight brick --------------------------------------

    def test_control_4070_back_opening_derived_before_its_composite(self):
        pts = conn.points("4070")
        self.assertEqual(len(pts), 5)
        twin, comp = pts[3], pts[4]
        self.assertEqual(twin.source, "derived")
        self.assertEqual(twin.secs, [("S", 6.0, 12.0)])
        self.assertEqual(twin.caps, "one")
        self.assertFalse(twin.slide or twin.center)
        self.assertTrue(_near3(twin.pos, (0.0, 10.0, 10.0)))
        self.assertTrue(_near3(conn._axis(twin.R), (0.0, 0.0, -1.0)))
        self.assertEqual(comp.secs, [("R", 4.0, 8.0), ("S", 6.0, 12.0)])
        flags = _release_verified("4070")
        self.assertTrue(flags[3])
        self.assertFalse(flags[4])

    def test_control_stud_in_4070_back_opening_edge_is_the_derived_snap(self):
        # kills (as well): appending the twin instead of inserting it before
        # the composite; the tie then goes to the composite.
        _parts, edges = self._placed_edges([
            ("4", I3, (0.0, 0.0, 0.0), "4070"),
            ("4", (-1.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0, 1.0, 0.0), (0.0, 10.0, 10.0), "15573")])
        self.assertEqual(len(edges), 1)
        _i, a, _j, b, _k, ci, cj = edges[0]
        self.assertEqual((a, b), (3, 0))
        self.assertTrue(conn.is_stud_system(ci) and conn.is_stud_system(cj))

    def test_guard_4070_front_bore_stays_unverified(self):
        # the front hollow stud's bore lies in the composite's R 4 8: covered,
        # not derived, not verified (a known limitation, named).
        self.assertEqual(conn.stud2a_bore_outcomes("4070"), ["covered"])

    def test_guard_section_twin_matches_the_exact_shape_only(self):
        # kills: loosening `_section_twin_spec` (center, slide, caps). 15071
        # and 15411 declare [R 4 8, S 6 12] NOT centred; not hand-checked.
        for name in ("15071", "15411"):
            self.assertFalse([c for c in conn.points(name)
                              if c.source == "derived" and c.secs and c.secs[0][0] == "S"], name)

    # --- synthetic units: clauses no library part decides today -------------

    def _twin_fixture(self, secs, center=False, extra=()):
        # a composite male along -Y from (0,3,0) whose LAST section is meant
        # to sit on a stud primitive placed at the origin (height 4, radius 6)
        comp = conn.Conn("cyl", "M", (0.0, 3.0, 0.0), I3, list(secs), "none", None, True,
                         None, "shadow", None, center)
        places = [((0.0, 0.0, 0.0), (0.0, -1.0, 0.0), 4.0, 6.0)]
        return conn._composite_stud_twins([comp] + list(extra), places, ())

    def test_unit_twin_rule_two_sections_not_centred(self):
        twins = self._twin_fixture([("R", 10.0, 3.0), ("R", 6.0, 4.0)])
        self.assertEqual(len(twins), 1)
        self.assertEqual(twins[0].secs, [("R", 6.0, 4.0)])
        self.assertTrue(_near3(twins[0].pos, (0.0, 0.0, 0.0)))

    def test_unit_twin_rule_refuses_a_centred_composite(self):
        # kills: dropping `c.center`. [R 2 4, R 6 4] along -Y: not centred
        # from (0,4,0), or centred on the origin, both put the R 6 section
        # on y 0 to -4, exactly the stud primitive. Only the first twins.
        places = [((0.0, 0.0, 0.0), (0.0, -1.0, 0.0), 4.0, 6.0)]
        secs = [("R", 2.0, 4.0), ("R", 6.0, 4.0)]
        straight = conn.Conn("cyl", "M", (0.0, 4.0, 0.0), I3, secs, "none", None, False,
                             None, "shadow", None, False)
        centred = dataclasses.replace(straight, pos=(0.0, 0.0, 0.0), center=True)
        for c in (straight, centred):
            _v, _r, lo, hi = conn._project_intervals(c, (0.0, 0.0, 0.0), (0.0, -1.0, 0.0))[1]
            self.assertTrue(abs(lo) < 1e-9 and abs(hi - 4.0) < 1e-9)
        self.assertEqual(len(conn._composite_stud_twins([straight], places, ())), 1)
        self.assertEqual(conn._composite_stud_twins([centred], places, ()), [])

    def test_unit_twin_rule_refuses_three_sections(self):
        # kills: dropping `len(c.secs) == 2`: [R 10 3, R 6 4, R 4 20], the
        # second section on the stud, a bar beyond it (a stud-ended bar).
        comp = conn.Conn("cyl", "M", (0.0, 3.0, 0.0), I3,
                         [("R", 10.0, 3.0), ("R", 6.0, 4.0), ("R", 4.0, 20.0)],
                         "none", None, True, None, "shadow", None, False)
        places = [((0.0, 0.0, 0.0), (0.0, -1.0, 0.0), 4.0, 6.0)]
        self.assertEqual(conn._composite_stud_twins([comp], places, ()), [])

    def test_unit_twin_rule_needs_no_verified_stud_there(self):
        # kills: dropping the "no verified male there yet" condition.
        stud = conn.Conn("cyl", "M", (0.0, 0.0, 0.0), I3, [("R", 6.0, 4.0)], "one", None, False,
                         "studC", "shadow", None, False)
        self.assertEqual(self._twin_fixture([("R", 10.0, 3.0), ("R", 6.0, 4.0)], extra=[stud]), [])

    def test_unit_centred_female_at_the_mouth_not_read_as_bore(self):
        # kills: dropping `not c.center` from the declared-bore reading (no
        # library part has a centred R 4 at a bore's mouth today).
        bore = next(c for c in conn.points("2453a") if c.source == "derived")
        # CHANGED earlier, the fixture only, and again earlier by
        # a decision (the fixture states the caps its geometry has):
        # 2453a's bore is open into the brick's hollow body, so the declared
        # bore here is caps "none", and no longer than its 4-deep stud so the
        # through-bore rule admits it and the test still bites the `center`
        # gate (was: R 4 8, caps "one"). The assertions are unchanged.
        plain = dataclasses.replace(bore, source="shadow", secs=[("R", 4.0, 4.0)], caps="none")
        self.assertTrue(conn.is_stud_system(plain, (), (), [bore]))
        self.assertFalse(conn.is_stud_system(dataclasses.replace(plain, center=True), (), (), [bore]))

    def test_unit_scaled_across_stud2a_gets_no_bore(self):
        # kills: dropping the X/Z scale gate of `_stud2a_bore_candidates`.
        orig = conn._stud2a_placements
        try:
            conn._stud2a_placements = lambda _n, _m=None: [((0.0, 0.0, 0.0),
                                                             (1.5, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.5))]
            self.assertEqual(conn._stud2a_bore_candidates("x"), [])
            conn._stud2a_placements = lambda _n, _m=None: [((0.0, 0.0, 0.0), I3)]
            self.assertEqual(len(conn._stud2a_bore_candidates("x")), 1)
        finally:
            conn._stud2a_placements = orig

    # --- the four false seats the merge removed stay refused ----------------

    def _seat_pair(self, fem_part, fem_idx, male_part, male_idx):
        """The female part at the origin; the male part placed so its male
        snap's frame is the female snap's frame exactly (a full insertion)."""
        f = conn.points(fem_part)[fem_idx]
        mc = conn.points(male_part)[male_idx]
        Q = ldraw._mul(f.R, _mat_t(mc.R))
        qp = ldraw._app(Q, mc.pos)
        t = tuple(f.pos[n] - qp[n] for n in range(3))
        return [("4", I3, (0.0, 0.0, 0.0), fem_part), ("4", Q, t, male_part)]

    def test_guard_minifig_false_seats_stay_refused(self):
        # the verification notes: arms 3818/3819 in torso
        # 973, hips 3815b in 973, the neck of 973 in head 3626bp84 were
        # stud seats the old code accepted; they are not stud contacts.
        # Each pair still MEETS (so the guard is not vacuous) and no edge has
        # both snaps verified, as the release computes them, nor by the bare
        # call instr uses. Kills: reading a male's last R 6 section as a stud.
        cases = [("973", 1, "3818", 0), ("973", 0, "3819", 0),
                 ("973", 4, "3815b", 0), ("3626bp84", 1, "973", 2)]
        for (fp, fi, mp, mi) in cases:
            parts, edges = self._placed_edges(self._seat_pair(fp, fi, mp, mi))
            cyl = [e for e in edges if e[4] == "cyl"]
            self.assertTrue(cyl, (fp, mp))
            fv, mv = _release_verified(fp), _release_verified(mp)
            for (i, a, j, b, _k, ci, cj) in cyl:
                fa = (fv if parts[i].part.lower().startswith(fp) else mv)[a]
                fb = (fv if parts[j].part.lower().startswith(fp) else mv)[b]
                self.assertFalse(fa and fb, (fp, mp, a, b))
                self.assertFalse(conn.is_stud_system(ci) and conn.is_stud_system(cj), (fp, mp))



class TestBoresReadOffGeometry(ConnTestCase):
    """A hollow-stud
    bore is read off the part's full geometry, not off its snaps, ships
    its measured depth and a truthful `caps`; the stud it sits in
    must be one the part states; SECTION_TWINS is keyed by part; the
    verifier's eight surviving mutants are bitten. CONTROLS fail on the code before the fix; MUTANT tests name the mutant they kill. Public LDraw parts, or
    synthetic Conns."""

    def setUp(self):
        super().setUp()
        conn._cache.clear()

    def _bores(self, name):
        pts = conn.points(name)
        flags = _release_verified(name)
        return [(n, c, flags[n]) for n, c in enumerate(pts)
                if c.kind == "cyl" and c.gender == "F" and len(c.secs) == 1
                and abs(c.secs[0][1] - 4.0) <= 0.01]

    # --- the part's own geometry fills the bore -------------------------

    def test_control_189c01_contact_tubes_fill_both_bores(self):
        # 189.dat lines 55 and 62 place the hollow studs; u9067.dat, the
        # metal contact tube (R 3 to R 4), runs through each from y 5 to -23.
        # Its shadow snap is declared from the tip outward, so the old fill
        # check (males only) missed it. The earlier code derived and verified both.
        self.assertEqual(conn.stud2a_bore_outcomes("189c01"), ["blocked", "blocked"])
        for (_n, c, v) in self._bores("189c01"):
            if abs(abs(c.pos[2]) - 10.0) < 0.01 and abs(c.pos[0] + 10.0) < 0.01:
                self.assertFalse(v, c)
        self.assertFalse([c for c in conn.points("189c01")
                          if c.source == "derived" and c.gender == "F" and c.secs[0][1] == 4.0])

    def test_control_30346_and_71613_lens_fills_the_front_bore(self):
        # 30346.dat line 178 places the front hollow stud, line 180 a
        # trans-clear 4-8sphe.dat (radius 4, centre z -125) that fills it and
        # carries no snap at all. 71613 is the shortcut that includes 30346.
        for name in ("30346", "71613"):
            self.assertEqual(conn.stud2a_bore_outcomes(name), ["blocked"], name)
            for (_n, c, v) in self._bores(name):
                if conn._dist(c.pos, (0.0, 10.0, -128.0)) < 0.01:
                    self.assertFalse(v, (name, c))

    def test_control_declared_studO_bores_filled_by_a_lens_or_disc(self):
        # v0.1.0 false verifieds, found by the same measurement: 32341.dat
        # line 15 puts a 4-8sphe.dat lens (Y -2) in its stud2.dat at
        # (-30, 0, -30); 22011 includes 32341; 32104.dat lines 34 to 44 put
        # trans-clear 4-4disc.dat at y 4 and 4.2 in four stud2.dat bores.
        for name, ids in (("32341", [3]), ("22011", [3]), ("32104", [29, 31, 33, 35])):
            got = {n: (c, v) for (n, c, v) in self._bores(name)}
            for n in ids:
                c, v = got[n]
                self.assertEqual((c.id, c.secs), ("studO", [("R", 4.0, 4.0)]), (name, n))
                self.assertFalse(v, (name, n))
                self.assertFalse(conn.is_stud_system(c), (name, n))  # the bare call too

    # --- the shipped depth is the measured one ---------------------------

    def test_control_11203_stopper_ring_bounds_the_declared_bore(self):
        # s/11203s01.dat puts stud2s2e.dat ("Open Stud Extension with 0.5 LDU
        # Inner Stopper Ring", inner radius 3.5) under each stud2a: the bore
        # narrows at depth 4. Declared R 4 8; ships R 4 4, verified.
        bores = self._bores("11203")
        self.assertEqual(len(bores), 4)
        for (_n, c, v) in bores:
            self.assertEqual(c.secs, [("R", 4.0, 4.0)])
            self.assertEqual(c.caps, "one")
            self.assertTrue(v)

    def test_control_2336_tube_walls_bound_the_long_bores(self):
        # s/2336s01.dat lines 31 to 36: the underside tubes (4-4cyli radius 8
        # at z -20 and -40) cross the side studs' bores at z -50 and -30:
        # R 4 23 and R 4 60 ship R 4 19.45 (the tube's 16-gon face comes
        # within 3.6 of the axis at x -4.55); the R 4 20 bores are clear.
        lens = sorted(round(c.secs[0][2], 2) for (_n, c, v) in self._bores("2336") if v)
        self.assertEqual(lens, [19.45] * 8 + [20.0] * 2)

    # --- caps tells the truth, and one through-bore rule ----------------

    def test_guard_blind_derived_bore_says_one(self):
        # kills reading `caps` only up to the bore's end (BORE_FAR_LEN 6 to
        # 0): 2341's derived R 4 8 bores close 2.4 LDU past their end, and
        # say caps one.
        for (_n, c, v) in self._bores("2341"):
            self.assertEqual((c.source, c.caps, v), ("derived", "one", True))

    def test_control_declared_studO_bore_open_below_says_none(self):
        # s/47117s01's four stud2.dat bores run on, open, into the part:
        # relabelled caps none, still verified (no longer than their stud).
        bores = self._bores("s/47117s01")
        self.assertEqual(len(bores), 4)
        for (_n, c, v) in bores:
            self.assertEqual((c.id, c.caps, v), ("studO", "none", True))

    def test_control_through_bore_past_its_stud_is_refused(self):
        # 47990 (Brick 4 x 3 skull relief): declared F R 4 8 caps one at its
        # two side studs' tips; the bore is open past 8 and runs 4 LDU past
        # its 4-deep stud. The earlier code read it as blind and verified it.
        got = {n: (c, v) for (n, c, v) in self._bores("47990")}
        for n in (7, 8):
            c, v = got[n]
            self.assertEqual(c.secs, [("R", 4.0, 8.0)])
            self.assertFalse(v, n)
        self.assertEqual(conn.stud2a_bore_outcomes("47990"), ["covered", "covered"])

    def test_guard_3661_through_bore_refused(self):
        # kills dropping the through-bore rule: 3661's declared R 4 7 is open
        # at its far end and runs 3 LDU past its 4-deep stud.
        got = {n: (c, v) for (n, c, v) in self._bores("3661")}
        c, v = got[4]
        self.assertEqual((c.secs, c.caps, v), ([("R", 4.0, 7.0)], "none", False))

    # --- the bore's stud must be one the part states --------------------

    def test_control_60636_family_labelled_no_stud(self):
        # the stud is a fallback-derived stud (the shadow gives the part
        # nothing); the earlier code fell through to "covered", though nothing covers it.
        for name in ("60636", "60636p03", "s/60636s01"):
            self.assertEqual(conn.stud2a_bore_outcomes(name), ["no_stud"], name)
        for name in ("s/2557s01", "s/6051s01"):
            self.assertEqual(set(conn.stud2a_bore_outcomes(name)), {"no_stud"}, name)

    # --- SECTION_TWINS keyed by part --------------------------------------

    def test_control_same_profile_other_part_gets_no_twin(self):
        # A synthetic look-alike under its OWN geometry: a copy of 4070.dat
        # named zz4070.dat (in this test's temp folder) with 4070's shadow:
        # the identical composite, but its geometry file is not one the
        # entry names. The earlier code, keyed by profile, gave it a verified S 6 12.
        # (key by the resolved geometry
        # file; a look-alike with its own geometry gets no twin.)
        real4070 = self._path("zz4070.dat")
        shutil.copyfile(ldraw._find("4070.dat"), real4070)
        shadow4070 = conn._shadow_path("4070.dat")
        orig_resolve, orig_shadow = conn._resolve_path, conn._shadow_path

        def resolve(name, model):
            if name.lower() in ("zz4070.dat",):
                return real4070
            return orig_resolve(name, model)

        def shadow(name):
            if name.lower() == "zz4070.dat":
                return shadow4070
            return orig_shadow(name)
        conn._resolve_path, conn._shadow_path = resolve, shadow
        try:
            conn._cache.clear()
            pts = conn.points("zz4070")
            comp = [c for c in pts if c.gender == "F" and len(c.secs) == 2]
            self.assertEqual(len(comp), 1)  # the composite is there
            self.assertFalse([c for c in pts if c.source == "derived" and c.secs[0][0] == "S"])
        finally:
            conn._resolve_path, conn._shadow_path = orig_resolve, orig_shadow
            conn._cache.clear()
        self.assertEqual(conn.points("4070")[3].secs, [("S", 6.0, 12.0)])

    def test_control_alias_of_4070_inherits_the_twin(self):
        # a scope decision (aliases): a part whose file
        # only points at 4070.dat (one type-1 line, identity placement)
        # inherits the twin: the aliases 30069 and 35388, the colour variants
        # 407026 and 4211044. The earlier code, keyed by eight names, gave the aliases
        # none.
        for name in ("30069", "35388", "407026", "4211044"):
            pts = conn.points(name)
            self.assertEqual(pts[3].secs, [("S", 6.0, 12.0)], name)
            self.assertEqual(pts[3].source, "derived", name)
            self.assertEqual(pts[4].secs, [("R", 4.0, 8.0), ("S", 6.0, 12.0)], name)
            self.assertEqual(conn._geometry_file(name), "4070", name)

    def test_guard_turned_placement_of_4070_is_its_own_geometry(self):
        # kills following a single type-1 line whatever its placement: a
        # synthetic file holding only 4070.dat turned 90 degrees about Y is not
        # an alias of 4070 (its geometry differs by the turn), so it gets no
        # twin, though it inherits the composite.
        path = self._path("zz4070r.dat")
        with open(path, "w", encoding="utf-8") as f:
            f.write("0 test\n1 16 0 0 0 0 0 1 0 1 0 -1 0 0 4070.dat\n")
        orig = conn._resolve_path
        conn._resolve_path = lambda n, m: path if n.lower() == "zz4070r.dat" else orig(n, m)
        try:
            conn._cache.clear()
            self.assertEqual(conn._geometry_file("zz4070r"), "zz4070r")
            pts = conn.points("zz4070r")
            self.assertTrue([c for c in pts if c.gender == "F" and len(c.secs) == 2])
            self.assertFalse([c for c in pts if c.source == "derived" and c.secs[0][0] == "S"])
        finally:
            conn._resolve_path = orig
            conn._cache.clear()

    # --- the verifier's surviving mutants --------------------------------

    def test_mutant_V4_bore_stud_must_be_verified(self):
        # guards against a change where any male on the axis counts as the bore's stud: 6260's
        # stud2a at the origin carries no verified male; the F R 4 15 at
        # (0,-15,0) stays unverified, in 6260 and in the shortcut 6260c01
        # (whose other stud2a, at y -24, is a real verified bore).
        self.assertEqual(conn.stud2a_bore_outcomes("6260"), ["no_stud"])
        self.assertEqual(conn.stud2a_bore_outcomes("6260c01"), ["declared", "no_stud"])
        for name in ("6260", "6260c01"):
            long_bores = [(c, v) for (_n, c, v) in self._bores(name) if c.secs == [("R", 4.0, 15.0)]]
            self.assertEqual(len(long_bores), 1, name)
            self.assertFalse(long_bores[0][1], name)

    def test_mutant_V8_declared_bore_radius(self):
        # guards against a change where the declared bore's radius test dropped: 501a declares
        # F R 3.5 26 at its two stud2a mouths, (+-10, 12, 90), pointing in:
        # not R 4, so not read as the bore, and unverified.
        pts = conn.points("501a")
        flags = _release_verified("501a")
        for n in (19, 20):
            self.assertEqual(pts[n].secs, [("R", 3.5, 26.0)])
            self.assertFalse(flags[n], n)
        self.assertEqual(conn.stud2a_bore_outcomes("501a"), ["covered", "covered"])

    def _stud_case(self, male_axis_down=False):
        # a stud2a-like placement at the origin, stud along -Y (tip at y -4)
        R = (1.0, 0.0, 0.0, 0.0, -1.0, 0.0, 0.0, 0.0, -1.0) if male_axis_down else I3
        return conn.Conn("cyl", "M", (0.0, 0.0, 0.0), R, [("R", 6.0, 4.0)], "one", None, False,
                         "studO", "shadow", None, False)

    def test_mutant_V5_bore_stud_axis_direction(self):
        # guards against a change where the stud may point either way: a verified-id male on the
        # axis line pointing INTO the part is not the stud of this bore.
        up = self._stud_case()
        down = self._stud_case(male_axis_down=True)
        axis = (0.0, -1.0, 0.0)
        self.assertTrue(conn._is_verified_stud_at([up], (0.0, 0.0, 0.0), axis, 4.0, (), ()))
        self.assertFalse(conn._is_verified_stud_at([down], (0.0, 0.0, 0.0), axis, 4.0, (), ()))

    def _mouth_bore(self):
        # the bore `stud2.dat` declares for a stud at the origin: mouth (0,-4,0), axis +Y
        return conn.Conn("cyl", "F", (0.0, -4.0, 0.0), (1.0, 0.0, 0.0, 0.0, -1.0, 0.0, 0.0, 0.0, -1.0),
                         [("R", 4.0, 4.0)], "one", None, False, None, "derived", None, False)

    def test_mutant_V6_declared_bore_axis_direction(self):
        # guards against a change where no axis-direction test: a declared R 4 at the mouth
        # pointing OUT of the stud is not the stud's bore.
        b = self._mouth_bore()
        inward = dataclasses.replace(b, source="shadow")
        outward = dataclasses.replace(b, source="shadow", R=I3)
        self.assertTrue(conn.is_stud_system(inward, (), (), [b]))
        self.assertFalse(conn.is_stud_system(outward, (), (), [b]))

    def test_mutant_V7_declared_bore_tip_tolerance(self):
        # guards against a change where tip tolerance 0.01 widened: a declared R 4 one LDU
        # inside the stud, not at its mouth, is not read as the bore.
        b = self._mouth_bore()
        at = dataclasses.replace(b, source="shadow")
        inside = dataclasses.replace(b, source="shadow", pos=(0.0, -3.0, 0.0))
        near = dataclasses.replace(b, source="shadow", pos=(0.0, -3.995, 0.0))
        self.assertTrue(conn.is_stud_system(at, (), (), [b]))
        self.assertTrue(conn.is_stud_system(near, (), (), [b]))
        self.assertFalse(conn.is_stud_system(inside, (), (), [b]))

    def test_unit_context_path_follows_the_through_bore_rule(self):
        # kills dropping the through-bore clause from `is_stud_system`'s
        # context path (a Conn with no measured verdict): open at its far
        # end, it is the bore only when no longer than the open bore it sits
        # in; blind, at any length.
        b = self._mouth_bore()
        mk = lambda caps, ln: dataclasses.replace(b, source="shadow", caps=caps, secs=[("R", 4.0, ln)])
        self.assertTrue(conn.is_stud_system(mk("none", 4.0), (), (), [b]))
        self.assertFalse(conn.is_stud_system(mk("none", 8.0), (), (), [b]))
        self.assertTrue(conn.is_stud_system(mk("one", 8.0), (), (), [b]))

    def _twin(self, secs, plen=4.0):
        comp = conn.Conn("cyl", "M", (0.0, 3.0, 0.0), I3, list(secs), "none", None, True,
                         None, "shadow", None, False)
        places = [((0.0, 0.0, 0.0), (0.0, -1.0, 0.0), plen, 6.0)]
        return conn._composite_stud_twins([comp], places, ())

    def test_mutant_V9_twin_second_section_radius(self):
        # guards against a change where: [R 10 3, R 5 4] on a stud primitive is no stud.
        self.assertEqual(len(self._twin([("R", 10.0, 3.0), ("R", 6.0, 4.0)])), 1)
        self.assertEqual(self._twin([("R", 10.0, 3.0), ("R", 5.0, 4.0)]), [])

    def test_mutant_V10_twin_placement_height(self):
        # guards against a change where: a stud primitive placement of height 8 (Y scale 2) is
        # not the 4-high stud the derived R 6 4 claims, even under a
        # composite whose second section spans it exactly.
        self.assertEqual(self._twin([("R", 10.0, 3.0), ("R", 6.0, 8.0)], plen=8.0), [])

    def test_mutant_V11_twin_span_both_ends(self):
        # guards against a change where span checked at the base only: [R 10 3, R 6 5] starts
        # on the stud's base but runs 1 LDU past its tip.
        self.assertEqual(self._twin([("R", 10.0, 3.0), ("R", 6.0, 5.0)]), [])

    # --- the measurement itself, units -----------------------------------------

    def test_unit_blocked_depth_exact_on_a_disc(self):
        # a square plate across the axis at depth 2.5, and one wall-like
        # triangle at radius 3.7 that must not count
        disc = [(-5.0, 2.5, -5.0, 5.0, 2.5, -5.0, 5.0, 2.5, 5.0)]
        wall = [(3.7, 0.0, -1.0, 3.7, 9.0, -1.0, 3.7, 0.0, 1.0)]
        axis = (0.0, 1.0, 0.0)
        self.assertAlmostEqual(conn._bore_blocked_depth(disc + wall, (0.0, 0.0, 0.0), axis, 10.0), 2.5,
                               places=6)
        self.assertIsNone(conn._bore_blocked_depth(wall, (0.0, 0.0, 0.0), axis, 10.0))
        # a slanted triangle reaching the probe radius at depth 3
        slant = [(3.6, 3.0, -1.0, 3.6, 3.0, 1.0, 0.0, 8.0, 0.0)]
        d = conn._bore_blocked_depth(slant, (0.0, 0.0, 0.0), axis, 10.0)
        self.assertAlmostEqual(d, 3.0, places=5)

    def test_unit_measure_rounds_down_and_reads_caps(self):
        axis = (0.0, 1.0, 0.0)
        disc = lambda y: [(-5.0, y, -5.0, 5.0, y, -5.0, 5.0, y, 5.0)]
        self.assertEqual(conn._measure_bore(disc(2.567), (0, 0, 0), axis, 8.0), (2.56, "one"))
        self.assertEqual(conn._measure_bore(disc(4.0), (0, 0, 0), axis, 4.0), (4.0, "one"))
        self.assertEqual(conn._measure_bore(disc(3.995), (0, 0, 0), axis, 4.0), (4.0, "one"))
        self.assertEqual(conn._measure_bore(disc(9.9), (0, 0, 0), axis, 4.0), (4.0, "one"))
        self.assertEqual(conn._measure_bore(disc(10.1), (0, 0, 0), axis, 4.0), (4.0, "none"))
        self.assertEqual(conn._measure_bore([], (0, 0, 0), axis, 4.0), (4.0, "none"))
        # Record: an earlier version removed the assertion
        # `_measure_bore(disc(0.005), ..., 4.0) == (4.0, "none")` ("the mouth's
        # own plane is not in the bore"). Its fact now holds only for ANOTHER
        # part's geometry and is pinned below (`others=`) and by
        # TestMouthPlaneOwnGeometry.test_guard_synthetic_shortcut_hat_on_head_keeps_its_verdict;
        # the reverse, the part's own disc closing the bore, by
        # TestMouthPlaneOwnGeometry.test_control_synthetic_own_disc_in_the_mouth_plane
        # and test_control_t1116_own_disc_closes_the_bore.
        # CHANGED (the mouth exemption is for
        # another part's geometry, never the part's own): the disc in the
        # mouth's own plane is passed as ANOTHER leaf's geometry, which still
        # does not close the bore (same value as before) ...
        self.assertEqual(conn._measure_bore([], (0, 0, 0), axis, 4.0, others=disc(0.005)),
                         (4.0, "none"))
        # ... and as the owner's own geometry it closes it (t1116's case).
        self.assertEqual(conn._measure_bore(disc(0.005), (0, 0, 0), axis, 4.0), (0.0, "one"))
        self.assertEqual(conn._measure_bore(disc(-0.005), (0, 0, 0), axis, 4.0)[1], "one")
        self.assertFalse(conn._bore_deep_enough(0.99))
        self.assertTrue(conn._bore_deep_enough(1.0))

    def test_mutant_fill_by_male_still_counts(self):
        # kills dropping `_bore_filled` from `_stud2a_bore_states` (79435's
        # bar is also drawn, so the geometry alone would refuse it too): with
        # the geometry taken away, the male in the bore still refuses it.
        orig = conn._part_triangles
        conn._part_triangles = lambda _n, _m=None: ()
        try:
            conn._cache.clear()
            self.assertIn("filled", conn.stud2a_bore_outcomes("79435"))
        finally:
            conn._part_triangles = orig
            conn._cache.clear()

    def test_guard_occupied_head_bore_still_verified(self):
        # an earlier version is counted, not fixed: 979's head bore under its hat (the hat's
        # disc at the mouth's own plane) stays as v0.1.0 had it.
        flags = _release_verified("979")
        self.assertTrue(flags[21])
        self.assertEqual(conn.points("979")[21].secs, [("R", 4.0, 4.0)])

    def test_control_composite_bore_filled_is_refused(self):
        # the sweep: 23986 (teapot) declares F [R 6 20, R 4 8] from
        # y 24 up; 23986.dat line 22 puts a 4-4disc (radius 6) across it at
        # y 4.33. 4588's [R 6 20, R 4 8] runs into its axle hole (lines 47 to
        # 52) from depth 4. Both were verified by item 3 in v0.1.0.
        for name in ("23986", "4588"):
            pts = conn.points(name)
            flags = _release_verified(name)
            comp = [n for n, c in enumerate(pts) if c.gender == "F" and len(c.secs) == 2]
            self.assertEqual(len(comp), 1, name)
            self.assertFalse(flags[comp[0]], name)
            self.assertFalse(conn.is_stud_system(pts[comp[0]]), name)

    def test_guard_85861_composite_bore_clear(self):
        pts = conn.points("85861")
        self.assertTrue(_release_verified("85861")[1])
        self.assertEqual(pts[1].secs, [("R", 6.0, 5.0), ("R", 4.0, 7.0)])



class _SyntheticPartsCase(ConnTestCase):
    """Synthetic parts written to the test's temp folder and reached by name
    through a patched resolver; the LDraw primitives are real."""

    def setUp(self):
        super().setUp()
        self._orig = conn._resolve_path
        self.files = {}

        def resolve(name, model):
            got = self.files.get(name.lower())
            return got if got else self._orig(name, model)
        conn._resolve_path = resolve
        self._clear()

    def tearDown(self):
        conn._resolve_path = self._orig
        self._clear()
        super().tearDown()

    @staticmethod
    def _clear():
        for n in ("_cache", "_leaf_cache", "_geo_cache", "_stud2a_cache"):
            c = getattr(conn, n, None)
            if c is not None:
                c.clear()

    def _file(self, name, lines):
        path = self._path(name)
        with open(path, "w", encoding="utf-8") as f:
            f.write("\n".join(["0 " + name, "0 Name: " + name] + lines) + "\n")
        self.files[name.lower()] = path

    def _bore(self, name):
        pts = conn.points(name)
        return [(n, c) for n, c in enumerate(pts) if c.gender == "F" and c.secs == [("R", 4.0, 4.0)]]

    # a hollow stud: stud2.dat at the origin, its bore F R 4 4 (id studO)
    # from its tip (0,-4,0) pointing in; a disc of radius 4 lies in that tip
    # plane, drawn by the part itself (the t1116 pattern).
    STUD = "1 16 0 0 0 1 0 0 0 1 0 0 0 1 stud2.dat"
    DISC = "1 72 0 -4 0 4 0 0 0 1 0 0 0 4 4-4disc.dat"


class TestMouthPlaneOwnGeometry(_SyntheticPartsCase):
    """(the mouth exemption is for another
    part's geometry, never the part's own). CONTROLS fail on the code before the fix.
    Synthetic parts are written to this test's temp folder and reached by
    name through a patched resolver; the LDraw primitives are real."""

    def test_control_t1116_own_disc_closes_the_bore(self):
        # t1116.dat line 13: a 4-4disc at (-30,-4,0), radius 4, in the tip
        # plane of the stud2.dat at line 36; t1116c01 is the shortcut that
        # includes it (the disc is t1116's own there too). Both verified on
        # the code before the fix.
        for name in ("t1116", "t1116c01"):
            pts = conn.points(name)
            flags = _release_verified(name)
            self.assertEqual(pts[8].secs, [("R", 4.0, 4.0)], name)
            self.assertTrue(_near3(pts[8].pos, (-30.0, -4.0, 0.0)), name)
            self.assertFalse(flags[8], name)
            self.assertFalse(conn.is_stud_system(pts[8]), name)

    def test_control_synthetic_own_disc_in_the_mouth_plane(self):
        self._file("zzdisc.dat", ["0 !LDRAW_ORG Part UPDATE 2026-01", self.STUD, self.DISC])
        bores = self._bore("zzdisc")
        self.assertEqual(len(bores), 1)
        self.assertFalse(conn.is_stud_system(bores[0][1]))

    def test_guard_synthetic_open_stud_stays_verified(self):
        self._file("zzopen.dat", ["0 !LDRAW_ORG Part UPDATE 2026-01", self.STUD])
        bores = self._bore("zzopen")
        self.assertEqual(len(bores), 1)
        self.assertTrue(conn.is_stud_system(bores[0][1]))

    def test_guard_synthetic_shortcut_hat_on_head_keeps_its_verdict(self):
        # a Shortcut whose "head" is the open stud and whose "hat" is only the
        # disc: the disc is another sub-part's, so the head's bore keeps the
        # verdict it has on its own (verified) occupied-joint class.
        self._file("zzhead.dat", ["0 !LDRAW_ORG Part UPDATE 2026-01", self.STUD])
        self._file("zzhat.dat", ["0 !LDRAW_ORG Part UPDATE 2026-01", self.DISC])
        self._file("zzhathead.dat", ["0 !LDRAW_ORG Shortcut UPDATE 2026-01",
                                     "1 16 0 0 0 1 0 0 0 1 0 0 0 1 zzhead.dat",
                                     "1 16 0 0 0 1 0 0 0 1 0 0 0 1 zzhat.dat"])
        bores = self._bore("zzhathead")
        self.assertEqual(len(bores), 1)
        self.assertTrue(conn.is_stud_system(bores[0][1]))
        # the same two, nested one Shortcut deeper, read the same way
        self._file("zznest.dat", ["0 !LDRAW_ORG Shortcut UPDATE 2026-01",
                                  "1 16 0 0 0 1 0 0 0 1 0 0 0 1 zzhathead.dat"])
        bores = self._bore("zznest")
        self.assertEqual(len(bores), 1)
        self.assertTrue(conn.is_stud_system(bores[0][1]))

    def test_guard_owner_is_the_leaf_the_snap_came_from(self):
        # kills choosing the owner leaf by wall geometry alone: in the palm
        # tree shortcut 2518c01 the leaf 2518's [R 6 6, R 4 6] sockets (snaps
        # 45, 46, 57, 58) sit over the trunk's hollow studs, whose own walls
        # stand inside them; the trunk is another leaf, so its surface at the
        # socket's mouth does not close it (the class, counted, not refused).
        flags = _release_verified("2518c01")
        for sid in (45, 46, 57, 58):
            self.assertEqual(conn.points("2518c01")[sid].secs, [("R", 6.0, 6.0), ("R", 4.0, 6.0)])
            self.assertTrue(flags[sid], sid)


class TestNestedFacesAndOwners(_SyntheticPartsCase):
    """ (M1 to M3), on synthetic parts reached through the same
    patched resolver as TestMouthPlaneOwnGeometry."""

    # a quad across the bore 0.5 LDU inside the mouth of a stud2.dat at the
    # origin (tip y -4, bore running to y 0)
    INNER_QUAD = "4 16 -5 -3.5 -5 5 -3.5 -5 5 -3.5 5 -5 -3.5 5"

    def test_control_m1_nested_shortcut_own_faces_are_placed(self):
        # the verification notes zzin is a Shortcut placing
        # zzhead plus its own quad across the bore; zzout places zzin at
        # (0,-100,0). The quad must be read where zzin's placement puts it, so
        # the bore is refused in all three (the earlier code read it unplaced and
        # verified zzout's bore).
        self._file("zzhead.dat", ["0 !LDRAW_ORG Part UPDATE 2026-01", self.STUD])
        self._file("zzin.dat", ["0 !LDRAW_ORG Shortcut UPDATE 2026-01",
                                "1 16 0 0 0 1 0 0 0 1 0 0 0 1 zzhead.dat", self.INNER_QUAD])
        self._file("zzout.dat", ["0 !LDRAW_ORG Shortcut UPDATE 2026-01",
                                 "1 16 0 -100 0 1 0 0 0 1 0 0 0 1 zzin.dat"])
        self._file("zzflat.dat", ["0 !LDRAW_ORG Part UPDATE 2026-01", self.STUD, self.INNER_QUAD])
        for name in ("zzin", "zzout", "zzflat"):
            bores = self._bore(name)
            self.assertEqual(len(bores), 1, name)
            self.assertFalse(conn.is_stud_system(bores[0][1]), name)

    def test_control_n1_nested_shortcut_own_faces_are_rotated(self):
        # the
        # M1 control places zzin by a pure offset, so it does not pin the
        # ROTATION of a nested Shortcut's own faces. Here zzin places zzhead
        # at (0,-20,0) and draws its own quad across that stud's bore 0.5 LDU
        # inside the mouth (y -23.5); zzrot turns zzin 90 degrees about Z,
        # zzrotx 90 degrees about X. The bore, at (24,0,0) and (0,0,-24), must
        # be refused: the quad turns with it. Placing the faces by the offset
        # only (MF3) or by the transposed rotation (MF4) leaves the quad off
        # the axis and verifies the bore.
        self._file("zzhead.dat", ["0 !LDRAW_ORG Part UPDATE 2026-01", self.STUD])
        self._file("zzin.dat", ["0 !LDRAW_ORG Shortcut UPDATE 2026-01",
                                "1 16 0 -20 0 1 0 0 0 1 0 0 0 1 zzhead.dat",
                                "4 16 -5 -23.5 -5 5 -23.5 -5 5 -23.5 5 -5 -23.5 5"])
        self._file("zzrot.dat", ["0 !LDRAW_ORG Shortcut UPDATE 2026-01",
                                 "1 16 0 0 0 0 -1 0 1 0 0 0 0 1 zzin.dat"])
        self._file("zzrotx.dat", ["0 !LDRAW_ORG Shortcut UPDATE 2026-01",
                                  "1 16 0 0 0 1 0 0 0 0 -1 0 1 0 zzin.dat"])
        from skridtvis import conn_release
        for name, where in (("zzrot", (24.0, 0.0, 0.0)), ("zzrotx", (0.0, 0.0, -24.0))):
            part, _cov = conn_release.part_release_data(name)
            got = [(sn[1:4], part["shapes"][sn[0]]) for sn in part["snaps"]
                   if part["shapes"][sn[0]]["gender"] == "F"
                   and part["shapes"][sn[0]]["secs"] == [["R", 4.0, 4.0]]]
            self.assertEqual(len(got), 1, name)
            self.assertTrue(_near3(got[0][0], where), (name, got[0][0]))
            self.assertFalse(got[0][1]["verified"], name)

    def test_control_m2_composite_bore_own_mouth_plane(self):
        # an earlier version applies to item 3's composite bore too (rules.md 1.7): 85861's
        # F [R 6 5, R 4 7] opens at (0, 8, 0), axis -Y. zzcomp is 85861 plus
        # its own disc (radius 4) lying in that mouth plane: refused. zzcomp0,
        # 85861 plus the same disc 1 LDU below the mouth (outside the part),
        # stays verified.
        self._file("zzcomp.dat", ["0 !LDRAW_ORG Part UPDATE 2026-01",
                                  "1 16 0 0 0 1 0 0 0 1 0 0 0 1 85861.dat",
                                  "1 72 0 8 0 4 0 0 0 1 0 0 0 4 4-4disc.dat"])
        self._file("zzcomp0.dat", ["0 !LDRAW_ORG Part UPDATE 2026-01",
                                   "1 16 0 0 0 1 0 0 0 1 0 0 0 1 85861.dat",
                                   "1 72 0 9 0 4 0 0 0 1 0 0 0 4 4-4disc.dat"])
        for name, want in (("zzcomp", False), ("zzcomp0", True)):
            comp = [c for c in conn.points(name) if c.gender == "F" and len(c.secs) == 2]
            self.assertEqual(len(comp), 1, name)
            self.assertEqual(comp[0].secs, [("R", 6.0, 5.0), ("R", 4.0, 7.0)], name)
            tubes = conn._derive_tube_conns(name)
            self.assertEqual(conn.is_stud_system(comp[0], tubes, conn._stud_placements(name)), want, name)

    def _shortcut(self, name, leaves):
        self._file(name, ["0 !LDRAW_ORG Shortcut UPDATE 2026-01"] + leaves)

    def test_control_m3_wall_fallback_picks_the_owner(self):
        # No leaf's snaps hold the bore at (0,-4,0): zzwall draws only a
        # radius-4 wall (4-4cyli scaled 4, y 0 to -4), zzcap only a disc in
        # the mouth plane. The wall fallback makes zzwall the owner, so
        # zzcap's disc is another part's and the bore is clear; with no owner
        # every leaf would be its own and the disc would close it.
        self._file("zzwall.dat", ["0 !LDRAW_ORG Part UPDATE 2026-01",
                                  "1 16 0 0 0 4 0 0 0 -4 0 0 0 4 4-4cyli.dat"])
        self._file("zzcap.dat", ["0 !LDRAW_ORG Part UPDATE 2026-01", self.DISC])
        self._shortcut("zzwallsc.dat", ["1 16 0 0 0 1 0 0 0 1 0 0 0 1 zzwall.dat",
                                        "1 16 0 0 0 1 0 0 0 1 0 0 0 1 zzcap.dat"])
        geo = conn._bore_geo("zzwallsc")
        # clear to its full 4 and open past it (nothing drawn beyond the wall)
        self.assertEqual(conn._measure_bore(geo, (0.0, -4.0, 0.0), (0.0, 1.0, 0.0), 4.0),
                         (4.0, "none"))

    def test_control_m3_owner_position_is_exact(self):
        # zzposb carries its own hollow stud at (40,0,0) (a female R 4 at
        # (40,-4,0), 40 LDU from zzhead's mouth) and a disc in zzhead's mouth
        # plane. zzposb is not the owner of zzhead's bore, so its disc does not
        # close it: both bores stay verified.
        self._file("zzhead.dat", ["0 !LDRAW_ORG Part UPDATE 2026-01", self.STUD])
        self._file("zzposb.dat", ["0 !LDRAW_ORG Part UPDATE 2026-01",
                                  "1 16 40 0 0 1 0 0 0 1 0 0 0 1 stud2.dat", self.DISC])
        self._shortcut("zzpos.dat", ["1 16 0 0 0 1 0 0 0 1 0 0 0 1 zzhead.dat",
                                     "1 16 0 0 0 1 0 0 0 1 0 0 0 1 zzposb.dat"])
        bores = sorted(self._bore("zzpos"), key=lambda nc: nc[1].pos[0])
        self.assertEqual([round(c.pos[0]) for (_n, c) in bores], [0, 40])
        for (_n, c) in bores:
            self.assertTrue(conn.is_stud_system(c), c.pos)

    def test_control_m3_owner_is_a_female(self):
        # zzpinb places an underside pin (stud3.dat, a MALE R 4, id stud3) with
        # its snap at zzhead's mouth (0,-4,0), and a disc in that mouth plane.
        # A male there is not the bore, so zzpinb does not own it and its disc
        # does not close it.
        self._file("zzhead.dat", ["0 !LDRAW_ORG Part UPDATE 2026-01", self.STUD])
        self._file("zzpinb.dat", ["0 !LDRAW_ORG Part UPDATE 2026-01",
                                  "1 16 0 -4 0 1 0 0 0 1 0 0 0 1 stud3.dat", self.DISC])
        self._shortcut("zzpin.dat", ["1 16 0 0 0 1 0 0 0 1 0 0 0 1 zzhead.dat",
                                     "1 16 0 0 0 1 0 0 0 1 0 0 0 1 zzpinb.dat"])
        males = [c for c in conn.points("zzpin") if c.gender == "M" and c.secs == [("R", 4.0, 4.0)]]
        self.assertTrue(any(conn._dist(c.pos, (0.0, -4.0, 0.0)) < 0.01 for c in males))
        bores = self._bore("zzpin")
        self.assertEqual(len(bores), 1)
        self.assertTrue(conn.is_stud_system(bores[0][1]))

    def test_control_m3_owner_radius_is_the_bores(self):
        # zzradb is a 1x1 plate (3024) with a disc across its anti-stud's mouth
        # (local (0,8,0)); placed at (0,-12,0) its F S 6 4 sits exactly at
        # zzhead's mouth (0,-4,0), with the disc in that plane (a hat on a
        # head). Radius 6 is not the bore's 4, so the plate does not own it:
        # the bore stays verified (the fast twin of the census test's M6).
        self._file("zzhead.dat", ["0 !LDRAW_ORG Part UPDATE 2026-01", self.STUD])
        self._file("zzradb.dat", ["0 !LDRAW_ORG Part UPDATE 2026-01",
                                  "1 16 0 0 0 1 0 0 0 1 0 0 0 1 3024.dat",
                                  "1 72 0 8 0 4 0 0 0 1 0 0 0 4 4-4disc.dat"])
        self._shortcut("zzrad.dat", ["1 16 0 0 0 1 0 0 0 1 0 0 0 1 zzhead.dat",
                                     "1 16 0 -12 0 1 0 0 0 1 0 0 0 1 zzradb.dat"])
        fem = [c for c in conn.points("zzrad") if c.gender == "F" and c.secs == [("S", 6.0, 4.0)]]
        self.assertTrue(any(conn._dist(c.pos, (0.0, -4.0, 0.0)) < 0.01 for c in fem))
        bores = self._bore("zzrad")
        self.assertEqual(len(bores), 1)
        self.assertTrue(conn.is_stud_system(bores[0][1]))


class _FakeModel:
    """The one thing conn asks of a model is `find(name)`: a embedded-part-style
    folder first, then the library. Plain instances are collectable and
    weak-referenceable, like ldr_io.Model."""

    def __init__(self, folder):
        self.folder = folder

    def find(self, name):
        p = os.path.join(self.folder, name.lower())
        return p if os.path.exists(p) else ldraw._find(name)


class TestModelCachesAreNotKeyedByAddress(unittest.TestCase):
    """The five per-model caches were keyed by id(model),
    so a model allocated at a freed model's address was handed the freed
    model's embedded-part resolution. Two models whose embedded parts define the
    same part name differently must never share an entry, whatever their
    addresses; a freed model's entries cannot be read; the caches must not
    keep a freed model alive. CONTROLS fail on the code before the fix."""

    NAME = "zzp.dat"
    # per cache: (function under test, part text for model A, part text for
    # model B, projection that tells A's answer from B's)
    ONE = "1 16 0 0 0 1 0 0 0 1 0 0 0 1 stud.dat"
    TWO = "1 16 20 0 0 1 0 0 0 1 0 0 0 1 stud.dat"
    SC_A = ["0 !LDRAW_ORG Shortcut UPDATE 2026-01", "1 16 0 0 0 1 0 0 0 1 0 0 0 1 stud.dat"]
    SC_B = ["0 !LDRAW_ORG Shortcut UPDATE 2026-01", "1 16 0 0 0 1 0 0 0 1 0 0 0 1 stud2.dat"]
    S2A = "1 16 0 0 0 1 0 0 0 1 0 0 0 1 stud2a.dat"
    S2B = "1 16 20 0 0 1 0 0 0 1 0 0 0 1 stud2a.dat"

    def setUp(self):
        self.tmps = []
        for n in ("_cache", "_leaf_cache", "_geo_cache", "_stud2a_cache", "_stud_place_cache"):
            getattr(conn, n).clear()
        self.addCleanup(lambda: [getattr(conn, n).clear() for n in
                                 ("_cache", "_leaf_cache", "_geo_cache", "_stud2a_cache", "_stud_place_cache")])

    def _folder(self, lines):
        d = tempfile.mkdtemp(prefix="skridtvis_conn_test_")
        self.addCleanup(shutil.rmtree, d, ignore_errors=True)
        with open(os.path.join(d, self.NAME), "w", encoding="utf-8") as f:
            f.write("\n".join(["0 " + self.NAME, "0 Name: " + self.NAME] + lines) + "\n")
        return d

    def _cases(self):
        """name -> (folder A, folder B, probe(model) -> comparable)"""
        fa, fb = self._folder([self.ONE]), self._folder([self.TWO])
        la, lb = self._folder(self.SC_A), self._folder(self.SC_B)
        sa, sb = self._folder([self.S2A]), self._folder([self.S2B])

        def pos(m):
            return sorted(tuple(round(v, 3) for v in c.pos) for c in conn.points(self.NAME, model=m))

        def place(m):
            return [tuple(round(v, 3) for v in o) for (o, *_r) in conn._stud_placements(self.NAME, m)]

        def place2a(m):
            return [tuple(round(v, 3) for v in o) for (o, _M) in conn._stud2a_placements(self.NAME, m)]

        def leaves(m):
            return [lf[0] for lf in conn._shortcut_leaves(self.NAME, m)]

        def geo(m):
            return [lf[0] for lf in conn._bore_geo(self.NAME, m).placed]

        return {
            "_cache": (fa, fb, pos),
            "_stud_place_cache": (fa, fb, place),
            "_stud2a_cache": (sa, sb, place2a),
            "_leaf_cache": (la, lb, leaves),
            "_geo_cache": (la, lb, geo),
        }

    def _second_at_first_address(self, folder_a, folder_b, probe):
        """Resolve A, drop and collect it, build B until it sits at A's address.
        (answer A, answer B, whether the address repeated)"""
        a = _FakeModel(folder_a)
        addr = id(a)
        ans_a = probe(a)
        del a
        gc.collect()
        # 10,000 tries in ten batches: a batch gives the allocator many chances to
        # hand A's freed block to one of the new objects; the others are dropped
        for _ in range(10):
            batch = [_FakeModel(folder_b) for _ in range(1000)]
            hit = [x for x in batch if id(x) == addr]
            if hit:
                b = hit[0]
                del batch, hit
                return ans_a, probe(b), True
            del batch
        b = _FakeModel(folder_b)
        return ans_a, probe(b), False

    def test_the_probes_tell_the_two_models_apart(self):
        # the pair really differs, in every cache, when nothing is shared
        for name, (fa, fb, probe) in self._cases().items():
            a, b = _FakeModel(fa), _FakeModel(fb)
            ra, rb = probe(a), probe(b)
            self.assertNotEqual(ra, rb, name)
            self.assertTrue(ra and rb, name)

    def _natural(self, which):
        fa, fb, probe = self._cases()[which]
        for _attempt in range(5):  # a fresh pair each time; 5 x 10,000 tries at most
            for n in ("_cache", "_leaf_cache", "_geo_cache", "_stud2a_cache", "_stud_place_cache"):
                getattr(conn, n).clear()
            ans_a, ans_b, repeated = self._second_at_first_address(fa, fb, probe)
            if repeated:
                break
        if not repeated:
            if which == "_geo_cache":
                # on the code before the fix the cached _BoreGeo holds its model, so the model is
                # never freed and its address cannot repeat: the forced control
                # and the weakref control carry that cache there
                self.skipTest("address never repeated in 10,000 tries: _geo_cache pins its model on the base")
            self.skipTest("address never repeated in 10,000 tries")
        self.assertNotEqual(ans_a, ans_b, which + ": the new model got the freed model's resolution")

    def test_control_a_points_new_model_at_a_freed_address(self):
        self._natural("_cache")

    def test_control_b_each_cache_by_name_natural_address(self):
        # every cache by name; subTest so one skip does not hide the rest
        for which in ("_cache", "_stud_place_cache", "_stud2a_cache", "_leaf_cache", "_geo_cache"):
            with self.subTest(cache=which):
                self._natural(which)

    def test_control_b_each_cache_by_name_forced_collision(self):
        # id() forced to one value for every object: the strongest form of
        # address reuse, independent of the allocator. conn no longer calls id()
        # on a model, so shadowing it in conn changes nothing there.
        conn.id = lambda _o: 7  # type: ignore[attr-defined]
        try:
            for which, (fa, fb, probe) in self._cases().items():
                with self.subTest(cache=which):
                    for n in ("_cache", "_leaf_cache", "_geo_cache", "_stud2a_cache", "_stud_place_cache"):
                        getattr(conn, n).clear()
                    a, b = _FakeModel(fa), _FakeModel(fb)
                    self.assertNotEqual(probe(a), probe(b), which)
        finally:
            del conn.id

    def test_control_b_two_live_models_never_share_an_entry(self):
        for which, (fa, fb, probe) in self._cases().items():
            with self.subTest(cache=which):
                a, b = _FakeModel(fa), _FakeModel(fb)
                self.assertEqual(probe(a), probe(a))
                self.assertNotEqual(probe(a), probe(b))
                self.assertEqual(probe(b), probe(b))

    def test_control_c_a_freed_model_is_collectable_after_resolving(self):
        for which, (fa, _fb, probe) in self._cases().items():
            with self.subTest(cache=which):
                a = _FakeModel(fa)
                ref = weakref.ref(a)
                probe(a)
                probe(a)
                del a
                gc.collect()
                self.assertIsNone(ref(), which + " keeps a freed model alive")

    def test_no_address_derived_key_in_conn_source(self):
        import re
        with open(conn.__file__, encoding="utf-8") as f:
            src = f.read()
        self.assertIsNone(re.search(r"id\(\s*model\s*\)", src))
        self.assertIsNone(re.search(r"id\(\s*m\s*\)", src))


class _EqModel(_FakeModel):
    """Distinct objects that compare equal and hash alike (the shape of a frozen
    dataclass): the token map must still tell them apart."""

    def __eq__(self, other):
        return isinstance(other, _EqModel)

    def __hash__(self):
        return 1


class _EqOnlyModel(_FakeModel):
    """`__eq__` without `__hash__`: unhashable, and accepted."""

    def __eq__(self, other):
        return isinstance(other, _EqOnlyModel)

    __hash__ = None


@_dc.dataclass
class _DataclassModel:
    folder: str

    def find(self, name):
        p = os.path.join(self.folder, name.lower())
        return p if os.path.exists(p) else ldraw._find(name)


class _SlottedModel:
    __slots__ = ("folder",)

    def __init__(self, folder):
        self.folder = folder

    def find(self, name):
        return ldraw._find(name)


_ALL_CACHES = ("_cache", "_leaf_cache", "_geo_cache", "_stud2a_cache", "_stud_place_cache",
               "_tri_file_cache", "_tri_grid_cache", "_blocked_cache")


class TestModelIdentity(TestModelCachesAreNotKeyedByAddress):
    """CONTROLS fail on the earlier code. The inherited
    tests run again against the same machinery."""

    def setUp(self):
        super().setUp()
        for n in _ALL_CACHES:
            getattr(conn, n).clear()
        self.addCleanup(lambda: [getattr(conn, n).clear() for n in _ALL_CACHES])

    def _pair(self, cls, which):
        fa, fb, probe = self._cases()[which]
        return cls(fa), cls(fb), probe

    # ---- identity, not equality ----
    def test_equal_comparing_distinct_models_get_distinct_tokens_and_entries(self):
        for which in ("_cache", "_stud_place_cache", "_stud2a_cache", "_leaf_cache", "_geo_cache"):
            with self.subTest(cache=which):
                a, b, probe = self._pair(_EqModel, which)
                self.assertEqual(a, b)
                self.assertNotEqual(conn._model_key(a), conn._model_key(b))
                self.assertNotEqual(probe(a), probe(b), which)
                self.assertTrue(probe(a) and probe(b))

    def test_unhashable_and_dataclass_models_are_accepted(self):
        for cls in (_EqOnlyModel, _DataclassModel):
            for which in ("_cache", "_leaf_cache"):
                with self.subTest(cls=cls.__name__, cache=which):
                    a, b, probe = self._pair(cls, which)
                    self.assertNotEqual(probe(a), probe(b))
                    self.assertEqual(conn._model_key(a), conn._model_key(a))

    def test_a_model_that_cannot_be_weakly_referenced_raises_by_name(self):
        for m in (types.SimpleNamespace(find=ldraw._find), _SlottedModel("x")):
            with self.subTest(model=type(m).__name__):
                with self.assertRaises(TypeError) as cm:
                    conn.points("3001.dat", model=m)
                self.assertEqual(type(cm.exception).__name__, "ModelNotWeaklyReferenceable")
                self.assertIn("weakly", str(cm.exception))
                self.assertIn(type(m).__name__, str(cm.exception))

    # ---- a token is never issued twice (no address, cannot skip) ----
    def test_a_token_is_never_reissued_after_its_model_dies(self):
        seen = []
        for _ in range(50):
            m = _FakeModel(self._folder([self.ONE]))
            seen.append(conn._model_key(m))
            del m
        self.assertEqual(len(set(seen)), 50)
        self.assertEqual(seen, sorted(seen))
        self.assertEqual(conn._model_slots, {})

    # ---- a dead model's entries are freed ----
    def test_dead_models_leave_the_caches_no_larger(self):
        fa = self._folder([self.ONE])
        fl = self._folder(self.SC_A)

        def cycle():
            m = _FakeModel(fa)
            conn.points(self.NAME, model=m)
            conn._stud_placements(self.NAME, m)
            conn._stud2a_placements(self.NAME, m)
            conn._part_triangles(self.NAME, m)
            n = _FakeModel(fl)
            conn._bore_geo(self.NAME, n)
            conn._shortcut_leaves(self.NAME, n)

        cycle()
        gc.collect()
        after_first = {n: len(getattr(conn, n)) for n in _ALL_CACHES}
        for _ in range(300):
            cycle()
        gc.collect()
        after = {n: len(getattr(conn, n)) for n in _ALL_CACHES}
        self.assertEqual(after, after_first)
        self.assertEqual(conn._model_slots, {})

    def test_bare_library_entries_stay_when_a_model_dies(self):
        conn.points("3001.dat")
        bare = {n: len(getattr(conn, n)) for n in ("_cache",)}
        m = _FakeModel(self._folder([self.ONE]))
        conn.points(self.NAME, model=m)
        del m
        gc.collect()
        self.assertEqual({n: len(getattr(conn, n)) for n in ("_cache",)}, bare)
        self.assertTrue(any(k[-1] is None for k in conn._cache))

    # ---- _tri_file_cache is not keyed by path alone ----
    def _shadow_folder(self):
        d = tempfile.mkdtemp(prefix="skridtvis_conn_test_")
        self.addCleanup(shutil.rmtree, d, ignore_errors=True)
        with open(os.path.join(d, "box5.dat"), "w", encoding="utf-8") as f:
            f.write("0 box5 shadow\n3 16 0 0 0 1 0 0 0 0 1\n")
        return d

    def test_a_shadowing_model_is_not_served_to_the_bare_library_or_to_another_model(self):
        d = self._shadow_folder()
        clean = len(conn._part_triangles("6934.dat", None))
        conn._tri_file_cache.clear()
        m = _FakeModel(d)
        shadowed = len(conn._part_triangles("6934.dat", m))
        self.assertNotEqual(shadowed, clean)
        del m
        gc.collect()
        self.assertEqual(len(conn._part_triangles("6934.dat", None)), clean)
        other = _FakeModel(self._folder([self.ONE]))  # shadows nothing
        self.assertEqual(len(conn._part_triangles("6934.dat", other)), clean)

    def test_the_bare_library_first_is_not_served_to_a_shadowing_model(self):
        d = self._shadow_folder()
        clean = len(conn._part_triangles("6934.dat", None))
        m = _FakeModel(d)
        self.assertNotEqual(len(conn._part_triangles("6934.dat", m)), clean)

    def test_two_live_shadowing_models_each_read_their_own(self):
        d1 = self._shadow_folder()
        d2 = tempfile.mkdtemp(prefix="skridtvis_conn_test_")
        self.addCleanup(shutil.rmtree, d2, ignore_errors=True)
        with open(os.path.join(d2, "box5.dat"), "w", encoding="utf-8") as f:
            f.write("0 box5 other\n3 16 0 0 0 1 0 0 0 0 1\n3 16 0 0 0 1 0 0 0 0 2\n")
        a, b = _FakeModel(d1), _FakeModel(d2)
        self.assertEqual(len(conn._part_triangles("6934.dat", a)), 10)
        self.assertEqual(len(conn._part_triangles("6934.dat", b)), 12)
        self.assertNotEqual(len(conn._part_triangles("6934.dat", a)), len(conn._part_triangles("6934.dat", b)))

    def test_grid_and_blocked_caches_follow_the_triangle_tuple_not_a_path(self):
        # evidence that _tri_grid_cache and _blocked_cache do not inherit the
        # defect: both are keyed by the tuple object itself and read only when
        # the stored tuple `is` the one asked about. They were wrong only
        # when _tri_file_cache fed them a wrong tuple.
        t1 = ((0.0, 0.0, 0.0, 10.0, 0.0, 0.0, 0.0, 0.0, 10.0),) * 70
        t2 = ((0.0, 0.0, 100.0, 10.0, 0.0, 100.0, 0.0, 0.0, 110.0),) * 70
        self.assertNotEqual(conn._tri_grid(t1), conn._tri_grid(t2))
        a = conn._bore_blocked_depth(t1, (1.0, -5.0, 1.0), (0.0, 1.0, 0.0), 20.0)
        b = conn._bore_blocked_depth(t2, (1.0, -5.0, 1.0), (0.0, 1.0, 0.0), 20.0)
        self.assertIsNotNone(a)
        self.assertIsNone(b)

    def test_a_leaf_file_is_still_shared_across_models(self):
        # a file that places nothing reads the same for everyone
        m1, m2 = _FakeModel(self._folder([self.ONE])), _FakeModel(self._folder([self.TWO]))
        p = ldraw._find("box5.dat")
        conn._file_triangles(p, m1)
        conn._file_triangles(p, m2)
        self.assertEqual([k for k in conn._tri_file_cache if k[0] == p], [(p, None)])

    # ---- _BoreGeo._conns_of reads through the model ----
    def _custom_shortcut(self):
        d = tempfile.mkdtemp(prefix="skridtvis_conn_test_")
        self.addCleanup(shutil.rmtree, d, ignore_errors=True)
        with open(os.path.join(d, "zzleaf.dat"), "w", encoding="utf-8") as f:
            f.write("0 zzleaf\n0 Name: zzleaf.dat\n0 !LDRAW_ORG Part UPDATE 2026-01\n" + self.ONE + "\n")
        with open(os.path.join(d, self.NAME), "w", encoding="utf-8") as f:
            f.write("0 zzp\n0 Name: zzp.dat\n0 !LDRAW_ORG Shortcut UPDATE 2026-01\n"
                    "1 16 0 0 0 1 0 0 0 1 0 0 0 1 zzleaf.dat\n")
        return d

    def test_conns_of_reads_a_custom_leaf_through_the_model(self):
        m = _FakeModel(self._custom_shortcut())
        g = conn._bore_geo(self.NAME, m)
        self.assertEqual(g.placed[0][0], "zzleaf")
        got = g._conns_of(0)
        self.assertTrue(got, "the custom leaf's snaps are only visible through the model")

    def test_a_bore_geo_used_after_its_model_died_raises_by_name(self):
        m = _FakeModel(self._custom_shortcut())
        g = conn._bore_geo(self.NAME, m)
        del m
        gc.collect()
        with self.assertRaises(ReferenceError) as cm:
            g._conns_of(0)
        self.assertIn("_BoreGeo", str(cm.exception))

    def test_a_bare_bore_geo_still_answers_from_the_library(self):
        g = conn._bore_geo("3001.dat", None)
        self.assertEqual(g.placed[0][0], "3001")
        self.assertTrue(g._conns_of(0))

    def test_whole_model_cycles_free_all_eight_caches(self):
        # the verifier's cycle: load a real ldr_io.Model with embedded parts,
        # world every part, graph it, drop it. The grids and blocked depths
        # computed on its triangle tuples go with it.
        cache = tempfile.mkdtemp(prefix="skridtvis_conn_test_")
        self.addCleanup(shutil.rmtree, cache, ignore_errors=True)
        work = tempfile.mkdtemp(prefix="skridtvis_conn_test_")
        self.addCleanup(shutil.rmtree, work, ignore_errors=True)
        path = os.path.join(work, "leak.ldr")
        with open(path, "w", encoding="utf-8") as f:
            f.write("\n".join([
                "0 FILE main.ldr", "1 4 0 0 0 1 0 0 0 1 0 0 0 1 zzs.dat", "1 4 40 0 0 1 0 0 0 1 0 0 0 1 zzq.dat",
                "1 4 80 0 0 1 0 0 0 1 0 0 0 1 3062b.dat",
                "0 FILE zzs.dat", "0 zzs", "0 Name: zzs.dat", "0 !LDRAW_ORG Unofficial_Shortcut",
                "1 16 0 0 0 1 0 0 0 1 0 0 0 1 3062b.dat", "1 16 0 -24 0 1 0 0 0 1 0 0 0 1 4073.dat",
                "0 FILE zzq.dat", "0 zzq", "0 Name: zzq.dat", "0 !LDRAW_ORG Unofficial_Part",
                "1 16 0 0 0 1 0 0 0 1 0 0 0 1 stud2a.dat", "1 16 20 0 0 1 0 0 0 1 0 0 0 1 stud.dat", ""]))

        def cycle():
            m = ldr_io.Model(path)
            for fp in m.flat():
                conn.world(fp, model=m)
            conn.graph(m)

        with mock.patch.dict(os.environ, {"SKRIDTVIS_IO_CACHE": cache}):
            cycle()
            gc.collect()
            first = {n: len(getattr(conn, n)) for n in _ALL_CACHES}
            for _ in range(60):
                cycle()
            gc.collect()
            self.assertEqual({n: len(getattr(conn, n)) for n in _ALL_CACHES}, first)
        self.assertEqual(conn._model_slots, {})


if __name__ == "__main__":
    unittest.main()
