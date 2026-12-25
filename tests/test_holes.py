"""Holes in room outlines: exact placement tests, the field checks, the area net of holes and the export."""

import re
import sys
import time
import unittest
from fractions import Fraction
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from test_schema import KINDS, HouseCase  # noqa: E402

import xml.etree.ElementTree as ET  # noqa: E402

from tools.house import export, geometry, plan  # noqa: E402

SVG = "{http://www.w3.org/2000/svg}"
OFFICE = "    outline: [[-3 m, 0 m], [0 m, 0 m], [0 m, 3 m], [-3 m, 3 m]]\n"
AROUND_CHAIR = "[[-1.8 m, 0.9 m], [-1.2 m, 0.9 m], [-1.2 m, 1.5 m], [-1.8 m, 1.5 m]]"

OUTLINE = "    outline: [[0 m, 0 m], [4 m, 0 m], [4 m, 3 m], [0 m, 3 m]]\n"
HOLE = "[[1 m, 1 m], [2 m, 1 m], [2 m, 2 m], [1 m, 2 m]]"


def pts(*xy):
    return [(Fraction(x), Fraction(y)) for x, y in xy]


def square(x, y, side):
    return pts((x, y), (x + side, y), (x + side, y + side), (x, y + side))


BIG = pts((0, 0), (10, 0), (10, 10), (0, 10))


class Placement(unittest.TestCase):
    def test_locate_is_exact_on_edges_and_corners(self):
        self.assertEqual(geometry.locate(pts((5, 5))[0], BIG), "in")
        self.assertEqual(geometry.locate(pts((10, 5))[0], BIG), "on")
        self.assertEqual(geometry.locate(pts((0, 0))[0], BIG), "on")
        self.assertEqual(geometry.locate(pts((11, 5))[0], BIG), "out")
        self.assertEqual(geometry.locate((Fraction(1, 3), Fraction(10)), BIG), "on")

    def test_locate_in_a_concave_polygon(self):
        ell = pts((0, 0), (4, 0), (4, 2), (2, 2), (2, 4), (0, 4))
        self.assertEqual(geometry.locate(pts((3, 3))[0], ell), "out")
        self.assertEqual(geometry.locate(pts((1, 3))[0], ell), "in")

    def test_a_hole_strictly_inside_passes(self):
        self.assertEqual(geometry.holes_problems(BIG, [square(2, 2, 2), square(6, 6, 2)]), [])

    def test_a_hole_outside_touching_or_crossing_the_outline(self):
        self.assertEqual(geometry.holes_problems(BIG, [square(20, 20, 2)]), [(0, "is not inside the outline")])
        self.assertEqual(geometry.holes_problems(BIG, [square(0, 2, 2)]), [(0, "touches or crosses the outline")])
        self.assertEqual(geometry.holes_problems(BIG, [square(9, 9, 3)]), [(0, "touches or crosses the outline")])

    def test_a_hole_in_the_notch_of_a_concave_outline_is_outside(self):
        ell = pts((0, 0), (4, 0), (4, 2), (2, 2), (2, 4), (0, 4))
        self.assertEqual(geometry.holes_problems(ell, [square(Fraction(5, 2), 3, Fraction(1, 2))]),
                         [(0, "is not inside the outline")])

    def test_holes_may_not_meet_overlap_or_nest(self):
        self.assertEqual(geometry.holes_problems(BIG, [square(2, 2, 2), square(4, 2, 2)]), [(1, "touches or crosses holes[0]")])
        self.assertEqual(geometry.holes_problems(BIG, [square(2, 2, 3), square(4, 4, 3)]), [(1, "touches or crosses holes[0]")])
        self.assertEqual(geometry.holes_problems(BIG, [square(2, 2, 6), square(4, 4, 2)]), [(1, "lies inside holes[0]")])
        self.assertEqual(geometry.holes_problems(BIG, [square(4, 4, 2), square(2, 2, 6)]), [(1, "encloses holes[0]")])

    def test_net_area_is_exact(self):
        self.assertEqual(geometry.net_area(BIG, [square(2, 2, 2), square(6, 6, 1)]), 95)

    def test_the_most_holes_are_checked_quickly(self):
        outline = pts((0, 0), (1000, 0), (1000, 1000), (0, 1000))
        holes = [square(10 + 20 * i, 10, 5) for i in range(geometry.MAX_HOLES)]
        start = time.monotonic()
        self.assertEqual(geometry.holes_problems(outline, holes), [])
        self.assertLess(time.monotonic() - start, 10)


class HoleFields(HouseCase):
    def with_hole(self, hole=HOLE, area=True):
        self.edit("structure.yml", OUTLINE, OUTLINE + f"    holes: [{hole}]\n")
        if not area:
            self.edit("structure.yml", "    area: 12 m2\n", "")

    def test_a_hole_inside_the_outline_is_fine(self):
        self.with_hole(area=False)
        self.assertEqual(self.problems(), [])

    def test_hole_outside_or_touching_the_outline_refused(self):
        self.with_hole("[[5 m, 1 m], [6 m, 1 m], [6 m, 2 m]]", area=False)
        self.has("rm-kitchen.holes[0]", "is not inside the outline")
        self.edit("structure.yml", "[[5 m, 1 m], [6 m, 1 m], [6 m, 2 m]]", "[[0 m, 1 m], [1 m, 1 m], [1 m, 2 m]]")
        self.has("rm-kitchen.holes[0]", "touches or crosses the outline")

    def test_second_hole_may_not_meet_or_sit_in_the_first(self):
        self.with_hole(f"{HOLE}, [[1.5 m, 1.5 m], [2.5 m, 1.5 m], [2.5 m, 2.5 m]]", area=False)
        self.has("rm-kitchen.holes[1]", "touches or crosses holes[0]")
        self.edit("structure.yml", "[[1.5 m, 1.5 m], [2.5 m, 1.5 m], [2.5 m, 2.5 m]]",
                  "[[1.2 m, 1.2 m], [1.8 m, 1.2 m], [1.8 m, 1.8 m]]")
        self.has("rm-kitchen.holes[1]", "lies inside holes[0]")

    def test_a_hole_must_itself_be_a_simple_polygon(self):
        self.with_hole("[[1 m, 1 m], [2 m, 2 m], [2 m, 1 m], [1 m, 2 m]]", area=False)
        self.has("rm-kitchen.holes[0]", "crosses")

    def test_a_malformed_hole_is_reported_once_by_the_field_check(self):
        self.with_hole("[[1 m, 1 m], [2 m, 1 m]]", area=False)
        self.has("rm-kitchen.holes[0]", "at least 3 points")
        self.assertFalse([p for p in self.problems() if "outside the outline" in p])

    def test_holes_must_be_a_list(self):
        self.edit("structure.yml", OUTLINE, OUTLINE + "    holes: stairwell\n")
        self.has("rm-kitchen.holes", "must be a list")

    def test_holes_need_an_outline(self):
        self.edit("structure.yml", OUTLINE, f"    holes: [{HOLE}]\n")
        self.has("rm-kitchen.holes", "needs an `outline`")

    def test_too_many_holes_refused(self):
        many = ", ".join(f"[[{20 + 3 * i} m, 1 m], [{21 + 3 * i} m, 1 m], [{21 + 3 * i} m, 2 m]]" for i in range(geometry.MAX_HOLES + 1))
        self.edit("structure.yml", OUTLINE, "    outline: [[0 m, 0 m], [200 m, 0 m], [200 m, 3 m], [0 m, 3 m]]\n" + f"    holes: [{many}]\n")
        self.edit("structure.yml", "    area: 12 m2\n", "")
        self.has("rm-kitchen.holes", "at most 32 holes")

    def test_stated_area_is_net_of_holes(self):
        self.with_hole()  # the fixture states 12 m2; the room now encloses 11
        self.has("rm-kitchen.area", "outline less its holes encloses 11 m2")
        self.edit("structure.yml", "area: 12 m2", "area: 11 m2")
        self.assertEqual(self.problems(), [])

    def test_a_bad_hole_does_not_also_raise_an_area_complaint(self):
        self.with_hole("[[5 m, 1 m], [6 m, 1 m], [6 m, 2 m]]")
        self.assertFalse([p for p in self.problems() if "rm-kitchen.area" in p])

    def test_export_derives_the_net_area(self):
        self.with_hole(area=False)
        self.assertEqual(export.build(self.house, KINDS)["derived"]["rm-kitchen"]["area"]["si"], 11.0)
        room = next(r for r in export.build(self.house, KINDS)["elements"]["rooms"] if r["id"] == "rm-kitchen")
        self.assertEqual(room["holes"], [[["1 m", "1 m"], ["2 m", "1 m"], ["2 m", "2 m"], ["1 m", "2 m"]]])  # as written, like outline

    def test_export_derives_no_area_from_a_bad_hole(self):
        self.with_hole("[[5 m, 1 m], [6 m, 1 m], [6 m, 2 m]]", area=False)
        self.assertNotIn("rm-kitchen", export.build(self.house, KINDS)["derived"])  # `check` and the command refuse the spec

    def test_export_survives_holes_that_are_not_a_list(self):
        self.with_hole("[[1 m, 1 m], [2 m, 1 m], [2 m, 2 m]]", area=False)
        self.edit("structure.yml", "holes: [[[1 m, 1 m], [2 m, 1 m], [2 m, 2 m]]]", "holes: 5")
        self.assertNotIn("rm-kitchen", export.build(self.house, KINDS)["derived"])

    def test_too_many_holes_are_refused_before_any_pairwise_work(self):
        many = ", ".join(f"[[{i} m, 1 m], [{i} m, 1.5 m], [{i + 0.5} m, 1.5 m]]" for i in range(geometry.MAX_HOLES + 1))
        self.with_hole(many, area=False)
        self.has("rm-kitchen.holes", "at most")

    def test_a_malformed_outline_with_holes_is_not_called_missing(self):
        self.with_hole(area=False)
        self.edit("structure.yml", OUTLINE.strip().split(": ", 1)[1], "[[0 m, 0 m], [1 m, 1 m]]")
        self.assertFalse([p for p in self.problems() if "needs an `outline`" in p])

    def test_holes_touching_at_one_vertex_and_a_hole_around_the_outline(self):
        self.assertEqual(geometry.holes_problems(BIG, [square(2, 2, 2), square(4, 4, 2)]), [(1, "touches or crosses holes[0]")])
        self.assertEqual(geometry.holes_problems(BIG, [square(-1, -1, 12)]), [(0, "is not inside the outline")])


class Drawing(HouseCase):
    def room(self, root, eid):
        return next(e for e in root.iter() if e.get("id") == eid)

    def test_a_room_with_a_hole_is_one_even_odd_path(self):
        self.edit("structure.yml", OFFICE, OFFICE + f"    holes: [{AROUND_CHAIR}]\n")
        root = ET.fromstring(plan.render(self.house, "Example cottage", KINDS))
        office = self.room(root, "rm-office")
        self.assertEqual((office.tag, office.get("class"), office.get("fill-rule")), (f"{SVG}path", "room", "evenodd"))
        self.assertEqual(office.get("d").count("M"), 2)
        self.assertEqual(office.get("d").count("Z"), 2)
        self.assertEqual(self.room(root, "rm-kitchen").tag, f"{SVG}polygon")  # a room without holes is unchanged

    def test_the_plan_is_deterministic_with_holes(self):
        self.edit("structure.yml", OFFICE, OFFICE + f"    holes: [{AROUND_CHAIR}]\n")
        self.assertEqual(plan.render(self.house, "Example cottage", KINDS), plan.render(self.house, "Example cottage", KINDS))

    def test_furniture_centred_in_a_hole_is_refused(self):
        self.edit("structure.yml", OFFICE, OFFICE + f"    holes: [{AROUND_CHAIR}]\n")
        self.has("fur-chair.at is inside hole 1 of rm-office")

    def test_a_centre_on_a_hole_edge_is_on_the_boundary_and_allowed(self):
        self.edit("structure.yml", OFFICE, OFFICE + f"    holes: [{AROUND_CHAIR}]\n")
        self.edit("structure.yml", "[-1.5 m, 1.2 m]", "[-1.2 m, 1.2 m]")
        self.assertEqual(self.problems(), [])
        self.edit("structure.yml", "[-1.2 m, 1.2 m]", "[-1.201 m, 1.2 m]")
        self.has("fur-chair.at is inside hole 1 of rm-office")

    def test_a_malformed_hole_does_not_crash_the_plan(self):
        for bad in ("5", "[[[0 m, 0 m], [1 m, 1 m]]]", "[[[-1 m, 1 m], [-2 m, 2 m], [-1 m, 2 m], [-2 m, 1 m]]]"):
            self.edit("structure.yml", OFFICE, OFFICE + f"    holes: {bad}\n")
            root = ET.fromstring(plan.render(self.house, "Example cottage", KINDS))
            self.assertEqual(self.room(root, "rm-office").tag, f"{SVG}polygon")
            self.edit("structure.yml", OFFICE + f"    holes: {bad}\n", OFFICE)

    def test_the_name_of_a_room_is_not_written_in_its_hole(self):
        self.edit("structure.yml", OFFICE, OFFICE + "    holes: [[[-2.5 m, 0.5 m], [-0.5 m, 0.5 m], [-0.5 m, 2.5 m], [-2.5 m, 2.5 m]]]\n")
        root = ET.fromstring(plan.render(self.house, "Example cottage", KINDS))
        name = next(t for t in root.iter(f"{SVG}text") if t.text == "Office")
        x = float(re.match(r"translate\((\S+) ", name.get("transform"))[1])  # the strip is narrower than the name is long, so it is turned
        self.assertTrue(-3000 < x < -2500 or -500 < x < 0, x)  # in the strip left or right of the hole, not the middle

    def test_several_holes_are_all_in_the_path_and_numbered(self):
        other = "[[-2.8 m, 2.2 m], [-2.4 m, 2.2 m], [-2.4 m, 2.8 m]]"
        self.edit("structure.yml", OFFICE, OFFICE + f"    holes: [{other}, {AROUND_CHAIR}]\n")
        root = ET.fromstring(plan.render(self.house, "Example cottage", KINDS))
        d = self.room(root, "rm-office").get("d")
        self.assertEqual((d.count("M"), d.count("Z")), (3, 3))
        self.has("fur-chair.at is inside hole 2 of rm-office")

    def test_an_empty_list_of_holes_is_a_plain_polygon(self):
        self.edit("structure.yml", OFFICE, OFFICE + "    holes: []\n")
        root = ET.fromstring(plan.render(self.house, "Example cottage", KINDS))
        self.assertEqual(self.room(root, "rm-office").tag, f"{SVG}polygon")

    def test_furniture_beside_a_hole_is_fine(self):
        self.edit("structure.yml", OFFICE, OFFICE + "    holes: [[[-1 m, 2 m], [-0.5 m, 2 m], [-0.5 m, 2.5 m]]]\n")
        self.assertEqual(self.problems(), [])

    def test_a_malformed_hole_is_left_to_the_field_check_not_the_furniture_check(self):
        self.edit("structure.yml", OFFICE, OFFICE + "    holes: [[[-1 m, 2 m], [-0.5 m, 2 m]]]\n")
        self.assertFalse([p for p in self.problems() if "inside hole" in p])  # a malformed hole is ignored here


if __name__ == "__main__":
    unittest.main()
