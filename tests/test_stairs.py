"""Stairs: the fit of flights and landings to the path, the checks between levels, the derived rise and going."""

import math
import sys
import unittest
from fractions import Fraction
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from test_schema import KINDS, SEALED, HouseCase  # noqa: E402

from tools.house import export, geometry, stairs, states  # noqa: E402

UPPER = "  - id: lv-2\n    name: Upper floor\n    building: bld-main\n    elevation: 2.8 m\n"
STRAIGHT = "[[0 m, 0 m], [3 m, 0 m]]"
ELL = "[[0 m, 0 m], [2 m, 0 m], [2 m, 2.2 m]]"  # 0.8 m wide: flights of 1.6 m and 1.8 m either side of the landing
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
                             ("[17, 0]", "a riser in the first and the last flight")):
            self.stair(ELL, 17, f"    flights: {flights}\n")
            self.has("st-main.flights", why)

    def test_landings_and_treads_need_room_on_the_path(self):
        self.stair("[[0 m, 0 m], [2 m, 0 m], [2 m, 0.7 m], [0 m, 0.7 m]]", 16, "    flights: [8, 0, 8]\n")
        self.has("st-main.path", "segment 2 is 0.700 m long, but its landings take 0.800 m")
        self.stair("[[0 m, 0 m], [2 m, 0 m], [2 m, 0.7995 m], [0 m, 0.7995 m]]", 16, "    flights: [8, 0, 8]\n")
        self.assertEqual(self.problems(), [])  # rounding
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


if __name__ == "__main__":
    unittest.main()
