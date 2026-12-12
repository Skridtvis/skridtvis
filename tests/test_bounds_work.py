# SPDX-License-Identifier: Apache-2.0
"""the work a model file can cause the check is bounded before it is done, whatever its placements say.

Each file here is made up and small (one line, or a few hundred lines of one brick), and each would have kept the
check busy for minutes to hours: a brick placed at a scale of 1,000 fills over a billion grid cells, and a few hundred
bricks placed a hair apart on one spot make every pair of them a full overlap reading and every pair of their
connectors a candidate joint. Each is now refused at once with a message (exit 2), or, for a placement whose numbers
are too large to read, the part is skipped and said; a model inside the bounds is read as before."""
import math
import os
import subprocess
import sys
import tempfile
import time
import unittest

from skridtvis import mesh, solid, verdict

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)

NEEDS_LIBRARIES = unittest.skipUnless(os.environ.get("SKRIDTVIS_LDRAW") and os.environ.get("SKRIDTVIS_SHADOW"),
                                      "needs the LDraw and shadow libraries: set SKRIDTVIS_LDRAW and SKRIDTVIS_SHADOW")

QUICK = 30.0        # seconds: a refusal, library reading included, on a slow machine


def _write(lines):
    fd, path = tempfile.mkstemp(suffix=".ldr", prefix="skridtvis-bounds-")
    with os.fdopen(fd, "w") as f:
        f.write("\n".join(lines) + "\n")
    return path


def _brick(x=0.0, y=0.0, z=0.0, m=(1, 0, 0, 0, 1, 0, 0, 0, 1), part="3001.dat"):
    return "1 4 {} {} {} {} {}".format(x, y, z, " ".join(str(v) for v in m), part)


def cli(path):
    p = subprocess.run([sys.executable, "-m", "skridtvis", "verdict", path], capture_output=True, text=True, cwd=ROOT,
                       timeout=600)
    return p.returncode, p.stdout, p.stderr


class TestGrid(unittest.TestCase):
    """The grid of `mesh` counts its cells before it fills one."""

    def test_a_huge_box_is_counted_not_filled(self):
        boxes = {0: ((0.0, 0.0, 0.0), (80000.0, 24000.0, 40000.0))}       # a 2 x 4 brick at a scale of 1,000
        t = time.time()
        self.assertGreater(mesh.cells(boxes), mesh.CELL_LIMIT)
        self.assertEqual(math.inf, mesh.crowding(boxes))
        with self.assertRaises(ValueError):
            mesh.box_pairs(boxes)
        self.assertLess(time.time() - t, 1.0)

    def test_a_box_that_is_not_finite_is_never_filled(self):
        for bad in (math.inf, -math.inf, math.nan):
            boxes = {0: ((0.0, 0.0, 0.0), (bad, 1.0, 1.0)), 1: ((0.0, 0.0, 0.0), (1.0, 1.0, 1.0))}
            with self.subTest(bad=bad):
                self.assertEqual(math.inf, mesh.cells(boxes))
                self.assertEqual(math.inf, mesh.crowding(boxes))
                with self.assertRaises(ValueError):
                    mesh.box_pairs(boxes)

    def test_ordinary_boxes_are_paired_as_before(self):
        boxes = {0: ((0.0, 0.0, 0.0), (80.0, 24.0, 40.0)), 1: ((40.0, 0.0, 0.0), (120.0, 24.0, 40.0)),
                 2: ((200.0, 0.0, 0.0), (280.0, 24.0, 40.0))}
        self.assertEqual([(0, 1)], mesh.box_pairs(boxes))
        self.assertEqual(18, mesh.cells(boxes))      # 3 x 1 x 2 cells each: a box that ends on a cell line reaches it


class TestKernelWindow(unittest.TestCase):
    """The overlap kernel reads only the blocks of samples its part has, whatever the window maps to."""

    def test_a_block_index_is_clamped_to_the_grid(self):
        self.assertEqual(-1, solid._block(-1e300, 0.0, 8.0, 10))
        self.assertEqual(-1, solid._block(math.nan, 0.0, 8.0, 10))
        self.assertEqual(11, solid._block(1e300, 0.0, 8.0, 10))
        self.assertEqual(11, solid._block(math.inf, 0.0, 8.0, 10))
        self.assertEqual(2, solid._block(17.0, 0.0, 8.0, 10))


@NEEDS_LIBRARIES
class TestHostileFiles(unittest.TestCase):
    def _refused(self, lines, words):
        path = _write(lines)
        self.addCleanup(os.remove, path)
        t = time.time()
        with self.assertRaises(ValueError) as cm:
            verdict.check_file(path)
        self.assertLess(time.time() - t, QUICK)
        self.assertIn(words, str(cm.exception))
        self.assertTrue(str(cm.exception).startswith("not read:"), str(cm.exception))
        return path

    def test_one_line_at_a_huge_scale_is_refused_at_once(self):
        for scale in (1000, 10000, 1e9):
            with self.subTest(scale=scale):
                self._refused([_brick(m=(scale, 0, 0, 0, scale, 0, 0, 0, scale))], "too large to weigh")

    def test_two_lines_at_a_huge_scale_are_refused_at_once(self):
        m = (1000, 0, 0, 0, 1000, 0, 0, 0, 1000)
        self._refused([_brick(m=m), _brick(x=5, m=m)], "too large to weigh")

    def test_a_placement_too_large_to_read_is_skipped_and_said(self):
        path = _write([_brick(m=(1e308, 0, 0, 0, 1e308, 0, 0, 0, 1e308)), _brick(y=-24)])
        self.addCleanup(os.remove, path)
        t = time.time()
        v = verdict.check_file(path)
        self.assertLess(time.time() - t, QUICK)
        self.assertEqual("incomplete", v["status"])
        self.assertEqual("NOT_READ", v["issues"][0]["code"])
        self.assertIn("too large to read", v["issues"][0]["text"])

    def test_bricks_a_hair_apart_on_one_spot_are_refused_at_once(self):
        # every pair a full overlap reading the memo of equal pairs cannot spare (the offsets are not whole LDU)
        lines = [_brick(x=round(k * 0.013, 3), z=round(k * 0.007, 3)) for k in range(400)]
        path = _write(lines)
        self.addCleanup(os.remove, path)
        m, flat, _src = verdict.read_model(path)
        boxes = verdict._boxes(flat, range(len(flat)))
        self.assertGreater(verdict._overlap_work(flat, boxes), verdict.OVERLAP_WORK_CAP)
        self._refused(lines, "the overlap check would read")

    def test_bricks_on_one_spot_are_refused_at_once(self):
        # equal pairs are read once by the overlap kernel, but their connectors all meet on the same spot
        lines = [_brick()] * 800
        path = _write(lines)
        self.addCleanup(os.remove, path)
        m, flat, _src = verdict.read_model(path)
        self.assertGreater(verdict._joint_work(flat, list(range(len(flat)))), verdict.JOINT_WORK_CAP)
        self._refused(lines, "the joint reading would weigh")

    def test_the_command_says_why_and_exits_2(self):
        path = _write([_brick(m=(1000, 0, 0, 0, 1000, 0, 0, 0, 1000))])
        self.addCleanup(os.remove, path)
        t = time.time()
        rc, out, err = cli(path)
        self.assertLess(time.time() - t, QUICK)
        self.assertEqual(2, rc, out + err)
        self.assertEqual("", out)
        self.assertIn("not read: the parts are too large to weigh", err)
        self.assertNotIn("Traceback", err)

    def test_a_model_within_the_bounds_is_read(self):
        # a wall of bricks in a running bond, 20 long and 10 high: about 200 parts, read whole
        lines = [_brick(x=k * 80 + (40 if row % 2 else 0), y=-24 * row) for row in range(10) for k in range(20)]
        path = _write(lines)
        self.addCleanup(os.remove, path)
        v = verdict.check_file(path)
        self.assertEqual(200, v["checked"])
        self.assertEqual(0, v["counts"]["error"])


if __name__ == "__main__":
    unittest.main()
