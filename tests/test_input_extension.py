# SPDX-License-Identifier: Apache-2.0
"""The model reader's one extension point, `ldr_io.EXTENSION`: a program that uses the package as a library may
set it to read another model format and to correct placements by a table of its own. With none set only LDraw text
is read. The extension here is made up by the test: its format is LDraw text with each line reversed, and its
table moves one part 10 LDU up. Needs no library."""
import os
import shutil
import tempfile
import unittest

from skridtvis import ldr_io, ldraw

_MADE = []


def tearDownModule():
    for d in _MADE:
        shutil.rmtree(d, ignore_errors=True)


def _write(name, text):
    d = tempfile.mkdtemp(prefix="skridtvis_ext_")
    _MADE.append(d)
    p = os.path.join(d, name)
    with open(p, "w") as f:
        f.write(text)
    return p


LINES = ["0 FILE main.ldr", "1 4 0 0 0 1 0 0 0 1 0 0 0 1 3001.dat", "1 1 0 -24 0 1 0 0 0 1 0 0 0 1 3020.dat"]


class Reversed:
    """A made-up format: LDraw text, each line written backwards."""
    extensions = (".rev",)
    calls = []

    @staticmethod
    def read_container(path):
        with open(path) as f:
            text = "\n".join(ln[::-1] for ln in f.read().splitlines()) + "\n"
        return text, [], None

    @staticmethod
    def container_blobs(handle, names):
        return []

    @staticmethod
    def find_marker(main_lines):
        return None

    @staticmethod
    def origins_on(path, marker, origins):
        return path.endswith(".rev") and origins != "off"

    @staticmethod
    def table():
        return {"3020.dat": -10.0}

    @staticmethod
    def place(table, ref, R, pos, colour, path, idx):
        dy = table.get(ref.lower())
        if dy is None:
            return None
        return ldr_io.FlatPart(idx, ref, colour, R, (pos[0], pos[1] + dy, pos[2]), "/".join(path), origin="moved")

    @staticmethod
    def origin_report(model, parts=None):
        rep = ldr_io.OriginReport()
        n = sum(1 for fp in (model.flat() if parts is None else parts) if fp.origin == "moved")
        if n:
            rep["moved"] = {"pieces": n}
        return rep


class TestExtensionPoint(unittest.TestCase):

    def setUp(self):
        self._old, self._lib = ldr_io.EXTENSION, ldraw.LIB
        ldraw.LIB = tempfile.mkdtemp(prefix="skridtvis_ext_lib_")     # an empty library: the parts here are names only
        _MADE.append(ldraw.LIB)

    def tearDown(self):
        ldr_io.EXTENSION, ldraw.LIB = self._old, self._lib

    def test_without_an_extension_only_ldraw_text_is_read(self):
        ldr_io.EXTENSION = None
        self.assertEqual(ldr_io.model_extensions(), (".ldr", ".mpd"))
        p = _write("m.rev", "\n".join(ln[::-1] for ln in LINES) + "\n")
        self.assertEqual(ldr_io.Model(p).flat(), [])

    def test_an_extension_reads_its_format_and_places_by_its_table(self):
        ldr_io.EXTENSION = Reversed
        self.assertEqual(ldr_io.model_extensions(), (".ldr", ".mpd", ".rev"))
        p = _write("m.rev", "\n".join(ln[::-1] for ln in LINES) + "\n")
        m = ldr_io.Model(p)
        flat = m.flat()
        self.assertEqual([fp.part for fp in flat], ["3001.dat", "3020.dat"])
        self.assertEqual(flat[1].pos, (0.0, -34.0, 0.0))
        self.assertEqual(flat[1].origin, "moved")
        self.assertEqual(dict(m.origin_report()), {"moved": {"pieces": 1}})
        off = ldr_io.Model(p, origins="off").flat()
        self.assertEqual(off[1].pos, (0.0, -24.0, 0.0))

    def test_plain_ldraw_text_is_read_as_written_with_an_extension_set(self):
        ldr_io.EXTENSION = Reversed
        flat = ldr_io.Model(_write("m.mpd", "\n".join(LINES) + "\n")).flat()
        self.assertEqual(flat[1].pos, (0.0, -24.0, 0.0))
        self.assertIsNone(flat[1].origin)


if __name__ == "__main__":
    unittest.main()
