# SPDX-License-Identifier: Apache-2.0
"""The default of a snap meta's mirror attribute, when the line does not state it, is LDCad's own for its kind:
`cor` for a cylinder, `none` for a clip, fingers, a generic snap and a sphere. A `none` snap is dropped under a
mirrored reference; a `cor` one is kept. Needs no library: the meta lines here are made up by the test."""
import unittest

from skridtvis import conn

LINES = {
    "cyl": "0 !LDCAD SNAP_CYL [gender=M] [secs=R 6 4]",
    "sph": "0 !LDCAD SNAP_SPH [gender=M] [radius=4]",
    "clip": "0 !LDCAD SNAP_CLP [radius=4] [length=8]",
    "finger": "0 !LDCAD SNAP_FGR [genderOfs=M] [seq=4 8 4] [radius=6]",
    "gen": "0 !LDCAD SNAP_GEN [gender=M] [bounding=box 4 4 4]",
}


def _conn(line):
    kind_token, attrs = conn._parse_meta_line(line)
    out = conn._conn_from_meta(kind_token, attrs, "made-up.dat")
    assert len(out) == 1, out
    return out[0]


class TestMirrorDefault(unittest.TestCase):

    def test_the_default_follows_the_kind(self):
        want = {"cyl": "cor", "sph": "none", "clip": "none", "finger": "none", "gen": "none"}
        for kind, line in LINES.items():
            with self.subTest(kind=kind):
                c = _conn(line)
                self.assertEqual(c.kind, kind)
                self.assertEqual(c.mirror, want[kind])

    def test_a_stated_mirror_wins(self):
        for kind, line in LINES.items():
            for stated in ("cor", "none"):
                with self.subTest(kind=kind, stated=stated):
                    self.assertEqual(_conn(f"{line} [mirror={stated}]").mirror, stated)

    def test_a_default_clip_finger_or_generic_snap_is_dropped_when_mirrored(self):
        for kind in ("clip", "finger", "gen", "sph"):
            with self.subTest(kind=kind):
                self.assertFalse(conn._mirror_permits(_conn(LINES[kind]).mirror, True))
                self.assertTrue(conn._mirror_permits(_conn(LINES[kind]).mirror, False))
        for kind in ("cyl",):
            with self.subTest(kind=kind):
                self.assertTrue(conn._mirror_permits(_conn(LINES[kind]).mirror, True))


if __name__ == "__main__":
    unittest.main()
