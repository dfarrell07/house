"""Systems (domain, nesting, members) and the JSON export (deterministic, plain only, derived values, refuses a bad spec)."""

import io
import json
import shutil
import sys
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from test_schema import KINDS, HouseCase  # noqa: E402

from tools.house import __main__ as cli  # noqa: E402
from tools.house import export  # noqa: E402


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
        self.assertAlmostEqual(derived["cir-07"]["utilisation"], 700 / 2400)

    def test_utilisation_is_shown_not_enforced(self):
        self.edit("systems.yml", "load: 700 W", "load: 5000 W")
        self.assertEqual(self.problems(), [])
        self.assertGreater(self.build()["derived"]["cir-07"]["utilisation"], 1)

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
