"""Checks that two fields which say the same thing in different ways agree (tools/house/derived.py, tools/house/furnishings.py)."""

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from test_schema import HouseCase  # noqa: E402

HUGE = "1" + "0" * 400


class Consistency(HouseCase):
    def one(self, *words):
        """The only problem of the house, which names all the words."""
        found = self.problems()
        self.assertEqual(len(found), 1, found)
        for w in words:
            self.assertIn(w, found[0])

    def fine(self):
        self.assertEqual(self.problems(), [])


class Layers(Consistency):
    def with_layers(self, *thicknesses):
        rows = ", ".join(f"{{material: board, thickness: {t}}}" for t in thicknesses)
        self.edit("structure.yml", "  - id: wall-n-01\n", f"  - id: wall-n-01\n    layers: [{rows}]\n")

    def test_layers_thicker_than_the_wall_are_refused(self):
        self.with_layers("12.5 mm", "125 mm", "12.5 mm")
        self.one("wall-n-01.layers add up to 150 mm but the wall is 140 mm thick")

    def test_five_millimetres_of_rounding_pass_and_no_more(self):
        self.with_layers("0.5 in", "132.3 mm")  # 145 mm
        self.fine()
        self.edit("structure.yml", "132.3 mm", "132.4 mm")
        self.one("add up to 145.1 mm")

    def test_layers_may_be_incomplete(self):
        self.with_layers("12.5 mm")
        self.fine()

    def test_a_layer_or_thickness_with_its_own_problem_is_reported_once(self):
        self.with_layers("200 mm", "0 mm")
        self.one("wall-n-01.layers[1].thickness")
        self.edit("structure.yml", "thickness: 0 mm", "thickness: thin")
        self.one("wall-n-01.layers[1].thickness")
        self.edit("structure.yml", "{material: board, thickness: thin}", "board")
        self.one("wall-n-01.layers[1]")
        self.edit("structure.yml", ", board]", "]")
        self.edit("structure.yml", "    bounds: [rm-kitchen]\n    thickness: 140 mm", "    bounds: [rm-kitchen]\n    thickness: thick")
        self.one("wall-n-01.thickness")

    def test_a_huge_layer_is_a_problem_not_a_traceback(self):
        self.with_layers(f"{HUGE} mm")
        self.one("wall-n-01.layers add up to a huge value mm")


if __name__ == "__main__":
    unittest.main()
