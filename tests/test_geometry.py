"""Plan geometry: point, polyline and polygon fields, openings placed on walls, and the cross-element checks."""

import copy
import sys
import time
import unittest
from fractions import Fraction
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from test_schema import KINDS, HouseCase  # noqa: E402

from tools.house import geometry, spec  # noqa: E402

SQUARE = "[[0 m, 0 m], [4 m, 0 m], [4 m, 3 m], [0 m, 3 m]]"


def pts(*xy):
    return [(Fraction(x), Fraction(y)) for x, y in xy]


class Primitives(unittest.TestCase):
    def test_point_in_mixed_units_is_exact_metres(self):
        self.assertEqual(geometry.point(["100 cm", "2 ft"]), (Fraction(1), Fraction(6096, 10000)))

    def test_bad_points(self):
        for bad in ("1 m", ["1 m"], ["1 m", "2 m", "3 m"], ["1 m", "2 A"], ["1", "2 m"], ["1 m", 2], None, {}):
            with self.assertRaises(geometry.GeometryError, msg=repr(bad)):
                geometry.point(bad)

    def test_area_is_exact_and_orientation_free(self):
        square = pts((0, 0), (4, 0), (4, 3), (0, 3))
        self.assertEqual(geometry.area(square), 12)
        self.assertEqual(geometry.area(square[::-1]), 12)
        self.assertEqual(geometry.area(pts((0, 0), (4, 0), (4, 2), (2, 2), (2, 4), (0, 4))), 12)  # an L

    def test_simple_polygons_pass(self):
        self.assertIsNone(geometry.polygon_problem(pts((0, 0), (4, 0), (4, 3), (0, 3))))
        self.assertIsNone(geometry.polygon_problem(pts((0, 0), (4, 0), (4, 2), (2, 2), (2, 4), (0, 4))))
        self.assertIsNone(geometry.polygon_problem(pts((0, 0), (2, 0), (4, 0), (4, 3), (0, 3))))  # a straight-through vertex

    def test_bowtie_touching_repeat_collinear_and_foldback_refused(self):
        self.assertIn("crosses", geometry.polygon_problem(pts((0, 0), (4, 3), (4, 0), (0, 3))))
        self.assertIn("crosses", geometry.polygon_problem(pts((0, 0), (4, 0), (4, 4), (2, 0), (0, 4))))  # vertex on an edge
        self.assertIn("repeats", geometry.polygon_problem(pts((0, 0), (4, 0), (4, 3), (0, 0))))
        self.assertIsNotNone(geometry.polygon_problem(pts((0, 0), (2, 0), (4, 0))))  # all on one line
        self.assertIn("folds back", geometry.polygon_problem(pts((0, 0), (4, 0), (2, 0), (2, 3))))

    def test_polyline_with_equal_neighbours_refused(self):
        self.assertIsNone(geometry.polyline_problem(pts((0, 0), (1, 0), (1, 1))))
        self.assertIn("equal", geometry.polyline_problem(pts((0, 0), (1, 0), (1, 0))))

    def test_length_follows_every_segment(self):
        self.assertAlmostEqual(geometry.length(pts((0, 0), (3, 0), (3, 4))), 7.0)
        self.assertAlmostEqual(geometry.length(pts((0, 0), (3, 4))), 5.0)


class Hardening(unittest.TestCase):
    def test_closing_corner_and_wraparound_foldbacks(self):
        self.assertIsNotNone(geometry.polygon_problem(pts((0, 0), (4, 0), (4, 3), (6, 3), (2, 3), (0, 3))))  # a spike
        self.assertIn("folds back", geometry.polygon_problem(pts((2, 0), (4, 0), (4, 3), (6, 0))))  # the closing edge lies on the first

    def test_long_decimals_are_refused_quickly(self):
        digits = "1." + "7" * 100
        with self.assertRaises(geometry.GeometryError):
            geometry.point([f"{digits} m", "0 m"])
        self.assertEqual(geometry.point(["1.123456789 m", "2 m"])[1], 2)

    def test_a_straight_through_vertex_is_not_a_bend(self):
        straight = pts((0, 0), (2, 0), (4, 0))
        self.assertFalse(geometry.corner_between(straight, 1, 3))
        self.assertTrue(geometry.corner_between(pts((0, 0), (2, 0), (2, 2)), 1, 3))

    def test_a_wall_with_many_openings_is_checked_once(self):
        from tools.house import derived
        calls = []
        real = geometry.polyline_problem
        geometry.polyline_problem = lambda p: calls.append(1) or real(p)
        try:
            wall = {"path": [["0 m", "0 m"], ["50 m", "0 m"]], "height": "3 m"}
            elements = {"w": ("walls", wall, "f")}
            for i in range(20):
                elements[f"op{i:02}"] = ("openings", {"wall": "w", "offset": f"{2 * i} m", "width": "1 m", "head": "2 m"}, "f")
            derived.run(elements, lambda *a: self.fail(a), {})
        finally:
            geometry.polyline_problem = real
        self.assertEqual(len(calls), 1)

    def test_collinear_disjoint_edges_are_fine(self):
        u = pts((0, 0), (2, 0), (2, 2), (4, 2), (4, 0), (6, 0), (6, 4), (0, 4))  # two collinear but separate bottom edges
        self.assertIsNone(geometry.polygon_problem(u))

    def test_each_crossing_clause(self):
        a, b = (Fraction(0), Fraction(0)), (Fraction(4), Fraction(0))
        self.assertTrue(geometry.segments_meet(a, b, (Fraction(2), Fraction(-1)), (Fraction(2), Fraction(1))))  # proper crossing
        self.assertTrue(geometry.segments_meet(a, b, (Fraction(2), Fraction(0)), (Fraction(2), Fraction(3))))  # T
        self.assertTrue(geometry.segments_meet(a, b, (Fraction(4), Fraction(0)), (Fraction(6), Fraction(0))))  # end to end
        self.assertTrue(geometry.segments_meet(a, b, (Fraction(1), Fraction(0)), (Fraction(2), Fraction(0))))  # inside
        self.assertFalse(geometry.segments_meet(a, b, (Fraction(5), Fraction(0)), (Fraction(6), Fraction(0))))  # collinear apart
        self.assertFalse(geometry.segments_meet(a, b, (Fraction(2), Fraction(1)), (Fraction(2), Fraction(3))))

    def test_all_collinear_points_are_refused(self):
        self.assertIn("folds back", geometry.polygon_problem(pts((0, 0), (1, 0), (2, 0), (3, 0))))

    def test_touch_by_an_end_point_on_either_segment(self):
        z, f = Fraction(0), Fraction
        a, b = (z, z), (f(4), z)
        self.assertTrue(geometry.segments_meet(a, b, (z, f(-1)), (z, f(1))))  # a lies on cd
        self.assertTrue(geometry.segments_meet(a, b, (f(4), f(-1)), (f(4), f(1))))  # b lies on cd
        self.assertTrue(geometry.segments_meet(a, b, (f(2), f(5)), (f(2), z)))  # d lies on ab

    def test_bend_slack(self):
        path = pts((0, 0), (4, 0), (4, 3))
        self.assertFalse(geometry.corner_between(path, 3.9995, 5))  # starts within 1 mm of the corner
        self.assertFalse(geometry.corner_between(path, 1, 4.0005))

    def test_repeat_names_the_points(self):
        self.assertIn("points 2 and 5", geometry.polygon_problem(pts((0, 0), (4, 0), (4, 3), (0, 3), (4, 0))))

    def test_path_may_not_cross_touch_or_fold(self):
        self.assertIsNone(geometry.polyline_problem(pts((0, 0), (4, 0), (4, 3))))
        self.assertIn("crosses", geometry.polyline_problem(pts((0, 0), (4, 0), (4, 3), (2, 3), (2, -1))))
        self.assertIn("folds back", geometry.polyline_problem(pts((0, 0), (4, 0), (2, 0))))
        self.assertIsNone(geometry.polyline_problem(pts((0, 0), (4, 0), (4, 3), (0, 3))))  # open: ends need not meet... but not touch
        self.assertIn("crosses", geometry.polyline_problem(pts((0, 0), (4, 0), (4, 3), (0, 3), (0, 0))))

    def test_bend_detection_ignores_slack_and_ends(self):
        path = pts((0, 0), (4, 0), (4, 3))
        self.assertTrue(geometry.corner_between(path, 3.5, 4.5))
        self.assertFalse(geometry.corner_between(path, 1, 4))  # ends exactly at the corner
        self.assertFalse(geometry.corner_between(path, 4, 6))
        self.assertTrue(geometry.corner_between(path, 0, 7))  # the whole path crosses the bend
        self.assertFalse(geometry.corner_between(pts((0, 0), (4, 0)), 0, 4))

    def test_far_and_huge_coordinates_refused_and_point_count_capped(self):
        with self.assertRaises(geometry.GeometryError):
            geometry.point(["100.1 km" if False else "100001 m", "0 m"])
        with self.assertRaises(geometry.GeometryError):
            geometry.point(["1" + "0" * 400 + " m", "0 m"])
        self.assertEqual(geometry.point(["100000 m", "-100000 m"]), (100000, -100000))
        many = [[f"{i} m", f"{i * i % 97} m"] for i in range(geometry.MAX_POINTS + 1)]
        with self.assertRaises(geometry.GeometryError):
            geometry.points(many, 3, "polygon")

    def test_a_largest_allowed_outline_is_checked_quickly(self):
        ring = [(Fraction(i), Fraction(i * i)) for i in range(geometry.MAX_POINTS)]  # a convex arc closed by one long edge
        start = time.monotonic()
        self.assertIsNone(geometry.polygon_problem(ring))
        self.assertLess(time.monotonic() - start, 60)


class GeometryFields(HouseCase):
    def test_fixture_geometry_is_valid(self):
        self.assertEqual(self.problems(), [])

    def test_outline_must_be_a_simple_polygon(self):
        self.edit("structure.yml", SQUARE, "[[0 m, 0 m], [4 m, 3 m], [4 m, 0 m], [0 m, 3 m]]")
        self.has("rm-kitchen.outline", "crosses")

    def test_outline_shapes_and_units_refused(self):
        self.edit("structure.yml", SQUARE, "[[0 m, 0 m], [4 m, 0 m]]")
        self.has("rm-kitchen.outline", "at least 3 points")
        self.edit("structure.yml", "[[0 m, 0 m], [4 m, 0 m]]", "[[0 m, 0 m], [4 m, 0 m], [4 A, 3 m]]")
        self.has("rm-kitchen.outline", "expected length")
        self.edit("structure.yml", "[[0 m, 0 m], [4 m, 0 m], [4 A, 3 m]]", "square")
        self.has("rm-kitchen.outline", "at least 3 points")

    def test_stated_area_must_match_the_outline(self):
        self.edit("structure.yml", "area: 12 m2", "area: 20 m2")
        self.has("rm-kitchen.area", "outline encloses 12 m2")
        self.edit("structure.yml", "area: 20 m2", "area: 12.05 m2")  # rounded tape figures pass
        self.assertEqual(self.problems(), [])
        self.edit("structure.yml", "area: 12.05 m2", "area: 12.4 m2")
        self.has("rm-kitchen.area", "outline encloses")

    def test_outline_without_area_is_fine(self):
        self.edit("structure.yml", "    area: 12 m2\n", "")
        self.assertEqual(self.problems(), [])

    def test_wall_path_needs_two_distinct_points(self):
        self.edit("structure.yml", "path: [[0 m, 0 m], [4 m, 0 m]]", "path: [[0 m, 0 m], [0 m, 0 m]]")
        self.has("wall-n-01.path", "two equal points")
        self.edit("structure.yml", "path: [[0 m, 0 m], [0 m, 0 m]]", "path: [[0 m, 0 m]]")
        self.has("wall-n-01.path", "at least 2 points")

    def test_min_on_a_geometry_field_is_refused_in_the_schema(self):
        kinds = copy.deepcopy(KINDS)
        kinds["rooms"]["fields"]["outline"]["min"] = "1 m"
        self.assertTrue(any("outline" in p and "min and max" in p for p in spec.validate_kinds(kinds)))


class Openings(HouseCase):
    def test_window_must_fit_inside_the_wall_run(self):
        self.edit("structure.yml", "offset: 1 m", "offset: 3 m")
        self.has("op-n-window", "runs past the end of wall-n-01", "4.000 m")
        self.edit("structure.yml", "offset: 3 m", "offset: 2.8 m")  # ends exactly at the wall's end
        self.assertEqual(self.problems(), [])

    def test_head_must_be_above_sill_and_below_wall_top(self):
        self.edit("structure.yml", "head: 2.1 m", "head: 0.9 m")
        self.has("op-n-window.head", "above sill")
        self.edit("structure.yml", "head: 0.9 m", "head: 2.5 m")
        self.has("op-n-window.head", "above the height of wall-n-01")

    def test_negative_and_missing_fields_refused(self):
        self.edit("structure.yml", "sill: 0.9 m", "sill: -1 m")
        self.has("op-n-window.sill", "outside min")
        self.edit("structure.yml", "    width: 1.2 m\n", "")
        self.has("op-n-window", "missing required field 'width'")

    def test_unknown_form_and_wall_refused(self):
        self.edit("structure.yml", "form: window", "form: skylight")
        self.has("op-n-window.form", "is not one of door, window, passage")
        self.edit("structure.yml", "wall: wall-n-01", "wall: wall-zzz")
        self.has("op-n-window.wall", "no element 'wall-zzz'")

    def test_opening_on_a_wall_without_a_path_is_not_length_checked(self):
        self.edit("structure.yml", "    path: [[0 m, 0 m], [4 m, 0 m]]\n", "")
        self.edit("structure.yml", "offset: 1 m", "offset: 30 m")
        self.assertEqual(self.problems(), [])

    def test_wall_may_only_bound_rooms_of_its_own_level(self):
        self.edit("structure.yml", "levels:\n", "levels:\n  - {id: lv-2, building: bld-main, elevation: 3 m}\n")
        self.edit("structure.yml", "    level: lv-1\n    status: existing", "    level: lv-2\n    status: existing")
        self.has("wall-n-01.bounds", "'rm-kitchen' is on level 'lv-1'")


class Boundaries(HouseCase):
    """Edges of the tolerances, and hostile input: every one gives a reported problem, never a traceback."""

    def test_area_exactly_at_one_percent_passes_just_beyond_fails(self):
        self.edit("structure.yml", "area: 12 m2", "area: 12.12 m2")  # 1 % of 12 is 0.12, slack 0.05: the 1 % wins
        self.assertEqual(self.problems(), [])
        self.edit("structure.yml", "area: 12.12 m2", "area: 12.121 m2")
        self.has("rm-kitchen.area", "outline encloses")

    def test_small_room_uses_the_fixed_slack(self):
        self.edit("structure.yml", SQUARE, "[[0 m, 0 m], [1 m, 0 m], [1 m, 1 m], [0 m, 1 m]]")
        self.edit("structure.yml", "bounds: [rm-kitchen, rm-living]", "bounds: [rm-living]")  # the room no longer reaches them
        self.edit("structure.yml", "bounds: [rm-kitchen, rm-bedroom]", "bounds: [rm-bedroom]")
        self.edit("structure.yml", "area: 12 m2", "area: 1.05 m2")  # 1 % of 1 m2 is 0.01; slack 0.05 wins
        self.assertEqual(self.problems(), [])
        self.edit("structure.yml", "area: 1.05 m2", "area: 1.051 m2")
        self.has("rm-kitchen.area")

    def test_opening_may_overhang_by_one_millimetre_not_two(self):
        self.edit("structure.yml", "offset: 1 m", "offset: 2.801 m")
        self.assertEqual(self.problems(), [])
        self.edit("structure.yml", "offset: 2.801 m", "offset: 2.802 m")
        self.has("op-n-window", "runs past the end")

    def test_head_equal_to_sill_refused(self):
        self.edit("structure.yml", "head: 2.1 m", "head: 0.9 m")
        self.has("op-n-window.head", "above sill")

    def test_head_exactly_at_wall_height_passes(self):
        self.edit("structure.yml", "head: 2.1 m", "head: 2.4 m")
        self.assertEqual(self.problems(), [])

    def test_openings_on_one_wall_may_touch_but_not_overlap(self):
        extra = "  - {id: op-n-door, wall: wall-n-01, form: door, offset: 2.2 m, width: 0.9 m, head: 2.1 m}\n"
        self.edit("structure.yml", "zones:\n", extra + "zones:\n")
        self.assertEqual(self.problems(), [])  # window ends at 2.2 m, door starts there
        self.edit("structure.yml", "offset: 2.2 m", "offset: 2.1 m")
        self.has("op-n-door overlaps op-n-window")

    def test_an_opening_may_take_the_place_of_one_to_be_demolished(self):
        extra = "  - {id: op-n-door, wall: wall-n-01, form: door, status: new, offset: 1 m, width: 0.9 m, head: 2.1 m}\n"
        self.edit("structure.yml", "zones:\n", extra + "zones:\n")
        self.has("op-n-window overlaps op-n-door")
        self.edit("structure.yml", "    name: Kitchen window\n", "    name: Kitchen window\n    status: demolish\n")
        self.assertEqual(self.problems(), [])

    def test_a_long_opening_hides_nothing_behind_a_short_one(self):
        rows = ("  - {id: op-a, wall: wall-n-01, form: passage, offset: 0 m, width: 3 m, head: 2.1 m}\n"
                "  - {id: op-b, wall: wall-n-01, form: passage, offset: 3.2 m, width: 0.2 m, head: 2.1 m}\n"
                "  - {id: op-c, wall: wall-n-01, form: passage, offset: 3.4 m, width: 0.2 m, head: 2.1 m}\n")
        self.edit("structure.yml", "zones:\n", rows + "zones:\n")
        self.edit("structure.yml", "offset: 1 m\n    width: 1.2 m", "offset: 3.6 m\n    width: 0.2 m")
        self.assertEqual(self.problems(), [])
        self.edit("structure.yml", "offset: 3.2 m, width: 0.2 m", "offset: 2.9 m, width: 0.2 m")
        self.has("op-b overlaps op-a")

    def test_opening_may_not_straddle_a_bend(self):
        self.edit("structure.yml", "path: [[0 m, 0 m], [4 m, 0 m]]", "path: [[0 m, 0 m], [2 m, 0 m], [2 m, 4 m]]")
        self.edit("structure.yml", "offset: 1 m", "offset: 1.5 m")
        self.has("op-n-window", "across a bend")
        self.edit("structure.yml", "offset: 1.5 m", "offset: 0.5 m")
        self.assertEqual(self.problems(), [])

    def test_wrong_kind_references_give_one_error_not_two(self):
        self.edit("structure.yml", "wall: wall-n-01", "wall: rm-kitchen")
        found = [p for p in self.problems() if "op-n-window" in p]
        self.assertEqual(len(found), 1, found)
        self.assertIn("not a wall- id", found[0])

    def test_a_field_with_its_own_problem_is_reported_once(self):
        self.edit("structure.yml", "head: 2.1 m", "head: -1 m")
        self.assertEqual(len([p for p in self.problems() if "op-n-window" in p]), 1)

    def test_hostile_shapes_report_problems_and_never_raise(self):
        huge = "1" + "0" * 400
        for old, new in (
            (SQUARE, "[[0 m, 0 m], null, [4 m, 3 m], [0 m, 3 m]]"),
            (SQUARE, "[[0, 0], [4, 0], [4, 3]]"),
            (SQUARE, "{a: 1}"),
            (SQUARE, f"[[0 m, 0 m], [{huge} m, 0 m], [4 m, 3 m], [0 m, 3 m]]"),
            (SQUARE, "[" + ", ".join(f"[{i} m, {i * i % 89} m]" for i in range(600)) + "]"),
            ("area: 12 m2", f"area: {huge} m2"),
            ("path: [[0 m, 0 m], [4 m, 0 m]]", f"path: [[0 m, 0 m], [{huge} m, 0 m]]"),
            ("offset: 1 m", f"offset: {huge} m"),
            ("bounds: [rm-kitchen]", "bounds: rm-kitchen"),
            ("path: [[0 m, 0 m], [4 m, 0 m]]", "path: [[[0 m], [0 m]], [4 m, 0 m]]"),
        ):
            with self.subTest(new=new[:50]):
                self.edit("structure.yml", old, new)
                self.assertTrue(self.problems())
                self.edit("structure.yml", new, old)

    def test_a_negative_coordinate_is_fine(self):
        self.edit("structure.yml", SQUARE, "[[0 m, -0.2 m], [4 m, -0.2 m], [4 m, 2.8 m], [0 m, 2.8 m]]")
        self.assertEqual(self.problems(), [])

    def test_the_crash_guard_turns_an_arithmetic_error_into_a_problem(self):
        from unittest import mock
        from tools.house import derived
        with mock.patch.object(derived, "_run", side_effect=OverflowError("boom")):
            found = []
            derived.run({"rm-x": ("rooms", {}, "f.yml")}, lambda f, item, key, msg: found.append(msg), {})
        self.assertTrue(found and "stopped" in found[0])


if __name__ == "__main__":
    unittest.main()

