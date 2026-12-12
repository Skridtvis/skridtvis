# SPDX-License-Identifier: Apache-2.0
"""the on-disk caches of the solid kernel and of the part weights trust only what proves itself.

A cache file sits in a folder anyone who shares the library's parent folder may write to. A file planted there (a
solid with its deep cells cleared hides every overlap, a weight of a ton tips any model), or left there by another
library or engine, must never be read as the part's own: it is built or measured again instead. And a write never
goes through a name someone else could have prepared (a link planted at a predictable temporary name)."""
import json
import os
import shutil
import tempfile
import unittest
import zlib

from skridtvis import ldraw, mass, solid, verdict

HERE = os.path.dirname(os.path.abspath(__file__))
FIX = os.path.join(HERE, "fixtures", "verdict")

NEEDS_LIBRARIES = unittest.skipUnless(os.environ.get("SKRIDTVIS_LDRAW") and os.environ.get("SKRIDTVIS_SHADOW"),
                                      "needs the LDraw and shadow libraries: set SKRIDTVIS_LDRAW and SKRIDTVIS_SHADOW")


def _planted_solid(canon, seal=None):
    """A solid cache file for `canon` as someone else would write it: the part's real header, every deep cell
    cleared (so no overlap with it can be read), and a seal made without this user's secret (or none)."""
    real = solid._build(canon)
    rec = {"v": solid.VERSION, "part": canon, "pitch": real.pitch, "origin": list(real.origin), "n": list(real.n),
           "lo": list(real.lo), "hi": list(real.hi)}
    if seal is not None:
        rec["seal"] = seal
    body = zlib.compress(bytes(len(real.deep)), 1)
    return solid._MAGIC + json.dumps(rec, sort_keys=True).encode("ascii") + b"\n" + body


@NEEDS_LIBRARIES
class TestPlantedCaches(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="skridtvis_bounds_cache_")
        self.saved = (solid.CACHE_DIR, mass.CACHE_DIR, list(solid._SECRET), dict(solid._solids), dict(mass._mem))
        solid.CACHE_DIR = os.path.join(self.dir, "solid")
        mass.CACHE_DIR = os.path.join(self.dir, "mass")
        solid._SECRET[:] = [b"s" * 32]          # this user's secret, for the test: the planter does not have it
        solid._solids.clear()
        mass._mem.clear()

    def tearDown(self):
        solid.CACHE_DIR, mass.CACHE_DIR = self.saved[0], self.saved[1]
        solid._SECRET[:] = self.saved[2]
        solid._solids.clear()
        solid._solids.update(self.saved[3])
        mass._mem.clear()
        mass._mem.update(self.saved[4])
        shutil.rmtree(self.dir, ignore_errors=True)

    def _plant(self, path, data):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as f:
            f.write(data)

    def test_a_planted_solid_does_not_hide_an_overlap(self):
        canon = ldraw.canonical("3001")
        for seal in (None, "0" * 64, solid.seal("someone else's fields")):
            with self.subTest(seal=seal):
                solid._solids.clear()
                self._plant(solid._cache_path(canon), _planted_solid(canon, seal))
                v = verdict.check_file(os.path.join(FIX, "broken-overlap.ldr"))
                self.assertEqual([("OVERLAP", "error")], [(d["code"], d["severity"]) for d in v["issues"]])
                self.assertEqual("not ok", v["status"])
                self.assertTrue(solid.solid(canon).count > 0)

    def test_a_sealed_solid_is_read_back(self):
        canon = ldraw.canonical("3001")
        built = solid.solid(canon)
        path = solid._cache_path(canon)
        self.assertTrue(os.path.exists(path))
        back = solid._read_cache(path, canon)
        self.assertIsNotNone(back)
        self.assertEqual((built.n, built.pitch), (back.n, back.pitch))
        # the same file under another user's secret proves nothing
        solid._SECRET[:] = [b"t" * 32]
        self.assertIsNone(solid._read_cache(path, canon))

    def test_a_sealed_solid_of_another_part_or_other_cells_is_not_read(self):
        canon = ldraw.canonical("3001")
        solid.solid(canon)
        path = solid._cache_path(canon)
        with open(path, "rb") as f:
            data = f.read()
        # the file of 3001 copied under the name of 3003: its seal names 3001
        other = ldraw.canonical("3003")
        self._plant(solid._cache_path(other), data)
        self.assertIsNone(solid._read_cache(solid._cache_path(other), other))
        # the cells changed under a valid header: the seal covers them
        cut =data.index(b"\n", len(solid._MAGIC)) + 1
        self._plant(path, data[:cut] + zlib.compress(bytes(len(zlib.decompress(data[cut:]))), 1))
        self.assertIsNone(solid._read_cache(path, canon))

    def test_a_stale_file_is_not_found(self):
        # the name carries a hash of the library files the part is drawn from: another library's file has another
        # name, and a file renamed to this one is refused by its seal (made over the other files' hash)
        canon = ldraw.canonical("3001")
        name = os.path.basename(solid._cache_path(canon))
        self.assertIn(solid.inputs_digest(canon)[:24], name)
        self.assertNotEqual(solid.inputs_digest(canon), solid.inputs_digest(ldraw.canonical("3003")))

    def test_a_planted_weight_is_not_read(self):
        canon = ldraw.canonical("3001")
        real = mass._measure(canon)
        forged = dict(real, grams=1.0e6)
        for doc in (forged, {"v": mass.VERSION, "part": canon, "rec": forged, "seal": "0" * 64},
                    {"v": mass.VERSION, "part": canon, "rec": forged}):
            with self.subTest(doc=sorted(doc)):
                mass._mem.clear()
                self._plant(mass._path(canon), json.dumps(doc).encode("utf-8"))
                self.assertAlmostEqual(real["grams"], mass.props(canon)["grams"], places=6)

    def test_a_sealed_weight_is_read_back(self):
        canon = ldraw.canonical("3001")
        got = mass.props(canon)
        self.assertEqual(got, mass._read(mass._path(canon), canon))

    def test_no_secret_means_no_cache_file(self):
        solid._SECRET[:] = [None]
        canon = ldraw.canonical("3001")
        self.assertTrue(solid.solid(canon).count > 0)
        mass.props(canon)
        self.assertFalse(os.path.exists(solid._cache_path(canon)))
        self.assertFalse(os.path.exists(mass._path(canon)))


class TestWrites(unittest.TestCase):
    def test_a_write_never_follows_a_link_planted_at_a_temporary_name(self):
        d = tempfile.mkdtemp(prefix="skridtvis-write-")
        self.addCleanup(shutil.rmtree, d, True)
        victim = os.path.join(d, "victim.txt")
        with open(victim, "w") as f:
            f.write("mine")
        target = os.path.join(d, "cache", "part.solid")
        os.makedirs(os.path.dirname(target))
        # every name a writer of the old kind would have used, prepared as a link to the victim
        for name in (f"{target}.{os.getpid()}.tmp", target + ".tmp"):
            os.symlink(victim, name)
        solid.write_whole(target, b"data")
        with open(victim) as f:
            self.assertEqual("mine", f.read())
        with open(target, "rb") as f:
            self.assertEqual(b"data", f.read())
        self.assertEqual(sorted([os.path.basename(target), f"part.solid.{os.getpid()}.tmp", "part.solid.tmp"]),
                         sorted(os.listdir(os.path.dirname(target))))

    def test_the_secret_is_the_users_own(self):
        d = tempfile.mkdtemp(prefix="skridtvis-secret-")
        self.addCleanup(shutil.rmtree, d, True)
        saved_env, saved = os.environ.get("XDG_CACHE_HOME"), list(solid._SECRET)
        os.environ["XDG_CACHE_HOME"] = d
        try:
            solid._SECRET[:] = []
            key = solid.cache_secret()
            self.assertEqual(32, len(key))
            path = os.path.join(d, "skridtvis", "cache-seal.key")
            if hasattr(os, "getuid"):
                self.assertEqual(0, os.stat(path).st_mode & 0o077)
                # a key others may read is no secret: no cache is read or written with it
                os.chmod(path, 0o644)
                solid._SECRET[:] = []
                self.assertIsNone(solid.cache_secret())
        finally:
            solid._SECRET[:] = saved
            if saved_env is None:
                os.environ.pop("XDG_CACHE_HOME", None)
            else:
                os.environ["XDG_CACHE_HOME"] = saved_env


if __name__ == "__main__":
    unittest.main()
