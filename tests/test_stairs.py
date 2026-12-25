"""Stairs: the fit of flights and landings to the path, the checks between levels, the derived rise and going."""

import math
import re
import sys
import unittest
import xml.etree.ElementTree as ET
from fractions import Fraction
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from test_gltf import Model  # noqa: E402
from test_schema import KINDS, SEALED, HouseCase  # noqa: E402

from tools.house import export, geometry, gltf, plan, query, stairs, states  # noqa: E402

UPPER = "  - id: lv-2\n    name: Upper floor\n    building: bld-main\n    elevation: 2.8 m\n"
STRAIGHT = "[[0 m, 0 m], [3 m, 0 m]]"
ELL = "[[0 m, 0 m], [2 m, 0 m], [2 m, 2.2 m]]"  # 0.8 m wide: flights of 1.6 m and 1.8 m either side of the landing
LEVELS = {"lv-1": ("levels", {"elevation": "0 m"}), "lv-2": ("levels", {"elevation": "2.8 m"})}
DOGLEG = "[[0 m, 0 m], [2 m, 0 m], [2 m, 0.8 m], [0 m, 0.8 m]]"  # the two landings are one half landing


def stair(path=STRAIGHT, risers=16, width="0.8 m", **more):
    return {"id": "st-main", "level": "lv-1", "to": "lv-2", "path": [p.split(", ") for p in path[2:-2].split("], [")],
            "width": width, "risers": risers, **more}


def area(poly):
    return geometry.area([(Fraction(x), Fraction(y)) for x, y in poly])


class StairCase(HouseCase):
    """The example house with a small second level and one stair, in the copy only."""

    def setUp(self):
        super().setUp()
        self.edit("structure.yml", "rooms:\n", UPPER + "rooms:\n")

    def stair(self, path=STRAIGHT, risers=16, extra="", width="0.8 m", level="lv-1", to="lv-2"):
        spec = self.house / "spec" / "stairs.yml"
        spec.write_text(f"schema_version: 1\nstairs:\n  - id: st-main\n    level: {level}\n    to: {to}\n    path: {path}\n"
                        f"    width: {width}\n    risers: {risers}\n{extra}")

    def derived(self):
        return {k: v["si"] for k, v in export.build(self.house, KINDS)["derived"].get("st-main", {}).items()}


class Layout(unittest.TestCase):
    def test_a_straight_stair_has_a_riser_at_each_end_and_one_tread_fewer(self):
        _, _, risers, goings = stairs.layout(stair(risers=13))
        self.assertEqual((len(risers), risers[0], risers[-1]), (13, 0.0, 3.0))
        self.assertAlmostEqual(risers[1], 0.25)
        self.assertEqual(goings, [0.25])

    def test_a_landing_is_square_and_lies_between_the_flights(self):
        item = stair(ELL, 17, flights=[8, 9])
        path, width, risers, goings = stairs.layout(item)
        self.assertAlmostEqual(risers[7], 1.6)
        self.assertAlmostEqual(risers[8], 2.4)
        self.assertAlmostEqual(goings[0], 1.6 / 7)
        self.assertAlmostEqual(goings[1], 1.8 / 8)
        landing = stairs.strip(path, width, risers[7], risers[8])
        self.assertEqual(sorted((round(x, 6) + 0.0, round(y, 6) + 0.0) for x, y in landing), [(1.6, -0.4), (1.6, 0.4), (2.4, -0.4), (2.4, 0.4)])

    def test_a_vertex_on_a_straight_run_is_a_landing_too(self):
        path, width, risers, _ = stairs.layout(stair("[[0 m, 0 m], [2 m, 0 m], [4 m, 0 m]]", 16, flights=[8, 8]))
        self.assertAlmostEqual(area(stairs.strip(path, width, risers[7], risers[8])), 0.64)

    def test_no_riser_between_two_landings_makes_one_and_one_riser_parts_them(self):
        path, width, risers, _ = stairs.layout(stair(DOGLEG, 16, flights=[8, 0, 8]))
        self.assertAlmostEqual(area(stairs.strip(path, width, risers[7], risers[8])), 0.8 * 1.6)
        path, width, risers, _ = stairs.layout(stair(DOGLEG, 17, flights=[8, 1, 8]))
        for i in (7, 8):
            self.assertAlmostEqual(area(stairs.strip(path, width, risers[i], risers[i + 1])), 0.64)

    def test_a_lone_riser_at_an_end_starts_or_ends_the_path(self):
        _, _, risers, goings = stairs.layout(stair(ELL, 2, flights=[1, 1]))
        self.assertEqual((risers, goings), ([0.0, 4.2], []))

    def test_at_a_sharp_turn_the_landing_reaches_to_the_inner_corner(self):
        path, width, risers, _ = stairs.layout(stair("[[0 m, 0 m], [3 m, 0 m], [1.5 m, 2.598076 m]]", 16, flights=[8, 8]))
        for i, at in ((7, 3 - 0.4 * 3**0.5), (8, 3 + 0.4 * 3**0.5)):  # a turn of 120 degrees: the width / 2 x tan 60
            self.assertAlmostEqual(risers[i], at, places=5)
        (_, before), (_, after) = (stairs.sections(path, width, risers[i], risers[i])[0] for i in (7, 8))
        self.assertLess(math.dist(before, after), 1e-5)  # the flights meet at that corner and do not overlap


    def blocks(self, *args, **more):
        """The areas of the blocks, each a plain polygon."""
        found = [poly for poly, _, _ in stairs.steps(stair(*args, **more), LEVELS)]
        self.assertEqual([geometry.polygon_problem([(Fraction(x), Fraction(y)) for x, y in p]) for p in found], [None] * len(found))
        return [float(area(p)) for p in found]

    def test_a_lone_riser_at_the_end_is_there_when_the_landing_before_it_is_a_little_short(self):
        self.assertAlmostEqual(self.blocks("[[0 m, 0 m], [2 m, 0 m], [2 m, 0.3995 m]]", 9, flights=[8, 1])[-1], 0.8 * 0.7995, places=3)

    def test_landings_that_overlap_by_rounding_keep_plain_blocks_of_the_size_drawn(self):
        blocks = self.blocks("[[0 m, 0 m], [2 m, 0 m], [2 m, 0.91 m], [0 m, 0.91 m]]", 16, "36 in", flights=[8, 0, 8])
        self.assertAlmostEqual(sum(blocks), 2 * 2.4572 * 0.9144 - 0.9144 * 0.0044, places=2)
        self.blocks("[[0 m, 0 m], [0.3956 m, 0 m], [0.3956 m, 0.3956 m]]", 2, flights=[1, 1])  # short both ways: corners 6 mm apart
        self.assertEqual(len(self.blocks("[[0 m, 0 m], [0.1 m, 0 m]]", 11)), 10)  # the least tread is still one

    def test_a_landing_that_winds_round_is_cut_between_the_inner_corners_of_its_turns(self):
        path = "[[0 m, 0 m], [0.4 m, 0 m], [0.4 m, -1.1 m], [-0.552628 m, -0.55 m], [-0.227628 m, 0.012917 m]]"  # 90, 120 and 90 degrees
        self.assertEqual(len(self.blocks(path, 3, flights=[1, 0, 0, 2])), 4)


class Checks(StairCase):
    def test_straight_and_bent_stairs_pass(self):
        self.stair()
        self.assertEqual(self.problems(), [])
        self.stair(ELL, 17, "    flights: [8, 9]\n")
        self.assertEqual(self.problems(), [])
        self.stair(DOGLEG, 16, "    flights: [8, 0, 8]\n")
        self.assertEqual(self.problems(), [])

    def test_it_climbs_to_a_higher_level_of_any_building(self):
        self.stair(level="lv-2", to="lv-1")
        self.has("st-main.to", "'lv-1' is not higher than 'lv-2'")
        self.stair(to="lv-1")
        self.has("st-main.to", "is not higher")
        self.stair(to="lv-9")
        self.assertEqual(len(self.problems()), 1)  # the reference check's, once
        self.stair()
        self.edit("structure.yml", "levels:\n", "  - id: bld-garage\n    name: Garage\nlevels:\n")
        self.edit("structure.yml", UPPER, UPPER.replace("bld-main", "bld-garage"))
        self.assertEqual(self.problems(), [])

    def test_the_flights_account_for_every_riser(self):
        self.stair(ELL, 17)
        self.has("st-main.flights is missing", "each of the 2 segments")
        for flights, why in (("[17]", "one count per segment of the path (2), got 1"), ("[8, 8]", "adds up to 16 risers, but `risers` is 17"),
                             ("[5551234567, 8]", "adds up to far more, but `risers` is 17"),
                             ("[17, 0]", "a riser in the first and the last flight")):
            self.stair(ELL, 17, f"    flights: {flights}\n")
            self.has("st-main.flights", why)

    def test_landings_and_treads_need_room_on_the_path(self):
        self.stair("[[0 m, 0 m], [2 m, 0 m], [2 m, 0.7 m], [0 m, 0.7 m]]", 16, "    flights: [8, 0, 8]\n")
        self.has("st-main.path", "segment 2 is 0.700 m long, but its landings take 0.800 m")
        self.stair("[[0 m, 0 m], [2 m, 0 m], [2 m, 0.7995 m], [0 m, 0.7995 m]]", 16, "    flights: [8, 0, 8]\n")
        self.assertEqual(self.problems(), [])  # rounding
        for gap, fits in (("0.91 m", True), ("0.9094 m", True), ("0.909 m", False)):  # 36 in is 0.9144 m
            self.stair(f"[[0 m, 0 m], [2 m, 0 m], [2 m, {gap}], [0 m, {gap}]]", 16, "    flights: [8, 0, 8]\n", "36 in")
            self.assertEqual(self.problems() == [], fits, gap)
        self.stair("[[0 m, 0 m], [0.4 m, 0 m], [0.4 m, 3 m]]", 16, "    flights: [2, 14]\n")
        self.has("st-main.path", "segment 1 has 0.000 m", "for 1 treads")

    def test_a_path_that_all_but_folds_back_or_stands_still_is_refused(self):
        self.stair("[[0 m, 0 m], [3 m, 0 m], [0 m, 0.000000000001 m]]", 16, "    flights: [8, 8]\n")
        self.has("st-main.path", "segment 1 is 3.000 m long, but its landings take")
        self.stair("[[0 m, 0 m], [3 m, 0 m], [3.0000000000000000001 m, 0 m]]", 16, "    flights: [8, 8]\n")
        self.has("st-main.path", "segment 2 is 0.000 m long")

    def test_a_count_over_the_maximum_is_refused_and_nothing_is_laid_out(self):
        self.assertEqual(KINDS["stairs"]["fields"]["risers"]["max"], stairs.MAX_RISERS)
        with mock.patch.object(stairs, "layout", wraps=stairs.layout) as layout:
            for extra in ("", "    flights: [1001]\n"):
                self.stair(risers=1001, extra=extra)
                self.assertIn("st-main.risers", self.problems()[0])
                self.assertEqual((len(self.problems()), self.derived()), (1, {}))
            layout.assert_not_called()
            self.stair("[[0 m, 0 m], [30 m, 0 m]]", 1000)
            self.assertEqual(self.problems(), [])
            layout.assert_called()

    def test_a_malformed_field_is_reported_once(self):
        for old, new in (("risers: 16", "risers: 1"), ("risers: 16", "risers: many"), ("width: 0.8 m", "width: 0 m"),
                         ("[3 m, 0 m]", "[0 m, 0 m]"), ("risers: 16", "risers: 16\n    flights: 16"),
                         ("risers: 16", "risers: 16\n    flights: [16.5]")):
            self.stair()
            self.edit("stairs.yml", old, new)
            self.assertEqual(len(self.problems()), 1, (new, self.problems()))
            export.build(self.house, KINDS)


class Derived(StairCase):
    def test_rise_and_the_shallowest_going_in_metres(self):
        self.stair(risers=16)
        self.assertEqual(self.derived(), {"rise": 0.175, "going": 0.2})
        self.stair(ELL, 17, "    flights: [8, 9]\n")
        self.assertAlmostEqual(self.derived()["going"], 1.8 / 8)
        self.stair(ELL, 2, "    flights: [1, 1]\n")
        self.assertEqual(self.derived(), {"rise": 1.4})

    def test_a_state_may_assert_the_rise(self):
        self.stair(risers=16)  # 0.175 m each; the state asks for one riser more
        folder = self.house / "states" / "stair-check"
        (folder / "changes").mkdir(parents=True)
        (folder / "changes" / "cs-risers.yml").write_text(
            "schema_version: 1\nintent: Lower the steps\nrationale: Easier to climb\n"
            "operations:\n  - {op: set, id: st-main, expect: {risers: 16}, to: {risers: 17}}\n")
        for limit, problems in (("170 mm", 0), ("16 cm", 1)):
            (folder / "state.yml").write_text("schema_version: 1\nname: Lower steps\nbase: as-built\nchanges: [cs-risers]\n"
                                              f"checks:\n  - {{id: st-main, derived: rise, is: le, value: {limit}}}\n")
            found = states.validate_states(self.house, KINDS, SEALED)
            self.assertEqual(len(found), problems, found)
        self.assertIn("check 1: check failed: 'st-main'", found[0])


class Drawing(StairCase):
    def drawn(self, level):
        """(class, outline points, how many riser lines, arrow points, the word, its turn and the corners it covers) of the stair."""
        root = ET.fromstring(plan.render(self.house, "Example cottage", KINDS, level=level))
        group = next(e for e in root.iter() if e.get("id") == "st-main")
        shapes = {tag: [e for e in group.iter() if e.tag.endswith("}" + tag)] for tag in ("polygon", "line", "polyline", "text")}

        def pts(e):
            return [tuple(map(float, p.split(","))) for p in e.get("points").split()]

        word = shapes["text"][0]
        x, y, size = (float(word.get(k)) for k in ("x", "y", "font-size"))
        ox, oy, turn = map(float, re.fullmatch(r"translate\((\S+) (\S+)\) rotate\((\S+)\)", group.find("{*}g").get("transform")).groups())
        c, s, long = math.cos(math.radians(turn)), math.sin(math.radians(turn)), 0.7 * size * len(word.text)
        ends = (x, x + long) if word.get("text-anchor") == "start" else (x - long, x)
        corners = [(ox + a * c - b * s, oy + a * s + b * c) for a in ends for b in (y - 0.75 * size, y + 0.22 * size)]
        return (group.get("class"), pts(shapes["polygon"][0]), len(shapes["line"]), pts(shapes["polyline"][0]), word.text, turn, corners)

    def test_up_from_the_foot_and_down_from_the_top(self):
        self.stair("[[5 m, 2 m], [8 m, 2 m]]")
        up, down = self.drawn("lv-1"), self.drawn("lv-2")  # the upper level has nothing else to draw
        self.assertEqual((up[0], down[0], up[4], down[4]), ("stairs up", "stairs down", "up", "down"))
        self.assertEqual(sorted(up[1]), [(5000, 1600), (5000, 2400), (8000, 1600), (8000, 2400)])
        self.assertEqual((up[1], up[2]), (down[1], down[2]))
        self.assertEqual(up[2], 14)  # 16 risers, two of them the ends of the outline
        self.assertEqual((up[3], down[3]), ([(5000, 2000), (8000, 2000)], [(8000, 2000), (5000, 2000)]))
        self.assertLess(max(x for x, _ in up[6]), 6000)  # each word stands on the first steps one takes
        self.assertGreater(min(x for x, _ in down[6]), 7000)

    def test_the_word_stands_inside_the_outline_upright_and_beside_the_arrow(self):
        for path, risers, flights, width in (
                ("[[5 m, 2 m], [8 m, 2 m]]", 16, None, "0.8 m"), ("[[2.5 m, 0 m], [2.5 m, -3.5 m]]", 16, None, "0.6 m"),
                ("[[2.5 m, -3.5 m], [2.5 m, 0 m]]", 16, None, "0.3 m"), ("[[12 m, 2 m], [8.5 m, 2 m]]", 16, None, "1.2 m"),
                ("[[1 m, 1 m], [1.5 m, 1 m]]", 3, None, "0.8 m"), (ELL, 17, "[8, 9]", "0.8 m"), (DOGLEG, 16, "[8, 0, 8]", "0.8 m"),
                ("[[8 m, 1 m], [7 m, 3.2 m], [5.4 m, 4.2 m]]", 15, "[8, 7]", "0.5 m"),
                ("[[0 m, 0 m], [0 m, 0.4 m], [3 m, 0.4 m]]", 10, "[1, 9]", "0.8 m")):
            self.stair(path, risers, f"    flights: {flights}\n" if flights else "", width)
            self.assertEqual(self.problems(), [])
            for level in ("lv-1", "lv-2"):
                with self.subTest(path=path, width=width, level=level):
                    _, outline, _, arrow, _, turn, corners = self.drawn(level)
                    self.assertTrue(-90 <= turn < 90, turn)
                    outline = [(Fraction(x), Fraction(y)) for x, y in outline]
                    self.assertEqual({geometry.locate((Fraction(x), Fraction(y)), outline) for x, y in corners}, {"in"})
                    (ax, ay), (bx, by) = arrow[:2]
                    sides = {(bx - ax) * (y - ay) - (by - ay) * (x - ax) > 0 for x, y in corners}
                    self.assertEqual(len(sides), 1)  # the arrow does not run through it

    def test_the_name_of_a_room_keeps_off_the_stair(self):
        self.stair("[[0.5 m, 1.5 m], [3.5 m, 1.5 m]]")  # across the middle of the kitchen
        root = ET.fromstring(plan.render(self.house, "Example cottage", KINDS, level="lv-1"))
        y = next(float(e.get("y")) for e in root.iter() if e.text == "Kitchen")
        self.assertFalse(1100 < y < 1900 + float(root.get("font-size")), y)

    def test_a_landing_has_no_line_across_it(self):
        self.stair(DOGLEG, 16, "    flights: [8, 0, 8]\n")
        _, outline, lines, arrow, *_ = self.drawn("lv-1")
        self.assertEqual((lines, len(arrow)), (14, 4))
        self.assertEqual((max(x for x, _ in outline), min(y for _, y in outline), max(y for _, y in outline)), (2400, -400, 1200))

    def test_a_stair_is_drawn_only_on_the_levels_it_joins(self):
        self.edit("structure.yml", "rooms:\n", UPPER.replace("lv-2", "lv-3") + "rooms:\n")
        self.stair()
        with self.assertRaisesRegex(plan.PlanError, "nothing to draw"):
            plan.render(self.house, "Example cottage", KINDS, level="lv-3")


class Solid(StairCase):
    def model(self):
        self.assertEqual(self.problems(), [])
        return Model(gltf.render(self.house, KINDS))

    def close(self, got, wanted):
        for a, b in zip(got, wanted, strict=True):
            self.assertAlmostEqual(a, b, delta=1e-5, msg=f"{got} != {wanted}")

    def test_a_straight_stair_stands_at_its_foot_and_ends_a_riser_below_the_upper_floor(self):
        self.edit("structure.yml", "    elevation: 0 m\n", "    elevation: 0.3 m\n")  # 2.5 m to climb
        self.stair("[[5 m, 2 m], [8 m, 2 m]]", 10)
        m = self.model()
        self.assertEqual((m.parent["st-main"], m.nodes["st-main"]["translation"]), ("lv-1", [5.0, 0.0, 2.0]))
        low, high = m.box("st-main")
        self.close(low + high, [5, 0.3, 1.6, 8, 2.8 - 0.25, 2.4])
        self.assertAlmostEqual(m.volume("st-main"), 3 * 0.8 * 0.25, places=5)  # nine treads, each one riser thick
        self.assertEqual(m.hits("st-main", (5.1, 9, 2.1), (0, -1, 0)), 2)  # over the first tread there is only its block

    def test_landings_are_level_and_join_the_flights(self):
        for path, risers, flights, landing in ((ELL, 17, "[8, 9]", 0.64), (DOGLEG, 16, "[8, 0, 8]", 1.28),
                                               ("[[0 m, 0 m], [2 m, -1 m], [4 m, 1.5 m]]", 17, "[8, 9]", None)):
            self.stair(path, risers, f"    flights: {flights}\n")
            m = self.model()
            rise = 2.8 / risers
            self.close([m.box("st-main")[i][1] for i in (0, 1)], [0, 2.8 - rise])
            top = [c for c, n in m.triangles("st-main") if n[1] > 0.99 and abs(c[0][1] - 8 * rise) < 1e-4]
            flat = sum(area([(x, z) for x, _, z in c]) for c in top)
            blocks = sum(area(p) for p, _, _ in stairs.steps(*self.placed()))
            self.assertAlmostEqual(m.volume("st-main"), float(blocks) * rise, places=5)
            if landing:
                self.assertAlmostEqual(float(flat), landing, places=5)

    def test_a_long_half_landing_without_a_well_does_not_fold_onto_itself(self):
        self.stair("[[0 m, 0 m], [2 m, 1 m], [1.6422 m, 1.7155 m], [-0.3578 m, 0.7155 m]]", 2, "    flights: [1, 0, 1]\n")
        for poly, _, _ in stairs.steps(*self.placed()):
            self.assertIsNone(geometry.polygon_problem([(Fraction(x), Fraction(y)) for x, y in poly]))
        self.assertAlmostEqual(self.model().volume("st-main"), (2 * 5**0.5 + 0.8) * 0.8 * 1.4, places=3)

    def placed(self):
        elements = {e: (v["kind"], v["data"]) for e, v in query.index(self.house).items()}
        return elements["st-main"][1], elements


if __name__ == "__main__":
    unittest.main()
