# SPDX-License-Identifier: Apache-2.0
"""How the blocks of an `.mpd` are read: `0 FILE` with tabs or several spaces is a block, `0 FILENAME` is not,
nothing after `0 NOFILE` (up to the next `0 FILE`) and nothing in a `0 !DATA` block counts, and a stray placement
before the first `0 FILE` never becomes the main model. Needs no library: only the blocks are read."""
import os
import shutil
import tempfile
import unittest

from skridtvis import ldr_io

_MADE = []


def tearDownModule():
    for d in _MADE:
        shutil.rmtree(d, ignore_errors=True)


def _model(text):
    d = tempfile.mkdtemp(prefix="skridtvis_mpd_")
    _MADE.append(d)
    p = os.path.join(d, "m.mpd")
    with open(p, "w") as f:
        f.write(text)
    return ldr_io.Model(p)


BRICK = "1 4 0 0 0 1 0 0 0 1 0 0 0 1 3001.dat"
PLATE = "1 1 0 -24 0 1 0 0 0 1 0 0 0 1 3020.dat"
SLOPE = "1 2 0 -48 0 1 0 0 0 1 0 0 0 1 3039.dat"


class TestBlockCommands(unittest.TestCase):

    def test_a_placement_before_the_first_file_does_not_hide_the_main_model(self):
        m = _model("\n".join([SLOPE, "0 FILE main.ldr", BRICK, PLATE, "0 FILE other.ldr", SLOPE]) + "\n")
        self.assertEqual(m.main, "main.ldr")
        self.assertNotIn("__main__", m.files)
        self.assertEqual(m.files["main.ldr"], [BRICK, PLATE])

    def test_lines_before_the_first_file_that_place_a_block_are_the_main_model(self):
        m = _model("\n".join(["0 written without its own FILE line", BRICK, "1 4 0 -24 0 1 0 0 0 1 0 0 0 1 sub.ldr",
                              "0 FILE sub.ldr", PLATE]) + "\n")
        self.assertEqual(m.main, "__main__")
        self.assertEqual(m.order, ["__main__", "sub.ldr"])
        self.assertEqual(m.files["sub.ldr"], [PLATE])
        self.assertIn(BRICK, m.files["__main__"])

    def test_file_with_a_tab_or_several_spaces_is_a_block(self):
        for head in ("0\tFILE main.ldr", "0  FILE main.ldr", "  0 FILE\tmain.ldr", "0 FILE   main.ldr  "):
            with self.subTest(head=head):
                m = _model("\n".join([head, BRICK, "0 FILE b.ldr", PLATE]) + "\n")
                self.assertEqual(m.order, ["main.ldr", "b.ldr"])
                self.assertEqual(m.main, "main.ldr")
                self.assertEqual(m.files["main.ldr"], [BRICK])

    def test_a_name_keeps_its_inner_spaces(self):
        m = _model("\n".join(["0 FILE my model.ldr", BRICK]) + "\n")
        self.assertEqual(m.order, ["my model.ldr"])

    def test_filename_is_a_comment_not_a_block(self):
        m = _model("\n".join(["0 FILE main.ldr", "0 FILENAME notes", BRICK]) + "\n")
        self.assertEqual(m.order, ["main.ldr"])
        self.assertEqual(m.files["main.ldr"], ["0 FILENAME notes", BRICK])

    def test_nothing_after_nofile_counts(self):
        for nofile in ("0 NOFILE", "0\tNOFILE", "  0  NOFILE  "):
            with self.subTest(nofile=nofile):
                m = _model("\n".join(["0 FILE main.ldr", BRICK, nofile, SLOPE, "0 FILE b.ldr", PLATE, "0 NOFILE",
                                      SLOPE]) + "\n")
                self.assertEqual(m.files["main.ldr"], [BRICK])
                self.assertEqual(m.files["b.ldr"], [PLATE])
                self.assertEqual(m._owners[3], None)

    def test_a_data_block_is_no_block(self):
        m = _model("\n".join(["0 FILE main.ldr", BRICK, "0 !DATA logo.png", "0 !: iVBORw0KGgo=", SLOPE]) + "\n")
        self.assertEqual(m.order, ["main.ldr"])
        self.assertEqual(m.files["main.ldr"], [BRICK])

    def test_a_file_without_blocks_is_still_one_model(self):
        m = _model("\n".join(["0 a plain model", "0 NOFILE", BRICK]) + "\n")
        self.assertEqual(m.main, "__main__")
        self.assertIn(BRICK, m.files["__main__"])

    def test_the_first_block_that_places_is_still_the_main_model(self):
        m = _model("\n".join(["0 FILE empty.ldr", "0 nothing here", "0 FILE main.ldr", BRICK]) + "\n")
        self.assertEqual(m.main, "main.ldr")


if __name__ == "__main__":
    unittest.main()
