"""Water: pipes that name the next one toward the street, valves, and what is refused."""

import sys
import tomllib
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from test_schema import KINDS, HouseCase  # noqa: E402


from tools.house import spec, water  # noqa: E402

SINK_HOT = "  - id: pipe-sink-hot\n    carries: hot\n    branch_of: pipe-hot-main\n"
HOT_MAIN = "  - id: pipe-hot-main\n    carries: hot\n    source: eq-water-heater\n"
HEATER = "    supply: [pipe-heater-cold]\n"


class WaterCase(HouseCase):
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
        self.one("pipe-sink-drain falls 50 ft over a length of 2 m")

    def test_dangling_references_are_refused(self):
        self.add("valves", "id: vlv-x, pipe: pipe-none")
        self.add("pipes", "id: pipe-x, carries: cold, branch_of: pipe-gone", "id: pipe-y, carries: hot, source: eq-gone")
        self.assertEqual(len(self.problems()), 3)
        for words in ("vlv-x.pipe: no element 'pipe-none'", "pipe-x.branch_of: no element 'pipe-gone'", "pipe-y.source: no element 'eq-gone'"):
            self.has(words)

    def test_hot_water_may_circulate_but_not_come_from_itself(self):
        self.recirculate("pipe-heater-cold")
        self.fine()

    def test_a_heater_fed_only_by_its_own_water_is_refused(self):
        self.recirculate()
        self.one("eq-water-heater gets water only from itself (eq-water-heater, pipe-return, pipe-hot-main)")

    def test_a_loop_through_two_pieces_of_equipment_is_reported_once(self):
        self.water(HEATER, "    supply: [pipe-soft]\n")
        self.add("equipment", "id: eq-softener, room: rm-kitchen, supply: [pipe-sink-hot]")
        self.add("pipes", "id: pipe-soft, carries: cold, source: eq-softener")
        self.one("eq-softener gets water only from itself")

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


if __name__ == "__main__":
    unittest.main()
