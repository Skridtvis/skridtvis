# SPDX-License-Identifier: Apache-2.0
"""How the two library folders are read: a reference resolves only where LDraw itself looks for it (a lost
`p/stud.dat` is missing, never its high or low resolution namesake in `p/48/` or `p/8/`), an empty file is missing,
and a shadow library folder is taken only when it holds about as many files as a whole one. Needs no library: every
folder here is made up by the test."""
import os
import shutil
import tempfile
import unittest

from skridtvis import conn, ldraw

_MADE = []


def tearDownModule():
    for d in _MADE:
        shutil.rmtree(d, ignore_errors=True)


def _folder(files):
    root = tempfile.mkdtemp(prefix="skridtvis_input_")
    _MADE.append(root)
    for rel, text in files.items():
        p = os.path.join(root, rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w") as f:
            f.write(text)
    return root


HI = "0 a high resolution stud\n4 16 0 0 0 1 0 0 1 1 0 0 1 0\n"
LO = "0 a low resolution stud\n4 16 0 0 0 1 0 0 1 1 0 0 1 0\n"


class TestReferenceResolution(unittest.TestCase):

    def test_a_lost_primitive_is_not_taken_from_a_resolution_folder(self):
        root = _folder({"p/48/stud.dat": HI, "p/8/stud.dat": LO, "parts/s/stud.dat": LO})
        self.assertIsNone(ldraw.find_in(root, "stud.dat"))
        self.assertIsNone(conn._find_in(root, "stud"))

    def test_a_named_resolution_folder_is_still_read(self):
        root = _folder({"p/48/stud.dat": HI, "p/8/stud.dat": LO, "parts/s/3001s01.dat": LO})
        self.assertEqual(ldraw.find_in(root, "48/stud.dat"), os.path.join(root, "p", "48", "stud.dat"))
        self.assertEqual(ldraw.find_in(root, "8\\stud.dat"), os.path.join(root, "p", "8", "stud.dat"))
        self.assertEqual(ldraw.find_in(root, "s/3001s01.dat"), os.path.join(root, "parts", "s", "3001s01.dat"))

    def test_the_primitive_itself_wins(self):
        root = _folder({"p/stud.dat": LO, "p/48/stud.dat": HI})
        self.assertEqual(ldraw.find_in(root, "stud.dat"), os.path.join(root, "p", "stud.dat"))

    def test_an_empty_file_is_missing(self):
        root = _folder({"p/stud.dat": "", "parts/3001.dat": ""})
        self.assertIsNone(ldraw.find_in(root, "stud.dat"))
        self.assertIsNone(ldraw.find_in(root, "3001.dat"))
        self.assertIsNone(conn._find_in(root, "3001"))

    def test_missing_refs_names_the_lost_primitive(self):
        root = _folder({"parts/9001.dat": "0 a made-up brick\n1 16 0 0 0 1 0 0 0 1 0 0 0 1 stud.dat\n",
                        "p/48/stud.dat": HI, "p/stud2.dat": ""})
        old = ldraw.LIB
        ldraw.LIB = root
        try:
            ldraw._MISSING.clear()
            self.assertIn("stud.dat", ldraw.missing_refs("9001.dat"))
        finally:
            ldraw.LIB = old
            ldraw._MISSING.clear()


def _shadow(n_parts, n_prims):
    snap = "0 !LDCAD SNAP_CYL [gender=M] [secs=R 6 4]\n"
    files = {"p/" + fn: snap for fn in conn.SHADOW_KEY_PRIMITIVES}
    files.update({f"p/x{i}.dat": "0 x\n" for i in range(n_prims - len(conn.SHADOW_KEY_PRIMITIVES))})
    files.update({f"parts/y{i}.dat": snap for i in range(n_parts)})
    return _folder(files)


class TestWholeShadowLibrary(unittest.TestCase):

    def setUp(self):
        conn._SHADOW_WHOLE.clear()

    def tearDown(self):
        conn._SHADOW_WHOLE.clear()

    def test_the_floors_are_the_reference_less_the_tolerance(self):
        self.assertGreaterEqual(conn.SHADOW_MIN_PARTS, conn.SHADOW_REFERENCE_PARTS * (1 - conn.SHADOW_TOLERANCE))
        self.assertGreaterEqual(conn.SHADOW_MIN_PRIMITIVES,
                                conn.SHADOW_REFERENCE_PRIMITIVES * (1 - conn.SHADOW_TOLERANCE))
        self.assertLessEqual(conn.SHADOW_TOLERANCE, 0.25)

    def test_half_a_library_is_refused(self):
        root = _shadow(conn.SHADOW_REFERENCE_PARTS // 2, conn.SHADOW_REFERENCE_PRIMITIVES)
        self.assertRegex(conn._shadow_gap(root) or "", "part files")
        conn._SHADOW_WHOLE.clear()
        root = _shadow(conn.SHADOW_REFERENCE_PARTS, conn.SHADOW_REFERENCE_PRIMITIVES // 2)
        self.assertRegex(conn._shadow_gap(root) or "", "primitives")

    def test_a_library_within_the_tolerance_is_taken(self):
        root = _shadow(conn.SHADOW_MIN_PARTS, conn.SHADOW_MIN_PRIMITIVES)
        self.assertIsNone(conn._shadow_gap(root))

    def test_empty_files_are_not_counted(self):
        root = _shadow(conn.SHADOW_MIN_PARTS - 1, conn.SHADOW_MIN_PRIMITIVES)
        with open(os.path.join(root, "parts", "empty.dat"), "w"):
            pass
        self.assertRegex(conn._shadow_gap(root) or "", "part files")


if __name__ == "__main__":
    unittest.main()
