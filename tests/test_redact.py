"""A value typed into the wrong place of a plain file never appears in a problem: problems reach the CI log of a public repository."""

import unittest
from unittest import mock

from support import KINDS, HouseCase

from tools.house import checks

# not a name (starts with a digit, has a space), a word like a name or a password, and an id whose prefix no kind has
MARKS = ("9marker hunter2", "Hunter2Secret", "zz-correct-hunter2")


class Redaction(HouseCase):
    def test_an_id_that_is_refused_is_not_the_label_of_the_other_problems(self):
        for bad in ("Hunter2Secret", "zz-correct-horse"):
            with self.subTest(bad=bad), self.edited("structure.yml", "  - id: wall-n-01\n    level: lv-1\n", f"  - id: {bad}\n    level: lv-9\n"):
                self.has("walls[0].level")
                self.assertFalse([p for p in self.problems() if bad in p])

    def quiet(self, problems, planted="hunter"):
        self.assertTrue(problems)
        self.assertEqual([p for p in problems if planted in p.lower()], [], "a planted value was repeated")

    def test_a_value_in_the_wrong_place_is_not_repeated(self):
        for old, new in (("taken: 2026-12-01", "taken: '{}'"),
                         ("sha256: " + "0" * 64, "sha256: '{}'"),
                         ("thickness: 140 mm", "thickness: '{}'"),
                         ("thickness: 140 mm", "thickness: '140 {}'"),
                         ("thickness: 140 mm", "thickness: '140 mm {}'"),
                         ("form: invoice", "form: '{}'"),
                         ("order: 1", "order: '{}'"),
                         ("path: [[0 m, 0 m], [4 m, 0 m]]", "path: [['{}', 0 m], [4 m, 0 m]]"),
                         ("path: [[0 m, 0 m], [4 m, 0 m]]", "path: '{}'"),
                         ("of: [wall-n-01, rm-kitchen]", "of: ['{}', rm-kitchen]"),
                         ("of: [wall-n-01, rm-kitchen]", "of: ['{0}', '{0}']"),
                         ("of: [wall-n-01, rm-kitchen]", "of: {{a: '{}'}}"),
                         ("of: wall-n-01.thickness", "of: '{}'"),
                         ("of: wall-n-01.thickness", "of: '{}.thickness'"),
                         ("  - id: wall-n-01\n", "  - id: '{}'\n"),
                         ("  - id: wall-n-01\n    level: lv-1", "  - id: wall-n-01\n    level: '{}'")):
            for mark in MARKS:
                with self.subTest(new=new, mark=mark), self.edited("structure.yml", old, new.format(mark)):
                    self.quiet(self.problems())

    def test_a_key_that_is_no_lowercase_name_is_not_repeated(self):
        for old, new in (("    form: invoice\n", "    form: invoice\n    '{}': x\n"), ("\nzones:\n", "\n'{}': []\nzones:\n")):
            for mark in MARKS[:2]:
                with self.subTest(new=new, mark=mark), self.edited("structure.yml", old, new.format(mark)):
                    self.quiet(self.problems())

    def test_what_is_too_long_or_sealed_or_a_tag_is_not_repeated(self):
        for old, new in (("of: wall-n-01.thickness", "of: wall-n-01.hunter" + "x" * 50),
                         ("of: [wall-n-01, rm-kitchen]", "of: [med-hunter" + "x" * 60 + "]"),
                         ("of: [wall-n-01, rm-kitchen]", "of: [cam-hunter, cam-hunter]"),  # a sealed id
                         ("of: [wall-n-01, rm-kitchen]", "of: [hunter, rm-kitchen]"),  # a word is no id
                         ("of: [wall-n-01, rm-kitchen]", "of: [rm-Hunter 2, rm-kitchen]"),  # nor is a text that only starts like one
                         ("thickness: 140 mm", "thickness: !Hunter2Secret 140 mm"),
                         ("thickness: 140 mm", "thickness: !hunter2!x 140 mm"),
                         ("thickness: 140 mm", "thickness: &hunter2 140 mm\n    name: &hunter2 x"),
                         ("thickness: 140 mm", "thickness: 140 mm\n    Hunter2: x\n    Hunter2: x"),
                         ("thickness: 140 mm", "thickness: 140 mm\n    hunter two words"),
                         ("thickness: 140 mm", "thickness: \"hunter \\q\"")):
            with self.subTest(new=new), self.edited("structure.yml", old, new):
                self.quiet(self.problems())

    def test_a_retired_id_with_an_unknown_prefix_is_not_repeated(self):
        (self.house / "retired.yml").write_text("schema_version: 1\nretired:\n  - {id: zz-hunter2}\n")
        self.quiet(self.problems())

    def test_an_out_of_range_number_is_not_repeated(self):
        kinds = {**KINDS, "levels": {**KINDS["levels"], "fields": {**KINDS["levels"]["fields"], "order": {"type": "int", "min": 0, "max": 5}}}}
        self.edit("structure.yml", "order: 1", "order: 4242424242")
        self.edit("structure.yml", "elevation: 0 m", "elevation: 4242424242 m")
        found = self.problems(kinds)
        self.assertEqual(["outside max" in p for p in found], [True, True])
        self.quiet(found, "4242")

    def test_an_arithmetic_surprise_is_a_problem_without_its_text(self):
        found = []
        with mock.patch.object(checks, "_run", side_effect=OverflowError("Hunter2Secret")):
            checks.run({"rm-x": ("rooms", {}, "f.yml")}, lambda f, item, key, msg: found.append(msg), {})
        self.assertEqual(found, ["cross-element checks stopped: OverflowError"])


if __name__ == "__main__":
    unittest.main()
