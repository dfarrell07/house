"""Slabs: which outlines, holes and layers fit, what is derived from them, and their solids beside walls, stairs and each other."""

import unittest

from support import HouseCase


RECT = "[[20 m, 0 m], [28 m, 0 m], [28 m, 6 m], [20 m, 6 m]]"  # beside the example house
WELL = "[[21 m, 1 m], [25 m, 1 m], [25 m, 2 m], [21 m, 2 m]]"
BOARDS = "[{material: drywall, thickness: 12.5 mm}, {material: drywall, thickness: 10 mm}]"


class SlabCase(HouseCase):
    """The example house with `slab-test` beside it, 8 m x 6 m and 0.25 m thick, and a level `lv-2` 2.7 m up, in place of its own slab."""

    def setUp(self):
        super().setUp()
        (self.house / "spec" / "slabs.yml").unlink(missing_ok=True)
        self.add("levels", "id: lv-2, building: bld-main, order: 2, elevation: 2.7 m")

    def slab(self, *others, **fields):
        """A field given as None is left out; `others` are more slabs."""
        given = {"id": "slab-test", "level": "lv-1", "outline": RECT, "thickness": "0.25 m", **fields}
        self.more("slabs", ", ".join(f"{k}: {v}" for k, v in given.items() if v is not None), *others)

    def built(self, *others, **fields):
        self.slab(*others, **fields)
        self.fine()


class Checks(SlabCase):
    def test_a_slab_passes_whole_or_with_things_left_out(self):
        for fields in ({}, {"form": "ground"}, {"form": "floor"}, {"holes": f"[{WELL}]"}, {"outline": None}, {"thickness": None},
                       {"outline": None, "thickness": None}, {"top": "-0.15 m"}, {"top": "0.5 m"},
                       {"layers": "[{material: concrete, thickness: 0.2 m}, {material: cork, thickness: 55 mm}]"},  # 5 mm more
                       {"layers": "[{material: concrete, thickness: 0.1 m}]"}, {"thickness": None, "layers": BOARDS}):
            with self.subTest(fields):
                self.built(**fields)

    def test_slabs_may_meet_overlap_and_stick_out(self):
        self.built("id: slab-porch, level: lv-1, outline: [[27.9 m, 1 m], [31 m, 1 m], [31 m, 4 m], [27.9 m, 4 m]], thickness: 0.1 m, top: -0.15 m",
                   outline="[[-1 m, -1 m], [28 m, -1 m], [28 m, 6 m], [-1 m, 6 m]]")

    def test_the_holes_are_those_of_a_room_and_the_layers_those_of_a_wall(self):
        for words, fields in ((".holes: a slab with holes needs an `outline`", {"outline": None, "holes": f"[{WELL}]"}),
                              (".holes[0] touches or crosses the outline", {"holes": "[[[20 m, 1 m], [22 m, 1 m], [22 m, 2 m]]]"}),
                              (".holes[1] lies inside holes[0]", {"holes": f"[{WELL}, [[22 m, 1.2 m], [23 m, 1.2 m], [23 m, 1.8 m]]]"}),
                              (".layers add up to 260 mm but the slab is 0.25 m thick",
                               {"layers": "[{material: concrete, thickness: 0.2 m}, {material: cork, thickness: 60 mm}]"})):
            self.slab(**fields)
            self.one(f"slab-test{words}")

    def test_a_malformed_field_is_reported_once(self):
        for fields in ({"thickness": "0 m"}, {"thickness": "thick"}, {"top": "low"}, {"top": "200 m"}, {"form": "attic"}, {"level": None},
                       {"level": "lv-9"}, {"outline": "[[0 m, 0 m], [8 m, 0 m]]"}, {"holes": "well"}, {"holes": "[[[21 m, 1 m]]]"},
                       {"layers": "[{material: concrete}]"}, {"outline": "[[0 m, 0 m], [8 m, 6 m], [8 m, 0 m], [0 m, 6 m]]", "holes": f"[{WELL}]"}):
            with self.subTest(fields):
                self.slab(**fields)
                self.one("slab-test")


if __name__ == "__main__":
    unittest.main()
