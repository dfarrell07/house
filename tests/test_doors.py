"""Doors: which jamb and side a door may name, its swing on the plan and in the model, and how far it opens."""

import math
import random
import sys
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from test_schema import KINDS, HouseCase  # noqa: E402

from tools.house import doors, export, geometry, plan, walls  # noqa: E402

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
            hung = doors.hang(door, *walls.line(wall))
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
        self.assertIsNone(doors.hang(door, *walls.line(wall)))
        self.assertIsNotNone(doors.hang({**door, "swing": "left"}, *walls.line(wall)))


def meets(hung, shape, degrees):
    """Whether the leaf at an angle up to 89.8 shares a point with a polygon: every edge, then the inside against the leaf's middle."""
    (hx, hy), along, out, length = hung
    c, s = math.cos(math.radians(degrees)), math.sin(math.radians(degrees))
    way = [along[i] * c + out[i] * s for i in (0, 1)]
    a, b, middle = ((hx + way[0] * r, hy + way[1] * r) for r in (0.001 / c, length - 0.001, length / 2))
    return (any(geometry.segments_meet(a, b, p, q) for p, q in zip(shape, shape[1:] + shape[:1], strict=True))
            or geometry.locate(middle, shape) == "in")


class Turn(unittest.TestCase):
    HUNG = ((0.0, 0.0), (1.0, 0.0), (0.0, 1.0), 0.8)  # hinge at the origin, shut along +x, opens toward +y

    def box(self, x1, y1, x2, y2):
        return doors.turn(self.HUNG, [(x1, y1), (x2, y1), (x2, y2), (x1, y2)])

    def test_the_first_contact_is_a_corner_the_circle_or_the_shut_leaf(self):
        self.assertAlmostEqual(self.box(-1, 0.5, 0.3, 1), math.degrees(math.atan2(0.5, 0.3)))  # a corner meets the leaf's side
        self.assertAlmostEqual(self.box(0.5, 0.6, 2, 2), math.degrees(math.asin(0.6 / 0.799)))  # the leaf's end meets an edge
        self.assertEqual(self.box(0.2, 0, 0.4, 0.1), 0)  # stands against the shut door
        self.assertEqual(self.box(-1, -1, 2, 2), 0)  # covers the sweep, no edge in it

    def test_what_only_touches_or_is_out_of_reach_leaves_it_open(self):
        for box in ((0.8, 0, 2, 1), (0.7995, 0, 2, 0.5), (-1, 0, 0, 1), (-1, 0, 0.0005, 1), (0.6, 0.6, 1, 1), (-1, 0.8, 1, 1),
                    (-1, -1, 2, -0.1)):
            self.assertEqual(self.box(*box), 90, box)

    def test_against_a_sweep_of_the_leaf(self):
        rng, blocked = random.Random(7), 0
        for case in range(400):
            a, flip = rng.uniform(0, 2 * math.pi), rng.choice((-1, 1))
            along, out = (math.cos(a), math.sin(a)), (-flip * math.sin(a), flip * math.cos(a))
            hung = ((rng.uniform(-5, 5), rng.uniform(-5, 5)), along, out, rng.uniform(0.5, 1.2))
            cx, cy = (hung[0][i] + rng.uniform(-0.3, 1.3) * along[i] + rng.uniform(0, 1.3) * out[i] for i in (0, 1))
            count = rng.randint(3, 9)  # a star about its centre: concave as often as not
            shape = [(cx + r * math.cos(2 * math.pi * k / count + a), cy + r * math.sin(2 * math.pi * k / count + a))
                     for k in range(count) for r in (rng.uniform(0.05, 0.6),)]
            turn = doors.turn(hung, shape)
            with self.subTest(case=case, turn=turn):
                clear = [turn * k / 60 for k in range(60)] + [turn - 1e-4]
                self.assertFalse(any(meets(hung, shape, t) for t in clear if 0 <= t < min(turn - 1e-6, 89.8)))
                if turn < 89.8:
                    blocked += 1
                    self.assertTrue(meets(hung, shape, turn + 1e-6))
        self.assertGreater(blocked, 150)


class Opens(HouseCase):
    def opens(self, eid="op-office-door"):
        found = export.build(self.house, KINDS)["derived"].get(eid)
        return None if found is None else found["opens"]

    def piece(self, extra, room="rm-office", form="table", at="[-0.77 m, 2.4 m]"):
        self.edit("structure.yml", "products:", f"  - id: fur-test\n    room: {room}\n    form: {form}\n    at: {at}\n{extra}products:")

    def test_the_example_doors_open_fully_and_one_that_does_not_say_has_no_value(self):
        for eid in ("op-front-door", "op-i-door", "op-office-door"):
            self.assertEqual(self.opens(eid), {"si": 90.0, "unit": "deg"})
        self.assertIsNone(self.opens("op-i-passage"))
        self.edit("structure.yml", HUNG, "")
        self.assertIsNone(self.opens())

    def test_a_table_in_the_way_is_shown_not_refused(self):
        self.piece("    width: 0.4 m\n    depth: 0.4 m\n")  # x -0.97 to -0.57, y 2.2 to 2.6; the hinge is at (-0.07, 2.7)
        self.assertEqual(self.problems(), [])
        self.assertEqual(self.opens(), {"si": 45.0, "unit": "deg"})  # its corner is 0.5 m along the shut leaf and 0.5 m out

    def test_what_cannot_be_hit_is_left_out(self):
        size = "    width: 0.4 m\n    depth: 0.4 m\n"
        for extra, kw, blocked in ((size, {"form": "rug"}, False), ("    width: 0.4 m\n", {}, False),
                                   (size + "    base: 2.1 m\n", {}, False), (size + "    base: 2099.5 mm\n", {}, False),
                                   (size + "    base: 2.09 m\n", {}, True),
                                   (size + "    on: fur-rug\n  - id: fur-rug\n    room: rm-office\n    form: rug\n    at: [-0.77 m, 2.4 m]\n"
                                    + size, {}, True),  # how high it stands is unknown
                                   (size, {"at": "[0.5 m, 2.4 m]", "room": "rm-kitchen"}, False)):
            with self.subTest(extra=extra, kw=kw):
                before = (self.house / "spec" / "structure.yml").read_text()
                self.piece(extra, **kw)
                self.assertEqual(self.problems(), [])
                self.assertEqual(self.opens()["si"] < 90, blocked)
                (self.house / "spec" / "structure.yml").write_text(before)

    def test_a_piece_counts_only_while_the_door_is_there(self):
        clean = (self.house / "spec" / "structure.yml").read_text()
        for door in (None, "existing", "new", "demolish"):
            for piece in (None, "existing", "new", "demolish"):
                with self.subTest(door=door, piece=piece):
                    (self.house / "spec" / "structure.yml").write_text(clean)
                    self.piece("    width: 0.4 m\n    depth: 0.4 m\n" + (f"    status: {piece}\n" if piece else ""))
                    self.edit("structure.yml", HUNG, HUNG + (f"    status: {door}\n" if door else ""))
                    self.assertEqual(self.problems(), [])
                    self.assertEqual(self.opens()["si"], 90 if piece == ("new" if door == "demolish" else "demolish") else 45)
        self.edit("structure.yml", HUNG + "    status: demolish\n", HUNG)
        self.edit("structure.yml", "    building: bld-main\n", "    building: bld-main\n    status: demolish\n")  # the door goes with its level
        self.assertEqual(self.opens()["si"], 45)

    def test_a_piece_on_another_level_is_left_out(self):
        self.edit("structure.yml", "rooms:\n",
                  "  - id: lv-2\n    building: bld-main\n    elevation: 3 m\nrooms:\n  - id: rm-loft\n    level: lv-2\n")
        self.piece("    width: 0.4 m\n    depth: 0.4 m\n", room="rm-loft")
        self.assertEqual(self.problems(), [])
        self.assertEqual(self.opens()["si"], 90)


if __name__ == "__main__":
    unittest.main()
