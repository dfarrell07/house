"""A value typed into the wrong place of a plain file never appears in a problem: problems reach the CI log of a public repository."""

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from test_schema import KINDS, HouseCase  # noqa: E402

MARK = "9marker 7731"  # not a name shape (starts with a digit, has a space), so it is never repeated as an id or a key


class Redaction(HouseCase):
    """Each case plants MARK in one kind of field, checks the validator objects, and that MARK is not in any problem."""

    def planted(self, old, new):
        self.edit("structure.yml", old, new)
        problems = self.problems()
        self.assertTrue(problems, f"nothing objected to {new!r}")
        leaked = [p for p in problems if MARK in p or "7731" in p]
        self.assertEqual(leaked, [], "a planted value was repeated")

    def test_date(self):
        self.planted("taken: 2026-12-01", f"taken: '{MARK}'")

    def test_sha256(self):
        self.planted("sha256: " + "0" * 64, f"sha256: '{MARK}'")

    def test_quantity_text(self):
        self.planted("thickness: 140 mm", f"thickness: '{MARK}'")

    def test_quantity_with_unknown_unit(self):
        self.planted("thickness: 140 mm", f"thickness: '140 {MARK}'")

    def test_enum(self):
        self.planted("form: invoice", f"form: '{MARK}'")

    def test_ref(self):
        self.planted("of: [wall-n-01, rm-kitchen]", f"of: ['{MARK}', rm-kitchen]")

    def test_list_given_a_mapping_and_a_mapping_given_text(self):
        self.planted("of: [wall-n-01, rm-kitchen]", f"of: {{a: '{MARK}'}}")

    def test_unknown_field_key(self):
        self.planted("    form: invoice\n", f"    form: invoice\n    '{MARK}': x\n")

    def test_measurement_of(self):
        self.planted("of: wall-n-01.thickness", f"of: '{MARK}'")

    def test_wall_level_in_the_cross_element_check(self):
        self.planted("  - id: wall-n-01\n    level: lv-1", f"  - id: wall-n-01\n    level: '{MARK}'")


NAMEISH = "Hunter2Secret"  # a mixed-case word has the look of a name or a password: it is described, never printed


class NameShapedValues(HouseCase):
    def planted(self, old, new):
        self.edit("structure.yml", old, new)
        problems = self.problems()
        self.assertTrue(problems, f"nothing objected to {new!r}")
        self.assertEqual([p for p in problems if any(w in p.lower() for w in ("hunter", "horse", "hidden"))], [], "a planted word was repeated")

    def test_ref(self):
        self.planted("of: [wall-n-01, rm-kitchen]", f"of: [{NAMEISH}, rm-kitchen]")

    def test_duplicate_ref(self):
        self.planted("of: [wall-n-01, rm-kitchen]", f"of: [{NAMEISH}, {NAMEISH}]")

    def test_key(self):
        self.planted("    form: invoice\n", f"    form: invoice\n    {NAMEISH}: x\n")

    def test_unit(self):
        self.planted("thickness: 140 mm", f"thickness: 140 {NAMEISH}")

    def test_measurement_field_that_is_too_long_to_be_a_name(self):
        self.planted("of: wall-n-01.thickness", "of: wall-n-01.hunter" + "x" * 50)

    def test_measurement_target_with_an_unknown_prefix(self):
        self.planted("of: wall-n-01.thickness", "of: zz-correct-horse-battery.thickness")

    def test_ref_with_an_unknown_prefix_and_a_slug(self):
        self.planted("of: [wall-n-01, rm-kitchen]", "of: [zz-hunter2secret, rm-kitchen]")

    def test_a_sealed_id_is_not_repeated(self):
        self.planted("of: [wall-n-01, rm-kitchen]", "of: [cam-front-door-hidden, cam-front-door-hidden]")

    def test_element_id_with_the_wrong_prefix(self):
        self.planted("  - id: wall-n-01\n", "  - id: zz-correct-horse\n")

    def test_an_id_that_is_refused_is_not_the_label_of_the_other_problems(self):
        for bad in ("Hunter2Secret", "zz-correct-horse"):
            with self.subTest(bad=bad):
                self.planted("  - id: wall-n-01\n    level: lv-1\n", f"  - id: {bad}\n    level: lv-9\n")
                self.has("walls[0].level")
                self.edit("structure.yml", f"  - id: {bad}\n    level: lv-9\n", "  - id: wall-n-01\n    level: lv-1\n")

    def test_retired_id_listed_twice_and_a_reused_one(self):
        (self.house / "retired.yml").write_text(
            "schema_version: 1\nretired:\n  - {id: dev-oven}\n  - {id: dev-oven}\n  - {id: zz-hunter2secret}\n")
        self.edit("systems.yml", "  - id: dev-fridge", "  - id: dev-oven\n    room: rm-kitchen\n  - id: dev-fridge")
        problems = self.problems()
        self.assertTrue([p for p in problems if "retired" in p])
        self.assertEqual([p for p in problems if "hunter" in p.lower()], [])

    def test_explicit_tag(self):
        self.planted("thickness: 140 mm", "thickness: !Hunter2Secret 140 mm")

    def test_an_out_of_range_number_is_not_repeated(self):
        kinds = {**KINDS, "levels": {**KINDS["levels"], "fields": {**KINDS["levels"]["fields"], "order": {"type": "int", "min": 0, "max": 5}}}}
        self.edit("structure.yml", "order: 1", "order: 4242424242")
        problems = self.problems(kinds)
        self.assertTrue([p for p in problems if "outside max" in p])
        self.assertEqual([p for p in problems if "4242" in p], [])

    def test_the_crash_guard_message_carries_no_input(self):
        from unittest import mock

        from tools.house import checks

        with mock.patch.object(checks, "_run", side_effect=OverflowError("Hunter2Secret")):
            found = []
            checks.run({"rm-x": ("rooms", {}, "f.yml")}, lambda f, item, key, msg: found.append(msg), {})
        self.assertTrue(found and "stopped" in found[0])
        self.assertEqual([m for m in found if "Hunter2" in m], [])

    def test_a_plain_word_is_not_an_id(self):
        self.planted("of: [wall-n-01, rm-kitchen]", "of: [hunter, rm-kitchen]")


if __name__ == "__main__":
    unittest.main()
