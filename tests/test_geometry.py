"""Plan geometry: point, polyline and polygon fields, openings placed on walls, and the checks across elements."""

import math
import unittest
from fractions import Fraction as F
from unittest import mock

from support import KINDS, HouseCase, pts
from test_gltf import Model

from tools.house import checks, geometry, gltf, states

SQUARE = "[[0 m, 0 m], [4 m, 0 m], [4 m, 3 m], [0 m, 3 m]]"
NORTH = "path: [[0 m, 0 m], [4 m, 0 m]]"  # of wall-n-01, with op-n-window at 1 m, 1.2 m wide, 0.9 m to 2.1 m high
HUGE = "1" + "0" * 400
SQUARE10 = pts((0, 0), (10, 0), (10, 10), (0, 10))
ELL = ((0, 0), (4, 0), (4, 2), (2, 2), (2, 4), (0, 4))


class Shapes(unittest.TestCase):
    def test_a_point_is_two_lengths_in_exact_metres(self):
        self.assertEqual(geometry.point(["100 cm", "2 ft"]), (1, F(6096, 10000)))
        self.assertEqual(geometry.point(["100000 m", "-100000 m"]), (100000, -100000))
        for bad, why in (("1 m", "a list of two"), (["1 m"], "a list of two"), (["1 m", "2 m", "3 m"], "a list of two"), (None, "a list of two"),
                         ({}, "a list of two"), (["1 m", "2 A"], "expected length"), (["1", "2 m"], "not a quantity"), (["1 m", 2], "must be text"),
                         (["1." + "7" * 100 + " m", "0 m"], "too many digits"), (["100001 m", "0 m"], "farther than 100 km"),
                         (["0 m", "-100001 m"], "farther than 100 km")):
            with self.assertRaisesRegex(geometry.GeometryError, why, msg=repr(bad)):
                geometry.point(bad)

    def test_a_shape_has_at_most_500_points(self):
        ring = [[f"{i} m", f"{i * i} m"] for i in range(501)]  # an arc closed by one long edge
        self.assertIsNone(geometry.polygon_problem([(F(i), F(i * i)) for i in range(500)]))
        with mock.patch.object(geometry, "MAX_COORD_M", 10**6):
            self.assertEqual(len(geometry.points(ring[:-1], 3, "polygon")), 500)
            with self.assertRaisesRegex(geometry.GeometryError, "at most 500"):
                geometry.points(ring, 3, "polygon")

    def test_area_and_length(self):
        for ring in (pts((0, 0), (4, 0), (4, 3), (0, 3)), pts(*ELL)):
            self.assertEqual((geometry.area(ring), geometry.area(ring[::-1])), (12, 12))
        self.assertAlmostEqual(geometry.length(pts((0, 0), (3, 0), (3, 4))), 7.0)
        self.assertAlmostEqual(geometry.length(pts((0, 0), (3, 4))), 5.0)

    def test_segments_that_share_a_point_meet(self):
        a, b = pts((0, 0), (4, 0))
        for ends, meet in ((((2, -1), (2, 1)), True), (((2, 0), (2, 3)), True), (((2, 5), (2, 0)), True),  # across; either end on ab
                           (((0, -1), (0, 1)), True), (((4, -1), (4, 1)), True),  # a, then b, on it
                           (((4, 0), (6, 0)), True), (((1, 0), (2, 0)), True), (((-1, 0), (5, 0)), True),  # in line
                           (((5, 0), (6, 0)), False), (((2, 1), (2, 3)), False), (((5, -1), (5, 1)), False), (((3, 5), (5, -4)), False)):
            c, d = pts(*ends)
            for one, two in (((a, b), (c, d)), ((b, a), (d, c)), ((c, d), (a, b))):
                self.assertEqual(geometry.segments_meet(*one, *two), meet, ends)
                self.assertEqual(geometry.segments_meet(*(p[::-1] for p in (*one, *two))), meet, ends)  # upright

    def test_an_outline_is_simple(self):
        for ring in (((0, 0), (4, 0), (4, 3), (0, 3)), ELL, ((0, 0), (2, 0), (4, 0), (4, 3), (0, 3)),  # a point on a straight side
                     ((0, 0), (2, 0), (2, 2), (4, 2), (4, 0), (6, 0), (6, 4), (0, 4))):  # two sides in line
            self.assertIsNone(geometry.polygon_problem(pts(*ring)))
        for ring, why in ((((0, 0), (4, 3), (4, 0), (0, 3)), "crosses"), (((0, 0), (4, 0), (4, 4), (2, 0), (0, 4)), "crosses"),  # a corner on a side
                          (((0, 0), (4, 0), (4, 3), (0, 0)), "points 1 and 4"), (((0, 0), (4, 0), (4, 3), (0, 3), (4, 0)), "points 2 and 5"),
                          (((0, 0), (2, 0), (4, 0)), "folds back"), (((0, 0), (4, 0), (2, 0), (2, 3)), "folds back"),
                          (((0, 0), (4, 0), (4, 3), (6, 3), (2, 3), (0, 3)), "touches"),  # a spike
                          (((2, 0), (4, 0), (4, 3), (6, 0)), "folds back")):  # the closing side lies on the first
            self.assertIn(why, geometry.polygon_problem(pts(*ring)) or "", ring)

    def test_a_path_does_not_meet_itself(self):
        for path in (((0, 0), (1, 0), (1, 1)), ((0, 0), (4, 0), (4, 3), (0, 3))):
            self.assertIsNone(geometry.polyline_problem(pts(*path)))
        for path, why in ((((0, 0), (1, 0), (1, 0)), "two equal points"), (((0, 0), (4, 0), (4, 3), (2, 3), (2, -1)), "crosses"),
                          (((0, 0), (4, 0), (2, 0)), "folds back"), (((0, 0), (4, 0), (4, 3), (0, 3), (0, 0)), "touches")):
            self.assertIn(why, geometry.polyline_problem(pts(*path)) or "", path)

    def test_a_stretch_runs_across_a_bend_or_not(self):
        bent, straight = pts((0, 0), (4, 0), (4, 3)), pts((0, 0), (2, 0), (4, 0))
        for path, low, high, across in ((bent, 3.5, 4.5, True), (bent, 0, 7, True), (bent, 1, 4, False), (bent, 4, 6, False), (straight, 1, 3, False),
                                        (bent, 3.9995, 5, False), (bent, 1, 4.0005, False), (bent, 3.998, 5, True), (bent, 1, 4.002, True)):
            self.assertEqual(geometry.corner_between(path, low, high), across, (low, high))


    def test_the_middle_of_a_bent_outline_listed_either_way_and_of_two(self):
        square = [(10, 0), (12, 0), (12, 2), (10, 2)]
        for bent in (pts(*ELL), pts(*ELL)[::-1]):
            self.assertEqual(geometry.middle([bent]), [F(5, 3), F(5, 3)])
            self.assertEqual(geometry.middle([bent, square]), [4, F(3, 2)])

    def test_an_outline_less_its_holes_is_convex_pieces(self):
        hole = [(F(x) + 1, F(y) + 1) for x, y in ELL]
        for rings, area, count in (([SQUARE10], 100, 1), ([pts(*ELL)], 12, 4), ([SQUARE10, hole], 88, None), ([hole[::-1]], 12, 4)):
            pieces = geometry.convex(rings)
            self.assertAlmostEqual(sum(map(geometry.area, pieces)), area)
            self.assertIn(count, (None, len(pieces)))
            for piece in pieces:
                self.assertTrue(all(geometry.cross(*corner) >= 0 for corner in zip(piece, piece[1:] + piece[:1], piece[2:] + piece[:2], strict=True)))
                self.assertFalse(len(rings) > 1 and geometry.within([sum(v) / len(piece) for v in zip(*piece, strict=True)], hole))

    def test_the_volume_up_to_a_height(self):
        square = geometry.convex([SQUARE10])[0]
        self.assertAlmostEqual(geometry.volume(square, 2), 200)
        self.assertAlmostEqual(geometry.volume(square, (1, 0.5, 0)), 350)  # 1 m to 6 m


class Fields(HouseCase):
    def test_a_shape_with_a_problem_is_named(self):
        for old, new, *words in (
                (SQUARE, "[[0 m, 0 m], [4 m, 3 m], [4 m, 0 m], [0 m, 3 m]]", "rm-kitchen.outline", "the polygon crosses"),
                (SQUARE, "[[0 m, 0 m], [4 m, 0 m]]", "rm-kitchen.outline", "at least 3 points"),
                (SQUARE, "square", "rm-kitchen.outline", "at least 3 points"), (SQUARE, "{a: 1}", "rm-kitchen.outline", "at least 3 points"),
                (SQUARE, "[[0 m, 0 m], [4 m, 0 m], [4 A, 3 m]]", "rm-kitchen.outline", "expected length"),
                (SQUARE, "[[0 m, 0 m], null, [4 m, 3 m], [0 m, 3 m]]", "rm-kitchen.outline", "a point is a list"),
                (SQUARE, "[[0, 0], [4, 0], [4, 3]]", "rm-kitchen.outline", "must be text"),
                (SQUARE, f"[[0 m, 0 m], [{HUGE} m, 0 m], [4 m, 3 m]]", "rm-kitchen.outline", "too many digits"),
                (SQUARE, "[" + ", ".join(f"[{i} m, {i * i % 89} m]" for i in range(600)) + "]", "rm-kitchen.outline", "at most 500"),
                (NORTH, "path: [[0 m, 0 m], [0 m, 0 m]]", "wall-n-01.path", "two equal points"),
                (NORTH, "path: [[0 m, 0 m]]", "wall-n-01.path", "at least 2 points"),
                (NORTH, "path: [[[0 m], [0 m]], [4 m, 0 m]]", "wall-n-01.path", "must be text")):
            with self.subTest(new=new[:50]), self.edited("structure.yml", old, new):
                self.one(*words)

    def test_a_stated_area_matches_the_outline(self):
        for area, good in (("12.12 m2", True), ("12.121 m2", False), ("11.88 m2", True), ("11.879 m2", False)):  # 1 %
            with self.subTest(area=area[:20]), self.edited("structure.yml", "area: 12 m2", f"area: {area}"):
                if good:
                    self.fine()
                else:
                    self.one("rm-kitchen.area", "its outline encloses 12 m2")
        self.edit("structure.yml", SQUARE, "[[0 m, 0 m], [1 m, 0 m], [1 m, 1 m], [0 m, 1 m]]")
        self.edit("structure.yml", "bounds: [rm-kitchen, rm-living]", "bounds: [rm-living]")  # the room no longer reaches them
        self.edit("structure.yml", "bounds: [rm-kitchen, rm-bedroom]", "bounds: [rm-bedroom]")
        self.edit("structure.yml", "area: 12 m2", "area: 1.05 m2")  # of a small room 0.05 m2 is more
        self.fine()
        self.edit("structure.yml", "area: 1.05 m2", "area: 1.051 m2")
        self.one("rm-kitchen.area")
        self.edit("structure.yml", "    area: 1.051 m2\n", "")
        self.fine()

    def test_coordinates_may_be_negative(self):
        self.edit("structure.yml", SQUARE, "[[0 m, -0.2 m], [4 m, -0.2 m], [4 m, 2.8 m], [0 m, 2.8 m]]")
        self.fine()

    def test_a_wall_bounds_only_rooms_of_its_own_level(self):
        self.edit("structure.yml", "levels:\n", "levels:\n  - {id: lv-2, building: bld-main, elevation: 3 m}\n")
        self.edit("structure.yml", "  - id: wall-n-01\n    level: lv-1\n", "  - id: wall-n-01\n    level: lv-2\n")
        self.has("wall-n-01.bounds", "'rm-kitchen' is on level 'lv-1', the wall is on 'lv-2'")


class Pieces(unittest.TestCase):
    def test_a_piece_is_cut_across_then_turned_and_put_in_its_place(self):
        side = geometry.section(0.4, 0.2)
        self.assertEqual(side, [(-0.2, -0.1), (0.2, -0.1), (0.2, 0.1), (-0.2, 0.1)])
        self.assertEqual(geometry.placed(side, {"at": ["1 m", "2 m"]}), [(0.8, 1.9), (1.2, 1.9), (1.2, 2.1), (0.8, 2.1)])
        turned = geometry.placed(side, {"at": ["1 m", "2 m"], "rotation": "90 deg"})
        for got, wanted in zip(turned, [(1.1, 1.8), (1.1, 2.2), (0.9, 2.2), (0.9, 1.8)], strict=True):
            self.assertAlmostEqual(math.dist(got, wanted), 0, places=9)
        ellipse = geometry.section(0.4, 0.2, "round")
        self.assertEqual((len(ellipse), ellipse[0], max(y for _, y in ellipse)), (32, (0.2, 0.0), 0.1))


class Openings(HouseCase):
    def beside(self, *rows):
        self.edit("structure.yml", "zones:\n", "".join(f"  - {{wall: wall-n-01, form: passage, head: 2.1 m, {row}}}\n" for row in rows) + "zones:\n")

    def test_it_fits_its_wall_to_the_millimetre(self):
        for old, new, *words in (
                ("offset: 1 m", "offset: 2.801 m"), ("offset: 1 m", "offset: 2.802 m", "runs past the end of wall-n-01 (4.000 m long"),
                ("offset: 1 m", f"offset: {'9' * 22} m", "runs past the end"), ("head: 2.1 m", "head: 2.4 m"), ("head: 2.1 m", "head: tall", "not a quantity"),
                ("head: 2.1 m", "head: 2.5 m", "op-n-window.head 2.5 m is above the height of wall-n-01 (2.4 m)"),
                ("sill: 0.9 m\n    head: 2.1 m", "sill: 0.9 m\n    head: 0.9 m", "op-n-window.head must be above sill"),
                ("sill: 0.9 m", "sill: -1 m", "op-n-window.sill", "outside min"), ("wall: wall-n-01", "wall: rm-kitchen", "not a wall- id"),
                (NORTH, "path: [[0 m, 0 m], [1.5 m, 0 m], [1.5 m, 3 m]]", "runs across a bend of wall-n-01")):
            with self.subTest(new=new[:40]), self.edited("structure.yml", "    bounds: [rm-kitchen]\n", ""), self.edited("structure.yml", old, new):
                if words:
                    self.has("op-n-window", *words)
                    self.assertEqual(len([p for p in self.problems() if "op-n-window" in p or "stopped" in p]), 1)
                else:
                    self.fine()
        self.edit("structure.yml", f"    {NORTH}\n", "")
        self.edit("structure.yml", "offset: 1 m", "offset: 30 m")  # nobody knows how long the wall is
        self.fine()

    def test_openings_may_touch_but_not_overlap(self):
        self.beside("id: op-next, offset: 2.2 m, width: 0.9 m")  # the window ends there
        self.fine()
        self.edit("structure.yml", "offset: 2.2 m", "offset: 2.1 m")
        self.one("op-next overlaps op-n-window on wall-n-01")
        self.edit("structure.yml", "offset: 2.1 m", "offset: 2.2 m")
        self.beside("id: op-last, offset: 3 m, width: 0.5 m")
        self.one("op-last overlaps op-next on wall-n-01")

    def test_one_may_stand_above_another(self):
        self.edit("structure.yml", "    height: 2.4 m\n    path: [[0 m, 0 m], [4 m, 0 m]]\n", "    height: 4 m\n    path: [[0 m, 0 m], [4 m, 0 m]]\n")
        above = "id: op-transom, wall: wall-n-01, form: window, offset: 2.4 m, width: 1.1 m"
        others = ("id: op-door, wall: wall-n-01, form: door, offset: 2.5 m, width: 0.9 m, head: 2.1 m",
                  "id: op-gable, wall: wall-n-01, form: window, offset: 1.2 m, width: 0.8 m, sill: 2.7 m, head: 3.5 m")
        self.more("openings", f"{above}, sill: 2.1 m, head: 2.6 m", *others)  # op-gable is over the kitchen window
        self.fine()
        m = Model(gltf.render(self.house, KINDS))
        self.assertAlmostEqual(m.volume("wall-n-01"), 0.14 * (4.14 * 4 - 1.2 * 1.2 - 0.9 * 2.1 - 1.1 * 0.5 - 0.8 * 0.8), places=4)
        drawn = self.svg()
        self.assertLess(drawn.index('"op-transom"'), drawn.index('"op-door"'))  # the lower one is on top
        for sill in ("sill: 2.09 m, ", ""):  # left out, it is on the floor
            self.more("openings", f"{above}, {sill}head: 2.6 m", *others)
            self.one("op-door overlaps op-transom on wall-n-01")

    def test_one_of_which_a_height_is_not_known_is_reported_once(self):
        self.beside("id: op-next, offset: 1.5 m, width: 0.9 m, sill: low", "id: op-last, offset: 1.5 m, width: 0.2 m, sill: 1 m")
        self.assertEqual(len([p for p in self.problems() if "op-next" in p]), 1)
        self.has("op-last overlaps op-n-window")

    def test_a_long_opening_hides_nothing_behind_a_short_one(self):
        self.edit("structure.yml", "offset: 1 m\n    width: 1.2 m", "offset: 3.6 m\n    width: 0.2 m")
        self.beside("id: op-a, offset: 0 m, width: 3 m", "id: op-b, offset: 1 m, width: 0.2 m", "id: op-c, offset: 2.9 m, width: 0.2 m")
        self.has("op-b overlaps op-a")
        self.has("op-c overlaps op-a")

    def test_one_may_take_the_place_of_one_that_goes(self):
        new = ("openings", "id: op-next, wall: wall-n-01, form: window, offset: 1 m, width: 0.9 m, sill: 0.9 m, head: 2.1 m")
        with self.assertRaisesRegex(states.StateError, "op-next overlaps op-n-window"):
            self.state(new)
        self.state("op-n-window", new)

    def test_a_wall_is_examined_once_however_many_openings_it_has(self):
        wall = {"path": [["0 m", "0 m"], ["50 m", "0 m"]], "height": "3 m"}
        openings = {f"op{i:02}": ("openings", {"wall": "w", "offset": f"{2 * i} m", "width": "1 m", "head": "2 m"}, "f") for i in range(20)}
        with mock.patch.object(geometry, "curved_length", wraps=geometry.curved_length) as examined:
            checks.run({"w": ("walls", wall, "f"), **openings}, lambda *a: self.fail(a), KINDS)
        self.assertEqual(examined.call_count, 1)
