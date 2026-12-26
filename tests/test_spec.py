import shutil
import sys
import tempfile
import unittest
from fractions import Fraction
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from tools.house import __main__ as cli  # noqa: E402
from tools.foundation import policy
from tools.house import spec, units  # noqa: E402

KINDS = spec.load_kinds(ROOT / "schemas" / "kinds.toml")
SEALED = {"address", "latitude", "lat", "zip", "door_code", "true_north", "alarm_code"}


class Units(unittest.TestCase):
    def test_imperial_kept_exact(self):
        self.assertEqual(units.to_si("36 in", "length"), Fraction(9144, 10000))

    def test_wrong_dimension_refused(self):
        with self.assertRaises(units.UnitError):
            units.parse("20 A", "length")

    def test_bare_number_and_unknown_unit_refused(self):
        for bad in ("0.91", "3 furlongs", 5, "m 3"):
            with self.assertRaises(units.UnitError, msg=repr(bad)):
                units.parse(bad)


class Spec(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.house = self.tmp / "example"
        shutil.copytree(ROOT / "fixtures" / "example", self.house)

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def run_check(self):
        return spec.validate_house(self.house, KINDS, SEALED)

    def edit(self, name, old, new):
        p = self.house / "spec" / name
        text = p.read_text()
        self.assertIn(old, text)
        p.write_text(text.replace(old, new))

    def test_fixture_is_valid(self):
        self.assertEqual(self.run_check(), [])

    def test_bare_number_refused(self):
        self.edit("systems.yml", "breaker: 20 A", "breaker: 20")
        self.assertTrue(any("breaker" in p for p in self.run_check()))

    def test_wrong_dimension_refused(self):
        self.edit("systems.yml", "load: 700 W", "load: 700 A")
        self.assertTrue(any("expected power" in p for p in self.run_check()))

    def test_dangling_reference_refused(self):
        self.edit("systems.yml", "circuit: cir-07", "circuit: cir-99")
        self.assertTrue(any("cir-99" in p for p in self.run_check()))

    def test_reference_to_wrong_kind_refused(self):
        self.edit("systems.yml", "room: rm-kitchen\n    load", "room: cir-07\n    load")
        self.assertTrue(any("not a rm- id" in p for p in self.run_check()))

    def test_duplicate_id_refused(self):
        self.edit("structure.yml", "  - id: wall-n-01", "  - id: wall-x\n    level: lv-1\n  - id: wall-x")
        self.assertTrue(any("duplicate id 'wall-x'" in p for p in self.run_check()))

    def test_prefix_must_match_kind(self):
        self.edit("structure.yml", "id: wall-n-01", "id: rm-wall")
        self.assertTrue(any("starting wall-" in p for p in self.run_check()))

    def test_duplicate_yaml_key_refused(self):
        self.edit("structure.yml", "    elevation: 0 m\n", "    elevation: 0 m\n    elevation: 1 m\n")
        self.assertTrue(any("duplicate key" in p for p in self.run_check()))

    def test_yaml_1_1_booleans_stay_text(self):
        self.edit("structure.yml", "    elevation: 0 m\n", "    elevation: 0 m\n    note: no\n")
        doc = spec.load_yaml(self.house / "spec" / "structure.yml")
        self.assertEqual(doc["levels"][0]["note"], "no")

    def test_sealed_only_field_refused(self):
        self.edit("structure.yml", "    elevation: 0 m\n", "    elevation: 0 m\n    address: x\n")
        self.assertTrue(any("sealed data only" in p for p in self.run_check()))

    def test_sealed_key_at_any_depth_case_insensitive_and_in_house_yml(self):
        self.edit("structure.yml", "    elevation: 0 m\n", "    elevation: 0 m\n    notes:\n      Address: x\n")
        self.assertTrue(any("'address' belongs in sealed" in p for p in self.run_check()))
        (self.house / "house.yml").write_text((self.house / "house.yml").read_text() + "latitude: 1\n")
        self.assertTrue(any("'latitude'" in p for p in self.run_check()))

    def test_yaml_extension_is_validated_too(self):
        (self.house / "spec" / "x.yaml").write_text("schema_version: 1\nlevels:\n  - id: lv-bad id\n")
        self.assertTrue(any("x.yaml" in p for p in self.run_check()))

    def test_odd_inputs_report_not_crash(self):
        (self.house / "spec" / "a.yml").write_bytes(b"\xff\xfe")
        (self.house / "spec" / "b.yml").write_text("? [1]\n: 2\n")
        (self.house / "spec" / "c.yml").write_text("schema_version: 1\nrooms:\n  - id: rm-a\n    level: {x: 1}\n")
        (self.house / "spec" / "d.yml").write_text("schema_version: 1\nrooms:\n  - &a {id: rm-b}\n  - *a\n")
        problems = self.run_check()
        for name in "abcd":
            self.assertTrue(any(f"{name}.yml" in p for p in problems), name)

    def test_uppercase_extension_and_empty_files_are_not_skipped(self):
        (self.house / "spec" / "X.YML").write_text("schema_version: 1\nrooms:\n  - id: rm-q\n    address: x\n")
        (self.house / "spec" / "e.yml").write_text("")
        problems = self.run_check()
        self.assertTrue(any("X.YML" in p and "address" in p for p in problems))
        self.assertTrue(any("e.yml" in p and "empty" in p for p in problems))

    def test_explicit_tags_depth_and_lookalike_keys_report_not_crash_or_pass(self):
        cases = {
            "t1.yml": "schema_version: 1\nnote: !!set {address: null}\n",
            "t2.yml": "schema_version: 1\nn: !!int abc\n",
            "t3.yml": "schema_version: 1\nb: !!bool maybe\n",
            "t4.yml": "schema_version: 1\nn: " + "[" * 2000 + "]" * 2000 + "\n",
            "t5.yml": "schema_version: 1\nrooms:\n  - id: rm-a\n    ａddress: x\n",
            "t6.yml": "schema_version: 1\nrooms:\n  - id: rm-b\n    street_address: x\n    zip: 1\n    homeaddress: y\n",
        }
        for name, text in cases.items():
            (self.house / "spec" / name).write_text(text)
        problems = self.run_check()
        for name in cases:
            self.assertTrue(any(f"{name}:" in p for p in problems), name)
        self.assertEqual(sum("t6.yml" in p and "sealed data only" in p for p in problems), 3)
        self.assertTrue(any("t1.yml" in p and "explicit tag" in p for p in problems))
        for key in ("door-code", "doorcode", "true-north", "truenorth", "alarmcode"):
            (self.house / "spec" / "k.yml").write_text(f"schema_version: 1\nrooms:\n  - id: rm-k\n    {key}: 1\n")
            self.assertTrue(any("k.yml" in p and "sealed data only" in p for p in self.run_check()), key)

    def test_a_file_called_only_by_its_extension_is_read(self):
        (self.house / "spec" / ".yml").write_text("schema_version: 1\nrooms:\n  - {id: rm-h, level: lv-1, address: x}\n")
        (self.house / ".yaml").write_text("door_code: 1\n")
        problems = self.run_check()
        self.assertTrue(any("spec/.yml" in p and "sealed data only" in p for p in problems), problems)
        self.assertTrue(any("example/.yaml" in p and "sealed data only" in p for p in problems), problems)

    def test_sealed_key_in_other_plain_yaml_of_the_house_is_found(self):
        (self.house / "notes.yml").write_text("owner:\n  - door_code: 1\n")
        self.assertTrue(any("notes.yml" in p and "door_code" in p for p in self.run_check()))

    def test_sealed_key_nested_in_a_list(self):
        (self.house / "spec" / "n.yml").write_text("schema_version: 1\nrooms:\n  - id: rm-n\n    tags: [{lat: 1}]\n")
        self.assertTrue(any("n.yml" in p and "'lat'" in p for p in self.run_check()))

    def test_trailing_newline_in_id_refused(self):
        (self.house / "spec" / "e.yml").write_text('schema_version: 1\nlevels:\n  - id: "lv-z\n"\n')
        self.assertTrue(any("e.yml" in p for p in self.run_check()))

    def test_schema_version_true_refused(self):
        self.edit("structure.yml", "schema_version: 1", "schema_version: true")
        self.assertTrue(any("schema_version" in p for p in self.run_check()))

    def test_dates_stay_text(self):
        self.edit("structure.yml", "    elevation: 0 m\n", "    elevation: 0 m\n    built: 2026-12-15\n    t: 1:30\n")
        doc = spec.load_yaml(self.house / "spec" / "structure.yml")
        self.assertEqual((doc["levels"][0]["built"], doc["levels"][0]["t"]), ("2026-12-15", "1:30"))

    def test_unknown_kind_refused(self):
        self.edit("structure.yml", "levels:", "levelz:")
        self.assertTrue(any("unknown kind" in p for p in self.run_check()))

    def test_house_id_must_match_directory(self):
        (self.house / "house.yml").write_text((self.house / "house.yml").read_text().replace("id: example", "id: other"))
        self.assertTrue(any("directory name" in p for p in self.run_check()))


class Policy(unittest.TestCase):
    FILES = {"allow": ["*.md", "*.yml", "*.age"], "deny": ["**/private/**"], "max_mib": 1}

    def test_allowed_denied_unlisted(self):
        v = policy.violations(["a.md", "houses/x/spec/a.yml", "x/private/a.yml", "photo.jpg", "d/data.age"], self.FILES)
        self.assertEqual(sorted(p.split(":")[0] for p in v), ["photo.jpg", "x/private/a.yml"])

    def test_globstar_matches_zero_directories(self):
        self.assertTrue(policy._match("**/private/**", "private/a"))

    def test_deny_reaches_any_depth_and_case(self):
        pol = {"allow": ["*.yml", "*.py", "*.md"], "deny": ["**/private/**", "**/build/**", "**/originals/**"]}
        for path in ("houses/x/private/a/b.yml", "a/build/x/y.py", "Originals/2024/x.md"):
            v = policy.violations([path], pol)
            self.assertEqual(len(v), 1, path)
            self.assertIn("denied", v[0])

    def test_repository_passes_its_own_gate(self):
        self.assertEqual(cli.check(ROOT), [])


if __name__ == "__main__":
    unittest.main()
