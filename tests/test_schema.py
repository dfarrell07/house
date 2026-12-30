"""The closed schema: typed fields, required fields, bounds, nested items, reference lists, sealed kinds, retired ids, and kinds.toml itself."""

import re
import shutil
import tempfile
import unittest
from pathlib import Path

from support import KINDS, ROOT, SEALED, HouseCase

from tools.house import spec


def line_of(path, text):
    return next(i for i, line in enumerate(path.read_text().splitlines(), 1) if text in line)


class Fields(HouseCase):
    def test_a_quantity_has_the_dimension_and_bounds_of_its_field(self):
        for old, new, *words in (
                ("thickness: 140 mm", "thickness: 0 mm", "wall-n-01.thickness", "outside min 1 mm"),
                ("thickness: 140 mm", "thickness: -140 mm", "wall-n-01.thickness", "outside min 1 mm"),
                ("elevation: 0 m", "elevation: 1000.1 m", "lv-1.elevation", "outside max 1000 m"),
                ("area: 12 m2", "area: 12 m", "rm-kitchen.area", "the value is a length, expected area"),
                ("area: 12 m2", "area: 12", "rm-kitchen.area", "must be text with a unit")):
            with self.subTest(new=new), self.edited("structure.yml", old, new):
                self.has(*words)
        self.edit("structure.yml", "elevation: 0 m", "elevation: -2.5 m")
        self.fine()

    def test_without_a_min_what_is_negative_in_si_is_refused(self):
        fields = {**KINDS["rooms"]["fields"], "gap": {"dim": "length"}, "temp": {"dim": "temperature"}}
        kinds = {**KINDS, "rooms": {**KINDS["rooms"], "fields": fields}}
        for field, good in (("gap: 0 m", True), ("gap: -1 m", False), ("temp: -5 degC", True), ("temp: -500 degC", False)):
            with self.subTest(field=field), self.edited("structure.yml", "    name: Kitchen\n", f"    name: Kitchen\n    {field}\n"):
                self.assertEqual(["the value is negative" in p for p in self.problems(kinds)], [] if good else [True])

    def test_a_value_has_the_type_of_its_field(self):
        for old, new, *words in (
                ("order: 1", "order: 1.5", "lv-1.order", "must be a whole number, got a number"),
                ("order: 1", "order: true", "lv-1.order", "must be a whole number, got a true/false value"),
                ("name: Kitchen\n", "name: [a]\n", "rm-kitchen.name", "must be text, got a list"),
                ("status: existing", "status: planned", "wall-n-01.status", "is not one of existing, new, demolish"),
                ("shelves: 4", "shelves: 51", "fur-shelving.shelves", "outside max 50"),
                ("shelves: 4", "shelves: -1", "fur-shelving.shelves", "outside min 0")):
            with self.subTest(new=new), self.edited("structure.yml", old, new):
                self.has(*words)
        self.edit("structure.yml", "shelves: 4", "shelves: 50")  # a bound itself is allowed
        self.fine()

    def test_a_field_of_a_mapping_is_checked_like_any_other(self):
        self.edit("structure.yml", "      - {material: timber frame, thickness: 75 mm}\n",
                  "      - {material: timber frame, thickness: banana}\n      - {material: brick, thickness: 9 mm, colour: red}\n"
                  "      - {thickness: 1 mm}\n      - brick\n")
        self.has("wall-i-01.layers[1].thickness", "not a quantity")
        self.has("wall-i-01.layers[2]", "unknown field 'colour'")
        self.has("wall-i-01.layers[3]", "missing required field 'material'")
        self.has("wall-i-01.layers[4]", "must be a mapping")

    def test_a_wrong_value_is_reported_once_and_the_checks_between_elements_go_on(self):
        for file, old, new, *words in (
                ("structure.yml", "area: 12 m2", "area: 0.001 m2", "rm-kitchen.area", "outside min"),
                ("structure.yml", "      - {material: timber frame, thickness: 75 mm}\n", "      - timber frame\n", "wall-i-01.layers[1]", "must be a mapping"),
                ("structure.yml", "[4 m, 0 m]]\n", "[4 m, 0 m], [4 m, 0 m]]\n    bulges: [0 m, 1 m]\n", "wall-n-01.path", "two equal points in a row"),
                ("systems.yml", "    members: [cir-07]\n", "    parent: [sys-water]\n", "sys-power.parent", "must be one id")):
            with self.subTest(new=new), self.edited(file, old, new):
                self.one(*words)

    def test_an_unknown_field_is_refused_with_the_closest_name(self):
        self.edit("structure.yml", "  - id: wall-n-01\n", "  - id: wall-n-01\n    heigth: 2.4 m\n    qqqqqq: 1\n")
        self.has("unknown field 'heigth'; did you mean 'height'?")
        self.assertNotIn("did you mean", self.has("unknown field 'qqqqqq'"))

    def test_an_undeclared_key_is_also_scanned_for_sealed_words(self):
        self.edit("structure.yml", "    height: 8 ft", "    height: 8 ft\n    camera_id: 3")
        self.has("'camera_id'", "sealed data only")
        self.has("unknown field 'camera_id'")

    def test_a_required_field_is_there_and_filled_in(self):
        for old, new, *words in (
                ("    building: bld-main\n", "", "lv-1", "missing required field 'building'"),
                ("rooms: [rm-kitchen]\n    purpose", "rooms: []\n    purpose", "zn-kitchen-reno.rooms", "must not be empty"),
                ("name: Kitchen\n", "name: TODO\n", "rm-kitchen.name", "placeholder TODO is not filled in")):
            with self.subTest(new=new), self.edited("structure.yml", old, new):
                self.has(*words)
        self.edit("structure.yml", "name: Kitchen\n", "name: Kitchen\n    notes: TODO later, ask the plumber\n")
        self.fine()

    def test_a_problem_names_the_line(self):
        path = self.house / "spec" / "structure.yml"
        self.edit("structure.yml", "  - id: wall-n-01\n", "  - id: wall-n-01\n    heigth: 1 m\n")
        self.edit("structure.yml", "material: timber frame, thickness: 75 mm", "material: timber frame, thickness: 0 mm")
        self.has(f"structure.yml:{line_of(path, 'heigth')}: wall-n-01: unknown field")
        self.has(f"structure.yml:{line_of(path, 'timber frame, thickness: 0')}: wall-i-01.layers[1].thickness")
        self.edit("structure.yml", "    wall: wall-n-01\n    name", "    name")
        self.has(f"structure.yml:{line_of(path, 'id: op-n-window')}: op-n-window: missing required field")

    def test_an_element_without_an_id_is_named_by_its_place(self):
        self.edit("structure.yml", "  - id: wall-n-01\n", "  - kind: x\n")
        self.has("walls[0]", "unknown field 'kind'")

    def test_a_list_of_references(self):
        for new, *words in (("bounds: [rm-kitchen, rm-nowhere]", "wall-n-01.bounds[1]", "no element 'rm-nowhere'"),
                            ("bounds: [lv-1]", "wall-n-01.bounds[0]", "'lv-1' is not a rm- id"),
                            ("bounds: [rm-kitchen, rm-kitchen]", "wall-n-01.bounds[1]", "duplicate reference"),
                            ("bounds: rm-kitchen", "wall-n-01.bounds", "must be a list")):
            with self.subTest(new=new), self.edited("structure.yml", "bounds: [rm-kitchen]", new):
                self.has(*words)
        self.edit("systems.yml", "circuit: cir-07", "circuit: [cir-07]")
        self.has("dev-fridge.circuit", "must be one id")


class SealedKinds(HouseCase):
    def test_a_plain_file_holds_none(self):
        (self.house / "spec" / "sec.yml").write_text(
            "schema_version: 1\ncameras:\n  - id: cam-door\n    room: rm-kitchen\n    camera_id: abc\n")
        self.one("sec.yml:2: kind 'cameras' is sealed")

    def test_a_plain_element_refers_to_none(self):
        self.edit("systems.yml", "circuit: cir-07", "circuit: cam-door")
        self.one("dev-fridge.circuit", "plain data cannot refer to a sealed kind")


class Retired(HouseCase):
    def test_a_retired_id_is_not_used_again(self):
        self.edit("systems.yml", "  - id: dev-fridge", "  - id: dev-oven\n    room: rm-kitchen\n  - id: dev-fridge")
        self.one("systems.yml", "id 'dev-oven' is retired")

    def test_the_file_lists_known_ids_once(self):
        path = self.house / "retired.yml"
        for text, why in (("schema_version: 1\nretired: x\n", "must be a list"), ("retired: []\n", "needs schema_version: 1"),
                          ("schema_version: 1\nretired: []\nmore: 1\n", "a `retired` list only"),
                          ("schema_version: 1\nretired:\n  - {id: nope-x}\n", "known kind prefix"),
                          ("schema_version: 1\nretired: [dev-a]\n", "known kind prefix"),
                          ("schema_version: 1\nretired:\n  - {id: cam-x}\n", "known kind prefix"),  # the file is public
                          ("schema_version: 1\nretired:\n  - {id: dev-a}\n  - {id: dev-a}\n", "'dev-a' is listed twice"),
                          ("schema_version: 1\nretired:\n  - {id: dev-a, why: x}\n", "dev-a: unknown field 'why'"),
                          ("schema_version: 1\nretired:\n  - {id: dev-a, by: 7}\n", "retired.yml:3: dev-a.by: must be text, got a number"),
                          ("schema_version: 1\nretired:\n  - {id: dev-a, on: soon}\n", "dev-a.on: must be a calendar date written YYYY-MM-DD"),
                          ("schema_version: 1\nretired:\n  - {id: dev-a, on: 2027-02-30}\n", "dev-a.on: must be a calendar date"),
                          ("schema_version: 1\nretired:\n  - {id: dev-a, on: TODO}\n", "dev-a.on: placeholder TODO")):
            with self.subTest(text=text):
                path.write_text(text)
                self.one("retired.yml", why)
        path.write_text("schema_version: 1\nretired:\n  - {id: dev-a, address: x}\n")
        self.has("retired.yml", "'address' belongs in sealed data only")
        path.write_text("schema_version: 1\nretired:\n  - {id: dev-a, on: 2027-03-01, by: cs-kitchen, x-why: worn out}\n")
        self.fine()
        path.unlink()
        self.fine()


class KindsFile(unittest.TestCase):
    def kinds(self, **kind):
        return {"a": {"prefix": "aa", "fields": {"n": {"type": "text"}}}, "c": {"prefix": "cc", **kind}}

    def load(self, text):
        path = Path(tempfile.mkdtemp()) / "k.toml"
        self.addCleanup(shutil.rmtree, path.parent)
        path.write_text(text)
        return spec.load_kinds(path)

    def test_the_repository_has_a_valid_one(self):
        self.assertEqual(spec.validate_kinds(KINDS), [])
        self.assertEqual(spec.sealed_word_fields(KINDS, SEALED), [])
        self.assertIn("camera_id", KINDS["cameras"]["fields"])  # which a plain kind could not have

    def test_the_table_of_kinds_in_the_docs_is_complete(self):
        rows = re.findall(r"(?m)^\| (.*?) \| (.*?) \|", (ROOT / "docs" / "spec-format.md").read_text())
        listed = [pair for row in rows for pair in zip(*(re.findall(r"`(\w+)`", cell) for cell in row), strict=True)]
        self.assertEqual(sorted(listed), sorted((name, kind["prefix"]) for name, kind in KINDS.items()))

    def test_a_field_has_one_shape(self):
        for field, why in (
                ({"type": "text", "dim": "length"}, "needs exactly one of"), ({"many": True}, "needs exactly one of"),
                ({"type": "text", "colour": 1}, "a field is a table with only"), ("text", "a field is a table with only"),
                ({"type": "float"}, "type must be one of"), ({"dim": "furlongs"}, "unknown dimension 'furlongs'"),
                ({"ref": "zz"}, "ref 'zz' is not a kind prefix"), ({"ref": ["aa", "zz"]}, "is not a kind prefix"), ({"ref": []}, "is not a kind prefix"),
                ({"ref": ["aa", "*"]}, "is not a kind prefix"), ({"ref": [["aa"]]}, "is not a kind prefix"), ({"enum": []}, "enum must be a non-empty list"),
                ({"enum": "ab"}, "enum must be a non-empty list"), ({"enum": [1]}, "enum must be a non-empty list"),
                ({"type": "text", "many": "yes"}, "many must be true or false"), ({"items": []}, "items must be a table"),
                ({"ref": "aa", "hangs": False}, "hangs is true, on a ref only"), ({"type": "text", "hangs": True}, "hangs is true, on a ref only"),
                ({"items": {"fields": {"r": {"ref": "aa", "hangs": True}}}}, "hangs is for a field of the kind itself"),
                ({"items": {"fields": {"r": {"ref": "zz"}}}}, "c.f.r: ref 'zz'"), ({"items": {"requird": []}}, "not requird"),
                ({"dim": "length", "min": "5 A"}, "min: the value is a current"), ({"dim": "length", "max": 5}, "max: a quantity must be text"),
                ({"dim": "length", "min": "5 m", "max": "1 m"}, "min is above max"), ({"type": "int", "min": 5, "max": 1}, "min is above max"),
                ({"type": "int", "min": "5"}, "min must be an integer"), ({"type": "text", "min": 1}, "apply to dim and int fields only"),
                ({"ref": "aa", "max": 1}, "apply to dim and int fields only"), ({"type": "polygon2", "min": 1}, "apply to dim and int fields only")):
            with self.subTest(field=field):
                found = spec.validate_kinds(self.kinds(fields={"f": field}))
                self.assertEqual(len(found), 1, found)
                self.assertIn("kind c.f", found[0])
                self.assertIn(why, found[0])
        for field in ({"dim": "length", "min": "1 m", "max": "1 m"}, {"type": "int", "min": 1, "max": 1}, {"ref": "*", "many": True},
                      {"ref": "aa", "hangs": True}, {"ref": ["aa", "cc"]}):
            self.assertEqual(spec.validate_kinds(self.kinds(fields={"f": field})), [])

    def test_a_kind_has_a_name_a_prefix_of_its_own_and_known_keys(self):
        for kind, why in (({"prefix": "aa"}, "prefix 'aa' already used by a"), ({"prefix": "A-1"}, "prefix must be lowercase letters"),
                          ({"prefix": 7}, "prefix must be lowercase letters"), ({"sealed": "yes"}, "sealed must be true or false"),
                          ({"colour": 1}, "unknown key(s) colour"), ({"fields": []}, "fields must be a table"),
                          ({"required": ["nope"]}, "required must list declared fields"), ({"fields": {"n": {"type": "text"}}, "required": "n"}, "required must list declared fields"),
                          *(({"fields": {name: {"type": "text"}}}, "field names are lowercase words") for name in ("id", "x-y", "Upper"))):
            with self.subTest(kind=kind):
                found = spec.validate_kinds(self.kinds(**kind))
                self.assertEqual(len(found), 1, found)
                self.assertIn(why, found[0])
        self.assertIn("lowercase name", spec.validate_kinds({"Rooms": {"prefix": "rm"}})[0])

    def test_the_file_has_a_version_and_common_fields_that_no_kind_redefines(self):
        good = 'kinds_version = 1\n[common.fields]\nname = {type = "text"}\n[a]\nprefix = "aa"\n'
        self.assertEqual(self.load(good), {"a": {"prefix": "aa", "fields": {"name": {"type": "text"}}}})
        for text, why in ((good.replace("version = 1", "version = 2"), "kinds_version must be 1"), (good.replace("kinds_version = 1\n", ""), "kinds_version"),
                          (good.replace("common.fields", "common.feilds"), "feilds"), (good + '[a.fields]\nname = {type = "int"}\n', "redefines common")):
            with self.assertRaisesRegex(ValueError, why):
                self.load(text)

    def test_a_plain_kind_declares_no_field_made_of_a_sealed_word(self):
        fields = {"door_code": {"type": "text"}, "f": {"items": {"fields": {"zip": {"type": "text"}}}}, "g": "not a table"}
        self.assertEqual(spec.sealed_word_fields(self.kinds(fields=fields), SEALED), ["kind c.door_code", "kind c.f.zip"])
        self.assertEqual(spec.sealed_word_fields(self.kinds(fields=fields, sealed=True), SEALED), [])


if __name__ == "__main__":
    unittest.main()
