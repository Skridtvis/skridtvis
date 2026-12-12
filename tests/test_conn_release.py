# SPDX-License-Identifier: Apache-2.0
"""Tests for skridtvis/conn_release.py, skridtvis/conn_vectors.py and
skridtvis/conn_release_check.py.

Builds real, small releases (a curated subset of real LDraw refs, never the
full ~34,000-ref library -- that takes several minutes and is exercised
directly, once, as a trial release, not by the test
suite), so these tests build in seconds. No private content anywhere.
"""
import json
import os
import re
import shutil
import tempfile
import types
import unittest
from unittest import mock

from skridtvis import conn, conn_release, conn_release_check, conn_vectors


def setUpModule():
    # the per-word join vectors (vectors.json `joins`) place parts this module's curated subset does not
    # hold; they are proved on a release of their own parts in tests/test_conn_words.py and on every full cut
    conn_vectors.JOINS[0] = False


def tearDownModule():
    conn_vectors.JOINS[0] = True


_REAL_ITER_LDRAW_REFS = conn_release._iter_ldraw_refs

# Tests that read the LDraw and shadow libraries skip, with this message, where the variables are not set.
NEEDS_LIBRARIES = unittest.skipUnless(os.environ.get("SKRIDTVIS_LDRAW") and os.environ.get("SKRIDTVIS_SHADOW"),
                                      "needs the LDraw and shadow libraries: set SKRIDTVIS_LDRAW and SKRIDTVIS_SHADOW")

# Counts of the whole LDraw library are pinned for one library update; on another update those tests skip, naming
# the update they expect.
PINNED_LDRAW_UPDATE = "2026-11"

# rows measured from built models (rules.md 1.7 (b)) are read only when this copy of the package carries them
HAS_PIN_TABLE = os.path.exists(conn.PIN_AXLE_VERIFIED_FILE)
ODD_BEAMS = ("32316", "32524", "32525", "40490", "41239", "32278")
NO_PIN_TABLE = "this copy of the data has no table of verified pin and axle rows (rules.md 1.12)"
_UPDATE = []


def ldraw_update(root=None):
    """The library's update: the newest `UPDATE YYYY-MM` on the first `0 !LDRAW_ORG` line of its parts/*.dat."""
    if not _UPDATE:
        root = root or os.environ.get("SKRIDTVIS_LDRAW") or ""
        newest = ""
        pdir = os.path.join(root, "parts")
        for fn in (os.listdir(pdir) if os.path.isdir(pdir) else ()):
            if not fn.lower().endswith(".dat"):
                continue
            with open(os.path.join(pdir, fn), encoding="utf-8", errors="replace") as f:
                for n, ln in enumerate(f):
                    if "!LDRAW_ORG" in ln:
                        m = re.search(r"UPDATE\s+(\d{4}-\d{2})", ln)
                        if m and m.group(1) > newest:
                            newest = m.group(1)
                        break
                    if n > 40:
                        break
        _UPDATE.append(newest or "unknown")
    return _UPDATE[0]


def _reseal(release_dir):
    """rewrite SHA256SUMS and the manifest's hash of it after a test changed a file on purpose, so that a check
    sees only the change under test"""
    from skridtvis import conn_release_files
    h = conn_release_files.write_sums(release_dir)
    with open(os.path.join(release_dir, "manifest.json"), encoding="utf-8") as f:
        man = json.load(f)
    man["sha256sums"] = h
    with open(os.path.join(release_dir, "manifest.json"), "w", encoding="utf-8") as f:
        json.dump(man, f, indent=2, sort_keys=True)


def skip_unless_pinned_update(test):
    got = ldraw_update()
    if got != PINNED_LDRAW_UPDATE:
        test.skipTest(f"the count is pinned for LDraw update {PINNED_LDRAW_UPDATE}; this library is {got}")

_SMALL_REFS = {
    "3001.dat", "3024.dat", "3020.dat", "3022.dat", "3003.dat", "98138.dat",
    "3700.dat", "3673.dat", "3705.dat", "32054.dat", "4085c.dat", "4628.dat",
    "22890.dat", "14704.dat", "60596.dat", "60616a.dat", "44301b.dat",
    "44302.dat", "3665a.dat", "3811.dat", "3023.dat", "3023b.dat", "15573.dat",
    "85861.dat", "2780.dat", "4274.dat", "30374.dat", "87994.dat", "3010.dat",
    "3062b.dat",
    # additions: an alias and its target, moved-to subparts
    # the phantom-tube parts, and the parts the new vectors use.
    "64289.dat", "40490.dat", "s\\2739bs01.dat", "s\\32005s01.dat",
    "s\\logolegos02.dat", "6032.dat", "6042.dat", "2351.dat", "87087.dat",
    "3710.dat", "53585.dat", "3048b.dat", "44302a.dat", "6141.dat", "4733.dat",
    "30536.dat", "50921.dat", "92911.dat", "14417.dat", "2702.dat",
    "4106.dat", "2959.dat",
    # additions: an earlier version parts (a Duplo round brick, the palm-top
    # subparts) tilted socket vector parts
    # exemptions Technic-hole brick, an earlier colour variant.
    "98220.dat", "s\\2566s01.dat", "s\\2566bs01.dat", "10679.dat", "2825.dat",
    "6529.dat", "3262.dat", "4071.dat", "80683.dat", "27261.dat", "3957b.dat",
    "60474.dat", "3709a.dat", "3005741.dat", "13608.dat",
    # a Duplo part with shadow anti-studs, a Scala base, a Scala part
    # whose conical-extension subpart is used only by it.
    "4913.dat", "33029.dat", "6941.dat",
    # System parts the Scala title match holds, and their base.
    "4150.dat", "4150pf1.dat", "33286.dat",
    # 0.1.1: the headlight brick, a derived hollow-stud bore, a scaled one,
    # a filled stud.
    "4070.dat", "2453a.dat", "2341.dat", "79435.dat",
    # bores the part's geometry fills, declared bores shipped
    # at their measured depth, a fallback-stud bore. 189c01 is a
    # shortcut with occupied joints.
    "189c01.dat", "30346.dat", "32341.dat", "11203.dat", "2336.dat", "60636.dat",
    # the System axle-radius vector.
    "3713.dat", "457.dat",
    # a ~Moved to redirect to a Duplo brick, a Hubelino part
    # and two subparts titled Duplo and Scala that System parts use.
    "2301.dat", "2301b.dat", "t43100.dat", "s\\61898s01.dat", "s\\6196s01.dat",
}


def _iter_small(ldraw_root):
    return [r for r in _REAL_ITER_LDRAW_REFS(ldraw_root) if r in _SMALL_REFS]


class TestReleaseName(unittest.TestCase):
    """Release_name(ref), the name rule."""

    def test_upper_dat_stripped_and_lowered(self):
        self.assertEqual(conn_release.release_name("3001.DAT"), "3001")

    def test_backslash_subpart(self):
        self.assertEqual(conn_release.release_name("s\\3001s01.dat"), "s__3001s01")

    def test_forward_slash(self):
        self.assertEqual(conn_release.release_name("s/x.dat"), "s__x")

    def test_no_dat_suffix(self):
        self.assertEqual(conn_release.release_name("3024"), "3024")


@NEEDS_LIBRARIES
class TestResolveMoved(unittest.TestCase):
    """the release rule section 3B: moved-to resolution, including a constructed loop
    (real LDraw data has no circular ~Moved to chain, so the loop itself is
    built here with a monkeypatched `ldraw.title`, per the module's own
    docstring: "if the library holds such a chain, a vector covers it" --
    this is that coverage, at the resolver level)."""

    def test_no_redirect(self):
        final, chain = conn_release.resolve_moved("3024")
        self.assertEqual(final, "3024")
        self.assertEqual(chain, [])

    def test_real_redirect(self):
        # 3023.dat's own title is "~Moved to 3023b" (a real, checked fact
        # about this library, own convention).
        final, chain = conn_release.resolve_moved("3023")
        self.assertEqual(final, "3023b")
        self.assertEqual(chain, ["3023"])

    def test_constructed_loop(self):
        orig_title = conn_release.ldraw.title

        def fake_title(name):
            if name == "loopa":
                return "~Moved to loopb"
            if name == "loopb":
                return "~Moved to loopa"
            return orig_title(name)

        conn_release.ldraw.title = fake_title
        try:
            final, chain = conn_release.resolve_moved("loopa")
        finally:
            conn_release.ldraw.title = orig_title
        self.assertIsNone(final)
        self.assertEqual(chain, ["loopa", "loopb", "loopa"])


@NEEDS_LIBRARIES
class ReleaseBuildTestCase(unittest.TestCase):
    """One small release, built once (monkeypatched to a curated real-part
    subset), reused read-only by every test method below."""

    @classmethod
    def setUpClass(cls):
        conn_release._iter_ldraw_refs = _iter_small
        cls.tmp_parent = tempfile.mkdtemp(prefix="skridtvis_conn_release_test_")
        cls.out_dir = os.path.join(cls.tmp_parent, "0.1.0-test")
        conn._cache.clear()
        cls.manifest = conn_release.build(cls.out_dir, version="0.1.0-test")

    @classmethod
    def tearDownClass(cls):
        conn_release._iter_ldraw_refs = _REAL_ITER_LDRAW_REFS
        shutil.rmtree(cls.tmp_parent, ignore_errors=True)

    def _load_part(self, name):
        with open(os.path.join(self.out_dir, "parts", f"{name}.json"), encoding="utf-8") as f:
            return json.load(f)

    def _rule(self):
        """the release's rules.md, whitespace folded: the one place the `verified` rule is stated (the manifest's
        verified_rule points at it rather than restating it)"""
        with open(os.path.join(self.out_dir, "rules.md"), encoding="utf-8") as f:
            return " ".join(f.read().split())


@NEEDS_LIBRARIES
class TestMovedWithAPose(unittest.TestCase):
    """A `~Moved to` file whose one placement turns or shifts its target (30028 to 30028b: a quarter turn about y and
    5 LDU over; 3464 and 3139: a quarter turn) ships its own part file, its target's snaps placed by that move, so a
    reader that places the old name reads the snaps where the part is. A move that is the identity (3023 to 3023b)
    stays a plain `moved_to`."""

    @classmethod
    def setUpClass(cls):
        from skridtvis import ldraw
        refs = ["30028.dat", "30028b.dat", "3464.dat", "3464b.dat", "3139.dat", "3139b.dat", "3023.dat", "3023b.dat",
                "76.dat", "u9053.dat", "6540.dat", "6540a.dat"]
        conn_release._iter_ldraw_refs = lambda root: list(refs)
        try:
            cls.index, cls.parts, cls.counts = conn_release.build_index_and_parts(ldraw.LIB)
        finally:
            conn_release._iter_ldraw_refs = _REAL_ITER_LDRAW_REFS

    def test_a_turned_move_carries_its_pose(self):
        from skridtvis import ldraw
        ident = {"pos": [0.0, 0.0, 0.0], "rot": [1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0]}
        checked = 0
        for old in ("30028", "3464", "3139"):
            with self.subTest(part=old):
                target, R, d = ldraw.alias_pose(old)
                if target not in self.parts:
                    # the target carries no snap in this copy of the data: nothing to place, a plain redirect
                    self.assertEqual(0, self.index[old]["snaps"])
                    continue
                checked += 1
                entry = self.index[old]
                self.assertNotIn("moved_to", entry)
                self.assertEqual(f"parts/{old}.json", entry["file"])
                mine = conn_release_check.world_snaps(ident, self.parts[old])
                posed = conn_release_check.world_snaps({"pos": list(d), "rot": list(R)}, self.parts[target])
                self.assertEqual(len(posed), len(mine))
                self.assertTrue(mine)
                for a, b in zip(mine, posed):
                    self.assertTrue(all(abs(x - y) <= 1e-9 for x, y in zip(a["pos"], b["pos"])), (a["pos"], b["pos"]))
                    self.assertTrue(all(abs(x - y) <= 1e-9 for x, y in zip(a["R"], b["R"])), (a["R"], b["R"]))
                self.assertEqual(old + ".dat", self.parts[old]["ref"])
        self.assertGreater(checked, 0, "no moved part with a turn carries snaps in this data")

    def test_a_mirroring_move_ships_proper_rotations(self):
        # 76 is u9053 mirrored in z, 6540 is 6540a turned and mirrored: every `ori` a release ships is a proper
        # rotation (determinant +1), the moved part's own file included
        for old in ("76", "6540"):
            with self.subTest(part=old):
                if old not in self.parts:
                    self.skipTest(f"{old} has no file of its own here")
                p = self.parts[old]
                oris = [s[4] if len(s) > 4 else p["shapes"][s[0]]["ori"] for s in p["snaps"]]
                self.assertTrue(oris)
                for o in oris:
                    self.assertGreater(conn_release._det3(o), 0.999, o)

    def test_an_identity_move_stays_a_redirect(self):
        self.assertEqual("3023b", self.index["3023"]["moved_to"])
        self.assertEqual("parts/3023b.json", self.index["3023"]["file"])
        self.assertNotIn("3023", self.parts)

    def test_the_counts_hold_the_moved_files(self):
        from skridtvis import conn_release_files as rf
        by_file = {f"parts/{k}.json": v for k, v in self.parts.items()}
        self.assertEqual(self.counts, rf.recount(self.index, by_file)["counts"])


class TestManifestIndex(ReleaseBuildTestCase):
    def test_index_covers_every_file_in_parts(self):
        parts_dir = os.path.join(self.out_dir, "parts")
        on_disk = set(os.listdir(parts_dir))
        referenced = set()
        for entry in self.manifest["index"].values():
            if entry.get("file"):
                referenced.add(os.path.basename(entry["file"]))
        self.assertEqual(referenced, on_disk)

    def test_moved_ref_points_at_its_targets_file(self):
        entry = self.manifest["index"]["3023"]
        self.assertEqual(entry["moved_to"], "3023b")
        self.assertEqual(entry["file"], "parts/3023b.json")
        target = self.manifest["index"]["3023b"]
        self.assertEqual(entry["snaps"], target["snaps"])
        self.assertEqual(entry["coverage"], target["coverage"])

    def test_counts_are_internally_consistent(self):
        counts = self.manifest["counts"]
        self.assertEqual(counts["parts"], len(self.manifest["index"]))
        with_snaps = sum(1 for e in self.manifest["index"].values() if e["snaps"])
        self.assertEqual(counts["with_snaps"], with_snaps)


class TestPartFilesRoundTrip(ReleaseBuildTestCase):
    """A baseplate round-trips with every stud at its position; the 3003
    and 3001 files equal conn.points."""

    def test_3811_baseplate_round_trips_every_stud(self):
        part = self._load_part("3811")
        conn._cache.clear()
        expected = conn.points("3811")
        self.assertEqual(len(part["snaps"]), len(expected))
        got = {tuple(snap[1:4]) for snap in part["snaps"]}
        want = {tuple(round(v, 4) for v in c.pos) for c in expected}
        self.assertEqual(got, want)
        for snap in part["snaps"]:
            shape = part["shapes"][snap[0]]
            self.assertEqual(shape["kind"], "cyl")
            self.assertEqual(shape["gender"], "M")

    def _assert_file_equals_points(self, name):
        part = self._load_part(name)
        conn._cache.clear()
        expected = conn.points(name)
        self.assertEqual(len(part["snaps"]), len(expected))
        for snap, c in zip(part["snaps"], expected):
            shape = part["shapes"][snap[0]]
            self.assertEqual(shape["kind"], c.kind)
            self.assertEqual(shape["gender"], c.gender)
            self.assertEqual(shape["caps"], c.caps)
            self.assertEqual(shape["center"], bool(c.center))
            self.assertEqual(shape["slide"], bool(c.slide))
            self.assertEqual(shape["group"], c.group)
            got_secs = shape["secs"]
            want_secs = ([list(s[:1]) + [round(n, 4) for n in s[1:]] for s in c.secs]
                         if c.secs and shape["secs"] is not None else None)
            self.assertEqual(got_secs, want_secs)
            got_pos = tuple(snap[1:4])
            want_pos = tuple(round(v, 4) for v in c.pos)
            self.assertEqual(got_pos, want_pos)
            got_ori = tuple(snap[4]) if len(snap) > 4 else tuple(shape["ori"])
            # the release writer negates the local X
            # column when conn.py's own internal R has determinant -1 (a
            # genuine reflection, real geometry conn.py's own matcher reads
            # correctly either way), so a proper (det +1) rotation always
            # ships; conn.points() itself is untouched, so the expected
            # value here goes through the identical transform.
            want_ori = tuple(round(v, 4) for v in conn_release._proper_rotation(c.R))
            self.assertEqual(got_ori, want_ori)

    def test_3001_file_equals_conn_points(self):
        self._assert_file_equals_points("3001")

    def test_3003_file_equals_conn_points(self):
        self._assert_file_equals_points("3003")

    def test_shapes_are_deduplicated(self):
        # 3001's own 8 top studs are all the same shape (kind/gender/secs/
        # etc. identical, all sharing one orientation): one shape entry, 8
        # snap instances.
        part = self._load_part("3001")
        male_shape_idxs = {snap[0] for snap in part["snaps"]
                            if part["shapes"][snap[0]]["gender"] == "M"}
        self.assertEqual(len(male_shape_idxs), 1)


class TestProvenanceInRelease(ReleaseBuildTestCase):
    """(a review finding): a real release build carries the
    provenance fix, not just conn.py's own is_stud_system in isolation."""

    def test_technic_pins_ship_unverified_unless_named_in_1_12(self):
        """stud-system provenance never verifies a Technic pin; since 0.3.4 only the rows rules.md 1.12 names do
        (2780's centred whole-pin row), and its half rows and 3673's and 4274's stay unverified."""
        for name in ("3673", "2780", "4274"):
            part = self._load_part(name)
            self.assertTrue(part["shapes"])
            for shape in part["shapes"]:
                named = (HAS_PIN_TABLE and name == "2780" and shape["gender"] == "M" and shape["center"]
                         and len(shape["secs"]) == 5)
                self.assertEqual(shape["verified"], named, f"{name}'s own shape {shape}")

    def test_3001_ships_fully_verified(self):
        part = self._load_part("3001")
        self.assertTrue(all(s["verified"] for s in part["shapes"]),
            f"3001's own shapes should all verify: {part['shapes']}")

    def test_85861_stud_and_bore_verified(self):
        # 85861 also carries a third shape, its own R8 5 outer collar (a
        # real, different connector, not part of the stud system by any of
        # the categories): that one correctly stays unverified.
        part = self._load_part("85861")
        stud = next(s for s in part["shapes"] if s["gender"] == "M" and s["secs"] == [["R", 6.0, 4.0]])
        bore = next(s for s in part["shapes"] if s["gender"] == "F")
        self.assertTrue(stud["verified"])
        self.assertTrue(bore["verified"])

    def test_manifest_verified_rule_points_at_the_rule_text(self):
        # the manifest points at rules.md 1.7 instead of restating it; the rule text says provenance
        self.assertIn("rules.md 1.7", self.manifest["verified_rule"])
        self.assertIn("does not restate", self.manifest["verified_rule"])
        self.assertIn("radius alone", self._rule())
        self.assertIn("where it comes from", self._rule())


class TestOrthonormalCheckRejects(ReleaseBuildTestCase):
    """--check rejects a non-orthonormal ori."""

    def test_fresh_release_has_only_orthonormal_ori(self):
        ok, bad = conn_release_check.check_orthonormal_ori(self.out_dir)
        self.assertTrue(ok, bad)

    def test_planted_scaled_ori_fails_check(self):
        planted_parent = tempfile.mkdtemp(prefix="skridtvis_conn_release_ortho_")
        self.addCleanup(shutil.rmtree, planted_parent, ignore_errors=True)
        planted_dir = os.path.join(planted_parent, "release")
        shutil.copytree(self.out_dir, planted_dir)

        part_path = os.path.join(planted_dir, "parts", "3001.json")
        with open(part_path, encoding="utf-8") as f:
            part = json.load(f)
        part["shapes"][0]["ori"] = [1.0, 0.0, 0.0, 0.0, -5.0, 0.0, 0.0, 0.0, 1.0]
        with open(part_path, "w", encoding="utf-8") as f:
            json.dump(part, f)

        ok, bad = conn_release_check.check_orthonormal_ori(planted_dir)
        self.assertFalse(ok)
        self.assertTrue(any(f == "parts/3001.json" for (f, _what, _ori, _reason) in bad))

        ok, report = conn_release_check.check(planted_dir)
        self.assertFalse(ok)
        self.assertIn("bad ori", report)
        self.assertIn("FAIL", report)


class TestPlantedScaledProperOri(ReleaseBuildTestCase):
    """mutation survivors: the orthonormal check had no test of its
    own (the only planted ori, [1,0,0,0,-5,0,0,0,1], also has det -5, so the
    determinant check alone caught it). A scaled matrix with det +1."""

    def test_planted_det_plus_one_non_orthonormal_ori_fails_check(self):
        planted_parent = tempfile.mkdtemp(prefix="skridtvis_conn_release_det1_")
        self.addCleanup(shutil.rmtree, planted_parent, ignore_errors=True)
        planted_dir = os.path.join(planted_parent, "release")
        shutil.copytree(self.out_dir, planted_dir)
        part_path = os.path.join(planted_dir, "parts", "3001.json")
        with open(part_path, encoding="utf-8") as f:
            part = json.load(f)
        ori = [2.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 0.5]
        self.assertAlmostEqual(conn_release_check._det3(ori), 1.0)
        part["shapes"][0]["ori"] = ori
        with open(part_path, "w", encoding="utf-8") as f:
            json.dump(part, f)
        ok, bad = conn_release_check.check_orthonormal_ori(planted_dir)
        self.assertFalse(ok)
        self.assertTrue(any(f == "parts/3001.json" and reason == "not orthonormal"
                            for (f, _what, _ori, reason) in bad))


class TestOneContactOneEdgeInChecker(ReleaseBuildTestCase):
    """(a review finding): conn_release_check.py implements
    an earlier version ("one contact, one edge") from scratch too, not just conn.py."""

    def test_fresh_release_passes_the_coaxial_duplicate_vector(self):
        ok, report = conn_release_check.check(self.out_dir)
        self.assertTrue(ok, report)
        self.assertIn("coaxial_duplicate_socket_collapses_to_one_edge", report)

    def test_removing_the_dedupe_fails_only_the_coaxial_vectors(self):
        # CHANGED earlier: the reverse-order twin of the
        # coaxial vector depends on the dedupe too, so exactly those TWO
        # vectors fail now (was: exactly one). Still an exact set.
        # CHANGED earlier, a project decision: 4070's back
        # opening vector depends on the dedupe too (a stud there meets the
        # derived S 6 12 and the composite channel alike), so exactly THREE
        # fail (was: two). Still an exact set.
        orig = conn_release_check.one_contact_one_edge
        conn_release_check.one_contact_one_edge = lambda _world, matches: matches
        try:
            ok, report = conn_release_check.check(self.out_dir)
        finally:
            conn_release_check.one_contact_one_edge = orig
        self.assertFalse(ok)
        lines = report.splitlines()
        fails = [ln for ln in lines if "[FAIL]" in ln]
        self.assertEqual(len(fails), 3, fails)
        self.assertIn("coaxial_duplicate_socket_collapses_to_one_edge", fails[0])
        self.assertIn("coaxial_duplicate_socket_reverse_order", fails[1])
        self.assertIn("stud_in_4070_back_opening", fails[2])


class TestProperRotationCheckRejects(ReleaseBuildTestCase):
    """(a review finding): --check rejects any ori with
    determinant < 0, not only non-orthonormal ones."""

    def test_fresh_release_has_no_negative_determinant_ori(self):
        ok, bad = conn_release_check.check_orthonormal_ori(self.out_dir)
        self.assertTrue(ok, bad)

    def test_3001_tube_ships_determinant_plus_one(self):
        # 3001's own 3 tube-derived snaps merge, by shape, into the same
        # entry as the real antistud (identical kind/gender/secs/etc.
        # except orientation), so each carries its own ori OVERRIDE (the
        # 5th tuple element) rather than a separate shape -- that override
        # is where the determinant -1 bug actually lived.
        part = self._load_part("3001")
        # a shape now carries its `source`, so the 3 derived tube snaps no longer merge into the shadow
        # antistud's shape; they share a `derived` shape of their own and carry its ori (or an override of it)
        tubes = [snap[4] if len(snap) > 4 else part["shapes"][snap[0]]["ori"] for snap in part["snaps"]
                 if part["shapes"][snap[0]].get("source") == "derived"]
        self.assertEqual(len(tubes), 3)
        for ori in tubes:
            det = (ori[0] * (ori[4] * ori[8] - ori[5] * ori[7])
                   - ori[1] * (ori[3] * ori[8] - ori[5] * ori[6])
                   + ori[2] * (ori[3] * ori[7] - ori[4] * ori[6]))
            self.assertAlmostEqual(det, 1.0, places=6)
            # the Y column is unchanged by the X-only fix, so the
            # snap's own axis (-Y column) still reads world +Y: a tube
            # snap seated flush still spans y=4 to y=24, exactly as before.
            self.assertAlmostEqual(ori[1], 0.0, places=6)
            self.assertAlmostEqual(ori[4], -1.0, places=6)
            self.assertAlmostEqual(ori[7], 0.0, places=6)

    def test_3010_pin_ships_determinant_plus_one(self):
        part = self._load_part("3010")
        pin_shapes = [s for s in part["shapes"] if s["gender"] == "M" and s["secs"] == [["R", 4.0, 20.0]]]
        self.assertTrue(pin_shapes)
        for shape in pin_shapes:
            ori = shape["ori"]
            det = (ori[0] * (ori[4] * ori[8] - ori[5] * ori[7])
                   - ori[1] * (ori[3] * ori[8] - ori[5] * ori[6])
                   + ori[2] * (ori[3] * ori[7] - ori[4] * ori[6]))
            self.assertAlmostEqual(det, 1.0, places=6)

    def test_planted_negative_determinant_fails_check(self):
        planted_parent = tempfile.mkdtemp(prefix="skridtvis_conn_release_r7_")
        self.addCleanup(shutil.rmtree, planted_parent, ignore_errors=True)
        planted_dir = os.path.join(planted_parent, "release")
        shutil.copytree(self.out_dir, planted_dir)

        part_path = os.path.join(planted_dir, "parts", "3001.json")
        with open(part_path, encoding="utf-8") as f:
            part = json.load(f)
        # a genuine reflection (orthonormal, determinant -1): must now fail
        # even though it would have passed the weaker check.
        part["shapes"][0]["ori"] = [1.0, 0.0, 0.0, 0.0, -1.0, 0.0, 0.0, 0.0, 1.0]
        with open(part_path, "w", encoding="utf-8") as f:
            json.dump(part, f)

        ok, bad = conn_release_check.check_orthonormal_ori(planted_dir)
        self.assertFalse(ok)
        self.assertTrue(any(f == "parts/3001.json" and "determinant" in reason
                             for (f, _what, _ori, reason) in bad))


class TestModelVectorsHaveThreeOrMoreParts(ReleaseBuildTestCase):
    def test_every_model_vector_has_at_least_three_placements(self):
        with open(os.path.join(self.out_dir, "vectors.json"), encoding="utf-8") as f:
            vectors = json.load(f)
        self.assertTrue(vectors["models"])
        for case in vectors["models"]:
            self.assertGreaterEqual(len(case["placements"]), 3,
                f"model vector {case['name']} has only {len(case['placements'])} parts")


class TestVectorsCarryDerivation(ReleaseBuildTestCase):
    def test_every_vector_has_a_derivation_field(self):
        with open(os.path.join(self.out_dir, "vectors.json"), encoding="utf-8") as f:
            vectors = json.load(f)
        for case in vectors["pairs"] + vectors["models"]:
            derivation = case["expect"].get("derivation")
            self.assertTrue(derivation and len(derivation) > 20,
                f"{case['name']} is missing a real derivation")


class TestAliasOfNote(ReleaseBuildTestCase):
    """said the library has no alias headers. an earlier version (verification
    report): it has 495 (`=`-titled `Part Alias` / `Shortcut Alias`). Both
    assertions of this class are CHANGED by the ruling ("the manifest note
    and the test that says 'no aliases' are corrected"): the note now states
    that aliases are resolved, and alias entries carry `alias_of`."""

    def test_manifest_alias_of_note_states_aliases_are_resolved(self):
        # was: "no distinct alias" in the note (false premise)
        self.assertIn("alias_of_note", self.manifest)
        note = self.manifest["alias_of_note"].lower()
        self.assertIn("alias", note)
        self.assertNotIn("no distinct alias", note)
        self.assertIn("alias_of", self.manifest["alias_of_note"])

    def test_alias_entries_carry_alias_of(self):
        # was: test_no_index_entry_carries_alias_of (inverted per an earlier version)
        entry = self.manifest["index"]["64289"]
        self.assertEqual(entry["alias_of"], "40490")
        self.assertEqual(entry["file"], "parts/40490.json")
        self.assertEqual(entry["snaps"], self.manifest["index"]["40490"]["snaps"])
        self.assertNotIn("moved_to", entry)
        self.assertFalse(os.path.exists(os.path.join(self.out_dir, "parts", "64289.json")))

    def test_obsolete_alias_titled_tilde_equals_is_an_alias_too(self):
        # 4106.dat: "~=Magnet Cylindrical Casing (Obsolete)", Part Alias,
        # one identity type-1 line to 2959.dat.
        self.assertEqual(self.manifest["index"]["4106"].get("alias_of"), "2959")


class TestCheckSelfTest(ReleaseBuildTestCase):
    """--check passes on a fresh release; a planted wrong vector fails it."""

    def test_check_passes_on_fresh_release(self):
        ok, report = conn_release_check.check(self.out_dir)
        self.assertTrue(ok, report)
        self.assertIn("0 failed", report)

    def test_planted_wrong_vector_fails_check(self):
        planted_parent = tempfile.mkdtemp(prefix="skridtvis_conn_release_planted_")
        self.addCleanup(shutil.rmtree, planted_parent, ignore_errors=True)
        planted_dir = os.path.join(planted_parent, "release")
        shutil.copytree(self.out_dir, planted_dir)

        vectors_path = os.path.join(planted_dir, "vectors.json")
        with open(vectors_path, encoding="utf-8") as f:
            vectors = json.load(f)
        case = next(c for c in vectors["pairs"] if c["name"] == "brick_on_brick_offset_ten_ldu")
        self.assertIsNone(case["expect"]["pairs"], "sanity: this case really expects no edge")
        case["expect"]["pairs"] = [[[0, 0], [1, 0]]]
        with open(vectors_path, "w", encoding="utf-8") as f:
            json.dump(vectors, f)

        ok, report = conn_release_check.check(planted_dir)
        self.assertFalse(ok)
        self.assertIn("brick_on_brick_offset_ten_ldu", report)
        self.assertIn("FAIL", report)


class TestCheckerRefusesWhatItCannotCheck(ReleaseBuildTestCase):
    """(the null-freedom guard) and an earlier version (an unknown ref)."""

    def _planted(self, mutate):
        planted_parent = tempfile.mkdtemp(prefix="skridtvis_conn_release_c23_")
        self.addCleanup(shutil.rmtree, planted_parent, ignore_errors=True)
        planted_dir = os.path.join(planted_parent, "release")
        shutil.copytree(self.out_dir, planted_dir)
        vectors_path = os.path.join(planted_dir, "vectors.json")
        with open(vectors_path, encoding="utf-8") as f:
            vectors = json.load(f)
        mutate(vectors)
        with open(vectors_path, "w", encoding="utf-8") as f:
            json.dump(vectors, f)
        _reseal(planted_dir)  # the vector is under test here, not the sums
        return conn_release_check.check(planted_dir)

    def test_expected_null_freedom_is_checked(self):
        # a pair vector that expects edges but states freedom null was
        # never compared (`if want and ...`); it must fail now.
        def mutate(v):
            case = next(c for c in v["pairs"] if c["name"] == "brick_on_brick_flush")
            self.assertTrue(case["expect"]["pairs"])
            case["expect"]["freedom"] = None
        ok, report = self._planted(mutate)
        self.assertFalse(ok)
        self.assertIn("brick_on_brick_flush", [ln for ln in report.splitlines() if "[FAIL]" in ln][0])

    def test_unknown_ref_fails_the_case(self):
        # a misspelt ref (letter O for zero) is not in the release; a
        # case that expects "none" must not pass on an empty part.
        def mutate(v):
            case = next(c for c in v["pairs"] if c["name"] == "brick_on_brick_offset_ten_ldu")
            case["placements"][1]["ref"] = "3O01.dat"
        ok, report = self._planted(mutate)
        self.assertFalse(ok)
        fails = [ln for ln in report.splitlines() if "[FAIL]" in ln]
        self.assertEqual(len(fails), 1, fails)
        self.assertIn("3O01", fails[0])


class TestIndexInvariants(ReleaseBuildTestCase):
    """every `moved_to`/`alias_of` names an index key,
    every part file's name is an index key and matches its own `ref`."""

    def test_every_redirect_target_is_an_index_key(self):
        idx = self.manifest["index"]
        for key, e in idx.items():
            for rel in ("moved_to", "alias_of"):
                if rel in e:
                    self.assertIn(e[rel], idx, f"{key}: {rel} {e[rel]} is not an index key")

    def test_every_file_name_is_an_index_key_and_its_ref(self):
        idx = self.manifest["index"]
        for fn in os.listdir(os.path.join(self.out_dir, "parts")):
            stem = fn[:-5]
            self.assertIn(stem, idx, f"{fn} is not named for an index key")
            part = self._load_part(stem)
            self.assertEqual(conn_release.release_name(part["ref"]), stem)

    def test_subpart_moved_to_resolves_under_s(self):
        e = self.manifest["index"]["s__2739bs01"]
        self.assertEqual(e["moved_to"], "s__32005s01")
        self.assertEqual(e["file"], self.manifest["index"]["s__32005s01"]["file"])

    def test_moved_to_a_primitive_is_known_without_a_file(self):
        e = self.manifest["index"]["s__logolegos02"]
        self.assertIsNone(e["file"])
        self.assertNotIn("moved_to", e)
        self.assertIn("logo-lego-2", e["reason"])


class TestManifestMetadata(ReleaseBuildTestCase):
    """(ldraw_release) (verified_rule states the numbers),
    an earlier version (known limitations with counts) (ATTRIBUTION.md)."""

    def test_ldraw_release_is_the_newest_update(self):
        rel = self.manifest["ldraw_release"]
        self.assertRegex(rel, r"^\d{4}-\d{2}$")
        self.assertNotEqual(rel, "2026-05-29")
        for ref in _SMALL_REFS:
            path = conn_release.ldraw._find(ref)
            for ln in conn_release.ldraw._lines(path)[:20]:
                if "!LDRAW_ORG" in ln and "UPDATE" in ln:
                    self.assertGreaterEqual(rel, ln.split("UPDATE", 1)[1].strip()[:7], ref)

    def test_verified_rule_states_the_exact_numbers(self):
        rule = self._rule()
        for needle in ("0.01", "S 16", "caps=one", "slide", "group", "aStud", "R 6 4"):
            self.assertIn(needle, rule)

    def test_known_limitations_listed_with_counts(self):
        lim = self.manifest["known_limitations"]
        for key in ("unverified_single_r64_males", "unverified_composite_males_with_r64",
                    "unverified_composite_females_r6_or_s6_first"):
            self.assertIn("snaps", lim[key])
            self.assertIn("parts", lim[key])
        self.assertIn("6141", lim["unverified_composite_males_with_r64"]["examples"])

    def test_attribution_credits_the_set_models_and_the_trademarks(self):
        with open(os.path.join(self.out_dir, "ATTRIBUTION.md"), encoding="utf-8") as f:
            text = f.read()
        has_sets = any(sh["source"] == "sets" for f in os.listdir(os.path.join(self.out_dir, "parts"))
                       for sh in self._load_part(f[:-5])["shapes"])
        for needle in ("LDCad Shadow Library", "LDraw Parts Library", "CC BY 2.0", "CC BY 4.0", "does not sponsor"):
            self.assertIn(needle, text)
        for needle in ("Official Model Repository", "aggregation of part-pair relative poses"):
            # the models' credit is written exactly when the cut holds a row read from them
            self.assertEqual(has_sets, needle in text, needle)

    def test_verified_note_numbers_are_the_manifest_counts(self):
        # every number in the note is one the manifest states, recomputed from the part files
        import re
        note = self.manifest["verified_note"]
        v = self.manifest["counts_by_word"]["verified_snaps_by_word"]
        vc = self.manifest["verified_counts"]
        self.assertIn(f"In this release {sum(v.values())} snaps are verified ({vc['M']} male, {vc['F']} female)", note)
        self.assertEqual(sum(v.values()), vc["M"] + vc["F"])
        words = re.search(r"by word (.*?); by kind", note).group(1)
        self.assertEqual({k: n for k, n in v.items() if n},
                         {w: int(n) for w, n in (x.rsplit(" ", 1) for x in words.split(", "))})
        self.assertNotIn("only 4 more rows", note)
        self.assertIn("rules.md 1.7", note)

    @unittest.skipUnless(HAS_PIN_TABLE, NO_PIN_TABLE)
    def test_verified_note_names_the_parts_with_verified_pin_and_axle_rows(self):
        parts = {f[:-5]: self._load_part(f[:-5]) for f in os.listdir(os.path.join(self.out_dir, "parts"))}
        want = sorted(k for k, p in parts.items()
                      if any(sh["verified"] and sh["word"] in ("pin", "axle") for sh in p["shapes"]))
        self.assertTrue(want, "sanity: the small cut holds a verified pin or axle row")
        note = self.manifest["verified_note"]
        for k in want:
            self.assertIn(f"{k} (", note)
        self.assertNotIn("3673 (", note)

    def test_the_note_from_no_parts_says_none(self):
        note = conn_release.word_manifest({})["verified_note"]
        self.assertIn("In this release 0 snaps are verified (0 male, 0 female)", note)
        self.assertIn("verified pin or axle row: none", note)

    def test_commit_is_a_sha_from_a_checkout_and_null_otherwise(self):
        import re
        from skridtvis import provenance
        repo = os.path.dirname(os.path.dirname(os.path.abspath(conn_release.__file__)))
        sha, _dirty = provenance.git_top_commit(repo)
        if sha is None:
            self.assertIsNone(self.manifest["skridtvis_commit"])
            self.assertNotIn("skridtvis_tree_dirty", self.manifest)
        else:
            self.assertRegex(self.manifest["skridtvis_commit"], r"^[0-9a-f]{40}$")
            self.assertIsInstance(self.manifest["skridtvis_tree_dirty"], bool)
        self.assertNotIn("cut_from", self.manifest)
        # a copy of the package outside any checkout records no commit, never "unknown"
        tmp = tempfile.mkdtemp(prefix="skridtvis_nocheckout_")
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        os.makedirs(os.path.join(tmp, "skridtvis"))
        shutil.copyfile(os.path.join(repo, "skridtvis", "conn_rules.md"), os.path.join(tmp, "skridtvis", "conn_rules.md"))
        prov = conn_release.cut_provenance(tmp, tmp, conn_release.ldraw.LIB)
        self.assertIsNone(prov["skridtvis_commit"])
        self.assertNotIn("skridtvis_tree_dirty", prov)
        self.assertFalse(re.search("unknown", json.dumps(prov)))

    def test_attribution_credits_both_cc_by_licences_and_the_modification(self):
        with open(os.path.join(self.out_dir, "ATTRIBUTION.md"), encoding="utf-8") as f:
            text = " ".join(f.read().split())
        for needle in ("https://creativecommons.org/licenses/by/2.0/", "https://creativecommons.org/licenses/by/4.0/",
                       "https://library.ldraw.org/", "so they are a modification of it", "Roland Melkert and contributors",
                       "https://github.com/RolandMelkert/LDCadShadowLibrary"):
            self.assertIn(needle, text)
        self.assertNotIn("never a mesh or shape itself", text)
        self.assertNotIn("Rebrickable", text)

    def test_attribution_lists_derived_parts_and_true_primitive_sentences(self):
        with open(os.path.join(self.out_dir, "ATTRIBUTION.md"), encoding="utf-8") as f:
            text = f.read()
        self.assertNotIn("stud17a.dat`/", text)
        self.assertIn("stud4od.dat", text)
        self.assertIn("stud18a.dat", text)
        self.assertIn("R 7 2 _L 8 2", text)
        derived = text.split("## Parts carrying engine-derived snaps", 1)[1]
        self.assertIn("3001", derived)
        self.assertNotIn("3024,", derived)


class TestSelfCoincidenceCheck(ReleaseBuildTestCase):
    """control 3: no verified female of a part may coincide (same
    position, same axis, a section of the same family and radius
    overlapping) with a male of the same part, shortcuts aside."""

    def test_small_release_has_no_self_coincident_verified_female(self):
        for fn in os.listdir(os.path.join(self.out_dir, "parts")):
            part = self._load_part(fn[:-5])
            if conn_release.release_name(part["ref"]) in conn_release.SELF_COINCIDENCE_EXEMPT:
                continue
            self.assertEqual(conn_release.self_coincident_verified_females(part), [], fn)

    def test_a_planted_phantom_is_found(self):
        part = self._load_part("3024")
        stud_i = next(i for i, sn in enumerate(part["snaps"]) if part["shapes"][sn[0]]["gender"] == "M")
        stud = part["snaps"][stud_i]
        shape = dict(part["shapes"][stud[0]], gender="F", verified=True)
        part["shapes"].append(shape)
        part["snaps"].append([len(part["shapes"]) - 1] + stud[1:4])
        hits = conn_release.self_coincident_verified_females(part)
        self.assertEqual(hits, [(len(part["snaps"]) - 1, stud_i)])

    def test_build_refuses_a_release_with_a_phantom(self):
        tmp = tempfile.mkdtemp(prefix="skridtvis_conn_release_phantom_")
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        out = os.path.join(tmp, "0.1.0-phantom")
        orig = conn_release.self_coincident_verified_females
        conn_release.self_coincident_verified_females = lambda part: [(0, 0)]
        try:
            with self.assertRaises(ValueError):
                conn_release.build(out, version="0.1.0-phantom")
        finally:
            conn_release.self_coincident_verified_females = orig
        self.assertFalse(os.path.exists(out))


@NEEDS_LIBRARIES
class TestAtomicWrite(unittest.TestCase):
    def setUp(self):
        conn_release._iter_ldraw_refs = _iter_small
        self.addCleanup(setattr, conn_release, "_iter_ldraw_refs", _REAL_ITER_LDRAW_REFS)
        self.tmp_parent = tempfile.mkdtemp(prefix="skridtvis_conn_release_atomic_")
        self.addCleanup(shutil.rmtree, self.tmp_parent, ignore_errors=True)

    def test_refuses_to_overwrite_an_existing_version_folder(self):
        out = os.path.join(self.tmp_parent, "0.1.0-once")
        conn._cache.clear()
        conn_release.build(out, version="0.1.0-once")
        with self.assertRaises(FileExistsError):
            conn_release.build(out, version="0.1.0-once")

    def test_a_failure_mid_write_leaves_no_version_folder(self):
        out = os.path.join(self.tmp_parent, "0.1.0-fails")

        def boom(*_a, **_kw):
            raise RuntimeError("simulated failure")

        orig = conn_release.write_attribution
        conn_release.write_attribution = boom
        try:
            conn._cache.clear()
            with self.assertRaises(RuntimeError):
                conn_release.build(out, version="0.1.0-fails")
        finally:
            conn_release.write_attribution = orig

        self.assertFalse(os.path.exists(out))
        leftover = [n for n in os.listdir(self.tmp_parent) if n.startswith(".conn-release-build-")]
        self.assertEqual(leftover, [], "a failed build must not leave its temp directory behind")



@NEEDS_LIBRARIES
class TestCheckerRuleUnits(unittest.TestCase):
    """the JSON-only
    checker's own rule functions, probed directly, no release needed."""

    def test_centre_socket_exception_is_system_16_only(self):
        # a ruling: rules 1.2's 2x2-centre exception applies to S 16 only.
        fit = conn_release_check._section_fit
        self.assertTrue(fit("S", 16.0, "R", 6.0))
        self.assertTrue(fit("S", 16.0, "A", 6.0))
        for r in (10.0, 12.0, 24.0, 36.0):
            self.assertFalse(fit("S", r, "R", 6.0), f"S {r} must not take a stud")


    def _raw_pair_matches(self, lift):
        # 3024 on 3001's stud at local (-10, 0, 10) under a raw
        # 90-degree turn about Z (cos 90 = 6.123233995736766e-17 kept),
        # lifted `lift` above flush: overlap 4 - lift.
        import math
        c, s = math.cos(math.radians(90.0)), math.sin(math.radians(90.0))
        R = [c, -s, 0.0, s, c, 0.0, 0.0, 0.0, 1.0]
        local = (-10.0, -8.0 - lift, 10.0)
        pos = [R[0] * local[0] + R[1] * local[1] + R[2] * local[2],
               R[3] * local[0] + R[4] * local[1] + R[5] * local[2],
               R[6] * local[0] + R[7] * local[1] + R[8] * local[2]]
        conn._cache.clear()
        p3001, _ = conn_release.part_release_data("3001")
        p3024, _ = conn_release.part_release_data("3024")
        wa = conn_release_check.world_snaps({"pos": [0.0, 0.0, 0.0], "rot": R}, p3001)
        wb = conn_release_check.world_snaps({"pos": pos, "rot": R}, p3024)
        return [(i, j) for i, a in enumerate(wa) for j, b in enumerate(wb)
                if conn_release_check.snaps_match(a, b)]

    def test_eps_one_ldu_meets_under_a_raw_turned_frame(self):
        self.assertEqual(len(self._raw_pair_matches(3.0)), 1)

    def test_eps_point_nine_refused_under_a_raw_turned_frame(self):
        self.assertEqual(self._raw_pair_matches(3.1), [])


    def _world(self, placements):
        conn._cache.clear()
        world = []
        for ref, pos in placements:
            part, _ = conn_release.part_release_data(ref)
            world.append(conn_release_check.world_snaps(
                {"pos": list(pos), "rot": [1, 0, 0, 0, 1, 0, 0, 0, 1]}, part))
        return world

    def test_tie_goes_to_lower_snap_id_whatever_the_match_order(self):
        # a stud pushed flush into 3062b's socket overlaps its coaxial
        # snaps 1 and 2 by 4.0 each; the kept female is snap 1 whichever
        # order the matches arrive in.
        world = self._world([("3024", (0.0, 24.0, 0.0)), ("3062b", (0.0, 0.0, 0.0))])
        matches = [(0, p, 1, q) for p, a in enumerate(world[0]) for q, b in enumerate(world[1])
                   if conn_release_check.snaps_match(a, b)]
        self.assertEqual(sorted(q for (_i, _p, _j, q) in matches), [1, 2])
        for ordered in (matches, list(reversed(matches))):
            kept = conn_release_check.one_contact_one_edge(world, ordered)
            self.assertEqual([q for (_i, _p, _j, q) in kept], [1])

    def test_pair_freedom_most_constrained_over_coaxial_edges(self):
        # one step90 edge and one free edge on one axis line give step90
        # in either order.
        world = self._world([("3705", (-50.0, 0.0, 0.0)), ("32054", (0.0, 0.0, 0.0))])
        axle = next(s for s in world[0] if s["kind"] == "cyl")
        ahole = next(s for s in world[1] if s["gender"] == "F" and s["secs"][0][0] == "A")
        rhole = dict(ahole, secs=[["R", 6.0, ahole["secs"][0][2]]])
        self.assertEqual(conn_release_check.freedom(axle, ahole)["rotate"], "step90")
        self.assertEqual(conn_release_check.freedom(axle, rhole)["rotate"], "free")
        for order in ([ahole, rhole], [rhole, ahole]):
            fr = conn_release_check.pair_freedom([(axle, f) for f in order])
            self.assertEqual(fr["rotate"], "step90")


    def _comb(self, seq, gender):
        return {"kind": "finger", "gender": gender, "group": None, "pos": (0.0, 0.0, 0.0),
                "R": (1, 0, 0, 0, 1, 0, 0, 0, 1), "fingers": {"seq": list(seq), "gender": gender}}

    def test_fingers_female_teeth_overlapping_refuse(self):
        # same-gender teeth of either gender refuse.
        self.assertFalse(conn_release_check._fingers_interleave(
            self._comb([10.0], "F"), self._comb([10.0], "F")))

    def test_fingers_exactly_one_ldu_meets_and_point_nine_refused(self):
        # summed opposite-gender overlap >= OVERLAP_MIN - EPS.
        self.assertTrue(conn_release_check._fingers_interleave(
            self._comb([1.0], "M"), self._comb([1.0], "F")))
        self.assertFalse(conn_release_check._fingers_interleave(
            self._comb([0.9], "M"), self._comb([0.9], "F")))


    def test_axle_radius_is_checked_in_an_axle_hole(self):

        fit = conn_release_check._section_fit
        self.assertTrue(fit("A", 6.0, "A", 6.0))
        self.assertFalse(fit("A", 9.0, "A", 6.0))
        self.assertFalse(fit("A", 6.0, "A", 4.0))

    def test_cyl_and_clip_group_mismatch_refused(self):
        # group honoured for cyl and clip; two absent groups are equal.
        world = self._world([("3024", (0.0, 0.0, 0.0)), ("3024", (0.0, -8.0, 0.0))])
        stud = next(s for s in world[0] if s["gender"] == "M")
        sock = next(s for s in world[1] if s["gender"] == "F")
        m = conn_release_check.snaps_match
        self.assertTrue(m(stud, sock))
        self.assertFalse(m(dict(stud, group="g1"), sock))
        self.assertFalse(m(stud, dict(sock, group="g1")))
        self.assertTrue(m(dict(stud, group="g1"), dict(sock, group="g1")))
        world = self._world([("4085c", (0.0, 0.0, 0.0)), ("4628", (0.0, 20.5, -20.0))])
        clip = next(s for s in world[0] if s["kind"] == "clip")
        bar = next(s for s in world[1] if s["kind"] == "cyl")
        self.assertTrue(m(bar, clip))
        self.assertFalse(m(bar, dict(clip, group="g1")))



# ---------------------------------------------------------------------------
# Review (after the rc3 re-verification,
# the verification notes).
# ---------------------------------------------------------------------------

def _verified_females(part):
    return [(i, part["shapes"][sn[0]]) for i, sn in enumerate(part["snaps"])
            if part["shapes"][sn[0]]["gender"] == "F" and part["shapes"][sn[0]]["verified"]]


class TestNoFalseDerivedAntiStud(ReleaseBuildTestCase):
    """the tube derivation honours X and Z scale; the male pin
    primitives (and inert stud17a) are not anti-studs."""

    def test_98220_duplo_bore_ships_no_verified_female(self):
        # CHANGED (Duplo and Scala do not ship):
        # was: 98220's part file ships no verified female (and not the phantom
        # F R 6 68). Now nothing of 98220 ships at all: no index key, no file.
        self.assertNotIn("98220", self.manifest["index"])
        self.assertFalse(os.path.exists(os.path.join(self.out_dir, "parts", "98220.json")))

    def test_98220_tube_is_not_derived(self):
        conn._cache.clear()
        self.assertEqual(conn._derive_tube_conns("98220"), [])
        self.assertIsNone(conn._xz_radius_scale((-2, 0, 0, 0, -17, 0, 0, 0, -2)))
        self.assertEqual(conn._xz_radius_scale((1, 0, 0, 0, -5, 0, 0, 0, 1)), 1.0)
        # a rotated column written to 3 or 4 decimals reads 0.9999 long
        # (2518c01's palm trunk): still one radius, still System size.
        self.assertIsNotNone(conn._xz_radius_scale((0.9999, 0, 0, 0, 1.5, 0, 0, 0, 1.0)))
        self.assertIsNone(conn._xz_radius_scale((1.2, 0, 0, 0, 1, 0, 0, 0, 1.0)))

    def test_2566_subparts_lose_their_phantom_socket(self):
        for key in ("s__2566s01", "s__2566bs01"):
            entry = self.manifest["index"][key]
            self.assertEqual(entry["snaps"], 0, key)
            self.assertIsNone(entry["file"], key)

    def test_pin_primitives_are_not_anti_stud_primitives(self):
        for prim in ("stud3.dat", "stud3a.dat", "stud17a.dat"):
            self.assertNotIn(prim, conn.ANTISTUD_PRIMS)
        self.assertEqual(conn.ANTISTUD_PRIMS, conn.TUBE_PRIMS)

    def test_3001_tubes_still_derived_and_verified(self):
        conn._cache.clear()
        tubes = conn._derive_tube_conns("3001")
        self.assertEqual(len(tubes), 3)
        self.assertTrue(all(t.secs == [("R", 6.0, 20.0)] for t in tubes))


class TestFullPrecision(ReleaseBuildTestCase):
    """the release writes geometry at full float precision."""

    def test_10679_snaps_equal_conn_points_exactly(self):
        part = self._load_part("10679")
        conn._cache.clear()
        pts = conn.points("10679")
        self.assertEqual(len(part["snaps"]), len(pts))
        for sn, c in zip(part["snaps"], pts):
            self.assertEqual(tuple(sn[1:4]), tuple(v + 0.0 for v in c.pos))
            ori = tuple(sn[4]) if len(sn) > 4 else tuple(part["shapes"][sn[0]]["ori"])
            self.assertEqual(ori, tuple(v + 0.0 for v in conn_release._proper_rotation(c.R)))
        self.assertEqual(part["snaps"][7][2], 10.019897769706013)

    def test_no_negative_zero_is_written(self):
        for fn in os.listdir(os.path.join(self.out_dir, "parts")):
            with open(os.path.join(self.out_dir, "parts", fn), encoding="utf-8") as f:
                self.assertNotIn("-0.0,", f.read().replace(" ", "").replace("\n", ""), fn)


@NEEDS_LIBRARIES
class TestParity(unittest.TestCase):
    """random placements of real parts give the same edges and the same
    pair freedom from conn.py on LDraw (full precision, FlatPart, no .ldr)
    and from conn_release_check on the part JSON (serialised and read back
    as the release writes it). Fixed seed; includes the 10679 socket at
    exactly 1.0 LDU of overlap."""

    POOL = ("3001 3003 3005 3010 3020 3022 3023b 3024 3062b 6141 98138 3068b 3070b 3700 3701 "
            "3673 2780 32054 3705 3706 4519 4274 3941 2825 4589 3262 10679 4085c 4628 87994 "
            "60596 60616a 44301b 44302a 22890 14704 3710 15573 85861 3665a 4733 87087 2351 "
            "6529 13608 15391 2859 3794b 4032a 2540 30374").split()
    N = 1200

    @classmethod
    def setUpClass(cls):
        import json as _json
        conn._cache.clear()
        cls.parts = {}
        for name in cls.POOL:
            d, _ = conn_release.part_release_data(name)
            if d["snaps"]:
                cls.parts[name] = _json.loads(_json.dumps(d))

    @staticmethod
    def _unit(v):
        import math
        n = math.sqrt(sum(x * x for x in v))
        return tuple(x / n for x in v)

    @staticmethod
    def _rod(axis, ang):
        import math
        x, y, z = axis
        c, s_ = math.cos(ang), math.sin(ang)
        C = 1 - c
        return (c + x * x * C, x * y * C - z * s_, x * z * C + y * s_,
                y * x * C + z * s_, c + y * y * C, y * z * C - x * s_,
                z * x * C - y * s_, z * y * C + x * s_, c + z * z * C)

    def _align(self, u, v):
        import math
        u, v = self._unit(u), self._unit(v)
        c = sum(u[i] * v[i] for i in range(3))
        ax = (u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2], u[0] * v[1] - u[1] * v[0])
        n = math.sqrt(sum(a * a for a in ax))
        if n < 1e-12:
            if c > 0:
                return (1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0)
            p = (1.0, 0.0, 0.0) if abs(u[0]) < 0.9 else (0.0, 0.0, 1.0)
            ax = self._unit((u[1] * p[2] - u[2] * p[1], u[2] * p[0] - u[0] * p[2], u[0] * p[1] - u[1] * p[0]))
            return self._rod(ax, math.pi)
        return self._rod(tuple(a / n for a in ax), math.atan2(n, c))

    def _conn_lane(self, pl):
        from skridtvis import ldr_io
        fps = [ldr_io.FlatPart(i + 1, p["ref"], "16", tuple(p["rot"]), tuple(p["pos"]), "")
               for i, p in enumerate(pl)]
        g = conn.graph(None, parts=fps)
        worlds = [conn.world(fp) for fp in fps]

        def sid(i, c):
            return next(k for k, w in enumerate(worlds[i]) if w == c)
        edges = {frozenset([(i, sid(i, ci)), (j, sid(j, cj))]) for (i, j, _k, ci, cj) in g.edges}
        fr = g.freedom(0, 1)
        if fr is not None:
            fr = (fr["rotate"], None if fr["slide"] is None else tuple(fr["slide"]))
        return edges, fr

    def _json_lane(self, pl):
        ck = conn_release_check
        world = [ck.world_snaps(p, self.parts[p["ref"][:-4]]) for p in pl]
        raw = [(0, a, 1, b) for a, sa in enumerate(world[0]) for b, sb in enumerate(world[1])
               if ck.snaps_match(sa, sb)]
        m = ck.one_contact_one_edge(world, raw)
        edges = {frozenset([(i, a), (j, b)]) for (i, a, j, b) in m}
        fr = ck.pair_freedom([(world[i][a], world[j][b]) for (i, a, j, b) in m]) if m else None
        if fr is not None:
            fr = (fr["rotate"], None if fr["slide"] is None else tuple(fr["slide"]))
        return edges, fr

    def _leg_case(self):
        leg = self.parts["10679"]
        sn = leg["snaps"][7]
        ori = sn[4] if len(sn) > 4 else leg["shapes"][sn[0]]["ori"]
        a = self._unit((-ori[1], -ori[4], -ori[7]))
        y = (-a[0], -a[1], -a[2])
        x = (1.0, 0.0, 0.0)
        z = (x[1] * y[2] - x[2] * y[1], x[2] * y[0] - x[0] * y[2], x[0] * y[1] - x[1] * y[0])
        rot = [x[0], y[0], z[0], x[1], y[1], z[1], x[2], y[2], z[2]]
        pos = [sn[1 + n] - 3.0 * a[n] for n in range(3)]
        return [{"ref": "10679.dat", "pos": [0.0, 0.0, 0.0], "rot": [1, 0, 0, 0, 1, 0, 0, 0, 1]},
                {"ref": "3024.dat", "pos": pos, "rot": rot}]

    def _random_case(self, rng):
        import math
        names = sorted(self.parts)
        for _ in range(200):
            pa, pb = rng.choice(names), rng.choice(names)
            A, B = self.parts[pa], self.parts[pb]
            ia, ib = rng.randrange(len(A["snaps"])), rng.randrange(len(B["snaps"]))
            sa, sb = A["shapes"][A["snaps"][ia][0]], B["shapes"][B["snaps"][ib][0]]
            kinds = {sa["kind"], sb["kind"]}
            if kinds == {"cyl"} and sa["gender"] != sb["gender"]:
                break
            if kinds == {"cyl", "clip"} or kinds == {"finger"} or kinds == {"gen"}:
                break
        else:
            return None
        frames = [
            (1, 0, 0, 0, 1, 0, 0, 0, 1), self._rod((0, 0, 1), math.pi / 2),
            self._rod((1, 0, 0), math.pi / 2), self._rod((0, 1, 0), math.pi / 4),
            self._rod(self._unit((1, 1, 1)), 2 * math.pi / 3),
            self._rod(self._unit((0.3, -0.8, 0.5)), 0.7), (-1, 0, 0, 0, 1, 0, 0, 0, 1)]
        G = rng.choice(frames)
        TA = [rng.choice([0.0, 13.25, -40.0]), rng.choice([0.0, 7.0]), rng.choice([0.0, -3.5])]

        def snap_axis_pos(part, i):
            sn = part["snaps"][i]
            ori = sn[4] if len(sn) > 4 else part["shapes"][sn[0]]["ori"]
            return self._unit((-ori[1], -ori[4], -ori[7])), sn[1:4]
        la, lpa = snap_axis_pos(A, ia)
        lb, lpb = snap_axis_pos(B, ib)
        mv = conn_release_check._mat_app
        mm = conn_release_check._mat_mul
        aw = self._unit(mv(G, la))
        pw = [mv(G, lpa)[n] + TA[n] for n in range(3)]
        target = tuple(rng.choice([1, 1, -1]) * v for v in aw)
        RB = mm(self._rod(target, math.radians(rng.choice([0, 0, 90, 45, 5, 8, 8.2, 180]))),
                self._align(lb, target))
        tilt = rng.choice([0, 0, 0, 5, 8.2])
        if tilt:
            perp = self._unit((aw[1] * 0.7 - aw[2] * 0.61, aw[2] * 0.37 - aw[0] * 0.7,
                               aw[0] * 0.61 - aw[1] * 0.37))
            RB = mm(self._rod(perp, math.radians(tilt)), RB)
        along = rng.choice([0, 1, -1, 2, -2, 3, -3, 4, -4, 0.5, 8, -8, 10, -10, 20, -20, 3.1, 2.9, 1.0])
        across = rng.choice([0, 0, 0, 0.4, 0.5, 0.6, 1.5])
        perp = self._unit((aw[1] * 0.35 - aw[2] * 0.93, aw[2] * 0.11 - aw[0] * 0.35,
                           aw[0] * 0.93 - aw[1] * 0.11))
        pbw = [pw[n] + along * aw[n] + across * perp[n] for n in range(3)]
        TB = [pbw[n] - mv(RB, lpb)[n] for n in range(3)]
        pl = [{"ref": pa + ".dat", "pos": TA, "rot": list(G)},
              {"ref": pb + ".dat", "pos": TB, "rot": list(RB)}]
        return pl if rng.random() < 0.5 else pl[::-1]

    def test_parity_1200_random_placements_and_the_10679_threshold(self):
        import random
        rng = random.Random(20260925)
        cases = [self._leg_case()]
        while len(cases) < self.N + 1:
            c = self._random_case(rng)
            if c is not None:
                cases.append(c)
        mismatches = []
        with_edge = 0
        for k, pl in enumerate(cases):
            q = self._conn_lane(pl)
            j = self._json_lane(pl)
            with_edge += bool(q[0])
            if q != j:
                mismatches.append((k, pl[0]["ref"], pl[1]["ref"], q, j))
        self.assertEqual(mismatches, [], f"{len(mismatches)} of {len(cases)} disagree "
                         f"(case 0 is the 10679 socket at 1.0)")
        leg_q = self._conn_lane(cases[0])
        self.assertEqual(len(leg_q[0]), 1, "the 10679 socket at exactly 1.0 must meet in conn.py")
        self.assertGreater(with_edge, 200)


class TestSelfCoincidenceAsWritten(ReleaseBuildTestCase):
    """the check is rules.md 1.7 as written: a verified female at the
    position of any male of the same part, whatever its section."""

    def test_27261_is_caught_without_its_exemption(self):
        part = self._load_part("27261")
        hits = conn_release.self_coincident_verified_females(part)
        self.assertTrue(hits)
        for (fid, mid) in hits:
            f = part["shapes"][part["snaps"][fid][0]]
            m = part["shapes"][part["snaps"][mid][0]]
            self.assertEqual(f["secs"], [["S", 6.0, 4.0]])
            self.assertEqual(m["secs"], [["R", 6.0, 5.0]])
        self.assertIn("27261", conn_release.SELF_COINCIDENCE_EXEMPT)
        self.assertTrue(conn_release.exempt_hits_ok(part, hits))

    def test_every_exempt_part_in_this_release_has_only_unverified_males(self):
        seen = 0
        for key in conn_release.SELF_COINCIDENCE_EXEMPT:
            path = os.path.join(self.out_dir, "parts", key + ".json")
            if not os.path.exists(path):
                continue
            if not HAS_PIN_TABLE and key in ODD_BEAMS:
                continue    # their centre hole is verified only by the pin table (rules.md 1.12), so nothing coincides
            part = self._load_part(key)
            hits = conn_release.self_coincident_verified_females(part)
            self.assertTrue(hits, f"{key} is exempt but nothing coincides")
            self.assertTrue(conn_release.exempt_hits_ok(part, hits), key)
            seen += 1
        self.assertGreaterEqual(seen, 4)

    def test_a_verified_coinciding_male_voids_the_exemption(self):
        part = self._load_part("27261")
        hits = conn_release.self_coincident_verified_females(part)
        mid = hits[0][1]
        part["shapes"][part["snaps"][mid][0]]["verified"] = True
        self.assertFalse(conn_release.exempt_hits_ok(part, hits))

    @unittest.skipUnless(HAS_PIN_TABLE, NO_PIN_TABLE)
    def test_odd_beam_centre_hole_meets_only_its_own_rail(self):
        """the centre pin hole of an odd beam sits at the midpoint of the
        beam's own crane-arm rail; that rail is the only male it meets, it
        ships unverified, and it crosses the hole at a right angle."""
        for key in ("32316", "40490"):
            part = conn_release.part_release_data(key)[0]
            hits = conn_release.self_coincident_verified_females(part)
            self.assertEqual(len(hits), 1, key)
            (fid, mid) = hits[0]
            f = part["shapes"][part["snaps"][fid][0]]
            m = part["shapes"][part["snaps"][mid][0]]
            self.assertTrue(f["verified"], key)
            self.assertEqual(f["word"], "pin", key)
            self.assertFalse(m["verified"], key)
            self.assertEqual(m["group"], "craneArmW20", key)
            self.assertEqual(m["secs"][0][:2], ["S", 10.0], key)
            fa = (f["ori"][1], f["ori"][4], f["ori"][7])
            ma = (m["ori"][1], m["ori"][4], m["ori"][7])
            self.assertLess(abs(sum(a * b for a, b in zip(fa, ma))), 0.15, key)
            self.assertIn(key, conn_release.SELF_COINCIDENCE_EXEMPT)
            self.assertTrue(conn_release.exempt_hits_ok(part, hits), key)

    def test_different_family_and_direction_still_coincide(self):
        part = self._load_part("3024")
        stud_i = next(i for i, sn in enumerate(part["snaps"]) if part["shapes"][sn[0]]["gender"] == "M")
        stud = part["snaps"][stud_i]
        shape = dict(part["shapes"][stud[0]], gender="F", verified=True, secs=[["S", 6.0, 4.0]],
                     ori=[1.0, 0.0, 0.0, 0.0, -1.0, 0.0, 0.0, 0.0, -1.0])
        part["shapes"].append(shape)
        part["snaps"].append([len(part["shapes"]) - 1, stud[1], stud[2] + 0.4, stud[3]])
        hits = conn_release.self_coincident_verified_females(part)
        self.assertEqual(hits, [(len(part["snaps"]) - 1, stud_i)])
        part["snaps"][-1][2] = stud[2] + 0.6
        self.assertEqual(conn_release.self_coincident_verified_females(part), [])


class TestDataAndText(ReleaseBuildTestCase):
    """(data and text) and an earlier version."""

    def test_3709a_vertical_technic_holes_ship_unverified(self):
        part = self._load_part("3709a")
        holes = [part["shapes"][sn[0]] for sn in part["snaps"]
                 if part["shapes"][sn[0]]["gender"] == "F" and part["shapes"][sn[0]]["center"]]
        self.assertTrue(holes)
        for sh in holes:
            self.assertFalse(sh["verified"], sh)

    def test_85861_bore_still_verified_by_tube_coincidence(self):
        part = self._load_part("85861")
        bore = next(s for s in part["shapes"] if s["gender"] == "F")
        self.assertTrue(bore["verified"])

    def test_manifest_sentence_states_duplo_and_scala_truth(self):
        # CHANGED: Duplo and Scala parts now
        # ship every snap unverified, so the manifest lists the snaps held
        # unverified (was: the parts that shipped a verified snap).
        # CHANGED (Duplo and Scala do not ship):
        # was: the sentence gives the held counts. Now it says Duplo and
        # Scala are not in the release, and the manifest counts what this
        # build left out, exactly: the refs it was given that are out of
        # scope, 98220, 6529, 4913 (Duplo) and 33029, 6941 (Scala), one index
        # key and one part file each.
        lim = self.manifest["known_limitations"]
        self.assertNotIn("duplo_scala_held_unverified", lim)
        sentence = lim["never_verified_by_design"]
        self.assertNotIn("Duplo, Quatro and Scala studs and sockets", sentence)
        self.assertIn("Duplo and Scala parts are not in the release at all (out_of_scope)", sentence)
        oos = lim["out_of_scope"]
        self.assertIn("out of the engine's scope", oos["what"])
        small = {k: v for k, v in conn_release.out_of_scope_keys(conn_release.ldraw.LIB).items()
                 if k in {conn_release.release_name(r) for r in _SMALL_REFS}}
        # CHANGED: the small release
        # now also holds 2301 (a ~Moved to redirect to the Duplo brick 2301b),
        # 2301b and the Hubelino part t43100 (Duplo for the engine), so Duplo counts
        # 6 index keys (98220, 6529, 4913, 2301, 2301b, t43100) and 4 part
        # files (t43100 has no snap; 2301's is 2301b's); was 3 and 3.
        self.assertEqual(sorted(small), ["2301b", "33029", "4913", "6529", "6941", "98220", "t43100"])
        self.assertEqual(oos["Duplo"], {"index_keys": 6, "part_files": 4})
        self.assertEqual(oos["Scala"], {"index_keys": 2, "part_files": 2})

    def test_known_limitations_count_per_distinct_part(self):
        self.assertEqual(conn_release.colour_variant_of("3005741"), "6141")
        self.assertIsNone(conn_release.colour_variant_of("6141"))
        lim = self.manifest["known_limitations"]
        self.assertIn("per distinct part", lim["counted"])
        comp = lim["unverified_composite_males_with_r64"]
        self.assertIn("6141", comp["examples"])
        self.assertNotIn("3005741", comp["examples"])
        self.assertTrue(os.path.exists(os.path.join(self.out_dir, "parts", "3005741.json")))
        # 3005741 draws 6141 (through 4073) and carries the same composite
        # stud; counted per file it would add one part and one snap.
        def composite_males(key):
            part = self._load_part(key)
            n = 0
            for sn in part["snaps"]:
                sh = part["shapes"][sn[0]]
                if (sh["kind"] == "cyl" and sh["gender"] == "M" and not sh["verified"]
                        and len(sh["secs"]) > 1
                        and any(v in ("R", "_L", "L_") and abs(r - 6) <= 0.01 and abs(ln - 4) <= 0.01
                                for (v, r, ln) in sh["secs"])):
                    n += 1
            return n
        self.assertEqual(composite_males("3005741"), 1)
        per_file = [composite_males(fn[:-5]) for fn in os.listdir(os.path.join(self.out_dir, "parts"))]
        self.assertEqual(comp["snaps"], sum(per_file) - 1)
        self.assertEqual(comp["parts"], sum(1 for n in per_file if n) - 1)

    def test_attribution_names_no_pin_primitive(self):
        with open(os.path.join(self.out_dir, "ATTRIBUTION.md"), encoding="utf-8") as f:
            text = f.read()
        self.assertNotIn("stud3.dat", text)
        self.assertNotIn("stud3a.dat", text)
        self.assertIn("scaled across", text)

    def test_rules_state_derived_items_tie_clamp_and_coincidence(self):
        with open(os.path.join(self.out_dir, "rules.md"), encoding="utf-8") as f:
            rules = f.read()
        flat = " ".join(rules.split())
        for needle in ("fallback stud or anti-stud", "on a tie within `EPS_LEN` the first pair in that order wins",
                       "r = max(0, o - OVERLAP_MIN)", "whatever their axes and sections",
                       # CHANGED: was "not the product line"
                       "ships `verified: false`, whatever items 1 to 5 say"):
            self.assertTrue(needle in flat, needle)
        for key in conn_release.SELF_COINCIDENCE_EXEMPT:
            self.assertTrue("`%s`" % key in flat, key)

    def test_verified_rule_states_the_scale_gate_and_item_3_limits(self):
        rule = self._rule()
        self.assertIn("X and Z scale equal", rule)
        self.assertIn("never a Technic hole", rule)


class TestVectorsPinEveryClause(ReleaseBuildTestCase):
    """each of the five clauses no vector pinned has a vector that
    fails on a reader with that clause flipped (the checker, patched)."""

    NEW = ("axle_through_2825_section_tie_0_degrees_meets_step90",
           "axle_through_2825_section_tie_45_degrees_refused",
           # CHANGED: the
           # axle-radius vector moved from the Duplo gear 6529 to System parts
           # (was: "axle_in_duplo_axle_hole_refused"); the Duplo round brick
           # vector is retired with Duplo, its clause pinned by
           # test_98220_tube_is_not_derived (rules.md says so).
           "thin_shaft_in_technic_bush_axle_hole_refused",
           "axle_through_3262_two_coaxial_edges_most_constrained",
           "door_in_wrong_frame_female_teeth_collide",
           "finger_hinge_teeth_touching_0_01_meets",
           "pin_primitive_is_not_an_anti_stud_2566s01",
           "pin_primitive_is_not_an_anti_stud_2566bs01",
           "tilted_hollow_stud_bore_at_exactly_1_0_meets")

    def _fails_with(self, patches):
        saved = {k: getattr(conn_release_check, k) for k in patches}
        for k, v in patches.items():
            setattr(conn_release_check, k, v)
        try:
            ok, report = conn_release_check.check(self.out_dir)
        finally:
            for k, v in saved.items():
                setattr(conn_release_check, k, v)
        return {ln.split("] ", 1)[1].split(":", 1)[0].split(" ", 1)[1]
                for ln in report.splitlines() if "[FAIL]" in ln and "] pair " in ln}

    def test_every_new_vector_is_present_and_passes(self):
        ok, report = conn_release_check.check(self.out_dir)
        self.assertTrue(ok, report)
        for name in self.NEW:
            self.assertIn("[PASS] pair " + name + ":", report)

    def test_tie_to_the_last_pair_fails_the_2825_vectors(self):
        def last_wins(fem, male, ref_axis, fit_fn):
            ck = conn_release_check
            fiv = ck._project_intervals(fem["secs"], fem["center"], fem["R"], fem["pos"], fem["pos"], ref_axis)
            miv = ck._project_intervals(male["secs"], male["center"], male["R"], male["pos"], fem["pos"], ref_axis)
            best = bf = bm = None
            for (fv, fr, flo, fhi) in fiv:
                for (mv, mr, mlo, mhi) in miv:
                    if not fit_fn(fv, fr, mv, mr):
                        continue
                    ov = min(fhi, mhi) - max(flo, mlo)
                    if best is None or ov >= best:
                        best, bf, bm = ov, ck._shape_family(fv), ck._shape_family(mv)
            return bf, bm, best
        fails = self._fails_with({"_best_fit_section": last_wins})
        self.assertIn("axle_through_2825_section_tie_0_degrees_meets_step90", fails)
        self.assertIn("axle_through_2825_section_tie_45_degrees_refused", fails)

    def test_first_edge_freedom_fails_the_coaxial_edges_vector(self):
        fails = self._fails_with({"_most_constrained": lambda answers: answers[0]})
        self.assertIn("axle_through_3262_two_coaxial_edges_most_constrained", fails)

    def test_female_teeth_allowed_to_overlap_fails_the_door_vector(self):
        def only_male_collide(a, b):
            ck = conn_release_check
            axis = ck._axis(a["R"])
            ia = ck._fgr_intervals(a["fingers"])
            axis_b = ck._axis(b["R"])
            sign = 1.0 if sum(axis[i] * axis_b[i] for i in range(3)) >= 0 else -1.0
            s0 = sum((b["pos"][i] - a["pos"][i]) * axis[i] for i in range(3))
            ib = [(g, min(s0 + sign * lo, s0 + sign * hi), max(s0 + sign * lo, s0 + sign * hi))
                  for (g, lo, hi) in ck._fgr_intervals(b["fingers"])]
            total = 0.0
            for (ga, alo, ahi) in ia:
                for (gb, blo, bhi) in ib:
                    ov = min(ahi, bhi) - max(alo, blo)
                    if ov <= ck._FGR_TOUCH + ck._EPS_LEN:
                        continue
                    if ga == gb == "M":
                        return False
                    total += ov
            return total >= ck._OVERLAP_MIN - ck._EPS_LEN
        fails = self._fails_with({"_fingers_interleave": only_male_collide})
        self.assertIn("door_in_wrong_frame_female_teeth_collide", fails)

    def test_no_axle_radius_check_fails_the_duplo_axle_vector(self):
        # CHANGED (Duplo and Scala do not ship):
        # the clause's vector is now on System parts (457 in 3713).
        orig = conn_release_check._section_fit

        def no_axle_radius(fv, fr, mv, mr):
            if conn_release_check._shape_family(fv) == "A":
                return conn_release_check._shape_family(mv) == "A"
            return orig(fv, fr, mv, mr)
        fails = self._fails_with({"_section_fit": no_axle_radius})
        self.assertIn("thin_shaft_in_technic_bush_axle_hole_refused", fails)

    def test_no_touch_allowance_fails_the_touching_hinge_vector(self):
        fails = self._fails_with({"_FGR_TOUCH": 0.0})
        self.assertIn("finger_hinge_teeth_touching_0_01_meets", fails)


# ---------------------------------------------------------------------------
# ("Review of, and ").
# ---------------------------------------------------------------------------

class TestTieWithinEps(ReleaseBuildTestCase):
    """a later section pair wins only when greater by more than
    EPS_LEN, in conn.py and in the checker alike."""

    def test_turned_frame_tie_vector_passes(self):
        ok, report = conn_release_check.check(self.out_dir)
        self.assertTrue(ok, report)
        self.assertIn("[PASS] pair axle_through_2825_tie_within_eps_turned_frame_step90:", report)

    def test_the_two_overlaps_really_differ_by_rounding(self):
        with open(os.path.join(self.out_dir, "vectors.json"), encoding="utf-8") as f:
            case = next(c for c in json.load(f)["pairs"]
                        if c["name"] == "axle_through_2825_tie_within_eps_turned_frame_step90")
        ck = conn_release_check
        rel = ck.Release(self.out_dir)
        w = [ck.world_snaps(p, rel.part(p["ref"])) for p in case["placements"]]
        fem, male = w[0][3], w[1][0]
        axis = ck._axis(fem["R"])
        fi = ck._project_intervals(fem["secs"], fem["center"], fem["R"], fem["pos"], fem["pos"], axis)
        mi = ck._project_intervals(male["secs"], male["center"], male["R"], male["pos"], fem["pos"], axis)
        ovs = [min(fh, mh) - max(fl, ml) for (_v, _r, fl, fh) in fi for (_w, _s, ml, mh) in mi]
        self.assertLess(ovs[0], ovs[1])                      # A reads smaller than R...
        self.assertLess(ovs[1] - ovs[0], 1e-6)               # ...by rounding only
        self.assertEqual(ck._best_fit_section(fem, male, axis, ck._section_fit)[:2], ("A", "A"))
        self.assertEqual(case["expect"]["freedom"]["rotate"], "step90")

    def test_conn_py_keeps_the_first_pair_within_eps(self):
        from skridtvis.conn import Conn
        f = Conn("cyl", "F", (0.0, 0.0, 0.0), (1, 0, 0, 0, 1, 0, 0, 0, 1),
                 [("A", 6.0, 10.0), ("R", 6.0, 10.0)], "none", None, True, None, "shadow",
                 None, True)
        m = Conn("cyl", "M", (0.0, -30.000000000000004, 0.0), (1, 0, 0, 0, 1, 0, 0, 0, 1),
                 [("A", 6.0, 80.0)], "none", None, True, None, "shadow", None, True)
        fam, male_fam, ov = conn._best_fit_section(f, m, conn._axis(f.R), conn._section_fit)
        self.assertEqual((fam, male_fam), ("A", "A"))


class TestDuploScalaUnverified(ReleaseBuildTestCase):
    """every snap of a Duplo or Scala part, and of a subpart used
    only by such parts, ships verified false; the manifest counts them."""

    def test_duplo_and_scala_parts_ship_nothing_verified(self):
        # CHANGED (Duplo and Scala do not ship):
        # was: 4913, 33029 and 6941 ship snaps, none verified. Now each is
        # absent: no index key, no part file (and 6941's subpart with it).
        for key in ("4913", "33029", "6941", "s__6941s01", "98220", "6529"):
            self.assertNotIn(key, self.manifest["index"], key)
            self.assertFalse(os.path.exists(os.path.join(self.out_dir, "parts", key + ".json")), key)

    def test_every_title_family_part_in_this_release_is_unverified(self):
        # CHANGED (Duplo and Scala do not ship):
        # was: every title-family part file in the release is unverified
        # (at least 3 seen). Now no out-of-scope key is in the index or on
        # disk, at least 5 of them were asked for, and the three System parts
        # whose title names Scala only after "with" are present (and held).
        for key in ("98220", "6529", "4913", "33029", "6941"):
            self.assertNotIn(key, self.manifest["index"], key)
        oos = conn_release.out_of_scope_keys(conn_release.ldraw.LIB)
        asked = [conn_release.release_name(r) for r in _SMALL_REFS
                 if conn_release.release_name(r) in oos]
        self.assertGreaterEqual(len(asked), 5)
        for key in self.manifest["index"]:
            self.assertNotIn(key, oos, key)
        for fn in os.listdir(os.path.join(self.out_dir, "parts")):
            self.assertNotIn(fn[:-5], oos, fn)
        for key in ("4150pf1", "4150pf2", "33286"):
            self.assertNotIn(key, oos, key)
        for key in ("4150pf1", "33286"):  # the two in this small release
            self.assertIn(key, self.manifest["index"], key)
            part = self._load_part(key)
            self.assertFalse(any(s["verified"] for s in part["shapes"]), key)

    def test_subpart_used_only_by_scala_is_included(self):
        keys = conn_release.duplo_scala_keys(conn_release.ldraw.LIB)
        self.assertEqual(keys.get("s__6941s01"), "Scala")   # "~Stud Tube Conical Extension"
        self.assertEqual(keys.get("98220"), "Duplo")
        self.assertNotIn("3001", keys)
        self.assertNotIn("s__3001s01", keys)

    def test_manifest_counts_what_was_held(self):
        # CHANGED (Duplo and Scala do not ship):
        # was: the manifest lists 4913, 33029 and 6941 as held. Now the whole
        # library's removal is counted exactly, as measured on the
        # trial: 929 Duplo and 70 Scala index keys, 564 and 35 part files.
        # CHANGED: Hubelino (10 parts and the 7
        # subparts only they use) leaves with Duplo, and s__61898s01 (Duplo
        # title) and s__6196s01 (Scala title), used by kept System parts, stay:
        # 960 Duplo index keys and 574 part files on LDraw update 2026-11 (952 and 569 on 2026-10, 945 and 566
        # before it), as the build's own manifest reads.
        # The parts it listed are gone from this release.
        for key in ("4913", "33029", "6941"):
            self.assertNotIn(key, self.manifest["index"], key)
        # CHANGED earlier: Scala 72 and 38: 33176
        # stays. CHANGED earlier: Scala 73 and 39 (was 69 and 35): 271, 33176,
        # 6923 and 6934 leave through the explicit evidence table, one index key
        # and one part file each. NEW earlier: the Quatro row, 14 index
        # keys and 8 part files (48138, 48138p01, 48138p02, 48201, 48287, 48411,
        # 49465 and the 7 subparts only they use; 8 files: the 7 parts and
        # s__48138s00). Duplo is unchanged. The same figures as
        # test_conn_release_library.py, which reads them from a real build.
        skip_unless_pinned_update(self)
        self.assertEqual(conn_release.out_of_scope_counts(conn_release.ldraw.LIB),
                         {"Duplo": {"index_keys": 960, "part_files": 574},
                          "Scala": {"index_keys": 72, "part_files": 38},
                          "Quatro": {"index_keys": 14, "part_files": 8}})

    def test_system_parts_stay_verified(self):
        part = self._load_part("3001")
        self.assertTrue(all(s["verified"] for s in part["shapes"]))


# ---------------------------------------------------------------------------
# ("Review of rc5 ... and ").
# ---------------------------------------------------------------------------

class TestTieAndSlideClampVectors(ReleaseBuildTestCase):
    TIE = "axle_through_2825_tie_within_eps_turned_frame_step90"
    CLAMP = "axle_end_just_under_1_0_in_axle_hole_slide_clamped"

    def _planted_slide(self, name, delta):
        planted_parent = tempfile.mkdtemp(prefix="skridtvis_conn_release_c26_")
        self.addCleanup(shutil.rmtree, planted_parent, ignore_errors=True)
        planted_dir = os.path.join(planted_parent, "release")
        shutil.copytree(self.out_dir, planted_dir)
        path = os.path.join(planted_dir, "vectors.json")
        with open(path, encoding="utf-8") as f:
            vectors = json.load(f)
        case = next(c for c in vectors["pairs"] if c["name"] == name)
        lo, hi = case["expect"]["freedom"]["slide"]
        case["expect"]["freedom"]["slide"] = [lo - delta, hi + delta]
        with open(path, "w", encoding="utf-8") as f:
            json.dump(vectors, f)
        _reseal(planted_dir)  # the vector is under test here, not the sums
        ok, report = conn_release_check.check(planted_dir)
        return ok, report

    # floats agree within EPS_LEN, and no further.
    def test_slide_within_eps_len_agrees(self):
        ok, report = self._planted_slide(self.TIE, 5e-7)
        self.assertTrue(ok, report)

    def test_slide_beyond_eps_len_still_fails(self):
        ok, report = self._planted_slide(self.TIE, 2e-6)
        self.assertFalse(ok)
        self.assertIn(self.TIE, [ln for ln in report.splitlines() if "[FAIL]" in ln][0])

    def test_slide_agrees_units(self):
        agree = conn_release_check._slide_agrees
        self.assertTrue(agree(None, None))
        self.assertFalse(agree(None, [0.0, 0.0]))
        self.assertFalse(agree([0.0, 0.0], None))
        self.assertTrue(agree([-9.0, 9.0], [-8.999999999999996, 8.999999999999996]))
        self.assertFalse(agree([-9.0, 9.0], [-8.999998, 8.999998]))

    def test_rules_state_agreement_within_eps(self):
        with open(os.path.join(self.out_dir, "rules.md"), encoding="utf-8") as f:
            flat = " ".join(f.read().split())
        self.assertIn("each end differs from the vector's by at most `EPS_LEN`", flat)
        self.assertIn("a reader that returns an inverted range fails", flat)

    # R4: the clamp vector.
    def test_clamp_vector_present_and_passes(self):
        ok, report = conn_release_check.check(self.out_dir)
        self.assertTrue(ok, report)
        self.assertIn("[PASS] pair " + self.CLAMP + ":", report)

    def test_clamp_removed_fails_the_clamp_vector(self):
        ck = conn_release_check
        orig = ck.freedom

        def unclamped(a, b):
            fr = orig(a, b)
            if fr["slide"] is not None and a["kind"] == "cyl" and b["kind"] == "cyl":
                fem, male = (a, b) if a["gender"] == "F" else (b, a)
                _f, _m, ov = ck._best_fit_section(fem, male, ck._axis(fem["R"]), ck._section_fit)
                reach = ov - ck._OVERLAP_MIN
                fr = dict(fr, slide=[-reach, reach])
            return fr
        ck.freedom = unclamped
        try:
            ok, report = ck.check(self.out_dir)
        finally:
            ck.freedom = orig
        fails = [ln for ln in report.splitlines() if "[FAIL]" in ln]
        self.assertFalse(ok)
        self.assertTrue(any(self.CLAMP in ln and "inverted" in ln for ln in fails), fails)

    # R3: text says what the code does.
    def test_rules_and_verified_rule_scope_the_scale_check_to_females(self):
        with open(os.path.join(self.out_dir, "rules.md"), encoding="utf-8") as f:
            flat = " ".join(f.read().split())
        self.assertIn("A derived male (a fallback stud) is not scale-checked", flat)
        self.assertNotIn("scale", self.manifest["verified_rule"])  # stated once, in rules.md

    # the known limit is named.
    def test_title_match_limit_is_named_with_counts(self):
        lim = self.manifest["known_limitations"]["title_match_holds_system_parts"]
        self.assertEqual(lim["parts"], ["33286", "4150pf1"])
        self.assertEqual(lim["snaps"], 5)   # 4150pf1's 4 anti-studs, 33286's top stud
        self.assertTrue(any(s["verified"] for s in self._load_part("4150")["shapes"]))
        self.assertFalse(any(s["verified"] for s in self._load_part("4150pf1")["shapes"]))



class Test011Release(ReleaseBuildTestCase):
    """ "Toward 0.1.1": the three missed contacts, as the release
    ships them. Every test fails on the code before the fix."""

    def _snap(self, part, sid):
        sn = part["snaps"][sid]
        return part["shapes"][sn[0]], sn[1:4]

    def test_6141_ships_its_derived_stud_verified(self):
        part = self._load_part("6141")
        studs = [(sid, self._snap(part, sid)) for sid in range(len(part["snaps"]))
                 if self._snap(part, sid)[0]["gender"] == "M" and self._snap(part, sid)[0]["verified"]]
        self.assertEqual(len(studs), 1)
        sid, (sh, pos) = studs[0]
        self.assertEqual(sid, 3)
        self.assertEqual(sh["secs"], [["R", 6.0, 4.0]])
        self.assertEqual([round(v, 6) for v in pos], [0.0, 0.0, 0.0])
        self.assertFalse(self._snap(part, 1)[0]["verified"])  # the composite

    def test_87087_declared_bore_ships_verified(self):
        sh, pos = self._snap(self._load_part("87087"), 3)
        self.assertEqual(sh["secs"], [["R", 4.0, 20.0]])
        self.assertTrue(sh["verified"])

    def test_4070_back_opening_ships_before_its_composite(self):
        part = self._load_part("4070")
        sh, pos = self._snap(part, 3)
        self.assertEqual(sh["secs"], [["S", 6.0, 12.0]])
        self.assertTrue(sh["verified"])
        self.assertEqual([round(v, 6) for v in pos], [0.0, 10.0, 10.0])
        comp, _ = self._snap(part, 4)
        self.assertEqual(comp["secs"], [["R", 4.0, 8.0], ["S", 6.0, 12.0]])
        self.assertFalse(comp["verified"])

    def test_2453a_and_2341_ship_derived_bores_verified(self):
        for name, length, n in (("2453a", 4.0, 1), ("2341", 8.0, 2)):
            part = self._load_part(name)
            bores = [self._snap(part, sid)[0] for sid in range(len(part["snaps"]))
                     if self._snap(part, sid)[0]["secs"] == [["R", 4.0, length]]]
            self.assertEqual(len(bores), n, name)
            self.assertTrue(all(b["verified"] and b["gender"] == "F" for b in bores), name)

    def test_known_limitations_name_what_is_left(self):
        lim = self.manifest["known_limitations"]
        bores = lim["hollow_stud_bores_unverified"]
        for reason in ("covered", "no_stud", "filled", "scaled"):
            self.assertIn(reason, bores)
        self.assertIn("4070", bores["covered"]["examples"])  # the front bore, named
        self.assertIn("4733", bores["covered"]["examples"])
        self.assertIn("79435", bores["filled"]["examples"])
        self.assertIn("4274", bores["no_stud"]["examples"])
        self.assertGreater(bores["verified"]["derived"], 0)
        self.assertGreater(bores["verified"]["declared"], 0)
        beside = lim["unverified_composite_males_with_r64"]["stud_verified_beside"]
        self.assertIn("6141", beside["examples"])
        self.assertNotIn("4274", beside["examples"])
        self.assertIn("since 0.1.1", lim["unverified_composite_males_with_r64"]["what"].lower())

    def test_verified_rule_rules_and_attribution_state_the_derivations(self):
        rule = self._rule()
        for needle in ("bore of an open hollow stud", "two-section", "4070", "87087"):
            self.assertIn(needle, rule)
        with open(os.path.join(self.out_dir, "rules.md"), encoding="utf-8") as f:
            flat = " ".join(f.read().split())
        for needle in ("**The bore of an open hollow stud**", "**The stud of a two-section composite male.**",
                       "**A named composite female's anti-stud section.**", "`conn.SECTION_TWINS`",
                       "whose `pos` is at the mouth of an open `stud2a.dat`"):
            self.assertIn(needle, flat)
        with open(os.path.join(self.out_dir, "ATTRIBUTION.md"), encoding="utf-8") as f:
            text = f.read()
        self.assertIn("Five derivations", text)
        self.assertIn("**Hollow-stud bores**", text)

    def test_new_vectors_pass_the_independent_checker(self):
        with open(os.path.join(self.out_dir, "vectors.json"), encoding="utf-8") as f:
            vec = json.load(f)
        names = {c["name"]: c for c in vec["pairs"]}
        want = {"plate_on_6141_derived_stud": [[[0, 1], [1, 1]], [[0, 3], [1, 1]]],
                "underside_pin_in_87087_side_stud_bore": [[[0, 3], [1, 1]]],
                "underside_pin_in_derived_hollow_stud_bore": [[[0, 2], [1, 1]]]}
        for name, pairs in want.items():
            self.assertIn(name, names)
            self.assertEqual(names[name]["expect"]["pairs"], pairs, name)
        ok, report = conn_release_check.check(self.out_dir)
        lines = report.splitlines()
        self.assertTrue(ok, [ln for ln in lines if "FAIL" in ln][:5])
        for name in want:
            self.assertTrue(any(("[PASS] pair " + name) in ln for ln in lines), name)


class TestMeasuredBoresInRelease(ReleaseBuildTestCase):
    """As the release ships it. CONTROLS fail on the code before the fix."""

    def _r4_females(self, key):
        part = self._load_part(key)
        out = []
        for sid, sn in enumerate(part["snaps"]):
            sh = part["shapes"][sn[0]]
            if (sh["kind"] == "cyl" and sh["gender"] == "F" and sh["secs"] and len(sh["secs"]) == 1
                    and abs(sh["secs"][0][1] - 4.0) <= 0.01):
                out.append((sid, sh, sn[1:4]))
        return out

    def test_filled_bores_ship_nothing_verified(self):
        for key, where in (("189c01", [(-10.0, -4.0, 10.0), (-10.0, -4.0, -10.0)]),
                           ("30346", [(0.0, 10.0, -128.0)]),
                           ("32341", [(-30.0, -4.0, -30.0)])):
            for (_sid, sh, pos) in self._r4_females(key):
                if any(sum((pos[n] - w[n]) ** 2 for n in range(3)) < 1e-4 for w in where):
                    self.assertFalse(sh["verified"], (key, pos))

    def test_measured_depths_ship(self):
        lens = sorted(sh["secs"][0][2] for (_s, sh, _p) in self._r4_females("11203") if sh["verified"])
        self.assertEqual(lens, [4.0] * 4)
        lens = sorted(round(sh["secs"][0][2], 2) for (_s, sh, _p) in self._r4_females("2336")
                      if sh["verified"])
        self.assertEqual(lens, [19.45] * 8 + [20.0] * 2)

    def test_derived_bore_open_below_ships_caps_none(self):
        bores = [sh for (_s, sh, _p) in self._r4_females("2453a") if sh["verified"]]
        self.assertEqual([(b["caps"], b["secs"]) for b in bores], [("none", [["R", 4.0, 4.0]])])

    def test_4070_back_opening_model_vector(self):
        with open(os.path.join(self.out_dir, "vectors.json"), encoding="utf-8") as f:
            vec = json.load(f)
        case = next(c for c in vec["models"] if c["name"] == "stud_in_4070_back_opening")
        self.assertEqual(case["expect"]["edges"], [[[0, 0], [2, 1]], [[0, 3], [1, 0]]])
        self.assertEqual(vec["models"][-1]["name"], "stud_in_4070_back_opening")
        ok, report = conn_release_check.check(self.out_dir)
        self.assertTrue(ok, report)
        self.assertIn("[PASS] model stud_in_4070_back_opening", report)

    def test_fallback_stud_bore_labelled_no_stud(self):
        bores = self.manifest["known_limitations"]["hollow_stud_bores_unverified"]
        self.assertIn("60636", bores["no_stud"]["examples"])
        self.assertNotIn("60636", bores["covered"]["examples"])
        self.assertIn("189c01", bores["blocked"]["examples"])
        self.assertIn("30346", bores["blocked"]["examples"])

    def test_occupied_joints_named_and_counted(self):
        # 189c01 (a shortcut): its hollow studs 6 and 7 at (-10, 0, +-10)
        # hold the metal contact tubes u9067.dat, another sub-part, standing
        # 19 LDU past their tips; verified in v0.1.0, counted here.
        occ = self.manifest["known_limitations"]["occupied_joints_in_shortcuts"]
        self.assertIn("189c01", occ["examples"])
        self.assertEqual((occ["parts"], occ["snaps"]), (1, 2))
        self.assertIn("0.1.2", occ["what"])
        part = self._load_part("189c01")
        for sid in (6, 7):  # counted, not fixed
            self.assertTrue(part["shapes"][part["snaps"][sid][0]]["verified"])

    def test_head_bore_under_a_hat_is_counted(self):
        # 979 (minifig with hat, a shortcut; not in the small release, whose
        # self-coincidence test reads every file): the head's stud 17, the
        # hat's anti-stud 22 on it, and the head's bore 21 under the hat.
        part, _cov = conn_release.part_release_data("979")
        occ = conn_release.occupied_joint_snaps("979", part)
        for sid in (17, 21, 22):
            self.assertIn(sid, occ)
        # with the geometry taken away, the bore is still counted: it sits at
        # the tip of a stud the hat's snap meets.
        orig = conn._part_triangles
        conn._part_triangles = lambda _n, _m=None: ()
        try:
            occ = conn_release.occupied_joint_snaps("979", part)
        finally:
            conn._part_triangles = orig
        for sid in (17, 21, 22):
            self.assertIn(sid, occ)

    def test_measurement_summary_in_manifest(self):
        meas = self.manifest["known_limitations"]["hollow_stud_bores_measured"]
        self.assertIn("32341", meas["refused_blocked"]["examples"])
        self.assertIn("11203", meas["shortened"]["examples"])
        self.assertIn("2336", meas["shortened"]["examples"])
        self.assertIn("2453a", meas["derived_caps_none"]["examples"])

    def test_rules_state_the_measurement_and_the_through_bore_rule(self):
        with open(os.path.join(self.out_dir, "rules.md"), encoding="utf-8") as f:
            flat = " ".join(f.read().split())
        for needle in ("**How a bore is measured**", "strictly within **3.6 LDU** of the axis",
                       "`floor((t + 1e-6) * 100) / 100`", "**The through-bore rule**",
                       "**`caps` tells the truth**", "keyed by **part**, never by profile",
                       "**the part itself states**", "**Occupied joints in shortcut assemblies"):
            self.assertIn(needle, flat)
        rule = self._rule()
        for needle in ("3.6 LDU", "through-bore rule", "keyed by **part**"):
            self.assertIn(needle, rule)


class TestMouthPlaneInRelease(ReleaseBuildTestCase):
    """As the release ships it. CONTROLS fail on the code before the fix."""

    def test_redirect_to_a_duplo_part_leaves_with_it(self):
        # 2301.dat is "~Moved to 2301b"; 2301b is a Duplo brick. Both keys
        # leave, and no part file is written for 2301b under either name
        # (kills reading the removal from the ref's own key only).
        self.assertEqual(conn_release.resolve_ref("2301")[0], "2301b")
        for key in ("2301", "2301b"):
            self.assertNotIn(key, self.manifest["index"], key)
        self.assertFalse(os.path.exists(os.path.join(self.out_dir, "parts", "2301b.json")))

    def test_subparts_used_by_kept_parts_stay(self):
        # s__61898s01 ("~Sheet Plastic Duplo Hole", used by the System sheets
        # 61898a to 61898f) and s__6196s01 ("~Handle For Scala Drawer and
        # Cupboard Door", used by 6196 and 6198) stay in the index.
        oos = conn_release.out_of_scope_keys(conn_release.ldraw.LIB)
        for key in ("s__61898s01", "s__6196s01"):
            self.assertIn(key, self.manifest["index"], key)
            self.assertNotIn(key, oos, key)

    def test_hubelino_leaves_with_duplo(self):
        # a scope decision: the Hubelino marble run
        # (another maker's parts, title "| Hubelino ...", !KEYWORDS Duplo) is
        # Duplo for the engine and leaves the release.
        self.assertNotIn("t43100", self.manifest["index"])
        oos = conn_release.out_of_scope_keys(conn_release.ldraw.LIB)
        hub = sorted(k for k in oos if k.startswith("t43"))
        self.assertEqual(hub, ["t43100", "t43111", "t43135", "t43171", "t43219", "t43243",
                               "t43267", "t43303", "t43343", "t43355"])
        self.assertTrue(all(oos[k] == "Duplo" for k in hub))

    def test_nested_shortcut_head_under_helmet_is_counted(self):
        # 30187c03 places 30187c01 and 30187c02; the head and its helmet both
        # sit inside 30187c02. Snap 31 is the head's bore under the helmet.
        part, _cov = conn_release.part_release_data("30187c03")
        self.assertIn(31, conn_release.occupied_joint_snaps("30187c03", part))



@NEEDS_LIBRARIES
class _SyntheticScopeLibrary(unittest.TestCase):
    """A synthetic LDraw root (parts/, parts/s/, and
    the real `p/` and LDConfig by link, read only) that `ldraw.LIB` points at
    for the length of a test, so the scope rule is exercised on parts that
    exist only here. Names are unique per test; nothing from any private
    file."""

    STUD = "1 16 0 0 0 1 0 0 0 1 0 0 0 1 stud.dat"

    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="skridtvis_conn_release_scope_")
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)
        os.makedirs(os.path.join(self.root, "parts", "s"))
        for n in ("p", "LDConfig.ldr"):
            os.symlink(os.path.join(conn_release.ldraw.LIB, n), os.path.join(self.root, n))
        self._lib = conn_release.ldraw.LIB
        conn_release.ldraw.LIB = self.root
        self.addCleanup(setattr, conn_release.ldraw, "LIB", self._lib)
        conn._cache.clear()
        self.addCleanup(conn._cache.clear)
        conn_release._OOS_CACHE.pop(self.root, None)
        self.addCleanup(conn_release._OOS_CACHE.pop, self.root, None)

    def _part(self, ref, title, *body, org="Part"):
        path = os.path.join(self.root, "parts", ref.replace("\\", os.sep))
        with open(path, "w", encoding="utf-8") as f:
            f.write("\n".join(["0 " + title, "0 Name: " + ref, "0 !LDRAW_ORG " + org + " UPDATE 2026-01"]
                               + list(body)) + "\n")

    def _family(self, fam):
        """The five shapes for one family `fam`, names prefixed zz<fam>:
        a part titled as the family, a System part naming it only after
        'with', a subpart only the family part uses, a subpart a System part
        shares, and a ~Moved to redirect to the family part."""
        p = "zz" + fam.lower()
        self._part(p + "a.dat", fam + " Brick  2 x  2", self.STUD,
                   "1 16 0 0 0 1 0 0 0 1 0 0 0 1 s\\" + p + "only.dat",
                   "1 16 0 0 0 1 0 0 0 1 0 0 0 1 s\\" + p + "shared.dat")
        self._part(p + "sys.dat", "Brick  2 x  2 with " + fam + " Pattern", self.STUD,
                   "1 16 0 0 0 1 0 0 0 1 0 0 0 1 s\\" + p + "shared.dat")
        self._part("s\\" + p + "only.dat", "~Corner Wall", org="Subpart")
        self._part("s\\" + p + "shared.dat", "~Shared Wall", org="Subpart")
        self._part(p + "mv.dat", "~Moved to " + p + "a",
                   "1 16 0 0 0 1 0 0 0 1 0 0 0 1 " + p + "a.dat")
        return p


class TestQuatroJoinsTheScopeRule(_SyntheticScopeLibrary):
    """Quatro is out of scope. The same five
    shapes the Duplo and Scala controls use, for Quatro, with the same
    outcomes; Duplo and Scala are run through the identical builder as the
    reference. CONTROLS fail on the code before the fix (Quatro is not a family there)."""

    def _run_scope(self, fam):
        p = self._family(fam)
        oos = conn_release.out_of_scope_keys(self.root)
        stats = {}
        index, part_files, _c = conn_release.build_index_and_parts(self.root, stats=stats)
        return p, oos, index, part_files, stats

    def test_the_five_shapes_for_each_family(self):
        for fam in ("Duplo", "Scala", "Quatro"):
            with self.subTest(family=fam):
                conn_release._OOS_CACHE.pop(self.root, None)
                conn._cache.clear()
                p, oos, index, part_files, stats = self._run_scope(fam)
                # 1 the family part leaves; 2 a System part naming it after "with" stays
                self.assertEqual(oos.get(p + "a"), fam)
                self.assertNotIn(p + "sys", oos)
                self.assertIn(p + "sys", index)
                self.assertNotIn(p + "a", index)
                # 3 a subpart only the family part uses leaves, under the family
                self.assertEqual(oos.get("s__" + p + "only"), fam)
                self.assertNotIn("s__" + p + "only", index)
                # 4 a subpart a System part shares stays
                self.assertNotIn("s__" + p + "shared", oos)
                self.assertIn("s__" + p + "shared", index)
                # 5 a ~Moved to redirect to the family part leaves with it
                self.assertEqual(conn_release.resolve_ref(p + "mv")[0], p + "a")
                self.assertIsNotNone(conn_release.removed_by_scope(p + "mv", p + "a", oos))
                self.assertNotIn(p + "mv", index)
                self.assertNotIn(p + "a", part_files)
                # the manifest's own counts: part, redirect, only-subpart = 3 keys,
                # one part file (the family part has the stud; the redirect shares it)
                self.assertEqual(stats["out_of_scope"].get(fam), {"index_keys": 3, "part_files": 1})
                for other in ("Duplo", "Scala", "Quatro"):
                    if other != fam:
                        self.assertEqual(stats["out_of_scope"].get(other, {"index_keys": 0, "part_files": 0}),
                                         {"index_keys": 0, "part_files": 0})
                # and the helper that reads the same rule agrees
                self.assertEqual(conn_release.out_of_scope_counts(self.root).get(fam),
                                 {"index_keys": 3, "part_files": 1})
                # clean the synthetic files for the next family
                for fn in os.listdir(os.path.join(self.root, "parts")):
                    fp = os.path.join(self.root, "parts", fn)
                    if os.path.isfile(fp):
                        os.remove(fp)
                for fn in os.listdir(os.path.join(self.root, "parts", "s")):
                    os.remove(os.path.join(self.root, "parts", "s", fn))

    def test_quatro_after_with_alone_is_not_enough(self):
        self._part("zzqonly.dat", "Brick  1 x  2 with Quatro Mouth Pattern", self.STUD)
        self.assertNotIn("zzqonly", conn_release.out_of_scope_keys(self.root))

    def test_third_party_part_keyworded_quatro_leaves(self):
        # the Hubelino rule, applied to the third family: another maker's
        # part ("|" title) keyworded Quatro
        self._part("zzqmaker.dat", "| Maker Block", "0 !KEYWORDS Quatro, block", self.STUD)
        self.assertEqual(conn_release.out_of_scope_keys(self.root).get("zzqmaker"), "Quatro")

    def test_default_counts_carry_every_family(self):
        self.assertEqual(sorted(conn_release._zero_counts()), ["Duplo", "Quatro", "Scala"])


class TestQuatroInTheManifest(ReleaseBuildTestCase):
    """The manifest's out_of_scope block carries Quatro,
    and the limitation sentence about sockets of System parts (which this
    change does not touch) is still there. CONTROLS fail on the code before the fix."""

    def test_out_of_scope_block_has_a_quatro_row_and_says_so(self):
        oos = self.manifest["known_limitations"]["out_of_scope"]
        self.assertEqual(oos["Quatro"], {"index_keys": 0, "part_files": 0})  # none in the small release
        self.assertIn("Quatro", oos["what"])
        self.assertIn("scope decisions of the project", oos["what"])

    def test_never_verified_sentence_is_computed_from_the_cut(self):
        # it points at rules.md 1.7 and names the kinds with no verified snap in this cut, read from the part files
        sentence = self.manifest["known_limitations"]["never_verified_by_design"]
        self.assertIn("rules.md 1.7", sentence)
        self.assertIn("Duplo and Scala parts are not in the release at all (out_of_scope)", sentence)
        parts = [self._load_part(f[:-5]) for f in os.listdir(os.path.join(self.out_dir, "parts"))]
        kinds = {sh["kind"] for p in parts for sh in p["shapes"]}
        vkinds = {sh["kind"] for p in parts for sh in p["shapes"] if sh["verified"]}
        self.assertTrue(kinds - vkinds, "sanity: the small cut has a kind with nothing verified")
        self.assertIn(", ".join(sorted(kinds - vkinds)) + ".", sentence)

    def test_rules_text_names_quatro_as_out(self):
        self.assertIn("Quatro", self._rule())
        self.assertIn("nor are Quatro parts", self.manifest["known_limitations"]["never_verified_by_design"])


class TestExplicitFamilyTable(_SyntheticScopeLibrary):
    """As re-ruled earlier: three Scala-line parts
    (271, 6923, 6934) whose LDraw titles do not name Scala leave through one
    explicit table, each entry carrying its evidence; the title test is not
    widened. 33176 was a fourth and STAYS. CONTROLS fail on the code before the fix."""

    FOUR = ("271", "6923", "6934")  # CHANGED earlier: was 271, 33176, 6923, 6934

    def test_a_part_reached_only_through_the_table_leaves_with_its_subparts(self):
        self._part("zztbl.dat", "Plate  2 x  2 with Hinges", self.STUD,
                   "1 16 0 0 0 1 0 0 0 1 0 0 0 1 s\\zztblonly.dat",
                   "1 16 0 0 0 1 0 0 0 1 0 0 0 1 s\\zztblshared.dat")
        self._part("zztblkeep.dat", "Plate  2 x  2", self.STUD,
                   "1 16 0 0 0 1 0 0 0 1 0 0 0 1 s\\zztblshared.dat")
        self._part("s\\zztblonly.dat", "~Hinge Part", org="Subpart")
        self._part("s\\zztblshared.dat", "~Shared Part", org="Subpart")
        # the title test does not reach it
        self.assertEqual(conn_release.out_of_scope_keys(self.root), {})
        conn_release._OOS_CACHE.pop(self.root, None)
        table = {"zztbl": {"family": "Scala", "evidence": "synthetic: the test's own header line"}}
        stats = {}
        with mock.patch.dict(conn_release.EXPLICIT_FAMILY, table):
            oos = conn_release.out_of_scope_keys(self.root)
            index, part_files, _c = conn_release.build_index_and_parts(self.root, stats=stats)
        self.assertEqual(oos, {"zztbl": "Scala", "s__zztblonly": "Scala"})
        self.assertNotIn("zztbl", index)
        self.assertNotIn("s__zztblonly", index)
        self.assertIn("zztblkeep", index)
        self.assertIn("s__zztblshared", index)
        self.assertEqual(stats["out_of_scope"]["Scala"], {"index_keys": 2, "part_files": 1})

    def test_the_four_leave_a_build_over_the_real_library_and_nothing_else_does(self):
        refs = ["271.dat", "33176.dat", "6923.dat", "6934.dat", "3001.dat", "3024.dat",
                "4150pf1.dat", "33286.dat"]  # 33176 is asked for and must stay
        orig = conn_release._iter_ldraw_refs
        conn_release._iter_ldraw_refs = lambda root: refs
        self.addCleanup(setattr, conn_release, "_iter_ldraw_refs", orig)
        conn_release.ldraw.LIB = self._lib  # the real library, not the synthetic root
        stats = {}
        index, part_files, _c = conn_release.build_index_and_parts(self._lib, stats=stats)
        for k in self.FOUR:
            self.assertNotIn(k, index, k)
            self.assertNotIn(k, part_files, k)
        for k in ("3001", "3024", "4150pf1", "33286", "33176"):  # CHANGED earlier: + 33176
            self.assertIn(k, index, k)
        self.assertEqual(stats["out_of_scope"]["Scala"]["index_keys"], 3)  # CHANGED earlier: was 4
        oos = conn_release.out_of_scope_keys(self._lib)
        self.assertEqual({k: oos.get(k) for k in self.FOUR}, {k: "Scala" for k in self.FOUR})

    def test_the_title_test_is_not_widened(self):
        # none of the titles names Scala; the title test alone still misses them
        conn_release.ldraw.LIB = self._lib
        for k in self.FOUR + ("33176",):
            title = conn_release.ldraw.title(k)
            self.assertFalse(conn_release._names_family_as_itself(title, "Scala"), (k, title))
        # and the table stays exactly these three (CHANGED in: was four, with 33176)
        self.assertEqual(sorted(conn_release.EXPLICIT_FAMILY), sorted(self.FOUR))
        self.assertNotIn("33176", conn_release.EXPLICIT_FAMILY)

    def test_every_entry_carries_quotable_evidence(self):
        for k, ent in conn_release.EXPLICIT_FAMILY.items():
            self.assertEqual(ent["family"], "Scala", k)
            self.assertTrue(ent["evidence"].strip(), k)
            self.assertIn("Scala", ent["evidence"], k)

    def test_an_entry_with_empty_evidence_raises(self):
        for bad in ("", "   ", None):
            with self.assertRaises(ValueError, msg=repr(bad)):
                conn_release._validate_explicit_family({"zzx": {"family": "Scala", "evidence": bad}})
        with self.assertRaises(ValueError):
            conn_release._validate_explicit_family({"zzx": {"family": "Scala"}})
        with self.assertRaises(ValueError):
            conn_release._validate_explicit_family({"zzx": {"family": "Lego", "evidence": "x"}})

    def test_empty_evidence_fails_at_import(self):
        with open(conn_release.__file__, encoding="utf-8") as f:
            src = f.read()
        bad = src.replace("EXPLICIT_FAMILY = {",
                          'EXPLICIT_FAMILY = {"zzbad": {"family": "Scala", "evidence": ""},', 1)
        self.assertNotEqual(bad, src)
        mod = types.ModuleType("skridtvis._conn_release_import_probe")
        mod.__package__ = "skridtvis"
        with self.assertRaises(ValueError):
            exec(compile(bad, conn_release.__file__, "exec"), mod.__dict__)
        # the unmodified source imports cleanly the same way
        ok = types.ModuleType("skridtvis._conn_release_import_probe_ok")
        ok.__package__ = "skridtvis"
        exec(compile(src, conn_release.__file__, "exec"), ok.__dict__)


class TestTableAndHold(_SyntheticScopeLibrary):
    """CONTROLS fail on the code before the fix."""

    GOOD = 'LDraw header line "0 !KEYWORDS Scala"'

    def test_inert_keys_are_refused_at_import(self):
        for key in ("271.dat", "s\\271s01", "s/271s01", "s__271s01", "Abc"):
            with self.subTest(key=key):
                with self.assertRaises(ValueError):
                    conn_release._validate_explicit_family({key: {"family": "Scala", "evidence": self.GOOD}})
        conn_release._validate_explicit_family({"271": {"family": "Scala", "evidence": self.GOOD}})

    def test_evidence_must_quote_something(self):
        for bad in ("x", "TODO", "see the report", "\u200b", '""', '" "', '"\u200b"'):
            with self.subTest(evidence=bad):
                with self.assertRaises(ValueError):
                    conn_release._validate_explicit_family({"271": {"family": "Scala", "evidence": bad}})

    def test_the_shipped_table_quotes_only_ldraw_headers(self):
        # the evidence quotes the LDraw files' own titles and header lines, no catalogue's part names
        for key, ent in conn_release.EXPLICIT_FAMILY.items():
            self.assertIn(f"LDraw parts/{key}.dat", ent["evidence"])
            self.assertNotIn("name \"", ent["evidence"])
        self.assertIn("0 !KEYWORDS Rebrickable 312c, Scala", conn_release.EXPLICIT_FAMILY["271"]["evidence"])

    def test_at_build_a_key_not_in_the_library_is_refused_by_name(self):
        with self.assertRaises(ValueError) as cm:
            conn_release.check_explicit_family(self.root, {"zzmissing": {"family": "Scala", "evidence": self.GOOD}})
        self.assertIn("zzmissing", str(cm.exception))

    def test_at_build_a_key_the_title_rule_already_decides_is_refused(self):
        self._part("zzdup.dat", "Duplo Brick  2 x  2", self.STUD)
        with self.assertRaises(ValueError) as cm:
            conn_release.check_explicit_family(self.root, {"zzdup": {"family": "Scala", "evidence": self.GOOD}})
        self.assertIn("zzdup", str(cm.exception))
        self.assertIn("title rule", str(cm.exception))

    def test_a_good_entry_passes_the_build_check(self):
        self._part("zzgood.dat", "Plate  2 x  2 with Hinges", self.STUD)
        conn_release.check_explicit_family(self.root, {"zzgood": {"family": "Scala", "evidence": self.GOOD}})
        conn_release.check_explicit_family(self._lib)  # the shipped table, against the real library

    def test_build_runs_the_check_before_writing_anything(self):
        out = os.path.join(self.root, "rel")
        bad = {"zzmissing": {"family": "Scala", "evidence": self.GOOD}}
        conn_release.ldraw.LIB = self._lib
        started = AssertionError("build started its work before checking the evidence table")
        with mock.patch.dict(conn_release.EXPLICIT_FAMILY, bad), \
                mock.patch.object(conn_release, "build_index_and_parts", side_effect=started):
            with self.assertRaises(ValueError) as cm:
                conn_release.build(out, version="0.1.2-test")
        self.assertIn("zzmissing", str(cm.exception))
        self.assertFalse(os.path.exists(out))
        self.assertEqual([n for n in os.listdir(self.root) if n.startswith(".conn-release-build-")], [])

    def test_the_title_wins_over_the_table(self):
        # W5: in the scope rule itself, a part the title decides stays under its title's family
        self._part("zzdup.dat", "Duplo Brick  2 x  2", self.STUD)
        with mock.patch.dict(conn_release.EXPLICIT_FAMILY, {"zzdup": {"family": "Scala", "evidence": self.GOOD}}):
            self.assertEqual(conn_release.out_of_scope_keys(self.root), {"zzdup": "Duplo"})

    def test_a_system_part_naming_a_family_after_with_is_held_unverified_for_each(self):
        for fam in ("Duplo", "Scala", "Quatro"):
            with self.subTest(family=fam):
                for fn in os.listdir(os.path.join(self.root, "parts")):
                    fp = os.path.join(self.root, "parts", fn)
                    if os.path.isfile(fp):
                        os.remove(fp)
                conn_release._OOS_CACHE.pop(self.root, None)
                conn_release._DS_CACHE.pop(self.root, None)
                conn._cache.clear()
                p = "zz" + fam.lower()
                self._part(p + "sys.dat", "Brick  2 x  2 with " + fam + " Pattern", self.STUD)
                index, part_files, _c = conn_release.build_index_and_parts(self.root)
                self.assertIn(p + "sys", index)
                flags = [sh["verified"] for sh in part_files[p + "sys"]["shapes"]]
                self.assertTrue(flags)
                self.assertFalse(any(flags), fam)

    def test_a_subpart_shared_only_by_two_families_is_counted_once_under_the_first(self):
        want = {("Duplo", "Scala"): "Duplo", ("Duplo", "Quatro"): "Duplo", ("Scala", "Quatro"): "Scala"}
        for (f1, f2), expect in want.items():
            with self.subTest(pair=(f1, f2)):
                for fn in os.listdir(os.path.join(self.root, "parts", "s")):
                    os.remove(os.path.join(self.root, "parts", "s", fn))
                for fn in os.listdir(os.path.join(self.root, "parts")):
                    fp = os.path.join(self.root, "parts", fn)
                    if os.path.isfile(fp):
                        os.remove(fp)
                conn_release._OOS_CACHE.pop(self.root, None)
                conn_release._DS_CACHE.pop(self.root, None)
                n = "zzmix" + f1[0].lower() + f2[0].lower()  # unique: ldraw._lines caches by path
                self._part(n + "1.dat", f1 + " Brick  2 x  2", "1 16 0 0 0 1 0 0 0 1 0 0 0 1 s\\" + n + ".dat")
                self._part(n + "2.dat", f2 + " Brick  2 x  4", "1 16 0 0 0 1 0 0 0 1 0 0 0 1 s\\" + n + ".dat")
                self._part("s\\" + n + ".dat", "~Shared Wall", org="Subpart")
                oos = conn_release.out_of_scope_keys(self.root)
                self.assertEqual(oos["s__" + n], expect)
                self.assertEqual(conn_release.duplo_scala_keys(self.root)["s__" + n], expect)


@NEEDS_LIBRARIES
class TestOccupiedJointCensus(unittest.TestCase):
    """A class count, pinned exactly at its value on
    the whole library (the trial's manifest reads the same), so a
    change to what the class counts (the front window, the nested-Shortcut
    reading) cannot pass unnoticed. About 3.5 minutes."""

    def test_census_is_pinned(self):
        skip_unless_pinned_update(self)
        conn._cache.clear()
        self.assertEqual(conn_release.occupied_joint_census(conn_release.ldraw.LIB), (1281, 147))   # was (1289, 147) before LDraw release 2026-10


def _run_reader(*args):
    """the reference reader as a user runs it: a script, from the files alone"""
    import subprocess
    import sys
    from skridtvis import conn_ref_reader
    env = {"PATH": os.environ.get("PATH", ""), "PYTHONDONTWRITEBYTECODE": "1"}
    p = subprocess.run([sys.executable, conn_ref_reader.__file__] + list(args), capture_output=True, text=True,
                       env=env, cwd=tempfile.gettempdir())
    return p.returncode, p.stdout + p.stderr


class TestReleaseIntegrity(ReleaseBuildTestCase):
    """`--check` and the reference reader never pass an incomplete or altered release: the required files, the
    licence, SHA256SUMS over every file, and the manifest's counts recomputed from the part files."""

    def _copy(self):
        parent = tempfile.mkdtemp(prefix="skridtvis_conn_release_tamper_")
        self.addCleanup(shutil.rmtree, parent, ignore_errors=True)
        d = os.path.join(parent, "release")
        shutil.copytree(self.out_dir, d)
        return d

    def _edit_json(self, path, fn):
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        fn(data)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, sort_keys=True)

    def _cli_check(self, d):
        import io
        from contextlib import redirect_stdout
        out = io.StringIO()
        with redirect_stdout(out):
            rc = conn_release.main(["--check", d])
        return rc, out.getvalue()

    def assertCheckFails(self, d, *needles):
        rc, text = self._cli_check(d)
        self.assertNotEqual(0, rc, text)
        for n in needles:
            self.assertIn(n, text)
        return text

    def test_the_untouched_release_passes_both(self):
        rc, text = self._cli_check(self.out_dir)
        self.assertEqual(0, rc, text)
        self.assertIn("[PASS] release files", text)
        rc, text = _run_reader(self.out_dir)
        self.assertEqual(0, rc, text)
        self.assertIn("compares: joins:", text)
        self.assertIn("pairs:", text)
        self.assertIn("models:", text)
        self.assertIn("not: the freedom of rules.md 3", text)

    def test_no_licence_emptied_vectors_and_three_files_deleted(self):
        d = self._copy()
        self._edit_json(os.path.join(d, "manifest.json"), lambda m: m.pop("licence"))
        with open(os.path.join(d, "vectors.json"), "w", encoding="utf-8") as f:
            json.dump({"pairs": [], "joins": [], "models": []}, f)
        for fn in ("rules.md", "ATTRIBUTION.md", "parts/3001.json"):
            os.remove(os.path.join(d, fn))
        self.assertCheckFails(d, "manifest has no `licence`", "rules.md is missing", "ATTRIBUTION.md is missing",
                              "vectors.json holds no case", "parts/3001.json, which is missing",
                              "0 vector cases checked")
        rc, text = _run_reader(d)
        self.assertNotEqual(0, rc, text)
        self.assertNotIn("Traceback", text)

    def test_an_emptied_file_fails(self):
        for fn in ("rules.md", "ATTRIBUTION.md", "vectors.json"):
            with self.subTest(file=fn):
                d = self._copy()
                open(os.path.join(d, fn), "w").close()
                self.assertCheckFails(d, f"{fn} is empty")

    def test_a_moved_snap_fails_the_checker_and_the_reader(self):
        d = self._copy()
        self._edit_json(os.path.join(d, "parts", "3001.json"), lambda p: p["snaps"][0].__setitem__(1, p["snaps"][0][1] + 4.0))
        self.assertCheckFails(d, "parts/3001.json differs from the file the cut wrote")
        rc, text = _run_reader(d)
        self.assertEqual(1, rc, text)
        self.assertIn("parts/3001.json", text)

    def test_a_moved_snap_fails_the_readers_vectors_by_themselves(self):
        # the vectors alone, without the sums: the move that fails the checker's vectors fails the reader's
        from skridtvis import conn_ref_reader
        d = self._copy()
        self._edit_json(os.path.join(d, "parts", "3001.json"), lambda p: p["snaps"][0].__setitem__(1, p["snaps"][0][1] + 4.0))
        ok, report = conn_release_check.check(d)
        failed = {ln.split(":")[0].split()[-1] for ln in report.splitlines() if "[FAIL] pair" in ln or "[FAIL] model" in ln}
        self.assertTrue(failed, report)
        n, bad = conn_ref_reader.run(d, tuple(conn_ref_reader.COVER))
        self.assertEqual(failed, set(bad))

    def test_removed_snaps_fail(self):
        d = self._copy()
        self._edit_json(os.path.join(d, "parts", "3001.json"), lambda p: p.__setitem__("snaps", p["snaps"][:-2]))
        self.assertCheckFails(d, "parts/3001.json differs", "index entry 3001 says")

    def test_a_flipped_verified_fails(self):
        d = self._copy()
        self._edit_json(os.path.join(d, "parts", "3001.json"),
                        lambda p: p["shapes"][0].__setitem__("verified", not p["shapes"][0]["verified"]))
        self.assertCheckFails(d, "parts/3001.json differs", "verified_counts")

    def test_changed_counts_fail(self):
        d = self._copy()
        self._edit_json(os.path.join(d, "manifest.json"),
                        lambda m: m["counts"]["by_kind"].__setitem__("cyl", m["counts"]["by_kind"]["cyl"] + 1))
        self.assertCheckFails(d, "manifest counts")
        d = self._copy()
        self._edit_json(os.path.join(d, "manifest.json"), lambda m: m["counts"].__setitem__("parts", 1))
        self.assertCheckFails(d, "manifest counts")

    def test_a_changed_rules_text_fails(self):
        d = self._copy()
        with open(os.path.join(d, "rules.md"), "a", encoding="utf-8") as f:
            f.write("\nA stud meets anything.\n")
        self.assertCheckFails(d, "rules.md differs from the file the cut wrote")
        rc, text = _run_reader(d)
        self.assertEqual(1, rc, text)

    def test_an_added_or_unlisted_file_fails(self):
        d = self._copy()
        with open(os.path.join(d, "extra.txt"), "w") as f:
            f.write("x")
        self.assertCheckFails(d, "extra.txt is not listed in SHA256SUMS")

    def test_a_resealed_release_with_no_case_still_fails(self):
        # sums and manifest rewritten to match: the files are consistent, and a run that checks nothing fails
        from skridtvis import conn_release_files, conn_ref_reader
        d = self._copy()
        with open(os.path.join(d, "vectors.json"), "w", encoding="utf-8") as f:
            json.dump({"pairs": [], "joins": [], "models": []}, f)
        h = conn_release_files.write_sums(d)
        self._edit_json(os.path.join(d, "manifest.json"), lambda m: m.__setitem__("sha256sums", h))
        text = self.assertCheckFails(d, "no case to check")
        self.assertNotIn("differs", text)
        rc, text = _run_reader(d)
        self.assertEqual(1, rc, text)
        self.assertIn("0 of 0 vectors agree", text)
        self.assertEqual((0, []), conn_ref_reader.run(d))

    def test_the_reader_with_no_argument_or_no_vectors_says_so(self):
        rc, text = _run_reader()
        self.assertEqual(2, rc, text)
        self.assertIn("RELEASE_DIR", text)
        d = self._copy()
        os.remove(os.path.join(d, "vectors.json"))
        rc, text = _run_reader(d)
        self.assertEqual(2, rc, text)
        self.assertIn("cannot read the release", text)
        self.assertNotIn("Traceback", text)
        rc, text = self._cli_check(d)
        self.assertEqual(1, rc, text)
        self.assertIn("vectors: cannot be read", text)

    def test_the_cut_refuses_to_publish_counts_its_files_do_not_hold(self):
        tmp = tempfile.mkdtemp(prefix="skridtvis_finish_")
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        d = os.path.join(tmp, "r")
        shutil.copytree(self.out_dir, d)
        with open(os.path.join(d, "manifest.json"), encoding="utf-8") as f:
            man = json.load(f)
        parts = {fn[:-5]: json.load(open(os.path.join(d, "parts", fn), encoding="utf-8"))
                 for fn in os.listdir(os.path.join(d, "parts"))}
        man["counts"]["with_snaps"] += 1
        with self.assertRaises(ValueError):
            conn_release._finish(d, man, parts)


def _mini(root, refs, cases):
    """a folder with an index, part files and vectors, as a test writes one before `conn_release.seal`"""
    os.makedirs(os.path.join(root, "parts"))
    index = {}
    for ref in refs:
        part, cov = conn_release.part_release_data(ref)
        key = conn_release.release_name(ref)
        with open(os.path.join(root, "parts", key + ".json"), "w", encoding="utf-8") as f:
            json.dump(part, f)
        index[key] = {"file": f"parts/{key}.json", "coverage": cov, "snaps": len(part["snaps"])}
    with open(os.path.join(root, "manifest.json"), "w", encoding="utf-8") as f:
        json.dump({"version": "mini-test", "index": index}, f)
    with open(os.path.join(root, "vectors.json"), "w", encoding="utf-8") as f:
        json.dump({"pairs": cases, "joins": [], "models": []}, f)
    return root


class TestSetMaterialDecidesTheCreditList(ReleaseBuildTestCase):
    """The credit list of the models `sets` rows were read from, and its section of ATTRIBUTION.md, ship exactly
    when a part file holds a shape whose source is `sets`; the checker decides that by reading the part files."""

    def _case(self):
        with open(os.path.join(self.out_dir, "vectors.json"), encoding="utf-8") as f:
            return [c for c in json.load(f)["pairs"] if c["name"] == "brick_on_brick_flush"]

    def _tmp(self):
        tmp = tempfile.mkdtemp(prefix="skridtvis_sets_")
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        return os.path.join(tmp, "rel")

    def test_a_cut_without_sets_rows_neither_needs_nor_writes_the_list(self):
        d = _mini(self._tmp(), ["3001", "3003"], self._case())
        conn_release.seal(d)
        self.assertFalse(os.path.exists(os.path.join(d, conn_release.OMR_CREDITS)))
        with open(os.path.join(d, "ATTRIBUTION.md"), encoding="utf-8") as f:
            att = f.read()
        self.assertNotIn("Official Model Repository", att)
        self.assertIn("https://creativecommons.org/licenses/by/2.0/", att)
        ok, report = conn_release_check.check(d)
        self.assertTrue(ok, report)
        # and from a package with no credit list at all
        src = os.path.dirname(os.path.dirname(os.path.abspath(conn_release.__file__)))
        bare = tempfile.mkdtemp(prefix="skridtvis_nolist_")
        self.addCleanup(shutil.rmtree, bare, ignore_errors=True)
        os.makedirs(os.path.join(bare, "skridtvis"))
        shutil.copyfile(os.path.join(src, "skridtvis", "conn_rules.md"), os.path.join(bare, "skridtvis", "conn_rules.md"))
        d2 = _mini(self._tmp(), ["3001"], self._case())
        conn_release.seal(d2, skridtvis_repo=bare)
        self.assertTrue(conn_release_check.check(d2)[0])

    def test_a_cut_with_a_sets_row_ships_the_list_and_the_checker_requires_it(self):
        d = _mini(self._tmp(), ["3001"], self._case())
        # one shape relabelled `sets` (a made-up label on a test copy)
        p = os.path.join(d, "parts", "3001.json")
        with open(p, encoding="utf-8") as f:
            part = json.load(f)
        part["shapes"][-1]["source"] = "sets"
        with open(p, "w", encoding="utf-8") as f:
            json.dump(part, f)
        src = os.path.dirname(os.path.dirname(os.path.abspath(conn_release.__file__)))
        if not os.path.isfile(os.path.join(src, "skridtvis", "data", conn_release.OMR_CREDITS)):
            with self.assertRaises(FileNotFoundError):     # a package without the list cannot cut such a release
                conn_release.seal(d)
            return
        conn_release.seal(d)
        self.assertTrue(os.path.isfile(os.path.join(d, conn_release.OMR_CREDITS)))
        with open(os.path.join(d, "ATTRIBUTION.md"), encoding="utf-8") as f:
            att = " ".join(f.read().split())
        self.assertIn("## LDraw Official Model Repository", att)
        self.assertIn("every shape whose `source` is `sets`", att)
        self.assertIn("No other `source` carries material read from them", att)
        ok, report = conn_release_check.check(d)
        self.assertTrue(ok, report)
        # the list removed and SHA256SUMS rewritten to match: the part files still say `sets`, so it fails
        from skridtvis import conn_release_files
        os.remove(os.path.join(d, conn_release.OMR_CREDITS))
        h = conn_release_files.write_sums(d)
        with open(os.path.join(d, "manifest.json"), encoding="utf-8") as f:
            man = json.load(f)
        man["sha256sums"] = h
        with open(os.path.join(d, "manifest.json"), "w", encoding="utf-8") as f:
            json.dump(man, f)
        ok, report = conn_release_check.check(d)
        self.assertFalse(ok)
        self.assertIn("omr-models.json (their credit list) is missing", report)


class TestTheVerdictFixtureRelease(unittest.TestCase):
    """tests/fixtures/verdict/release is a whole release: it passes the checker and the reader, every shape names
    its source and licence, and it carries its attribution (its rows are LDCad Shadow Library rows and the rows the
    engine derives beside them, under CC BY-SA 4.0)."""
    REL = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures", "verdict", "release")

    def test_it_passes_the_checker_and_the_reader(self):
        ok, report = conn_release_check.check(self.REL)
        self.assertTrue(ok, report)
        rc, text = _run_reader(self.REL)
        self.assertEqual(0, rc, text)

    def _copy(self):
        parent = tempfile.mkdtemp(prefix="skridtvis_fixture_copy_")
        self.addCleanup(shutil.rmtree, parent, ignore_errors=True)
        d = os.path.join(parent, "release")
        shutil.copytree(self.REL, d)
        return d

    def test_altered_copies_fail_without_the_libraries(self):
        # the integrity checks read only the files, so they hold where no library is installed
        d = self._copy()
        p = os.path.join(d, "parts", "3001.json")
        with open(p, encoding="utf-8") as f:
            part = json.load(f)
        part["snaps"][0][1] += 4.0
        with open(p, "w", encoding="utf-8") as f:
            json.dump(part, f)
        ok, report = conn_release_check.check(d)
        self.assertFalse(ok)
        self.assertIn("parts/3001.json differs from the file the cut wrote", report)
        rc, text = _run_reader(d)
        self.assertEqual(1, rc, text)
        d = self._copy()
        with open(os.path.join(d, "manifest.json"), encoding="utf-8") as f:
            man = json.load(f)
        man.pop("licence")
        with open(os.path.join(d, "manifest.json"), "w", encoding="utf-8") as f:
            json.dump(man, f)
        ok, report = conn_release_check.check(d)
        self.assertFalse(ok)
        self.assertIn("manifest has no `licence`", report)

    def test_the_reader_refuses_without_a_traceback(self):
        rc, text = _run_reader()
        self.assertEqual(2, rc, text)
        self.assertIn("usage: python3 conn_ref_reader.py RELEASE_DIR", text)
        d = self._copy()
        os.remove(os.path.join(d, "vectors.json"))
        rc, text = _run_reader(d)
        self.assertEqual(2, rc, text)
        self.assertIn("cannot read the release", text)
        self.assertNotIn("Traceback", text)
        ok, report = conn_release_check.check(d)
        self.assertFalse(ok)
        self.assertIn("vectors: cannot be read", report)

    def test_it_carries_its_licence(self):
        with open(os.path.join(self.REL, "manifest.json"), encoding="utf-8") as f:
            man = json.load(f)
        self.assertEqual("CC-BY-SA-4.0", man["licence"])
        with open(os.path.join(self.REL, "ATTRIBUTION.md"), encoding="utf-8") as f:
            att = f.read()
        for needle in ("LDCad Shadow Library", "Roland Melkert and contributors", "CC BY-SA 4.0",
                       "https://github.com/RolandMelkert/LDCadShadowLibrary",
                       "https://creativecommons.org/licenses/by-sa/4.0/"):
            self.assertIn(needle, att)
        for fn in os.listdir(os.path.join(self.REL, "parts")):
            with open(os.path.join(self.REL, "parts", fn), encoding="utf-8") as f:
                for sh in json.load(f)["shapes"]:
                    self.assertIn(sh["source"], ("shadow", "derived"), fn)
                    self.assertEqual("CC-BY-SA-4.0", sh["licence"], fn)


class TestShadowLibraryIdentity(unittest.TestCase):
    """The release names the shadow library by a hash of its files' content, the same for two unpackings of one
    download on different dates, and by git commit only when the folder is the top of its own checkout."""

    def _fake(self, root, when):
        os.makedirs(os.path.join(root, "parts", "s"))
        for rel, text in (("parts/1.dat", "0 a made-up part\n"), ("parts/s/1s01.dat", "0 a made-up subpart\n"),
                          ("LICENSE.md", "made up\n")):
            p = os.path.join(root, rel)
            with open(p, "w") as f:
                f.write(text)
            os.utime(p, (when, when))
        with open(os.path.join(root, ".DS_Store"), "w") as f:
            f.write(str(when))

    def test_two_unpackings_on_different_dates_have_one_identity(self):
        tmp = tempfile.mkdtemp(prefix="skridtvis_shadow_id_")
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        a, b = os.path.join(tmp, "a"), os.path.join(tmp, "b")
        self._fake(a, 1_000_000_000)
        self._fake(b, 1_700_000_000)
        ia, ib = conn_release._shadow_identity(a), conn_release._shadow_identity(b)
        self.assertEqual(ia, ib)
        self.assertEqual(3, ia["files"])
        self.assertIsNone(ia["git_commit"])
        with open(os.path.join(b, "parts", "1.dat"), "a") as f:
            f.write("1 16 0 0 0 1 0 0 0 1 0 0 0 1 x.dat\n")
        self.assertNotEqual(ia["content_sha256"], conn_release._shadow_identity(b)["content_sha256"])

    def test_git_commit_only_at_the_top_of_a_checkout(self):
        import subprocess
        tmp = tempfile.mkdtemp(prefix="skridtvis_shadow_git_")
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        top = os.path.join(tmp, "lib")
        self._fake(top, 1_000_000_000)
        try:
            for args in (["init", "-q"], ["add", "-A"],
                         ["-c", "user.name=t", "-c", "user.email=t" + "@" + "example.invalid", "commit", "-q", "-m", "x"]):
                subprocess.run(["git", "-C", top] + args, check=True, capture_output=True)
        except (OSError, subprocess.CalledProcessError):
            self.skipTest("git is not available")
        head = subprocess.run(["git", "-C", top, "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
        got = conn_release._shadow_identity(top)
        self.assertEqual(head, got["git_commit"])
        self.assertIs(False, got["git_dirty"])
        self.assertIsNone(conn_release._shadow_identity(os.path.join(top, "parts"))["git_commit"])


@NEEDS_LIBRARIES
class TestWarmWithoutFork(unittest.TestCase):
    """`conn release --jobs N` warms its caches in worker processes with the forkserver start method, or spawn where
    forkserver is missing (forced here); never fork."""

    def test_never_fork(self):
        import multiprocessing
        with mock.patch.object(multiprocessing, "get_all_start_methods", return_value=["fork", "spawn", "forkserver"]):
            self.assertEqual("forkserver", conn_release.start_method())
        with mock.patch.object(multiprocessing, "get_all_start_methods", return_value=["fork", "spawn"]):
            self.assertEqual("spawn", conn_release.start_method())

    def test_jobs_two_with_the_default_method(self):
        refs = ["3001.dat", "3003.dat"]
        conn._cache.clear()
        method = conn_release.warm(2, refs=refs)
        self.assertIn(method, ("forkserver", "spawn"))
        for r in ("3001", "3003"):
            self.assertTrue(any(r in str(k) for k in conn._cache), r)

    def test_jobs_two_with_spawn(self):
        import multiprocessing
        refs = ["3001.dat", "3003.dat", "3024.dat", "3020.dat"]
        conn._cache.clear()
        with mock.patch.object(multiprocessing, "get_all_start_methods", return_value=["spawn"]):
            self.assertEqual("spawn", conn_release.start_method())
            with mock.patch.object(multiprocessing, "get_context",
                                   side_effect=lambda m=None: multiprocessing.context._default_context.get_context(
                                       "spawn" if m is None else m)):
                method = conn_release.warm(2, refs=refs)
        self.assertEqual("spawn", method)
        for r in ("3001", "3003", "3024", "3020"):
            self.assertTrue(any(str(k).lower().startswith(r) or r in str(k) for k in conn._cache), r)

    def test_the_cli_with_jobs_two_and_spawn_cuts_a_release(self):
        import io
        import multiprocessing
        from contextlib import redirect_stdout, redirect_stderr
        tmp = tempfile.mkdtemp(prefix="skridtvis_spawn_cut_")
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        small = {"3001.dat", "3003.dat", "3024.dat"}
        out = os.path.join(tmp, "rel")
        with mock.patch.object(conn_release, "_iter_ldraw_refs",
                               lambda root: [r for r in _REAL_ITER_LDRAW_REFS(root) if r in small]), \
                mock.patch.object(multiprocessing, "get_all_start_methods", return_value=["spawn"]), \
                mock.patch.object(multiprocessing, "get_context",
                                  side_effect=lambda m=None: multiprocessing.context._default_context.get_context(
                                      "spawn" if m is None else m)), \
                redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            conn._cache.clear()
            rc = conn_release.main([out, "--jobs", "2", "--quiet", "--version", "0.0.0-spawn"])
        self.assertEqual(0, rc)
        # a whole release: its files pass (its vectors place parts this three-part cut does not hold)
        from skridtvis import conn_release_files
        ok, lines = conn_release_files.check_files(out)
        self.assertTrue(ok, lines)
        with open(os.path.join(out, "manifest.json"), encoding="utf-8") as f:
            self.assertEqual(3, json.load(f)["counts"]["parts"])


class TestReleaseSchemas(ReleaseBuildTestCase):
    """The shipped JSON Schemas (skridtvis/schemas/) describe what a cut writes: its manifest and every part file
    validate, and a wrong one does not."""

    def test_the_cut_validates(self):
        from skridtvis.schemas import validate
        man_s, part_s = validate.load("release-manifest.schema.json"), validate.load("release-part.schema.json")
        self.assertEqual([], validate.errors(self.manifest, man_s))
        for fn in sorted(os.listdir(os.path.join(self.out_dir, "parts"))):
            self.assertEqual([], validate.errors(self._load_part(fn[:-5]), part_s), fn)
        for d in (TestTheVerdictFixtureRelease.REL,):
            with open(os.path.join(d, "manifest.json"), encoding="utf-8") as f:
                self.assertEqual([], validate.errors(json.load(f), man_s))

    def test_a_wrong_file_does_not(self):
        from skridtvis.schemas import validate
        man_s, part_s = validate.load("release-manifest.schema.json"), validate.load("release-part.schema.json")
        bad = dict(self.manifest, licence="CC-BY-4.0", skridtvis_commit="unknown")
        self.assertEqual(2, len(validate.errors(bad, man_s)))
        part = self._load_part("3001")
        part["shapes"][0].pop("source")
        part["snaps"][0] = part["snaps"][0][:3]
        self.assertEqual(2, len(validate.errors(part, part_s)))
        with self.assertRaises(ValueError):
            validate.errors({}, {"oneOf": []})


@NEEDS_LIBRARIES
class TestDuplicateCorrectionRowsRefuseTheCut(unittest.TestCase):
    """A correction row equal to a row its part already has (made up here: a copy of one of 3001's own studs) is
    stale; the cut names it on stderr and refuses with exit 2, before writing anything."""

    def setUp(self):
        from skridtvis import conn_kinds
        self.tmp = tempfile.mkdtemp(prefix="skridtvis_dup_rows_")
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self._dir, self._dups = conn.OVERRIDES_DIR, list(conn._DUPLICATES)
        conn._cache.clear()
        conn_kinds._patch_memo.clear()
        stud = next(c for c in conn.points("3001") if c.gender == "M" and c.kind == "cyl")
        row = {"from": "hand", "kind": "cyl", "gender": "M", "pos": list(stud.pos), "R": list(stud.R),
               "secs": [list(s) for s in stud.secs], "caps": stud.caps}
        conn.OVERRIDES_DIR = os.path.join(self.tmp, "overrides")
        os.makedirs(conn.OVERRIDES_DIR)
        with open(os.path.join(conn.OVERRIDES_DIR, "3001.patch.json"), "w", encoding="utf-8") as f:
            json.dump({"_note": "a synthetic correction repeating one of the part's own rows, for the test only",
                       "add": [row]}, f)
        conn._cache.clear()
        conn_kinds._patch_memo.clear()

    def tearDown(self):
        from skridtvis import conn_kinds
        conn.OVERRIDES_DIR = self._dir
        conn._DUPLICATES[:] = self._dups
        conn._cache.clear()
        conn_kinds._patch_memo.clear()

    def test_the_cut_refuses(self):
        import io
        from contextlib import redirect_stdout, redirect_stderr
        out, err = os.path.join(self.tmp, "rel"), io.StringIO()
        small = {"3001.dat", "3003.dat"}
        with mock.patch.object(conn_release, "_iter_ldraw_refs",
                               lambda root: [r for r in _REAL_ITER_LDRAW_REFS(root) if r in small]), \
                redirect_stdout(io.StringIO()), redirect_stderr(err):
            rc = conn_release.main([out, "--quiet", "--version", "0.0.0-dup"])
        self.assertEqual(2, rc, err.getvalue())
        self.assertIn("3001: a correction row repeats a row the part already has", err.getvalue())
        self.assertFalse(os.path.exists(out))
        self.assertEqual([], [d for d in os.listdir(self.tmp) if d.startswith(".conn-release-build-")])


if __name__ == "__main__":
    unittest.main()
