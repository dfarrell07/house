"""Slabs: which outlines, holes and layers fit, what is derived from them, and their solids beside walls, stairs and each other."""

import math
import random
import unittest
from fractions import Fraction

from support import KINDS, HouseCase

from tools.house import export, geometry, quantities, query, slabs, walls

RECT = "[[20 m, 0 m], [28 m, 0 m], [28 m, 6 m], [20 m, 6 m]]"  # beside the example house
WELL = "[[21 m, 1 m], [25 m, 1 m], [25 m, 2 m], [21 m, 2 m]]"
STAIR = "id: st-test, level: lv-1, to: lv-2, width: 0.9 m, risers: 15, path: "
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


class Figures(SlabCase):
    def last(self):
        return query.show(self.house, KINDS, "slab-test").splitlines()[-1]

    def test_area_and_volume_are_less_the_holes_and_exact(self):
        found = slabs.derived({"outline": [p.split(", ") for p in RECT[2:-2].split("], [")], "thickness": "0.1 m"})
        self.assertEqual((found, type(found["volume"])), ({"area": 48, "volume": Fraction(48, 10)}, Fraction))
        for fields, shown, derived in (({"holes": f"[{WELL}]"}, "44.0 m2, 11.00 m3", {"area": (44, "m2"), "volume": (11, "m3")}),
                                       ({"thickness": None}, "48.0 m2", {"area": (48, "m2")}), ({"outline": None}, "referenced by: nothing", {})):
            self.built(**fields)
            self.assertEqual(self.last(), shown)
            self.assertEqual(export.build(self.house, KINDS)["derived"].get("slab-test", {}),
                             {name: {"si": value, "unit": unit} for name, (value, unit) in derived.items()})
        self.slab(thickness="thick")  # `check` reports it
        self.assertEqual(self.last(), "referenced by: nothing")

    def test_show_names_a_stair_that_comes_up_where_there_is_no_hole(self):
        self.edit("structure.yml", "elevation: 0 m", "elevation: -2.7 m")
        up, lacks = "[[21 m, 1.5 m], [25 m, 1.5 m]]", "no hole over st-test, which has a tread less than 1 m under the slab"
        half = "[[23.5 m, 0 m], [28 m, 0 m], [28 m, 6 m], [23.5 m, 6 m]]"
        for named, path, status, fields in ((True, up, "existing", {}), (True, up, "existing", {"thickness": "0.1 m", "outline": half}),
                                            (False, up, "demolish", {}), (False, up, "new", {"status": "demolish"}),
                                            (False, up, "existing", {"holes": f"[{WELL}]"}),
                                            (False, "[[16 m, 1.5 m], [20.03 m, 1.5 m]]", "existing", {}),  # it ends at the edge, give or take
                                            (False, up, "existing", {"level": "lv-1", "top": "0.5 m", "thickness": "0.6 m"}),  # it stands on this one
                                            (False, up, "existing", {"level": "lv-1", "top": "1 m", "outline": half})):  # and is over this one
            self.more("stairs", f"{STAIR}{path}, status: {status}")
            self.built(**{"level": "lv-2", **fields})
            self.assertEqual(self.last() == lacks, named, (path, status, fields))

    def test_the_table_of_slabs(self):
        self.built(holes=f"[{WELL}]", form="floor", top="-0.15 m", name="=Porch", status="new")
        self.assertEqual(quantities.render(self.house, KINDS, "slabs"), "id,name,level,form,status,top_m,thickness_m,area_m2,volume_m3\n"
                                                                        "slab-test,'=Porch,lv-1,floor,new,-0.150,0.250,44.000,11.000\n")
        self.built(outline=None, thickness=None)
        self.assertIn("\nslab-test,,lv-1,,,0.000,,,\n", quantities.render(self.house, KINDS, "slabs"))

    def test_the_layers_count_among_the_materials(self):
        def drywall():
            return [row for row in quantities.render(self.house, KINDS, "materials").splitlines() if row.startswith("drywall,")]
        [was] = drywall()
        area = 48 + float(was.split(",")[3])
        self.built(layers=BOARDS)
        thin, thick = drywall()
        self.assertEqual(thin, "drywall,10.000,,48.000,0.480,slab-test,")
        self.assertEqual(thick, f"drywall,12.500,,{area:.3f},{area / 80:.3f},slab-test wall-e-01 wall-i-01 wall-n-02,")
        self.built(layers=BOARDS, outline=None)
        self.assertEqual(drywall(), ["drywall,10.000,,,,,slab-test", was + "slab-test"])


class Pieces(unittest.TestCase):
    def test_what_blocks_leave_beside_an_outline_with_a_hole_is_filled_once_and_nothing_else(self):
        rng, hole = random.Random(5), [(0.3, 0), (0, 0.3), (-0.3, 0), (0, -0.3)]
        for _ in range(60):
            corners = sorted(rng.uniform(0, 2 * math.pi) for _ in range(rng.randint(4, 9)))
            star = [(r * math.cos(a), r * math.sin(a)) for a in corners for r in [rng.uniform(1, 3)]][::rng.choice((1, -1))]
            if geometry.polygon_problem(star) or geometry.holes_problems(star, [hole]):
                continue
            pieces = geometry.convex([star, hole])
            self.assertAlmostEqual(sum(map(geometry.convex_area, pieces)), geometry.net_area([star, hole]), places=9)
            x, y, z = (rng.uniform(-1, 1) for _ in range(3))
            ground, top = [(x - 1, y), (x + 1, y - 0.2), (x + 1.2, y + 0.4)], (z + 1, 0.3, rng.uniform(-1, 1))
            after = walls.outside([(None, ground, z, top)], [(None, piece, 0, 0.5) for piece in pieces])
            for _ in range(100):
                p, h = (x + rng.uniform(-1, 1.2), y + rng.uniform(-0.2, 0.4)), rng.uniform(-1, 3)
                held = geometry.within(p, ground) and z < h < geometry.height(top, p) and not (
                    0 < h < 0.5 and geometry.within(p, star) and not geometry.within(p, hole))
                self.assertEqual(sum(geometry.within(p, g) and low < h < geometry.height(high, p) for _, g, low, high in after), held)

    def test_a_whole_block_stays_one(self):
        block = (None, [(0, 0), (4, 0), (4, 1), (0, 1)], 0, (3, 0.1, 0))
        for ground, low, high in (([(5, 0.5), (6, 0.4), (6, 0.9)], 0, 9), ([(1, 0), (2, 0), (2, 1)], -1, 0), ([(1, 0), (2, 0), (2, 1)], 4, 5)):
            self.assertEqual(walls.outside([block], [(None, ground, low, high)]), [block])


if __name__ == "__main__":
    unittest.main()
