"""Doors: which jamb and side a door may name, its swing on the plan and in the model, and how far it opens."""

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from test_schema import HouseCase  # noqa: E402

HUNG = "    hinge: start\n    swing: left\n"  # the office door, the only one that swings left


class Fields(HouseCase):
    def test_the_example_doors_are_fine_and_so_is_one_that_says_nothing(self):
        self.assertEqual(self.problems(), [])
        self.edit("structure.yml", HUNG, "")
        self.assertEqual(self.problems(), [])

    def test_one_without_the_other_is_refused(self):
        self.edit("structure.yml", HUNG, "    hinge: start\n")
        self.has("op-office-door: give `hinge`", "together")
        self.edit("structure.yml", "    hinge: start\n  - id: op-office-window", "    swing: left\n  - id: op-office-window")
        self.has("op-office-door: give `hinge`", "together")

    def test_only_a_door_has_them(self):
        self.edit("structure.yml", "    form: passage\n", "    form: passage\n    hinge: end\n    swing: left\n")
        self.has("op-i-passage.hinge: only a door", "this is a passage")
        self.edit("structure.yml", "    hinge: end\n    swing: left\n", "    swing: left\n")
        self.has("op-i-passage.swing: only a door")
        self.assertEqual(len(self.problems()), 1)

    def test_other_words_are_refused_once(self):
        self.edit("structure.yml", HUNG, "    hinge: left\n    swing: left\n")
        self.has("op-office-door.hinge")
        self.assertEqual(len(self.problems()), 1)


if __name__ == "__main__":
    unittest.main()
