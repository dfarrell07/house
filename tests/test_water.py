"""Water: pipes that name the next one toward the street, valves, what feeds a fixture, where it drains, and what is refused."""

import json
import sys
import tomllib
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from test_schema import KINDS  # noqa: E402
from test_states import SEALED, StateCase  # noqa: E402

from tools.house import export, query, spec, water  # noqa: E402

SINK_HOT = "  - id: pipe-sink-hot\n    carries: hot\n    branch_of: pipe-hot-main\n"
HOT_MAIN = "  - id: pipe-hot-main\n    carries: hot\n    source: eq-water-heater\n"
HEATER = "    supply: [pipe-heater-cold]\n"


class WaterCase(StateCase):
    """The kitchen of the example house: a cold main, a heater, a sink with a stop on each pipe, and its drain."""

    def add(self, kind, *items):
        path = self.house / "spec" / f"{kind}-more.yml"
        path.write_text(f"schema_version: 1\n{kind}:\n" + "".join(f"  - {{{i}}}\n" for i in items))

    def water(self, old, new):
        self.edit("systems.yml", old, new)

    def one(self, *words):
        """The one problem there is."""
        found = self.problems()
        self.assertEqual(len(found), 1, found)
        for w in words:
            self.assertIn(w, found[0])

    def fine(self):
        self.assertEqual(self.problems(), [])

    def recirculate(self, *feeds):
        self.water(HEATER, f"    supply: [{', '.join((*feeds, 'pipe-return'))}]\n")
        self.add("pipes", "id: pipe-return, carries: hot, branch_of: pipe-hot-main")
        self.add("valves", "id: vlv-return, pipe: pipe-return")

    def misshape(self):
        """Seven values of the wrong shape."""
        self.water("  - id: pipe-cold-main\n    carries: cold\n", "  - id: pipe-cold-main\n    carries: [cold]\n    branch_of: [pipe-x]\n")
        self.water(HEATER, "    supply: pipe-heater-cold\n    drain: {a: b}\n")
        self.water("source: eq-water-heater", "source: 7")
        self.water("    length: 2 m\n    fall: 50 mm\n", f"    length: 0 m\n    fall: 1{'0' * 400} m\n")
        self.water("    pipe: pipe-cold-main\n", "    pipe: [pipe-cold-main]\n")


class Checks(WaterCase):
    def test_a_loop_of_pipes_is_reported_once(self):
        self.water("  - id: pipe-cold-main\n    carries: cold\n", "  - id: pipe-cold-main\n    carries: cold\n    branch_of: pipe-sink-cold\n")
        self.one("pipe-cold-main.branch_of loops back through pipe-cold-main -> pipe-sink-cold -> pipe-cold-main")

    def test_hot_water_comes_from_a_heater(self):
        self.water(SINK_HOT, SINK_HOT.replace("hot-main", "cold-main"))
        self.one("pipe-sink-hot carries hot but pipe-cold-main carries cold", "comes out of a heater")
        self.water(SINK_HOT.replace("hot-main", "cold-main"), "  - id: pipe-sink-hot\n    carries: hot\n")
        self.one("systems.yml:", "pipe-sink-hot carries hot water from nowhere")

    def test_an_old_hot_pipe_may_outlive_its_heater(self):
        self.add("pipes", "id: pipe-old, carries: hot, status: demolish")
        self.fine()

    def test_what_feeds_a_heater_may_be_unknown_or_outside(self):
        self.water(HEATER, "")
        self.fine()

    def test_no_pipe_is_fed_by_a_drain_and_no_drain_empties_into_a_supply(self):
        self.water("    branch_of: pipe-drain-main\n", "    branch_of: pipe-cold-main\n")
        self.one("pipe-sink-drain carries drain but pipe-cold-main carries cold")
        self.water("    carries: drain\n    branch_of: pipe-cold-main\n", "    carries: drain\n    branch_of: pipe-drain-main\n")
        self.add("pipes", "id: pipe-tap, carries: cold, branch_of: pipe-drain-main")
        self.one("pipe-tap carries cold but pipe-drain-main carries drain")

    def test_a_swap_of_supply_and_drain_is_refused(self):
        self.water("    supply: [pipe-sink-cold, pipe-sink-hot]\n    drain: pipe-sink-drain\n",
                   "    supply: [pipe-sink-cold, pipe-sink-drain]\n    drain: pipe-sink-hot\n")
        self.has("eq-sink-kitchen.supply: pipe-sink-drain is a drain")
        self.has("eq-sink-kitchen.drain: pipe-sink-hot carries hot water")
        self.assertEqual(len(self.problems()), 2)

    def test_a_device_is_checked_like_equipment(self):
        self.add("devices", "id: dev-dishwasher, room: rm-kitchen, supply: [pipe-sink-drain]")
        self.one("dev-dishwasher.supply: pipe-sink-drain is a drain")

    def test_a_pipe_starts_at_one_place(self):
        self.water(HOT_MAIN, HOT_MAIN + "    branch_of: pipe-sink-hot\n")
        self.has("pipe-hot-main has both `branch_of` and `source`")

    def test_a_drain_has_no_source_and_a_source_is_a_device_or_equipment(self):
        self.water("  - id: pipe-drain-main\n", "  - id: pipe-drain-main\n    source: eq-sink-kitchen\n")
        self.one("pipe-drain-main.source: a drain has none")
        self.water("    source: eq-sink-kitchen\n", "")
        self.water("source: eq-water-heater", "source: rm-kitchen")
        self.one("pipe-hot-main.source: 'rm-kitchen' must be a device or equipment")

    def test_a_drain_may_be_level_but_not_run_uphill(self):
        self.water("fall: 50 mm", "fall: 0 mm")
        self.fine()
        self.water("fall: 0 mm", "fall: -5 mm")
        self.one("pipe-sink-drain.fall", "outside min 0 mm")

    def test_a_stack_falls_its_whole_length_and_no_further(self):
        self.water("fall: 50 mm", "fall: 2.02 m")
        self.fine()
        self.water("fall: 2.02 m", "fall: 50 ft")
        self.one("pipe-sink-drain falls further than its `length`")

    def test_dangling_references_are_refused(self):
        self.add("valves", "id: vlv-x, pipe: pipe-none")
        self.add("pipes", "id: pipe-x, carries: cold, branch_of: pipe-gone", "id: pipe-y, carries: hot, source: eq-gone")
        self.assertEqual(len(self.problems()), 3)
        for words in ("vlv-x.pipe: no element 'pipe-none'", "pipe-x.branch_of: no element 'pipe-gone'", "pipe-y.source: no element 'eq-gone'"):
            self.has(words)

    def test_hot_water_may_circulate(self):
        self.recirculate("pipe-heater-cold")
        self.fine()

    def test_a_sink_is_not_fed_by_water_that_only_goes_round(self):
        self.water(HEATER, "    supply: [pipe-sink-hot]\n")  # mistyped: the heater drinks what it heats
        self.add("equipment", "id: eq-bath, room: rm-living, supply: [pipe-sink-hot], drain: pipe-drain-main")
        self.one("the water of pipe-sink-hot only goes round (eq-water-heater, pipe-hot-main, pipe-sink-hot)", "add the pipe that feeds the loop")
        self.assertIn("shut off pipe-sink-hot (hot) at: vlv-sink-hot (Hot stop under the sink, rm-kitchen); water that goes round reaches it",
                      query.show(self.house, KINDS, "eq-sink-kitchen"))

    def test_a_drain_that_is_not_for_the_water_of_a_heating_loop_is_fine(self):
        self.add("equipment", "id: eq-chiller, room: rm-kitchen, supply: [pipe-back]",
                 "id: eq-coil-a, room: rm-living, supply: [pipe-flow], drain: pipe-drain-main",  # for what condenses on it
                 "id: eq-coil-b, room: rm-kitchen, supply: [pipe-flow], drain: pipe-drain-main",  # nobody wrote its way back
                 "id: eq-tank, room: rm-kitchen, supply: [pipe-heater-cold, pipe-flow], drain: pipe-drain-main")
        self.add("pipes", "id: pipe-flow, carries: cold, source: eq-chiller", "id: pipe-back, carries: cold, source: eq-coil-a")
        self.fine()

    def test_values_of_the_wrong_shape_are_reported_by_the_schema_only(self):
        self.misshape()
        found = self.problems()
        self.assertEqual(len(found), 7, found)
        self.assertFalse([p for p in found if "checks stopped" in p])

    def test_the_known_waters_are_those_of_the_schema(self):
        self.assertEqual(set(KINDS["pipes"]["fields"]["carries"]["enum"]), water.KNOWN)

    def test_the_policy_seals_none_of_the_names(self):
        sealed = tomllib.loads((ROOT / "policy.toml").read_text())["spec"]["sealed_fields"]
        self.assertEqual(spec.sealed_word_fields(KINDS, sealed), [])
        self.assertEqual(spec.validate_house(self.house, KINDS, sealed), [])


class Show(WaterCase):
    MAIN = "vlv-main (Main shut-off, rm-kitchen)"

    def shown(self, eid):
        self.fine()
        return query.show(self.house, KINDS, eid).split("referenced by: ")[1].splitlines()[1:]

    def test_a_sink_names_its_valves_nearest_first_and_the_way_its_water_leaves(self):
        self.assertEqual(self.shown("eq-sink-kitchen"), [
            f"shut off pipe-sink-cold (cold) at: vlv-sink-cold (Cold stop under the sink, rm-kitchen), or {self.MAIN}",
            f"shut off pipe-sink-hot (hot) at: vlv-sink-hot (Hot stop under the sink, rm-kitchen), or vlv-heater, or {self.MAIN}",
            "runs out through: pipe-sink-drain (slope 2.5%), then pipe-drain-main (slope unknown)"])

    def test_a_heater_names_all_it_feeds(self):
        self.assertEqual(self.shown("eq-water-heater"), [
            f"shut off pipe-heater-cold (cold) at: vlv-heater, or {self.MAIN}", "feeds: pipe-hot-main, pipe-sink-hot, eq-sink-kitchen"])

    def test_a_valve_names_all_it_feeds(self):
        self.assertEqual(self.shown("vlv-sink-hot"), ["feeds: pipe-sink-hot, eq-sink-kitchen"])
        self.assertEqual(self.shown("vlv-main"), [
            "feeds: pipe-cold-main, pipe-heater-cold, pipe-sink-cold, eq-water-heater, eq-sink-kitchen, pipe-hot-main, pipe-sink-hot"])

    def test_a_sealed_heating_loop_is_fine_and_a_valve_on_the_pipe_itself_or_its_way_from_the_loop_is_known(self):
        self.add("equipment", "id: eq-boiler, room: rm-kitchen, supply: [pipe-back], drain: pipe-drain-main",
                 "id: eq-radiator, room: rm-living, supply: [pipe-flow]", "id: eq-towel-rail, room: rm-living, supply: [pipe-rail]")
        self.add("pipes", "id: pipe-flow, carries: hot, source: eq-boiler", "id: pipe-back, carries: hot, source: eq-radiator",
                 "id: pipe-up, carries: hot, branch_of: pipe-flow", "id: pipe-rail, carries: hot, branch_of: pipe-up")
        self.add("valves", "id: vlv-flow, pipe: pipe-flow", "id: vlv-up, pipe: pipe-up")
        end = "; water that goes round reaches it, and the spec does not say where that comes in"
        for eid, wanted in (("eq-radiator", "pipe-flow (hot) at: vlv-flow"), ("eq-boiler", "pipe-back (hot) at: no valve known"),
                            ("eq-towel-rail", "pipe-rail (hot) at: vlv-up, or vlv-flow")):
            self.assertEqual(self.shown(eid)[0], f"shut off {wanted}{end}")

    def test_a_valve_does_not_count_while_a_loop_still_feeds_the_pipe(self):
        self.water(HEATER, "    supply: [pipe-sink-hot]\n")
        self.water("    supply: [pipe-sink-cold, pipe-sink-hot]\n", "    supply: [pipe-mixed]\n")
        self.add("equipment", "id: eq-mixer, room: rm-kitchen, supply: [pipe-sink-cold, pipe-sink-hot]")
        self.add("pipes", "id: pipe-mixed, carries: cold, source: eq-mixer")
        self.assertIn("shut off pipe-mixed (cold) at: no valve known; water that goes round", self.shown("eq-sink-kitchen")[0])
        self.assertTrue(self.shown("pipe-sink-cold")[0].endswith("rm-kitchen)"))  # nothing goes round there

    def test_a_valve_that_comes_or_goes_says_so(self):
        self.water("  - id: vlv-sink-hot\n", "  - {id: vlv-new, pipe: pipe-sink-hot, status: new}\n  - id: vlv-sink-hot\n    status: demolish\n")
        self.assertIn("(hot) at: vlv-new (new), or vlv-sink-hot (Hot stop under the sink, rm-kitchen, demolish), or vlv-heater",
                      "\n".join(self.shown("eq-sink-kitchen")))

    def test_a_drain_names_what_empties_into_it(self):
        self.assertEqual(self.shown("pipe-drain-main"), ["drains: pipe-sink-drain, eq-sink-kitchen",
                                                         "runs out through: pipe-drain-main (slope unknown)"])

    def test_a_device_with_water_is_answered_like_equipment(self):
        self.add("devices", "id: dev-dishwasher, room: rm-kitchen, supply: [pipe-sink-hot], drain: pipe-sink-drain")
        self.assertIn("shut off pipe-sink-hot (hot) at: vlv-sink-hot", "\n".join(self.shown("dev-dishwasher")))
        self.assertIn("feeds: dev-dishwasher, eq-sink-kitchen", self.shown("pipe-sink-hot"))

    def test_a_valve_on_one_of_two_ways_in_does_not_shut_the_water_off(self):
        self.add("equipment", "id: eq-mixer, room: rm-kitchen, supply: [pipe-sink-cold, pipe-sink-hot]")
        self.add("pipes", "id: pipe-warm, carries: hot, source: eq-mixer")
        self.assertEqual(self.shown("pipe-warm")[0], f"shut off pipe-warm (hot) at: {self.MAIN}")

    def test_a_pipe_without_a_valve_says_so(self):
        self.add("pipes", "id: pipe-well, carries: cold", "id: pipe-hose, carries: cold, branch_of: pipe-well")
        self.assertEqual(self.shown("pipe-hose"), ["shut off pipe-hose (cold) at: no valve known", "feeds: nothing"])

    def test_circulating_water_does_not_hide_the_valves_before_the_heater(self):
        self.recirculate("pipe-heater-cold")
        self.assertEqual(self.shown("pipe-hot-main"), [f"shut off pipe-hot-main (hot) at: vlv-heater, or {self.MAIN}",
                                                       "feeds: pipe-return, pipe-sink-hot, eq-water-heater, eq-sink-kitchen"])

    def test_a_spec_that_fails_its_checks_is_shown_too(self):
        self.recirculate()
        self.assertIn("(hot) at: no valve known; water that goes round reaches it", query.show(self.house, KINDS, "pipe-hot-main"))
        self.water("    supply: [pipe-return]\n", HEATER)
        self.misshape()
        for eid in query.index(self.house):
            self.assertIn("referenced by", query.show(self.house, KINDS, eid))

    def test_what_has_no_water_shows_as_before(self):
        for eid in ("dev-fridge", "rm-kitchen", "cir-07"):
            self.assertEqual(self.shown(eid), [], eid)


class Slope(WaterCase):
    def test_the_export_derives_the_slope_of_a_pipe_with_a_length_and_a_fall(self):
        derived = json.loads(export.render(self.house, KINDS))["derived"]
        self.assertEqual(derived["pipe-sink-drain"], {"slope": {"si": 0.025, "unit": "1"}})
        self.assertNotIn("pipe-drain-main", derived)

    def test_a_state_may_ask_for_a_slope(self):
        self.make("flat", "  - {op: set, id: pipe-sink-drain, expect: {fall: 50 mm}, to: {fall: 10 mm}}\n")
        self.assertEqual(self.found(), [])
        path = self.house / "states" / "flat" / "state.yml"
        path.write_text(path.read_text() + "checks:\n  - {id: pipe-sink-drain, derived: slope, is: ge, value: 0.02}\n")
        self.refused("states/flat:", "check failed", "pipe-sink-drain", "slope")
        self.assertEqual(spec.validate_house(self.house, KINDS, SEALED), [])


if __name__ == "__main__":
    unittest.main()
