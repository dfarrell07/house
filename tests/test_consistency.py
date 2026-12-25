"""Checks that two fields which say the same thing in different ways agree (tools/house/derived.py, tools/house/furnishings.py)."""

import sys
import time
import unittest
from fractions import Fraction
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from test_schema import HouseCase  # noqa: E402

from tools.house import derived, geometry  # noqa: E402

HUGE = "1" + "0" * 400


class Consistency(HouseCase):
    def one(self, *words):
        """The only problem of the house, which names all the words."""
        found = self.problems()
        self.assertEqual(len(found), 1, found)
        for w in words:
            self.assertIn(w, found[0])

    def fine(self):
        self.assertEqual(self.problems(), [])


class Layers(Consistency):
    def with_layers(self, *thicknesses):
        rows = ", ".join(f"{{material: board, thickness: {t}}}" for t in thicknesses)
        self.edit("structure.yml", "  - id: wall-n-01\n", f"  - id: wall-n-01\n    layers: [{rows}]\n")

    def test_layers_thicker_than_the_wall_are_refused(self):
        self.with_layers("12.5 mm", "125 mm", "12.5 mm")
        self.one("wall-n-01.layers add up to 150 mm but the wall is 140 mm thick")

    def test_five_millimetres_of_rounding_pass_and_no_more(self):
        self.with_layers("0.5 in", "132.3 mm")  # 145 mm
        self.fine()
        self.edit("structure.yml", "132.3 mm", "132.4 mm")
        self.one("add up to 145.1 mm")

    def test_layers_may_be_incomplete(self):
        self.with_layers("12.5 mm")
        self.fine()

    def test_a_layer_or_thickness_with_its_own_problem_is_reported_once(self):
        self.with_layers("200 mm", "0 mm")
        self.one("wall-n-01.layers[1].thickness")
        self.edit("structure.yml", "thickness: 0 mm", "thickness: thin")
        self.one("wall-n-01.layers[1].thickness")
        self.edit("structure.yml", "{material: board, thickness: thin}", "board")
        self.one("wall-n-01.layers[1]")
        self.edit("structure.yml", ", board]", "]")
        self.edit("structure.yml", "    bounds: [rm-kitchen]\n    thickness: 140 mm", "    bounds: [rm-kitchen]\n    thickness: thick")
        self.one("wall-n-01.thickness")

    def test_a_huge_layer_is_a_problem_not_a_traceback(self):
        self.with_layers(f"{HUGE} mm")
        self.one("wall-n-01.layers add up to a huge value mm")


def pts(*xy):
    return [(Fraction(x), Fraction(y)) for x, y in xy]


def box(x, y, width, depth):
    return pts((x, y), (x + width, y), (x + width, y + depth), (x, y + depth))


class SharedArea(unittest.TestCase):
    ELL = pts((0, 0), (4, 0), (4, 1), (1, 1), (1, 4), (0, 4))

    def both(self, first, second):
        """The shared area, the same in either order and whichever way round the outlines and holes are listed."""
        found = {geometry.shared_area(a, b) for one, two in ((first, second), (second, first))
                 for a in (one, [r[::-1] for r in one]) for b in (two, [two[0][::-1], *two[1:]])}
        self.assertEqual(len(found), 1, found)
        return found.pop()

    def test_boxes(self):
        self.assertEqual(self.both([box(0, 0, 4, 3)], [box(3, 2, 4, 3)]), 1)
        self.assertEqual(self.both([box(0, 0, 4, 3)], [box(1, 1, 1, 1)]), 1)
        self.assertEqual(self.both([box(0, 0, 4, 3)], [box(4, 0, 4, 3)]), 0)  # a shared edge
        self.assertEqual(self.both([box(0, 0, 4, 3)], [box(0, 3, 4, 3)]), 0)
        self.assertEqual(self.both([box(0, 0, 4, 3)], [box(9, 9, 4, 3)]), 0)

    def test_edges_that_cross_are_exact(self):
        diamond = pts((2, 0), (4, 2), (2, 4), (0, 2))
        self.assertEqual(self.both([diamond], [box(0, 0, 2, 2)]), 2)
        self.assertEqual(self.both([pts((0, 0), (3, 0), (0, 3))], [pts((0, 0), (3, 0), (3, 3))]), Fraction(9, 4))
        self.assertEqual(self.both([pts((0, 0), (1, 0), (0, 1))], [pts((0, 0), (3, 1), (1, 3))]), Fraction(1, 4))

    def test_concave_outlines(self):
        self.assertEqual(self.both([self.ELL], [box(1, 1, 3, 3)]), 0)  # in the notch
        self.assertEqual(self.both([self.ELL], [box(0, 0, 2, 2)]), 3)
        self.assertEqual(self.both([self.ELL], [self.ELL]), 7)

    def test_what_stands_in_a_hole_shares_nothing(self):
        around = [box(0, 0, 10, 10), box(2, 2, 3, 3)]
        self.assertEqual(self.both(around, [box(2, 2, 3, 3)]), 0)
        self.assertEqual(self.both(around, [box(1, 2, 3, 3)]), 3)
        self.assertEqual(self.both(around, around), 91)


class RoomsOverlap(Consistency):
    OFFICE = "outline: [[-3 m, 0 m], [0 m, 0 m], [0 m, 3 m], [-3 m, 3 m]]"
    KITCHEN = "outline: [[0 m, 0 m], [4 m, 0 m], [4 m, 3 m], [0 m, 3 m]]"

    def pantry(self, outline, level="lv-1", more=""):
        self.edit("structure.yml", "walls:\n", f"  - {{id: rm-pantry, level: {level}, outline: {outline}{more}}}\nwalls:\n")

    def test_two_rooms_on_the_same_floor_are_refused(self):
        self.pantry("[[2 m, 1 m], [4 m, 1 m], [4 m, 3 m], [2 m, 3 m]]")
        self.one("rm-pantry and rm-kitchen overlap by 4 m2", "correct an outline", "cut the smaller out of the larger")

    def test_a_room_in_the_hole_of_another_is_fine(self):
        self.pantry("[[1 m, 1 m], [2 m, 1 m], [2 m, 2 m], [1 m, 2 m]]")
        self.one("rm-pantry and rm-kitchen overlap by 1 m2")
        self.edit("structure.yml", "    area: 12 m2\n", "    holes: [[[1 m, 1 m], [2 m, 1 m], [2 m, 2 m], [1 m, 2 m]]]\n")
        self.fine()

    def test_the_tolerance_is_five_percent_of_the_smaller_room(self):
        self.edit("structure.yml", self.OFFICE, "outline: [[-3 m, 0 m], [0.15 m, 0 m], [0.15 m, 3 m], [-3 m, 3 m]]")  # 0.45 of 9.45 m2
        self.fine()
        self.edit("structure.yml", "0.15 m", "0.16 m")
        self.one("rm-office and rm-kitchen overlap by 0.48 m2")

    def test_a_small_room_uses_the_fixed_slack(self):
        self.pantry("[[2 m, -0.45 m], [2.5 m, -0.45 m], [2.5 m, 0.1 m], [2 m, 0.1 m]]")  # 0.05 of 0.275 m2
        self.fine()
        self.edit("structure.yml", "0.1 m", "0.11 m")
        self.one("rm-pantry and rm-kitchen overlap")

    def test_rooms_on_other_levels_and_rooms_to_be_demolished_do_not_count(self):
        self.edit("structure.yml", "rooms:\n  - id", "  - {id: lv-2, building: bld-main, elevation: 3 m, order: 2}\nrooms:\n  - id")
        self.pantry("[[0 m, 0 m], [4 m, 0 m], [4 m, 3 m], [0 m, 3 m]]", level="lv-2")
        self.fine()
        self.edit("structure.yml", "rm-pantry, level: lv-2", "rm-pantry, status: new, level: lv-1")
        self.one("overlap by 12 m2")
        self.edit("structure.yml", "    name: Kitchen\n", "    name: Kitchen\n    status: demolish\n")
        self.fine()

    def test_a_room_with_its_own_problem_is_reported_once(self):
        self.edit("structure.yml", self.KITCHEN, "outline: [[0 m, 0 m], [8 m, 0 m], [8 m, 3 m], [0 m, 3 m]]")
        self.one("rm-kitchen.area")  # the area already says that the outline is wrong
        self.edit("structure.yml", "    area: 12 m2\n", "")
        self.one("rm-living and rm-kitchen overlap by 12 m2")
        self.edit("structure.yml", "[8 m, 3 m], [0 m, 3 m]]", "[8 m, 3 m], [0 m, 3 m]]\n    holes: [[[1 m, 1 m], [2 m, 1 m]]]")
        self.one("rm-kitchen.holes[0]")

    def test_one_misplaced_room_is_one_problem_however_many_it_covers(self):
        self.edit("structure.yml", "[[-3 m, 0 m], [0 m, 0 m], [0 m, 3 m], [-3 m, 3 m]]", "[[-3 m, 0 m], [8.5 m, 0 m], [8.5 m, 5 m], [-3 m, 5 m]]")
        self.one("rm-office", "overlap by")

    def test_the_largest_outlines_are_compared_quickly(self):
        def sawtooth(left):
            teeth = [[f"{left + (4 if i % 2 else 1) + i / 7919:.9f} m", f"{i / 50 + i / 7907:.9f} m"] for i in range(498)]
            return [*teeth, [f"{left} m", "11 m"], [f"{left} m", "-1 m"]]
        elements = {"lv-1": ("levels", {}, "f")}
        for i, left in enumerate((0, 0.5)):
            elements[f"rm-{i}"] = ("rooms", {"level": "lv-1", "outline": sawtooth(left)}, "f")
        floors = {rid: [geometry.points(item["outline"], 3, "polygon")] for rid, (kind, item, _) in elements.items() if kind == "rooms"}
        found, start = [], time.process_time()
        derived._rooms_overlap(floors, elements, lambda *a: found.append(a[3]))
        self.assertLess(time.process_time() - start, 2)  # 0.1 s in floats, 5 s in exact fractions
        self.assertEqual(len(found), 1, found)


class Bounds(Consistency):
    NORTH = "    bounds: [rm-kitchen]\n    thickness: 140 mm\n    height: 2.4 m\n    path: [[0 m, 0 m], [4 m, 0 m]]\n"

    def north(self, path, more=""):
        self.edit("structure.yml", self.NORTH, self.NORTH.replace("[[0 m, 0 m], [4 m, 0 m]]", path) + more)

    def test_a_wall_bounds_only_rooms_it_comes_near(self):
        self.edit("structure.yml", "bounds: [rm-kitchen]\n", "bounds: [rm-kitchen, rm-bedroom]\n")
        self.one("wall-n-01 is nowhere near rm-bedroom, which it bounds", "correct `bounds`")

    def test_the_outline_may_follow_the_centreline_or_either_face_or_leave_a_closet_out(self):
        for y in ("0 m", "-70 mm", "70 mm", "-820 mm"):  # half the thickness and the slack
            with self.subTest(y=y):
                self.north(f"[[0 m, {y}], [4 m, {y}]]")
                self.fine()
                self.edit("structure.yml", f"path: [[0 m, {y}], [4 m, {y}]]", "path: [[0 m, 0 m], [4 m, 0 m]]")
        self.north("[[0 m, -821 mm], [4 m, -821 mm]]")
        self.one("wall-n-01 is nowhere near rm-kitchen")

    def test_a_wall_inside_the_room_bounds_it(self):
        self.north("[[0.5 m, 1.5 m], [3.5 m, 1.5 m]]")
        self.fine()

    def test_a_curved_wall_is_judged_by_its_arc(self):
        self.north("[[0 m, -2 m], [4 m, -2 m]]", "    bulges: [-1.2 m]\n")  # bows down the page, to 0.8 m from the outline
        self.fine()
        self.edit("structure.yml", "bulges: [-1.2 m]", "bulges: [1.2 m]")
        self.one("wall-n-01 is nowhere near rm-kitchen")

    def test_a_misplaced_outline_is_one_problem_however_many_walls_bound_it(self):
        self.edit("structure.yml", RoomsOverlap.KITCHEN, "outline: [[0 m, 40 m], [4 m, 40 m], [4 m, 43 m], [0 m, 43 m]]")
        self.one("rm-kitchen is nowhere near wall-i-01, wall-i-03, wall-n-01, wall-w-02, which bound it", "correct the outline")

    def test_a_misplaced_wall_is_one_problem_however_many_rooms_it_bounds(self):
        self.edit("structure.yml", "path: [[0 m, 3 m], [4 m, 3 m]]", "path: [[0 m, 30 m], [4 m, 30 m]]")
        self.one("wall-i-03 is nowhere near rm-bedroom, rm-kitchen, which it bounds")
        self.edit("structure.yml", "bounds: [rm-kitchen, rm-bedroom]", "bounds: [rm-kitchen, rm-kitchen]")
        self.assertTrue([p for p in self.problems() if "wall-i-03 is nowhere near rm-kitchen, which it bounds" in p])

    def test_a_wall_or_room_with_its_own_problem_is_reported_once(self):
        far = "[[0 m, -9 m], [4 m, -9 m]"
        self.north(f"{far}, [4 m, -9 m]]")
        self.one("wall-n-01.path")
        self.edit("structure.yml", f"{far}, [4 m, -9 m]]", f"{far}]\n    bulges: [3 m]")
        self.one("wall-n-01.bulges")
        self.edit("structure.yml", "    bulges: [3 m]\n", "")
        self.edit("structure.yml", "[4 m, 3 m], [0 m, 3 m]]", "[4 m, 3 m], [0 m, 9 m]]")
        self.one("rm-kitchen.area")
        self.edit("structure.yml", "    area: 12 m2\n", "")
        self.one("rm-kitchen and rm-bedroom overlap by")

    def test_a_wall_on_another_level_is_reported_once(self):
        self.edit("structure.yml", "rooms:\n  - id", "  - {id: lv-2, building: bld-main, elevation: 3 m, order: 2}\nrooms:\n  - id")
        self.edit("structure.yml", "  - id: wall-n-01\n    level: lv-1\n", "  - id: wall-n-01\n    level: lv-2\n")
        self.north("[[0 m, -9 m], [4 m, -9 m]]")
        self.one("wall-n-01.bounds: 'rm-kitchen' is on level 'lv-1'")

    def test_a_wall_to_be_demolished_may_be_left_behind_by_the_new_outline(self):
        self.north("[[0 m, -1 m], [4 m, -1 m]]")
        self.one("wall-n-01 is nowhere near rm-kitchen")
        self.edit("structure.yml", "    status: existing\n", "    status: demolish\n")
        self.fine()

    def test_hostile_bounds_are_a_problem_not_a_traceback(self):
        for bounds in ("[[rm-kitchen], {a: 1}, null, rm-none, wall-n-02]", "{rm-kitchen: 1}", "rm-kitchen"):
            with self.subTest(bounds=bounds):
                self.edit("structure.yml", "    bounds: [rm-kitchen]\n", f"    bounds: {bounds}\n")
                self.assertFalse([p for p in self.problems() if "stopped" in p or "nowhere" in p])
                self.assertTrue(self.problems())
                self.edit("structure.yml", f"    bounds: {bounds}\n", "    bounds: [rm-kitchen]\n")


class Near(unittest.TestCase):
    def test_touching_crossing_inside_and_apart(self):
        room = box(0, 0, 4, 3)
        self.assertTrue(geometry.near(pts((1, 1), (3, 2)), room, 0.5))  # inside, every edge farther off
        for path, expected in ((pts((-1, 1), (5, 1)), True), (pts((1, 1), (2, 1)), True), (pts((-1, -1), (5, -1)), True),
                               (pts((-2, -2), (6, -2)), False), (pts((5, 4), (6, 3)), False)):
            self.assertEqual(geometry.near(path, room, 1), expected, path)

    def test_a_path_that_only_crosses_the_room_is_near(self):
        self.assertTrue(geometry.near(pts((-2, 1), (6, 1)), box(0, 0, 4, 3), 0.3))  # every end and corner is farther off

    def test_a_path_past_a_corner_of_the_room_is_measured_from_the_corner(self):
        self.assertFalse(geometry.near(pts((-2, 1), (1, -2)), box(0, 0, 4, 3), 0.7))  # 0.707 m from the corner at the origin
        self.assertTrue(geometry.near(pts((-2, 1), (1, -2)), box(0, 0, 4, 3), 0.71))


if __name__ == "__main__":
    unittest.main()
