# SPDX-License-Identifier: Apache-2.0
"""A release of the whole library, built once: the library-wide
figures are read from the manifest of a real build of the whole library,
not from helper functions. One build per run of this module: the per-part
connection cache is warmed in parallel worker processes inside this one
foreground run (the release build itself is the unmodified
`conn_release.build`, single-process, on the merged cache), then the
manifest is read. The helpers stay as a second read that must agree."""
import os
import shutil
import tempfile
import unittest

from skridtvis import conn, conn_release
from tests.test_conn_release import NEEDS_LIBRARIES, skip_unless_pinned_update

# Worker processes that warm the per-part caches before the build: none by default (SKRIDTVIS_TEST_WORKERS sets a number,
# at most one per core). Measured on the whole library: the build alone peaks at about 7.4 GB in one process and
# takes about 11 minutes; two warm workers save about 2 minutes and lift the peak of all processes to about 9.2 GB,
# more than a hosted Linux runner holds (7 GB). Workers start by conn_release's own method (forkserver, else spawn;
# never fork, which would copy the whole parent).
_WORKERS = max(1, min(int(os.environ.get("SKRIDTVIS_TEST_WORKERS") or 1), os.cpu_count() or 1))
# The counts below hold for one LDraw library update (tests.test_conn_release.PINNED_LDRAW_UPDATE). On another
# update the build still runs and the census tests still run; the pinned counts are skipped, with the update named.


@NEEDS_LIBRARIES
class TestLibraryManifest(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        conn._cache.clear()
        if _WORKERS > 1:
            conn_release.warm(_WORKERS)
        cls.tmp = tempfile.mkdtemp(prefix="skridtvis_conn_release_library_")
        cls.manifest = conn_release.build(os.path.join(cls.tmp, "lib"), version="0.1.1-test")

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def _pinned(self):
        skip_unless_pinned_update(self)

    def test_out_of_scope_counts_from_the_manifest(self):
        self._pinned()
        # 960 Duplo index keys and 574 part files on LDraw update 2026-11, as the build's own manifest states them
        # (952 and 569 on 2026-10, 945 and 566 before it).
        oos = self.manifest["known_limitations"]["out_of_scope"]
        self.assertEqual(oos["Duplo"], {"index_keys": 960, "part_files": 574})
        # Scala: the three Scala-line parts 271, 6923 and 6934 (explicit evidence table) leave, one index key and
        # one part file each; 33176 stays.
        self.assertEqual(oos["Scala"], {"index_keys": 72, "part_files": 38})
        # Quatro leaves: 14 index
        # keys (48138, 48138p01, 48138p02, 48201, 48287, 48411, 49465 and the
        # 7 subparts only they use, s__48138s00 to s__48138s05, s__49465s01)
        # and 8 part files (the 7 parts and s__48138s00, the one subpart with
        # a snap); the index total 32956 is 32942 (was 32956 less the 14).
        self.assertEqual(oos["Quatro"], {"index_keys": 14, "part_files": 8})
        # 33603 index keys with LDraw update 2026-11 (33268 with 2026-10, 32939 before it)
        self.assertEqual(self.manifest["counts"]["parts"], 33603)
        # the helper, a second read, agrees
        self.assertEqual(conn_release.out_of_scope_counts(conn_release.ldraw.LIB),
                         {"Duplo": oos["Duplo"], "Scala": oos["Scala"], "Quatro": oos["Quatro"]})

    def test_the_three_scala_line_parts_and_quatro_are_absent_from_the_release(self):  # was the four
        # not in the index, no part file
        index = self.manifest["index"]
        for key in ("271", "6923", "6934", "48138", "48138p01", "48138p02", "48201",
                    "48287", "48411", "49465", "s__48138s00", "s__48138s01", "s__48138s02",
                    "s__48138s03", "s__48138s04", "s__48138s05", "s__49465s01"):
            self.assertNotIn(key, index, key)
            self.assertFalse(os.path.exists(os.path.join(self.tmp, "lib", "parts", key + ".json")), key)
        # the System parts that only name Scala after "with" stay, and so
        # does 33176 (its file names no Scala; it was in the list)
        for key in ("4150pf1", "4150pf2", "33286", "33176"):
            self.assertIn(key, index, key)
        self.assertTrue(os.path.exists(os.path.join(self.tmp, "lib", "parts", "33176.json")))

    def test_occupied_joints_from_the_manifest(self):
        self._pinned()
        # 1,281 snaps in 147 distinct parts (1,289 before LDraw release 2026-10); the census
        # helper's own read is pinned in test_conn_release.
        occ = self.manifest["known_limitations"]["occupied_joints_in_shortcuts"]
        self.assertEqual((occ["snaps"], occ["parts"]), (1281, 147))

    def test_the_whole_cut_passes_the_checker_and_the_reader(self):
        # the release as a user receives it: every file, its sums, its counts and every vector, then the small
        # reader from the files alone
        import subprocess
        import sys
        from skridtvis import conn_ref_reader, conn_release_check
        rel = os.path.join(self.tmp, "lib")
        ok, report = conn_release_check.check(rel)
        self.assertTrue(ok, "\n".join(ln for ln in report.splitlines() if "FAIL" in ln)[:4000])
        p = subprocess.run([sys.executable, conn_ref_reader.__file__, rel], capture_output=True, text=True)
        self.assertEqual(0, p.returncode, (p.stdout + p.stderr)[-4000:])
        self.assertIn(" vectors agree", p.stdout)


if __name__ == "__main__":
    unittest.main()
