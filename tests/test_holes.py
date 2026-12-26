"""Holes in room outlines: where they may be, the area less the holes, the export, the plan, and furniture beside and in them."""

import re
import unittest
from fractions import Fraction as F

from support import KINDS, SVG, HouseCase, pts

from tools.house import export, geometry

KITCHEN = "    outline: [[0 m, 0 m], [4 m, 0 m], [4 m, 3 m], [0 m, 3 m]]\n"
HOLE = "[[1 m, 1 m], [2 m, 1 m], [2 m, 2 m], [1 m, 2 m]]"
OUTSIDE = "[[5 m, 1 m], [6 m, 1 m], [6 m, 2 m]]"
OFFICE = "    outline: [[-3 m, 0 m], [0 m, 0 m], [0 m, 3 m], [-3 m, 3 m]]\n"
AROUND_CHAIR = "[[-1.8 m, 0.9 m], [-1.2 m, 0.9 m], [-1.2 m, 1.5 m], [-1.8 m, 1.5 m]]"

BIG = pts((0, 0), (10, 0), (10, 10), (0, 10))
ELL = pts((0, 0), (4, 0), (4, 2), (2, 2), (2, 4), (0, 4))


def square(x, y, side):
    return pts((x, y), (x + side, y), (x + side, y + side), (x, y + side))


class Placement(unittest.TestCase):
    def test_a_point_is_in_on_or_out_of_a_polygon(self):
        for p, ring, where in (((5, 5), BIG, "in"), ((10, 5), BIG, "on"), ((0, 0), BIG, "on"), ((F(1, 3), 10), BIG, "on"), ((11, 5), BIG, "out"),
                               ((3, 3), ELL, "out"), ((1, 3), ELL, "in"), ((-1, 2), ELL, "out"), ((1, 2), ELL, "in")):  # level with corners
            self.assertEqual(geometry.locate(pts(p)[0], ring), where, p)

    def test_a_hole_lies_inside_the_outline_and_apart_from_the_others(self):
        outside, touches = "is not inside the outline", "touches or crosses "
        for outline, holes, found in (
                (BIG, [square(2, 2, 2), square(6, 6, 2)], []), (pts((0, 0), (10, 0), (0, 10)), [square(1, 6, 1)], []),  # near a slope
                (BIG, [square(20, 20, 2)], [(0, outside)]), (BIG, [square(-1, -1, 12)], [(0, outside)]), (ELL, [square(F(5, 2), 3, F(1, 2))], [(0, outside)]),
                (BIG, [square(0, 2, 2)], [(0, touches + "the outline")]), (BIG, [square(9, 9, 3)], [(0, touches + "the outline")]),
                (BIG, [square(2, 2, 2), square(4, 2, 2)], [(1, touches + "holes[0]")]), (BIG, [square(2, 2, 3), square(4, 4, 3)], [(1, touches + "holes[0]")]),
                (BIG, [square(2, 2, 2), square(4, 4, 2)], [(1, touches + "holes[0]")]),  # at one corner
                (BIG, [square(2, 2, 6), square(4, 4, 2)], [(1, "lies inside holes[0]")]), (BIG, [square(4, 4, 2), square(2, 2, 6)], [(1, "encloses holes[0]")])):
            self.assertEqual(geometry.holes_problems(outline, holes), found)

    def test_net_area_is_exact(self):
        self.assertEqual(geometry.net_area(BIG, [square(2, 2, 2), square(6, 6, 1)]), 95)


class Fields(HouseCase):
    def with_holes(self, holes):
        self.edit("structure.yml", KITCHEN, KITCHEN + f"    holes: {holes}\n")
        self.edit("structure.yml", "    area: 12 m2\n", "")

    def test_a_hole_with_a_problem_is_named_once(self):
        self.with_holes("[]")
        for holes, *words in ((f"[{HOLE}]",), (f"[{OUTSIDE}]", "rm-kitchen.holes[0] is not inside the outline"),
                              ("[[[0 m, 1 m], [1 m, 1 m], [1 m, 2 m]]]", "rm-kitchen.holes[0] touches or crosses the outline"),
                              (f"[{HOLE}, [[1.2 m, 1.2 m], [1.8 m, 1.2 m], [1.8 m, 1.8 m]]]", "rm-kitchen.holes[1] lies inside holes[0]"),
                              ("[[[1 m, 1 m], [2 m, 2 m], [2 m, 1 m], [1 m, 2 m]]]", "rm-kitchen.holes[0]: the polygon crosses"),
                              ("[[[1 m, 1 m], [2 m, 1 m]]]", "rm-kitchen.holes[0]", "at least 3 points"), ("stairwell", "rm-kitchen.holes: must be a list")):
            with self.subTest(holes=holes), self.edited("structure.yml", "    holes: []\n", f"    holes: {holes}\n"):
                if words:
                    self.one(*words)
                else:
                    self.fine()

    def test_a_room_has_at_most_32(self):
        holes = [f"[[{20 + 3 * i} m, 1 m], [{21 + 3 * i} m, 1 m], [{21 + 3 * i} m, 2 m]]" for i in range(33)]
        self.edit("structure.yml", KITCHEN, "    outline: [[0 m, -200 m], [200 m, -200 m], [200 m, 3 m], [0 m, 3 m]]\n    holes: []\n")
        self.edit("structure.yml", "    area: 12 m2\n", "")
        for n, found in ((32, False), (33, True)):
            with self.edited("structure.yml", "    holes: []\n", f"    holes: [{', '.join(holes[:n])}]\n"):
                self.assertEqual(any("rm-kitchen.holes: at most 32 holes" in p for p in self.problems()), found, n)

    def test_holes_need_an_outline(self):
        self.edit("structure.yml", KITCHEN, f"    holes: [{HOLE}]\n")
        self.one("rm-kitchen.holes", "needs an `outline`")

    def test_a_malformed_outline_is_not_called_missing(self):
        self.with_holes(f"[{HOLE}]")
        self.edit("structure.yml", KITCHEN, "    outline: [[0 m, 0 m], [1 m, 1 m]]\n")
        self.one("rm-kitchen.outline", "at least 3 points")

    def test_a_stated_area_is_less_the_holes(self):
        self.edit("structure.yml", KITCHEN, KITCHEN + f"    holes: [{HOLE}]\n")
        self.one("rm-kitchen.area", "outline less its holes encloses 11 m2")
        with self.edited("structure.yml", HOLE, OUTSIDE):
            self.one("rm-kitchen.holes[0]")  # no second complaint, about the area
        self.edit("structure.yml", "area: 12 m2", "area: 11 m2")
        self.fine()
        got = export.build(self.house, KINDS)
        self.assertEqual(got["derived"]["rm-kitchen"]["area"]["si"], 11.0)
        room = next(r for r in got["elements"]["rooms"] if r["id"] == "rm-kitchen")
        self.assertEqual(room["holes"], [[["1 m", "1 m"], ["2 m", "1 m"], ["2 m", "2 m"], ["1 m", "2 m"]]])  # as written, like the outline


class InTheOffice(HouseCase):
    def holes(self, holes):
        """The edit that gives the office these holes."""
        return "structure.yml", OFFICE, OFFICE + f"    holes: {holes}\n"

    def test_a_room_with_holes_is_one_even_odd_path(self):
        self.edit(*self.holes(f"[[[-2.8 m, 2.2 m], [-2.4 m, 2.2 m], [-2.4 m, 2.8 m]], {AROUND_CHAIR}]"))
        _, by_id = self.drawn()
        office = by_id["rm-office"]
        self.assertEqual((office.tag, office.get("class"), office.get("fill-rule")), (f"{SVG}path", "room", "evenodd"))
        self.assertEqual(office.get("d").split("M")[2:], ["-2800,2200 L-2400,2200 L-2400,2800 Z ", "-1800,900 L-1200,900 L-1200,1500 L-1800,1500 Z"])
        self.assertEqual(by_id["rm-kitchen"].tag, f"{SVG}polygon")

    def test_no_holes_or_malformed_ones_are_a_plain_polygon(self):
        for bad in ("[]", "5", "[[[0 m, 0 m], [1 m, 1 m]]]", "[[[-1 m, 1 m], [-2 m, 2 m], [-1 m, 2 m], [-2 m, 1 m]]]"):
            with self.subTest(holes=bad), self.edited(*self.holes(bad)):
                self.assertEqual(self.drawn()[1]["rm-office"].tag, f"{SVG}polygon")

    def test_the_name_of_a_room_is_not_written_in_its_hole(self):
        self.edit(*self.holes("[[[-2.5 m, 0.5 m], [-0.5 m, 0.5 m], [-0.5 m, 2.5 m], [-2.5 m, 2.5 m]]]"))
        name = next(t for t in self.drawn()[0].iter(f"{SVG}text") if t.text == "Office")
        x = float(re.match(r"translate\((\S+) ", name.get("transform"))[1])  # the strip is narrower than the name is long, so it is turned
        self.assertTrue(-3000 < x < -2500 or -500 < x < 0, x)  # in the strip left or right of the hole, not the middle

    def test_furniture_is_not_centred_in_a_hole(self):
        beside = "[[-1 m, 2 m], [-0.5 m, 2 m], [-0.5 m, 2.5 m]]"
        with self.edited(*self.holes(f"[{beside}]")):
            self.fine()
        with self.edited(*self.holes("[[[-1 m, 2 m], [-0.5 m, 2 m]]]")):
            self.one("rm-office.holes[0]", "at least 3 points")
        self.edit(*self.holes(f"[{beside}, {AROUND_CHAIR}]"))
        self.one("fur-chair.at is inside hole 2 of rm-office")
        self.edit("structure.yml", "[-1.5 m, 1.2 m]", "[-1.2 m, 1.2 m]")  # on the edge of the hole, so on the floor
        self.fine()
        self.edit("structure.yml", "[-1.2 m, 1.2 m]", "[-1.201 m, 1.2 m]")
        self.one("fur-chair.at is inside hole 2")


if __name__ == "__main__":
    unittest.main()
