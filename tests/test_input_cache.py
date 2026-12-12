# SPDX-License-Identifier: Apache-2.0
"""The part-info and lattice caches beside the library are trusted entry by entry: a record is read only when its
seal, made with this user's own secret, proves it. A planted or edited cache file is not read; the record is computed
again. Files are written whole through an unpredictably named temporary file. Needs no library: the library, the
cache files and the user's secret here are made up by the test."""
import json
import os
import shutil
import tempfile
import unittest
from unittest import mock

from skridtvis import ldraw, solid

_MADE = []


def tearDownModule():
    for d in _MADE:
        shutil.rmtree(d, ignore_errors=True)


PART = "0 a made-up block\n0 !LDRAW_ORG Part\n3 16 0 0 0 20 0 0 0 -24 0\n3 16 0 0 10 20 0 10 0 -24 10\n"


class CacheCase(unittest.TestCase):

    def setUp(self):
        root = tempfile.mkdtemp(prefix="skridtvis_cache_")
        _MADE.append(root)
        lib = os.path.join(root, "ldraw")
        os.makedirs(os.path.join(lib, "parts"))
        os.makedirs(os.path.join(lib, "p"))
        with open(os.path.join(lib, "parts", "9001.dat"), "w") as f:
            f.write(PART)
        self.st = [mock.patch.object(ldraw, "LIB", lib),
                   mock.patch.object(ldraw, "CACHE", os.path.join(root, "info.json")),
                   mock.patch.object(ldraw, "_cache", {}),
                   mock.patch.object(ldraw, "LATTICE_CACHE", os.path.join(root, "lat.json")),
                   mock.patch.object(ldraw, "_lat_cache", {}),
                   mock.patch.object(ldraw, "_LOADED", set()),
                   mock.patch.object(ldraw, "_SEALS", {}),
                   mock.patch.object(solid, "_SECRET", []),
                   mock.patch.dict(os.environ, {"XDG_CACHE_HOME": os.path.join(root, "user-cache")})]
        for p in self.st:
            p.start()
        self.true = ldraw.info("9001")

    def tearDown(self):
        for p in reversed(self.st):
            p.stop()

    def fresh(self):
        """Forget what is in memory, as a new process would."""
        ldraw._cache.clear()
        ldraw._LOADED.clear()


class TestPartInfoCache(CacheCase):

    def test_a_sealed_entry_is_read_back(self):
        self.fresh()
        with mock.patch.object(ldraw, "_walk", side_effect=AssertionError("computed again")):
            self.assertEqual(ldraw.info("9001"), self.true)

    def test_a_planted_file_is_not_trusted(self):
        lie = dict(self.true, min=[-999, -999, -999], max=[999, 999, 999])
        for planted in ({"9001.dat": lie},                                   # the old plain format
                        {"9001.dat": {"r": lie, "s": "0" * 64}},             # a made-up seal
                        {"9001.dat": {"r": lie}}):                           # no seal
            with self.subTest(planted=planted):
                with open(ldraw.CACHE, "w") as f:
                    json.dump(planted, f)
                self.fresh()
                self.assertEqual(ldraw.info("9001"), self.true)

    def test_an_edited_record_loses_its_seal(self):
        with open(ldraw.CACHE) as f:
            data = json.load(f)
        data["9001.dat"]["r"]["max"] = [999, 999, 999]
        with open(ldraw.CACHE, "w") as f:
            json.dump(data, f)
        self.fresh()
        self.assertEqual(ldraw.info("9001"), self.true)

    def test_a_seal_from_another_cache_file_does_not_carry(self):
        # a sealed entry copied into a file of another name (another code version) is not read there
        other = os.path.join(os.path.dirname(ldraw.CACHE), "info-other.json")
        shutil.copy(ldraw.CACHE, other)
        self.assertIn("9001.dat", ldraw._read_sealed(ldraw.CACHE))
        self.assertEqual({}, ldraw._read_sealed(other))

    def test_another_users_secret_does_not_prove_it(self):
        with mock.patch.object(solid, "_SECRET", [os.urandom(32)]):
            self.assertEqual({}, ldraw._read_sealed(ldraw.CACHE))

    def test_no_secret_means_no_cache_file(self):
        os.remove(ldraw.CACHE)
        with mock.patch.object(solid, "_SECRET", [None]):
            self.fresh()
            self.assertEqual(ldraw.info("9001"), self.true)
            self.assertFalse(os.path.exists(ldraw.CACHE))

    def test_files_are_written_through_an_unpredictable_temporary_name(self):
        seen = []
        real = tempfile.mkstemp

        def spy(*a, **kw):
            fd, path = real(*a, **kw)
            seen.append(path)
            return fd, path
        with mock.patch.object(tempfile, "mkstemp", spy):
            self.fresh()
            ldraw._cache.pop("9001.dat", None)
            os.remove(ldraw.CACHE)
            ldraw.info("9001")
        self.assertEqual(len(seen), 1)
        self.assertEqual(os.path.dirname(seen[0]), os.path.dirname(ldraw.CACHE))
        self.assertNotIn(str(os.getpid()), os.path.basename(seen[0]))
        self.assertFalse(os.path.exists(seen[0]))
        self.assertTrue(os.path.exists(ldraw.CACHE))


class TestLatticeCache(CacheCase):

    def test_a_planted_lattice_file_is_not_trusted(self):
        rec = {"v": ldraw.LATTICE_RECORD_VERSION, "levels": 99}
        with open(ldraw.LATTICE_CACHE, "w") as f:
            json.dump({"9001.dat": rec}, f)
        self.assertEqual({}, ldraw._load_lattice_cache())
        with open(ldraw.LATTICE_CACHE, "w") as f:
            json.dump({"9001.dat": {"r": rec, "s": "0" * 64}}, f)
        self.assertEqual({}, ldraw._load_lattice_cache())

    def test_a_sealed_lattice_record_is_read(self):
        rec = {"v": ldraw.LATTICE_RECORD_VERSION, "levels": 3}
        ldraw._write_sealed(ldraw.LATTICE_CACHE, {"9001.dat": rec})
        self.assertEqual({"9001.dat": rec}, ldraw._load_lattice_cache())


if __name__ == "__main__":
    unittest.main()
