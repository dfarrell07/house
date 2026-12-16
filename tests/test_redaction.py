"""A value typed into the wrong place of a plain file never appears in a problem: problems reach the CI log of a public repository."""

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from test_schema import HouseCase  # noqa: E402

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
        self.planted("form: photo", f"form: '{MARK}'")

    def test_ref(self):
        self.planted("of: [wall-n-01, rm-kitchen]", f"of: ['{MARK}', rm-kitchen]")

    def test_list_given_a_mapping_and_a_mapping_given_text(self):
        self.planted("of: [wall-n-01, rm-kitchen]", f"of: {{a: '{MARK}'}}")

    def test_unknown_field_key(self):
        self.planted("    form: photo\n", f"    form: photo\n    '{MARK}': x\n")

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
        self.assertEqual([p for p in problems if "Hunter2" in p or "hunter2" in p.lower()], [], "a planted word was repeated")

    def test_ref(self):
        self.planted("of: [wall-n-01, rm-kitchen]", f"of: [{NAMEISH}, rm-kitchen]")

    def test_duplicate_ref(self):
        self.planted("of: [wall-n-01, rm-kitchen]", f"of: [{NAMEISH}, {NAMEISH}]")

    def test_key(self):
        self.planted("    form: photo\n", f"    form: photo\n    {NAMEISH}: x\n")

    def test_unit(self):
        self.planted("thickness: 140 mm", f"thickness: 140 {NAMEISH}")

    def test_measurement_target(self):
        self.planted("of: wall-n-01.thickness", f"of: wall-n-01.{NAMEISH}")

    def test_a_plain_word_is_not_an_id(self):
        self.planted("of: [wall-n-01, rm-kitchen]", "of: [hunter, rm-kitchen]")


if __name__ == "__main__":
    unittest.main()
