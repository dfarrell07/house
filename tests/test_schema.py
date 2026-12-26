"""The closed spec schema: typed fields, required fields, bounds, nested items, reference lists, and kinds.toml itself."""

import re
import shutil
import sys
import tempfile
import unittest
from fractions import Fraction
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from tools.foundation import policy  # noqa: E402
from tools.house import query, spec, units  # noqa: E402

KINDS = spec.load_kinds(ROOT / "schemas" / "kinds.toml")
SEALED = {"camera", "address", "latitude", "lat", "zip", "door_code", "true_north", "alarm_code"}


class HouseCase(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)
        self.house = self.tmp / "example"
        shutil.copytree(ROOT / "fixtures" / "example", self.house)

    def problems(self, kinds=KINDS):
        return spec.validate_house(self.house, kinds, SEALED)

    def edit(self, name, old, new):
        p = self.house / "spec" / name
        text = p.read_text()
        self.assertIn(old, text)
        p.write_text(text.replace(old, new))

    def has(self, *words):
        found = [p for p in self.problems() if all(w in p for w in words)]
        self.assertTrue(found, f"no problem with {words}: {self.problems()}")
        return found[0]


class ClosedSchema(HouseCase):
    def test_negative_thickness_refused(self):
        self.edit("structure.yml", "thickness: 140 mm", "thickness: -140 mm")
        self.has("wall-n-01.thickness", "outside min")

    def test_below_min_and_above_max_refused(self):
        self.edit("structure.yml", "thickness: 140 mm", "thickness: 0 mm")
        self.has("wall-n-01.thickness", "outside min")
        self.edit("structure.yml", "elevation: 0 m", "elevation: 5000 m")
        self.has("lv-1.elevation", "outside max")

    def test_negative_allowed_only_where_min_says_so(self):
        self.edit("structure.yml", "elevation: 0 m", "elevation: -2.5 m")
        self.assertEqual(self.problems(), [])

    def test_misspelled_key_names_file_element_and_closest_field(self):
        self.edit("structure.yml", "    height: 2.4 m", "    heigth: 2.4 m\n    height: 2.4 m")
        msg = self.has("wall-n-01: unknown field 'heigth'")
        self.assertIn("structure.yml", msg)
        self.assertIn("wall-n-01", msg)
        self.assertIn("did you mean 'height'", msg)

    def test_unknown_field_without_close_match_has_no_suggestion(self):
        self.edit("structure.yml", "    height: 2.4 m", "    qqqqqq: 1\n    height: 2.4 m")
        self.assertNotIn("did you mean", self.has("unknown field 'qqqqqq'"))

    def test_x_keys_are_free_but_still_scanned_for_sealed_words(self):
        self.edit("structure.yml", "    height: 2.4 m", "    x-old-id: 7\n    height: 2.4 m")
        self.assertEqual(self.problems(), [])
        self.edit("structure.yml", "    x-old-id: 7", "    x-address: 7")
        self.has("'x-address'", "sealed data only")

    def test_dangling_reference_refused(self):
        self.edit("structure.yml", "    level: lv-1\n    name: Kitchen", "    level: lv-9\n    name: Kitchen")
        self.has("rm-kitchen.level", "lv-9")

    def test_nested_bad_quantity_and_unknown_nested_field(self):
        self.edit("structure.yml", "    path: [[0 m, 0 m], [4 m, 0 m]]\n",
                  "    path: [[0 m, 0 m], [4 m, 0 m]]\n    layers:\n      - {material: drywall, thickness: banana}\n"
                  "      - {material: brick, thickness: 90 mm, colour: red}\n      - {thickness: 12 mm}\n")
        self.has("wall-n-01.layers[0].thickness", "not a quantity")
        self.has("wall-n-01.layers[1]", "unknown field 'colour'")
        self.has("wall-n-01.layers[2]", "missing required field 'material'")

    def test_openings_nested_under_a_wall_are_not_a_field(self):
        self.edit("structure.yml", "    height: 2.4 m\n",
                  "    height: 2.4 m\n    openings: [{id: op-x, width: banana, wall: wall-zzz}]\n")
        self.has("wall-n-01", "unknown field 'openings'")

    def test_missing_required_level_refused(self):
        self.edit("structure.yml", "    level: lv-1\n    name: Kitchen", "    name: Kitchen")
        self.has("rm-kitchen", "missing required field 'level'")

    def test_type_checks(self):
        self.edit("structure.yml", "order: 1", "order: 1.5")
        self.edit("structure.yml", "elevation: 0 m", "elevation: 0 m\n    status: planned\n    notes: [a]")
        self.has("lv-1.order", "whole number")
        self.has("lv-1.status", "is not one of existing, new, demolish")
        self.has("lv-1.notes", "must be text")

    def test_element_without_id_is_labelled_by_position(self):
        self.edit("structure.yml", "  - id: wall-n-01\n", "  - kind: x\n")
        self.has("walls[0]", "unknown field 'kind'")

    def test_problems_name_the_line(self):
        self.edit("structure.yml", "thickness: 140 mm", "thickness: -140 mm")
        text = (self.house / "spec" / "structure.yml").read_text().splitlines()
        line = 1 + next(i for i, t in enumerate(text) if "thickness: -140" in t)
        self.has(f"structure.yml:{line}: wall-n-01.thickness")
        self.edit("structure.yml", "  - id: wall-n-01", "  - id: wall-n-01\n    heigth: 1 m")
        text = (self.house / "spec" / "structure.yml").read_text().splitlines()
        line = 1 + next(i for i, t in enumerate(text) if "heigth" in t)
        self.has(f"structure.yml:{line}: wall-n-01", "unknown field 'heigth'")


class NegativeRule(HouseCase):
    """Dim fields without `min` refuse values below zero in SI, so -5 degC passes and -500 degC does not."""

    def kinds(self):
        k = dict(KINDS)
        k["rooms"] = {**KINDS["rooms"], "fields": {**KINDS["rooms"]["fields"], "gap": {"dim": "length"},
                                                    "temp": {"dim": "temperature"}}}
        return k

    def room(self, **fields):
        shutil.copy(ROOT / "fixtures" / "example" / "spec" / "structure.yml", self.house / "spec" / "structure.yml")
        extra = "".join(f"\n    {k}: {v}" for k, v in fields.items())
        self.edit("structure.yml", "    name: Kitchen\n", f"    name: Kitchen{extra}\n")
        return spec.validate_house(self.house, self.kinds(), SEALED)

    def test_negative_length_without_min_refused(self):
        self.assertTrue(any("rm-kitchen.gap" in p and "negative" in p for p in self.room(gap="-1 m")))

    def test_zero_and_positive_pass(self):
        self.assertEqual(self.room(gap="0 m", temp="21 degC"), [])

    def test_below_freezing_is_not_negative_but_below_absolute_zero_is(self):
        self.assertEqual(self.room(temp="-5 degC"), [])
        self.assertTrue(any("rm-kitchen.temp" in p and "negative" in p for p in self.room(temp="-500 degC")))


class ReferenceLists(HouseCase):
    def test_list_reference_valid_and_validated_elementwise(self):
        self.assertEqual(self.problems(), [])
        self.edit("structure.yml", "bounds: [rm-kitchen]", "bounds: [rm-kitchen, rm-nowhere, lv-1]")
        self.has("wall-n-01.bounds[1]", "rm-nowhere")
        self.has("wall-n-01.bounds[2]", "not a rm- id")

    def test_duplicates_and_non_lists_refused(self):
        self.edit("structure.yml", "bounds: [rm-kitchen]", "bounds: [rm-kitchen, rm-kitchen]")
        self.has("bounds[1]", "duplicate reference")
        self.edit("structure.yml", "bounds: [rm-kitchen, rm-kitchen]", "bounds: rm-kitchen")
        self.has("wall-n-01.bounds", "must be a list")

    def test_single_reference_field_refuses_a_list(self):
        self.edit("systems.yml", "circuit: cir-07", "circuit: [cir-07]")
        self.has("dev-fridge.circuit", "must be one id")


class SealedKinds(HouseCase):
    def test_sealed_kind_in_a_plain_file_names_the_kind(self):
        (self.house / "spec" / "sec.yml").write_text(
            "schema_version: 1\ncameras:\n  - id: cam-door\n    room: rm-kitchen\n    camera_id: abc\n")
        found = [p for p in self.problems() if "sec.yml" in p]
        self.assertEqual(len(found), 1, found)
        self.assertIn("kind 'cameras' is sealed", found[0])

    def test_plain_element_cannot_refer_to_a_sealed_element(self):
        (self.house / "spec" / "sec.yml").write_text("schema_version: 1\ncameras:\n  - {id: cam-door, room: rm-kitchen}\n")
        self.edit("systems.yml", "circuit: cir-07", "circuit: cam-door")
        self.has("dev-fridge.circuit", "plain data cannot refer to a sealed kind")

    def test_sealed_kind_may_declare_words_a_plain_kind_may_not(self):
        self.assertIn("camera_id", KINDS["cameras"]["fields"])
        self.assertEqual(spec.sealed_word_fields(KINDS, {"camera", "key", "code"}), [])

    def test_sealed_words_still_refuse_undeclared_keys(self):
        self.edit("structure.yml", "    height: 8 ft", "    height: 8 ft\n    camera_id: 3")
        self.has("'camera_id'", "sealed data only")
        self.has("unknown field 'camera_id'")


class Lifecycle(HouseCase):
    def test_retired_id_cannot_be_reused(self):
        self.edit("systems.yml", "  - id: dev-fridge", "  - id: dev-oven\n    room: rm-kitchen\n  - id: dev-fridge")
        self.has("dev-oven", "retired")

    def test_retired_file_shape_is_checked(self):
        r = self.house / "retired.yml"
        for text in ("schema_version: 1\nretired: x\n", "schema_version: 1\nretired:\n  - {id: nope-x}\n",
                     "schema_version: 1\nretired:\n  - {id: dev-a}\n  - {id: dev-a}\n",
                     "schema_version: 1\nretired:\n  - {id: dev-a, why: x}\n", "retired: []\n"):
            r.write_text(text)
            self.assertTrue(any("retired.yml" in p for p in self.problems()), text)
        r.write_text("schema_version: 1\nretired: []\n")
        self.assertEqual(self.problems(), [])

    def test_retired_file_is_scanned_for_sealed_keys(self):
        (self.house / "retired.yml").write_text("schema_version: 1\nretired:\n  - {id: dev-a, address: x}\n")
        self.has("retired.yml", "address")

    def test_house_without_retired_file_is_fine(self):
        (self.house / "retired.yml").unlink()
        self.assertEqual(self.problems(), [])

    def test_status_enum_and_display_name_apart_from_id(self):
        self.edit("structure.yml", "name: Kitchen\n", "name: Cook room\n    status: new\n")
        self.assertEqual(self.problems(), [])
        self.edit("structure.yml", "status: new", "status: maybe")
        self.has("rm-kitchen.status")

    def test_levels_need_a_building_and_zones_need_rooms(self):
        self.edit("structure.yml", "    building: bld-main\n", "")
        self.has("lv-1", "missing required field 'building'")
        self.edit("structure.yml", "rooms: [rm-kitchen]\n    purpose", "rooms: [rm-nowhere]\n    purpose")
        self.has("zn-kitchen-reno.rooms[0]", "rm-nowhere")


class Minor(HouseCase):
    def test_min_above_max_refused_in_kinds(self):
        bad = {"a": {"prefix": "aa", "fields": {"f": {"dim": "length", "min": "5 m", "max": "1 m"}}}}
        self.assertTrue(any("min is above max" in p for p in spec.validate_kinds(bad)))
        bad = {"a": {"prefix": "aa", "fields": {"f": {"type": "int", "min": 5, "max": 1}}}}
        self.assertTrue(any("min is above max" in p for p in spec.validate_kinds(bad)))

    def test_required_list_field_refuses_empty(self):
        self.edit("structure.yml", "rooms: [rm-kitchen]\n    purpose", "rooms: []\n    purpose")
        self.has("zn-kitchen-reno.rooms", "must not be empty")

    def test_todo_is_only_the_exact_placeholder(self):
        self.edit("structure.yml", "name: Kitchen\n", "name: Kitchen\n    notes: TODO later, ask the plumber\n")
        self.assertEqual(self.problems(), [])
        self.edit("structure.yml", "notes: TODO later, ask the plumber", "notes: TODO")
        self.has("rm-kitchen.notes", "placeholder")

    def test_house_option_must_be_a_plain_id(self):
        for bad in ("../example", "fixtures/example", "/tmp", "a\\b", ".."):
            with self.assertRaises(query.QueryError, msg=bad):
                query.find_house(ROOT, bad)

    def test_glued_sealed_words_are_refused(self):
        words = set(policy.load(ROOT / "policy.toml")["spec"]["sealed_fields"])
        for key in ("zipcode", "pincode", "passcode", "keycode", "latlon", "addr", "alarm", "cctv", "keypad", "valuables",
                    "x-zipcode", "home_addr"):
            self.assertTrue(spec._is_sealed_key(key, words), key)


class UnitTable(unittest.TestCase):
    def test_fractions_and_mixed_numbers_of_an_inch(self):
        self.assertEqual(units.to_si("1/2 in", "length"), Fraction(254, 10000) / 2)
        self.assertEqual(units.to_si("3 1/2 in", "length"), Fraction(254, 10000) * Fraction(7, 2))
        self.assertEqual(units.parse("-1/4 in")[0], Fraction(-1, 4))

    def test_malformed_numbers_refused(self):
        for bad in ("3 7/2 in", "3 2/2 in", "1/0 in", "1/ in", "3 1 in", ".5 m", "2.4m", "1e-3 m", "- 3 m", "1/2/3 in"):
            with self.assertRaises(units.UnitError, msg=bad):
                units.parse(bad)

    def test_apparent_power_volume_pressure(self):
        self.assertEqual(units.to_si("2 kVA", "apparent_power"), 2000)
        self.assertEqual(units.to_si("1 gal", "volume"), Fraction(3785411784, 10**12))
        self.assertEqual(units.to_si("100 kPa", "pressure"), 100000)
        self.assertAlmostEqual(float(units.to_si("14.5 psi", "pressure")), 99974.0, delta=1)

    def test_temperature_scales_are_affine(self):
        self.assertEqual(units.to_si("0 degC", "temperature"), Fraction(27315, 100))
        self.assertEqual(units.to_si("32 degF", "temperature"), Fraction(27315, 100))
        self.assertEqual(units.to_si("212 degF", "temperature"), Fraction(37315, 100))
        self.assertEqual(units.to_si("300 K", "temperature"), 300)

    def test_huge_digit_counts_are_a_unit_error_not_a_traceback(self):
        for bad in ("9" * 5000 + " m", "1/" + "9" * 5000 + " m", "1." + "9" * 5000 + " m"):
            with self.assertRaises(units.UnitError):
                units.parse(bad)

    def test_size_reads_a_field_of_an_element(self):
        item = {"width": "36 in", "area": "2 m2", "depth": "wide"}
        self.assertEqual((units.size(item, "width"), units.size(item, "area", "area"), units.size(item, "height")), (Fraction(9144, 10000), 2, None))
        for key in ("area", "depth"):
            with self.assertRaises(units.UnitError):
                units.size(item, key)

    def test_angle_is_documented_as_degrees(self):
        self.assertEqual(units.to_si("90 deg", "angle"), 90)
        self.assertIn("degree", units.__doc__)


class KindsFile(unittest.TestCase):
    def kinds(self, **over):
        k = {"a": {"prefix": "aa", "fields": {"n": {"type": "text"}}}, "b": {"prefix": "bb", "fields": {}}}
        k.update(over)
        return k

    def test_repository_kinds_are_valid(self):
        self.assertEqual(spec.validate_kinds(KINDS), [])

    def test_the_table_of_kinds_in_the_docs_is_complete(self):
        rows = re.findall(r"(?m)^\| (.*?) \| (.*?) \|", (ROOT / "docs" / "spec-format.md").read_text())
        listed = [pair for row in rows for pair in zip(*(re.findall(r"`(\w+)`", cell) for cell in row), strict=True)]
        self.assertEqual(sorted(listed), sorted((name, kind["prefix"]) for name, kind in KINDS.items()))

    def test_shared_prefix_refused(self):
        self.assertTrue(any("already used" in p for p in spec.validate_kinds(self.kinds(c={"prefix": "aa"}))))

    def test_bad_prefix_refused(self):
        self.assertTrue(any("prefix" in p for p in spec.validate_kinds(self.kinds(c={"prefix": "A-1"}))))

    def test_ref_to_unknown_prefix_refused(self):
        bad = self.kinds(c={"prefix": "cc", "fields": {"r": {"ref": "zz"}}})
        self.assertTrue(any("not a kind prefix" in p for p in spec.validate_kinds(bad)))

    def test_field_shapes(self):
        cases = {
            "two shapes": {"type": "text", "dim": "length"},
            "no shape": {"many": True},
            "unknown key": {"type": "text", "colour": 1},
            "bad dim": {"dim": "furlongs"},
            "bad bound": {"dim": "length", "min": "5 A"},
            "bad type": {"type": "float"},
            "empty enum": {"enum": []},
            "bound on text": {"type": "text", "min": 1},
            "many not bool": {"type": "text", "many": "yes"},
        }
        for why, fs in cases.items():
            bad = self.kinds(c={"prefix": "cc", "fields": {"f": fs}})
            self.assertTrue(spec.validate_kinds(bad), why)

    def test_required_must_be_declared_and_nested_schema_is_checked(self):
        self.assertTrue(spec.validate_kinds(self.kinds(c={"prefix": "cc", "required": ["nope"]})))
        nested = {"items": {"fields": {"r": {"ref": "zz"}}}}
        self.assertTrue(spec.validate_kinds(self.kinds(c={"prefix": "cc", "fields": {"f": nested}})))

    def test_nested_items_and_common_refuse_stray_keys(self):
        nested = {"items": {"requird": ["r"], "fields": {"r": {"type": "text"}}}}
        problems = spec.validate_kinds(self.kinds(c={"prefix": "cc", "fields": {"f": nested}}))
        self.assertTrue(any("c.f" in p and "requird" in p for p in problems), problems)
        p = Path(tempfile.mkdtemp()) / "k.toml"
        self.addCleanup(shutil.rmtree, p.parent)
        p.write_text('kinds_version = 1\n[common]\nfeilds = {}\n[a]\nprefix = "aa"\n')
        with self.assertRaisesRegex(ValueError, "feilds"):
            spec.load_kinds(p)

    def test_field_named_id_or_with_hyphen_refused(self):
        for name in ("id", "x-y", "Upper"):
            bad = self.kinds(c={"prefix": "cc", "fields": {name: {"type": "text"}}})
            self.assertTrue(spec.validate_kinds(bad), name)

    def test_common_field_cannot_be_redefined(self):
        p = Path(tempfile.mkdtemp()) / "k.toml"
        self.addCleanup(shutil.rmtree, p.parent)
        p.write_text('kinds_version = 1\n[common.fields]\nname = {type = "text"}\n'
                     '[a]\nprefix = "aa"\n[a.fields]\nname = {type = "text"}\n')
        with self.assertRaises(ValueError):
            spec.load_kinds(p)
        p.write_text('[a]\nprefix = "aa"\n')
        with self.assertRaises(ValueError):
            spec.load_kinds(p)

    def test_plain_kind_may_not_declare_a_sealed_word_field(self):
        bad = self.kinds(c={"prefix": "cc", "fields": {"door_code": {"type": "text"}}})
        self.assertEqual(spec.sealed_word_fields(bad, SEALED), ["kind c.door_code"])
        bad["c"]["sealed"] = True
        self.assertEqual(spec.sealed_word_fields(bad, SEALED), [])


if __name__ == "__main__":
    unittest.main()
