"""`new-house`: an empty skeleton that passes validation, and refusals that keep a bad label out."""

import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from tools.house import newhouse, query, spec  # noqa: E402

KINDS = spec.load_kinds(ROOT / "schemas" / "kinds.toml")


class NewHouse(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)
        (self.tmp / "houses").mkdir()
        shutil.copytree(ROOT / "fixtures", self.tmp / "fixtures")

    def test_skeleton_passes_validation_and_has_no_sealed_folder(self):
        house = newhouse.create(self.tmp, "second")
        self.assertEqual(spec.validate_house(house, KINDS), [])
        self.assertEqual(sorted(p.name for p in house.iterdir()), ["house.yml", "retired.yml", "spec"])
        self.assertIn("name: Second house", (house / "house.yml").read_text())
        self.assertEqual(query.find_house(self.tmp, "second"), house)

    def test_each_house_gets_its_own_uuid(self):
        a = (newhouse.create(self.tmp, "one") / "house.yml").read_text()
        b = (newhouse.create(self.tmp, "two") / "house.yml").read_text()
        self.assertNotEqual([ln for ln in a.splitlines() if ln.startswith("uuid:")], [ln for ln in b.splitlines() if ln.startswith("uuid:")])

    def test_name_is_taken_as_plain_words(self):
        house = newhouse.create(self.tmp, "lake", "The lake house")
        self.assertEqual(spec.validate_house(house, KINDS), [])
        self.assertIn("name: The lake house", (house / "house.yml").read_text())
        for bad in ("a: b", "x # y", "{z}", "'q'", "line\nbreak", "100%", "end\n", "two  spaces", " lead", ""):
            with self.assertRaises(newhouse.NewHouseError, msg=bad):
                newhouse.create(self.tmp, "bad", bad)
        self.assertFalse((self.tmp / "houses" / "bad").exists())

    def test_bad_ids_and_existing_houses_are_refused(self):
        newhouse.create(self.tmp, "second")
        for bad in ("", "Second", "a/b", "../x", "1st", "a b", None):
            with self.assertRaises(newhouse.NewHouseError, msg=bad):
                newhouse.create(self.tmp, bad)
        for taken in ("second", "example"):
            with self.assertRaises(newhouse.NewHouseError):
                newhouse.create(self.tmp, taken)


if __name__ == "__main__":
    unittest.main()
