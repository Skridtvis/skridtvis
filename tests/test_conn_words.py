# SPDX-License-Identifier: Apache-2.0
"""the 0.2.0 connection release. Under 60 s: the per-word vectors are built
once, a mini release (only the parts those vectors place, written by `part_release_data`, indexed by the release's
own resolution) is put in a temp folder, and both readers run on it: the engine's release checker and the tiny reference
reader that reads only the files."""
import json
import os
import shutil
import tempfile
import unittest

from skridtvis import conn_kinds, conn_ref_reader, conn_release, conn_release_check, conn_vectors_kinds

# the tests marked with this need both libraries; without them they skip, saying what to set
NEEDS_LIBRARIES = unittest.skipUnless(os.environ.get("SKRIDTVIS_LDRAW") and os.environ.get("SKRIDTVIS_SHADOW"),
                                      "needs the LDraw and shadow libraries: set SKRIDTVIS_LDRAW and SKRIDTVIS_SHADOW")

WORDS7 = ("stud", "bar", "clip", "pin", "axle", "hinge", "ball")


def _has_set_rows(part):
    """True when this copy of the data carries correction rows of provenance `sets` for `part` (rows a user builds
    with the mining tools; a copy may carry none)."""
    pi = conn_kinds.patch_info(part)
    return bool(pi and pi["sets"])


def _mini_release(root, cases):
    refs = {p["ref"] for c in cases for p in c["placements"]}
    index = {}
    os.makedirs(os.path.join(root, "parts"))
    for ref in sorted(refs):
        key = conn_release.release_name(ref)
        final, _cov, _reason = conn_release.resolve_ref(conn_release._strip_dat(ref))
        fkey = conn_release.release_name(final)
        part, cov = conn_release.part_release_data(final)
        with open(os.path.join(root, "parts", fkey + ".json"), "w") as f:
            json.dump(part, f)
        index[key] = {"file": f"parts/{fkey}.json", "coverage": cov, "snaps": len(part["snaps"])}
        index.setdefault(fkey, dict(index[key]))
    with open(os.path.join(root, "manifest.json"), "w") as f:
        json.dump({"version": "0.2.0-test", "index": index}, f)
    with open(os.path.join(root, "vectors.json"), "w") as f:
        json.dump({"pairs": [], "models": [], "joins": cases}, f)
    conn_release.seal(root)  # licence, rules.md, ATTRIBUTION.md, counts and SHA256SUMS, as a cut writes them


@NEEDS_LIBRARIES
class TestWordVectorsMiniRelease(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.cases = conn_vectors_kinds.build()
        cls.tmp = tempfile.mkdtemp(prefix="skridtvis_words_")
        cls.rel = os.path.join(cls.tmp, "rel")
        os.makedirs(cls.rel)
        _mini_release(cls.rel, cls.cases)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    # item 1: provenance and licence per row
    def test_patch_rows_carry_their_round_and_licence(self):
        d, cov = conn_release.part_release_data("86500")
        self.assertEqual(d["patch"]["rounds"], ["hand"])
        src = {s["source"] for s in d["shapes"]}
        self.assertIn("patch:hand", src)
        self.assertIn("shadow", src)
        for s in d["shapes"]:
            self.assertEqual(s["licence"], "CC-BY-SA-4.0")
            self.assertEqual(s["ldcad"], s["source"] == "shadow")

    @unittest.skipUnless(_has_set_rows("6015"), "this copy of the data has no set rows for 6015 (the synthetic "
                                                "test of the same behaviour is TestCorrectionProvenance)")
    def test_sets_rows_carry_seat_by_release_name(self):
        d, _ = conn_release.part_release_data("6015")
        sh = d["shapes"][0]
        self.assertEqual(sh["source"], "sets")
        self.assertFalse(sh["ldcad"])
        self.assertEqual(sh["seat"], {"6014a": [0.0, 1.0]})

    def test_every_part_credited_to_the_shadow_library_has_its_correction_file(self):
        # a part in COPIED_FROM_SHADOW whose correction file is not in this copy would credit rows that do not exist
        od = os.path.join(os.path.dirname(conn_kinds.__file__), "conn_overrides")
        for part in sorted(conn_kinds.COPIED_FROM_SHADOW):
            with self.subTest(part=part):
                self.assertTrue(any(os.path.isfile(os.path.join(od, part + ext)) for ext in (".json", ".patch.json")))

    def test_correction_rows_written_from_shadow_rows_credit_the_shadow_library(self):
        # 18729 copies 3003's four bottom anti-studs; 1762 writes its four in 3003's rows' values: both ship ldcad
        # true (the shadow library is credited for them), under their own source
        for part, source in (("18729", "patch:hand"), ("1762", "override")):
            with self.subTest(part=part):
                d, _ = conn_release.part_release_data(part)
                mine = [s for s in d["shapes"] if s["source"] == source]
                self.assertTrue(mine, d["shapes"])        # one shape per kind of row; the four places share it
                self.assertTrue(all(s["ldcad"] for s in mine))

    @unittest.skipUnless(_has_set_rows("3828"), "this copy of the data has no correction of 3828 (the synthetic "
                                                "test of the same behaviour is TestCorrectionProvenance)")
    def test_a_dropped_row_is_gone_and_counted(self):
        d, _ = conn_release.part_release_data("3828")
        self.assertEqual(d["patch"]["dropped"], 1)
        self.assertFalse(any(s["gender"] == "M" and s["kind"] == "cyl" for s in d["shapes"]))

    # item 2: the seven words and the eighth
    def test_words(self):
        want = {"3005": {"stud"}, "32062": {"axle"}, "2780": {"pin", "bar"}, "61252": {"stud", "clip"},
                "14417": {"stud", "bar", "ball"}, "44301b": {"stud", "bar", "hinge"}}
        if _has_set_rows("6015"):
            want["6015"] = {"other"}
        for p, words in want.items():
            d, _ = conn_release.part_release_data(p)
            self.assertEqual({s["word"] for s in d["shapes"]}, words, p)
        self.assertEqual(set(conn_kinds.WORDS), set(WORDS7) | {"other"})

    # item 3: turn rules
    def test_turn_rules(self):
        d, _ = conn_release.part_release_data("44301b")
        self.assertTrue(d["click"])
        fg = [s for s in d["shapes"] if s["kind"] == "finger"][0]
        self.assertEqual(fg["turn"], {"rule": "detents", "about": "axis", "step": 22.5, "held_within": 1.0,
                                      "zero": "join"})
        d, _ = conn_release.part_release_data("3713")
        self.assertEqual(d["shapes"][0]["turn"]["rule"], "steps")
        if _has_set_rows("2377"):
            d, _ = conn_release.part_release_data("2377")
            self.assertEqual([s["turn"]["rule"] for s in d["shapes"] if s["kind"] == "gen"], ["turns"])

    # item 4: the vectors
    def test_six_and_six_per_word(self):
        for w in WORDS7:
            good = [c for c in self.cases if c["word"] == w and c["join"]]
            bad = [c for c in self.cases if c["word"] == w and not c["join"]]
            self.assertGreaterEqual(len(good), 6, w)
            self.assertGreaterEqual(len(bad), 6, w)

    def test_hard_cases(self):
        by = {c["name"]: c for c in self.cases}
        self.assertTrue(by["stud_dome_on_jumper_centre_stud"]["join"])
        dish = by["stud_dish_3960_centred_on_four_studs"]
        self.assertTrue(dish["join"])
        self.assertEqual(len(dish["expect"]["pairs"]), 2)
        self.assertTrue(by["hinge_click_at_detent_67_5"]["expect"]["held"])
        self.assertFalse(by["hinge_click_between_detents_100"]["expect"]["held"])
        self.assertEqual(by["axle_in_mixed_hole_4032a"]["expect"]["turn"]["rule"], "steps")
        self.assertEqual(by["axle_in_round_pin_hole_turns_free"]["expect"]["turn"]["rule"], "free")
        self.assertFalse(by["stud_plate_1x2_beside_jumper_stud"]["join"])

    def test_skridtvis_checker_passes_every_join_vector(self):
        rel = conn_release_check.Release(self.rel)
        bad = []
        for c in self.cases:
            ok, msg = conn_release_check.run_join_case(rel, c)
            if not ok:
                bad.append((c["name"], msg))
        self.assertEqual(bad, [])

    def test_checker_catches_a_wrong_turn(self):
        rel = conn_release_check.Release(self.rel)
        c = json.loads(json.dumps([x for x in self.cases if x["name"] == "axle_in_bush"][0]))
        c["expect"]["turn"] = {"rule": "free", "about": "axis"}
        self.assertFalse(conn_release_check.run_join_case(rel, c)[0])

    # item 6: the tiny reader, from the files alone
    def test_reference_reader_agrees(self):
        n, bad = conn_ref_reader.run(self.rel)
        self.assertEqual(n, len(self.cases))
        self.assertEqual(bad, [])

    def test_reference_reader_is_small_and_standalone(self):
        path = conn_ref_reader.__file__
        with open(path) as f:
            src = f.read()
        self.assertLess(len([ln for ln in src.splitlines() if not ln.startswith("# SPDX")]), 200)
        self.assertNotIn("from skridtvis", src)
        self.assertNotIn("from .", src)


@NEEDS_LIBRARIES
class TestMiniReleaseFromTheCommandLine(unittest.TestCase):
    """The release checker through `skridtvis conn release --check`, and the reference reader run as a script, on a mini
    release of a few join vectors: both pass a whole release and fail a broken one."""

    @classmethod
    def setUpClass(cls):
        cases = conn_vectors_kinds.build()
        cls.cases = [c for c in cases if c["word"] == "stud"][:4]
        cls.tmp = tempfile.mkdtemp(prefix="skridtvis_cli_")
        cls.rel = os.path.join(cls.tmp, "rel")
        os.makedirs(cls.rel)
        _mini_release(cls.rel, cls.cases)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def _cli(self, *argv):
        import io
        from contextlib import redirect_stdout, redirect_stderr
        from skridtvis import __main__ as cli
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            rc = cli.main(list(argv))
        return rc, out.getvalue() + err.getvalue()

    def _broken_copy(self):
        bad = os.path.join(self.tmp, "broken")
        shutil.rmtree(bad, ignore_errors=True)
        shutil.copytree(self.rel, bad)
        victim = sorted(os.listdir(os.path.join(bad, "parts")))[0]
        os.remove(os.path.join(bad, "parts", victim))
        return bad, victim

    def test_the_checker_passes_a_whole_release(self):
        rc, text = self._cli("conn", "release", "--check", self.rel)
        self.assertEqual(0, rc, text)
        self.assertIn("[PASS] release files", text)

    def test_the_checker_fails_a_release_missing_a_part_file(self):
        bad, victim = self._broken_copy()
        rc, text = self._cli("conn", "release", "--check", bad)
        self.assertNotEqual(0, rc)
        self.assertIn(victim, text)

    def test_the_reader_runs_as_a_script(self):
        import subprocess
        import sys
        env = {"PATH": os.environ.get("PATH", ""), "PYTHONDONTWRITEBYTECODE": "1"}
        p = subprocess.run([sys.executable, conn_ref_reader.__file__, self.rel], capture_output=True, text=True,
                           env=env, cwd=self.tmp)
        self.assertEqual(0, p.returncode, p.stdout + p.stderr)
        bad, _victim = self._broken_copy()
        p = subprocess.run([sys.executable, conn_ref_reader.__file__, bad], capture_output=True, text=True,
                           env=env, cwd=self.tmp)
        self.assertNotEqual(0, p.returncode)


class TestEveryCorrectionFileSaysHowItWasMade(unittest.TestCase):
    """Every file in skridtvis/conn_overrides/ carries a note of how its rows were made, and holds only the fields its
    kind allows, so the provenance each release ships per row can be traced to a file."""

    ROW = {"from", "kind", "gender", "pos", "R", "secs", "caps", "id", "group", "slide", "match", "seat", "turns",
           "grid", "center", "seq"}

    def test_notes_and_fields(self):
        from skridtvis import conn
        names = sorted(f for f in os.listdir(conn.OVERRIDES_DIR) if f.endswith(".json"))
        self.assertGreater(len(names), 10)
        for fn in names:
            with self.subTest(file=fn):
                with open(os.path.join(conn.OVERRIDES_DIR, fn), encoding="utf-8") as f:
                    d = json.load(f)
                notes = [v for k, v in d.items() if k.startswith("_note") or k == "about"]
                self.assertTrue(notes and all(isinstance(v, str) and len(v) > 20 for v in notes))
                if fn.endswith(".patch.json"):
                    self.assertLessEqual({k for k in d if not k.startswith("_note")}, {"add", "drop"})
                    for row in d.get("add", []):
                        self.assertLessEqual(set(row), self.ROW)
                        self.assertIn(row["kind"], ("cyl", "gen", "clip", "finger"))
                for row in d.get("add", []) + d.get("drop", []) + d.get("conns", []):
                    self.assertIn(row.get("from"), ("hand", "scan", "sets"))


@NEEDS_LIBRARIES
class TestCorrectionProvenance(unittest.TestCase):
    """The provenance of a correction row is its structured field `from`, required by the loader; a note's free text
    never decides it."""

    def setUp(self):
        from skridtvis import conn
        self.conn = conn
        self.tmp = tempfile.mkdtemp(prefix="skridtvis_prov_")
        self._dir = conn.OVERRIDES_DIR
        conn.OVERRIDES_DIR = self.tmp
        conn._cache.clear()
        conn_kinds._patch_memo.clear()

    def tearDown(self):
        self.conn.OVERRIDES_DIR = self._dir
        self.conn._cache.clear()
        conn_kinds._patch_memo.clear()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _write(self, name, data):
        with open(os.path.join(self.tmp, name), "w", encoding="utf-8") as f:
            json.dump(data, f)

    ROW = {"kind": "cyl", "gender": "M", "pos": [0, -40, 0], "R": [1, 0, 0, 0, 1, 0, 0, 0, 1],
           "secs": [["R", 6, 4]], "caps": "one"}

    def test_a_row_without_from_is_refused(self):
        self._write("3001.patch.json", {"_note": "a synthetic test file with a row and no provenance field",
                                        "add": [dict(self.ROW)]})
        with self.assertRaisesRegex(ValueError, "3001.patch.json.*from"):
            self.conn.points("3001")

    def test_a_full_override_without_from_is_refused(self):
        self._write("3001.json", {"_note": "a synthetic full override with no provenance field",
                                  "conns": [dict(self.ROW)]})
        with self.assertRaisesRegex(ValueError, "3001.json.*from"):
            self.conn.points("3001")

    def test_an_unreadable_file_is_refused_not_skipped(self):
        with open(os.path.join(self.tmp, "3001.patch.json"), "w") as f:
            f.write("{ not json")
        with self.assertRaisesRegex(ValueError, "3001.patch.json.*cannot be read"):
            self.conn.points("3001")

    def test_a_seat_is_keyed_by_release_name(self):
        row = {"from": "sets", "kind": "gen", "gender": "M", "group": "tyreseat", "match": "size",
               "pos": [0, 0, 0], "R": [1, 0, 0, 0, 1, 0, 0, 0, 1], "secs": [], "seat": {"6014a": [0, 1]}}
        self._write("3001.patch.json", {"_note": "a synthetic seat row, for the test of its release form only",
                                        "add": [row]})
        shapes = [s for s in conn_release.part_release_data("3001")[0]["shapes"] if s["kind"] == "gen"]
        self.assertEqual(1, len(shapes))
        self.assertEqual("sets", shapes[0]["source"])
        self.assertFalse(shapes[0]["ldcad"])
        self.assertEqual({"6014a": [0.0, 1.0]}, shapes[0]["seat"])

    def test_a_dropped_row_is_gone_and_counted(self):
        before = [s for s in conn_release.part_release_data("3001")[0]["shapes"]]
        self.conn._cache.clear()
        conn_kinds._patch_memo.clear()
        self._write("3001.patch.json", {"_note": "a synthetic drop of the brick's top studs, for the test only",
                                        "drop": [{"from": "hand", "gender": "M", "kind": "cyl"}]})
        d = conn_release.part_release_data("3001")[0]
        self.assertEqual(1, d["patch"]["dropped"])
        self.assertTrue(any(s["gender"] == "M" and s["kind"] == "cyl" for s in before))
        self.assertFalse(any(s["gender"] == "M" and s["kind"] == "cyl" for s in d["shapes"]))

    def test_the_label_follows_from_not_the_note(self):
        rows = [dict(self.ROW, **{"from": f}) for f in ("hand", "scan", "sets")]
        for k, r in enumerate(rows):
            r["pos"] = [k * 20, -40, 0]
            r["secs"] = [["R", 6, 4 + k]]
        self._write("3001.patch.json", {"_note": "names tools/conn_gap_scan.py and the word sets in free "
                                                 "text: this text must not decide any label",
                                        "add": rows})
        shapes = conn_release.part_release_data("3001")[0]["shapes"]
        by_len = {s["secs"][0][2]: s["source"] for s in shapes if s.get("secs") and s["secs"][0][0] == "R"
                  and s["secs"][0][1] == 6.0 and s["gender"] == "M" and s["source"] != "shadow"}
        self.assertEqual(by_len, {4.0: "patch:hand", 5.0: "patch:scan", 6.0: "sets"})


if __name__ == "__main__":
    unittest.main()
