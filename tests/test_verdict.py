# SPDX-License-Identifier: Apache-2.0
"""the headless check (skridtvis/verdict.py), against the golden fixtures in tests/fixtures/verdict/.

Each fixture `<name>.ldr` or `<name>.mpd` has its expected verdict beside it, `<name>.json`: the verdict without what
changes from run to run or commit to commit (`verdict.stable`). To write them again after a deliberate change:
SKRIDTVIS_VERDICT_UPDATE=1 python3 -m unittest tests.test_verdict, then read the diff before committing it.
`schema1/<name>.json` holds the same fixtures read with `--schema 1`, the earlier output, kept readable.
"""
import io
import json
import os
import subprocess
import sys
import unittest
from contextlib import redirect_stdout

from skridtvis import verdict

HERE = os.path.dirname(os.path.abspath(__file__))

# a test that reads parts needs both libraries; without them it is skipped, saying which to set
NEEDS_LIBRARIES = unittest.skipUnless(os.environ.get("SKRIDTVIS_LDRAW") and os.environ.get("SKRIDTVIS_SHADOW"),
                                      "needs the LDraw and shadow libraries: set SKRIDTVIS_LDRAW and SKRIDTVIS_SHADOW")
FIX = os.path.join(HERE, "fixtures", "verdict")
UPDATE = os.environ.get("SKRIDTVIS_VERDICT_UPDATE") == "1"
KINDS = ("stud", "bar", "clip", "pin", "axle", "hinge", "ball")
BROKEN = {"overlap": "OVERLAP", "floating": "FLOATING", "not-held": "NOT_HELD", "unproven-joint": "UNPROVEN_JOINT",
          "rests": "NOT_HELD",
          "unknown-part": "UNKNOWN_PART", "tips": "TIPS", "submodel-overlap": "OVERLAP",
          "faint-overlap": "FAINT_OVERLAP"}


def fixtures():
    return sorted(f for f in os.listdir(FIX) if f.endswith((".ldr", ".mpd")))


_memo = {}


def run(name):
    if name not in _memo:
        _memo[name] = verdict.check_file(os.path.join(FIX, name))
    return _memo[name]


class TestGolden(unittest.TestCase):
    @NEEDS_LIBRARIES
    def test_every_fixture_matches_its_golden_verdict(self):
        for f in fixtures():
            with self.subTest(fixture=f):
                got = json.loads(json.dumps(verdict.stable(run(f))))
                gold = os.path.join(FIX, os.path.splitext(f)[0] + ".json")
                if UPDATE:
                    with open(gold, "w") as fh:
                        json.dump(got, fh, indent=1, sort_keys=True)
                        fh.write("\n")
                    # a golden just written proves nothing: say so instead of passing against itself
                    self.skipTest("golden rewritten (SKRIDTVIS_VERDICT_UPDATE=1): read the diff, then run again without it")
                self.assertTrue(os.path.exists(gold), f"no golden verdict for {f}: write it with "
                                                      f"SKRIDTVIS_VERDICT_UPDATE=1 and read it before committing")
                with open(gold) as fh:
                    self.assertEqual(json.load(fh), got)

    @NEEDS_LIBRARIES
    def test_schema_1_still_reads_as_before(self):
        for f in fixtures():
            with self.subTest(fixture=f):
                got = json.loads(json.dumps(verdict.stable(verdict.check_file(os.path.join(FIX, f), schema=1))))
                gold = os.path.join(FIX, "schema1", os.path.splitext(f)[0] + ".json")
                if UPDATE:
                    with open(gold, "w") as fh:
                        json.dump(got, fh, indent=1, sort_keys=True)
                        fh.write("\n")
                    # a golden just written proves nothing: say so instead of passing against itself
                    self.skipTest("golden rewritten (SKRIDTVIS_VERDICT_UPDATE=1): read the diff, then run again without it")
                self.assertTrue(os.path.exists(gold), f"no golden verdict for {f}")
                with open(gold) as fh:
                    self.assertEqual(json.load(fh), got)
                self.assertEqual("skridtvis.verdict/1", got["schema"])
                self.assertNotIn("contacts", got)

    @NEEDS_LIBRARIES
    def test_one_clean_model_per_connector_kind(self):
        for k in KINDS:
            with self.subTest(kind=k):
                v = run(f"clean-{k}.ldr")
                self.assertTrue(v["ok"])
                self.assertEqual([], v["issues"])
                self.assertEqual(1, v["pieces"])
        self.assertIn("finger", run("clean-hinge.ldr")["joints"])
        self.assertIn("gen", run("clean-ball.ldr")["joints"])

    @NEEDS_LIBRARIES
    def test_one_broken_model_per_code(self):
        for name, code in BROKEN.items():
            ext = ".mpd" if name.startswith("submodel") else ".ldr"
            with self.subTest(fixture=name):
                self.assertIn(code, [d["code"] for d in run(f"broken-{name}{ext}")["issues"]])


class TestContacts(unittest.TestCase):
    """Schema 2: a contact between groups is unproven (an UNPROVEN_JOINT), rests (holds the group up, no issue of its
    own) or beside (no finding, holds nothing up)."""

    @NEEDS_LIBRARIES
    def test_a_brick_on_a_tile_rests(self):
        v = run("broken-rests.ldr")
        self.assertEqual({"unproven": 0, "rests": 1, "beside": 0}, v["contacts"])
        self.assertEqual([("NOT_HELD", "warning")], [(d["code"], d["severity"]) for d in v["issues"]])
        self.assertIn("rests on or against 3068b", v["issues"][0]["text"])

    @NEEDS_LIBRARIES
    def test_a_brick_on_stud_tops_half_a_stud_off_is_unproven(self):
        v = run("broken-unproven-joint.ldr")
        self.assertEqual({"unproven": 1, "rests": 0, "beside": 0}, v["contacts"])
        self.assertEqual(["NOT_HELD", "UNPROVEN_JOINT"], [d["code"] for d in v["issues"]])

    @NEEDS_LIBRARIES
    def test_beside_is_no_finding_and_holds_nothing_up(self):
        # the brick on the tile, its contact read as beside: no UNPROVEN_JOINT, and the brick is in the air
        saved = verdict._classify
        try:
            verdict._classify = lambda flat, touch, *_rest: {(a, b): "beside" for a, b, _pt in touch}
            v = verdict.check_file(os.path.join(FIX, "broken-rests.ldr"))
        finally:
            verdict._classify = saved
        self.assertEqual({"unproven": 0, "rests": 0, "beside": 1}, v["contacts"])
        self.assertEqual([("NOT_HELD", "error")], [(d["code"], d["severity"]) for d in v["issues"]])
        self.assertIn("only touches 3068b (line 3) side by side", v["issues"][0]["text"])

    def test_an_unknown_schema_is_refused(self):
        with self.assertRaises(ValueError):
            verdict.check_file(os.path.join(FIX, "clean-stud.ldr"), schema=3)


class TestSchema(unittest.TestCase):
    @NEEDS_LIBRARIES
    def test_the_fields(self):
        v = run("broken-overlap.ldr")
        self.assertEqual("skridtvis.verdict/2", v["schema"])
        for k in ("skridtvis_commit", "conn_release", "parts", "checked", "pieces", "joints", "ok", "counts", "issues",
                  "contacts"):
            self.assertIn(k, v)
        self.assertFalse(v["ok"])
        d = v["issues"][0]
        self.assertEqual(("OVERLAP", "error"), (d["code"], d["severity"]))
        self.assertGreaterEqual(d["volume"], verdict._hit_volume())
        self.assertEqual([2, 3], [p["line"] for p in d["parts"]])
        self.assertEqual({"line": 3, "part": "3001", "colour": "1", "pos": [0.0, -12.0, 0.0]}, d["parts"][1])
        self.assertIn(v["conn_release"]["source"], ("live", "release"))

    @NEEDS_LIBRARIES
    def test_every_code_and_severity_is_known(self):
        for f in fixtures():
            for d in run(f)["issues"]:
                self.assertIn(d["code"], verdict.CODES)
                self.assertIn(d["severity"], verdict.SEVERITY_RANK)
                self.assertTrue(d["text"])

    @NEEDS_LIBRARIES
    def test_a_submodel_part_names_its_chain(self):
        d = run("broken-submodel-overlap.mpd")["issues"]
        self.assertEqual(2, len(d))                       # the tower is placed twice: each placement said once
        self.assertEqual([[4], [5]], sorted(i["parts"][0]["via"] for i in d))
        self.assertEqual({"tower.ldr"}, {p["path"] for i in d for p in i["parts"]})
        self.assertEqual([9, 10], [p["line"] for p in d[0]["parts"]])

    @NEEDS_LIBRARIES
    def test_a_turned_submodel_composes(self):
        v = run("clean-submodels.mpd")
        self.assertTrue(v["ok"], v["issues"])
        self.assertEqual(5, v["parts"])

    @NEEDS_LIBRARIES
    def test_an_unknown_part_is_skipped_and_the_verdict_is_incomplete(self):
        # a skipped part is never "ok": the rest is checked, and the verdict says it is incomplete (exit 3)
        v = run("broken-unknown-part.ldr")
        self.assertEqual((3, 2), (v["parts"], v["checked"]))
        self.assertEqual("incomplete", v["status"])
        self.assertFalse(v["ok"])
        self.assertTrue(any(x.startswith("this run: 1 of 3 parts were not checked") for x in v["limits"]), v["limits"])

    @NEEDS_LIBRARIES
    def test_stable_drops_only_the_volatile_fields(self):
        v = run("clean-stud.ldr")
        self.assertEqual(set(v) - set(verdict.VOLATILE), set(verdict.stable(v)))


class TestRelease(unittest.TestCase):
    """--release reads the joints from a release folder (tests/fixtures/verdict/release, a mini release of the
    fixtures' parts, `verdict_release.mini_release`) by the JSON-only reader, and must say what the live library
    says on every fixture."""
    REL = os.path.join(FIX, "release")

    @NEEDS_LIBRARIES
    def test_the_release_says_what_the_live_library_says(self):
        for f in fixtures():
            with self.subTest(fixture=f):
                got = verdict.check_file(os.path.join(FIX, f), release=self.REL)
                self.assertEqual({"source": "release", "version": "verdict-fixtures", "dir": "release"},
                                 got["conn_release"])
                self.assertEqual(verdict.stable(run(f)), verdict.stable(got))

    @NEEDS_LIBRARIES
    def test_a_part_the_release_lacks_joins_nothing_and_is_said(self):
        f = os.path.join(FIX, "release-only", "lacks-a-part.ldr")
        self.assertTrue(verdict.check_file(f)["ok"])
        v = verdict.check_file(f, release=self.REL)
        self.assertEqual(["UNKNOWN_PART", "NOT_HELD", "UNPROVEN_JOINT"], [d["code"] for d in v["issues"]])
        self.assertIn("not in the connector release", v["issues"][0]["text"])
        self.assertEqual(3, v["issues"][0]["parts"][0]["line"])


class TestHonesty(unittest.TestCase):
    """What the verdict does not establish is never answered ok."""

    @NEEDS_LIBRARIES
    def test_a_model_that_tips_is_not_ok(self):
        v = run("broken-tips.ldr")
        self.assertIn(("TIPS", "error"), [(d["code"], d["severity"]) for d in v["issues"]])
        self.assertFalse(v["ok"])

    @NEEDS_LIBRARIES
    def test_a_model_in_pieces_says_tipping_was_not_read(self):
        v = run("broken-floating.ldr")
        self.assertGreater(v["pieces"], 1)
        self.assertTrue(any("tipping was not read" in n for n in v.get("notes", ())), v.get("notes"))

    @NEEDS_LIBRARIES
    def test_a_model_in_pieces_is_never_a_clean_ok(self):
        # tipping is not read for a model in pieces: that is named in `limits`, so the verdict is not a clean ok
        v = run("broken-rests.ldr")
        self.assertGreater(v["pieces"], 1)
        self.assertTrue(any(x.startswith("this run: tipping was not read") for x in v["limits"]), v["limits"])
        self.assertEqual("incomplete", v["status"])
        self.assertFalse(v["ok"])

    @NEEDS_LIBRARIES
    def test_a_single_part_is_read_for_tipping(self):
        # one 1 x 4 brick turned to stand on one long edge: its centre of mass is off that edge
        v = verdict.check_file(os.path.join(FIX, "pieces", "single-on-edge.ldr"))
        self.assertEqual(1, v["parts"])
        self.assertEqual([("TIPS", "error")], [(d["code"], d["severity"]) for d in v["issues"]])
        self.assertEqual("not ok", v["status"])

    @NEEDS_LIBRARIES
    def test_a_part_that_cannot_be_weighed_is_named_and_not_ok(self):
        from skridtvis import stand
        weigh = stand.weigh

        def no_weight_for_one(part, pos, R, memo=None):
            return None if pos[1] < 0 else weigh(part, pos, R, memo)     # the upper brick
        stand.weigh = no_weight_for_one
        try:
            v = verdict.check_file(os.path.join(FIX, "clean-stud.ldr"))
        finally:
            stand.weigh = weigh
        self.assertEqual(1, v["pieces"])
        said = [x for x in v["limits"] if "could not be weighed" in x]
        self.assertEqual(1, len(said), v["limits"])
        self.assertEqual("incomplete", v["status"])

    @NEEDS_LIBRARIES
    def test_no_floor_contact_found_is_named_and_not_ok(self):
        from skridtvis import stand
        contacts = stand.floor_contacts
        stand.floor_contacts = lambda items, floor_y, tol=0.5: []
        try:
            v = verdict.check_file(os.path.join(FIX, "clean-stud.ldr"))
        finally:
            stand.floor_contacts = contacts
        self.assertTrue(any("no vertex of the parts' meshes was found on the floor" in x for x in v["limits"]),
                        v["limits"])
        self.assertEqual("incomplete", v["status"])

    @NEEDS_LIBRARIES
    def test_every_verdict_carries_its_limits(self):
        v = run("clean-stud.ldr")
        self.assertEqual(list(verdict.LIMITS), v["limits"])
        self.assertTrue(any("not checked:" in ln for ln in verdict.lines(v)))

    @NEEDS_LIBRARIES
    def test_joints_on_unverified_data_are_counted(self):
        self.assertEqual(0, run("clean-stud.ldr")["unverified_joints"])
        for k in ("clip", "hinge", "pin", "axle", "ball"):
            with self.subTest(kind=k):
                self.assertEqual(1, run(f"clean-{k}.ldr")["unverified_joints"])

    @NEEDS_LIBRARIES
    def test_an_embedded_part_is_said_not_checked(self):
        v = verdict.check_file(os.path.join(FIX, "release-only", "embedded-part.mpd"))
        texts = [d["text"] for d in v["issues"] if d["code"] == "UNKNOWN_PART"]
        self.assertEqual(1, len(texts), v["issues"])
        self.assertIn("embedded in the model file", texts[0])

    def test_a_wrong_library_folder_stops_with_exit_2(self):
        import tempfile
        with tempfile.TemporaryDirectory() as empty:
            env = dict(os.environ, SKRIDTVIS_LDRAW=empty)
            p = subprocess.run([sys.executable, "-m", "skridtvis", "verdict", os.path.join(FIX, "clean-stud.ldr")],
                               capture_output=True, text=True, cwd=os.path.dirname(HERE), env=env)
        self.assertEqual(2, p.returncode, p.stdout)
        self.assertIn("SKRIDTVIS_LDRAW", p.stderr)

    @NEEDS_LIBRARIES
    def test_a_model_no_part_of_which_is_known_is_not_ok(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            f = os.path.join(d, "x.ldr")
            with open(f, "w") as fh:
                fh.write("1 4 0 0 0 1 0 0 0 1 0 0 0 1 no-such-part-anywhere.dat\n")
            v = verdict.check_file(f)
        self.assertEqual((1, 0), (v["parts"], v["checked"]))
        self.assertFalse(v["ok"])


class TestStatus(unittest.TestCase):
    """`status` is ok, not ok or incomplete; `ok` is true only for ok."""

    @NEEDS_LIBRARIES
    def test_status_and_ok_agree_on_every_fixture(self):
        for f in fixtures():
            with self.subTest(fixture=f):
                v = run(f)
                self.assertIn(v["status"], verdict.STATUSES)
                self.assertEqual(v["status"] == "ok", v["ok"])
                if v["counts"]["error"]:
                    self.assertEqual("not ok", v["status"])
                elif v["checked"] < v["parts"]:
                    self.assertEqual("incomplete", v["status"])

    @NEEDS_LIBRARIES
    def test_one_known_and_one_unknown_part_is_not_ok(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            f = os.path.join(d, "x.ldr")
            with open(f, "w") as fh:
                fh.write("1 4 0 0 0 1 0 0 0 1 0 0 0 1 3001.dat\n1 1 200 0 0 1 0 0 0 1 0 0 0 1 no-such-part.dat\n")
            v = verdict.check_file(f)
            p = subprocess.run([sys.executable, "-m", "skridtvis", "verdict", f], capture_output=True, text=True,
                               cwd=os.path.dirname(HERE))
        self.assertEqual("incomplete", v["status"])
        self.assertFalse(v["ok"])
        self.assertEqual(3, p.returncode)
        self.assertIn("INCOMPLETE", p.stdout)


class TestCaps(unittest.TestCase):
    """No wall clock decides a result: a cut pass makes the verdict incomplete and never adds an error."""

    def errors(self, v):
        return sorted((d["code"], tuple(p["line"] for p in d["parts"])) for d in v["issues"]
                      if d["severity"] == "error")

    @NEEDS_LIBRARIES
    def test_a_cut_contact_reading_is_incomplete_and_adds_no_error(self):
        f = os.path.join(FIX, "broken-rests.ldr")
        full = verdict.check_file(f, touch_budget=1e9)
        # in pieces, so tipping is not read and the verdict says so: never a clean ok, even with nothing cut
        self.assertEqual("incomplete", full["status"])
        self.assertEqual(0, full["counts"]["error"])
        for kw in ({"touch_budget": 0.0}, {"touch_cap": 0}, {"touch_budget": 0.01}):
            with self.subTest(**kw):
                cut = verdict.check_file(f, **kw)
                self.assertTrue(set(self.errors(cut)) <= set(self.errors(full)), (self.errors(cut), kw))
                if any("contact reading was cut" in n for n in cut.get("notes", ())):
                    self.assertEqual("incomplete", cut["status"])
                    self.assertTrue(any("this run: the contact reading was cut" in x for x in cut["limits"]))
                    self.assertIn("was cut", cut["issues"][0]["text"])
                else:
                    self.assertEqual(verdict.stable(full)["issues"], verdict.stable(cut)["issues"])
        self.assertEqual("incomplete", verdict.check_file(f, touch_cap=0)["status"])
        self.assertEqual("incomplete", verdict.check_file(f, touch_budget=0.0)["status"])

    @NEEDS_LIBRARIES
    def test_a_cut_fine_pass_is_incomplete_and_adds_no_error(self):
        f = os.path.join(FIX, "broken-faint-overlap.ldr")
        full = verdict.check_file(f, fine_budget=1e9)
        for kw in ({"fine_budget": 0.0}, {"fine_cap": 0}, {"fine_budget": 0.01}):
            with self.subTest(**kw):
                cut = verdict.check_file(f, **kw)
                self.assertTrue(set(self.errors(cut)) <= set(self.errors(full)), kw)
                if any("fine pitch" in n and "was cut" in n for n in cut.get("notes", ())):
                    self.assertEqual("incomplete", cut["status"])
        self.assertEqual("incomplete", verdict.check_file(f, fine_cap=0)["status"])

    def test_the_caps_are_counts(self):
        self.assertIsInstance(verdict.FINE_CAP, int)
        self.assertIsInstance(verdict.TOUCH_CAP, int)


class TestFailuresAreSaid(unittest.TestCase):
    """A failure inside a check is a warning with its cause, never silence."""

    @NEEDS_LIBRARIES
    def test_a_raising_overlap_kernel_is_said(self):
        from skridtvis import solid
        saved = solid.overlap

        def boom(*a, **k):
            raise ValueError("a mocked kernel failure")
        try:
            solid.overlap = boom
            v = verdict.check_file(os.path.join(FIX, "broken-overlap.ldr"))
        finally:
            solid.overlap = saved
        got = [d for d in v["issues"] if d["code"] == "NOT_READ"]
        self.assertEqual(1, len(got), v["issues"])
        self.assertIn("a mocked kernel failure", got[0]["text"])
        self.assertIn("the overlap kernel", got[0]["text"])
        self.assertEqual("incomplete", v["status"])

    @NEEDS_LIBRARIES
    def test_a_raising_part_lookup_is_said(self):
        from skridtvis import ldraw
        saved = ldraw.canonical

        def boom(part):
            if part.startswith("3001"):
                raise OSError("a mocked lookup failure")
            return saved(part)
        try:
            ldraw.canonical = boom
            v = verdict.check_file(os.path.join(FIX, "broken-overlap.ldr"))
        finally:
            ldraw.canonical = saved
        self.assertEqual({"NOT_READ"}, {d["code"] for d in v["issues"]})
        self.assertIn("a mocked lookup failure", v["issues"][0]["text"])
        self.assertEqual("incomplete", v["status"])

    @NEEDS_LIBRARIES
    def test_a_raising_contact_reader_is_said(self):
        from skridtvis import conn_contact
        saved = conn_contact.Reader.classify

        def boom(self, *a, **k):
            raise KeyError("a mocked reader failure")
        try:
            conn_contact.Reader.classify = boom
            v = verdict.check_file(os.path.join(FIX, "broken-rests.ldr"))
        finally:
            conn_contact.Reader.classify = saved
        got = [d for d in v["issues"] if d["code"] == "NOT_READ"]
        self.assertEqual(1, len(got), v["issues"])
        self.assertIn("a mocked reader failure", got[0]["text"])

    @NEEDS_LIBRARIES
    def test_a_shape_file_missing_from_the_library_is_said(self):
        # an incomplete library: two primitives 3001 is drawn from are hidden; the bricks are not read (their overlap
        # would go unseen), each is NOT_READ naming the files, and the verdict is incomplete, never a clean ok
        from skridtvis import ldraw
        saved, hidden = ldraw._find, {"box5.dat", "box3u2p.dat"}

        def partial(name):
            return None if name.replace("\\", "/").lower().rsplit("/", 1)[-1] in hidden else saved(name)
        try:
            ldraw._find = partial
            ldraw._MISSING.clear()
            v = verdict.check_file(os.path.join(FIX, "broken-overlap.ldr"))
        finally:
            ldraw._find = saved
            ldraw._MISSING.clear()
        got = [x for x in v["issues"] if x["code"] == "NOT_READ"]
        self.assertEqual(2, len(got), v["issues"])
        for x in got:
            self.assertIn("box3u2p.dat, box5.dat", x["text"])
            self.assertIn("the library may be incomplete", x["text"])
        self.assertEqual("incomplete", v["status"])
        self.assertEqual("not ok", verdict.check_file(os.path.join(FIX, "broken-overlap.ldr"))["status"])

    @NEEDS_LIBRARIES
    def test_a_shape_nested_deeper_than_the_walks_go_is_said(self):
        # the walks stop a file tree MAX_NEST levels deep; a part whose tree is deeper is said, never drawn short
        from skridtvis import ldraw
        saved = ldraw.MAX_NEST
        try:
            ldraw.MAX_NEST = 1          # 3001 -> s/3001s01.dat -> box5.dat ... is deeper than 1
            ldraw._MISSING.clear()
            ldraw._HEIGHT.clear()
            v = verdict.check_file(os.path.join(FIX, "broken-overlap.ldr"))
        finally:
            ldraw.MAX_NEST = saved
            ldraw._MISSING.clear()
            ldraw._HEIGHT.clear()
        got = [x for x in v["issues"] if x["code"] == "NOT_READ"]
        self.assertEqual(2, len(got), v["issues"])
        self.assertIn("nested more than 1 levels deep", got[0]["text"])
        self.assertEqual("incomplete", v["status"])

    @NEEDS_LIBRARIES
    def test_a_short_type_1_line_and_a_headerless_block_with_faces_are_said(self):
        import tempfile
        d = tempfile.mkdtemp(prefix="skridtvis_unread_")
        path = os.path.join(d, "m.mpd")
        with open(path, "w") as f:
            f.write("0 FILE m.ldr\n"
                    "1 4 0 0 0 1 0 0 0 1 0 0 0 1 3001.dat\n"
                    "1 4 0 -24 0 1 0 0 0 1 0 0 0  3001.dat\n"        # 14 fields: a matrix number left out
                    "1 4 0 0 0 1 0 0 0 1 0 0 0 1 block.ldr\n"
                    "0 FILE block.ldr\n"
                    "0 a made-up custom piece with no part header\n"
                    "4 16 -10 0 -10 10 0 -10 10 0 10 -10 0 10\n"
                    "3 16 -10 0 -10 10 0 -10 0 -20 0\n")
        try:
            v = verdict.check_file(path)
        finally:
            import shutil
            shutil.rmtree(d, ignore_errors=True)
        texts = [x["text"] for x in v["issues"] if x["code"] == "NOT_READ"]
        self.assertTrue(any("a type 1 line of 14 fields" in s for s in texts), texts)
        self.assertTrue(any("'block.ldr' has no part header" in s and "2 face line(s)" in s for s in texts), texts)
        self.assertEqual("incomplete", v["status"])
        self.assertEqual(1, v["parts"])            # the short line places no part; the one good line does

    @NEEDS_LIBRARIES
    def test_a_correction_file_that_cannot_be_read_is_said(self):
        # a made-up, broken correction file for 3001 in a folder of its own: the verdict says it, by its name, on
        # every part it touches, and the check is incomplete (exit 3), never an ok read without the part's rows
        import tempfile
        from skridtvis import conn
        saved = conn.OVERRIDES_DIR
        with tempfile.TemporaryDirectory() as d:
            with open(os.path.join(d, "3001.patch.json"), "w", encoding="utf-8") as f:
                f.write('{"add": [ broken')
            try:
                conn.OVERRIDES_DIR = d
                conn._cache.clear()
                v = verdict.check_file(os.path.join(FIX, "clean-stud.ldr"))
                # read twice: a failed read leaves nothing behind that a second reader takes for the part's rows
                for _ in range(2):
                    with self.assertRaises(ValueError) as cm:
                        conn.points("3001")
                    self.assertIn("3001.patch.json", str(cm.exception))
            finally:
                conn.OVERRIDES_DIR = saved
                conn._cache.clear()
        got = [x for x in v["issues"] if x["code"] == "NOT_READ"]
        self.assertEqual(2, len(got), v["issues"])
        for x in got:
            self.assertEqual("warning", x["severity"])
            self.assertIn("3001.patch.json: the correction file cannot be read", x["text"])
        self.assertEqual("incomplete", v["status"])
        self.assertEqual(3, verdict.EXIT[v["status"]])
        self.assertEqual("ok", verdict.check_file(os.path.join(FIX, "clean-stud.ldr"))["status"])


def _box_dat(lo, hi):
    """A made-up LDraw part file: one closed box from `lo` to `hi`, six quads."""
    (x0, y0, z0), (x1, y1, z1) = lo, hi
    c = [(x0, y0, z0), (x1, y0, z0), (x1, y0, z1), (x0, y0, z1), (x0, y1, z0), (x1, y1, z0), (x1, y1, z1), (x0, y1, z1)]
    faces = ((0, 1, 2, 3), (4, 7, 6, 5), (0, 4, 5, 1), (1, 5, 6, 2), (2, 6, 7, 3), (3, 7, 4, 0))
    out = ["0 a made-up box", "0 Name: box.dat", "0 !LDRAW_ORG Part"]
    for f in faces:
        out.append("4 16 " + " ".join(f"{v:g}" for k in f for v in c[k]))
    return "\n".join(out) + "\n"


class _MadeUpParts:
    """Made-up part files the solid reads, in a temporary folder, with a temporary solid cache: nothing is written
    beside the real library."""

    def setUp(self):
        import tempfile
        from skridtvis import ldraw, solid
        self.dir = tempfile.mkdtemp(prefix="skridtvis_madeup_")
        self._find, self._cache, self._cells = ldraw._find, solid.CACHE_DIR, solid.MAX_CELLS
        solid.CACHE_DIR = os.path.join(self.dir, "cache")
        here = self.dir

        def find(name):
            p = os.path.join(here, name.replace("\\", "/").lower().rsplit("/", 1)[-1])
            return p if os.path.exists(p) and name.lower().startswith("madeup") else self._find(name)
        ldraw._find = find

    def tearDown(self):
        import shutil
        from skridtvis import ldraw, solid
        ldraw._find, solid.CACHE_DIR, solid.MAX_CELLS = self._find, self._cache, self._cells
        for k in [k for k in solid._solids if k.startswith("madeup")]:
            del solid._solids[k]
        shutil.rmtree(self.dir, ignore_errors=True)

    def part(self, name, lo, hi):
        with open(os.path.join(self.dir, name + ".dat"), "w") as f:
            f.write(_box_dat(lo, hi))
        return name + ".dat"


@NEEDS_LIBRARIES
class TestOverlapGeometry(_MadeUpParts, unittest.TestCase):
    """The overlap reading on made-up boxes, where the true answer is known by arithmetic."""

    I = (1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0)

    def test_a_scaled_placement_is_read_where_it_is(self):
        # a 20 LDU cube placed stretched three times along x reaches 30 LDU each side of its origin; a 40 LDU cube at
        # the origin reaches 20: at x = 40 the two share x 10..20 (10 x 20 x 20 = 4000 LDU^3 of box); at x = 55 they
        # share nothing. Read with the transpose for an inverse, the stretched cube sat a ninth of the way out.
        from skridtvis import solid
        big = self.part("madeup-c40", (-20, -20, -20), (20, 20, 20))
        small = self.part("madeup-c20", (-10, -10, -10), (10, 10, 10))
        S = (3.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0)
        v = solid.overlap(big, (0.0, 0.0, 0.0), self.I, small, (40.0, 0.0, 0.0), S)
        self.assertGreater(v, 0.4 * 4000)         # less the cells next to each face, left out
        self.assertLess(v, 4000 + 1)
        self.assertEqual(0.0, solid.overlap(big, (0.0, 0.0, 0.0), self.I, small, (55.0, 0.0, 0.0), S))
        # the same both ways round; the unscaled equivalent (a 60 x 20 x 20 box) reads a little more, because the
        # cells left out next to the stretched cube's faces are stretched too (3 LDU deep on its x faces, not 1)
        self.assertEqual(v, solid.overlap(small, (40.0, 0.0, 0.0), S, big, (0.0, 0.0, 0.0), self.I))
        wide = self.part("madeup-w60", (-30, -10, -10), (30, 10, 10))
        self.assertLessEqual(v, solid.overlap(big, (0.0, 0.0, 0.0), self.I, wide, (40.0, 0.0, 0.0), self.I))

    def test_a_large_thin_part_is_gridded_fine_enough_to_read(self):
        # a 1000 x 6 x 1000 slab is about ten million cells at 1 LDU: under the cap, so it is read at 1 LDU, and a
        # cube pushed through it reads the slab's 6 LDU inside it (20 x 6 x 20 = 2400 LDU^3 of box)
        from skridtvis import solid
        slab = self.part("madeup-slab", (-500, 0, -500), (500, 6, 500))
        cube = self.part("madeup-c20", (-10, -10, -10), (10, 10, 10))
        self.assertEqual(1.0, solid.solid(slab).pitch)
        self.assertGreater(solid.overlap(slab, (0.0, 0.0, 0.0), self.I, cube, (100.0, 3.0, 100.0), self.I), 1000)

    def _verdict(self, *lines):
        path = os.path.join(self.dir, "m.ldr")
        with open(path, "w") as f:
            f.write("".join(f"1 4 {x:g} {y:g} {z:g} {' '.join(f'{v:g}' for v in R)} {part}\n"
                            for part, (x, y, z), R in lines))
        return verdict.check_file(path)

    def test_a_brick_through_a_large_thin_plate_does_not_read_ok(self):
        # a made-up 48 x 48 plate 4 LDU thick (the shape of baseplate 4186, which the old cap gridded at 2 LDU and so
        # read as empty), a cube pushed 8 LDU into it and one right through it: never `ok`
        plate = self.part("madeup-base", (-480, 0, -480), (480, 4, 480))
        cube = self.part("madeup-c20", (-10, -10, -10), (10, 10, 10))
        for y in (-2.0, 2.0):           # the cube from y -12 to 8 (through), and from -8 to 12 (through, other side)
            with self.subTest(y=y):
                v = self._verdict((plate, (0, 0, 0), self.I), (cube, (100.0, y, 100.0), self.I))
                self.assertEqual("not ok", v["status"], v["issues"])
                self.assertIn("OVERLAP", [d["code"] for d in v["issues"]])

    def test_a_part_with_no_deep_cell_is_named_in_the_run(self):
        # a sheet 1 LDU thick has no cell deep inside it at any pitch: a cube through it cannot read an overlap, so
        # the run says so and the verdict is never `ok`
        sheet = self.part("madeup-sheet", (-100, 0, -100), (100, 1, 100))
        cube = self.part("madeup-c20", (-10, -10, -10), (10, 10, 10))
        v = self._verdict((sheet, (0, 0, 0), self.I), (cube, (0.0, 0.0, 0.0), self.I))
        said = [s for s in v["limits"] if "no cell deep inside" in s]
        self.assertEqual(1, len(said), v["limits"])
        self.assertIn("madeup-sheet.dat", said[0])
        self.assertNotEqual("ok", v["status"])

    def test_a_scaled_placement_is_named_in_the_run(self):
        big = self.part("madeup-c40", (-20, -20, -20), (20, 20, 20))
        small = self.part("madeup-c20", (-10, -10, -10), (10, 10, 10))
        S = (2.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0)
        v = self._verdict((big, (0, 0, 0), self.I), (small, (300.0, 0.0, 0.0), S))
        said = [s for s in v["limits"] if "scaled or sheared" in s]
        self.assertEqual(1, len(said), v["limits"])
        self.assertNotEqual("ok", v["status"])
        # a rotation written to four decimals is a rotation, not a scaling: nothing said
        R = (0.7071, 0.0, 0.7071, 0.0, 1.0, 0.0, -0.7071, 0.0, 0.7071)
        v = self._verdict((big, (0, 0, 0), self.I), (small, (300.0, 0.0, 0.0), R))
        self.assertFalse([s for s in v["limits"] if "scaled or sheared" in s], v["limits"])

    def test_a_part_read_on_a_coarse_grid_is_named_in_the_run(self):
        # past the cap a part is gridded coarser, where a 6 LDU slab has no deep cell; the run says which part
        from skridtvis import solid
        solid.MAX_CELLS = 1_000_000
        slab = self.part("madeup-slab", (-500, 0, -500), (500, 6, 500))
        cube = self.part("madeup-c20", (-10, -10, -10), (10, 10, 10))
        self.assertGreater(solid.solid(slab).pitch, 1.0)
        self.assertEqual(0.0, solid.overlap(slab, (0.0, 0.0, 0.0), self.I, cube, (100.0, 3.0, 100.0), self.I))
        path = os.path.join(self.dir, "m.ldr")
        with open(path, "w") as f:
            f.write(f"1 4 0 0 0 1 0 0 0 1 0 0 0 1 {slab}\n1 4 100 3 100 1 0 0 0 1 0 0 0 1 {cube}\n")
        v = verdict.check_file(path)
        said = [s for s in v["limits"] if "too large for a 1 LDU grid" in s]
        self.assertEqual(1, len(said), v["limits"])
        self.assertIn("madeup-slab.dat at", said[0])
        self.assertNotEqual("ok", v["status"])


class TestLimits(unittest.TestCase):
    def test_limits_name_the_method_blind_spots(self):
        text = " ".join(verdict.LIMITS)
        for words in ("voxels", "1 to 2 LDU", "stud and plate grid", "holes are cut", "one density",
                      "along the vertical", "whole millimetres"):
            self.assertIn(words, text)

    @NEEDS_LIBRARIES
    def test_the_tipping_margin_is_whole_millimetres(self):
        d = [d for d in run("broken-tips.ldr")["issues"] if d["code"] == "TIPS"][0]
        self.assertEqual(d["margin_mm"], round(d["margin_mm"]))


class TestRelease2(unittest.TestCase):
    @NEEDS_LIBRARIES
    def test_release_without_the_shadow_folder_stops_with_exit_2(self):
        env = {k: v for k, v in os.environ.items() if k != "SKRIDTVIS_SHADOW"}
        p = subprocess.run([sys.executable, "-m", "skridtvis", "verdict", os.path.join(FIX, "clean-stud.ldr"), "--release",
                            os.path.join(FIX, "release")], capture_output=True, text=True, cwd=os.path.dirname(HERE),
                           env=env)
        self.assertEqual(2, p.returncode, p.stdout)
        self.assertIn("SKRIDTVIS_SHADOW", p.stderr)


class TestLibraryFolder(unittest.TestCase):
    def test_a_folder_with_parts_and_p_but_no_ldconfig_is_refused(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            os.makedirs(os.path.join(d, "parts"))
            os.makedirs(os.path.join(d, "p"))
            env = dict(os.environ, SKRIDTVIS_LDRAW=d)
            p = subprocess.run([sys.executable, "-m", "skridtvis", "verdict", os.path.join(FIX, "clean-stud.ldr")],
                               capture_output=True, text=True, cwd=os.path.dirname(HERE), env=env)
        self.assertEqual(2, p.returncode, p.stdout)
        self.assertIn("SKRIDTVIS_LDRAW", p.stderr)
        self.assertIn("LDConfig.ldr", p.stderr)


class TestCommand(unittest.TestCase):
    @NEEDS_LIBRARIES
    def test_json_and_exit_codes(self):
        from skridtvis import __main__ as cli
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = cli.main(["verdict", os.path.join(FIX, "broken-overlap.ldr"), "--json"])
        self.assertEqual(1, rc)
        self.assertEqual("skridtvis.verdict/2", json.loads(buf.getvalue())["schema"])
        buf = io.StringIO()
        with redirect_stdout(buf):
            cli.main(["verdict", os.path.join(FIX, "broken-overlap.ldr"), "--json", "--schema", "1"])
        self.assertEqual("skridtvis.verdict/1", json.loads(buf.getvalue())["schema"])
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = cli.main(["verdict", os.path.join(FIX, "clean-stud.ldr")])
        self.assertEqual(0, rc)
        self.assertIn("clean-stud.ldr: ok", buf.getvalue())

    @NEEDS_LIBRARIES
    def test_exit_codes_by_status(self):
        from skridtvis import __main__ as cli
        for name, rc_want, head in (("clean-stud.ldr", 0, "ok"), ("broken-overlap.ldr", 1, "NOT OK"),
                                    ("broken-unknown-part.ldr", 3, "INCOMPLETE")):
            with self.subTest(fixture=name):
                buf = io.StringIO()
                with redirect_stdout(buf):
                    rc = cli.main(["verdict", os.path.join(FIX, name)])
                self.assertEqual(rc_want, rc)
                self.assertTrue(buf.getvalue().startswith(f"{name}: {head},"), buf.getvalue()[:80])
        self.assertEqual({"ok": 0, "not ok": 1, "incomplete": 3}, verdict.EXIT)

    @NEEDS_LIBRARIES
    def test_the_last_line_names_a_version_when_there_is_no_commit(self):
        v = dict(run("clean-stud.ldr"), skridtvis_commit=None)
        last = verdict.lines(v)[-1]
        self.assertNotIn("None", last)
        self.assertIn(v["skridtvis_version"], last)

    def test_a_missing_file_is_one_line_and_exit_2(self):
        p = subprocess.run([sys.executable, "-m", "skridtvis", "verdict", os.path.join(FIX, "nope.ldr")],
                           capture_output=True, text=True, cwd=os.path.dirname(HERE))
        self.assertEqual(2, p.returncode)
        self.assertIn("no such file", p.stderr)


if __name__ == "__main__":
    unittest.main()
