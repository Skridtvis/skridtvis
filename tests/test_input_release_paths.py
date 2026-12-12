# SPDX-License-Identifier: Apache-2.0
"""A release folder is untrusted input: both release readers open only files inside it. A manifest or SHA256SUMS
that names an absolute path, a `..` step, a drive, a backslash path or a link out of the folder is refused, and the
file it names is never read. Needs no library: every release here is made up by the test."""
import hashlib
import json
import os
import shutil
import tempfile
import unittest

from skridtvis import conn_ref_reader, conn_release_check

_MADE = []


def tearDownModule():
    for d in _MADE:
        shutil.rmtree(d, ignore_errors=True)


def _tmp():
    d = tempfile.mkdtemp(prefix="skridtvis_release_paths_")
    _MADE.append(d)
    return d


PART = {"ref": "9001.dat", "shapes": [], "snaps": []}


def _release(file_name):
    """(release folder, the name its index gives, bait file outside it): a release whose one index entry names `file_name` (a format
    string; `{bait}` is the bait file's absolute path, `{name}` its base name)."""
    outside = _tmp()
    bait = os.path.join(outside, "bait.json")
    with open(bait, "w") as f:
        json.dump(PART, f)
    root = os.path.join(_tmp(), "release")
    os.makedirs(os.path.join(root, "parts"))
    with open(os.path.join(root, "parts", "9001.json"), "w") as f:
        json.dump(PART, f)
    fn = file_name.format(bait=bait, name=os.path.basename(outside))
    with open(os.path.join(root, "manifest.json"), "w") as f:
        json.dump({"index": {"9001": {"file": fn, "snaps": 0}}}, f)
    return root, fn, bait


BAD = ("{bait}", "../../{name}/bait.json", "parts/../../../{name}/bait.json", "..\\..\\{name}\\bait.json",
       "C:/x/bait.json", "")


class TestManifestPaths(unittest.TestCase):

    def test_a_plain_relative_path_is_read(self):
        root, _, _ = _release("parts/9001.json")
        self.assertEqual(conn_release_check.Release(root).part("9001.dat"), PART)
        self.assertEqual(conn_ref_reader.Release(root).part("9001.dat"), PART)
        ok, bad = conn_release_check.check_orthonormal_ori(root)
        self.assertTrue(ok)

    def test_a_path_out_of_the_folder_is_refused(self):
        for fn in BAD:
            with self.subTest(fn=fn):
                root, fn, _ = _release(fn)
                if fn:
                    with self.assertRaisesRegex(ValueError, "release names a file"):
                        conn_release_check.Release(root).part("9001.dat")
                    with self.assertRaisesRegex(ValueError, "release names a file"):
                        conn_ref_reader.Release(root).part("9001.dat")
                    with self.assertRaisesRegex(ValueError, "release names a file"):
                        conn_release_check.check_orthonormal_ori(root)
                with self.assertRaisesRegex(ValueError, "release names a file"):
                    conn_release_check.release_path(root, fn)
                with self.assertRaisesRegex(ValueError, "release names a file"):
                    conn_ref_reader.safe(root, fn)

    def test_a_link_out_of_the_folder_is_refused(self):
        root, _, bait = _release("parts/link.json")
        os.symlink(bait, os.path.join(root, "parts", "link.json"))
        with self.assertRaisesRegex(ValueError, "outside its folder"):
            conn_release_check.Release(root).part("9001.dat")
        with self.assertRaisesRegex(ValueError, "outside its folder"):
            conn_ref_reader.Release(root).part("9001.dat")

    def test_the_sums_file_cannot_point_out_of_the_folder(self):
        root, _, bait = _release("parts/9001.json")
        with open(os.path.join(root, "SHA256SUMS"), "w") as f:
            f.write("0" * 64 + "  " + bait + "\n")
        with open(os.path.join(root, "manifest.json")) as f:
            man = json.load(f)
        with open(os.path.join(root, "SHA256SUMS"), "rb") as f:
            man["sha256sums"] = hashlib.sha256(f.read()).hexdigest()
        with open(os.path.join(root, "manifest.json"), "w") as f:
            json.dump(man, f)
        with self.assertRaisesRegex(ValueError, "outside its folder"):
            conn_ref_reader.verify(root)

    def test_the_check_fails_with_the_cause_and_never_raises(self):
        root, _, _ = _release("../../x/bait.json")
        ok, report = conn_release_check.check(root)
        self.assertFalse(ok)
        self.assertIn("outside its folder", report)


if __name__ == "__main__":
    unittest.main()
