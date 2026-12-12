# SPDX-License-Identifier: Apache-2.0
"""How the verdict reads a file, and how it judges pieces against the floor.

Fixtures in tests/fixtures/verdict/read/ (reading) and tests/fixtures/verdict/pieces/ (pieces), all synthetic: two
overlapping 2 x 4 bricks in every layout a file can take, files the verdict must refuse, and stacks of bricks in and
out of the air.
"""
import ntpath
import os
import subprocess
import sys
import time
import unittest

from skridtvis import ldr_io, ldraw, verdict

HERE = os.path.dirname(os.path.abspath(__file__))

# a test that reads parts needs both libraries; without them it is skipped, saying which to set
NEEDS_LIBRARIES = unittest.skipUnless(os.environ.get("SKRIDTVIS_LDRAW") and os.environ.get("SKRIDTVIS_SHADOW"),
                                      "needs the LDraw and shadow libraries: set SKRIDTVIS_LDRAW and SKRIDTVIS_SHADOW")
ROOT = os.path.dirname(HERE)
READ = os.path.join(HERE, "fixtures", "verdict", "read")
PIECES = os.path.join(HERE, "fixtures", "verdict", "pieces")


def cli(path, *extra):
    """(exit code, stdout, stderr) of `python3 -m skridtvis verdict PATH`."""
    p = subprocess.run([sys.executable, "-m", "skridtvis", "verdict", path] + list(extra), capture_output=True, text=True,
                       cwd=ROOT, env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1"))
    return p.returncode, p.stdout, p.stderr


def codes(v):
    return [(d["code"], d["severity"]) for d in v["issues"]]


class TestMainModel(unittest.TestCase):
    """Whatever comes before the first `0 FILE`, and an empty first block, never hide the model."""
    LAYOUTS = ("prefix-blank.mpd", "prefix-comment.mpd", "prefix-title.mpd", "prefix-crlf-blank.mpd",
               "two-blocks-main-empty.mpd")

    @NEEDS_LIBRARIES
    def test_every_layout_reads_as_the_plain_file(self):
        plain = verdict.check_file(os.path.join(READ, "plain.mpd"))
        self.assertEqual([("OVERLAP", "error")], codes(plain))
        self.assertEqual("not ok", plain["status"])
        for f in self.LAYOUTS:
            with self.subTest(fixture=f):
                v = verdict.check_file(os.path.join(READ, f))
                self.assertEqual((2, 2), (v["parts"], v["checked"]))
                self.assertEqual(codes(plain), codes(v))
                self.assertEqual("not ok", v["status"])
                self.assertFalse(v["ok"])

    @NEEDS_LIBRARIES
    def test_every_layout_exits_1_on_the_command_line(self):
        for f in ("plain.mpd",) + self.LAYOUTS:
            with self.subTest(fixture=f):
                rc, out, _ = cli(os.path.join(READ, f), "--json")
                self.assertEqual(1, rc)
                self.assertIn('"OVERLAP"', out)

    def test_the_main_model_is_the_first_block_that_places_something(self):
        m = ldr_io.Model(os.path.join(READ, "two-blocks-main-empty.mpd"))
        self.assertEqual(["empty.ldr", "main.ldr"], m.order)
        self.assertEqual("main.ldr", m.main)
        m = ldr_io.Model(os.path.join(READ, "prefix-title.mpd"))
        self.assertEqual(["main.ldr"], m.order)      # a header with no placement is no block
        self.assertEqual("main.ldr", m.main)


class TestRefused(unittest.TestCase):
    """A file with no readable placement is refused (a message, exit 2), never ok."""

    @NEEDS_LIBRARIES
    def test_no_placement_is_refused(self):
        for f in ("empty.ldr", "plain-text.ldr", "random-bytes.ldr"):
            with self.subTest(fixture=f):
                rc, out, err = cli(os.path.join(READ, f))
                self.assertEqual(2, rc, out)
                self.assertEqual("", out)
                self.assertIn("no part placement could be read", err)
                with self.assertRaises(ValueError):
                    verdict.check_file(os.path.join(READ, f))

    @NEEDS_LIBRARIES
    def test_a_cycle_a_duplicate_a_bad_number_and_a_bomb_are_refused_with_a_message(self):
        cases = {"self-reference.mpd": "places itself", "duplicate-name.mpd": "more than one `0 FILE` block",
                 "bad-number.ldr": "numbers do not read", "non-finite.ldr": "not finite",
                 "bomb.mpd": "placements once submodels are expanded"}
        for f, words in cases.items():
            with self.subTest(fixture=f):
                rc, out, err = cli(os.path.join(READ, f))
                self.assertEqual(2, rc, out + err)
                self.assertIn(words, err)
                self.assertNotIn("Traceback", err)

    def test_the_bomb_is_refused_before_anything_is_expanded(self):
        t = time.time()
        with self.assertRaises(ValueError):
            ldr_io.Model(os.path.join(READ, "bomb.mpd")).flat()
        self.assertLess(time.time() - t, 2.0)
        self.assertEqual(10 ** 8, ldr_io.Model(os.path.join(READ, "bomb.mpd")).placements())


def _write(lines):
    import tempfile
    fd, path = tempfile.mkstemp(suffix=".mpd", prefix="skridtvis_bound_")
    with os.fdopen(fd, "w") as f:
        f.write("\n".join(lines) + "\n")
    return path


def _nested(levels, fan, step=0):
    """A made-up file: `levels` submodels, each placing the next `fan` times (`step` LDU apart), the last one brick:
    fan ** levels placements from a few dozen lines."""
    out = ["0 FILE main.ldr"] + [f"1 4 {k * step} 0 0 1 0 0 0 1 0 0 0 1 l1.ldr" for k in range(fan)]
    for lv in range(1, levels):
        out += [f"0 FILE l{lv}.ldr"] + [f"1 4 0 0 {k * step} 1 0 0 0 1 0 0 0 1 l{lv + 1}.ldr" for k in range(fan)]
    return out + [f"0 FILE l{levels}.ldr", "1 4 0 0 0 1 0 0 0 1 0 0 0 1 3001.dat"]


class TestWorkIsBounded(unittest.TestCase):
    """A small file cannot make the check work for long: its expanded placements are bounded absolutely and by the
    lines it holds, and parts crowded into one space are refused before the pair checks; each refusal is quick and
    says why (exit 2)."""

    def test_a_few_lines_expanding_to_many_parts_are_refused_at_once(self):
        for levels, words in ((9, "more than"), (6, "times the lines written")):
            path = _write(_nested(levels, 5, step=80))
            self.addCleanup(os.remove, path)
            with self.subTest(placements=5 ** levels):
                t = time.time()
                with self.assertRaises(ValueError) as cm:
                    ldr_io.Model(path).flat()
                self.assertIn(words, str(cm.exception))
                self.assertLess(time.time() - t, 5.0)

    def test_a_file_within_the_bounds_is_read(self):
        path = _write(_nested(5, 5, step=80))           # 3,125 placements: under the free allowance
        self.addCleanup(os.remove, path)
        self.assertEqual(5 ** 5, len(ldr_io.Model(path).flat()))

    @NEEDS_LIBRARIES
    def test_bombs_are_refused_by_the_command_within_seconds(self):
        rows = ["0 FILE row.ldr"] + ["1 4 0 0 0 1 0 0 0 1 0 0 0 1 3001.dat"] * 100
        stack = _write(["0 FILE main.ldr"] + ["1 4 0 0 0 1 0 0 0 1 0 0 0 1 row.ldr"] * 100 + rows)
        nested = _write(_nested(9, 5))
        for path, words in ((nested, "placements once submodels are expanded"), (stack, "crowd into the same space")):
            self.addCleanup(os.remove, path)
            with self.subTest(words=words):
                t = time.time()
                rc, out, err = cli(path)
                self.assertEqual(2, rc, out + err)
                self.assertIn(words, err)
                self.assertNotIn("Traceback", err)
                self.assertLess(time.time() - t, 20.0)


class TestEncodings(unittest.TestCase):
    @NEEDS_LIBRARIES
    def test_utf16_and_a_byte_order_mark_are_read(self):
        for f in ("utf16.ldr", "bom-first-line.ldr"):
            with self.subTest(fixture=f):
                v = verdict.check_file(os.path.join(READ, f))
                self.assertEqual((2, 2), (v["parts"], v["checked"]))
                self.assertEqual([("OVERLAP", "error")], codes(v))


class TestNames(unittest.TestCase):
    @NEEDS_LIBRARIES
    def test_part_names_are_case_insensitive(self):
        self.assertEqual("3001", ldraw.canonical("3001.DAT"))
        self.assertEqual(ldraw.canonical("3001.dat"), ldraw.canonical("3001.DAT"))
        self.assertEqual("3001", ldraw.canonical("3001.Dat"))
        v = verdict.check_file(os.path.join(READ, "upper-case-ext.ldr"))
        self.assertEqual((2, 2), (v["parts"], v["checked"]))
        self.assertEqual([("OVERLAP", "error")], codes(v))

    @NEEDS_LIBRARIES
    def test_an_embedded_block_named_like_a_library_part_is_not_the_library_part(self):
        v = verdict.check_file(os.path.join(READ, "embedded-named-like-library.mpd"))
        self.assertEqual(0, v["checked"])
        self.assertEqual({"UNKNOWN_PART"}, {d["code"] for d in v["issues"]})
        self.assertTrue(all("embedded in the model file" in d["text"] for d in v["issues"]))
        self.assertEqual("incomplete", v["status"])
        self.assertEqual(3, cli(os.path.join(READ, "embedded-named-like-library.mpd"))[0])

    @NEEDS_LIBRARIES
    def test_a_singular_placement_is_not_read_and_said(self):
        v = verdict.check_file(os.path.join(READ, "singular-matrix.ldr"))
        self.assertEqual((2, 1), (v["parts"], v["checked"]))
        self.assertEqual([("NOT_READ", "warning")], codes(v))
        self.assertIn("singular", v["issues"][0]["text"])
        self.assertEqual("incomplete", v["status"])


class TestSafeNames(unittest.TestCase):
    """A block name becomes a path inside the cache folder only when it stays there on every platform."""
    REFUSED = ("C:/x/evil.dat", "c:evil.dat", "\\\\server\\x.dat", "..\\x.dat", "/abs.dat", "../x.dat", "a/../b.dat",
               "", "a//b.dat", "./x.dat", "x.dat.", "x\x00.dat", "s\\x.dat")
    ACCEPTED = ("3001.dat", "s/3001s01.dat", "parts/s/x.dat", "48/4-4cyli.dat", "my part.dat", "x..y.dat")

    def test_drive_unc_and_backslash_names_are_refused(self):
        for rel in self.REFUSED:
            with self.subTest(name=rel):
                self.assertFalse(ldr_io._safe_rel(rel))

    def test_every_accepted_name_stays_in_the_cache_folder_on_windows(self):
        cache = r"C:\cache\.partial-x"
        for rel in self.ACCEPTED + self.REFUSED:
            if not ldr_io._safe_rel(rel):
                continue
            with self.subTest(name=rel):
                got = ntpath.normpath(ntpath.join(cache, rel))
                self.assertTrue(got.lower().startswith(cache.lower() + "\\"), got)
        for rel in self.ACCEPTED:
            self.assertTrue(ldr_io._safe_rel(rel), rel)


class TestPieces(unittest.TestCase):
    """Every piece is judged against the model's floor; which piece gets no finding does not depend on line order."""

    @NEEDS_LIBRARIES
    def test_a_body_hanging_over_a_stray_part_has_no_support(self):
        v = verdict.check_file(os.path.join(PIECES, "largest-in-air.ldr"))
        self.assertEqual([("FLOATING", "error")], codes(v))
        self.assertIn("no support was found", v["issues"][0]["text"])
        self.assertEqual(1, cli(os.path.join(PIECES, "largest-in-air.ldr"))[0])

    @NEEDS_LIBRARIES
    def test_two_pieces_off_the_floor_do_not_hold_each_other_up(self):
        # a brick and a tile joined to each other, a second brick resting on the tile, both 200 LDU above the floor,
        # and one brick on the floor far from both: each of the two rests only on the other, so neither is held up
        v = verdict.check_file(os.path.join(PIECES, "airborne-pair.ldr"))
        self.assertEqual([("FLOATING", "error"), ("NOT_HELD", "error")], codes(v))
        for d in v["issues"]:
            self.assertIn("no chain of parts from there reaches the floor", d["text"])
        self.assertEqual(1, cli(os.path.join(PIECES, "airborne-pair.ldr"))[0])

    @NEEDS_LIBRARIES
    def test_a_piece_resting_on_a_held_piece_is_held(self):
        # the same three parts on the floor: the brick resting on the tile rests on a piece that stands
        v = verdict.check_file(os.path.join(HERE, "fixtures", "verdict", "broken-rests.ldr"))
        self.assertEqual([("NOT_HELD", "warning")], codes(v))
        self.assertIn("held up in turn", v["issues"][0]["text"])

    @NEEDS_LIBRARIES
    def test_a_single_part_in_the_air_is_an_error(self):
        v = verdict.check_file(os.path.join(PIECES, "single-in-air.ldr"))
        self.assertEqual([("NOT_HELD", "error")], codes(v))
        self.assertEqual(1, cli(os.path.join(PIECES, "single-in-air.ldr"))[0])

    @NEEDS_LIBRARIES
    def test_line_order_does_not_decide(self):
        a = verdict.check_file(os.path.join(PIECES, "equal-stacks.ldr"))
        b = verdict.check_file(os.path.join(PIECES, "equal-stacks-reversed.ldr"))
        self.assertEqual(codes(a), codes(b))
        self.assertEqual([("FLOATING", "error")], codes(a))
        self.assertEqual(a["status"], b["status"])
        # the piece in the air is the one named, in both orders: the one at x = 100
        for v in (a, b):
            self.assertEqual({100.0}, {p["pos"][0] for p in v["issues"][0]["parts"]})


if __name__ == "__main__":
    unittest.main()
