"""Systems (domain, nesting, members), panels (feeding, spaces, load) and the JSON export (deterministic, plain only, derived values, refuses a bad spec)."""

import json
import shutil
import tomllib
import unittest

from support import KINDS, ROOT, HouseCase

from tools.house import export, spec


class Systems(HouseCase):
    def test_a_parent_must_share_the_domain(self):
        self.edit("systems.yml", "    domain: electrical\n    parent:", "    domain: plumbing\n    parent:")
        self.has("sys-kitchen-power is plumbing but its parent sys-power is electrical")

    def test_a_parent_loop_is_reported_once_from_the_system_that_closes_it(self):
        self.edit("systems.yml", "    members: [cir-07]\n", "    parent: sys-kitchen-power\n    members: [cir-07]\n")
        self.one("sys-kitchen-power.parent loops back through sys-kitchen-power -> sys-power -> sys-kitchen-power")
        self.edit("systems.yml", "    parent: sys-kitchen-power\n", "    parent: sys-power\n")
        self.one("sys-power.parent loops back through sys-power -> sys-power")

    def test_a_bad_domain_is_reported_once(self):
        self.edit("systems.yml", "    domain: electrical\n    parent:", "    domain: gas\n    parent:")
        self.one("sys-kitchen-power.domain")  # and not that its parent has another one

    def test_a_long_chain_is_not_a_loop(self):
        extra = "".join(f"  - id: sys-c{i:02}\n    domain: data\n" + (f"    parent: sys-c{i - 1:02}\n" if i else "") for i in range(60))
        path = self.house / "spec" / "systems.yml"
        path.write_text(path.read_text() + extra)
        self.fine()

    def test_members_may_name_any_plain_element_but_not_unknown_ones(self):
        self.edit("systems.yml", "members: [dev-fridge]", "members: [dev-fridge, rm-kitchen, wall-n-01]")
        self.fine()
        self.edit("systems.yml", "members: [dev-fridge, rm-kitchen, wall-n-01]", "members: [dev-fridge, dev-nothing]")
        self.one("sys-kitchen-power.members[1]: no element 'dev-nothing'")



class Panels(HouseCase):
    """A main panel (240 V, 100 A) with cir-07 and a feeder of two spaces on it, and tests that hang a subpanel and more circuits on it."""

    def setUp(self):
        super().setUp()
        (self.house / "spec" / "waste.yml").unlink()  # a pump on cir-07

    def subpanel(self):
        self.more("panels", "id: pnl-sub, main: 60 A, voltage: 240 V, room: rm-office, fed_from: pnl-main")
        self.more("circuits", "id: cir-20, breaker: 30 A, voltage: 240 V, panel: pnl-sub, poles: 2")
        self.more("devices", "id: dev-heater, room: rm-office, circuit: cir-20, load: 3 kW", "id: dev-loose, room: rm-office, load: 9 kW",
                  "id: dev-lamp, room: rm-office, circuit: cir-20")  # nobody knows its load

    def derived(self):
        self.fine()
        return export.build(self.house, KINDS)["derived"]

    def test_a_panel_carries_its_circuits(self):
        self.assertEqual(self.derived()["pnl-main"], {"load": {"si": 700.0, "unit": "W"}, "capacity": {"si": 24000.0, "unit": "VA"},
                                                      "utilisation": {"si": 700 / 24000, "unit": "1"}})

    def test_a_panel_also_carries_the_panels_it_feeds(self):
        self.subpanel()
        derived = self.derived()
        self.assertEqual(derived["pnl-sub"]["load"]["si"], 3000.0)
        self.assertEqual(derived["pnl-main"]["load"]["si"], 3700.0)
        self.assertEqual(derived["cir-20"]["load"]["si"], 3000.0)

    def test_a_subpanel_of_a_subpanel_reaches_the_main_panel(self):
        self.subpanel()
        self.more("circuits", "id: cir-20, breaker: 30 A, voltage: 240 V, panel: pnl-deep")
        self.more("panels", "id: pnl-sub, main: 60 A, voltage: 240 V, fed_from: pnl-main",
                 "id: pnl-deep, main: 40 A, voltage: 240 V, fed_from: pnl-sub")
        self.assertEqual([self.derived()[p]["load"]["si"] for p in ("pnl-main", "pnl-sub", "pnl-deep")], [3700.0, 3000.0, 3000.0])

    def test_what_goes_and_what_replaces_it_are_not_both_a_load(self):
        self.edit("systems.yml", "    load: 700 W\n", "    load: 700 W\n    status: demolish\n")
        self.more("devices", "id: dev-new, room: rm-kitchen, circuit: cir-07, load: 200 W, status: new",
                 "id: dev-kept, room: rm-kitchen, circuit: cir-07, load: 50 W")
        self.assertEqual([self.derived()[e]["load"]["si"] for e in ("cir-07", "pnl-main")], [250.0, 250.0])
        self.edit("systems.yml", "    breaker: 20 A\n", "    breaker: 20 A\n    status: demolish\n")
        self.more("devices", "id: dev-old, room: rm-kitchen, circuit: cir-07, load: 50 W, status: demolish")
        self.assertEqual([self.derived()[e]["load"]["si"] for e in ("cir-07", "pnl-main")], [750.0, 0.0])  # the circuit as it is until then

    def test_a_panel_to_be_demolished_carries_nothing_for_the_one_that_feeds_it(self):
        self.subpanel()
        for kind in ("panels", "circuits", "devices"):  # it goes with all that is on it
            path = self.house / "spec" / f"{kind}-more.yml"
            path.write_text(path.read_text().replace("}", ", status: demolish}"))
        self.assertEqual([self.derived()[e]["load"]["si"] for e in ("pnl-main", "pnl-sub")], [700.0, 3000.0])

    def test_an_overloaded_panel_is_shown_not_refused(self):
        self.edit("systems.yml", "load: 700 W", "load: 30 kW")
        self.assertEqual(self.derived()["pnl-main"]["utilisation"]["si"], 1.25)

    def test_fed_from_may_not_loop(self):
        self.subpanel()
        self.edit("systems.yml", "    main: 100 A\n", "    main: 100 A\n    fed_from: pnl-sub\n")
        self.has("pnl-main.fed_from loops back through pnl-main -> pnl-sub -> pnl-main")
        self.assertEqual(len([p for p in self.problems() if "loops back" in p]), 1)
        export.build(self.house, KINDS)  # ends, though the command refuses such a spec before it gets here

    def test_circuits_may_fill_a_panel_but_not_overfill_it(self):
        self.edit("systems.yml", "spaces: 20", "spaces: 5")
        self.more("circuits", "id: cir-20, breaker: 30 A, voltage: 240 V, panel: pnl-main, poles: 2")
        self.fine()
        self.edit("systems.yml", "spaces: 5", "spaces: 4")
        self.has("systems.yml:", "pnl-main has 4 spaces but its circuits take 5 (a tandem slot counts as two)")

    def test_a_circuit_to_be_removed_takes_no_space(self):
        self.edit("systems.yml", "spaces: 20", "spaces: 3")
        self.more("circuits", "id: cir-20, breaker: 20 A, voltage: 120 V, panel: pnl-main, status: new")
        self.has("pnl-main has 3 spaces but its circuits take 4")
        self.edit("systems.yml", "  - id: cir-07\n", "  - id: cir-07\n    status: demolish\n")
        self.edit("systems.yml", "    circuit: cir-07\n", "    circuit: cir-20\n")
        self.fine()

    def test_the_circuits_of_a_subpanel_take_no_space_in_the_main_panel(self):
        self.subpanel()
        self.edit("systems.yml", "spaces: 20", "spaces: 3")
        self.fine()

    def test_a_panel_without_spaces_is_not_counted(self):
        self.edit("systems.yml", "    spaces: 20\n", "")
        self.more("circuits", *(f"id: cir-{i}, breaker: 15 A, voltage: 120 V, panel: pnl-main" for i in range(20, 70)))
        self.fine()

    def test_a_breaker_of_four_modules_takes_four_spaces(self):
        self.edit("systems.yml", "spaces: 20", "spaces: 7")
        self.more("circuits", "id: cir-20, breaker: 16 A, voltage: 400 V, panel: pnl-main, poles: 4")  # three phases and the neutral
        self.fine()
        self.edit("systems.yml", "spaces: 7", "spaces: 6")
        self.has("pnl-main has 6 spaces but its circuits take 7")

    def test_poles_or_spaces_out_of_range_are_reported_once_by_the_schema(self):
        for old, new, *words in (("panel: pnl-main\n", "panel: pnl-main\n    poles: 5\n", "cir-07.poles", "outside max 4"),
                                 ("panel: pnl-main\n", "panel: pnl-main\n    poles: 0\n", "cir-07.poles", "outside min 1"),
                                 ("spaces: 20", "spaces: 0", "pnl-main.spaces", "outside min 1")):
            with self.subTest(new=new), self.edited("systems.yml", old, new):
                self.one(*words)

    def test_a_circuit_names_a_panel_only(self):
        self.edit("systems.yml", "panel: pnl-main", "panel: rm-kitchen")
        self.has("cir-07.panel", "is not a pnl- id")

    def test_the_policy_seals_none_of_the_names(self):
        sealed = tomllib.loads((ROOT / "policy.toml").read_text())["spec"]["sealed_fields"]
        self.subpanel()
        self.assertEqual(spec.sealed_word_fields(KINDS, sealed), [])
        self.assertEqual(spec.validate_house(self.house, KINDS, sealed), [])


class Export(HouseCase):
    def build(self):
        return export.build(self.house, KINDS)

    def test_quantities_carry_text_si_and_unit(self):
        circuits = self.build()["elements"]["circuits"]
        self.assertEqual(circuits[0]["breaker"], {"text": "20 A", "si": 20.0, "unit": "A"})

    def test_units_are_converted_exactly(self):
        self.edit("systems.yml", "load: 700 W", "load: 1 kW")
        d = next(x for x in self.build()["elements"]["devices"] if x["id"] == "dev-fridge")
        self.assertEqual(d["load"]["si"], 1000.0)

    def test_derived_values(self):
        derived = self.build()["derived"]
        self.assertEqual(derived["rm-kitchen"]["area"]["si"], 12.0)
        self.assertEqual(derived["wall-n-01"]["length"]["si"], 4.0)
        self.assertEqual(derived["cir-07"]["load"]["si"], 700.0)
        self.assertEqual(derived["cir-07"]["capacity"]["si"], 2400.0)
        self.assertAlmostEqual(derived["cir-07"]["utilisation"]["si"], 700 / 2400)
        self.assertEqual(derived["cir-07"]["utilisation"]["unit"], "1")

    def test_it_is_stable_json_that_names_the_house_and_no_place_on_this_computer(self):
        text = export.render(self.house, KINDS)
        moved = self.tmp / "elsewhere" / "example"
        shutil.copytree(self.house, moved)
        self.assertEqual(export.render(moved, KINDS), text)
        self.assertNotIn(str(self.tmp), text)
        self.assertTrue(text.endswith("}\n"))
        found = json.loads(text)
        self.assertEqual((found["export_version"], found["house"]["id"], set(found)), (1, "example", {"export_version", "house", "elements", "derived"}))

    def test_a_value_beyond_what_a_number_holds_is_null(self):
        self.edit("systems.yml", "load: 700 W", f"load: 1{'0' * 400} W")
        found = json.loads(export.render(self.house, KINDS))
        load = next(d for d in found["elements"]["devices"] if d["id"] == "dev-fridge")["load"]
        self.assertEqual(load, {"text": f"1{'0' * 400} W", "si": None, "unit": "W"})
        self.assertEqual(found["derived"]["cir-07"]["load"], {"si": None, "unit": "W"})

    def test_house_name_reads_as_check_reads_it(self):
        path = self.house / "house.yml"
        text = path.read_text()
        for written, wanted in (("2026-01-01", "2026-01-01"), ("no", "no")):
            lines = [f"name: {written}" if x.startswith("name:") else x for x in text.splitlines()]
            path.write_text("\n".join(lines) + "\n")
            self.assertEqual(json.loads(export.render(self.house, KINDS))["house"]["name"], wanted)

    def test_sealed_kinds_are_skipped_by_build_itself(self):
        kinds = {**KINDS, "systems": {**KINDS["systems"], "sealed": True}}
        self.assertNotIn("systems", export.build(self.house, kinds)["elements"])

    def test_out_of_range_float_in_a_free_form_field_exports_as_null(self):
        self.edit("systems.yml", "    domain: electrical\n    members: [cir-07]", f"    domain: electrical\n    x-big: 1{'0' * 400}.0\n    members: [cir-07]")
        self.fine()
        systems = json.loads(export.render(self.house, KINDS))["elements"]["systems"]
        self.assertIsNone(next(s for s in systems if s["id"] == "sys-power")["x-big"])

    def test_quantities_inside_nested_items_are_expanded(self):
        wall = next(w for w in self.build()["elements"]["walls"] if w["id"] == "wall-n-01")
        self.assertNotIn("layers", wall)
        self.edit("structure.yml", "  - id: wall-n-01\n", "  - id: wall-n-01\n    layers: [{material: drywall, thickness: 12.5 mm}]\n")
        wall = next(w for w in self.build()["elements"]["walls"] if w["id"] == "wall-n-01")
        self.assertEqual(wall["layers"], [{"material": "drywall", "thickness": {"text": "12.5 mm", "si": 0.0125, "unit": "m"}}])

    def test_the_command_refuses_a_spec_that_fails_its_checks(self):
        self.edit("systems.yml", "breaker: 20 A", "breaker: 20 V")
        code, out, err = self.command("export")
        self.assertEqual((code, out), (1, ""))
        self.assertIn("breaker", err)

    def test_the_command_prints_the_export_of_a_valid_spec(self):
        self.assertEqual(self.command("export")[:2], (0, export.render(self.house, KINDS)))


if __name__ == "__main__":
    unittest.main()
