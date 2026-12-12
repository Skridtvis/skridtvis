# SPDX-License-Identifier: Apache-2.0
"""Start-up guards of the connection layer: a wrong shadow library folder and a learned-rows variable this package
cannot read are refused at start, with a message that names the variable, never read as data. The folder tests need
no library; the command tests run the real program and need both libraries (they skip with a message otherwise)."""
import os
import subprocess
import sys
import shutil
import tempfile
import time
import unittest

from skridtvis import conn

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
CLEAN = os.path.join(HERE, "fixtures", "verdict", "clean-stud.ldr")
# the package's command line
ENTRY = "skridtvis"

_MADE = []


def _mkdtemp(**kw):
    """A temporary folder, removed when this module's tests end."""
    d = tempfile.mkdtemp(**kw)
    _MADE.append(d)
    return d


def tearDownModule():
    for d in _MADE:
        shutil.rmtree(d, ignore_errors=True)


def _folder(files):
    root = _mkdtemp(prefix="skridtvis_guard_")
    for rel, text in files.items():
        p = os.path.join(root, rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w") as f:
            f.write(text)
    return root


def _whole_shadow(drop=None, parts=None):
    """A made-up folder shaped like a whole shadow library: the key primitives with a snap line each, and enough
    filler files to pass the counts (`drop` leaves one file out, `parts` sets the part file count)."""
    snap = "0 !LDCAD SNAP_CYL [gender=M] [secs=R 6 4]\n"
    files = {"p/" + fn: snap for fn in conn.SHADOW_KEY_PRIMITIVES}
    files.update({f"p/x{i}.dat": "0 x\n" for i in range(conn.SHADOW_MIN_PRIMITIVES)})
    n = conn.SHADOW_MIN_PARTS if parts is None else parts
    files.update({f"parts/y{i}.dat": snap for i in range(n)})
    files.pop(drop, None)
    return _folder(files)


class TestShadowFolder(unittest.TestCase):

    def setUp(self):
        self._shadow = conn.SHADOW
        conn._SHADOW_OK.clear()
        conn._SHADOW_WHOLE.clear()

    def tearDown(self):
        conn.SHADOW = self._shadow
        conn._SHADOW_OK.clear()
        conn._SHADOW_WHOLE.clear()

    def test_a_folder_without_snap_lines_is_refused(self):
        conn.SHADOW = _folder({"parts/3001.dat": "0 Brick 2 x 4\n1 16 0 0 0 1 0 0 0 1 0 0 0 1 stud.dat\n"})
        with self.assertRaisesRegex(RuntimeError, "SKRIDTVIS_SHADOW.*not the LDCad shadow library"):
            conn.check_shadow()

    def test_the_ldraw_library_is_refused_as_shadow(self):
        conn.SHADOW = _folder({"LDConfig.ldr": "0 LDraw.org Configuration File\n",
                               "parts/3001.dat": "0 !LDCAD SNAP_CYL [gender=M]\n"})
        with self.assertRaisesRegex(RuntimeError, "SKRIDTVIS_SHADOW.*LDConfig.ldr"):
            conn.check_shadow()

    def test_a_folder_with_snap_lines_is_taken(self):
        conn.SHADOW = _whole_shadow()
        conn.check_shadow()

    def test_a_partial_shadow_library_is_refused(self):
        # one part file with a snap line (the old test of a shadow library) is not a library
        conn.SHADOW = _folder({"parts/3001.dat": "0 !LDCAD SNAP_CYL [gender=M] [secs=R 6 4]\n"})
        with self.assertRaisesRegex(RuntimeError, "SKRIDTVIS_SHADOW.*not a whole LDCad shadow library"):
            conn.check_shadow()
        conn._SHADOW_OK.clear()
        conn._SHADOW_WHOLE.clear()
        conn.SHADOW = _whole_shadow(drop="p/stud.dat")
        with self.assertRaisesRegex(RuntimeError, "stud.dat"):
            conn.check_shadow()
        conn._SHADOW_OK.clear()
        conn._SHADOW_WHOLE.clear()
        conn.SHADOW = _whole_shadow(parts=conn.SHADOW_MIN_PARTS // 2)
        with self.assertRaisesRegex(RuntimeError, "part files"):
            conn.check_shadow()


class TestNamesOutsideTheLibraries(unittest.TestCase):
    """A part name that is absolute or climbs out with `..` is never read from either library folder."""

    def test_the_shadow_lookup_refuses_them(self):
        bait = _folder({"parts/b2.dat": "0 !LDCAD SNAP_CYL [gender=M] [secs=R 6 4]\n"})
        root = _folder({"parts/x.dat": "0 x\n"})
        for name in (os.path.join(bait, "parts", "b2"), "../" + os.path.basename(bait) + "/parts/b2",
                     "parts/../../" + os.path.basename(bait) + "/parts/b2"):
            with self.subTest(name=name):
                self.assertIsNone(conn._find_in(root, name))
        self.assertIsNotNone(conn._find_in(root, "x"))


class TestLearnedRowsVariable(unittest.TestCase):

    def setUp(self):
        self._path, self._sup = conn.LEARNED_PATH, conn._learned_supported

    def tearDown(self):
        conn.LEARNED_PATH, conn._learned_supported = self._path, self._sup

    def test_refused_when_the_package_cannot_read_learned_rows(self):
        conn.LEARNED_PATH = "learned.json"
        conn._learned_supported = lambda: False
        with self.assertRaisesRegex(RuntimeError, "SKRIDTVIS_CONN_LEARNED"):
            conn.check_learned()
        with self.assertRaisesRegex(RuntimeError, "SKRIDTVIS_CONN_LEARNED"):
            conn.check_shadow()

    def test_unset_is_fine(self):
        conn.LEARNED_PATH = None
        conn._learned_supported = lambda: False
        conn.check_learned()


class TestReleaseCheckRefusesWhatItCannotRead(unittest.TestCase):
    """The release checker reads only the release folder: one it cannot read at all (missing, empty, a manifest
    that is not JSON) is refused input, exit 2 and a message naming the folder, never a traceback and never the
    exit 1 of a release that failed its checks. The same through the command line and with the checker run as a
    script."""

    def _cases(self):
        root = _mkdtemp(prefix="skridtvis_guard_check_")
        missing = os.path.join(root, "no-such-release")
        empty = os.path.join(root, "empty")
        os.makedirs(empty)
        garbled = _folder({"manifest.json": "not json\n"})
        return {"missing": missing, "empty": empty, "a manifest that is not JSON": garbled}

    def _check(self, argv):
        env = {k: v for k, v in os.environ.items() if not k.startswith("SKRIDTVIS_")}   # no library is read
        return subprocess.run([sys.executable] + argv, cwd=ROOT, env=env, capture_output=True, text=True, timeout=120)

    def test_refused_input_exits_2_with_a_message(self):
        script = os.path.join(ROOT, "skridtvis", "conn_release_check.py")
        for what, d in self._cases().items():
            for argv in (["-m", ENTRY, "conn", "release", "--check", d], [script, d]):
                with self.subTest(what=what, entry=argv[1]):
                    p = self._check(argv)
                    self.assertEqual(2, p.returncode, p.stdout + p.stderr)
                    self.assertIn("cannot read the release " + d, p.stderr)
                    self.assertNotIn("Traceback", p.stderr)
                    self.assertEqual("", p.stdout)


def _libraries():
    return os.environ.get("SKRIDTVIS_LDRAW") and os.environ.get("SKRIDTVIS_SHADOW")


@unittest.skipUnless(_libraries(), "SKRIDTVIS_LDRAW and SKRIDTVIS_SHADOW are not set: the command tests need both libraries")
class TestCommandsRefuseAtStart(unittest.TestCase):

    def _run(self, args, **env):
        e = dict(os.environ)
        e.update(env)
        t = time.time()
        p = subprocess.run([sys.executable, "-m", ENTRY] + args, cwd=ROOT, env=e, capture_output=True, text=True,
                           timeout=600)
        return p, time.time() - t

    def test_shadow_set_to_the_ldraw_library(self):
        for args in (["verdict", CLEAN], ["card", "3001"], ["conn", "points", "3001"]):
            with self.subTest(args=args[0]):
                p, secs = self._run(args, SKRIDTVIS_SHADOW=os.environ["SKRIDTVIS_LDRAW"])
                self.assertEqual(p.returncode, 2, p.stdout + p.stderr)
                self.assertIn("SKRIDTVIS_SHADOW", p.stderr)
                self.assertNotIn("NOT OK", p.stdout)
                self.assertLess(secs, 10)

    def test_release_with_a_wrong_shadow_stops_within_seconds(self):
        out = _mkdtemp(prefix="skridtvis_guard_rel_")
        p, secs = self._run(["conn", "release", os.path.join(out, "r")], SKRIDTVIS_SHADOW=os.environ["SKRIDTVIS_LDRAW"])
        self.assertEqual(p.returncode, 2, p.stdout + p.stderr)
        self.assertIn("SKRIDTVIS_SHADOW", p.stderr)
        self.assertLess(secs, 10)

    def test_an_unknown_part_is_refused_input(self):
        p, _secs = self._run(["conn", "points", "zz-no-such-part"])
        self.assertEqual(p.returncode, 2, p.stdout + p.stderr)
        self.assertIn("is not in the LDraw library", p.stderr)

    def test_a_part_named_outside_the_libraries_is_not_read(self):
        # a made-up part with snap lines, outside both libraries, named by its absolute path: never read
        bait = _folder({"parts/b2.dat": "0 !LDCAD SNAP_CYL [gender=M] [secs=R 6 4]\n"
                                        "4 16 -10 0 -10 10 0 -10 10 0 10 -10 0 10\n"})
        p, _secs = self._run(["conn", "points", os.path.join(bait, "parts", "b2")])
        self.assertEqual(p.returncode, 2, p.stdout + p.stderr)
        self.assertNotIn("snap(s)", p.stdout)

    def test_an_empty_ldraw_folder_is_refused(self):
        empty = _mkdtemp(prefix="skridtvis_guard_lib_")
        p, secs = self._run(["verdict", CLEAN], SKRIDTVIS_LDRAW=empty)
        self.assertEqual(p.returncode, 2, p.stdout + p.stderr)
        self.assertIn("SKRIDTVIS_LDRAW", p.stderr)
        self.assertLess(secs, 10)

    def test_learned_variable_is_refused_by_every_command(self):
        for args in (["verdict", CLEAN], ["card", "3001"], ["conn", "points", "3001"],
                     ["conn", "release", os.path.join(_mkdtemp(prefix="skridtvis_guard_rel_"), "r")]):
            with self.subTest(args=args[:2]):
                p, secs = self._run(args, SKRIDTVIS_CONN_LEARNED="learned.json")
                self.assertEqual(p.returncode, 2, p.stdout + p.stderr)
                self.assertIn("SKRIDTVIS_CONN_LEARNED", p.stderr)
                self.assertLess(secs, 10)


if __name__ == "__main__":
    unittest.main()
