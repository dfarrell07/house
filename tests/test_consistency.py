"""Checks that two fields which say the same thing in different ways agree (tools/house/checks.py, tools/house/furnishings.py)."""

import time
import unittest
from fractions import Fraction

from support import KINDS, HouseCase, pts
from test_states import StateCase

from tools.house import checks, geometry

HUGE = "1" + "0" * 400


class Layers(HouseCase):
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


class RoomsOverlap(HouseCase):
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
        checks._rooms_overlap(floors, elements, lambda *a: found.append(a[3]))
        self.assertLess(time.process_time() - start, 2)  # 0.1 s in floats, 5 s in exact fractions
        self.assertEqual(len(found), 1, found)


class Bounds(HouseCase):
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
        self.edit("structure.yml", "up_to: roof-main\n    path: [[0 m, 3 m], [4 m, 3 m]]", "path: [[0 m, 30 m], [4 m, 30 m]]")
        self.one("wall-i-03 is nowhere near rm-bedroom, rm-kitchen, which it bounds")
        self.edit("structure.yml", "bounds: [rm-kitchen, rm-bedroom]", "bounds: [rm-kitchen, rm-kitchen]")
        self.one("wall-i-03.bounds[1]: duplicate reference 'rm-kitchen'")  # what has its own problem is not looked at further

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


class WallsTwice(HouseCase):
    AGAIN = "id: wall-x, level: lv-1, thickness: {thickness}, height: {height}, path: {path}{more}"
    CURVED = "[[8.5 m, 0 m], [7.4 m, 0 m], [5 m, 0 m], [4 m, 0 m]]"  # wall-n-02, from its other end

    def again(self, path="[[4 m, 0 m], [0 m, 0 m]]", thickness="140 mm", height="2.4 m", more=""):
        self.more("walls", self.AGAIN.format(path=path, thickness=thickness, height=height, more=more))

    def test_a_wall_entered_twice_is_refused(self):
        for given in ({}, {"path": "[[0 m, 0 m], [4 m, 0 m]]"}, {"path": "[[4.001 m, 0 m], [0 m, -0.001 m]]"},
                      {"path": self.CURVED, "more": ", bulges: [0 m, -0.4 m, 0 m]"}):
            with self.subTest(given):
                self.again(**given)
                self.one("wall-x is wall-n-0", "again, so its materials would count twice", "leave one out")

    def test_walls_that_only_share_some_place_are_fine(self):
        for given in ({"path": "[[4.0011 m, 0 m], [0 m, 0 m]]"}, {"path": "[[1 m, 0 m], [2 m, 0 m]]"}, {"path": "[[2 m, 0 m], [2 m, 1 m]]"},
                      {"path": "[[4 m, 1.3 m], [4 m, 1.8 m]]", "thickness": "100 mm", "height": "1 m"},  # a half wall in op-i-passage
                      {"thickness": "100 mm"}, {"thickness": "150 mm", "height": "1 m"}, {"height": "1 m"},  # a plinth under a wall
                      {"path": self.CURVED, "more": ", bulges: [0 m, 0.4 m, 0 m]"}, {"path": self.CURVED},
                      {"more": ", status: new"}, {"more": ", status: demolish"}):  # one that is raised, or the part of it that goes
            with self.subTest(given):
                self.again(**given)
                self.fine()


class Near(unittest.TestCase):
    def test_touching_crossing_inside_and_apart(self):
        room = box(0, 0, 4, 3)
        self.assertTrue(geometry.near(pts((1, 1), (3, 2)), room, 0.5))  # inside, every edge farther off
        for path, expected in ((pts((-1, 1), (5, 1)), True), (pts((1, 1), (2, 1)), True), (pts((-1, -1), (5, -1)), True),
                               (pts((-2, -2), (6, -2)), False), (pts((5, 4), (6, 3)), False)):
            self.assertEqual(geometry.near(path, room, 1), expected, path)

    def test_a_ring_strays_where_any_part_of_it_is_too_far_out(self):
        for ring, expected in ((box(-0.5, -0.5, 5, 4), False), (box(-0.7, -0.7, 5, 4), True), (box(1, 1, 2, 1), False),
                               (box(1, 1, 2, 2.75), False), (box(1, 1, 2, 2.76), True), (box(8, 1, 1, 1), True)):
            self.assertEqual(geometry.strays(ring, box(0, 0, 4, 3), 0.75), expected, ring)
        notched = pts((0, 0), (90, 0), (90, 2), (92, 2), (92, 0), (100, 0), (100, 9), (0, 9))
        for reach, expected in ((0.75, True), (1.01, False)):
            self.assertEqual(geometry.strays(box(0, 0, 100, 9), notched, reach), expected)

    def test_a_path_that_only_crosses_the_room_is_near(self):
        self.assertTrue(geometry.near(pts((-2, 1), (6, 1)), box(0, 0, 4, 3), 0.3))  # every end and corner is farther off

    def test_a_path_past_a_corner_of_the_room_is_measured_from_the_corner(self):
        self.assertFalse(geometry.near(pts((-2, 1), (1, -2)), box(0, 0, 4, 3), 0.7))  # 0.707 m from the corner at the origin
        self.assertTrue(geometry.near(pts((-2, 1), (1, -2)), box(0, 0, 4, 3), 0.71))


class Orders(HouseCase):
    def levels(self, *rows):
        """More levels: (id, order, elevation, anything else)."""
        text = "".join(f"  - {{id: {i}, building: bld-main, order: {o}, elevation: {e}{''.join(more)}}}\n" for i, o, e, *more in rows)
        self.edit("structure.yml", "rooms:\n  - id", text + "rooms:\n  - id")

    def test_levels_in_order_pass_with_a_basement_and_split_wings(self):
        self.levels(("lv-0", 0, "-2.5 m"), ("lv-2", 2, "3 m"), ("lv-2b", 3, "3 m"), ("lv-9", 9, "20 ft"))
        self.fine()

    def test_a_higher_order_with_a_lower_elevation_is_refused(self):
        self.levels(("lv-2", 2, "-3 m"))
        self.one("lv-2 has a higher `order` than lv-1 but a lower elevation (-3 m, not 0 m)")

    def test_wings_and_half_levels_may_share_an_order(self):
        self.levels(("lv-1b", 1, "1.4 m"), ("lv-2", 2, "2.8 m"), ("lv-2b", 2, "4.2 m"))
        self.fine()
        self.edit("structure.yml", "order: 1, elevation: 1.4 m", "order: 1, elevation: 3.1 m")  # a wing up the slope, its upper floor 2b
        self.edit("structure.yml", "elevation: 4.2 m", "elevation: 5.9 m")
        self.fine()
        self.edit("structure.yml", "elevation: 5.9 m", "elevation: -5.9 m")
        self.one("lv-2b has a higher `order` than lv-1 but a lower elevation")

    def test_one_wrong_elevation_is_one_problem(self):
        self.levels(("lv-2", 2, "30 m"), ("lv-3", 3, "6 m"), ("lv-4", 4, "9 m"))
        self.one("lv-3 has a higher `order` than lv-2")
        self.edit("structure.yml", "elevation: 30 m", "elevation: -30 m")
        self.one("lv-2 has a higher `order` than lv-1")

    def test_one_wrong_order_is_one_problem(self):
        self.levels(("lv-2", 2, "3 m"), ("lv-3", 3, "6 m"), ("lv-4", 4, "9 m"))
        for before, after in (("1", "3"), ("3", "9")):
            self.edit("structure.yml", f"    order: {before}\n", f"    order: {after}\n")
            self.one("lv-1 has a higher `order` than")

    def test_other_buildings_missing_orders_and_demolished_levels_do_not_count(self):
        self.edit("structure.yml", "levels:\n", "  - {id: bld-barn, name: Barn}\nlevels:\n")
        self.levels(("lv-2", 2, "3 m"), ("lv-old", 2, "-2.5 m", ", status: demolish"))
        self.edit("structure.yml", "rooms:\n  - id", "  - {id: lv-barn, building: bld-barn, order: 1, elevation: -1 m}\n"
                                                    "  - {id: lv-crawl, building: bld-main, elevation: -1 m}\nrooms:\n  - id")
        self.fine()

    def test_a_level_with_its_own_problem_is_reported_once(self):
        before = (self.house / "spec" / "structure.yml").read_text()
        good = {"building": "bld-main", "order": "2", "elevation": "-3 m"}
        for key, bad in (("order", "two"), ("elevation", "-300 m"), ("elevation", "low"), ("elevation", f"-{HUGE} m"),
                         ("building", "bld-none"), ("building", "[bld-main]")):
            with self.subTest(bad=bad[:20]):
                row = ", ".join(f"{k}: {v}" for k, v in {**good, key: bad}.items())
                (self.house / "spec" / "structure.yml").write_text(before.replace("rooms:\n  - id", f"  - {{id: lv-2, {row}}}\nrooms:\n  - id"))
                self.one(f"lv-2.{key}")


class Headroom(HouseCase):
    SHELVING = "    height: 1.8 m\n    shelves: 4\n"

    def shelving(self, text):
        self.edit("structure.yml", self.SHELVING, text)

    def test_a_piece_taller_than_its_room_is_refused(self):
        self.shelving("    height: 2.5 m\n")
        self.one("fur-shelving reaches 2.5 m but rm-office is 8 ft high")

    def test_five_centimetres_of_a_nominal_height_pass_and_no_more(self):
        self.shelving("    height: 2.488 m\n")  # 8 ft is 2.4384 m
        self.fine()
        self.edit("structure.yml", "height: 2.488 m", "height: 2.489 m")
        self.one("fur-shelving reaches 2.489 m")

    def test_the_underside_counts(self):
        self.shelving("    height: 1.8 m\n    base: 0.7 m\n")
        self.one("fur-shelving reaches 2.5 m")

    def test_a_piece_on_another_counts_from_its_top_and_the_lowest_too_high_is_named(self):
        self.edit("structure.yml", "    height: 450 mm\n", "    height: 1.8 m\n")
        self.one("fur-lamp reaches 2.55 m")  # on a desk of 750 mm, from the product
        self.edit("structure.yml", "    height: 750 mm\n", "    height: 7.5 m\n")
        self.one("fur-desk reaches 7.5 m")

    def test_a_piece_built_into_the_ceiling_is_fine_but_not_one_above_it(self):
        self.edit("structure.yml", "    on: fur-desk\n", "    base: 2.42 m\n")
        self.fine()
        self.edit("structure.yml", "base: 2.42 m", "base: 24.2 m")
        self.one("fur-lamp reaches 24.65 m")

    def test_a_hanging_piece_is_measured_by_its_own_height_not_its_makers(self):
        self.edit("structure.yml", "    height: 750 mm\n", "    height: 1.5 m\n")
        self.edit("structure.yml", "    product: pd-desk-160\n", "    product: pd-desk-160\n    base: 1.6 m\n")
        self.edit("structure.yml", "    on: fur-desk\n", "")
        self.fine()
        self.edit("structure.yml", "    base: 1.6 m\n", "    base: 1.6 m\n    height: 1.5 m\n")
        self.one("fur-desk reaches 3.1 m")

    def test_a_height_in_doubt_is_not_measured_again_under_another_piece(self):
        self.edit("structure.yml", "    product: pd-desk-160\n", "    product: pd-desk-160\n    height: 2.2 m\n")  # the lamp would reach 2.65 m
        self.one("fur-desk.height and its product")

    def test_nothing_is_said_when_a_height_is_unknown(self):
        self.shelving("    base: 2.3 m\n")
        self.fine()
        self.edit("structure.yml", "    base: 2.3 m\n", "    height: 9 m\n")
        self.edit("structure.yml", "    name: Office\n    height: 8 ft\n", "    name: Office\n")
        self.fine()

    def test_a_height_with_its_own_problem_is_reported_once(self):
        before = (self.house / "spec" / "structure.yml").read_text()
        for old, new, named in ((self.SHELVING, "    height: 9 m\n    base: low\n", "fur-shelving.base"),
                                (self.SHELVING, "    height: 9 m\n    base: -1 m\n", "fur-shelving.base"),
                                (self.SHELVING, "    height: tall\n", "fur-shelving.height"),
                                ("    on: fur-desk\n", "    on: fur-desk\n    base: 9 m\n", "not both"),
                                ("    product: pd-desk-160\n", "    product: pd-desk-160\n    height: 7.5 m\n", "fur-desk.height and its product"),
                                ("    name: Office\n    height: 8 ft\n", "    name: Office\n    height: 0 m\n", "rm-office.height")):
            with self.subTest(new=new):
                self.edit("structure.yml", old, new)
                self.one(named)
                (self.house / "spec" / "structure.yml").write_text(before)

    def test_a_stack_across_rooms_is_reported_once(self):
        self.edit("structure.yml", "    room: rm-office\n    form: lamp\n    at: [-2.1 m, 0.3 m]", "    room: rm-kitchen\n    form: lamp\n    at: [2 m, 1 m]")
        self.edit("structure.yml", "    height: 450 mm\n", "    height: 1.8 m\n")
        self.one("fur-lamp.on: 'fur-desk' is in another room")

    def test_a_huge_height_is_a_problem_not_a_traceback(self):
        self.shelving(f"    height: {HUGE} m\n")
        self.assertEqual(len(self.problems()), 1)


class Slack(unittest.TestCase):
    """What a rule allows passes to the letter, whatever floats make of the figures, and a tenth of a millimetre more does not."""

    BOX = [["0 m", "0 m"], ["4 m", "0 m"], ["4 m", "3 m"], ["0 m", "3 m"]]

    def problems(self, **elements):
        given = {"lv_1": ("levels", {"elevation": "0 m"}), "lv_2": ("levels", {"elevation": "3 m"}),
                 "rm_a": ("rooms", {"level": "lv-1"}), **elements}
        given, found = {e.replace("_", "-"): (kind, item, "f") for e, (kind, item) in given.items()}, []
        checks.run({e: (kind, {"id": e, **item}, f) for e, (kind, item, f) in given.items()}, lambda *a: found.append(a[3]), KINDS)
        return found

    def to_the_letter(self, words, given, slack):
        """`given(n, x)` makes elements that are off by `x` metres, for sizes that follow from the number n."""
        for n in range(1, 60):
            self.assertEqual(self.problems(**given(n, slack)), [], n)
            [found] = self.problems(**given(n, slack + Fraction(1, 10000)))
            self.assertIn(words, found)

    @staticmethod
    def m(value):
        return f"{float(value):.6f} m"

    def piece(self, **fields):
        return "furnishings", {"room": "rm-a", "form": "desk", **fields}

    def wall(self, path, **fields):
        return "walls", {"level": "lv-1", "thickness": "0.14 m", "height": "2 m", "path": path, **fields}

    def flat(self, eaves):
        return "roofs", {"level": "lv-1", "form": "flat", "eaves": eaves, "outline": self.BOX}

    def test_of_furniture(self):
        cm, m = Fraction(1, 100), self.m
        self.to_the_letter("differ by more than 1 cm", lambda n, x: {
            "pd_a": ("products", {"width": m(n * cm)}), "fur_a": self.piece(product="pd-a", width=m(n * cm + x))}, cm)
        self.to_the_letter("outline and width differ", lambda n, x: {"fur_a": self.piece(width=m(2 * n * cm + x), depth="1 m", outline=[
            [m(-n * cm), "-0.5 m"], [m(n * cm), "-0.5 m"], [m(n * cm), "0.5 m"], [m(-n * cm), "0.5 m"]])}, cm)
        self.to_the_letter("must be centred", lambda n, x: {"fur_a": self.piece(outline=[
            [m(-n * cm - x), "-0.5 m"], [m(n * cm), "-0.5 m"], [m(n * cm), "0.5 m"], [m(-n * cm - x), "0.5 m"]])}, cm)
        for height, more, slack in (("height", {}, 5 * cm), ("base", {"height": "1 m"}, 10 * cm)):
            self.to_the_letter("fur-a reaches", lambda n, x, height=height, more=more: {
                "rm_a": ("rooms", {"level": "lv-1", "height": m(n * cm)}), "fur_a": self.piece(**more, **{height: m(n * cm + x)})}, slack)

    def test_of_ceilings_walls_and_roofs(self):
        cm, m, along = Fraction(1, 100), self.m, [["0 m", "1 m"], ["3 m", "1 m"]]
        self.to_the_letter("is above the `height`", lambda n, x: {
            "rm_a": ("rooms", {"level": "lv-1", "height": m(n * cm), "outline": self.BOX}),
            "ceil_a": ("ceilings", {"room": "rm-a", "form": "flat", "height": m(n * cm + x)})}, 5 * cm)
        self.to_the_letter("lies partly outside", lambda n, x: {
            "rm_a": ("rooms", {"level": "lv-1", "outline": [["0 m", "0 m"], [m(1 + n * cm), "0 m"], [m(1 + n * cm), "3 m"], ["0 m", "3 m"]]}),
            "ceil_a": ("ceilings", {"room": "rm-a", "form": "flat", "height": "2 m", "outline": [
                ["0 m", "0 m"], [m(1 + n * cm + x), "0 m"], [m(1 + n * cm + x), "3 m"], ["0 m", "3 m"]]})}, 75 * cm)
        self.to_the_letter("is nowhere near", lambda n, x: {
            "rm_a": ("rooms", {"level": "lv-1", "outline": [["0 m", m(n * cm)], ["4 m", m(n * cm)], ["4 m", "9 m"], ["0 m", "9 m"]]}),
            "wall_a": self.wall([["0 m", m(n * cm - x)], ["4 m", m(n * cm - x)]], bounds=["rm-a"])}, 82 * cm)
        self.to_the_letter("is wholly below its `height`", lambda n, x: {
            "roof_a": self.flat(m(n * cm)), "wall_a": self.wall(along, up_to="roof-a", height=m(n * cm + x))}, 100 * cm)
        self.to_the_letter("is nowhere over it", lambda n, x: {
            "roof_a": ("roofs", {**self.flat("3 m")[1], "overhang": m(n * cm)}),
            "wall_a": self.wall([[m(4 + n * cm + x), "0 m"], [m(4 + n * cm + x), "3 m"]], up_to="roof-a")}, 307 * cm)

    def test_of_openings_and_landings(self):
        cm, mm, m = Fraction(1, 100), Fraction(1, 1000), self.m
        window = {"wall": "wall-a", "form": "window", "offset": "0 m", "width": "1 m", "head": "1 m"}
        self.to_the_letter("above the top of wall-a", lambda n, x: {
            "roof_a": self.flat(m(2 + n * cm)), "wall_a": self.wall([["0 m", "1 m"], ["3 m", "1 m"]], up_to="roof-a"),
            "op_a": ("openings", {**window, "head": m(2 + n * cm + x)})}, 5 * cm)
        for more, words in (([], "runs past the end"), ([["3 m", "3 m"]], "runs across a bend")):
            self.to_the_letter(words, lambda n, x, more=more: {
                "wall_a": self.wall([["0 m", "0 m"], [m(1 + n * cm), "0 m"], *([[m(1 + n * cm), p[1]] for p in more])]),
                "op_a": ("openings", {**window, "width": m(1 + n * cm + x)})}, mm)
        self.to_the_letter("its landings take", lambda n, x: {"st_a": ("stairs", {
            "level": "lv-1", "to": "lv-2", "width": m((n + 50) * cm), "risers": 17, "flights": [8, 0, 9],
            "path": [["0 m", "0 m"], ["3 m", "0 m"], ["3 m", m((n + 50) * cm - x)], ["0 m", m((n + 50) * cm - x)]]})}, 5 * mm)


class DeviceRoom(HouseCase):
    def fridge(self, more="", device="dev-fridge", room="rm-living", at="[6 m, 2 m]"):
        self.edit("structure.yml", "products:\n", f"  - {{id: fur-fridge, room: {room}, form: appliance, at: {at}, device: {device}{more}}}\nproducts:\n")

    def test_a_piece_is_in_the_room_of_its_device(self):
        self.fridge(room="rm-kitchen", at="[2 m, 1 m]")
        self.fine()
        self.edit("structure.yml", "fur-fridge, room: rm-kitchen", "fur-fridge, room: rm-living")  # `at` is then outside the room too
        self.one("fur-fridge.device: 'dev-fridge' is in rm-kitchen but the piece is in rm-living", "or leave `device` off this piece")

    def test_equipment_counts_too(self):
        self.fridge(device="eq-sink-kitchen")
        self.one("fur-fridge.device: 'eq-sink-kitchen' is in rm-kitchen")

    def test_a_piece_to_be_demolished_may_keep_a_device_that_moves(self):
        self.fridge(more=", status: demolish")
        self.fine()

    def test_a_device_with_its_own_problem_is_reported_once(self):
        self.fridge(device="cir-07")
        self.one("fur-fridge.device: 'cir-07' is not a dev- or eq- element")
        self.edit("structure.yml", "device: cir-07", "device: dev-fridge")
        for room in ("rm-none", "lv-1", "[rm-kitchen]"):
            with self.subTest(room=room):
                self.edit("systems.yml", "circuit: cir-07\n    room: rm-kitchen", f"circuit: cir-07\n    room: {room}")
                self.one("dev-fridge.room")
                self.edit("systems.yml", f"circuit: cir-07\n    room: {room}", "circuit: cir-07\n    room: rm-kitchen")


class HangsOn(HouseCase):
    """What stays may not hang on what goes, nor what goes on what is new."""

    PAIRS = (("dev-fridge", "circuit", "cir-07"), ("cir-07", "panel", "pnl-main"), ("pnl-sub", "fed_from", "pnl-main"),
             ("pnl-sub", "also_fed_by", "cir-07"), ("dev-printer", "also_fed_by", "cir-13"),
             ("eq-sink-kitchen", "supply", "pipe-sink-hot"), ("eq-sink-kitchen", "drain", "pipe-sink-drain"),
             ("pipe-sink-drain", "branch_of", "pipe-drain-main"), ("pipe-hot-main", "source", "eq-water-heater"),
             ("pipe-pan-drain", "into", "dev-pan-pump"), ("dev-pan-pump", "drain", "pipe-pan-lift"),
             ("pipe-sink-vent", "branch_of", "pipe-sink-drain"),
             ("vlv-sink-hot", "pipe", "pipe-sink-hot"), ("op-n-window", "wall", "wall-n-01"), ("fur-lamp", "on", "fur-desk"), ("post-deck-1", "on", "slab-footing-1"),
             ("brace-deck-1", "ties", "post-deck-1"))

    def setUp(self):
        super().setUp()
        self.more("panels", "id: pnl-sub, main: 60 A, voltage: 240 V, fed_from: pnl-main, also_fed_by: [cir-07]")
        self.edit("systems.yml", "circuit: cir-12}", "circuit: cir-12, also_fed_by: [cir-13]}")
        self.edit("structure.yml", "    status: existing\n", "")

    def about(self, eid, key, **statuses):
        """The problems with the reference `key` of an element, for a status of it (`own`) and of what it names (`other`)."""
        before = {p: p.read_text() for p in (self.house / "spec").iterdir()}
        other = next(target for one, field, target in self.PAIRS if (one, field) == (eid, key))
        for one, status in ((eid, statuses["own"]), (other, statuses["other"])):
            for path in (self.house / "spec").iterdir() if status else ():
                text = path.read_text()
                path.write_text(text.replace(f"- id: {one}\n", f"- id: {one}\n    status: {status}\n")
                                .replace(f"{{id: {one},", f"{{id: {one}, status: {status},"))
        found = [p for p in self.problems() if f"{eid}.{key}: '{other}' is " in p]
        for path, text in before.items():
            path.write_text(text)
        return found

    def test_what_stays_does_not_hang_on_what_goes(self):
        for eid, key, _ in self.PAIRS:
            for own in ("existing", "new", *([None] if eid != "op-n-window" else [])):  # an opening that says nothing goes with its wall
                with self.subTest(eid=eid, own=own):
                    [found] = self.about(eid, key, own=own, other="demolish")
                    self.assertIn("is to be demolished", found)

    def test_what_goes_does_not_hang_on_what_is_new(self):
        for eid, key, _ in self.PAIRS:
            with self.subTest(eid=eid):
                [found] = self.about(eid, key, own="demolish", other="new")
                self.assertIn("is new", found)

    def test_all_else_may(self):
        for eid, key, _ in self.PAIRS:
            for own, other in (("demolish", "demolish"), ("demolish", None), ("new", "existing"), ("new", "new"), ("existing", "new"), (None, "new")):
                with self.subTest(eid=eid, own=own, other=other):
                    self.assertEqual(self.about(eid, key, own=own, other=other), [])


class OpeningStatus(HouseCase):
    def statuses(self, wall, opening):
        self.edit("structure.yml", "    status: existing\n", f"    status: {wall}\n")
        self.edit("structure.yml", "    name: Kitchen window\n", f"    name: Kitchen window\n    status: {opening}\n")

    def test_an_opening_that_stays_needs_a_wall_that_stays(self):
        self.statuses("demolish", "existing")
        self.one("op-n-window.wall: 'wall-n-01' is to be demolished but op-n-window is not", "mark it `demolish` too")
        self.edit("structure.yml", "window\n    status: existing", "window\n    status: new")
        self.one("op-n-window.wall: 'wall-n-01' is to be demolished")

    def test_the_schema_says_which_field_an_element_hangs_on(self):
        self.mark("rm-kitchen", "demolish")
        self.fine()  # what is in a room does not go with it
        room = {**KINDS["devices"]["fields"]["room"], "hangs": True}
        found = self.problems({**KINDS, "devices": {**KINDS["devices"], "fields": {**KINDS["devices"]["fields"], "room": room}}})
        self.assertEqual([p.split(": ", 1)[1].split(" is ")[0] for p in found], ["dev-fridge.room: 'rm-kitchen'", "dev-pan-pump.room: 'rm-kitchen'"])

    def test_a_wall_goes_with_its_level(self):
        self.edit("structure.yml", "    status: existing\n", "")
        self.edit("structure.yml", "  - id: lv-1\n", "  - id: lv-1\n    status: demolish\n")
        self.edit("structure.yml", "    name: Kitchen window\n", "    name: Kitchen window\n    status: new\n")
        self.one("op-n-window.wall: 'wall-n-01' is to be demolished")

    def test_an_opening_that_goes_or_says_nothing_is_fine(self):
        self.statuses("demolish", "demolish")
        self.fine()
        self.edit("structure.yml", "window\n    status: demolish\n", "window\n")
        self.fine()

    def test_an_opening_may_go_while_its_wall_stays(self):
        self.statuses("existing", "demolish")
        self.fine()

    def test_a_bad_status_is_reported_once(self):
        self.statuses("demolish", "[existing]")
        self.one("op-n-window.status")
        self.edit("structure.yml", "status: [existing]", "status: existing")
        self.edit("structure.yml", "status: demolish", "status: gone")
        self.one("wall-n-01.status")


class FutureState(StateCase):
    def test_a_future_state_runs_the_same_checks(self):
        self.make("no-north-wall", "  - {op: set, id: wall-n-01, expect: {status: existing}, to: {status: demolish}}\n"
                                   "  - {op: set, id: op-n-window, expect: {status: null}, to: {status: existing}}\n")
        self.refused("op-n-window.wall: 'wall-n-01' is to be demolished")


if __name__ == "__main__":
    unittest.main()
