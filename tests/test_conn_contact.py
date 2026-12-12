# SPDX-License-Identifier: Apache-2.0
"""What a contact between two parts that no connector joins means (skridtvis/conn_contact.py): beside, rests, unproven.

Hand-made pairs, each read at one relative pose (the second part in the first part's frame). Every pose is checked
first to touch without solid overlap and without a joint, so the class is the only thing under test.
"""
import os
import unittest

from skridtvis import conn_contact as cc


def setUpModule():
    """Without both libraries every test here would fail on a missing folder: skip them, saying what to set."""
    missing = [v for v in ("SKRIDTVIS_LDRAW", "SKRIDTVIS_SHADOW") if not os.environ.get(v)]
    if missing:
        raise unittest.SkipTest("needs the LDraw and shadow libraries: set " + " and ".join(missing))


I3 = (1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0)


def _premise(t, a, b, R, p):
    from skridtvis import conn, mesh, solid
    g = conn.graph(None, parts=[mesh.flat_part(0, a, (0.0, 0.0, 0.0), I3), mesh.flat_part(1, b, p, R)], tol=0.5)
    t.assertFalse(g.edges, "the pair is joined: not a contact case")
    t.assertLess(solid.overlap(a, (0.0, 0.0, 0.0), I3, b, p, R), solid.HIT_VOLUME, "the pair overlaps")
    t.assertTrue(cc.sides(a, b, R, p), "the pair does not touch")


class TestClasses(unittest.TestCase):
    def check(self, want, a, b, p, R=I3):
        _premise(self, a, b, R, p)
        got, why = cc.classify_rel(a, b, R, p)
        self.assertEqual(want, got, why)
        return why

    def test_two_plates_side_by_side_are_beside(self):
        why = self.check("beside", "3023.dat", "3023.dat", (0.0, 0.0, 20.0))
        self.assertEqual(["-z"], why["sides"])
        self.check("beside", "3023.dat", "3023.dat", (40.0, 0.0, 0.0))          # end to end

    def test_tiles_side_by_side_are_beside(self):
        self.check("beside", "2412b.dat", "2431.dat", (0.0, 0.0, -20.0))

    def test_technic_bricks_side_by_side_are_beside(self):
        # their pin holes face each other, but two holes hold nothing
        why = self.check("beside", "3700.dat", "3700.dat", (0.0, 0.0, 20.0))
        self.assertEqual(["pinhole"], why["a_face"])

    def test_technic_pins_end_to_end_are_beside(self):
        # a pin's end and the bar hole in the next pin's end: sizes that do not fit
        self.check("beside", "2780.dat", "2780.dat", (-40.0, 0.0, 0.0))

    def test_a_plate_on_a_tile_rests(self):
        why = self.check("rests", "3069b.dat", "3023.dat", (0.0, -8.0, 0.0))
        self.assertEqual([], why["a_face"])
        self.assertIn("antistud", why["b_face"])

    def test_a_brick_on_a_tile_rests(self):
        self.check("rests", "3068b.dat", "3003.dat", (0.0, -24.0, 0.0))

    def test_a_tile_half_a_stud_off_on_the_stud_tops_is_unproven(self):
        # sat down flat half a stud off, the tile's underside cuts into the studs (solid overlap, not a contact);
        # lying on the stud tops it touches, stud and anti-stud faces meet, and nothing joins them
        from skridtvis import solid
        self.assertGreaterEqual(solid.overlap("3023.dat", (0, 0, 0), I3, "3069b.dat", (10.0, -8.0, 0.0), I3),
                                solid.HIT_VOLUME)
        why = self.check("unproven", "3023.dat", "3069b.dat", (10.0, -12.0, 0.0))
        self.assertEqual((["stud"], ["antistud"]), (why["a_face"], why["b_face"]))

    def test_a_helmet_on_its_head_rests_on_the_torso(self):
        # the helmet joins the head by its anti-stud; its brim lies on the shoulders, no connector between the two
        why = self.check("rests", "973.dat", "2446.dat", (0.0, -24.0, 0.0))
        self.assertEqual(["+y"], why["sides"])

    def test_a_part_without_rows_on_a_connector_face_is_unproven(self):
        # the same plate on the same tile, but the tile read as having no connector rows: it might hold
        saved = dict(cc._rows_memo)
        try:
            cc._rows_memo["3069b"] = ([], True)
            why = self.check("unproven", "3069b.dat", "3023.dat", (0.0, -8.0, 0.0))
            self.assertEqual(["a"], why["no_rows"])
        finally:
            cc._rows_memo.clear()
            cc._rows_memo.update(saved)

    def test_the_reader_remembers_a_relative_pose(self):
        r = cc.Reader()
        one = r.classify("3023.dat", (0, 0, 0), I3, "3023.dat", (0, 0, 20), I3)
        two = r.classify("3023.dat", (100, -8, 40), I3, "3023.dat", (100, -8, 60), I3)
        self.assertEqual(one, two)
        self.assertEqual(1, len(r.memo))

    def test_worst(self):
        self.assertEqual("unproven", cc.worst(["beside", "unproven", "rests"]))
        self.assertEqual("rests", cc.worst(["beside", "rests"]))
        self.assertIsNone(cc.worst([]))


if __name__ == "__main__":
    unittest.main()
