"""Systems (domain, nesting, members), panels (feeding, spaces, load) and the JSON export (deterministic, plain only, derived values, refuses a bad spec)."""

import io
import json
import shutil
import sys
import tomllib
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from test_schema import KINDS, HouseCase  # noqa: E402

from tools.house import __main__ as cli  # noqa: E402
from tools.house import export, spec  # noqa: E402


class Systems(HouseCase):
    def test_fixture_is_valid(self):
        self.assertEqual(self.problems(), [])

    def test_a_parent_must_share_the_domain(self):
        self.edit("systems.yml", "    domain: electrical\n    parent:", "    domain: plumbing\n    parent:")
        self.has("sys-kitchen-power is plumbing but its parent sys-power is electrical")

    def test_parent_loops_are_reported_once(self):
        self.edit("systems.yml", "    members: [cir-07]\n", "    parent: sys-kitchen-power\n    members: [cir-07]\n")
        found = [p for p in self.problems() if "loops back" in p]
        self.assertEqual(len(found), 1)
        self.assertIn("sys-kitchen-power -> sys-power -> sys-kitchen-power", found[0].replace("sys-kitchen-power.parent", ""))

    def test_the_loop_path_starts_at_the_reported_system(self):
        self.edit("systems.yml", "    members: [cir-07]\n", "    parent: sys-kitchen-power\n    members: [cir-07]\n")
        found = [p for p in self.problems() if "loops back" in p][0]
        self.assertIn("sys-kitchen-power.parent loops back through sys-kitchen-power -> sys-power -> sys-kitchen-power", found)

    def test_a_bad_domain_is_reported_once(self):
        self.edit("systems.yml", "    domain: electrical\n    parent:", "    domain: gas\n    parent:")
        self.has("sys-kitchen-power.domain")
        self.assertFalse([p for p in self.problems() if "its parent" in p])

    def test_domains_mirror_the_schema(self):
        from tools.house import derived
        self.assertEqual(derived.DOMAINS, set(KINDS["systems"]["fields"]["domain"]["enum"]))

    def test_a_system_may_not_be_its_own_parent(self):
        self.edit("systems.yml", "    members: [cir-07]\n", "    parent: sys-power\n    members: [cir-07]\n")
        self.has("sys-power.parent", "loops back")

    def test_a_long_chain_is_not_a_loop(self):
        extra = "".join(f"  - id: sys-c{i:02}\n    domain: data\n" + (f"    parent: sys-c{i - 1:02}\n" if i else "") for i in range(60))
        path = self.house / "spec" / "systems.yml"
        path.write_text(path.read_text() + extra)
        self.assertEqual([p for p in self.problems() if "loops" in p], [])

    def test_members_may_name_any_plain_element_but_not_unknown_ones(self):
        self.edit("systems.yml", "members: [dev-fridge]", "members: [dev-fridge, rm-kitchen, wall-n-01]")
        self.assertEqual(self.problems(), [])
        self.edit("systems.yml", "members: [dev-fridge, rm-kitchen, wall-n-01]", "members: [dev-fridge, dev-nothing]")
        self.has("sys-kitchen-power.members[1]")

    def test_domain_is_required_and_closed(self):
        self.edit("systems.yml", "    domain: electrical\n    members: [cir-07]", "    domain: gas\n    members: [cir-07]")
        self.has("sys-power.domain")

    def test_serves_names_zones_only(self):
        self.edit("systems.yml", "serves: [zn-kitchen-reno]", "serves: [rm-kitchen]")
        self.has("sys-kitchen-power.serves[0]")


class Panels(HouseCase):
    """A main panel (240 V, 100 A) with cir-07 on it, and tests that hang a subpanel and more circuits on it."""

    def add(self, kind, *items):
        path = self.house / "spec" / f"{kind}-more.yml"
        path.write_text(f"schema_version: 1\n{kind}:\n" + "".join(f"  - {{{i}}}\n" for i in items))

    def subpanel(self):
        self.add("panels", "id: pnl-sub, main: 60 A, voltage: 240 V, room: rm-office, fed_from: pnl-main")
        self.add("circuits", "id: cir-20, breaker: 30 A, voltage: 240 V, panel: pnl-sub, poles: 2")
        self.add("devices", "id: dev-heater, room: rm-office, circuit: cir-20, load: 3 kW", "id: dev-loose, room: rm-office, load: 9 kW")

    def derived(self):
        self.assertEqual(self.problems(), [])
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
        self.add("circuits", "id: cir-20, breaker: 30 A, voltage: 240 V, panel: pnl-deep")
        self.add("panels", "id: pnl-sub, main: 60 A, voltage: 240 V, fed_from: pnl-main",
                 "id: pnl-deep, main: 40 A, voltage: 240 V, fed_from: pnl-sub")
        self.assertEqual([self.derived()[p]["load"]["si"] for p in ("pnl-main", "pnl-sub", "pnl-deep")], [3700.0, 3000.0, 3000.0])

    def test_what_goes_and_what_replaces_it_are_not_both_a_load(self):
        self.edit("systems.yml", "    load: 700 W\n", "    load: 700 W\n    status: demolish\n")
        self.add("devices", "id: dev-new, room: rm-kitchen, circuit: cir-07, load: 200 W, status: new",
                 "id: dev-kept, room: rm-kitchen, circuit: cir-07, load: 50 W")
        self.assertEqual([self.derived()[e]["load"]["si"] for e in ("cir-07", "pnl-main")], [250.0, 250.0])
        self.edit("systems.yml", "    breaker: 20 A\n", "    breaker: 20 A\n    status: demolish\n")
        self.assertEqual([self.derived()[e]["load"]["si"] for e in ("cir-07", "pnl-main")], [750.0, 0.0])  # the circuit as it is until then

    def test_a_panel_to_be_demolished_carries_nothing_for_the_one_that_feeds_it(self):
        self.subpanel()
        path = self.house / "spec" / "panels-more.yml"
        path.write_text(path.read_text().replace("fed_from: pnl-main}", "fed_from: pnl-main, status: demolish}"))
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
        self.edit("systems.yml", "spaces: 20", "spaces: 3")
        self.add("circuits", "id: cir-20, breaker: 30 A, voltage: 240 V, panel: pnl-main, poles: 2")
        self.assertEqual(self.problems(), [])
        self.edit("systems.yml", "spaces: 3", "spaces: 2")
        self.has("systems.yml:", "pnl-main has 2 spaces but its circuits take 3 (a tandem slot counts as two)")

    def test_a_circuit_to_be_removed_takes_no_space(self):
        self.edit("systems.yml", "spaces: 20", "spaces: 1")
        self.add("circuits", "id: cir-20, breaker: 20 A, voltage: 120 V, panel: pnl-main, status: new")
        self.has("pnl-main has 1 spaces but its circuits take 2")
        self.edit("systems.yml", "  - id: cir-07\n", "  - id: cir-07\n    status: demolish\n")
        self.assertEqual(self.problems(), [])

    def test_the_circuits_of_a_subpanel_take_no_space_in_the_main_panel(self):
        self.subpanel()
        self.edit("systems.yml", "spaces: 20", "spaces: 1")
        self.assertEqual(self.problems(), [])

    def test_a_panel_without_spaces_is_not_counted(self):
        self.edit("systems.yml", "    spaces: 20\n", "")
        self.add("circuits", *(f"id: cir-{i}, breaker: 15 A, voltage: 120 V, panel: pnl-main" for i in range(20, 70)))
        self.assertEqual(self.problems(), [])

    def test_a_breaker_of_four_modules_takes_four_spaces(self):
        self.edit("systems.yml", "spaces: 20", "spaces: 5")
        self.add("circuits", "id: cir-20, breaker: 16 A, voltage: 400 V, panel: pnl-main, poles: 4")  # three phases and the neutral
        self.assertEqual(self.problems(), [])
        self.edit("systems.yml", "spaces: 5", "spaces: 4")
        self.has("pnl-main has 4 spaces but its circuits take 5")

    def test_a_bad_poles_or_spaces_is_reported_once_by_the_schema(self):
        self.edit("systems.yml", "    panel: pnl-main\n", "    panel: pnl-main\n    poles: 5\n")
        self.assertEqual(len(self.problems()), 1)
        self.has("cir-07.poles", "outside max 4")
        self.edit("systems.yml", "    poles: 5\n", "")
        self.edit("systems.yml", "spaces: 20", "spaces: 0")
        self.assertEqual(len(self.problems()), 1)
        self.has("pnl-main.spaces", "outside min 1")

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

    def test_utilisation_is_shown_not_enforced(self):
        self.edit("systems.yml", "load: 700 W", "load: 5000 W")
        self.assertEqual(self.problems(), [])
        self.assertGreater(self.build()["derived"]["cir-07"]["utilisation"]["si"], 1)

    def test_two_runs_are_byte_identical_and_valid_json(self):
        a, b = export.render(self.house, KINDS), export.render(self.house, KINDS)
        self.assertEqual(a, b)
        self.assertTrue(a.endswith("}\n"))
        self.assertEqual(json.loads(a)["export_version"], export.SCHEMA_VERSION)
        self.assertEqual(json.loads(a)["house"]["id"], "example")

    def test_the_export_holds_no_paths_or_timestamps(self):
        text = export.render(self.house, KINDS)
        for word in ("/Users", "tmp", "mtime", "generated"):
            self.assertNotIn(word, text)

    def test_hostile_values_do_not_break_the_export(self):
        self.edit("systems.yml", "load: 700 W", f"load: 1{'0' * 400} W")
        self.assertIsInstance(json.loads(export.render(self.house, KINDS)), dict)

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
        self.assertEqual(self.problems(), [])
        systems = json.loads(export.render(self.house, KINDS))["elements"]["systems"]
        self.assertIsNone(next(s for s in systems if s["id"] == "sys-power")["x-big"])

    def test_quantities_inside_nested_items_are_expanded(self):
        wall = next(w for w in self.build()["elements"]["walls"] if w["id"] == "wall-n-01")
        self.assertNotIn("layers", wall)
        self.edit("structure.yml", "  - id: wall-n-01\n", "  - id: wall-n-01\n    layers: [{material: drywall, thickness: 12.5 mm}]\n")
        wall = next(w for w in self.build()["elements"]["walls"] if w["id"] == "wall-n-01")
        self.assertEqual(wall["layers"], [{"material": "drywall", "thickness": {"text": "12.5 mm", "si": 0.0125, "unit": "m"}}])

    def test_derived_entries_are_plain_si_numbers(self):
        for entry in self.build()["derived"].values():
            for v in entry.values():
                if isinstance(v, dict):
                    self.assertEqual(set(v), {"si", "unit"})

    def test_the_command_refuses_a_spec_that_fails_its_checks(self):
        self.edit("systems.yml", "breaker: 20 A", "breaker: 20 V")
        root = self.tmp / "root"
        shutil.copytree(self.house, root / "fixtures" / "example")
        shutil.copytree(ROOT / "schemas", root / "schemas")
        shutil.copy(ROOT / "policy.toml", root / "policy.toml")
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = cli.run_query(type("A", (), {"cmd": "export", "house": "example"})(), root=root)
        self.assertEqual(code, 1)
        self.assertEqual(out.getvalue(), "")
        self.assertIn("breaker", err.getvalue())

    def test_the_command_prints_the_export_of_a_valid_spec(self):
        out = io.StringIO()
        with redirect_stdout(out):
            code = cli.run_query(type("A", (), {"cmd": "export", "house": "example"})(), root=ROOT)
        self.assertEqual(code, 0)
        self.assertEqual(out.getvalue(), export.render(ROOT / "fixtures" / "example", KINDS))


if __name__ == "__main__":
    unittest.main()
