"""Wind: the pressure, the coefficients against published examples, and a box on piles worked out by hand, alone and in a study."""

import math
import re
import shutil
import tempfile
import unittest
from itertools import product
from pathlib import Path
from unittest import mock

from support import KINDS, SEALED, HouseCase

from tools.house import geometry, query, solve, spec, states, studies, study_file, study_loads, supports, wind
from tools.house.frame import less

WAYS = {"as drawn": lambda x, y: (x, y), "mirrored": lambda x, y: (-x, y), "turned": lambda x, y: (-y, x),
        "askew": lambda x, y: (0.8 * x - 0.6 * y, 0.6 * x + 0.8 * y), "steep": lambda x, y: (round(0.6 * x - 0.8 * y, 6) + 0.0, round(0.8 * x + 0.6 * y, 6) + 0.0)}  # no 1e-16 for a 0
ASKEW = math.degrees(math.atan2(0.6, 0.8))
GABLE = "form: gable, low_side: 1, eaves: 3 m, pitch: {:g} deg"  # the ridge runs along x
SHED = "form: shed, low_side: 4, eaves: 3 m, pitch: {:g} deg"  # rises along x


def box(way="as drawn", roof="form: flat, eaves: 3 m", up_to=(), floor="2.5 m"):
    """A room of 8 m by 6 m and 3 m high whose floor is 2.5 m above the ground, on four piles of 0.3 m with a brace between two of them;
    the piles stand nearer its left side. The walls `up_to` go up to the roof. Returns its folder."""
    def at(*points):
        return ", ".join("[{:.7g} m, {:.7g} m]".format(*WAYS[way](x, y)) for x, y in points)

    corners = (0, 0), (8, 0), (8, 6), (0, 6)
    house = Path(tempfile.mkdtemp()) / "box"
    (house / "spec").mkdir(parents=True)
    (house / "house.yml").write_text("schema_version: 1\nid: box\nuuid: 5a0c0d6e-58f4-4f0b-9a30-3f3a5b1d7c11\nname: Box\n")
    walls = "".join(f"  - {{id: wall-{n}, level: lv-1, bounds: [rm-1], thickness: 0.2 m, height: 3 m, on: [slab-1], path: [{at(a, b)}]"
                    f"{', up_to: roof-1' if n in up_to else ''}}}\n"
                    for n, (a, b) in enumerate(zip(corners, corners[1:] + corners[:1], strict=True)))
    piles = "".join(f"  - {{id: post-{n}, level: lv-1, form: pile, at: {at(p)}, width: 0.3 m, depth: 0.3 m, top: -0.2 m, ground: -2.5 m, "
                    f"material: pine}}\n"
                    for n, p in enumerate(((1, 1), (5, 1), (5, 5), (1, 5))))
    (house / "spec" / "box.yml").write_text(f"""schema_version: 1
buildings:
  - {{id: bld-1, name: Box}}
levels:
  - {{id: lv-1, name: Floor, building: bld-1, order: 1, elevation: {floor}}}
rooms:
  - {{id: rm-1, level: lv-1, name: Room, height: 3 m, outline: [{at(*corners)}]}}
walls:
{walls}roofs:
  - {{id: roof-1, level: lv-1, outline: [{at(*corners)}], {roof}}}
slabs:
  - {{id: slab-1, level: lv-1, form: floor, thickness: 0.2 m, outline: [{at(*corners)}], on: [post-0, post-1, post-2, post-3]}}
posts:
{piles}braces:
  - {{id: brace-1, level: lv-1, path: [{at((1, 1), (5, 1))}], heights: [-2.5 m, -0.2 m], width: 0.1 m, depth: 0.05 m, ties: [post-0, post-1],
     material: pine}}
""")
    return house


MISSING = "{:.1f} m of outer wall are missing on one side or two: not in the spec, named here, or a roof is there"


def edit(house, old, new, count=-1):
    path = house / "spec" / "box.yml"
    text = path.read_text()
    assert old in text, old
    path.write_text(text.replace(old, new, count))


def drop(house, eid):
    """Take an element out of the house."""
    path = house / "spec" / "box.yml"
    text, found = re.subn(rf"  - \{{id: {eid},.*?\}}\n", "", path.read_text(), flags=re.S)
    assert found == 1, eid
    path.write_text(text)


def parts(house):
    return wind.parts(query.plain_index(house, KINDS))["bld-1"]


def place(house):
    return wind.place(query.plain_index(house, KINDS))["bld-1"]


def whole(house, toward):
    """(what each part gets, and of these the range of the sum of) the force along the wind, the lift and the moment that tips the house, at a
    pressure of 1."""
    (x, y, ground), _ = place(house)
    dx, dy, rows, sums = math.cos(math.radians(toward)), math.sin(math.radians(toward)), [], {which: [[0] * 3, [0] * 3] for which in wind.RANGES}
    for part, faces, which, ends, pushes in wind.forces(parts(house)[0], ground, toward):
        rx, ry, rz = less(part["at"], (x, y, ground))
        found = [(a * dx + b * dy, up, rz * (a * dx + b * dy) - (rx * dx + ry * dy) * up) for a, b, up in pushes]
        rows.append({"element": part["element"], "faces": faces.split(",")[0], "area": part.get("area"), "at": tuple(part["at"]), "range": which,
                     "coefficient": tuple(ends), "found": found})
        sums[which] = [[a + b for a, b in zip(*two, strict=True)] for two in zip(sums[which], found, strict=True)]
    every = [[a + b for a, b in zip(*two, strict=True)] for two in product(*sums.values())]
    return rows, {key: (min(v), max(v)) for key, v in zip(("along", "lift", "tips"), zip(*every, strict=True), strict=True)}


def one(rows, element):
    (found,) = (row for row in rows if row["element"] == element)
    return found


class Pressure(unittest.TestCase):
    def test_the_pressure_of_a_speed(self):
        self.assertAlmostEqual(wind.HALF_AIR * 50 ** 2, 1532.5)
        self.assertAlmostEqual(wind.exposure(10, "open"), 1.0)
        # by EN 4.3 to 4.5: (kr ln(z / z0))2 (1 + 7 / ln(z / z0)), with kr 0.156, 0.19 and 0.2154 and z0 0.003, 0.05 and 0.3 m
        for terrain, height, there in (("sea", 10, 2.98), ("open", 10, 2.35), ("suburban", 10, 1.71), ("sea", 1, 1.81), ("suburban", 5, 1.28)):
            self.assertAlmostEqual(wind.profile(height, *wind.TERRAIN[terrain]), there, 2, (terrain, height))
        for terrain, least in (("sea", 1), ("open", 2), ("suburban", 5)):  # no slower below
            self.assertEqual(wind.exposure(least / 2, terrain), wind.exposure(least, terrain))
            self.assertLess(wind.exposure(least, terrain), wind.exposure(least * 1.1, terrain))

    def test_the_peak_pressure_of_a_published_example(self):
        # structuralbasics.com/how-to-calculate-the-wind-load-of-a-pitched-roof: 24 m/s, air of 1.25 kg/m3, roughness 0.3 m, 6 m up:
        # kr = 0.215, cr = 0.65, Iv = 0.334, vm = 15.5 m/s and a peak velocity pressure of 0.5 kN/m2
        log = math.log(6 / 0.3)
        self.assertAlmostEqual(0.19 * (0.3 / 0.05) ** 0.07, 0.215, 3)
        self.assertAlmostEqual(1 / log, 0.334, 3)
        self.assertAlmostEqual(0.5 * 1.25 * 24 ** 2 * wind.profile(6, 0.3, 5), 500, delta=1)
        self.assertAlmostEqual(0.5 * 1.25 * 15.5 ** 2 * (1 + 7 * 0.334), 500, delta=2)

    def test_the_coefficients_of_a_published_example(self):
        # skyciv.com/docs/tech-notes/loading/en-1991-1-4-wind-load-calculation-example, table 5: 10.973 m high, 19.507 m deep, a roof of
        # 3 in 16, 838.80 Pa: walls D 622.11 and E -321.54 Pa, roof H -361.86 and 94.28, J -691.84 and 73.48
        q, pitch = 838.80, math.degrees(math.atan(3 / 16))
        for found, there in zip(wind.between(wind.WALLS, 10.973 / 19.507), (622.11, -321.54), strict=True):
            self.assertAlmostEqual(found * q, there, delta=0.05)
        slopes = [*wind.between(wind.GABLE[wind.UP], pitch), *wind.between(wind.GABLE[wind.DOWN], pitch)]
        for found, there in zip(slopes, (-361.86, 94.28, -691.84, 73.48), strict=True):
            self.assertAlmostEqual(found * q, there, delta=0.05)

    def test_a_wind_along_a_diagonal_of_published_examples(self):
        # mdpi.com/2075-5309/11/8/342, table 2, by the directional procedure of ASCE 7: a house 3.7 and 12.2 m high at the eaves gets 273 and
        # 513 kN square to its ridge, 128 and 281 kN along it, and in a wind at 45 deg 205 and 385 kN with 96.1 and 211 kN
        for alone, there in ((273, 205), (513, 385), (128, 96.1), (281, 211)):
            self.assertAlmostEqual(wind.DIAGONAL * alone, there, delta=0.3)
        # am-old.ippt.pan.pl/am/article/download/v70p457/pdf, tables 1 and 2: a square post on a wall has a drag of 1.40 on its side, and of
        # 1.06 on its diagonal, which is sqrt(2) as wide
        self.assertAlmostEqual(wind.DIAGONAL * math.sqrt(2), 1.06 * math.sqrt(2) / 1.40, delta=0.02)

    def test_between_the_rows_and_beyond_them(self):
        self.assertEqual(wind.between(wind.WALLS, 0.1), [0.7, -0.3])
        self.assertEqual(wind.between(wind.WALLS, 9), [0.8, -0.7])
        self.assertEqual(wind.between(wind.WALLS, 3), [0.8, -0.6])


def square(high, deep):
    """The coefficients of the windward and the leeward wall of a house from 0.25 to 1 times as high as it is deep."""
    way = (high / deep - 0.25) / 0.75
    return 0.7 + 0.1 * way, -0.3 - 0.2 * way


BOX = square(5.5, 8.2)  # from outside to outside


class BoxCase(unittest.TestCase):
    def house(self, *args, **kwargs):
        house = box(*args, **kwargs)
        self.addCleanup(shutil.rmtree, house.parent)
        self.assertEqual(spec.validate_house(house, KINDS, SEALED), [])
        return house


class Box(BoxCase):
    def test_a_box_on_piles_by_hand(self):
        rows, found = whole(self.house(), 0)
        by = {(row["element"], row["faces"]): row for row in rows}
        front, back = BOX
        self.assertEqual({k: (round(v["area"], 6), v["coefficient"]) for k, v in by.items() if k[0] not in ("wall-0", "wall-2") and v["area"]}, {
            ("wall-3", "windward"): (18, (front * 0.85, front)), ("wall-1", "leeward"): (18, (back * 0.85, back)),
            ("roof-1", "flat"): (48, (0.2, -0.7)), ("slab-1", "underside"): (48, (-1.1, 0.8))})  # from the least lift to the most
        for eid in ("wall-0", "wall-2"):  # along the wind
            self.assertEqual([[round(v, 9) for v in end] for end in one(rows, eid)["found"]], [[0, 0, 0]] * 2)
        # each pile is seen as 0.3 x 2.3 m and the brace, which climbs 2.3 m over 4 m along the wind, as 0.1 x 2.3 m
        for n in range(4):
            self.assertAlmostEqual(one(rows, f"post-{n}")["found"][0][0], 2 * 0.69)
        self.assertAlmostEqual(one(rows, "brace-1")["found"][1][0], 2 * 0.23)
        drag, both = 2 * (4 * 0.69 + 0.23), 18 * (front - back)
        for (low, high), (least, most) in zip(found.values(), (
                (0.85 * both + drag, both + drag), (-0.2 * 48 - 1.1 * 48, 0.7 * 48 + 0.8 * 48),
                # the walls 4 m and the piles 1.15 m above the ground; the roof and the floor over the middle
                (0.85 * both * 4 + drag * 1.15, both * 4 + drag * 1.15)), strict=True):
            self.assertAlmostEqual(low, least, 6)
            self.assertAlmostEqual(high, most, 6)
        self.assertEqual(by["slab-1", "underside"]["at"], (4, 3, 2.3))

    def test_a_gable_roof_by_hand(self):
        house, tan = self.house(roof=GABLE.format(15), up_to=(1, 3)), math.tan(math.radians(15))
        self.assertEqual(parts(house)[1], {})
        front, back = square(5.5 + 3 * tan, 6.2) if 5.5 + 3 * tan < 6.2 else (0.8, -0.5 - 0.2 * ((5.5 + 3 * tan) / 6.2 - 1) / 4)
        rows, found = whole(house, 90)
        self.assertEqual({(r["faces"], *(round(c, 9) + 0.0 for c in r["coefficient"])) for r in rows if r["element"] == "roof-1"}, {
            ("slope the wind blows up", -0.3, 0.2), ("slope the wind blows down", 0.0, -1.0)})
        self.assertEqual({(r["faces"], r["range"]) for r in rows if r["element"] == "roof-1"}, {
            ("slope the wind blows up", "wind_sideways"), ("slope the wind blows down", "wind_lift")})
        self.assertAlmostEqual(one(rows, "wall-1")["area"], 18 + 9 * tan)
        # each slope is 24 m2 on the plan, its middle 1.5 m upwind or downwind of that of the house and half way up; the brace is seen along
        # its 4.61 m. Sideways the most is where the slope in front is pressed with 0.2 while the one behind is sucked at with 1.0
        drag, both, up = 2 * (4 * 0.69 + 0.1 * math.hypot(4, 2.3)), 24 * (front - back), 5.5 + 1.5 * tan
        self.assertAlmostEqual(found["along"][1], both + drag + 24 * tan * (1.0 + 0.2), 6)
        self.assertAlmostEqual(found["lift"][1], 24 * (0.3 + 1.0) + 0.8 * 48, 6)
        self.assertAlmostEqual(found["tips"][1], both * 4 + drag * 1.15 + 24 * (tan * up - 1.5) * (1.0 + 0.2), 6)

    def test_a_wind_along_a_diagonal_by_hand(self):
        house, tan = self.house("askew", GABLE.format(15), up_to=(1, 3)), math.tan(math.radians(15))
        (*_, ground), angle = place(house)
        self.assertEqual(wind.ways(angle), [36.87, 81.87, 126.87, 171.87, 216.87, 261.87, 306.87, 351.87])
        here, high = parts(house)[0], 5.5 + 3 * tan
        (front, back), sides = square(high, 8.2), 0.8 + 0.5 + 0.2 * (high / 6.2 - 1) / 4
        for toward in (81.87, 351.87):  # to the right and down as the house is drawn, and to the right and up
            most, up = [0.0, 0.0], 0.0
            blown = wind.blow(here, ground, angle, toward)
            lifting = wind.stronger(blown, dict.fromkeys(wind.RANGES, 1.0))
            for _, _, _, (x, y, z), way in blown:
                most, up = [most[0] + 0.8 * x + 0.6 * y, most[1] - 0.6 * x + 0.8 * y], up + z * (way == lifting)
            # as in the two tests above: the gable walls with 9 tan(15 deg) more each, the slopes, and the piles and the brace
            self.assertAlmostEqual(most[0], 0.75 * ((18 + 9 * tan) * (front - back) + 2 * (4 * 0.69 + 0.23)), 3)
            self.assertAlmostEqual(abs(most[1]), 0.75 * (24 * sides + 2 * (4 * 0.69 + 0.1 * math.hypot(4, 2.3)) + 24 * tan * 1.2), 3)
            # along the ridge both slopes are lifted with 0.6; across it the one in front is pressed with 0.2 and the other lifted with 1.0,
            # which is less; the floor is the same
            self.assertAlmostEqual(up, 48 * 0.6 + 0.8 * 48, 3)

    def test_a_diagonal_lifts_as_much_as_the_stronger_of_the_winds_beside_it_at_every_corner(self):
        house = self.house(roof=GABLE.format(15), up_to=(1, 3))
        (*_, ground), angle = place(house)
        here = parts(house)[0]

        def lift(wind_toward, fraction):
            return sum(pushes[0][2] + (pushes[1][2] - pushes[0][2]) * fraction[which] for *_, which, _, pushes in wind.forces(here, ground, wind_toward))

        for toward in (angle + 45, angle + 135):
            blown = wind.blow(here, ground, angle, toward)
            for sideways, up in product((0.0, 1.0), repeat=2):
                fraction = dict(zip(wind.RANGES, (sideways, up), strict=True))
                chosen = wind.stronger(blown, fraction)
                found = sum(least[2] + (most[2] - least[2]) * fraction[which] for _, which, least, most, way in blown if way == chosen)
                beside = [lift(toward - 45, fraction), lift(toward + 45, fraction)]
                with self.subTest(toward=toward, sideways=sideways, lift=up):
                    self.assertAlmostEqual(found, max(beside), 6)

    def test_every_row_of_the_slopes(self):
        rows = {GABLE: {5: ((-0.6, 0.0), (-0.6, 0.2), (-0.7, -0.6)), 15: ((-0.3, 0.2), (-1.0, 0.0), (-0.6, -0.5)),
                        30: ((-0.2, 0.4), (-0.5, 0.0), (-0.8, -0.5))},
                SHED: {5: ((-0.6, 0.0), (-0.8, -0.8), (-0.6, -0.5)), 15: ((-0.3, 0.2), (-0.9, -0.9), (-0.8, -0.7)),
                       30: ((-0.2, 0.4), (-0.8, -0.8), (-1.0, -0.8))}}
        for form, (up, along) in {GABLE: (90, 0), SHED: (0, 90)}.items():
            for pitch, (rises, falls, ridge) in rows[form].items():
                house = self.house(roof=form.format(pitch))
                for toward, faces, there in ((up, "slope the wind blows up", rises), (up + 180, "slope the wind blows down", falls),
                                             (along, "slope along the wind", ridge)):
                    with self.subTest(form=form, pitch=pitch, faces=faces):
                        found = [r for r in whole(house, toward)[0] if r["element"] == "roof-1" and r["faces"] == faces]
                        self.assertTrue(found)
                        for low, high in (sorted(r["coefficient"]) for r in found):
                            self.assertAlmostEqual(low, there[0], 6)
                            self.assertAlmostEqual(high, there[1], 6)

    def test_round_piles(self):
        house = self.house()
        edit(house, "form: pile,", "form: pile, shape: round,")
        edit(house, "ground: -2.5 m", "ground: -2.5 m, base: -4 m")  # what is in the ground is out of the wind
        rows, _ = whole(house, 0)
        self.assertEqual(one(rows, "post-0")["coefficient"], (0.7, 2.0))
        self.assertAlmostEqual(one(rows, "post-0")["found"][0][0], 0.7 * 0.69, 6)

    def test_heights_count_from_the_lowest_ground(self):
        plain, high = self.house(), self.house(floor="7.5 m")
        self.assertEqual([place(h)[0] for h in (plain, high)], [(4, 3, 0), (4, 3, 5)])
        for toward in (0, 90):
            for key, there in whole(plain, toward)[1].items():
                for a, b in zip(whole(high, toward)[1][key], there, strict=True):
                    self.assertAlmostEqual(a, b, 6)
        edit(plain, "ground: -2.5 m", "ground: -4 m", 1)
        self.assertEqual(place(plain)[0], (4, 3, -1.5))
        self.assertAlmostEqual(wind.height(parts(self.house(roof=GABLE.format(30)))[0], 0), 5.5 + 3 * math.tan(math.radians(30)))  # to the ridge

    def test_a_brace_is_in_the_wind_whichever_end_it_is_measured_from(self):
        forward = whole(self.house(), 90)
        for old, new in (("path: [[1 m, 1 m], [5 m, 1 m]], heights: [-2.5 m, -0.2 m]", "path: [[5 m, 1 m], [1 m, 1 m]], heights: [-0.2 m, -2.5 m]"),
                         ("heights: [-2.5 m, -0.2 m]", "heights: [-0.2 m, -0.2 m]")):
            house = self.house()
            edit(house, old, new)
            rows, found = whole(house, 90)
            with self.subTest(heights=new):
                self.assertEqual(len([r for r in rows if r["element"] == "brace-1"]), 1)
                self.assertGreater(one(rows, "brace-1")["found"][1][0], 0)
            if "path" in old:  # the same brace
                self.assertEqual({k: [round(v, 9) for v in vs] for k, vs in found.items()}, {k: [round(v, 9) for v in vs] for k, vs in forward[1].items()})

    def test_a_wall_at_an_angle_counts_by_what_the_wind_sees_of_it(self):
        plain = whole(self.house(), 0)[1]["along"]
        for deep in (1, 2):  # the ends of the bay stand at 45 and at 27 deg to the wind
            house = self.house()
            edit(house, "path: [[0 m, 6 m], [0 m, 0 m]]", f"path: [[0 m, 6 m], [-{deep} m, 5 m], [-{deep} m, 1 m], [0 m, 0 m]]")
            edit(house, "8 m, 6 m], [0 m, 6 m]]}", f"8 m, 6 m], [0 m, 6 m], [-{deep} m, 5 m], [-{deep} m, 1 m]]}}", 1)  # the room
            front, back = square(5.5, 8.2 + deep)
            self.assertAlmostEqual(whole(house, 0)[1]["along"][1] - plain[1], 18 * (front - back - BOX[0] + BOX[1]), 6)

    def test_a_mirrored_or_turned_house_in_a_wind_that_goes_with_it(self):
        shed = SHED.format(20) + ", overhang: 0.3 m"
        first = self.house(roof=shed)
        ways = {"mirrored": lambda t: 180 - t, "turned": lambda t: t + 90, "askew": lambda t: t + ASKEW}
        for way, turn in ways.items():
            other = self.house(way, shed)
            for toward in (0, 90, 180, 270):
                with self.subTest(way=way, toward=toward):
                    rows, found = whole(first, toward)
                    others, same = whole(other, turn(toward))
                    self.assertEqual([r["element"] for r in rows], [r["element"] for r in others])
                    for here, there in zip(rows, others, strict=True):
                        for a, b in zip((v for end in here["found"] for v in end), (v for end in there["found"] for v in end), strict=True):
                            self.assertAlmostEqual(a, b, 3)
                    for key in found:
                        for here, there in zip(found[key], same[key], strict=True):
                            self.assertAlmostEqual(here, there, 4)
        self.assertNotAlmostEqual(whole(first, 0)[1]["along"][1], whole(first, 180)[1]["along"][1], 1)

    def test_what_has_no_figures_is_named(self):
        self.assertEqual(parts(self.house())[1], {})
        house = self.house()
        edit(house, ", eaves: 3 m", "")
        edit(house, "post-3, level: lv-1, form: pile, at: [1 m, 5 m],", "post-3, level: lv-1, form: pile,")
        self.assertEqual(parts(house)[1], {"post-3": "where it is, or how high, is not measured", "roof-1": "it is not measured enough: eaves"})
        gable = self.house(roof=GABLE.format(20), up_to=(1,))  # the other end has no `up_to`
        self.assertEqual(parts(gable)[1], {"wall-3": "only up to its `height`: 3.3 m2 more lie below roof-1, but it has no `up_to`, so the figures are a lower bound"})
        self.assertEqual(parts(self.house(roof=GABLE.format(20), up_to=(1, 3)))[1], {})
        self.assertEqual(parts(self.house(roof=SHED.format(31), up_to=(0, 1, 2)))[1],
                         {"roof-1": "it is steeper than 30 deg, for which no numbers were verified"})
        unknown = self.house(roof="form: gable, low_side: 1, pitch: 20 deg", up_to=(1, 3))
        self.assertEqual(parts(unknown)[1].keys(), {"roof-1", "wall-1", "wall-3"})
        bare = self.house()
        edit(bare, ", path: [[8 m, 0 m], [8 m, 6 m]]", "")
        self.assertEqual(parts(bare)[1]["lv-1"], MISSING.format(6))
        self.assertEqual(parts(bare)[1].keys(), {"wall-1", "lv-1"})
        for way, out, gap in (("as drawn", (1, 3), 6), ("askew", (1, 3), 6), ("askew", (0, 2), 8)):  # face to face
            bare = self.house(way)
            for n in out:
                drop(bare, f"wall-{n}")
            self.assertEqual(parts(bare)[1], {"lv-1": MISSING.format(gap)}, (way, out))
        drop(bare := self.house(), "roof-1")
        self.assertEqual(parts(bare)[1], {"bld-1": "no roof is in the spec"})

    def test_only_a_floor_on_posts_with_nothing_under_it_is_open_below(self):
        ROOM = "  - {{id: rm-{0}, level: lv-{0}, name: Room, height: 2 m, outline: [[0 m, 0 m], [{1} m, 0 m], [{1} m, 6 m], [0 m, 6 m]]}}\n"
        plain, upper, store = self.house(), self.house(), self.house()
        edit(upper, "levels:\n", "levels:\n  - {id: lv-2, name: Upper, building: bld-1, order: 2, elevation: 5.5 m}\n")
        edit(upper, "rooms:\n", "rooms:\n" + ROOM.format(2, 8))
        edit(upper, "slabs:\n", "slabs:\n  - {id: slab-2, level: lv-2, form: floor, thickness: 0.2 m, outline: [[0 m, 0 m], [8 m, 0 m], "
                                 "[8 m, 6 m], [0 m, 6 m]], on: [wall-0, wall-1, wall-2, wall-3]}\n")
        edit(upper, "bounds: [rm-1], thickness: 0.2 m,", "bounds: [rm-1], thickness: 0.2 m,")
        self.assertEqual(spec.validate_house(upper, KINDS, SEALED), [])
        self.assertEqual(parts(upper)[1], {})
        for toward in (0, 90):  # the floor of the upper storey, which stands on the walls and so on the piles, is inside
            self.assertEqual(whole(upper, toward)[1], whole(plain, toward)[1])
        edit(store, "levels:\n", "levels:\n  - {id: lv-0, name: Store, building: bld-1, order: 0, elevation: 0 m}\n")
        edit(store, "rooms:\n", "rooms:\n" + ROOM.format(0, 3))
        self.assertEqual(spec.validate_house(store, KINDS, SEALED), [])
        self.assertEqual(parts(store)[1], {"slab-1": "rm-0 under it: it is not open below all over, and no numbers were found for that"})
        self.assertNotIn("slab-1", {part["element"] for part in parts(store)[0]})

    def test_a_floor_near_the_ground_gets_less(self):
        house = self.house()
        edit(house, "ground: -2.5 m", "ground: -0.6 m")
        edit(house, "heights: [-2.5 m, -0.2 m]", "heights: [-0.6 m, -0.2 m]")
        self.assertEqual(spec.validate_house(house, KINDS, SEALED), [])
        low, high = one(whole(house, 0)[0], "slab-1")["coefficient"]  # 0.4 m clear under a house of 3.6 m: a third of a third of it
        self.assertAlmostEqual(low, -1.1 / 3)
        self.assertAlmostEqual(high, 0.8 / 3)
        edit(house, "ground: -0.6 m", "ground: -1.4 m", 1)  # 1.2 m clear at one pile and so a house of 4.4 m: 1.2 of 1.4667 m
        self.assertAlmostEqual(one(whole(house, 0)[0], "slab-1")["coefficient"][1], 0.8 * 1.2 / (4.4 / 3))
        self.assertEqual(one(whole(self.house(floor="1.9 m"), 0)[0], "slab-1")["coefficient"], (-1.1, 0.8))  # 5.5 m high and 2.3 m clear

    def test_a_roof_that_the_wind_gets_under_is_named(self):
        ROOF = "id: roof-1, level: lv-1, outline: [[0 m, 0 m], [{} m, 0 m], [{} m, 6 m], [0 m, 6 m]]"
        for wide, why in ((9, None), (10.5, "it reaches more than 1 m past the rooms under it, as over a porch: the wind under that is not counted, so the figures are a lower bound"),
                          (4, "rm-1 is under a roof for a part only: the wind gets under it there, which is not counted, so the figures are a lower bound")):
            with self.subTest(wide=wide):
                house = self.house()
                edit(house, ROOF.format(8, 8), ROOF.format(wide, wide))
                self.assertEqual(parts(house)[1], {"roof-1": why} if why else {})
                self.assertTrue([part for part in parts(house)[0] if part["element"] == "roof-1"])  # with the pressures outside it: a lower bound, not less
        house = self.house()  # a second roof over the other half: all of the room is under a roof
        edit(house, ROOF.format(8, 8), ROOF.format(4, 4))
        edit(house, "roofs:\n", "roofs:\n  - {id: roof-2, level: lv-1, form: flat, eaves: 3 m, outline: [[4 m, 0 m], [8 m, 0 m], [8 m, 6 m], [4 m, 6 m]]}\n")
        self.assertEqual((spec.validate_house(house, KINDS, SEALED), parts(house)[1]), ([], {}))

    def test_a_roof_on_walls_that_come_down_on_nothing_is_named(self):
        house = self.house()
        edit(house, "eaves: 3 m}", "eaves: 3 m, on: [wall-0, wall-1, wall-2, wall-3]}")
        edit(house, " on: [slab-1], path", " path")  # the walls lose their `on`, so the roof comes down on nothing through them
        elements = query.plain_index(states.derived_house(house, KINDS, SEALED, None), KINDS)
        doc, blows = study_loads.blowing({"loads": [{"kind": "wind", "terrain": "open"}], "stiff_floors": [{"on": "slab-1"}]}, elements)
        ask = lambda values: study_loads.State(house, KINDS, SEALED, "as-built", doc, values, blows=blows)  # noqa: E731
        given = {n: dict.fromkeys(("low", "best", "high"), 6e9 if n.startswith("stiffness") else 5e6 if n == "joint_stiffness" else 1.0)
                 for n in ask({}).needs}
        self.assertIn("roof-1", ask(given).lacks)


class Study(BoxCase):
    """The box in a wind of 40 to 50 m/s over open ground."""
    GONE = "  - {{op: remove, id: wall-{}, expect: {{level: lv-1, bounds: [rm-1], thickness: 0.2 m, height: 3 m, on: [slab-1], path: {}}}}}"
    STATES = {
        "one-wall": GONE.format(1, "[[8 m, 0 m], [8 m, 6 m]]"),
        "no-ends": GONE.format(1, "[[8 m, 0 m], [8 m, 6 m]]") + "\n" + GONE.format(3, "[[0 m, 6 m], [0 m, 0 m]]"),
        "braced": "  - {op: add, kind: braces, element: {id: brace-2, level: lv-1, path: [[5 m, 5 m], [5 m, 1 m]], heights: [-2.5 m, -0.2 m], width: 0.1 m, "
                  "depth: 0.05 m, ties: [post-2, post-1], material: pine}}",
        "crossed": "  - {op: add, kind: braces, element: {id: brace-2, level: lv-1, path: [[5 m, 1 m], [1 m, 1 m]], heights: [-2.5 m, -0.2 m], width: 0.1 m, "
                   "depth: 0.02 m, ties: [post-1, post-0, brace-1], material: pine}}",
        "rod": "  - {op: add, kind: braces, element: {id: brace-2, level: lv-1, path: [[5 m, 5 m], [5 m, 1 m]], heights: [-2.5 m, -0.2 m], shape: round, "
               "width: 0.02 m, depth: 0.02 m, pulls_only: true, ties: [post-2, post-1], material: pine}}"}

    def house(self, *states, load="{kind: wind, low: 40 m/s, high: 50 m/s, terrain: open, source: guess}", **kwargs):
        house = super().house(**kwargs)
        edit(house, "form: flat", "on: [wall-0, wall-2], form: flat")
        for sid in states:
            folder = house / "states" / sid / "changes"
            folder.mkdir(parents=True)
            (folder.parent / "state.yml").write_text(f"schema_version: 1\nbase: as-built\nchanges: [cs-{sid}]\n")
            (folder / f"cs-{sid}.yml").write_text(f"schema_version: 1\nintent: Try it.\nrationale: Why not.\noperations:\n{self.STATES[sid]}\n")
        (house / "studies").mkdir()
        (house / "studies" / "storm.yml").write_text("schema_version: 1\nstates: [{}]\nassumptions:\n{}loads:\n  - {}\n{}".format(
            ", ".join(["as-built", *states]), "".join(f"  - {{name: {name}, low: {size}, high: {size}, source: guess}}\n" for name, size in (
                ("stiffness, materials: [pine]", "8 GPa"), ("bending_limit, materials: [pine]", "12 MPa"), ("joint_stiffness", "5 kN/mm"),
                ("fixed_depth", "1 m"))), load, "stiff_floors:\n  - {on: slab-1, source: guess}\n"))
        return house

    def answer(self, house):
        return studies.build(house, KINDS, SEALED, "storm")

    def told(self, house):
        return [line.split(": ", 1)[1] for line in study_file.validate_studies(house, KINDS, SEALED)]

    def reactions(self, house, at=(4.0, -3.0, 0.0), toward=0):
        """The answer, and state -> (speed, sideways, lift) -> what the frame does to the ground in the wind toward 0 deg, or another way: the
        force, and its moment about a point."""
        out, solved = {}, studies._solve

        def spy(state, doc, given, run):
            found = solved(state, doc, given, run)
            (model, moved, _), _ = found[0][f"wind toward {toward} deg"]
            force, turn = [0.0] * 3, [0.0] * 3
            for link in (link for link in model.links if link.ends):
                six = solve.hold(link, model.at, moved)
                force = [a + b for a, b in zip(force, six, strict=False)]
                turn = [a + b + c for a, b, c in zip(turn, six[3:], solve.cross(less(model.at[link.b], at), six), strict=True)]
            out.setdefault(tuple(run.values()), []).append((force, turn))  # one for each state
            return found

        with mock.patch.object(studies, "_solve", spy):
            answer = self.answer(house)
        return answer, {sid: {ends: found[n] for ends, found in out.items()} for n, sid in enumerate(answer["states"])}

    def test_the_ground_holds_what_the_wind_does_to_the_box(self):
        """As worked out by hand above, at each end of the three ranges; the box tips about the axis across the wind."""
        answer, found = self.reactions(self.house())
        found = found["as-built"]
        self.assertEqual((answer["cases"], len(found), answer["runs"]["count"]), ([f"wind toward {way} deg" for way in range(0, 360, 45)], 15, 15))
        drag, both = 2 * (4 * 0.69 + 0.23), 18 * (BOX[0] - BOX[1])
        for (speed, sideways, lift), (force, turn) in found.items():
            if "best" not in (speed, sideways, lift):
                q = 0.613 * wind.exposure(5.5, "open") * {"low": 40, "high": 50}[speed] ** 2
                walls = both * {"low": 0.85, "high": 1.0}[sideways]
                with self.subTest(speed=speed, sideways=sideways, lift=lift):
                    for a, b in zip(force, (walls + drag, 0, 48 * {"low": -1.3, "high": 1.5}[lift]), strict=True):
                        self.assertAlmostEqual(a / q, b, 3)
                    for a, b in zip(turn, (0, walls * 4 + drag * 1.15), strict=False):  # and a little about the upright, for the brace is at one side
                        self.assertAlmostEqual(a / q, b, 3)
        (row,) = (row for row in answer["states"]["as-built"]["figures"] if row["figure"] == "largest sum of the loads sideways")
        q = 0.613 * wind.exposure(5.5, "open") / 1000
        most = 24 * (square(5.5, 6.2)[0] - square(5.5, 6.2)[1]) + 2 * (4 * 0.69 + 0.1 * math.hypot(4, 2.3))  # on the long side
        self.assertEqual((row["case"], row["unit"], "element" in row), ("wind toward 90 deg", "kN", False))
        self.assertAlmostEqual(row["high"], q * 2500 * most, delta=0.05)
        turned = self.answer(self.house(way="askew"))
        self.assertEqual(turned["cases"], [f"wind toward {way:g} deg" for way in (36.87, 81.87, 126.87, 171.87, 216.87, 261.87, 306.87, 351.87)])
        self.assertIn({**row, "case": "wind toward 126.87 deg"}, turned["states"]["as-built"]["figures"])
        self.assertEqual([(a["of"], a["low"], a["best"], a["high"]) for a in answer["assumptions"][-2:]],
                         [("wind_sideways", 0, 0.5, 1), ("wind_lift", 0, 0.5, 1)])

    def test_a_roof_with_an_opening_lays_its_load_only_where_it_is(self):
        """40 kN down on a roof of which an opening takes 10 of the 48 m2, and so the load of the posts beside it."""
        push = "largest push along a post"
        down = "{kind: down, on: roof-1, low: 40 kN, high: 40 kN, source: guess}"
        plain, holed = self.house(load=down), self.house(load=down)
        edit(holed, "on: [wall-0, wall-2], form: flat", "holes: [[[0.5 m, 0.5 m], [2.5 m, 0.5 m], [2.5 m, 5.5 m], [0.5 m, 5.5 m]]], on: [wall-0, wall-2], form: flat")
        self.assertEqual(spec.validate_house(holed, KINDS, SEALED), [])
        elements = query.plain_index(holed, KINDS)
        self.assertAlmostEqual(sum(map(geometry.area, supports.covers("roof-1", elements)[0])), 38)
        found = []
        for house in (plain, holed):
            (row,) = (row for row in self.answer(house)["states"]["as-built"]["figures"] if row["figure"] == push)
            found.append(row["high"])
        self.assertAlmostEqual(found[0], 12.5, delta=0.05)
        self.assertGreater(found[1], 16, found)

    def test_what_rests_on_a_slab_on_the_ground_is_not_lacking(self):
        """A shed beside the house, with a roof on a wall on a slab on the ground, puts nothing on the piles and is not named."""
        house = self.house()
        edit(house, "slabs:\n", "slabs:\n  - {id: slab-2, level: lv-1, form: ground, thickness: 0.1 m, outline: [[20 m, 0 m], [23 m, 0 m], "
             "[23 m, 3 m], [20 m, 3 m]]}\n", 1)
        edit(house, "walls:\n", "walls:\n  - {id: wall-9, level: lv-1, thickness: 0.2 m, height: 3 m, on: [slab-2], path: [[20 m, 0 m], [23 m, 0 m]]}\n", 1)
        edit(house, "roofs:\n", "roofs:\n  - {id: roof-9, level: lv-1, outline: [[20 m, 0 m], [23 m, 0 m], [23 m, 3 m], [20 m, 3 m]], form: flat, "
             "eaves: 3 m, on: [wall-9]}\n", 1)
        self.assertEqual(spec.validate_house(house, KINDS, SEALED), [])
        self.assertNotIn("roof-9", " ".join(self.answer(house)["warnings"]))
        edit(house, "walls:\n", "walls:\n  - {id: wall-8, level: lv-1, thickness: 0.2 m, height: 3 m, path: [[20 m, 3 m], [23 m, 3 m]]}\n", 1)
        edit(house, "on: [wall-9]", "on: [wall-9, wall-8]")
        self.assertIn("roof-9", " ".join(self.answer(house)["warnings"]))  # part of it comes down on nothing

    def test_the_ground_holds_what_a_wind_along_a_diagonal_does_to_the_box(self):
        """Toward 45 deg: 0.75 of what the winds to the right and down the page do sideways, at the same heights, and the same lift, for all
        that the wind lifts is flat."""
        _, found = self.reactions(self.house(), toward=45)
        ways = 18 * (BOX[0] - BOX[1]), 24 * (square(5.5, 6.2)[0] - square(5.5, 6.2)[1])
        drags = [2 * (4 * 0.69 + 0.1 * long) for long in (2.3, math.hypot(4, 2.3))]
        for (speed, sideways, lift), (force, turn) in found["as-built"].items():
            if "best" not in (speed, sideways, lift):
                q = 0.613 * wind.exposure(5.5, "open") * {"low": 40, "high": 50}[speed] ** 2
                (x, tips), (y, rolls) = ((0.75 * (wall + drag), 0.75 * (wall * 4 + drag * 1.15)) for wall, drag in zip(
                    (way * {"low": 0.85, "high": 1.0}[sideways] for way in ways), drags, strict=True))
                for a, b in zip((*force, *turn[:2]), (x, -y, 48 * {"low": -1.3, "high": 1.5}[lift], rolls, tips), strict=False):
                    self.assertAlmostEqual(a / q, b, 3, (speed, sideways, lift))

    def test_a_wind_that_names_its_ways(self):
        """The four square to the house alone, and a storm that turns while its eye goes by."""
        row = "{kind: wind, low: 40 m/s, high: 50 m/s, terrain: open, source: guess}"
        told = {}
        for ways in ("0 deg, 90 deg, 180 deg, 270 deg", "0 deg, 45 deg"):
            answer = self.answer(self.house(load=row.replace("wind,", f"wind, toward: [{ways}],")))
            self.assertEqual(answer["cases"], [f"wind toward {way}" for way in ways.split(", ")])
            told[len(ways)] = answer
        square, turned = told.values()
        self.assertIn("a wind along a diagonal of the house, which can bend square posts up to half more", " ".join(square["not_covered"]))
        self.assertIn("the pressure inside the house", " ".join(square["not_covered"]))
        self.assertNotIn("diagonal", " ".join(turned["not_covered"]) + " ".join(square["method"]))
        self.assertIn("a wind along a diagonal is that of the two ways beside it", " ".join(turned["method"]))
        storm = "\n  - ".join(f"{{name: {name}, kind: wind, case: {name}, toward: [{way} deg], low: {low} m/s, high: {low + 5} m/s, terrain: open, source: guess}}"
                             for name, way, low in (("first", 45, 30), ("worst", 90, 45), ("behind the eye", 270, 40)))
        answer = self.answer(self.house(load=storm))
        self.assertEqual(answer["cases"], ["first: wind toward 45 deg", "worst: wind toward 90 deg", "behind the eye: wind toward 270 deg"])
        for way, ways, why in (("as drawn", "30 deg", "a wind toward 30 deg: it goes square to the house or along a diagonal, toward 0, 45, 90, 135, 180, "
                                                      "225, 270, 315 deg"),
                               ("askew", "36.87 deg, 80 deg", "a wind toward 80 deg: .* toward 36.87, 81.87, ")):
            with self.assertRaisesRegex(study_file.StudyError, why):
                self.answer(self.house(way=way, load=row.replace("wind,", f"wind, toward: [{ways}],")))

    def test_a_house_turned_a_little_takes_the_ways_it_names_itself(self):
        """The ways of a house turned by 53.13 deg are those of 8.13 deg and the others 45 deg apart: all of them are asked for."""
        row = "{kind: wind, toward: [%s], low: 40 m/s, high: 50 m/s, terrain: open, source: guess}"
        for way, square in (("askew", 36.87), ("steep", 53.13)):
            ways = wind.ways(square)
            with self.subTest(way):
                self.assertEqual(self.answer(self.house(way=way, load=row % ", ".join(f"{toward:g} deg" for toward in ways)))["cases"],
                                 [f"wind toward {toward:g} deg" for toward in ways])

    def test_the_figures_of_each_case(self):
        """Side by side for the states; the largest of all cases is what the answer has for each state."""
        plain = self.answer(self.house("braced"))
        by_case = plain["by_case"]
        self.assertIn("largest bending stress in a pile", by_case)
        self.assertNotIn("largest bending stress in post-0", by_case)
        rows = {(sid, row["figure"]): row for sid, state in plain["states"].items() for row in state["figures"]}
        for figure, cases in by_case.items():
            self.assertEqual([*cases], plain["cases"])
            for sid in ("as-built", "braced"):
                there, most = rows[sid, figure], [max(states[sid][n] for states in cases.values()) for n in range(3)]
                self.assertEqual((most[1:], cases[there["case"]][sid][2]), ([there["best"], there["high"]], there["high"]), (sid, figure))
                self.assertLessEqual(most[0], there["low"])  # in no run are all cases at their mildest
        across = by_case["largest sideways movement"]["wind toward 90 deg"]
        self.assertLess(across["braced"][1], across["as-built"][1])  # the new brace is on the side at the right, along y

    def test_each_state_gets_its_own_wind(self):
        """Toward 0 deg: a brace across the wind brings its own."""
        with mock.patch.object(studies, "ALL", 0):  # the worst alone is enough
            answer, found = self.reactions(self.house("braced", "rod"))
        plain, *others = (found[sid]["high", "high", "high"] for sid in ("as-built", "braced", "rod"))
        q = 0.613 * wind.exposure(5.5, "open") * 2500
        for (force, turn), wide in zip(others, (0.1, 0.02), strict=True):  # seen from the side, where it is 4.61 m long; the middle of it is 1.15 m up
            self.assertAlmostEqual((force[0] - plain[0][0]) / q, 2 * wide * math.hypot(4, 2.3), 3)
            self.assertAlmostEqual((turn[1] - plain[1][1]) / q, 2 * wide * math.hypot(4, 2.3) * 1.15, 3)
        (order,) = (row["order"] for row in answer["ranking"] if row["figure"] == "largest sum of the loads sideways")
        self.assertEqual(order, "as-built, rod < braced")  # on the long sides the wind is the most

    def test_a_brace_that_buckles_though_it_is_tied_to_its_cross_is_not_told_to_tie_it(self):
        (said,) = (text for text in self.answer(self.house("crossed"))["past_a_limit"] if "buckles" in text and text.startswith("crossed: "))
        self.assertRegex(said, "^crossed: brace-2 is pushed with .* at most, though a brace is tied to it already: try .*`pulls_only`$")

    def test_braces_that_buckle_and_stiff_floors_are_named(self):
        """Both braces are 0.1 x 0.05 m of 8 GPa, bend about the 0.05 m, and are free for sqrt(4^2 + 2.3^2) m; the rod can only pull."""
        answer = self.answer(house := self.house("braced", "rod"))
        rows = {sid: {row["figure"]: row for row in state["figures"]} for sid, state in answer["states"].items()}
        push, share = "largest force along a brace", "largest push along a brace against what buckles it"
        holds = math.pi ** 2 * 8e9 * 0.1 * 0.05 ** 3 / 12 / (4 ** 2 + 2.3 ** 2) / 1e3
        self.assertAlmostEqual(rows["braced"][share]["high"] / (rows["braced"][push]["high"] / holds), 1, delta=0.02)
        self.assertGreater(rows["braced"][share]["high"], 1)
        said = [text for text in answer["past_a_limit"] if "buckles" in text]
        self.assertRegex(said[1], "^braced: brace-[12] is pushed with [0-9.]+ times what buckles it at the best numbers and .*tie the two there; .*`pulls_only`$")
        self.assertEqual(rows["rod"][share]["element"], "brace-1")
        self.assertTrue([text for text in answer["warnings"] if "`stiff_floors`" in text])
        drop(house, "brace-1")
        study = house / "studies" / "storm.yml"
        study.write_text(study.read_text().replace(", braced, rod", ""))
        self.assertNotIn("`stiff_floors`", " ".join(self.answer(house)["warnings"]))  # there is no brace to compare

    def test_a_state_that_lacks_what_another_has_gets_no_figures(self):
        why = f"lv-1: {MISSING.format(6)}"
        answer = self.answer(self.house("one-wall", "no-ends"))
        self.assertIsNotNone(answer["states"]["as-built"]["figures"])
        for sid in ("one-wall", "no-ends"):
            self.assertEqual(answer["states"][sid]["no_figures_because"], [f"the wind on this is not counted, and in another state it is: {why}"])
        house = self.house("braced")  # both lack it
        drop(house, "wall-1")
        answer = self.answer(house)
        self.assertEqual([state["no_figures_because"] for state in answer["states"].values()], [[], []])
        self.assertIn(f"the wind on this is not counted in full, in any state: {why}", answer["warnings"])
        house = self.house()
        edit(house, "on: [wall-0, wall-2], form", "form")
        self.assertIn("the wind on this is not counted in full, in any state: roof-1: it has no `on`, and may lie on wall-0, wall-1, wall-2, wall-3",
                      self.answer(house)["warnings"])

    def test_the_file(self):
        good = "{kind: wind, low: 40 m/s, high: 50 m/s, terrain: open, source: guess}"
        for old, new, why in ((", terrain: open", "", "missing required field 'terrain'"), ("open", "hills", "not one of sea, open, suburban"), ("40 m/s", "40 kN", "expected speed"),
                              ("kind: wind", "kind: wind, on: slab-1", "'on' does not go with this kind of load"),
                              ("kind: wind", "kind: down, on: slab-1", "'terrain' does not go with this kind of load"),
                              ("kind: wind", "kind: wind, name: wind_lift", "has the `name` of an assumption")):
            told = self.told(self.house(load=good.replace(old, new)))
            self.assertTrue(told and why in told[0], (new, told))
        house = self.house(load=good.replace("wind,", "wind, case: storm,") + "\n  - {kind: down, on: slab-1, low: 1 kPa, high: 1 kPa, source: guess}")
        self.assertEqual(self.answer(house)["cases"], ["down", "storm: down", *(f"storm: down and wind toward {way} deg" for way in range(0, 360, 45))])
        self.assertIn("the weight of the house", self.answer(house)["warnings"][0])
        edit(house, ", ground: -2.5 m", ", base: -5 m")
        with self.assertRaisesRegex(study_file.StudyError, "a wind needs a measured outer wall of bld-1, and a post with the `ground` beside it"):
            self.answer(house)
        far = {f"{kind}-{n}": (f"{kind}s", {"level": f"level-{n}", "building": f"bld-{n}"}) for kind in ("slab", "level") for n in (1, 2)}
        with self.assertRaisesRegex(study_file.StudyError, "a wind blows on one building: make a study for each of bld-1, bld-2"):
            study_loads.blowing({"loads": [{"kind": "wind"}, {"kind": "down", "on": "slab-1"}, {"kind": "down", "on": "slab-2"}]}, far)


class Command(HouseCase):
    def run_wind(self, speed, state=None):
        return self.command("wind", speed=speed, state=state, terrain="sea")

    def test_the_example(self):
        code, out, _ = self.run_wind(["100 mph", "60 m/s"], "deck-post")
        said = out.splitlines()
        self.assertEqual((code, said[0]), (0, wind.USE))
        self.assertIn("4.48 m high above the lowest ground beside a post, gust pressure (sea) 1.326 to 2.389 kPa; it tips over about x 2.75 m", said[2])
        self.assertEqual([line.split(" deg")[0] for line in said if " tipping" in line], [f"toward {way}" for way in (0, 90, 180, 270)])
        named = {line.split(":")[0].strip() for line in said if line.startswith("  ")}
        self.assertLessEqual({"roof-main", "roof-office", "wall-e-01", "post-deck-3", "brace-deck-1"}, named)
        self.assertFalse({"wall-i-01", "wall-i-02", "wall-i-03", "wall-w-02", "slab-deck"} & named)  # between two rooms, and an open deck
        self.assertTrue(said[-1].startswith("INCOMPLETE, wall-w-02: roof-main is over one of its two rooms only"), said[-1])

    def test_the_sums_are_those_of_the_parts(self):
        out = self.run_wind(["50 m/s"])[1]
        for text in re.split("(?m)^toward ", out)[1:]:
            (whole_of, *rows), most = text.splitlines(), []
            for row in [row for row in rows if row.startswith("  ")]:
                most.append(max(map(float, re.search(r": (\S+)(?: to (\S+))? sideways", row).groups("-99"))))
            self.assertGreaterEqual(sum(most) + 0.1 * len(most), float(re.search(r"(\S+) sideways", whole_of)[1]))

    def test_what_it_refuses(self):
        for more, why in (((["50"],), "not a quantity"), ((["50 m"],), "expected speed"), ((["50 m/s"], "none"), "none"), ((["-5 m/s"],), "above 0")):
            code, _, err = self.run_wind(*more)
            self.assertEqual(code, 1, more)
            self.assertIn(why, err)
