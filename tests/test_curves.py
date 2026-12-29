"""Curved walls: the arc geometry, the field checks, the length along the arc and openings that fit it."""

import math
import unittest
from fractions import Fraction as F

from support import KINDS, HouseCase, points, pts

from tools.house import export, furnishings, geometry, query, walls

CHORD = pts((0, 0), (4, 0))
WALL = "    path: [[0 m, 0 m], [4 m, 0 m]]\n"  # wall-n-01, with the kitchen window at offset 1 m, 1.2 m wide
HALF = WALL + "    bulges: [2 m]\n"  # a half circle, 2 m radius, 2 pi m long
WINDOW = "    offset: 1 m\n    width: 1.2 m"


class Arcs(unittest.TestCase):
    def test_a_half_circle_is_pi_r_long_and_a_shallow_arc_matches_the_formulas(self):
        self.assertAlmostEqual(geometry.arc_length(*CHORD, F(2)), 2 * math.pi, places=12)
        s, c = 0.5, 4.0
        r = (c * c / 4 + s * s) / (2 * s)
        self.assertAlmostEqual(geometry.arc_length(*CHORD, F(1, 2)), 2 * r * math.asin(c / (2 * r)), places=12)

    def test_a_straight_segment_is_its_chord(self):
        self.assertEqual(geometry.arc_length(*CHORD, F(0)), 4.0)
        self.assertEqual(geometry.curved_length(CHORD, None), 4.0)
        self.assertEqual(geometry.flatten(CHORD, [F(0)]), CHORD)

    def test_flattened_points_lie_on_the_circle_on_the_side_of_the_sign(self):
        for sign in (1, -1):
            flat = geometry.flatten(CHORD, [F(sign * 3, 2)])
            r = (4 + 2.25) / 3  # (c^2/4 + s^2) / 2s
            centre = (2.0, sign * (r - 1.5))  # the peak is at y = -sign * 1.5, the centre a radius beyond it
            self.assertEqual((flat[0], flat[-1]), (CHORD[0], CHORD[1]))  # the ends are the original points
            for x, y in flat[1:-1]:
                self.assertAlmostEqual(math.hypot(x - centre[0], y - centre[1]), r, places=9)
                self.assertLess(y * sign, 0)  # a positive bulge bows up the page (negative y), a negative one down
            self.assertAlmostEqual(max(abs(y) for _, y in flat), 1.5, delta=0.01)

    def test_the_flat_path_is_nearly_as_long_as_the_arc_and_never_longer(self):
        for s in (F(1, 10), F(1), F(2)):
            flat = geometry.length(geometry.flatten(CHORD, [s]))
            arc = geometry.arc_length(*CHORD, s)
            self.assertLessEqual(flat, arc)
            self.assertGreater(flat, arc * (1 - 5e-4))

    def test_the_flat_pieces_lie_within_a_few_millimetres_of_an_arc_of_any_size(self):
        for chord, bulge, count in ((10, 0.15, 8), (20, 0.4, 13), (100, 1, 21), (4, 2, 32), (2.4, 0.4, 14), (4, 0.001, 2), (66, 33, 128), (200_000, 100_000, 128)):
            a, b, s = (F(0), F(0)), (F(str(chord)), F(0)), F(str(bulge))
            x, y, radius, *_ = geometry.circle(a, b, s)
            flat = [(float(p), float(q)) for p, q in geometry.flatten([a, b], [s])]
            self.assertEqual(len(flat) - 1, count, (chord, bulge))
            if radius < 34:
                off = max(radius - math.dist((x, y), ((p + u) / 2, (q + v) / 2)) for (p, q), (u, v) in zip(flat, flat[1:], strict=False))
                self.assertLess(off, 0.0025, (chord, bulge))

    def test_a_curve_over_half_the_chord_or_too_many_curves_are_problems(self):
        for bulge, why in ((2, None), (F(21, 10), "at most half the chord"), (-F(21, 10), "at most half the chord"), (10**400, "at most half the chord"),
                           (F(1, 1000), None), (F(1, 1001), "under 1 mm"), (0, None)):
            self.assertRegex(geometry.curve_problem(CHORD, [F(bulge)]) or "None", why or "None")
        many = pts(*((i, 0) for i in range(11)))
        self.assertIn("at most 8", geometry.curve_problem(many, [F(1, 10)] * 9 + [F(0)]))
        self.assertIsNone(geometry.curve_problem(many, [F(1, 10)] * 8 + [F(0)] * 2))

    def test_a_bend_beside_a_curve_counts_even_when_the_chords_run_straight(self):
        line = pts((0, 0), (1, 0), (2, 0))
        self.assertFalse(geometry.corner_between(line, 0.5, 1.5))
        self.assertTrue(geometry.corner_between(line, 0.5, 1.5, sagittas=[F(1, 10), F(0)]))

    def test_the_true_arc_is_checked_not_only_its_flattened_pieces(self):
        # a 4 m chord bowing 1 m (21 pieces, none at the apex) against a segment 2 mm inside the true apex
        near = pts((0, 0), (4, 0), (4, F(-998, 1000)), (0, F(-998, 1000)))
        self.assertIsNone(geometry.polyline_problem(geometry.flatten(near, [F(1), F(0), F(0)])))
        self.assertTrue(geometry.curves_cross(near, [F(1), F(0), F(0)]))
        self.assertIn("arc", geometry.curve_clash(near, [F(1), F(0), F(0)]))
        # a segment leaving the end of an arc into the circle
        into = pts((0, 0), (4, 0), (F(399, 100), F(-3, 10)))
        self.assertTrue(geometry.curves_cross(into, [F(2), F(0)]))
        self.assertFalse(geometry.curves_cross(into, [F(0), F(0)]))
        away = pts((0, 0), (4, 0), (5, 1))
        self.assertFalse(geometry.curves_cross(away, [F(2), F(0)]))

    def test_a_segment_leaving_an_arc_straight_back_is_a_spike_but_one_going_on_is_not(self):
        for s in (F(1, 2), F(-1, 2), F(2)):  # a shallow arc either way and a half circle
            a, b = pts((0, 0), (3, 0))
            ux, uy = geometry.heading((a, b, geometry.circle(a, b, s)), True)
            for sign, spike in ((1, False), (-1, True)):
                c = (b[0] + F(sign * 2 * ux), b[1] + F(sign * 2 * uy))
                self.assertEqual(geometry.curves_cross([a, b, c], [s, F(0)]), spike, (s, sign))
                self.assertEqual(geometry.curves_cross([c, b, a], [F(0), -s]), spike, (s, sign))  # the same path, walked the other way
        # an S of two arcs on one line meets smoothly: not a spike
        self.assertFalse(geometry.curves_cross(pts((0, 0), (4, 0), (8, 0)), [F(-1), F(1)]))

    def test_two_arcs_cross_or_not(self):
        path = pts((0, 0), (4, 0), (4, 1), (0, 1))
        self.assertTrue(geometry.curves_cross(path, [F(-1), F(0), F(-1)]))  # both bow into the gap between them
        self.assertFalse(geometry.curves_cross(path, [F(-1), F(0), F(1)]))  # one into the gap, one away
        self.assertFalse(geometry.curves_cross(path, [F(1), F(0), F(1)]))  # both bow away from the gap

    def test_the_points_where_a_circle_meets_a_circle_or_a_line(self):
        turn, root20 = 0.6 + 0.8j, math.sqrt(20)  # every case is turned and moved, so that no term of the formulas is zero by chance

        def at(z):
            return ((z := z * turn + 1 + 2j).real, z.imag)

        def arc(centre, r, sweep=2 * math.pi):
            return (*at(centre), r, math.atan2(turn.imag, turn.real), sweep)
        big = arc(0, 5)
        for found, wanted in ((geometry.arc_arc_points(big, arc(6, 5)), (3 + 4j, 3 - 4j)), (geometry.arc_arc_points(big, arc(5, root20)), (3 + 4j, 3 - 4j)),
                              (geometry.arc_arc_points(arc(5, root20), big), (3 + 4j, 3 - 4j)),
                              (geometry.arc_arc_points(big, arc(6, 5, math.pi)), (3 + 4j,)),  # its upper half
                              (geometry.arc_arc_points(big, arc(6, 5, -math.pi)), (3 - 4j,)),
                              (geometry.arc_arc_points(big, arc(8, 1)), ()), (geometry.arc_arc_points(big, arc(1, 1)), ()),  # beside it, inside it
                              (geometry.line_arc_points(at(-10 + 3j), at(10 + 3j), big), (-4 + 3j, 4 + 3j)),
                              (geometry.line_arc_points(at(3j), at(10 + 3j), big), (4 + 3j,)), (geometry.line_arc_points(at(-3 + 3j), at(3 + 3j), big), ()),
                              (geometry.line_arc_points(at(-10 + 6j), at(10 + 6j), big), ())):
            want = sorted(at(p) for p in wanted)
            self.assertEqual(len(found), len(want), (found, want))
            for one, two in zip(sorted(found), want, strict=True):
                self.assertLess(math.dist(one, two), 1e-9)

    def test_two_arcs_round_one_centre(self):
        quarter = F(2 - math.sqrt(2))  # a quarter of a circle of 2 m radius bows this far
        for path, bulges, meet in ((((-2, 0), (2, 0), (-2, 0)), [F(2), F(2)], True),  # a whole circle comes back to its start
                                   (((-2, 0), (0, -2), (2, 0)), [quarter, quarter], False),  # two quarters
                                   (((-3, 0), (3, 0), (2, 0), (-2, 0)), [F(3), F(0), F(-2)], False)):  # a horseshoe
            self.assertEqual(geometry.curves_cross(pts(*path), bulges), meet, path)

    def test_a_curve_without_a_chord_is_an_error_not_a_crash(self):
        with self.assertRaisesRegex(geometry.GeometryError, "no length"):
            geometry.arc_length(CHORD[0], CHORD[0], F(1))


class Walls(HouseCase):
    def test_a_window_is_measured_along_the_arc(self):
        for wall, offset, words in ((HALF, "1 m", ()), (HALF, "5 m", ()), (HALF, "5.2 m", ("runs past the end of wall-n-01", "6.283 m long")),
                                    (WALL, "5 m", ("runs past the end", "4.000 m long"))):
            with self.subTest(offset=offset), self.edited("structure.yml", WALL, wall):
                self.edit("structure.yml", WINDOW, f"    offset: {offset}\n    width: 1.2 m")
                if words:
                    self.one("op-n-window", *words)
                else:
                    self.fine()

    def test_bulges_fit_the_path(self):
        three = "    path: [[0 m, 0 m], [4 m, 0 m], [4 m, 3 m], [0 m, 3 m]]\n"
        for wall, why in ((WALL + "    bulges: [1 m, 1 m]\n", "one length per segment of the path (1)"), (WALL + "    bulges: 1\n", "must be a list"),
                          (WALL + "    bulges: [2.1 m]\n", "at most half the chord"),
                          (WALL + "    bulges: [wide]\n", "not a quantity"), ("    bulges: [1 m]\n", "needs a `path`"),
                          (three + "    bulges: [-2 m, 0 m, -2 m]\n", "curves: crosses or touches itself"),
                          (three + "    bulges: [-1 m, 0 m, 1 m]\n", None),
                          ("    path: [[0 m, 0 m], [4 m, 0 m], [4 m, -1 m]]\n    bulges: [2 m, 0 m]\n", "folds back")):
            with self.subTest(wall=wall), self.edited("structure.yml", WALL, wall):
                found = [p for p in self.problems() if "wall-n-01.bulges" in p]
                self.assertTrue(any(why in p for p in found) if why else not found, found)

    def test_an_opening_may_not_run_across_a_vertex_beside_a_curve(self):
        straight = "    path: [[0 m, 0 m], [2 m, 0 m], [4 m, 0 m]]\n"
        with self.edited("structure.yml", WALL, straight):
            self.fine()
        self.edit("structure.yml", WALL, straight + "    bulges: [0.2 m, 0 m]\n")
        self.one("op-n-window", "runs across a bend of wall-n-01")

    def test_the_exported_length_runs_along_the_arc(self):
        self.edit("structure.yml", WALL, HALF)
        got = export.build(self.house, KINDS)
        self.assertAlmostEqual(got["derived"]["wall-n-01"]["length"]["si"], 2 * math.pi, places=9)
        wall = next(w for w in got["elements"]["walls"] if w["id"] == "wall-n-01")
        self.assertEqual([b["text"] for b in wall["bulges"]], ["2 m"])  # as written, like the path

    def test_the_plan_draws_the_arc_and_the_opening_at_its_offset_along_it(self):
        before = self.drawn()[1]
        self.edit("structure.yml", WALL, HALF)
        self.edit("structure.yml", WINDOW, "    offset: 4 m\n    width: 1.2 m")
        _, by_id = self.drawn()
        wall, gap = ([(x / 1000, y / 1000) for x, y in points(e)] for e in (by_id["wall-n-01"], by_id["op-n-window"][0]))
        self.assertEqual((wall[0], wall[-1]), ((0, 0), (4, 0)))
        for x, y in wall + gap:  # the white gap runs on the centreline
            self.assertAlmostEqual(math.hypot(x - 2, y), 2, delta=0.0005)
        self.assertLess(min(y for _, y in wall), -1.99)  # a positive bulge bows up the page
        self.assertAlmostEqual(math.atan2(-gap[0][1], gap[0][0] - 2), math.pi - 2, places=3)  # 4 m along an arc of 2 m radius is 2 rad
        self.assertEqual(by_id["wall-n-02"].get("points"), before["wall-n-02"].get("points"))

    def test_the_lines_across_an_opening_follow_the_arc_and_zero_bulges_change_nothing(self):
        straight = self.svg()
        self.edit("structure.yml", WALL, WALL + "    bulges: [0 m]\n")
        self.assertEqual(self.svg(), straight)
        self.edit("structure.yml", WALL + "    bulges: [0 m]\n", HALF)
        lines = [e.get("d").split()[1].split(",")[0] for e in self.drawn()[1]["op-n-window"] if e.get("d")]
        self.assertEqual(lines, ["A2000", "A2070", "A2000", "A1930"])  # the gap and three panes

    def test_a_jamb_at_the_start_of_a_curve_is_square_to_the_opening(self):
        bay = {"path": [["4 m", "0 m"], ["5 m", "0 m"], ["7.4 m", "0 m"]], "bulges": ["0 m", "0.4 m"], "thickness": "140 mm"}
        for past in ("0.8 m", "0.8009 m"):  # as far as the checks allow an opening to run past the bend
            gap = walls.gap({"offset": "0.2 m", "width": past}, walls.line(bay)[0])
            self.assertEqual([(p.a, p.b, p.v) for p in gap], [((4.2, 0), (5, 0), (1, 0))])

    def test_a_curved_wall_boxes_follow_the_arc_for_furniture(self):
        wall = "    path: [[-3 m, 0 m], [0 m, 0 m]]\n"
        self.edit("structure.yml", wall, wall + "    bulges: [0.2 m]\n")  # bows up the page, away from the desk
        self.fine()
        self.edit("structure.yml", "bulges: [0.2 m]", "bulges: [-0.2 m]")  # bows into the room: the desk's back now crosses it
        self.has("fur-desk crosses the face of 'wall-n-03'")

    def test_furniture_is_held_against_the_true_face_of_a_gently_bent_wall(self):
        wall = {"path": [["0 m", "0 m"], ["10 m", "0 m"]], "bulges": ["0.15 m"], "thickness": "0.14 m"}  # 0.113 m up the page at 2.5 m
        for y, crosses in (("0.22 m", False), ("0.2 m", True), ("-0.403 m", True), ("-0.45 m", False)):  # the back or the front of it
            piece = furnishings.footprint({"at": ["2.5 m", y], "width": "0.4 m", "depth": "0.5 m"}, {})
            self.assertEqual(any(furnishings._overlap_area(piece, box) > 1e-9 for box in furnishings._wall_boxes(wall)), crosses, y)


class ExampleBay(HouseCase):
    """The bay of the example house: wall-n-02 with an arc of 2 m radius between two straight pieces, a window in it."""

    def test_the_outline_of_the_living_room_follows_the_wall_round_the_bay(self):
        living = query.index(self.house)["rm-living"][1]
        bay = [(float(x), float(y)) for x, y in geometry.points(living["outline"], 3, "polygon") if y < 0]
        self.assertEqual(len(bay), 5)
        for x, y in bay:
            self.assertAlmostEqual(math.hypot(x - 6.2, y - 1.6), 2, delta=0.001)

    def test_its_length_and_its_window_run_along_the_arc(self):
        derived = export.build(self.house, KINDS)["derived"]["wall-n-02"]["length"]["si"]
        self.assertAlmostEqual(derived, 1 + 4 * math.asin(0.6) + 1.1, places=9)
        gap = [(x / 1000, y / 1000) for x, y in points(self.drawn()[1]["op-bay-window"][0])]
        for (x, y), along in ((gap[0], 0.49), (gap[-1], 2.09)):
            turn = along / 2 - math.asin(0.6)  # from the middle of the bay
            self.assertAlmostEqual(math.dist((x, y), (6.2 + 2 * math.sin(turn), 1.6 - 2 * math.cos(turn))), 0, delta=0.001)


if __name__ == "__main__":
    unittest.main()
