"""Pipes that name the next one toward the street, valves, what feeds a fixture, where it drains, pumps, vents, gas, and what is refused."""

import json
import tomllib
import unittest

from support import KINDS, ROOT, SEALED
from test_states import StateCase

from tools.house import export, query, spec

SINK_HOT = "  - id: pipe-sink-hot\n    carries: hot\n    branch_of: pipe-hot-main\n"
HOT_MAIN = "  - id: pipe-hot-main\n    carries: hot\n    source: eq-water-heater\n"
HEATER = "    supply: [pipe-heater-cold]\n"


class WaterCase(StateCase):
    """The kitchen of the example house: a cold main, a heater, a sink with a stop on each pipe, and its drain."""

    def water(self, old, new):
        self.edit("systems.yml", old, new)

    def recirculate(self, *feeds):
        self.water(HEATER, f"    supply: [{', '.join((*feeds, 'pipe-return'))}]\n")
        self.more("pipes", "id: pipe-return, carries: hot, branch_of: pipe-hot-main")
        self.more("valves", "id: vlv-return, pipe: pipe-return")

    def basement(self, pump="drain: pipe-lift", **pipes):
        """A sink and a floor drain that a pump lifts to a sewer pipe, which ends in a septic tank; `pipes` replace or add to the pipes."""
        self.more("circuits", "id: cir-32, breaker: 20 A, voltage: 120 V, panel: pnl-main")
        self.more("devices", f"id: dev-ejector, room: rm-kitchen, circuit: cir-32, {pump}")
        self.more("equipment", "id: eq-sink-low, room: rm-kitchen, drain: pipe-low", "id: eq-septic, room: rm-kitchen")
        found = {"low": "carries: drain, into: dev-ejector", "floor": "carries: drain, branch_of: pipe-low",
                 "lift": "carries: drain, branch_of: pipe-sewer, length: 3 m, rise: 2.4 m",
                 "sewer": "carries: drain, into: eq-septic", **pipes}
        self.more("pipes", *(f"id: pipe-{slug}, {rest}" for slug, rest in found.items()))

    def gas(self, heater="supply: [pipe-heater-cold, pipe-heater-gas]"):
        self.water(HEATER, f"    {heater}\n")
        self.more("pipes", "id: pipe-gas-main, carries: gas", "id: pipe-heater-gas, carries: gas, branch_of: pipe-gas-main")
        self.more("valves", "id: vlv-gas, pipe: pipe-gas-main", "id: vlv-heater-gas, pipe: pipe-heater-gas")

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
        self.more("pipes", "id: pipe-old, carries: hot, status: demolish")
        self.fine()

    def test_what_feeds_a_heater_may_be_unknown_or_outside(self):
        self.water(HEATER, "")
        self.fine()

    def test_no_pipe_is_fed_by_a_drain_and_no_drain_empties_into_a_supply(self):
        self.water("    branch_of: pipe-drain-main\n", "    branch_of: pipe-cold-main\n")
        self.one("pipe-sink-drain carries drain but pipe-cold-main carries cold: correct one of them")
        self.water("    carries: drain\n    branch_of: pipe-cold-main\n", "    carries: drain\n    branch_of: pipe-drain-main\n")
        self.more("pipes", "id: pipe-tap, carries: cold, branch_of: pipe-drain-main")
        self.one("pipe-tap carries cold but pipe-drain-main carries drain")

    def test_a_swap_of_supply_and_drain_is_refused(self):
        self.water("    supply: [pipe-sink-cold, pipe-sink-hot]\n    drain: pipe-sink-drain\n",
                   "    supply: [pipe-sink-cold, pipe-sink-drain]\n    drain: pipe-sink-hot\n")
        self.has("eq-sink-kitchen.supply: pipe-sink-drain is a drain")
        self.has("eq-sink-kitchen.drain: pipe-sink-hot carries hot water")
        self.assertEqual(len(self.problems()), 2)

    def test_a_device_is_checked_like_equipment(self):
        self.more("devices", "id: dev-dishwasher, room: rm-kitchen, supply: [pipe-sink-drain]")
        self.one("dev-dishwasher.supply: pipe-sink-drain is a drain")

    def test_a_pipe_starts_at_one_place(self):
        self.water(HOT_MAIN, HOT_MAIN + "    branch_of: pipe-sink-hot\n")
        self.has("pipe-hot-main has both `branch_of` and `source`")

    def test_a_drain_has_no_source_and_a_source_is_a_device_or_equipment(self):
        self.water("  - id: pipe-drain-main\n", "  - id: pipe-drain-main\n    source: eq-sink-kitchen\n")
        self.one("pipe-drain-main.source: a drain has none")
        self.water("    source: eq-sink-kitchen\n", "")
        self.water("source: eq-water-heater", "source: rm-kitchen")
        self.one("pipe-hot-main.source: 'rm-kitchen' is not a dev- or eq- id")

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
        self.more("valves", "id: vlv-x, pipe: pipe-none")
        self.more("pipes", "id: pipe-x, carries: cold, branch_of: pipe-gone", "id: pipe-y, carries: hot, source: eq-gone")
        self.assertEqual(len(self.problems()), 3)
        for words in ("vlv-x.pipe: no element 'pipe-none'", "pipe-x.branch_of: no element 'pipe-gone'", "pipe-y.source: no element 'eq-gone'"):
            self.has(words)

    def test_hot_water_may_circulate(self):
        self.recirculate("pipe-heater-cold")
        self.fine()

    def test_a_sink_is_not_fed_by_water_that_only_goes_round(self):
        self.water(HEATER, "    supply: [pipe-sink-hot]\n")  # mistyped: the heater drinks what it heats
        self.more("equipment", "id: eq-bath, room: rm-living, supply: [pipe-sink-hot], drain: pipe-drain-main")
        self.one("the water of pipe-sink-hot only goes round (eq-water-heater, pipe-hot-main, pipe-sink-hot)", "add the pipe that feeds the loop")
        self.assertIn("shut off pipe-sink-hot (hot) at: vlv-sink-hot (Hot stop under the sink, rm-kitchen); water that goes round reaches it",
                      query.show(self.house, KINDS, "eq-sink-kitchen"))

    def test_a_drain_that_is_not_for_the_water_of_a_heating_loop_is_fine(self):
        self.more("equipment", "id: eq-chiller, room: rm-kitchen, supply: [pipe-back]",
                 "id: eq-coil-a, room: rm-living, supply: [pipe-flow], drain: pipe-drain-main",  # for what condenses on it
                 "id: eq-coil-b, room: rm-kitchen, supply: [pipe-flow], drain: pipe-drain-main",  # nobody wrote its way back
                 "id: eq-tank, room: rm-kitchen, supply: [pipe-heater-cold, pipe-flow], drain: pipe-drain-main")
        self.more("pipes", "id: pipe-flow, carries: cold, source: eq-chiller", "id: pipe-back, carries: cold, source: eq-coil-a")
        self.fine()

    def test_rain_water_that_goes_round_comes_in_through_a_drain(self):
        self.more("equipment", "id: eq-cistern, room: rm-kitchen, supply: [pipe-back]",
                  "id: eq-toilet, room: rm-kitchen, supply: [pipe-rain], drain: pipe-drain-main")
        pipes = ("id: pipe-rain, carries: cold, source: eq-cistern", "id: pipe-back, carries: cold, branch_of: pipe-rain")
        self.more("pipes", *pipes)
        self.one("the water of pipe-rain only goes round")
        self.more("pipes", *pipes, "id: pipe-gutter, carries: drain, into: eq-cistern")
        self.fine()

    def test_a_drain_empties_into_one_device_or_equipment(self):
        self.basement()
        self.fine()
        for low, *words in (("carries: cold, into: eq-septic", "pipe-t.into: only a drain empties into something, and pipe-t carries cold"),
                            ("carries: vent, into: eq-septic", "only a drain empties into something"),
                            ("carries: drain, into: eq-septic, branch_of: pipe-sewer", "pipe-t has both `branch_of` and `into`"),
                            ("carries: drain, into: rm-kitchen", "pipe-t.into: 'rm-kitchen' is not a dev- or eq- id"),
                            ("carries: drain, into: pipe-low", "pipe-t.into: 'pipe-low' is not a dev- or eq- id"),
                            ("carries: drain, into: eq-none", "pipe-t.into: no element 'eq-none'"),
                            ("carries: gone, into: eq-septic", "pipe-t.carries")):
            with self.subTest(low):
                self.basement(t=low)
                self.one(*words)

    def test_the_feeder_of_a_panel_stops_the_pumps_on_it_unless_something_else_feeds_that(self):
        self.basement()
        self.edit("circuits-more.yml", "panel: pnl-main", "panel: pnl-office")
        said = "without it nothing runs out of: dev-ejector, pipe-low, eq-sink-low, pipe-floor"
        for eid in ("cir-32", "cir-office"):
            self.assertIn(said, query.show(self.house, KINDS, eid).splitlines(), eid)
        self.water("fed_from: cir-office", "fed_from: cir-office, also_fed_by: [eq-septic]")
        self.assertIn(said, query.show(self.house, KINDS, "cir-32").splitlines())
        self.assertNotIn("without it", query.show(self.house, KINDS, "cir-office"))

    def test_a_loop_through_a_pump_is_reported_once(self):
        self.basement(lift="carries: drain, branch_of: pipe-low")
        self.one("dev-ejector.drain loops back through dev-ejector -> pipe-lift -> pipe-low -> dev-ejector")
        self.basement(pump="drain: pipe-low")
        self.one("dev-ejector.drain loops back through dev-ejector -> pipe-low -> dev-ejector")
        self.assertIn("runs out through: pipe-low (slope unknown), then dev-ejector", query.show(self.house, KINDS, "eq-sink-low"))

    def test_a_drain_falls_or_is_pumped_up_no_further_than_it_is_long(self):
        for more, *words in (("fall: 0 m, rise: 1 m", "pipe-lift has both `fall` and `rise`"),
                             ("rise: 4 m", "pipe-lift rises further than its `length`"),
                             ("rise: -1 m", "pipe-lift.rise", "outside min 0 mm"),
                             ("fall: 1 m, rise: 101 m", "pipe-lift.rise", "outside max 100 m")):
            with self.subTest(more):
                self.basement(lift=f"carries: drain, branch_of: pipe-sewer, length: 3 m, {more}")
                self.one(*words)

    def test_a_vent_branches_off_a_drain_or_a_vent_or_comes_out_of_a_pit(self):
        self.basement(a="carries: vent, branch_of: pipe-low", b="carries: vent, branch_of: pipe-a", c="carries: vent, source: dev-ejector",
                      d="carries: vent")
        self.fine()
        for other in ("cold", "hot, source: eq-water-heater", "gas"):
            self.basement(a="carries: vent, branch_of: pipe-t", t=f"carries: {other}")
            self.one("pipe-a carries vent but pipe-t carries", "a vent branches off a drain or another vent")
        self.basement(a="carries: vent, branch_of: pipe-low", t="carries: drain, branch_of: pipe-a")
        self.one("pipe-t carries drain but pipe-a carries vent")

    def test_a_vent_neither_feeds_nor_drains(self):
        self.water("supply: [pipe-heater-cold]", "supply: [pipe-heater-cold, pipe-sink-vent]\n    drain: pipe-sink-vent")
        self.has("eq-water-heater.supply: pipe-sink-vent is a vent: leave it out")
        self.has("eq-water-heater.drain: pipe-sink-vent is a vent: name the drain it branches off")
        self.assertEqual(len(self.problems()), 2)

    def test_gas_and_water_do_not_share_a_line(self):
        self.gas()
        self.fine()
        for one, other in (("gas", "pipe-cold-main"), ("cold", "pipe-gas-main"), ("hot", "pipe-gas-main"), ("drain", "pipe-gas-main")):
            with self.edited("systems.yml", "\nvalves:\n", f"\n  - id: pipe-t\n    carries: {one}\n    branch_of: {other}\nvalves:\n"):
                self.one(f"pipe-t carries {one} but {other} carries")
        self.water("    drain: pipe-sink-drain\n", "    drain: pipe-gas-main\n")
        self.one("eq-sink-kitchen.drain: pipe-gas-main carries gas: name it in `supply`")

    def test_a_gas_furnace_may_drain_what_condenses_in_it(self):
        self.gas("supply: [pipe-heater-gas]\n    drain: pipe-drain-main")
        self.fine()

    def test_a_new_field_of_the_wrong_shape_is_reported_once(self):
        self.basement(pump="drain: [pipe-lift]", low="carries: [drain], into: dev-ejector",
                      floor="carries: drain, into: {a: b}, branch_of: pipe-low",
                      lift="carries: drain, into: 7, length: 3 m, rise: [1 m], fall: 1 m",
                      sewer=f"carries: drain, length: 1 m, rise: 1{'0' * 400} m",
                      a="carries: vent, branch_of: [pipe-low]", b="carries: vent, source: 7")
        fields = ["dev-ejector.drain", "pipe-low.carries", "pipe-floor.into", "pipe-lift.into", "pipe-lift.rise", "pipe-sewer.rise",
                  "pipe-a.branch_of", "pipe-b.source"]
        found = self.problems()
        self.assertEqual(sorted(p.split(": ")[1] for p in found), sorted(fields), found)
        for eid in query.index(self.house):
            self.assertIn("referenced by", query.show(self.house, KINDS, eid))

    def test_values_of_the_wrong_shape_are_reported_by_the_schema_only(self):
        self.misshape()
        found = self.problems()
        self.assertEqual(len(found), 7, found)
        self.assertFalse([p for p in found if "checks stopped" in p])

    def test_the_policy_seals_none_of_the_names(self):
        sealed = tomllib.loads((ROOT / "policy.toml").read_text())["spec"]["sealed_fields"]
        self.assertEqual(spec.sealed_word_fields(KINDS, sealed), [])
        self.assertEqual(spec.validate_house(self.house, KINDS, sealed), [])


class Show(WaterCase):
    MAIN = "vlv-main (Main shut-off, rm-kitchen)"

    def shown(self, eid):
        """What `show` adds, less what it says of breakers."""
        self.fine()
        return [line for line in query.show(self.house, KINDS, eid).split("referenced by: ")[1].splitlines()[1:]
                if not line.startswith(("turn off", "or further", "  "))]

    def test_a_sink_names_its_valves_nearest_first_and_the_way_its_water_leaves(self):
        self.assertEqual(self.shown("eq-sink-kitchen"), [
            f"shut off pipe-sink-cold (cold) at: vlv-sink-cold (Cold stop under the sink, rm-kitchen), or {self.MAIN}",
            f"shut off pipe-sink-hot (hot) at: vlv-sink-hot (Hot stop under the sink, rm-kitchen), or vlv-heater, or {self.MAIN}",
            "runs out through: pipe-sink-drain (slope 2.5%), then pipe-drain-main (slope unknown)",
            "vents on the way out: pipe-sink-vent (off pipe-sink-drain)"])

    def test_a_heater_names_all_it_feeds(self):
        self.assertEqual(self.shown("eq-water-heater"), [
            f"shut off pipe-heater-cold (cold) at: vlv-heater, or {self.MAIN}", "feeds: pipe-hot-main, pipe-sink-hot, eq-sink-kitchen"])

    def test_a_valve_names_all_it_feeds_or_on_a_drain_what_it_holds_back(self):
        self.assertEqual(self.shown("vlv-sink-hot"), ["feeds: pipe-sink-hot, eq-sink-kitchen"])
        self.more("valves", "id: vlv-drain, pipe: pipe-sink-drain")
        self.assertEqual(self.shown("vlv-drain"), ["closed, nothing runs out of: pipe-sink-drain, eq-sink-kitchen"])
        self.assertEqual(self.shown("vlv-main"), [
            "feeds: pipe-cold-main, pipe-heater-cold, pipe-sink-cold, eq-water-heater, eq-sink-kitchen, pipe-hot-main, pipe-sink-hot"])

    def test_a_sealed_heating_loop_is_fine_and_a_valve_on_the_pipe_itself_or_its_way_from_the_loop_is_known(self):
        self.more("equipment", "id: eq-boiler, room: rm-kitchen, supply: [pipe-back], drain: pipe-drain-main",
                 "id: eq-radiator, room: rm-living, supply: [pipe-flow]", "id: eq-towel-rail, room: rm-living, supply: [pipe-rail]")
        self.more("pipes", "id: pipe-flow, carries: hot, source: eq-boiler", "id: pipe-back, carries: hot, source: eq-radiator",
                 "id: pipe-up, carries: hot, branch_of: pipe-flow", "id: pipe-rail, carries: hot, branch_of: pipe-up")
        self.more("valves", "id: vlv-flow, pipe: pipe-flow", "id: vlv-up, pipe: pipe-up")
        end = "; water that goes round reaches it, and the spec does not say where that comes in"
        for eid, wanted in (("eq-radiator", "pipe-flow (hot) at: vlv-flow"), ("eq-boiler", "pipe-back (hot) at: no valve known"),
                            ("eq-towel-rail", "pipe-rail (hot) at: vlv-up, or vlv-flow")):
            self.assertEqual(self.shown(eid)[0], f"shut off {wanted}{end}")

    def test_a_valve_does_not_count_while_a_loop_still_feeds_the_pipe(self):
        self.water(HEATER, "    supply: [pipe-sink-hot]\n")
        self.water("    supply: [pipe-sink-cold, pipe-sink-hot]\n", "    supply: [pipe-mixed]\n")
        self.more("equipment", "id: eq-mixer, room: rm-kitchen, supply: [pipe-sink-cold, pipe-sink-hot]")
        self.more("pipes", "id: pipe-mixed, carries: cold, source: eq-mixer")
        self.assertIn("shut off pipe-mixed (cold) at: no valve known; water that goes round", self.shown("eq-sink-kitchen")[0])
        self.assertTrue(self.shown("pipe-sink-cold")[0].endswith("rm-kitchen)"))  # nothing goes round there

    def test_a_valve_that_comes_or_goes_says_so(self):
        self.water("  - id: vlv-sink-hot\n", "  - {id: vlv-new, pipe: pipe-sink-hot, status: new}\n  - id: vlv-sink-hot\n    status: demolish\n")
        self.assertIn("(hot) at: vlv-new (new), or vlv-sink-hot (Hot stop under the sink, rm-kitchen, demolish), or vlv-heater",
                      "\n".join(self.shown("eq-sink-kitchen")))

    def test_a_drain_names_what_empties_into_it(self):
        self.assertEqual(self.shown("pipe-drain-main"), [
            "drains: pipe-pan-lift, pipe-sink-drain, dev-pan-pump, eq-sink-kitchen, pipe-pan-drain",
            "runs out through: pipe-drain-main (slope unknown)"])

    def test_the_way_out_leads_through_a_pump_and_names_its_circuit(self):
        self.basement()
        way = "dev-ejector (needs cir-32), then pipe-lift, then pipe-sewer (slope unknown), then eq-septic"
        self.assertEqual(self.shown("eq-sink-low"), [f"runs out through: pipe-low (slope unknown), then {way}"])
        self.assertEqual(self.shown("pipe-floor"), [
            "drains: nothing", f"runs out through: pipe-floor (slope unknown), then pipe-low (slope unknown), then {way}"])
        self.assertEqual(self.shown("dev-ejector"), ["drains: pipe-low, eq-sink-low, pipe-floor",
                                                     "runs out through: pipe-lift, then pipe-sewer (slope unknown), then eq-septic"])
        self.assertEqual(self.shown("eq-septic"), ["drains: pipe-sewer, pipe-lift, dev-ejector, pipe-low, eq-sink-low, pipe-floor"])
        self.assertEqual(self.shown("cir-32"), ["without it nothing runs out of: dev-ejector, pipe-low, eq-sink-low, pipe-floor"])
        self.more("devices", "id: dev-ejector, room: rm-kitchen")  # nobody wrote its circuit or its way out
        self.assertEqual(self.shown("eq-sink-low"), ["runs out through: pipe-low (slope unknown), then dev-ejector"])
        self.assertEqual(self.shown("cir-32"), [])

    def test_only_what_is_pumped_up_needs_its_circuit(self):
        self.basement(lift="carries: drain, branch_of: pipe-sewer, length: 3 m, fall: 60 mm")  # a garbage disposal
        self.assertEqual(self.shown("eq-sink-low"), [
            "runs out through: pipe-low (slope unknown), then dev-ejector, then pipe-lift (slope 2.0%), then pipe-sewer (slope unknown), "
            "then eq-septic"])
        self.assertEqual(self.shown("cir-32"), [])

    def test_a_circuit_names_the_devices_on_it_that_cannot_drain_without_it(self):
        self.basement(up="carries: drain, branch_of: pipe-sewer, rise: 1 m")
        self.more("devices", "id: dev-ejector, room: rm-kitchen, circuit: cir-32, drain: pipe-lift",
                  "id: dev-toilet, room: rm-kitchen, circuit: cir-32, drain: pipe-up",
                  "id: dev-washer, room: rm-kitchen, circuit: cir-32, drain: pipe-low",
                  "id: dev-dryer, room: rm-kitchen, circuit: cir-32, drain: pipe-sewer")
        self.assertEqual(self.shown("cir-32"), [
            "without it nothing runs out of: dev-ejector, dev-toilet, pipe-low, dev-washer, eq-sink-low, pipe-floor"])

    def test_vents_are_named_where_the_way_out_meets_them(self):
        self.basement(a="carries: vent, branch_of: pipe-sewer, status: new", b="carries: vent, branch_of: pipe-a",
                      c="carries: vent, source: dev-ejector", d="carries: vent, branch_of: pipe-floor")
        beyond = "pipe-c (off dev-ejector), pipe-a (off pipe-sewer, new), pipe-b (off pipe-a)"
        self.assertEqual(self.shown("eq-sink-low")[-1], f"vents on the way out: {beyond}")
        self.assertEqual(self.shown("pipe-floor")[-1], f"vents on the way out: pipe-d (off pipe-floor), {beyond}")
        self.assertEqual(self.shown("pipe-d"), [])

    def test_gas_has_shut_offs_of_its_own_and_hot_water_keeps_those_of_its_cold_pipe(self):
        before = {eid: self.shown(eid) for eid in ("pipe-sink-hot", "eq-sink-kitchen", "pipe-cold-main", "vlv-heater")}
        heater = self.shown("eq-water-heater")
        self.gas()
        for eid, lines in before.items():
            self.assertEqual(self.shown(eid), lines, eid)
        self.assertEqual(self.shown("eq-water-heater"), [
            heater[0], "shut off pipe-heater-gas (gas) at: vlv-heater-gas, or vlv-gas", *heater[1:]])
        self.assertEqual(self.shown("vlv-gas"), ["feeds: pipe-gas-main, pipe-heater-gas, eq-water-heater"])

    def test_a_long_way_out_is_followed_to_its_end(self):
        self.more("devices", *(f"id: dev-p{i}, room: rm-kitchen, drain: pipe-p{i + 1}" for i in range(1200)))
        self.more("pipes", *(f"id: pipe-p{i}, carries: drain, into: dev-p{i}" for i in range(1200)), "id: pipe-p1200, carries: drain")
        self.assertTrue(self.shown("pipe-p0")[-1].endswith("then dev-p1199, then pipe-p1200 (slope unknown)"))

    def test_a_fall_that_cannot_be_is_no_slope(self):
        for fall, slope in (("2.1 m", "105.0%"), ("2.2 m", "unknown"), ("0 m", "0.0%"), ("-5 mm", "unknown")):
            self.water("fall: 50 mm", f"fall: {fall}")
            self.assertIn(f"runs out through: pipe-sink-drain (slope {slope})", query.show(self.house, KINDS, "eq-sink-kitchen"))
            self.water(f"fall: {fall}", "fall: 50 mm")

    def test_a_device_with_water_is_answered_like_equipment(self):
        self.more("devices", "id: dev-dishwasher, room: rm-kitchen, supply: [pipe-sink-hot], drain: pipe-sink-drain")
        self.assertIn("shut off pipe-sink-hot (hot) at: vlv-sink-hot", "\n".join(self.shown("dev-dishwasher")))
        self.assertIn("feeds: dev-dishwasher, eq-sink-kitchen", self.shown("pipe-sink-hot"))

    def test_a_valve_on_one_of_two_ways_in_does_not_shut_the_water_off(self):
        self.more("equipment", "id: eq-mixer, room: rm-kitchen, supply: [pipe-sink-cold, pipe-sink-hot]")
        self.more("pipes", "id: pipe-warm, carries: hot, source: eq-mixer")
        self.assertEqual(self.shown("pipe-warm")[0], f"shut off pipe-warm (hot) at: {self.MAIN}")

    def test_a_drain_that_fills_a_cistern_is_a_way_in_without_a_valve(self):
        pipes = ("id: pipe-top, carries: cold, branch_of: pipe-cold-main", "id: pipe-garden, carries: cold, source: eq-cistern")
        self.more("pipes", *pipes)
        self.more("valves", "id: vlv-top, pipe: pipe-top")
        self.more("equipment", "id: eq-cistern, room: rm-kitchen, supply: [pipe-top]")
        top = f"shut off pipe-top (cold) at: vlv-top, or {self.MAIN}"
        self.assertEqual(self.shown("pipe-garden")[0], f"shut off pipe-garden (cold) at: vlv-top, or {self.MAIN}")
        self.more("pipes", *pipes, "id: pipe-gutter, carries: drain, into: eq-cistern")
        self.assertEqual(self.shown("pipe-garden")[0], "shut off pipe-garden (cold) at: no valve known")
        self.assertEqual(self.shown("eq-cistern"), [top, "feeds: pipe-garden", "drains: pipe-gutter"])

    def test_a_supply_with_the_wrong_kind_written_is_still_a_way_in(self):
        self.more("equipment", "id: eq-mixer, room: rm-kitchen, supply: [pipe-sink-hot, pipe-well]")
        for wrong in ("drain", "vent"):
            self.more("pipes", "id: pipe-warm, carries: hot, source: eq-mixer", f"id: pipe-well, carries: {wrong}")
            self.one(f"eq-mixer.supply: pipe-well is a {wrong}")
            self.assertIn("shut off pipe-warm (hot) at: no valve known", query.show(self.house, KINDS, "pipe-warm"))

    def test_a_pipe_without_a_valve_says_so(self):
        self.more("pipes", "id: pipe-well, carries: cold", "id: pipe-hose, carries: cold, branch_of: pipe-well")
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
        for eid in ("rm-kitchen", "sys-power"):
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
