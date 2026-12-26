"""`new-house`: an empty skeleton that passes validation, and refusals that keep a bad label out."""

import io
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

from support import KINDS, HouseCase, git

from tools.house import __main__ as cli
from tools.house import newhouse, query, spec


class NewHouse(HouseCase):
    def setUp(self):
        super().setUp()
        self.root = self.checkout()
        (self.root / "houses").mkdir()

    def test_skeleton_passes_validation_and_has_no_sealed_folder(self):
        house = newhouse.create(self.root, "second")
        self.assertEqual(spec.validate_house(house, KINDS), [])
        self.assertEqual(sorted(p.name for p in house.iterdir()), ["house.yml", "retired.yml", "spec"])
        self.assertIn("name: 'Second house'", (house / "house.yml").read_text())
        self.assertEqual(query.find_house(self.root, "second"), house)

    def test_each_house_gets_its_own_uuid(self):
        a = (newhouse.create(self.root, "one") / "house.yml").read_text()
        b = (newhouse.create(self.root, "two") / "house.yml").read_text()
        self.assertNotEqual([ln for ln in a.splitlines() if ln.startswith("uuid:")], [ln for ln in b.splitlines() if ln.startswith("uuid:")])

    def test_name_is_taken_as_plain_words(self):
        house = newhouse.create(self.root, "lake", "The lake house")
        self.assertEqual(spec.validate_house(house, KINDS), [])
        self.assertIn("name: 'The lake house'", (house / "house.yml").read_text())
        for bad in ("a: b", "x # y", "{z}", "'q'", "line\nbreak", "100%", "end\n", "two  spaces", " lead", "", "\u00e9t\u00e9"):
            with self.assertRaisesRegex(newhouse.NewHouseError, "plain words: letters", msg=bad):
                newhouse.create(self.root, "bad", bad)
        with self.assertRaisesRegex(newhouse.NewHouseError, "looks like a secret value"):
            newhouse.create(self.root, "bad", "123-45-6789")
        self.assertFalse((self.root / "houses" / "bad").exists())

    def test_bad_ids_and_existing_houses_are_refused(self):
        newhouse.create(self.root, "second")
        for bad in ("", "Second", "a/b", "../x", "1st", "a b", None):
            with self.assertRaisesRegex(newhouse.NewHouseError, "lowercase slug", msg=bad):
                newhouse.create(self.root, bad)
        for taken in ("second", "example"):
            with self.assertRaisesRegex(newhouse.NewHouseError, "already exists"):
                newhouse.create(self.root, taken)

    def test_names_that_yaml_would_retype_stay_text(self):
        for word in ("null", "true", "123", "no"):
            house = newhouse.create(self.root, "n" + word, word)
            self.assertEqual(spec.load_yaml(house / "house.yml")["name"], word)

    def test_ids_the_file_policy_refuses_are_refused(self):
        for bad in ("private", "unlocked", "originals", "build"):
            with self.assertRaisesRegex(newhouse.NewHouseError, "the file policy refuses", msg=bad):
                newhouse.create(self.root, bad)
            self.assertFalse((self.root / "houses" / bad).exists())

    def test_a_failed_write_leaves_nothing_behind(self):
        with mock.patch.object(Path, "write_text", side_effect=OSError("disk")):
            with self.assertRaises(OSError):
                newhouse.create(self.root, "second")
        self.assertEqual(list((self.root / "houses").iterdir()), [])
        newhouse.create(self.root, "second")

    def test_the_command_line_and_the_whole_check(self):
        with mock.patch.object(cli, "ROOT", self.root):
            for args, code, word in ((["second"], 0, "created houses/second: "), (["second"], 1, "already exists"), (["Bad"], 1, "lowercase slug")):
                with redirect_stdout(io.StringIO()) as out, redirect_stderr(io.StringIO()) as err:
                    self.assertEqual(cli.main(["new-house", *args]), code)
                self.assertIn(word, (err if code else out).getvalue())
        rules = self.root / "policy.toml"
        rules.write_text(rules.read_text().replace('layout = "open"', 'layout = "B"'))  # until then a real house is refused
        git(self.root, "init", "-q")
        git(self.root, "add", "-A", "-f")
        self.assertEqual(cli.check(self.root, "second"), [])


if __name__ == "__main__":
    unittest.main()
