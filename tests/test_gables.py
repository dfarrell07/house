"""Walls that rise to a roof (`up_to`): how high they go, what the checks refuse, and the same solid in every export."""

import csv
import io
import math
import random
import shutil
import sys
import unittest
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from support import KINDS, SEALED, HouseCase  # noqa: E402
from test_gltf import Model, overlaid  # noqa: E402
from test_ifc import Building  # noqa: E402
from test_roofs import ELL, SIX, roof  # noqa: E402

from tools.house import geometry, gltf, ifc, quantities, states, walls  # noqa: E402

TAN = math.tan(math.radians(30))
END, EAVES = "[[0.07 m, 0.07 m], [0.07 m, 5.93 m]]", "[[0.07 m, 0.07 m], [7.93 m, 0.07 m]]"  # under the 8 m x 6 m of `roof`
ACROSS, ALONG = "[[4 m, 0 m], [4 m, 6 m]]", "[[-2 m, 3 m], [12 m, 3 m]]"
YOU = "[[0 m, 0 m], [8 m, 0 m], [8 m, 6 m], [6 m, 6 m], [6 m, 2 m], [2 m, 2 m], [2 m, 6 m], [0 m, 6 m]]"
WINDOW = {"wall": "wall-0", "form": "window", "offset": "2.43 m", "width": "1 m", "sill": "2.6 m", "head": "3.4 m"}
HIP, FLAT = {"form": "hip", "low_side": None}, {"form": "flat", "low_side": None, "pitch": None, "eaves": "3 m"}


def wall(path=END, **fields):
    item = {"level": "lv-1", "thickness": "0.14 m", "height": "2.4 m", "up_to": "roof-a", "path": path, **fields}
    return {k: v for k, v in item.items() if v is not None}


def house(item, **fields):
    """(a wall with its points as lists, an index with its roof of 30 degrees)."""
    given = {"level": "lv-1", **roof(**{"pitch": "30 deg", **fields})}
    levels = {f"lv-{n}": ("levels", {"elevation": f"{at} m"}) for n, at in ((1, 1), (2, 3.6))}
    return {**item, "path": [p.split(", ") for p in item["path"][2:-2].split("], [")]}, {"roof-a": ("roofs", given), **levels}


def written(value):
    return f"[{', '.join(map(written, value))}]" if isinstance(value, list) else str(value)


class GableCase(HouseCase):
    """A house of a few walls under one roof of 30 degrees over 8 m x 6 m, low along y = 0 and y = 6 m where its underside is 2.4 m high."""

    def build(self, *given, openings=(), **fields):
        kinds = {"buildings": [{"id": "bld-a", "name": "A"}],
                 "levels": [{"id": f"lv-{n}", "building": "bld-a", "elevation": f"{at} m"} for n, at in ((1, 1), (2, 3.6))],
                 "roofs": [{"id": "roof-a", "level": "lv-1", **roof(**{"pitch": "30 deg", "thickness": "0.2 m", **fields})}],
                 "walls": [{"id": f"wall-{n}", **w} for n, w in enumerate(given)],
                 "openings": [{"id": f"op-{n}", **o} for n, o in enumerate(openings)]}
        shutil.rmtree(self.house)
        (self.house / "spec").mkdir(parents=True)
        shutil.copy(ROOT / "fixtures" / "example" / "house.yml", self.house)
        (self.house / "spec" / "all.yml").write_text("schema_version: 1\n" + "".join(
            f"{kind}:\n" + "".join(f"  - {{{', '.join(f'{k}: {written(v)}' for k, v in item.items())}}}\n" for item in items)
            for kind, items in kinds.items() if items))
        return self.problems()

    def model(self, *given, **fields):
        self.assertEqual(self.build(*given, **fields), [])
        return Model(gltf.render(self.house, KINDS))

    def refused(self, words, *given, **fields):
        [found] = self.build(*given, **fields)
        self.assertIn(words, found)

    def table(self, name="walls"):
        return {r.get("id", r.get("material")): r for r in csv.DictReader(io.StringIO(quantities.render(self.house, KINDS, name)))}


class Blocks(unittest.TestCase):
    """Convex ground between two heights, each a level or a slope."""

    def test_ground_is_filled_between_the_highest_and_the_lowest(self):
        square = [(0.0, 0.0), (4.0, 0.0), (4.0, 4.0), (0.0, 4.0)]
        roof, slab = [(1.0, 1.0, 0.0), (5.0, -1.0, 0.0)], (0.0, 0.0, 0.5)  # a ridge of 3 m along x = 2, over a ramp from 0 to 2 m
        found = geometry.filled(square, [slab, 0.5], roof)
        self.assertEqual(sum(geometry.convex_area(ground) for ground, _, _ in found), 14)  # none where the ramp is above the roof
        for ground, low, high in found:
            for p in ground:
                self.assertEqual((geometry.height(low, p), geometry.height(high, p)), (max(p[1] / 2, 0.5), min(1 + p[0], 5 - p[0])))
        self.assertEqual(geometry.filled(square, [3.0], roof), [])  # they only touch
        self.assertEqual(geometry.filled(square, [0.0], [2.4, 2.4]), [(square, 0.0, 2.4)])

    def test_blocks_of_any_slope_part_and_fill_what_they_filled(self):
        rng = random.Random(7)
        for _ in range(150):
            blocks = []
            for owner in range(rng.randint(2, 4)):
                turn, size, (x, y) = rng.uniform(0, 6), (rng.uniform(0.1, 1.5), rng.uniform(0.1, 1.5)), (rng.uniform(-1, 1), rng.uniform(-1, 1))
                ground = [(x + math.cos(turn) * a - math.sin(turn) * b, y + math.sin(turn) * a + math.cos(turn) * b)
                          for a, b in ((-size[0], -size[1]), (size[0], -size[1]), (size[0], size[1]), (-size[0], size[1]))]
                heights = [rng.choice((at, at + 0.2, (at, rng.uniform(-0.5, 0.5), rng.uniform(-0.5, 0.5)))) for at in (0.0, 1.0)]
                blocks += [(owner, *block) for block in geometry.filled(ground, heights[:1], heights[1:])]
            after = walls.apart(blocks)
            for _ in range(100):
                p, z = (rng.uniform(-2, 2), rng.uniform(-2, 2)), rng.uniform(-1, 2)
                before, now = (sorted(owner for owner, ground, low, high in some if geometry.within(p, ground)
                                      and geometry.height(low, p) < z < geometry.height(high, p)) for some in (blocks, after))
                self.assertEqual(len(now), min(len(before), 1), (blocks, p, z))
                self.assertLessEqual(set(now), set(before))


class Tops(unittest.TestCase):
    """How high a wall goes over its centreline."""

    def high(self, item, *places, **fields):
        """The top of a wall at places along its `path`, in metres above the 2.4 m of its lowest roof."""
        item, elements = house(item, **fields)
        half, high = (float(item[k].split()[0]) * share for k, share in (("thickness", 0.5), ("height", 1)))
        found = walls.tops(item, high, walls.cover(item, elements))
        self.assertTrue(all(one[1] == two[0] for one, two in zip(found, found[1:], strict=False)))
        return [next(round(low + (up - low) * (at + half - s) / (e - s) - 2.4, 4) for s, e, low, up in found if at + half <= e + 1e-9) for at in places]

    def rises(self, *ups):
        return [round(up * TAN, 4) for up in ups]

    def test_a_gable_end_goes_up_to_the_ridge_and_down_again(self):
        self.assertEqual(self.high(wall(), 0, 1, 2.93, 4, 5.86), self.rises(0.07, 1.07, 3, 1.93, 0.07))

    def test_a_wall_along_the_ridge_and_one_under_the_eaves_are_level(self):
        for y, up in ((3, 3), (1, 1), (0.07, 0.07), (5, 1)):
            self.assertEqual(self.high(wall(f"[[0 m, {y} m], [8 m, {y} m]]"), 0, 4, 8), self.rises(up, up, up))

    def test_it_is_never_lower_than_its_height(self):
        self.assertEqual(self.high(wall(ACROSS, height="3 m"), 0, 0.6 / TAN, 2, 3, 5.5), [0.6, 0.6, *self.rises(2, 3), 0.6])
        self.assertEqual(self.high(wall(height="4.2 m"), 0, 3, 5), [1.8, 1.8, 1.8])

    def test_the_other_forms(self):
        for fields, ups in ((HIP, (0, 2, 3, 1)), ({"form": "shed"}, (0, 2, 3, 5)), ({"form": "shed", "low_side": 4}, (4, 4, 4, 4)),
                            ({**HIP, "outline": SIX}, (0, 2, 3, 1))):
            self.assertEqual(self.high(wall(ACROSS), 0, 2, 3, 5, **fields), self.rises(*ups), fields)
        self.assertEqual(self.high(wall(ACROSS), 0, 5, **FLAT), [0.6, 0.6])

    def test_past_the_edge_of_the_roof_it_stays_at_its_height(self):
        self.assertEqual(self.high(wall(ALONG), 1.99, 2.01, 9.99, 10.01), self.rises(0, 3, 3, 0))
        self.assertEqual(self.high(wall(ALONG), 1.49, 1.51, 10.49, 10.51, overhang="0.5 m"), self.rises(0, 3, 3, 0))
        self.assertEqual(self.high(wall("[[3 m, 5 m], [9 m, 5 m]]"), 0.99, 1.01, form="shed", outline=ELL), self.rises(5, 0))
        between = self.high(wall("[[0 m, 5 m], [8 m, 5 m]]"), 1.99, 2.01, 5.99, 6.01, form="shed", outline=YOU)
        self.assertEqual(between, self.rises(5, 0, 0, 5))  # over both arms of the roof, and not over the yard

    def test_a_wall_half_under_the_edge_of_the_roof_rises_along_all_of_it(self):
        for x in (0.069, 0, -0.069):  # the outline follows its inner face, its middle or its outer face, near enough
            self.assertEqual(self.high(wall(f"[[{x} m, 0 m], [{x} m, 6 m]]"), 1, 3, 5), self.rises(1, 3, 1))
        self.assertEqual(self.high(wall("[[-0.07 m, 0 m], [-0.07 m, 6 m]]"), 1, 3), [0, 0])  # the roof ends against it

    def test_a_roof_of_another_level_counts_from_its_own_floor(self):
        item, elements = house(wall(), eaves="-0.2 m")
        elements["roof-a"][1]["level"] = "lv-2"
        for one, two in zip(walls.tops(item, 2.4, walls.cover(item, elements)), walls.tops(item, 2.4, walls.cover(*house(wall()))), strict=True):
            for a, b in zip(one, two, strict=True):
                self.assertAlmostEqual(a, b)

    def test_a_curved_wall_follows_the_roof_along_its_arc(self):
        item, elements = house(wall("[[4 m, 1 m], [4 m, 5 m]]", bulges=["2 m"]))  # a half circle of 2 m about (4, 3)
        area = sum((e - s) * (low + up) / 2 for s, e, low, up in walls.tops(item, 2.4, walls.cover(item, elements)))
        exact = sum(2.4 + 3 * TAN - 2 * TAN * abs(math.cos(math.pi * (n + 0.5) / 2000)) for n in range(2000)) * 2 * math.pi / 2000
        self.assertAlmostEqual(area, exact, delta=0.01)


class Checks(GableCase):
    def test_what_can_be_passes(self):
        for item, fields in ((wall(), {}), (wall(), {"overhang": "0.4 m"}), (wall(), {"pitch": None}), (wall(), {"eaves": None}),
                             (wall(), {"outline": None}), (wall(path=None), {}), (wall(height="5.1 m"), {}),  # a roof up to 1 m thick
                             (wall("[[-1.2 m, 0 m], [-1.2 m, 6 m]]"), {}),  # under an overhang nobody measured
                             (wall(), {"status": "demolish"}), (wall(status="demolish"), {"status": "new"})):
            self.assertEqual(self.build(item, **fields), [], (item, fields))

    def test_a_roof_that_is_nowhere_over_the_wall_or_wholly_below_its_top(self):
        for path, fields in (("[[11.1 m, 0 m], [11.1 m, 6 m]]", {}), ("[[13 m, 0 m], [13 m, 6 m]]", {"overhang": "1.8 m", "pitch": None})):
            self.refused("wall-0.up_to names a roof that is nowhere over it", wall(path), **fields)
        for path, fields in (("[[11 m, 0 m], [11 m, 6 m]]", {}), ("[[12.8 m, 0 m], [12.8 m, 6 m]]", {"overhang": "1.8 m"})):
            self.assertEqual(self.build(wall(path), **fields), [])
        self.refused("wall-0.up_to names a roof that is wholly below its `height`", wall(height="5.2 m"))
        self.refused("wall-0.up_to names a roof that is wholly below its `height`", wall(height=f"1{'0' * 400} m"))
        self.refused("wall-0.up_to: no element", wall(up_to="roof-b"))

    def test_a_fault_of_the_roof_or_the_wall_is_reported_once(self):
        for item, fields in ((wall(), {"low_side": 9}), (wall(), {"pitch": "steep"}), (wall(), {"ridge": "2 m", "pitch": None}),
                             (wall(), {"outline": ELL}), (wall(thickness="0 m"), {}), (wall(height="high"), {}), (wall(up_to=7), {}),
                             (wall("[[0 m, 0 m], [0 m, 0 m]]"), {}), (wall(level="lv-9"), {}), (wall(up_to="[roof-a]"), {}),
                             (wall(bulges="[9 m]"), {}), (wall(level=None), {}), (wall(thickness=None), {}), (wall(), {"form": None})):
            self.assertEqual(len(self.build(item, openings=[WINDOW], **fields)), 1, (item, fields))
        self.refused("runs past the end", wall(), openings=[{**WINDOW, "offset": "7 m"}])

    def test_a_window_in_the_gable_fits_under_the_slope(self):
        def window(**fields):
            return {"openings": [{**WINDOW, **fields}]}
        past = wall("[[-3 m, 3 m], [5 m, 3 m]]")  # the roof ends in the middle of the window
        for item, fields in ((wall(), window()), (wall(), window(offset="0.8 m", head="2.94 m")),  # 4 cm: a pitch is no exact thing
                             (wall(height="3 m"), window(offset="0 m", head="3 m")), (past, window())):  # nobody measured its overhang
            self.assertEqual(self.build(item, **fields), [], (item, fields))
        self.refused("op-0.head 3.4 m is above the height of wall-0", wall(up_to=None), **window())
        self.refused("op-0.head is above the top of wall-0, which is 2.90 m there at its lowest", wall(), **window(offset="0.8 m"))
        self.refused("which is 2.90 m there", wall(), **window(offset="4.06 m"))
        self.refused("which is 3.00 m there", wall(height="3 m"), **window(offset="0 m"))  # the roof is lower than the wall there
        self.refused("which is 2.40 m there", past, overhang="0.5 m", **window(offset="2 m"))

    def test_a_window_is_not_held_against_a_roof_nobody_measured(self):
        for fields in ({"pitch": None}, {"eaves": None}, {"outline": None}):
            self.assertEqual(self.build(wall(), openings=[WINDOW], **fields), [], fields)

    def test_a_window_that_stays_is_not_held_up_by_a_roof_that_goes(self):
        self.refused("op-0.head is above the top of wall-0, which is 2.40 m there at its lowest once roof-a is demolished", wall(),
                     openings=[WINDOW], status="demolish")
        self.assertEqual(self.build(wall(), openings=[{**WINDOW, "sill": "1 m", "head": "2.4 m"}], status="demolish"), [])
        self.assertEqual(self.build(wall(status="demolish"), openings=[WINDOW], status="demolish"), [])  # it goes with its wall
        self.assertEqual(self.build(wall(), openings=[WINDOW]), [])
        change = self.house / "states" / "no-roof" / "changes" / "cs-no-roof.yml"
        change.parent.mkdir(parents=True)
        change.write_text("schema_version: 1\nintent: Take the roof off.\nrationale: It leaks.\noperations:\n"
                          "  - {op: set, id: roof-a, expect: {status: null}, to: {status: demolish}}\n")
        (change.parents[1] / "state.yml").write_text("schema_version: 1\nbase: as-built\nchanges: [cs-no-roof]\n")
        [found] = states.validate_states(self.house, KINDS, SEALED)
        self.assertIn("op-0.head is above the top of wall-0", found)

    def test_a_window_that_goes_is_held_against_the_roof_there_is_until_then(self):
        gone = [{**WINDOW, "status": "demolish"}]
        self.assertEqual(self.build(wall(), openings=gone, pitch="20 deg", status="new"), [])
        self.refused("which is 3.31 m there", wall(), openings=gone, pitch="20 deg", status="demolish")

    def test_an_empty_note_on_the_roof_changes_nothing(self):
        self.build(wall(), **{"x-note": "null"})
        self.assertGreater(float(self.table()["wall-0"]["gross_area_m2"]), 5.86 * 2.4 + 1)


class InTheTables(GableCase):
    def test_the_areas_of_a_wall_and_its_materials_have_the_triangle(self):
        self.build(wall(layers="[{material: siding, thickness: 20 mm}]"), openings=[WINDOW])
        gross = 5.86 * 2.4 + 5.86 * (0.07 + 3) / 2 * TAN
        row = self.table()["wall-0"]
        self.assertEqual([row[k] for k in ("height_m", "gross_area_m2", "net_area_m2")], ["2.400", f"{gross:.3f}", f"{gross - 0.8:.3f}"])
        self.assertEqual(self.table("materials")["siding"]["net_area_m2"], f"{gross - 0.8:.3f}")
        for item, fields in ((wall(path=None), {}), (wall(), {"pitch": None})):  # nobody knows how far up it goes
            self.build(item, **fields)
            self.assertEqual(self.table()["wall-0"]["gross_area_m2"], "")


class InTheModel(GableCase):
    def close_to_the_roof(self, m, *names):
        """No corner of a sloping top is off the underside of the roof."""
        for name in names:
            for corners, normal in m.triangles(name):
                if normal[1] > 0.01 and all(p[1] > 3.4 + 1e-4 for p in corners):
                    for x, y, z in corners:
                        self.assertAlmostEqual(y, 3.4 + min(z, 6 - z) * TAN, places=4, msg=(name, x, z))

    def sound(self, m, *names):
        """Every edge of a block is walked once each way."""
        edges = Counter()
        for corners, _ in (triangle for name in names for triangle in m.triangles(name)):
            a, b, c = (tuple(round(v, 4) for v in p) for p in corners)
            edges.update(((a, b), (b, c), (c, a)))
        self.assertEqual({e for e, n in edges.items() if edges[e[::-1]] != n}, set())

    def test_a_gable_end_is_filled_up_to_the_underside(self):
        m = self.model(wall())
        self.assertAlmostEqual(m.volume("wall-0"), 0.14 * (6 * 2.4 + 9 * TAN), places=4)
        self.assertAlmostEqual(m.box("wall-0")[1][1], 1 + 2.4 + 3 * TAN, places=5)
        self.assertGreater(m.hits("wall-0", (-1, 5.0, 3), (1.0, 0, 0)), 0)
        self.assertEqual(m.hits("wall-0", (-1, 5.0, 1), (1.0, 0, 0)), 0)  # above the slope
        self.close_to_the_roof(m, "wall-0")
        self.sound(m, "wall-0")
        self.assertNotIn("unmeasured", m.nodes["wall-0"]["extras"])

    def test_an_eaves_wall_is_cut_along_the_slope(self):
        m = self.model(wall(EAVES))
        self.assertAlmostEqual(m.volume("wall-0"), 8 * 0.14 * (2.4 + 0.07 * TAN), places=4)
        self.close_to_the_roof(m, "wall-0")

    def test_one_wall_round_a_corner_of_the_house_rises_there_too(self):
        for at, wide in ((0.07, 0.14), (0, 0.07)):  # the roof ends at its outer face, or over its middle
            m = self.model(wall(f"[[4 m, {at} m], [{at} m, {at} m], [{at} m, 3 m]]"))  # its last end is square, past the ridge
            above = (4.14 - at) * wide**2 / 2 + 0.14 * ((9 - wide**2) / 2 + 0.07 * (3 - 0.07 / 2))
            self.assertAlmostEqual(m.volume("wall-0"), 2.4 * 0.14 * (7.14 - 2 * at) + above * TAN, places=4)
            self.assertEqual(overlaid(m), set())

    def test_walls_that_meet_under_the_roof_share_no_space_and_leave_none(self):
        corners = ["[0.07 m, 0.07 m]", "[7.93 m, 0.07 m]", "[7.93 m, 5.93 m]", "[0.07 m, 5.93 m]"]
        sides = [f"[{a}, {b}]" for a, b in geometry.sides(corners)]
        ground, names = 8 * 6 - 7.72 * 5.72, [f"wall-{n}" for n in range(4)]
        for raised, over in (((0, 1, 2, 3), 2 * 9 * TAN * 0.14 + 7.72 * 0.14 * 0.14 * TAN), ((1, 3), 2 * 9 * TAN * 0.14), ((3,), 9 * TAN * 0.14), ((), 0)):
            m = self.model(*(wall(p, up_to="roof-a" if n in raised else None) for n, p in enumerate(sides)))
            self.assertEqual(overlaid(m), set())
            self.close_to_the_roof(m, *names)
            self.assertAlmostEqual(sum(map(m.volume, names)), ground * 2.4 + over, places=3)
        m = self.model(*map(wall, sides), wall("[[4 m, 0.07 m], [4 m, 5.93 m]]"), wall("[[0.07 m, 3 m], [7.93 m, 3 m]]", thickness="0.1 m"))
        self.assertEqual(overlaid(m), set())
        self.close_to_the_roof(m, *(f"wall-{n}" for n in range(6)))

    def test_a_level_wall_that_meets_the_slope_shares_no_space_with_it_either(self):
        inner = 0.14 * (2.07 * 2.4 + 2.07 ** 2 / 2 * TAN)  # from y = 0 to 2.07 m, up to the roof
        for at, shared in ((2, 3 * 0.14), (0.6 / TAN, 3 * 0.14 - 0.07 ** 2 / 2 * TAN)):  # the roof is higher than 3 m there, or from the middle on
            for order in (1, -1):
                m = self.model(*[wall(f"[[0.07 m, {at:.9f} m], [7.93 m, {at:.9f} m]]", height="3 m", up_to=None),
                                 wall("[[4 m, 0.07 m], [4 m, 2 m]]")][::order])
                self.assertEqual(overlaid(m), set())
                self.assertAlmostEqual(m.volume("wall-0") + m.volume("wall-1"), 8 * 0.14 * 3 + inner - 0.14 * shared, places=5)
                self.sound(m, "wall-0", "wall-1")

    def test_a_window_in_the_gable_is_a_hole_and_one_that_grazes_the_slope_leaves_no_skin(self):
        m = self.model(wall(), openings=[WINDOW])
        self.assertAlmostEqual(m.volume("wall-0"), 0.14 * (6 * 2.4 + 9 * TAN - 0.8), places=4)
        self.sound(m, "wall-0")
        self.assertEqual([m.hits("wall-0", (-1, 1 + y, 3), (1.0, 0, 0)) > 0 for y in (2.5, 2.7, 3.3, 3.5)], [True, False, False, True])
        m = self.model(wall(), openings=[{**WINDOW, "offset": "0.8 m", "head": "2.94 m"}])
        self.assertEqual(m.hits("wall-0", (-1, 3.91, 0.9), (1.0, 0, 0)), 0)
        self.sound(m, "wall-0")

    def test_nothing_is_made_of_a_roof_nobody_measured(self):
        for fields in ({"pitch": None}, {"eaves": None}, {"outline": None}):
            m = self.model(wall(), openings=[WINDOW], **fields)
            self.assertEqual(m.nodes["wall-0"]["extras"]["unmeasured"], ["up_to"])
            self.assertAlmostEqual(m.volume("wall-0"), 0.14 * 6 * 2.4, places=4)

    def test_over_a_roof_without_a_thickness_no_face_of_a_wall_shows(self):
        for up_to, lift in (("roof-a", 0.001 * math.hypot(1, TAN)), (None, 0.0)):
            for corners, _ in self.model(wall(up_to=up_to), thickness=None).triangles("roof-a"):
                for _, y, z in corners:
                    self.assertAlmostEqual(y, 3.4 + lift + min(z, 6 - z) * TAN, places=5)

    def test_a_wall_rises_only_to_a_roof_that_stands_with_it(self):
        full, flat = 0.14 * (6 * 2.4 + 9 * TAN), 0.14 * 6 * 2.4
        for own, of_roof, wanted in ((None, "demolish", flat), ("new", "demolish", flat), (None, "new", full), ("existing", "existing", full)):
            m = self.model(wall(status=own), status=of_roof)
            self.assertAlmostEqual(m.volume("wall-0"), wanted, places=4, msg=(own, of_roof))
            self.assertNotIn("unmeasured", m.nodes["wall-0"]["extras"])
            self.assertAlmostEqual(float(self.table()["wall-0"]["gross_area_m2"]) * 0.14, wanted, delta=0.05)
        for of_roof, more in (("demolish", True), (None, True), ("new", False)):  # a wall that goes stood under the roof there was
            self.build(wall(status="demolish"), status=of_roof)
            self.assertEqual(float(self.table()["wall-0"]["gross_area_m2"]) > 5.86 * 2.4 + 0.01, more, of_roof)

    def test_what_any_walls_fill_under_a_roof_is_filled_once_and_nothing_else(self):
        rng = random.Random(5)
        for _ in range(40):
            form, blocks = rng.choice(("gable", "hip", "shed")), []
            fields = {"form": form, "low_side": None if form == "hip" else rng.randint(1, 4), "pitch": f"{rng.uniform(10, 60):.2f} deg"}
            for owner in range(rng.randint(1, 4)):
                path = [[f"{rng.uniform(-1, 9):.3f} m", f"{rng.uniform(-1, 7):.3f} m"] for _ in range(rng.choice((2, 2, 3)))]
                half, high = rng.choice((0.07, 0.15)), rng.choice((2.4, 3.1))
                item, elements = house(wall(written(path), up_to=rng.choice(("roof-a", None)), thickness=f"{2 * half} m"), **fields)
                window = {"offset": "0.2 m", "width": "0.6 m", "sill": "1 m", "head": "2.9 m"}
                blocks += [(owner, *b) for b in walls.blocks(item, half, high, [window] * rng.randint(0, 1), walls.cover(item, elements))]
            after = walls.apart(blocks)
            self.assertTrue(all(geometry.height(high, p) - geometry.height(low, p) > -1e-6 for _, ground, low, high in after for p in ground))
            for _ in range(300):
                x, y = p = [c + rng.uniform(-0.3, 0.3) for c in rng.choice(rng.choice(blocks)[1])]
                z = rng.uniform(0, 6)
                before, now = (sum(geometry.height(low, p) < z < geometry.height(high, p) and geometry.within(p, ground) for _, ground, low, high in some)
                               for some in (blocks, after))
                self.assertEqual(now, min(before, 1), (x, y, z))


class InABuildingModel(GableCase):
    def test_the_solid_of_a_building_model_is_that_of_the_3d_model(self):
        for item, fields, pieces, kind in (
                (wall(), {}, 1, "Clipping"), (wall(EAVES), {}, 1, "Clipping"), (wall(), HIP, 1, "Clipping"), (wall(), FLAT, 1, "SweptSolid"),
                (wall("[[1 m, 0.5 m], [5 m, 1 m], [5 m, 5 m]]"), {}, 1, "Clipping"),
                (wall(height="3 m"), {}, 3, "Clipping"),  # lower than the wall at the eaves: its outline and two pieces on top
                (wall(ALONG), {}, 3, "Clipping"), (wall(ALONG), FLAT, 2, "SweptSolid"),
                (wall("[[1 m, 3 m], [6 m, 3 m], [2 m, 4 m]]"), {}, None, "Clipping"),
                (wall("[[0 m, 3.53 m], [0 m, 6 m], [-0.08 m, 6 m], [-0.08 m, 8.47 m]]"), {}, None, "Clipping"),  # it runs on past the roof
                (wall(up_to=None), {}, 1, "SweptSolid")):
            with self.subTest(item=item, fields=fields):
                m, b = self.model(item, **fields), Building(ifc.render(self.house, KINDS))
                _, found = b.one("IfcWall", "wall-0")
                self.assertEqual({v[2] for v in b.of("IfcShapeRepresentation").values() if v[1] == "Body" and v[3] == b.shape(found)}, {kind})
                if pieces:  # else its bend is too sharp for one outline
                    self.assertEqual(len(b.shape(found)), pieces)
                self.assertAlmostEqual(b.volume(found), m.volume("wall-0"), places=3 if pieces else 2)
                low, high = m.box("wall-0")
                for got, wanted in zip(sum(b.box(found), []), [low[0], -high[2], low[1], high[0], -low[2], high[1]], strict=True):
                    self.assertAlmostEqual(got, wanted, places=5)

    def test_a_curved_wall_keeps_its_arcs_under_the_roof(self):
        m, b = self.model(wall("[[4 m, 1 m], [4 m, 5 m]]", bulges="[2 m]")), Building(ifc.render(self.house, KINDS))
        _, found = b.one("IfcWall", "wall-0")
        self.assertEqual(len(b.shape(found)), 1)
        self.assertIn("IFCARCINDEX", b.text)
        self.assertAlmostEqual(b.volume(found), m.volume("wall-0"), delta=0.01)

    def test_a_height_is_given_only_where_it_is_the_same_all_along(self):
        for item, fields, high in ((wall(up_to=None), {}, [2.4]), (wall(), {}, []), (wall(path=None), {}, []), (wall(), {"pitch": None}, []),
                                   (wall(EAVES), {}, []), (wall(), FLAT, [3.0]), (wall(ALONG), FLAT, [])):
            self.assertEqual(self.build(item, **fields), [])
            b = Building(ifc.render(self.house, KINDS))
            self.assertEqual([v[3] for v in b.of("IfcQuantityLength").values() if v[0] == "Height"], high, (item, fields))


if __name__ == "__main__":
    unittest.main()
