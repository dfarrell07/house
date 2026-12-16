"""The agent commands: show, refs, list and new (a stub that fails validation until it is filled in)."""

import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from tools.house import query, spec  # noqa: E402

KINDS = spec.load_kinds(ROOT / "schemas" / "kinds.toml")


class Query(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)
        self.house = self.tmp / "example"
        shutil.copytree(ROOT / "fixtures" / "example", self.house)

    def problems(self):
        return spec.validate_house(self.house, KINDS)

    def test_show_prints_the_element_and_what_points_at_it(self):
        out = query.show(self.house, KINDS, "cir-07")
        self.assertIn("systems.yml:3 (circuits)", out)
        self.assertIn("breaker: 20 A", out)
        self.assertIn("referenced by: dev-fridge.circuit", out)
        self.assertIn("referenced by: nothing", query.show(self.house, KINDS, "dev-fridge"))

    def test_refs_cover_lists_and_single_fields(self):
        got = query.refs(self.house, KINDS, "rm-kitchen")
        self.assertEqual(got, [("dev-fridge", "room"), ("eq-sink-kitchen", "room"), ("wall-n-01", "bounds[0]"),
                               ("zn-kitchen-reno", "rooms[0]")])

    def test_refs_reach_nested_items(self):
        kinds = {**KINDS, "walls": {**KINDS["walls"], "fields": {
            **KINDS["walls"]["fields"], "finish": {"items": {"fields": {"room": {"ref": "rm"}}}}}}}
        p = self.house / "spec" / "structure.yml"
        p.write_text(p.read_text().replace("    height: 2.4 m", "    height: 2.4 m\n    finish: {room: rm-kitchen}"))
        self.assertIn(("wall-n-01", "finish.room"), query.refs(self.house, kinds, "rm-kitchen"))

    def test_unknown_element_and_kind_are_reported(self):
        for call in (lambda: query.show(self.house, KINDS, "rm-none"), lambda: query.refs(self.house, KINDS, "rm-none"),
                     lambda: query.listing(self.house, KINDS, "nokind")):
            with self.assertRaises(query.QueryError):
                call()

    def test_list_by_kind_name_or_prefix(self):
        self.assertEqual(query.listing(self.house, KINDS, "rooms"), ["rm-kitchen\trooms\tKitchen"])
        self.assertEqual(query.listing(self.house, KINDS, "rm"), ["rm-kitchen\trooms\tKitchen"])
        self.assertGreater(len(query.listing(self.house, KINDS)), 5)

    def test_find_house_by_name_or_only_one(self):
        self.assertEqual(query.find_house(ROOT, "example"), ROOT / "fixtures" / "example")
        with self.assertRaises(query.QueryError):
            query.find_house(ROOT, "nope")
        self.assertEqual(query.find_house(ROOT).name, "first")

    def test_new_stub_fails_validation_until_filled_in(self):
        path = query.new(self.house, KINDS, "rooms", "rm-den")
        self.assertEqual(path.name, "structure.yml")
        problems = self.problems()
        self.assertTrue(any("rm-den.level" in p and "TODO" in p for p in problems), problems)
        text = path.read_text()
        path.write_text(text.replace("level: TODO", "level: lv-1"))
        self.assertEqual(self.problems(), [])
        self.assertEqual(text.count("\nrooms:\n"), 1)
        self.assertLess(text.index("rm-den"), text.index("walls:"))

    def test_new_list_and_nested_required_fields_get_list_placeholders(self):
        query.new(self.house, KINDS, "zones", "zn-attic")
        problems = self.problems()
        self.assertTrue(any("zn-attic.rooms[0]" in p and "TODO" in p for p in problems), problems)
        self.assertTrue(any("zn-attic.purpose" in p for p in problems), problems)

    def test_new_kind_without_a_file_creates_one(self):
        (self.house / "spec" / "systems.yml").write_text("schema_version: 1\n")
        path = query.new(self.house, KINDS, "circuits", "cir-08")
        self.assertEqual(path.name, "circuits.yml")
        self.assertTrue(any("cir-08.breaker" in p for p in self.problems()))

    def test_new_refuses_bad_ids_duplicates_retired_and_sealed_kinds(self):
        for kind, eid in (("rooms", "wall-x"), ("rooms", "Rm-X"), ("rooms", "rm-kitchen"), ("devices", "dev-oven"),
                          ("cameras", "cam-x"), ("nokind", "no-x")):
            before = (self.house / "spec" / "structure.yml").read_text()
            with self.assertRaises(query.QueryError, msg=eid):
                query.new(self.house, KINDS, kind, eid)
            self.assertEqual((self.house / "spec" / "structure.yml").read_text(), before)


if __name__ == "__main__":
    unittest.main()
