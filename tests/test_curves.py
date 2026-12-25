"""Curved walls: the arc geometry, the field checks, the length along the arc and openings that fit it."""

import math
import sys
import time
import unittest
from fractions import Fraction
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from test_schema import KINDS, HouseCase  # noqa: E402

import xml.etree.ElementTree as ET  # noqa: E402

from tools.house import export, geometry, plan, query  # noqa: E402

CHORD = [(Fraction(0), Fraction(0)), (Fraction(4), Fraction(0))]
WALL = "    path: [[0 m, 0 m], [4 m, 0 m]]\n"  # wall-n-01, with the kitchen window at offset 1 m, 1.2 m wide
HALF = "    path: [[0 m, 0 m], [4 m, 0 m]]\n    bulges: [2 m]\n"  # a half circle, 2 m radius, 2 pi m long


class Arcs(unittest.TestCase):
    def test_a_half_circle_is_pi_r_long_and_a_shallow_arc_matches_the_formulas(self):
        self.assertAlmostEqual(geometry.arc_length(*CHORD, Fraction(2)), 2 * math.pi, places=12)
        s, c = 0.5, 4.0
        r = (c * c / 4 + s * s) / (2 * s)
        self.assertAlmostEqual(geometry.arc_length(*CHORD, Fraction(1, 2)), 2 * r * math.asin(c / (2 * r)), places=12)

    def test_a_straight_segment_is_its_chord(self):
        self.assertEqual(geometry.arc_length(*CHORD, Fraction(0)), 4.0)
        self.assertEqual(geometry.curved_length(CHORD, None), 4.0)
        self.assertEqual(geometry.flatten(CHORD, [Fraction(0)]), CHORD)

    def test_flattened_points_lie_on_the_circle_on_the_side_of_the_sign(self):
        for sign in (1, -1):
            flat = geometry.flatten(CHORD, [Fraction(sign * 3, 2)])
            r = (4 + 2.25) / 3  # (c^2/4 + s^2) / 2s
            centre = (2.0, sign * (r - 1.5))  # the peak is at y = -sign * 1.5, the centre a radius beyond it
            self.assertEqual((flat[0], flat[-1]), (CHORD[0], CHORD[1]))  # the ends are the original points
            for x, y in flat[1:-1]:
                self.assertAlmostEqual(math.hypot(x - centre[0], y - centre[1]), r, places=9)
                self.assertLess(y * sign, 0)  # a positive bulge bows up the page (negative y), a negative one down
            self.assertAlmostEqual(max(abs(y) for _, y in flat), 1.5, delta=0.01)

    def test_the_flat_path_is_nearly_as_long_as_the_arc_and_never_longer(self):
        for s in (Fraction(1, 10), Fraction(1), Fraction(2)):
            flat = geometry.length(geometry.flatten(CHORD, [s]))
            arc = geometry.arc_length(*CHORD, s)
            self.assertLessEqual(flat, arc)
            self.assertGreater(flat, arc * (1 - 5e-4))

    def test_a_curve_over_half_the_chord_or_too_many_curves_are_problems(self):
        self.assertIsNone(geometry.curve_problem(CHORD, [Fraction(2)]))
        self.assertIn("at most half the chord", geometry.curve_problem(CHORD, [Fraction(21, 10)]))
        self.assertIn("under 1 mm", geometry.curve_problem(CHORD, [Fraction(1, 10**6)]))
        self.assertIsNone(geometry.curve_problem(CHORD, [Fraction(1, 1000)]))
        many = [(Fraction(i), Fraction(0)) for i in range(11)]
        self.assertIn("at most 8", geometry.curve_problem(many, [Fraction(1, 10)] * 10))
        self.assertIsNone(geometry.curve_problem(many, [Fraction(1, 10)] * 8 + [Fraction(0)] * 2))

    def test_a_bend_beside_a_curve_counts_even_when_the_chords_run_straight(self):
        line = [(Fraction(i), Fraction(0)) for i in range(3)]
        self.assertFalse(geometry.corner_between(line, 0.5, 1.5))
        self.assertTrue(geometry.corner_between(line, 0.5, 1.5, sagittas=[Fraction(1, 10), Fraction(0)]))

    def test_the_true_arc_is_checked_not_only_its_flattened_pieces(self):
        F = Fraction
        # a 4 m chord bowing 1 m (19 pieces, none at the apex) against a segment 2 mm inside the true apex
        near = [(F(0), F(0)), (F(4), F(0)), (F(4), F(-998, 1000)), (F(0), F(-998, 1000))]
        self.assertIsNone(geometry.polyline_problem(geometry.flatten(near, [F(1), F(0), F(0)])))
        self.assertTrue(geometry.curves_cross(near, [F(1), F(0), F(0)]))
        self.assertIn("arc", geometry.curve_clash(near, [F(1), F(0), F(0)]))
        # a segment leaving the end of an arc into the circle
        into = [(F(0), F(0)), (F(4), F(0)), (F(399, 100), F(-3, 10))]
        self.assertTrue(geometry.curves_cross(into, [F(2), F(0)]))
        self.assertFalse(geometry.curves_cross(into, [F(0), F(0)]))
        away = [(F(0), F(0)), (F(4), F(0)), (F(5), F(1))]
        self.assertFalse(geometry.curves_cross(away, [F(2), F(0)]))

    def test_a_segment_leaving_an_arc_straight_back_is_a_spike_but_one_going_on_is_not(self):
        F = Fraction
        for s in (F(1, 2), F(-1, 2), F(2)):  # a shallow arc either way and a half circle
            a, b = (F(0), F(0)), (F(3), F(0))
            _, _, _, first, sweep = geometry._circle(a, b, s)
            ux, uy = geometry._heading((a, b, geometry._circle(a, b, s)), True)
            for sign, spike in ((1, False), (-1, True)):
                c = (b[0] + F(sign * 2 * ux), b[1] + F(sign * 2 * uy))
                self.assertEqual(geometry.curves_cross([a, b, c], [s, F(0)]), spike, (s, sign))
        # an S of two arcs on one line meets smoothly: not a spike
        self.assertFalse(geometry.curves_cross([(F(0), F(0)), (F(4), F(0)), (F(8), F(0))], [F(-1), F(1)]))

    def test_two_arcs_cross_or_not(self):
        F = Fraction
        path = [(F(0), F(0)), (F(4), F(0)), (F(4), F(1)), (F(0), F(1))]
        self.assertTrue(geometry.curves_cross(path, [F(-1), F(0), F(-1)]))  # both bow into the gap between them
        self.assertFalse(geometry.curves_cross(path, [F(-1), F(0), F(1)]))  # one into the gap, one away
        self.assertFalse(geometry.curves_cross(path, [F(1), F(0), F(1)]))  # both bow away from the gap

    def test_a_zero_length_curve_is_an_error_not_a_crash(self):
        z = (Fraction(0), Fraction(0))
        with self.assertRaises(geometry.GeometryError):
            geometry.arc_length(z, z, Fraction(1))
        self.assertIsNone(geometry.curve_problem(CHORD, [Fraction(0)]))
        self.assertIn("at most half", geometry.curve_problem(CHORD, [Fraction(10**400)]))


class Walls(HouseCase):
    def curve(self, text, new=None):
        self.edit("structure.yml", *((WALL, text) if new is None else (text, new)))

    def test_a_curved_wall_is_fine_and_its_window_is_measured_along_the_arc(self):
        self.curve(HALF)
        self.assertEqual(self.problems(), [])
        self.edit("structure.yml", "    offset: 1 m\n    width: 1.2 m", "    offset: 5 m\n    width: 1.2 m")
        self.assertEqual(self.problems(), [])  # 6.2 m of 6.28 m
        self.edit("structure.yml", "    offset: 5 m\n    width: 1.2 m", "    offset: 5.2 m\n    width: 1.2 m")
        self.has("op-n-window", "runs past the end of wall-n-01", "6.283 m long")

    def test_without_the_curve_the_same_window_does_not_fit(self):
        self.edit("structure.yml", "    offset: 1 m\n    width: 1.2 m", "    offset: 5 m\n    width: 1.2 m")
        self.has("op-n-window", "runs past the end")

    def test_bulges_need_one_length_per_segment_a_path_and_a_fit(self):
        self.curve(WALL + "    bulges: [1 m, 1 m]\n")
        self.has("wall-n-01.bulges", "one length per segment of the path (1)")
        self.curve(WALL + "    bulges: [1 m, 1 m]\n", WALL + "    bulges: [2.1 m]\n")
        self.has("wall-n-01.bulges", "at most half the chord")
        self.curve(WALL + "    bulges: [2.1 m]\n", WALL + "    bulges: [wide]\n")
        self.has("wall-n-01.bulges")
        self.edit("structure.yml", "    path: [[0 m, 0 m], [4 m, 0 m]]\n    bulges: [wide]\n", "    bulges: [1 m]\n")
        self.has("wall-n-01.bulges", "needs a `path`")

    def test_curves_may_not_cross_each_other(self):
        self.curve("    path: [[0 m, 0 m], [4 m, 0 m], [4 m, 3 m], [0 m, 3 m]]\n    bulges: [-2 m, 0 m, -2 m]\n")
        self.has("wall-n-01.bulges", "curves", "touches itself")
        self.curve("    path: [[0 m, 0 m], [4 m, 0 m], [4 m, 3 m], [0 m, 3 m]]\n    bulges: [-2 m, 0 m, -2 m]\n",
                   "    path: [[0 m, 0 m], [4 m, 0 m], [4 m, 3 m], [0 m, 3 m]]\n    bulges: [-1 m, 0 m, 1 m]\n")
        self.assertEqual([p for p in self.problems() if "bulges" in p], [])

    def test_a_wall_that_leaves_its_arc_straight_back_is_refused(self):
        self.curve("    path: [[0 m, 0 m], [4 m, 0 m], [4 m, -1 m]]\n    bulges: [2 m, 0 m]\n")
        self.has("wall-n-01.bulges", "folds back")

    def test_an_opening_may_not_run_across_a_vertex_beside_a_curve(self):
        self.curve("    path: [[0 m, 0 m], [2 m, 0 m], [4 m, 0 m]]\n    bulges: [0.2 m, 0 m]\n")
        self.has("op-n-window", "runs across a bend of wall-n-01")
        self.curve("    path: [[0 m, 0 m], [2 m, 0 m], [4 m, 0 m]]\n    bulges: [0.2 m, 0 m]\n",
                   "    path: [[0 m, 0 m], [2 m, 0 m], [4 m, 0 m]]\n")
        self.assertEqual(self.problems(), [])

    def test_the_exported_length_runs_along_the_arc(self):
        self.curve(HALF)
        derived = export.build(self.house, KINDS)["derived"]["wall-n-01"]["length"]
        self.assertAlmostEqual(derived["si"], 2 * math.pi, places=9)
        wall = next(w for w in export.build(self.house, KINDS)["elements"]["walls"] if w["id"] == "wall-n-01")
        self.assertEqual([b["text"] for b in wall["bulges"]], ["2 m"])  # as written, like the path

    def test_a_bad_curve_gives_no_length_and_no_crash(self):
        self.curve(WALL + "    bulges: [3 m]\n")
        self.assertNotIn("wall-n-01", export.build(self.house, KINDS)["derived"])
        self.curve(WALL + "    bulges: [3 m]\n", WALL + "    bulges: [wide]\n")
        self.assertNotIn("wall-n-01", export.build(self.house, KINDS)["derived"])


class Drawing(HouseCase):
    def wall(self, root, eid):
        return next(e for e in root.iter() if e.get("id") == eid)

    def test_a_curved_wall_is_drawn_as_its_arc_and_a_straight_one_is_unchanged(self):
        before = ET.fromstring(plan.render(self.house, "Example cottage", KINDS))
        self.edit("structure.yml", WALL, HALF)
        root = ET.fromstring(plan.render(self.house, "Example cottage", KINDS))
        pts = [tuple(map(float, p.split(","))) for p in self.wall(root, "wall-n-01").get("points").split()]
        self.assertGreater(len(pts), 30)
        self.assertEqual((pts[0], pts[-1]), ((0.0, 0.0), (4000.0, 0.0)))
        for x, y in pts:
            self.assertAlmostEqual(math.hypot(x - 2000, y), 2000, delta=0.5)
        self.assertLess(min(y for _, y in pts), -1990)  # a positive bulge bows up the page
        self.assertEqual(self.wall(root, "wall-n-02").get("points"), self.wall(before, "wall-n-02").get("points"))

    def test_an_opening_on_a_curved_wall_sits_on_the_arc_at_its_offset_along_it(self):
        self.edit("structure.yml", WALL, HALF)
        self.edit("structure.yml", "    offset: 1 m\n    width: 1.2 m", "    offset: 4 m\n    width: 1.2 m")
        root = ET.fromstring(plan.render(self.house, "Example cottage", KINDS))
        line = next(e for e in self.wall(root, "op-n-window").iter() if e.tag.endswith("polyline"))
        pts = [tuple(map(float, p.split(","))) for p in line.get("points").split()]
        for x, y in pts:  # the white gap line runs on the centreline
            self.assertAlmostEqual(math.hypot(x - 2000, y), 2000, delta=0.5)
        angle = math.atan2(-pts[0][1], pts[0][0] - 2000)  # 4 m along a 2 m radius arc is 2 rad from the start
        self.assertAlmostEqual(angle, math.pi - 2.0, places=3)

    def test_the_lines_across_an_opening_follow_the_arc_and_zero_bulges_change_nothing(self):
        straight = plan.render(self.house, "Example cottage", KINDS)
        self.edit("structure.yml", WALL, WALL + "    bulges: [0 m]\n")
        self.assertEqual(plan.render(self.house, "Example cottage", KINDS), straight)
        self.edit("structure.yml", WALL + "    bulges: [0 m]\n", HALF)
        root = ET.fromstring(plan.render(self.house, "Example cottage", KINDS))
        lines = [e for e in self.wall(root, "op-n-window").iter() if e.tag.endswith("polyline")]
        self.assertEqual(len(lines), 4)  # the gap and three panes
        for e in lines:
            self.assertEqual(len(e.get("points").split()), plan.OPENING_STEPS + 1)

    def test_a_jamb_at_the_start_of_a_curve_is_square_to_the_opening(self):
        bay = {"path": [["4 m", "0 m"], ["5 m", "0 m"], ["7.4 m", "0 m"]], "bulges": ["0 m", "0.4 m"], "thickness": "140 mm"}
        frames = plan._across({"offset": "0.2 m", "width": "0.8 m"}, bay)[0]
        self.assertEqual([tuple(round(v, 6) for v in f[2:]) for f in (frames[0], frames[-1])], [(1, 0), (1, 0)])

    def test_drawing_and_furniture_stay_fast_with_many_arcs(self):
        n = 120
        path = ", ".join(f"[{i * Fraction(1, 2)} m, {(i % 2) * Fraction(1, 5)} m]" for i in range(n))
        self.edit("structure.yml", WALL, f"    path: [{path}]\n    bulges: [{', '.join(['0.01 m' if i < 8 else '0 m' for i in range(n - 1)])}]\n")
        start = time.monotonic()
        plan.render(self.house, "Example cottage", KINDS)
        self.problems()
        self.assertLess(time.monotonic() - start, 10)

    def test_a_curved_wall_boxes_follow_the_arc_for_furniture(self):
        wall = "    path: [[-3 m, 0 m], [0 m, 0 m]]\n"
        self.edit("structure.yml", wall, wall + "    bulges: [0.2 m]\n")  # bows up the page, away from the desk
        self.assertEqual(self.problems(), [])
        self.edit("structure.yml", "bulges: [0.2 m]", "bulges: [-0.2 m]")  # bows into the room: the desk's back now crosses it
        self.has("fur-desk crosses the face of 'wall-n-03'")


class ExampleBay(HouseCase):
    """The bay of the example house: wall-n-02 with an arc of 2 m radius between two straight pieces, a window in it."""

    def test_the_outline_of_the_living_room_follows_the_wall_round_the_bay(self):
        living = query.index(self.house)["rm-living"]["data"]
        bay = [(float(x), float(y)) for x, y in geometry.points(living["outline"], 3, "polygon") if y < 0]
        self.assertEqual(len(bay), 5)
        for x, y in bay:
            self.assertAlmostEqual(math.hypot(x - 6.2, y - 1.6), 2, delta=0.001)

    def test_its_length_and_its_window_run_along_the_arc(self):
        derived = export.build(self.house, KINDS)["derived"]["wall-n-02"]["length"]["si"]
        self.assertAlmostEqual(derived, 1 + 4 * math.asin(0.6) + 1.1, places=9)
        root = ET.fromstring(plan.render(self.house, "Example cottage", KINDS))
        window = next(e for e in root.iter() if e.get("id") == "op-bay-window")
        gap = next(e for e in window.iter() if e.tag.endswith("polyline"))
        pts = [tuple(float(v) / 1000 for v in p.split(",")) for p in gap.get("points").split()]
        for (x, y), along in ((pts[0], 0.49), (pts[-1], 2.09)):
            turn = along / 2 - math.asin(0.6)  # from the middle of the bay
            self.assertAlmostEqual(math.dist((x, y), (6.2 + 2 * math.sin(turn), 1.6 - 2 * math.cos(turn))), 0, delta=0.001)


if __name__ == "__main__":
    unittest.main()
