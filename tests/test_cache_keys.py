# SPDX-License-Identifier: Apache-2.0
"""every on-disk cache is filed under a hash of the code and tables that produce it, so two engine versions
pointed at one LDraw library (a symlinked `ldraw` folder too) never read each other's caches.

Each test copies the engine to a temp folder, changes one producing input there, and runs both copies in their own
process against the same library (a symlink in another temp folder, so the real caches are not touched)."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

from skridtvis import ldraw

HERE = os.path.dirname(os.path.abspath(__file__))
PKG = os.path.join(HERE, "..", "skridtvis")

# the tests marked with this need both libraries; without them they skip, saying what to set
NEEDS_LIBRARIES = unittest.skipUnless(os.environ.get("SKRIDTVIS_LDRAW") and os.environ.get("SKRIDTVIS_SHADOW"),
                                      "needs the LDraw and shadow libraries: set SKRIDTVIS_LDRAW and SKRIDTVIS_SHADOW")

PROBE = r"""
import json, os
from skridtvis import ldraw, solid, ldr_io
before = {"partinfo": os.path.exists(ldraw.CACHE), "lattice": os.path.exists(ldraw.LATTICE_CACHE),
          "solid": os.path.exists(solid._cache_path("3005"))}
ldraw.info("3001")
ldraw.lattice_info("3001")
solid.solid("3005")
io = ldr_io._unpack_blobs([("x.dat", b"0 x\n")])
print(json.dumps({"partinfo": ldraw.CACHE, "lattice": ldraw.LATTICE_CACHE, "solid": solid._cache_path("3005"),
                  "io": io, "before": before}))
"""

_MADE = []


def _mkdtemp(**kw):
    """A temporary folder, removed when this module's tests end."""
    d = tempfile.mkdtemp(**kw)
    _MADE.append(d)
    return d


def tearDownModule():
    for d in _MADE:
        shutil.rmtree(d, ignore_errors=True)


def _copy(dst):
    shutil.copytree(PKG, os.path.join(dst, "skridtvis"), ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))


def _run(root, tmp):
    env = dict(os.environ, PYTHONPATH=root, SKRIDTVIS_LDRAW=os.path.join(tmp, "lib", "ldraw"),
               SKRIDTVIS_IO_CACHE=os.path.join(tmp, "io"), PYTHONDONTWRITEBYTECODE="1")
    env.pop("SKRIDTVIS_SOLID_CACHE", None)
    out = subprocess.run([sys.executable, "-c", PROBE], env=env, cwd=root, capture_output=True, text=True,
                         timeout=300)
    if out.returncode:
        raise AssertionError(out.stderr[-2000:])
    return json.loads(out.stdout.strip().splitlines()[-1])


@NEEDS_LIBRARIES
class TestCachesKeyedByTheirProducers(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="skridtvis-cachekey-")
        os.makedirs(os.path.join(cls.tmp, "lib"))
        os.symlink(os.path.realpath(ldraw.LIB), os.path.join(cls.tmp, "lib", "ldraw"))
        cls.roots = {}
        for name in ("a", "solid", "ldraw", "table", "ldr_io"):
            root = os.path.join(cls.tmp, name)
            _copy(root)
            cls.roots[name] = root
        with open(os.path.join(cls.roots["solid"], "skridtvis", "solid.py"), "a") as f:
            f.write("\n# a changed solid builder\n")
        with open(os.path.join(cls.roots["ldraw"], "skridtvis", "ldraw.py"), "a") as f:
            f.write("\n# a changed part reader\n")
        with open(os.path.join(cls.roots["table"], "skridtvis", "conn_overrides", "zz-test-table.json"), "w") as f:
            f.write("{}\n")
        with open(os.path.join(cls.roots["ldr_io"], "skridtvis", "ldr_io.py"), "a") as f:
            f.write("\n# a changed unpacker\n")
        cls.first = _run(cls.roots["a"], cls.tmp)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_the_same_engine_finds_its_own_caches(self):
        again = _run(self.roots["a"], self.tmp)
        for k in ("partinfo", "lattice", "solid", "io"):
            self.assertEqual(self.first[k], again[k], k)
        self.assertTrue(all(again["before"].values()), again["before"])     # all three hit

    def test_a_changed_solid_builder_misses_the_solid_cache_only(self):
        r = _run(self.roots["solid"], self.tmp)
        self.assertNotEqual(self.first["solid"], r["solid"])
        self.assertFalse(r["before"]["solid"])                               # missed: never read the other's grid
        self.assertEqual(self.first["partinfo"], r["partinfo"])              # its other caches still hit
        self.assertTrue(r["before"]["partinfo"])

    def test_a_changed_part_reader_misses_every_cache_it_feeds(self):
        r = _run(self.roots["ldraw"], self.tmp)
        for k in ("partinfo", "lattice", "solid"):
            self.assertNotEqual(self.first[k], r[k], k)
            self.assertFalse(r["before"][k], k)

    def test_a_changed_table_misses_every_cache(self):
        r = _run(self.roots["table"], self.tmp)
        for k in ("partinfo", "lattice", "solid", "io"):
            self.assertNotEqual(self.first[k], r[k], k)

    def test_a_changed_unpacker_unpacks_again(self):
        r = _run(self.roots["ldr_io"], self.tmp)
        self.assertNotEqual(self.first["io"], r["io"])
        self.assertEqual(self.first["solid"], r["solid"])

    def test_old_caches_are_left_where_they_are(self):
        _run(self.roots["ldraw"], self.tmp)
        self.assertTrue(os.path.exists(self.first["partinfo"]))
        self.assertTrue(os.path.exists(self.first["solid"]))


class TestTheStampReadsEveryFile(unittest.TestCase):
    """the library stamp changes when one part file changes in place, even with the count of files and the newest
    time unchanged (an older stamp, count and newest time, missed that). No library needed."""

    def test_a_changed_file_of_equal_count_and_time_changes_the_stamp(self):
        root = _mkdtemp(prefix="skridtvis_stamp_")
        os.makedirs(os.path.join(root, "parts"))
        a, b = os.path.join(root, "parts", "a.dat"), os.path.join(root, "parts", "b.dat")
        for path, text, t in ((a, "0 a\n", 1_000_000_000), (b, "0 b\n", 2_000_000_000)):
            with open(path, "w") as f:
                f.write(text)
            os.utime(path, ns=(t, t))
        before = ldraw._folder_stamp(root)
        with open(a, "w") as f:
            f.write("0 a, changed\n")
        os.utime(a, ns=(1_500_000_000, 1_500_000_000))      # still older than b: count and newest time unchanged
        self.assertNotEqual(before, ldraw._folder_stamp(root))
        self.assertEqual("none", ldraw._folder_stamp(os.path.join(root, "absent")))


if __name__ == "__main__":
    unittest.main()
