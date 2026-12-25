"""Doors: which jamb and side a door may name, its swing on the plan and in the model, and how far it opens."""

import math
import sys
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from test_schema import KINDS, HouseCase  # noqa: E402

from tools.house import doors, plan  # noqa: E402

HUNG = "    hinge: start\n    swing: left\n"  # the office door, the only one that swings left


class Fields(HouseCase):
    def test_the_example_doors_are_fine_and_so_is_one_that_says_nothing(self):
        self.assertEqual(self.problems(), [])
        self.edit("structure.yml", HUNG, "")
        self.assertEqual(self.problems(), [])

    def test_one_without_the_other_is_refused(self):
        self.edit("structure.yml", HUNG, "    hinge: start\n")
        self.has("op-office-door: give `hinge`", "together")
        self.edit("structure.yml", "    hinge: start\n  - id: op-office-window", "    swing: left\n  - id: op-office-window")
        self.has("op-office-door: give `hinge`", "together")

    def test_only_a_door_has_them(self):
        self.edit("structure.yml", "    form: passage\n", "    form: passage\n    hinge: end\n    swing: left\n")
        self.has("op-i-passage.hinge: only a door", "this is a passage")
        self.edit("structure.yml", "    hinge: end\n    swing: left\n", "    swing: left\n")
        self.has("op-i-passage.swing: only a door")
        self.assertEqual(len(self.problems()), 1)

    def test_other_words_are_refused_once(self):
        self.edit("structure.yml", HUNG, "    hinge: left\n    swing: left\n")
        self.has("op-office-door.hinge")
        self.assertEqual(len(self.problems()), 1)


class Swing(HouseCase):
    """The office door: wall-w-02 runs up the page at x = 0, the opening from y = 2.7 to 1.9, the wall 140 mm thick."""

    def svg(self):
        return plan.render(self.house, "Example cottage", KINDS)

    def leaf(self, eid="op-office-door"):
        """((hinge, tip) of the open leaf, the path data of its quarter circle, the page box), or None when no swing is drawn."""
        root = ET.fromstring(self.svg())
        group = next(e for e in root.iter() if e.get("id") == eid)
        line = next((e for e in group if e.get("class") == "leaf"), None)
        if line is None:
            return None
        a, b = ((float(line.get(f"x{i}")), float(line.get(f"y{i}"))) for i in (1, 2))
        return (a, b), next(e for e in group if e.get("class") == "swing").get("d"), tuple(map(float, root.get("viewBox").split()))

    def hang(self, hinge, swing):
        self.edit("structure.yml", HUNG, f"    hinge: {hinge}\n    swing: {swing}\n")
        drawn = self.leaf()
        self.edit("structure.yml", f"    hinge: {hinge}\n    swing: {swing}\n  - id: op-office-window", HUNG + "  - id: op-office-window")
        return drawn[:2]

    def test_each_hinge_and_side_from_the_jamb_at_the_wall_face(self):
        self.assertEqual(self.hang("start", "left"), (((-70, 2700), (-870, 2700)), "M-70,1900 A800,800 0 0 0 -870,2700"))
        self.assertEqual(self.hang("end", "left"), (((-70, 1900), (-870, 1900)), "M-70,2700 A800,800 0 0 1 -870,1900"))
        self.assertEqual(self.hang("start", "right"), (((70, 2700), (870, 2700)), "M70,1900 A800,800 0 0 1 870,2700"))
        self.assertEqual(self.hang("end", "right"), (((70, 1900), (870, 1900)), "M70,2700 A800,800 0 0 0 870,1900"))

    def test_a_door_that_does_not_say_is_drawn_as_before(self):
        with_swing = self.svg().splitlines()
        for side in ("left", "right"):
            self.edit("structure.yml", f"    hinge: start\n    swing: {side}\n", "")
        self.assertIsNone(self.leaf())
        self.assertEqual(self.svg().splitlines(), [x for x in with_swing if 'class="leaf"' not in x and 'class="swing"' not in x])

    def test_the_page_grows_to_hold_a_door_that_opens_outward(self):
        _, _, before = self.leaf("op-front-door")
        self.edit("structure.yml", "    width: 0.9 m\n    head: 2.1 m\n    hinge: start\n    swing: right\n",
                  "    width: 0.9 m\n    head: 2.1 m\n    hinge: start\n    swing: left\n")
        (_, tip), _, after = self.leaf("op-front-door")
        self.assertEqual(tip, (7400, 5970))
        self.assertAlmostEqual(after[3] - before[3], 5970 - 5070)  # by as much as the swing passes the outer face of the wall

    def test_reach_holds_the_whole_quarter_circle(self):
        for degrees in range(0, 360, 15):
            a = math.radians(degrees)
            along, out = (math.cos(a), math.sin(a)), (-math.sin(a), math.cos(a))
            points = doors.reach(((1.0, 2.0), along, out, 0.8))
            for k in range(91):
                c, s = 0.8 * math.cos(math.radians(k)), 0.8 * math.sin(math.radians(k))
                for i, at in enumerate((1.0, 2.0)):
                    v = at + along[i] * c + out[i] * s
                    self.assertTrue(min(p[i] for p in points) - 1e-9 <= v <= max(p[i] for p in points) + 1e-9, (degrees, k))

    def test_on_a_curved_wall_the_shut_leaf_joins_the_jambs_at_the_wall_face(self):
        wall = {"path": [["0 m", "0 m"], ["4 m", "0 m"]], "bulges": ["2 m"], "thickness": "140 mm"}  # 2 m about (2, 0), bowing up
        for hinge, swing, radius in (("start", "left", 2.07), ("end", "left", 2.07), ("start", "right", 1.93), ("end", "right", 1.93)):
            door = {"offset": "4 m", "width": "0.8 m", "hinge": hinge, "swing": swing}
            hung = doors.hang(door, wall)
            shut, opened = doors.tips(hung)
            for (x, y), along in ((hung[0], 4 if hinge == "start" else 4.8), (shut, 4.8 if hinge == "start" else 4)):
                angle = math.pi + along / 2
                self.assertAlmostEqual(x, 2 + radius * math.cos(angle), places=9)
                self.assertAlmostEqual(y, radius * math.sin(angle), places=9)
            self.assertAlmostEqual(math.dist(hung[0], opened), 2 * radius * math.sin(0.2), places=9)
            away = math.hypot(opened[0] - 2, opened[1])
            self.assertTrue(away > 2.07 if swing == "left" else away < 1.93, (hinge, swing, away))

    def test_a_bend_tighter_than_the_wall_is_thick_has_no_leaf_inside_it(self):
        wall = {"path": [["0 m", "0 m"], ["100 mm", "0 m"]], "bulges": ["50 mm"], "thickness": "140 mm"}
        door = {"offset": "0 m", "width": "150 mm", "hinge": "start", "swing": "right"}
        self.assertIsNone(doors.hang(door, wall))
        self.assertIsNotNone(doors.hang({**door, "swing": "left"}, wall))


if __name__ == "__main__":
    unittest.main()
