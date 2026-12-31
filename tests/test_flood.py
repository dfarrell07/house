"""Water around the piles: its formulas by hand, the box of test_wind.py in it, and what a study refuses and names."""

import math
import unittest
from unittest import mock

from support import KINDS, SEALED
from test_wind import BoxCase, drop, edit

from tools.house import flood, solve, spec, studies, study_file
from tools.house.wind import exposure

FT, LBF = 0.3048, 4.4482216
SALT, G = 1025, 9.80665
WATER = "{{kind: water, low: {0}, high: {0}, waves: {1}, toward: [0 deg, 90 deg], source: guess}}"
ROD = ("brace-1, level: lv-1, path: [[1 m, 1 m], [5 m, 1 m]], heights: [-2.5 m, -0.2 m], width: 0.1 m, depth: 0.05 m",
       "brace-1, pulls_only: true, shape: round, level: lv-1, path: [[5 m, 1 m], [1 m, 1 m]], heights: [-2.5 m, -0.2 m], width: 0.02 m, depth: 0.02 m")


class Formulas(unittest.TestCase):
    def pile(self, shape, waves, fast=0.0, inches=10, deep=6, most=1.0, row=0):
        """In lbf, on a pile so wide in water so many feet deep that moves so many m/s, and how high in feet it acts; with `most` above 0
        the current is the second row under a breaking wave."""
        wide = inches * FT / 12
        bar = solve.Bar("p", "post-a", 1, "pile", "wood", False, "a", "b", (shape, wide, wide), (1, 0, 0))
        _, force, place = list(flood.forces([bar], {"a": (0, 0, -1), "b": (0, 0, 9 * FT)}, {"post-a": 0.0}, deep * FT, flood.crest(deep * FT, waves),
                                            fast, (1, 0, 0), most))[row]
        return force / LBF, place[2] / FT

    def test_a_pile_by_hand(self):
        """At 64 lb/ft3 the wave is 0.78 x 6 = 4.68 ft high: 1/2 x 1.75 x 64 x 10/12 x 4.68^2 = 1022 lb. The current runs at most
        sqrt(32.17 x 6) / 2 = 6.95 ft/s: 1/2 x 1.2 x 64 / 32.17 x 6.95^2 x 5 ft2 = 288 lb, and at least 6 ft in a second."""
        self.assertAlmostEqual(flood.speed(6 * FT, 0) / FT, 6)
        self.assertAlmostEqual(fast := flood.speed(6 * FT, 1), 6.95 * FT, delta=0.003)
        self.assertEqual([flood.speed(3.0, share) for share in (0, 1)], [3, 3])  # where half that speed is less than the depth in a second
        for shape, waves, force, high in (("round", "breaking", 1022, 6), ("round", "none", 288.3, 3),
                                          ("rect", "breaking", 1022 * 2.25 * 1.4 / 1.75, 6), ("rect", "none", 288.3 * 2 / 1.2, 3)):
            found = self.pile(shape, waves, fast)
            self.assertAlmostEqual(found[0] / force, 1, delta=0.002)
            self.assertAlmostEqual(found[1], high)
        self.assertEqual(self.pile("rect", "breaking", fast, row=1), self.pile("rect", "none", fast))  # the most adds the current to the wave
        self.assertEqual(self.pile("rect", "breaking", fast, most=0.5, row=1)[0], self.pile("rect", "none", fast)[0] / 2)

    def test_a_frame_without_a_post(self):
        """A floor on beams between two walls: no post says where the ground is, and only a brace may be in the water."""
        at = {"a": (0, 0, 0), "b": (0, 0, 2), "c": (4, 0, 2)}
        beam, brace = (solve.Bar(kind, kind, 1, kind, "wood", False, *ends, ("rect", 0.1, 0.1), (0, 1, 0)) for kind, *ends in (
            ("beam", "b", "c"), ("brace", "a", "b")))
        ((bar, force, place),) = flood.forces([beam, brace], at, {}, 1.0, 1.0, 2.0, (1, 0, 0))
        self.assertEqual((bar, place), (brace, [0, 0, 0.5]))
        self.assertAlmostEqual(force, 2.0 / 2 * SALT * 2.0**2 * 0.1)

    def test_water_below_the_ground_beside_a_pile_does_not_push_it(self):
        """A piece of 0.3 m from 1.0 to 1.5 m, with the water at 1.0 m: it is in the ground where that is 2 m, and in the water where 0.5 m."""
        bar = solve.Bar("p", "post-a", 1, "pile", "wood", False, "a", "b", ("rect", 0.3, 0.3), (1, 0, 0))
        for ground, surface, pushed in ((2.0, 1.0, False), (2.0, 3.0, False), (0.5, 1.2, True), (1.2, 1.4, True)):
            with self.subTest(ground=ground, surface=surface):
                found = list(flood.forces([bar], {"a": (0, 0, 1.0), "b": (0, 0, 1.5)}, {"post-a": ground}, surface, surface, 1.0, (1, 0, 0)))
                self.assertEqual(bool(found), pushed, found)

    def test_a_post_under_the_water_gets_all_of_the_current(self):
        """No wave hits it at its surface, so none of the current is left to the wave."""
        bar = solve.Bar("p", "post-a", 1, "post", "wood", False, "a", "b", ("square", 0.2, 0.2), (1, 0, 0))
        found = [[f for _, f, _ in flood.forces([bar], {"a": (0, 0, 0.0), "b": (0, 0, 1.0)}, {"post-a": 0.0}, 1.4, 2.17, 2.0, (1, 0, 0), most)]
                 for most in (0, 1)]
        self.assertTrue(found[0])
        self.assertEqual(found[0], found[1])

    def test_a_published_example(self):
        """FEMA 55, a square pile of 8 in in 4.6 ft of water: 909 lb of current at the whole sqrt(g d) of 12.2 ft/s, twice ours, and a wave of
        625 lb in the edition of 2000 (example in chapter 11), the least. That of 2011 (example 8.4) takes a square pile as 1.4 times as wide:
        868 lb, the most."""
        fast = 2 * flood.speed(4.6 * FT, 1)
        self.assertAlmostEqual(fast / FT, 12.2, delta=0.05)
        for waves, most, force in (("none", 0, 909), ("breaking", 1, 868), ("breaking", 0, 625)):
            self.assertAlmostEqual(self.pile("rect", waves, fast, 8, 4.6, most)[0] / force, 1, delta=0.015)

    def test_the_wave_as_another_source_has_it(self):
        # floridadep.gov FishingPierDesignGuidance-Part2, eq. 4: 2.5 Cd 1/2 rho g D Hb^2, which is 1.75 with a Cd of 0.7
        self.assertAlmostEqual(self.pile("round", "breaking")[0] * LBF, 2.5 * 0.7 / 2 * SALT * G * 10 * FT / 12 * (0.78 * 6 * FT) ** 2)

    def test_how_high_it_reaches(self):
        self.assertEqual(flood.crest(2.0, "none"), 2.0)
        self.assertAlmostEqual(flood.crest(2.0, "breaking"), 2 + 0.7 * 0.78 * 2)


class Study(BoxCase):
    """The box in water: four piles of 0.3 m that are free for 2.3 m, and a brace of 0.1 m that climbs these 2.3 m over 4 m."""

    def house(self, *loads, scour="0 m", rod=False):
        house = super().house()
        if rod:
            edit(house, *ROD)
        (house / "studies").mkdir()
        (house / "studies" / "flood.yml").write_text("schema_version: 1\nstates: [as-built]\nassumptions:\n{}loads:\n{}{}".format(
            "".join(f"  - {{name: {name}, low: {size}, high: {size}, source: guess}}\n" for name, size in (
                ("stiffness, materials: [pine]", "8 GPa"), ("bending_limit, materials: [pine]", "12 MPa"), ("joint_stiffness", "5 kN/mm"),
                ("fixed_depth", "1 m"), ("scour", scour))), "".join(f"  - {load}\n" for load in loads),
            "stiff_floors:\n  - {on: slab-1, source: guess}\n"))
        return house

    def answer(self, house):
        """The answer; (case, end of the speed) -> the force on the ground and its moment about where the ground was; and the lowest node."""
        out, solved = {}, studies._solve

        def spy(state, doc, given, run):
            found = solved(state, doc, given, run)
            for case, ((model, moved, _), _) in found[0].items():
                force, turn = [0.0] * 3, [0.0] * 3
                for link in (link for link in model.links if link.ends):
                    six = solve.hold(link, model.at, moved)
                    force = [a + b for a, b in zip(force, six, strict=False)]
                    turn = [a + b + c for a, b, c in zip(turn, six[3:], solve.cross(model.at[link.b], six), strict=True)]
                out[case, run.get("water_speed")] = force, turn
                self.deepest = min(z for *_, z in model.at.values())
            return found

        with mock.patch.object(studies, "_solve", spy):
            answer = studies.build(house, KINDS, SEALED, "flood")
        self.assertEqual(answer["states"]["as-built"]["no_figures_because"], [])
        return answer, out

    def figure(self, answer, name):
        (row,) = (row for row in answer["states"]["as-built"]["figures"] if row["figure"] == name)
        return row

    def test_the_ground_holds_what_a_current_does(self):
        """The current of 1.2 m of water pushes at half its depth, on 1.2 m of each pile and on so much of the brace."""
        for rod, wide, drag in ((False, 0.1, 2.0), (True, 0.02, 1.2)):
            house = self.house(WATER.format("1.2 m", "none"), rod=rod)
            answer, found = self.answer(house)
            for toward, seen in ((0, 1.2), (90, math.hypot(4, 2.3) * 1.2 / 2.3)):
                for end, fast in (("low", 1.2), ("high", math.sqrt(G * 1.2) / 2)):
                    with self.subTest(rod=rod, toward=toward, end=end):
                        force, turn = found[f"water toward {toward} deg", end]
                        push = SALT / 2 * fast**2 * (2 * 4 * 0.3 * 1.2 + drag * wide * seen)
                        x, y = (push, 0) if toward == 0 else (0, -push)
                        for a, b in zip((*force, *turn[:2]), (x, y, 0, -y * 0.6, x * 0.6), strict=True):
                            self.assertAlmostEqual(a, b, delta=1e-4 * push)
            braces = self.figure(answer, "largest push of the water on all braces")
            self.assertAlmostEqual(braces["high"], SALT / 8 * G * 1.2 * drag * wide * seen / 1e3, delta=0.01)
            self.assertEqual(braces["case"], "water toward 90 deg")
        self.assertEqual(answer["above_the_water"], {"as-built": {"lowest": "slab-1", "unit": "m", "above_the_ground": 2.3, "above_the_water": 1.1}})
        self.assertIn("the weight of the house", answer["warnings"][0])

    def test_the_ground_holds_what_waves_do(self):
        """They hit each pile at the surface, and the current what of the brace is under the crests; at the most, each pile gets the current too."""
        answer, found = self.answer(self.house(WATER.format("1.2 m", "breaking")))
        force, turn = found["water toward 0 deg", "high"]
        top = 1.2 * (1 + 0.7 * 0.78)
        waves, brace = 4 * 2.25 / 2 * SALT * G * 1.4 * 0.3 * (0.78 * 1.2) ** 2, SALT * G * 1.2 / 4 * 0.1 * top
        current = 4 * SALT * G * 1.2 / 4 * 0.3 * 1.2
        self.assertAlmostEqual(force[0], waves + current + brace, delta=0.5)
        self.assertAlmostEqual(turn[1], waves * 1.2 + current * 0.6 + brace * top / 2, delta=0.5)
        posts = self.figure(answer, "largest push of the water on all posts")
        for end, push in (("low", waves / 1.4), ("high", waves + current)):
            self.assertAlmostEqual(posts[end], push / 1e3, delta=0.05)

    def test_on_a_slope_the_water_is_level(self):
        house = self.house(WATER.format("1.2 m", "breaking"))
        edit(house, "ground: -2.5 m", "ground: -1.5 m", 3)  # but for the last pile
        force, _ = self.answer(house)[1]["water toward 90 deg", "low"]
        brace = SALT * 1.2**2 * 0.1 * math.hypot(4, 2.3) * 1.2 * (1 + 0.7 * 0.78) / 2.3
        self.assertAlmostEqual(-force[1], 2.25 / 2 * SALT * G * 0.3 * 0.78**2 * (1.2**2 + 3 * 0.2**2) + brace, delta=0.5)

    def test_scour_leaves_a_pile_free_for_longer(self):
        """Each pile of a row without a brace is held 1 m under what is washed out; the wave acts 1.2 m above the old ground."""
        bends = {}
        for scour in (0, 0.8):
            house = self.house(WATER.format("1.2 m", "breaking"), scour=f"{scour} m")
            drop(house, "brace-1")
            answer, _ = self.answer(house)
            self.assertAlmostEqual(self.deepest, -1 - scour)
            bends[scour] = self.figure(answer, "largest bending stress in a pile")["high"]
        # held at its foot, its top kept by the other piles from nothing but turning apart: four alike, so each is a cantilever
        wave, current = 2.25 / 2 * SALT * G * 1.4 * 0.3 * (0.78 * 1.2) ** 2, SALT * G * 1.2 / 4 * 0.3 * 1.2
        for scour, share in bends.items():
            self.assertAlmostEqual(share, (wave * (2.2 + scour) + current * (1.6 + scour)) / (0.3**3 / 6) / 12e6, delta=0.01 * share)
        house = self.house(WATER.format("1.2 m", "breaking"), scour="0.8 m")
        edit(house, "ground: -2.5 m", "ground: -2.5 m, base: -4 m", 1)
        answer = studies.build(house, KINDS, SEALED, "flood")
        self.assertRegex(answer["states"]["as-built"]["no_figures_because"][0],
                         "post-0 goes 1.50 m into the ground, less than the fixed_depth of 1.00 m under 0.80 m of scour")

    def test_there_is_no_wind_under_water(self):
        """Both act in one case. Of 0.46 m long pieces of each pile three are under 1.2 m of water, and of ten of the brace or rod five."""
        wind = "{kind: wind, low: 50 m/s, high: 50 m/s, terrain: open, source: guess}"
        for rod, wide in ((False, 0.1), (True, 0.02)):
            with self.subTest(rod=rod):
                dry, wet, both = (self.answer(self.house(*loads, rod=rod))[1] for loads in (
                    [wind], [WATER.format("1.2 m", "none")], [wind, WATER.format("1.2 m", "none")]))
                push = [found[case, end][0][0] for found, case, end in ((dry, "wind toward 0 deg", None), (wet, "water toward 0 deg", "high"),
                                                                         (both, "wind toward 0 deg and water toward 0 deg", "high"))]
                q = 0.613 * exposure(5.5, "open") * 50**2
                self.assertAlmostEqual(push[0] + push[1] - push[2], q * 2 * (4 * 0.3 * 1.38 + wide * 1.15), delta=1)
                self.assertGreater(push[2], push[0])

    def test_a_crest_takes_no_wind_off_a_brace(self):
        wind = "{kind: wind, low: 50 m/s, high: 50 m/s, terrain: open, source: guess}"
        push = [self.answer(self.house(*loads))[1][case, "high"][0][0] for loads, case in (
            ([wind, WATER.format("1.2 m", "none")], "wind toward 0 deg and water toward 0 deg"), ([WATER.format("1.2 m", "none")], "water toward 0 deg"),
            ([wind, WATER.format("1.2 m", "breaking")], "wind toward 0 deg and water toward 0 deg"), ([WATER.format("1.2 m", "breaking")], "water toward 0 deg"))]
        self.assertAlmostEqual(push[0] - push[1], push[2] - push[3], delta=1)

    def test_water_that_reaches_the_house_gets_no_figures(self):
        for depth, waves, why in (("2.3 m", "none", "water 2.30 m deep reaches 2.30 m above the ground, and slab-1 is only 2.30 m above it"),
                                  ("1.6 m", "breaking", "water 1.60 m deep reaches 2.47 m above the ground with its waves, and slab-1 is only 2.30 m above it")):
            answer = studies.build(self.house(WATER.format(depth, waves)), KINDS, SEALED, "flood")
            said, = answer["states"]["as-built"]["no_figures_because"]
            self.assertTrue(said.startswith(why), said)
            self.assertTrue(said.endswith(f"at a depth of {2.3 if waves == 'none' else 1.49:.2f} m"), said)
            self.assertIsNone(answer["states"]["as-built"]["figures"])

    def test_water_at_the_underside_of_the_floor_is_refused_whatever_the_datum(self):
        for elevation in ("2.5 m", "10 m", "7.3 m", "123.4 m", "-5.1 m"):
            for depth, refused in (("2.3 m", True), ("2.299 m", False)):  # the underside is 2.3 m above the ground
                house = self.house(WATER.format(depth, "none"))
                edit(house, "elevation: 2.5 m", f"elevation: {elevation}")
                said = studies.build(house, KINDS, SEALED, "flood")["states"]["as-built"]
                with self.subTest(elevation=elevation, depth=depth):
                    self.assertEqual(bool(said["no_figures_because"]), refused, said["no_figures_because"])
                    self.assertEqual(said["figures"] is None, refused)

    def test_a_floor_whose_underside_is_not_known_gets_no_figures(self):
        house = self.house(WATER.format("2.4 m", "none"))  # 0.1 m over the underside of the floor, 0.1 m under the top of it
        edit(house, "form: floor, thickness: 0.2 m, ", "form: floor, ")
        said = studies.build(house, KINDS, SEALED, "flood")["states"]["as-built"]
        self.assertEqual(said["no_figures_because"], ["slab-1: how high its underside is, which water needs, is not known"])
        self.assertIsNone(said["figures"])

    def test_a_post_on_a_slab_on_the_ground_begins_there(self):
        house = self.house(WATER.format("1.2 m", "none"))
        plain = self.answer(house)[1]["water toward 0 deg", "high"][0][0]
        edit(house, "form: pile, at: [1 m, 1 m]", "form: post, on: [slab-g], at: [1 m, 1 m]")
        edit(house, ", ground: -2.5 m", "", 1)
        edit(house, "slabs:\n", "slabs:\n  - {id: slab-g, level: lv-1, form: ground, top: -2.5 m, outline: [[0 m, 0 m], [2 m, 0 m], [2 m, 2 m], [0 m, 2 m]]}\n")
        self.assertAlmostEqual(self.answer(house)[1]["water toward 0 deg", "high"][0][0], plain, delta=1)

    def test_a_beam_in_the_ground_is_not_the_lowest(self):
        house = self.house(WATER.format("1.2 m", "none"))
        edit(house, "braces:\n", "beams:\n  - {id: beam-g, level: lv-1, path: [[1 m, 1 m], [5 m, 1 m]], width: 0.2 m, height: 0.3 m, top: -2.5 m, on: [post-0, post-1], "
                                 "material: pine}\nbraces:\n")
        self.assertEqual(studies.build(house, KINDS, SEALED, "flood")["above_the_water"]["as-built"]["lowest"], "slab-1")

    def test_a_floor_that_crosses_the_ground_is_in_the_water(self):
        """The floor is from 0.2 m under the ground to 0.0 m, 0.1 m above it, and is a floor on the ground in none of them."""
        house = self.house(WATER.format("0.1 m", "none"))
        edit(house, "ground: -2.5 m", "ground: -0.1 m, base: -4 m")
        state = studies.build(house, KINDS, SEALED, "flood")["states"]["as-built"]
        self.assertIsNone(state["figures"])
        self.assertIn("slab-1 is only 0.00 m above it", state["no_figures_because"][0])

    def test_a_beam_that_crosses_the_ground_is_in_the_water(self):
        """One from 0.1 m below the ground to 0.2 m above it is hit by the least water; one that ends at the ground is not."""
        for top, said in (("-2.3 m", "beam-g is only 0.00 m above it: it hits the house itself"), ("-2.5 m", None)):
            house = self.house(WATER.format("0.1 m", "none"))
            edit(house, "braces:\n", f"beams:\n  - {{id: beam-g, level: lv-1, path: [[1 m, 1 m], [5 m, 1 m]], width: 0.2 m, height: 0.3 m, top: {top}, "
                                     "on: [post-0, post-1], material: pine}\nbraces:\n")
            with self.subTest(top):
                state = studies.build(house, KINDS, SEALED, "flood")["states"]["as-built"]
                self.assertEqual(state["figures"] is None, bool(said), state["no_figures_because"])
                if said:
                    self.assertIn(said, state["no_figures_because"][0])

    def test_the_crests_reach_a_brace_above_the_still_water(self):
        """It begins 1.3 m above the ground; the water is 1.2 m deep and its crests 1.86 m high."""
        for waves, seen in (("none", 0), ("breaking", 1.2 * (1 + 0.7 * 0.78) - 1.3)):
            house = self.house(WATER.format("1.2 m", waves))
            edit(house, "heights: [-2.5 m, -0.2 m]", "heights: [-1.2 m, -0.2 m]")
            rows = self.answer(house)[0]["states"]["as-built"]["figures"]  # what is 0 throughout is not told
            force = max((row["high"] for row in rows if row["figure"] == "largest push of the water on all braces"), default=0)
            self.assertAlmostEqual(force, SALT * G * 1.2 / 4 * 0.1 * math.hypot(4, 1) * seen / 1e3, delta=0.003)

    def test_a_study_without_waves_speaks_of_none(self):
        for waves, said in (("none", False), ("breaking", True)):
            answer = self.answer(self.house(WATER.format("1.4 m", waves)))[0]
            text = " ".join(answer["not_covered"] + answer["method"] + answer["warnings"])
            self.assertEqual(["breaking wave" in text, "wave that breaks" in text, "and its waves" in text], [said] * 3)
            self.assertEqual("waves, for the study has none" in text, not said)

    def test_a_house_just_above_the_water_is_named(self):
        for depth, named in (("1.3 m", True), ("1.2 m", False)):  # the slab is 2.3 m above the ground, the crests 2.01 or 1.86 m
            answer = self.answer(self.house(WATER.format(depth, "breaking")))[0]
            self.assertEqual("slab-1 is only 0.29 m above the deepest water" in " ".join(answer["warnings"]), named)
            self.assertLess(list(answer).index("above_the_water"), list(answer).index("warnings"))

    def test_a_brace_that_water_breaks_is_named(self):
        house = self.house(WATER.format("1.4 m", "breaking"))
        edit(house, "width: 0.1 m, depth: 0.05 m", "width: 0.03 m, depth: 0.2 m")
        said = " ".join(self.answer(house)[0]["past_a_limit"]) + " "
        self.assertRegex(said, r"as-built: brace-1 bends to [0-9.]+ times its limit in some run")

    def test_what_is_missing_is_named(self):
        house = self.house(WATER.format("1 m", "none"))
        study = house / "studies" / "flood.yml"
        study.write_text(study.read_text().replace("  - {name: scour, low: 0 m, high: 0 m, source: guess}\n", ""))
        self.assertEqual(studies.build(house, KINDS, SEALED, "flood")["states"]["as-built"]["no_figures_because"], ["the study gives no scour"])
        edit(house, ", ground: -2.5 m", ", base: -4 m")
        with self.assertRaisesRegex(study_file.StudyError, "water needs a post with the `ground` beside it"):
            studies.build(house, KINDS, SEALED, "flood")
        house = self.house("{kind: wind, low: 40 m/s, high: 50 m/s, terrain: open, source: guess}", WATER.format("1 m", "none").replace("[0 deg, 90 deg]", "[30 deg]"))
        self.assertIn("the wind and the water never go the same way", " ".join(self.answer(house)[0]["warnings"]))
        house = self.house("{kind: wind, low: 40 m/s, high: 50 m/s, terrain: open, source: guess}", WATER.format("1 m", "none"))
        self.assertIn("the wind toward 45, 135, 180, 225, 270, 315 deg comes without the water", " ".join(self.answer(house)[0]["warnings"]))

    def test_the_file(self):
        good = WATER.format("1 m", "none")
        for old, new, why in ((", waves: none", "", "missing required field 'waves'"), ("none", "tall", "not one of none, breaking"), ("1 m", "1 kN", "expected length"),
                              (", toward: [0 deg, 90 deg]", "", "water goes `toward`"), ("water", "water, on: slab-1", "'on' does not go with this kind of load"),
                              ("water", "water, terrain: sea", "'terrain' does not go with this"), ("kind: water", "kind: push, on: slab-1", "'waves' does not go with"),
                              ("water", "water, name: water_speed", "has the `name` of an assumption")):
            told = study_file.validate_studies(self.house(good.replace(old, new)), KINDS, SEALED)
            self.assertTrue(told and any(why in line for line in told), (new, told))
        house = self.house(good.replace("water,", "water, case: storm,"), "{kind: down, on: slab-1, low: 1 kPa, high: 1 kPa, source: guess}")
        self.assertEqual(spec.validate_house(house, KINDS, SEALED) + study_file.validate_studies(house, KINDS, SEALED), [])
        answer, found = self.answer(house)
        self.assertEqual(answer["cases"], ["down", "storm: down", *(f"storm: down and water toward {way} deg" for way in (0, 90))])
        self.assertAlmostEqual(found["down", "best"][0][2], -48000, delta=1)
        self.assertEqual([row["waves"] for row in answer["loads"] if "waves" in row], ["none"])
