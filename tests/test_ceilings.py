"""Ceilings: what fits a room, the heights, areas and volume under them, furniture below a slope, and the models."""

import csv
import io
import math
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from support import KINDS, SEALED, HouseCase  # noqa: E402
from test_gltf import Model, overlaid  # noqa: E402
from test_ifc import Building  # noqa: E402

from tools.house import export, gltf, ifc, quantities, query, states  # noqa: E402

OUTLINE = "    outline: [[0 m, 0 m], [4 m, 0 m], [4 m, 3 m], [0 m, 3 m]]\n"  # of the kitchen: 4 m along its side 1 and 3 m deep
SHED = {"id": "ceil-test", "room": "rm-kitchen", "form": "shed", "low_side": 1, "height": "1 m", "pitch": "45 deg"}  # 1 m to 4 m
FLAT = {"form": "flat", "low_side": None, "pitch": None, "height": "2.4 m"}
GABLE = {"form": "gable", "height": "2 m", "pitch": "45 deg"}  # its ridge 1.5 m in, at 3.5 m
HIP = {**GABLE, "form": "hip", "low_side": None}
STRIP = "[[0 m, 0 m], [4 m, 0 m], [4 m, 1 m], [0 m, 1 m]]"  # along side 1
MIDDLE = "[[[1 m, 1 m], [3 m, 1 m], [3 m, 2 m], [1 m, 2 m]]]"
NEARLY = "[[0.05 m, 0.05 m], [3.95 m, 0.05 m], [3.95 m, 2.95 m], [0.05 m, 2.95 m]]"  # along the faces of the walls
RISE = math.sqrt(2)


class CeilingCase(HouseCase):
    def setUp(self):
        super().setUp()
        self.edit("structure.yml", "    height: 8 ft\n    area: 12 m2\n", "    height: 4 m\n")

    def no_height(self):
        self.edit("structure.yml", "    height: 4 m\n", "")

    def ceilings(self, *each):
        """The kitchen's ceilings, each as what differs from SHED; None leaves a field out."""
        self.more("ceilings", *(", ".join(f"{k}: {v}" for k, v in {**SHED, **fields}.items() if v is not None) for fields in each))

    def sound(self, *each):
        self.ceilings(*each)
        self.fine()

    def wrong(self, field, why, **fields):
        self.ceilings(fields)
        self.one(f"ceil-test.{field}", why)

    def row(self, table, eid):
        self.fine()
        return next(r for r in csv.DictReader(io.StringIO(quantities.render(self.house, KINDS, table))) if r["id"] == eid)

    def volume(self, *each):
        self.ceilings(*each)
        return self.row("rooms", "rm-kitchen")["volume_m3"]


class Checks(CeilingCase):
    def test_every_form_passes_whole_or_with_things_left_out(self):
        for fields in ({}, {"low_side": 4, "pitch": "30 deg"}, FLAT, GABLE, HIP, {"pitch": None, "high": "3.9 m"}, {"height": None, "high": "3.9 m"},
                       {"height": None}, {"pitch": None}, {**FLAT, "height": None}, {"outline": STRIP}, {"holes": MIDDLE},
                       {"outline": STRIP, "holes": "[[[1 m, 0.2 m], [2 m, 0.2 m], [2 m, 0.8 m]]]"},
                       {"height": "0 m", "pitch": "50 deg", "thickness": "12.5 mm"}):  # an attic, down to its floor
            with self.subTest(fields):
                self.sound(fields)

    def test_a_room_and_its_ceiling_need_no_outline(self):
        self.edit("structure.yml", OUTLINE, "")
        self.sound({})
        self.wrong("holes", "needs an `outline`, its own or that of its room", holes=MIDDLE)
        self.wrong("height", "is above the `height`", height="4.1 m")
        self.wrong("high", "is above the `height`", high="4.1 m")

    def test_what_is_wrong_is_said_in_the_words_of_a_ceiling(self):
        self.wrong("low_side", "is missing: a shed ceiling", low_side=None)
        self.wrong("high", "is not above `height`", pitch=None, high="1 m")
        self.wrong("high", "does not go with a flat ceiling", **{**FLAT, "high": "2.4 m"})
        self.wrong("pitch", "from `height` to `high` over this outline is 33.7 deg", high="3 m", pitch="50 deg")
        ell = "[[0 m, 0 m], [4 m, 0 m], [4 m, 3 m], [2 m, 3 m], [2 m, 2 m], [0 m, 2 m]]"
        self.wrong("outline", "of a gable ceiling has four corners: write one ceiling per wing", form="gable", outline=ell)
        self.edit("structure.yml", OUTLINE, f"    outline: {ell}\n")
        self.wrong("outline", "it has none of its own, so it is over all of its room", form="hip", low_side=None)

    def test_a_malformed_field_is_reported_once(self):
        for fields in ({"pitch": "95 deg"}, {"height": "-1 m"}, {"height": "high"}, {"form": "dome"}, {"low_side": "0"}, {"room": "rm-nowhere"},
                       {"room": "[rm-kitchen]"}, {"outline": "[[0 m, 0 m], [4 m, 0 m]]"}, {"thickness": "0 m"}, {"form": None}, {"room": None},
                       {"height": f"1{'0' * 400} m"}, {"holes": "[[[1 m, 1 m], [3 m, 1 m]]]"}, {"holes": "none"}):
            with self.subTest(fields):
                self.ceilings(fields)
                self.one("ceil-test")

    def test_holes_lie_inside(self):
        self.wrong("holes[0]", "touches or crosses the outline", holes="[[[0 m, 1 m], [3 m, 1 m], [3 m, 2 m]]]")
        self.wrong("holes[0]", "is not inside the outline", outline=STRIP, holes="[[[1 m, 1.5 m], [3 m, 1.5 m], [3 m, 2 m]]]")

    def test_a_ceiling_is_in_its_room(self):
        larger = "[[0 m, 0 m], [4 m, 0 m], [4 m, 5 m], [0 m, 5 m]]"
        for outline in ("[[5 m, 1 m], [6 m, 1 m], [6 m, 2 m], [5 m, 2 m]]", larger):
            self.wrong("outline", "lies partly outside rm-kitchen", **{**FLAT, "outline": outline})
        self.sound({**FLAT, "outline": "[[-0.5 m, -0.5 m], [4.5 m, -0.5 m], [4.5 m, 3.5 m], [-0.5 m, 3.5 m]]"})  # over thick walls
        self.sound({**FLAT, "status": "demolish", "outline": larger})  # the room was larger
        self.edit("structure.yml", OUTLINE, "    outline: [[0 m, 0 m], [4 m, 0 m], [4 m, 0.4 m], [0.4 m, 0.4 m], [0.4 m, 3 m], [0 m, 3 m]]\n")
        self.wrong("outline", "lies partly outside", **{  # its corners are those of the room, but not what is between them
            **FLAT, "outline": "[[0 m, 0 m], [4 m, 0 m], [4 m, 0.4 m], [0.4 m, 3 m], [0 m, 3 m]]"})

    def test_a_ceiling_may_not_cross_a_deep_notch_of_its_room(self):
        whole, notched = OUTLINE.split(": ")[1].strip(), "    outline: [[0 m, 0 m], [0.2 m, 0 m], [0.2 m, 2 m], [{0} m, 2 m], [{0} m, 0 m], [4 m, 0 m], [4 m, 3 m], [0 m, 3 m]]\n"
        self.edit("structure.yml", OUTLINE, notched.format(1.9))  # the middle of side 1 is over the room, but a place in the notch is 85 cm off
        self.wrong("outline", "lies partly outside rm-kitchen", **{**FLAT, "outline": whole})
        self.edit("structure.yml", "1.9 m", "1.68 m")
        self.sound({**FLAT, "outline": whole})  # 74 cm off

    def test_the_height_of_a_room_is_that_of_its_highest_point(self):
        self.wrong("height", "is above the `height` of rm-kitchen", height="1.06 m")
        self.sound({"height": "1.04 m"})
        self.wrong("high", "is above the `height`", pitch=None, high="4.1 m")
        self.sound({"height": "2 m", "status": "demolish"})  # as furniture may be, it is left behind by the new height
        self.no_height()
        self.sound({"height": "9 m"})

    def test_what_another_ceiling_hides_is_not_held_against_the_height(self):
        self.edit("structure.yml", "    height: 4 m\n", "    height: 2.4 m\n")
        self.sound({"id": "ceil-flat", **FLAT}, {**GABLE, "height": "1 m"})  # its ridge would be at 2.5 m
        self.sound({"id": "ceil-far", "low_side": 3, "height": "0.9 m"}, {"height": "0.9 m"})  # two slopes over all of the room that meet at 2.4 m
        self.wrong("height", "is above the `height`", height="1 m")

    def test_what_is_drawn_past_the_room_is_not_held_against_it(self):
        past = "[[-0.25 m, -0.25 m], [4.25 m, -0.25 m], [4.25 m, 3.25 m], [-0.25 m, 3.25 m]]"  # 0.75 m to 4.25 m, and 1 m to 4 m in the room
        self.sound({"outline": past, "height": "0.75 m"})
        self.wrong("height", "is above the `height`", outline=past, height="0.81 m")
        self.sound({"outline": past, "height": None, "high": "3 m"})  # 0.5 m below the floor in the wall, 0.25 m within the room

    def test_a_low_side_is_not_below_the_floor(self):
        self.wrong("pitch", "brings part of it below the floor", height=None, high="2.4 m")  # 0.6 m below
        self.sound({"height": None, "high": "2.8 m"})  # 0.2 m: a pitch is not read to a tenth of a degree
        self.edit("structure.yml", OUTLINE, "    outline: [[0 m, 0 m], [4 m, 0 m], [4 m, 1 m], [2 m, 1 m], [2 m, 3 m], [0 m, 3 m]]\n")
        self.wrong("pitch", "brings part of it below the floor", low_side=4, height="0.7 m", outline=None)  # it falls on past its low side


class Figures(CeilingCase):
    def derived(self, **fields):
        self.sound(fields)
        return {k: v["si"] for k, v in export.build(self.house, KINDS)["derived"].get("ceil-test", {}).items()}

    def test_heights_pitch_and_area(self):
        for fields, wanted in (({}, (45, 1, 4, 12 * RISE)), (FLAT, (0, 2.4, 2.4, 12)), (GABLE, (45, 2, 3.5, 12 * RISE)),
                               ({"pitch": None, "high": "4 m"}, (45, 1, 4, 12 * RISE)), ({"height": None, "high": "4 m"}, (45, 1, 4, 12 * RISE)),
                               (HIP, (45, 2, 3.5, 12 * RISE)), ({**HIP, "holes": MIDDLE}, (45, 2, 3, 10 * RISE)),  # its ridge is in the hole
                               ({"outline": STRIP, "holes": "[[[1 m, 0.2 m], [2 m, 0.2 m], [2 m, 0.8 m], [1 m, 0.8 m]]]"}, (45, 1, 2, 3.4 * RISE))):
            with self.subTest(fields):
                self.close(map(self.derived(**fields).get, ("pitch", "lowest", "highest", "area")), wanted, delta=1e-6)
        self.assertEqual(set(self.derived(height=None)), {"pitch", "area"})
        self.assertEqual(self.derived(pitch=None), {})

    def test_the_volume_of_a_room_is_that_under_its_ceilings(self):
        whole, soffit = {**FLAT, "id": "ceil-a", "height": "3 m"}, {**FLAT, "id": "ceil-b", "outline": STRIP, "height": "2 m"}
        for each, wanted in (([{"status": "demolish"}], "48.000"), ([{}], "30.000"), ([FLAT], "28.800"), ([GABLE], "33.000"),
                             ([HIP], "30.750"),  # 24, a ridge of 1 m and two halves of a pyramid
                             ([whole, soffit], "32.000"), ([soffit], "40.000"),  # the rest is as high as the room
                             ([{**whole, "holes": MIDDLE}, {**soffit, "outline": MIDDLE[1:-1], "height": "3.5 m"}], "37.000"),  # a tray
                             ([{}, {**whole, "height": "2 m"}], "22.000"),  # a slope that goes on above a flat ceiling: 1.5 m and 2 m
                             ([{"height": None, "high": "2.8 m"}], "15.680")):  # the slope meets the floor 0.2 m in
            with self.subTest(each):
                self.assertEqual(self.volume(*each), wanted)

    def test_an_unknown_volume_is_not_made_up(self):
        self.assertEqual(self.volume({"height": None}), "")
        self.assertEqual(self.volume({}, {**FLAT, "id": "ceil-b", "height": None, "outline": STRIP}), "")
        self.no_height()
        self.assertEqual(self.volume({}), "30.000")
        self.assertEqual(self.volume({**FLAT, "outline": STRIP}), "")
        self.assertEqual(self.volume({**FLAT, "outline": NEARLY}), "28.800")

    def test_the_holes_of_a_room_are_those_of_its_ceiling_unless_it_says_otherwise(self):
        self.edit("structure.yml", OUTLINE, f"{OUTLINE}    holes: {MIDDLE}\n")
        for fields, area in (({}, "10.000"), ({"outline": OUTLINE.split(": ")[1].strip()}, "12.000"), ({"holes": "[]"}, "12.000")):
            self.ceilings({**FLAT, **fields})
            self.assertEqual((self.row("ceilings", "ceil-test")["area_m2"], self.row("rooms", "rm-kitchen")["volume_m3"]), (area, "24.000"))

    def test_the_export_and_show(self):
        self.sound({})
        found = export.build(self.house, KINDS)["derived"]
        self.assertEqual(found["rm-kitchen"], {"area": {"si": 12.0, "unit": "m2"}, "volume": {"si": 30.0, "unit": "m3"}})
        self.assertEqual(set(found["rm-office"]), {"area"})
        self.assertEqual({k: v["unit"] for k, v in found["ceil-test"].items()}, {"pitch": "deg", "lowest": "m", "highest": "m", "area": "m2"})
        for fields, said in (({"holes": MIDDLE}, "pitch 45.0 deg (12.0 in 12), underside up to 4.00 m above the floor, 14.1 m2 along the slope"),
                             ({"height": None}, "pitch 45.0 deg (12.0 in 12), 17.0 m2 along the slope"), ({"room": "rm-nowhere"}, "referenced by: nothing"),
                             ({"room": "[rm-kitchen]"}, "referenced by: nothing"), ({"outline": "[]"}, "referenced by: nothing")):
            self.ceilings(fields)
            self.assertEqual(query.show(self.house, KINDS, "ceil-test").splitlines()[-1], said)

    def test_a_state_may_assert_the_volume(self):
        self.sound({})
        folder = self.house / "states" / "lower"
        (folder / "changes").mkdir(parents=True)
        (folder / "changes" / "cs-lower.yml").write_text(
            "schema_version: 1\nintent: A lower ceiling\nrationale: Heating\n"
            "operations:\n  - {op: set, id: ceil-test, expect: {pitch: 45 deg, high: null}, to: {pitch: null, high: 2 m}}\n")
        for limit, problems in (("18 m3", 0), ("17.9 m3", 1)):
            (folder / "state.yml").write_text("schema_version: 1\nname: Lower\nbase: as-built\nchanges: [cs-lower]\nchecks:\n"
                                              f"  - {{id: rm-kitchen, derived: volume, is: le, value: {limit}}}\n")
            self.assertEqual(len(states.validate_states(self.house, KINDS, SEALED)), problems)

    def test_the_table(self):
        self.sound({"name": "=Slope", "thickness": "12.5 mm", "status": "new"}, {**FLAT, "id": "ceil-unknown", "height": None})
        self.assertEqual(quantities.render(self.house, KINDS, "ceilings").splitlines()[:1] + [
            line for line in quantities.render(self.house, KINDS, "ceilings").splitlines() if "kitchen" in line], [
            "id,name,room,form,status,pitch_deg,lowest_m,highest_m,thickness_m,area_m2",
            "ceil-test,'=Slope,rm-kitchen,shed,new,45.000,1.000,4.000,0.012,16.971", "ceil-unknown,,rm-kitchen,flat,,0.000,,,,12.000"])

    def test_an_unmarked_ceiling_takes_the_status_of_its_room(self):
        self.edit("structure.yml", "    order: 1\n", "    order: 1\n    status: new\n")
        self.ceilings({}, {"id": "ceil-kept", "status": "existing"})
        self.assertEqual([self.row("ceilings", eid)["status"] for eid in ("ceil-test", "ceil-kept")], ["new", "existing"])
        self.mark("rm-kitchen", "demolish")
        self.assertEqual([self.row("ceilings", eid)["status"] for eid in ("ceil-test", "ceil-kept")], ["demolish", "existing"])


class Furniture(CeilingCase):
    """Under a slope from 1 m at y = 0 to 4 m at y = 3."""

    def setUp(self):
        super().setUp()
        self.ceilings({})

    def put(self, form, at, high, width=1.0, depth=0.6, more=""):
        self.more("furnishings", f"id: fur-test, room: rm-kitchen, form: {form}, at: [{at[0]} m, {at[1]} m], width: {width} m, "
                                 f"depth: {depth} m, height: {high} m{more}")

    def stands(self, *args, **kw):
        self.put(*args, **kw)
        self.fine()

    def refused(self, *args, why="m high there", **kw):
        self.put(*args, **kw)
        self.one("fur-test", why)

    def test_a_piece_stands_where_the_ceiling_is_high_enough(self):
        self.refused("wardrobe", (2, 0.45), 2, why="fur-test reaches 2 m but rm-kitchen is 1.2 m high there")  # its back, less 5 cm
        self.stands("wardrobe", (2, 1.6), 2)
        self.stands("cabinet", (2, 0.45), 1.2)

    def test_a_piece_that_is_not_as_high_all_over_is_held_against_the_highest_there(self):
        self.stands("bed", (2, 1.1), 2.0, width=1.6, depth=2.0)  # its headboard is at the high end, or not
        self.stands("other", (2, 0.45), 1.7)  # a built-in cut to the slope
        self.refused("other", (2, 0.45), 1.9)

    def test_a_piece_beside_a_soffit_is_not_under_it(self):
        self.ceilings({**FLAT, "outline": STRIP, "height": "1.5 m"})
        self.stands("wardrobe", (2, 1.27), 2)  # 3 cm into it, by the tape
        self.refused("wardrobe", (2, 1.2), 2)
        self.stands("chair", (2, 1.2), 2)  # its back may be the part that is clear of it
        self.refused("chair", (2, 0.5), 2)
        self.stands("appliance", (2, 0.98), 2, depth=0.08)  # too narrow to tell
        self.no_height()
        self.stands("chair", (2, 1.2), 2)
        self.refused("wardrobe", (2, 1.2), 2)

    def test_a_thin_piece_is_held_against_the_highest_over_it(self):
        for depth in (0.04, 0.08, 0.1):
            self.refused("cabinet", (2, 0.5), 2, depth=depth)
            self.stands("cabinet", (2, 0.5), 1.54, depth=depth)
            self.stands("cabinet", (2, 1.5), 2, depth=depth)
        self.ceilings({**FLAT, "outline": STRIP, "height": "1.5 m"})
        self.refused("shelving", (2, 0.5), 2, depth=0.08)
        self.stands("shelving", (2, 0.98), 2, depth=0.08)  # partly beside the soffit

    def test_what_hangs_from_a_slope(self):
        self.stands("lamp", (2, 1), 0.2, 0.1, 0.12, ", base: 1.98 m")  # a downlight
        self.stands("appliance", (2, 1), 0.3, 0.8, 0.8, ", base: 1.9 m")
        self.refused("lamp", (2, 1), 0.5, 0.12, 0.12, ", base: 1.7 m")
        self.ceilings({"height": "0 m", "pitch": "30 deg"})
        self.refused("wardrobe", (2, 0.38), 2)  # it stands on the floor that the slope comes down to: it does not hang there

    def test_a_room_without_a_height_has_that_of_its_ceilings(self):
        self.no_height()
        self.refused("wardrobe", (2, 0.45), 2)
        for fields in ({"height": None}, {"status": "demolish"}):
            self.ceilings(fields)
            self.stands("wardrobe", (2, 0.45), 2)

    def test_a_piece_without_a_size_is_held_against_the_room(self):
        self.more("furnishings", "id: fur-test, room: rm-kitchen, form: wardrobe, at: [2 m, 0.4 m], height: 5 m")
        self.one("rm-kitchen is 4 m high")


class InAModel(CeilingCase):
    def model(self, *each):
        self.sound(*each)
        return Model(gltf.render(self.house, KINDS))

    def test_one_with_a_thickness_is_a_solid(self):
        for fields, volume in (({}, 12 * 0.2 * RISE), (GABLE, 12 * 0.2 * RISE), ({"holes": MIDDLE}, 10 * 0.2 * RISE),
                               ({**GABLE, "holes": MIDDLE}, 10 * 0.2 * RISE),  # the hole is on both sides of the ridge
                               ({**FLAT, "holes": MIDDLE, "outline": STRIP.replace("1 m]", "2.5 m]")}, 8 * 0.2)):
            with self.subTest(fields):
                self.assertAlmostEqual(self.model({**fields, "thickness": "0.2 m"}).volume("ceil-test"), volume, delta=1e-4)

    def test_one_without_is_seen_from_below_only(self):
        for fields, hits in ((GABLE, 1), ({**GABLE, "holes": MIDDLE}, 0)):
            m = self.model(fields)
            self.assertTrue(all(normal[1] < 0 for _, normal in m.triangles("ceil-test")))
            self.assertEqual(m.hits("ceil-test", (2.01, 0, 1.4), (0, 1, 0)), hits)
            self.assertEqual(m.nodes["ceil-test"]["extras"], {"kind": "ceilings", "form": "gable", "unmeasured": ["thickness"]})

    def test_where_it_hangs(self):
        m = self.model({"thickness": "0.2 m"})
        low, high = m.box("ceil-test")
        self.close([*low, *high], [0, 1, 0, 4, 4 + 0.2 * RISE, 3], delta=1.1e-3)
        self.assertEqual((m.parent["ceil-test"], m.nodes["ceil-test"]["translation"]), ("lv-1", list(gltf.NUDGE)))

    def test_what_is_missing_is_named_and_not_made_up(self):
        for fields, missing in (({"height": None}, ["height", "thickness"]), ({"pitch": None, "thickness": "1 cm"}, ["pitch"])):
            m = self.model(fields)
            self.assertNotIn("mesh", m.nodes["ceil-test"])
            self.assertEqual(m.nodes["ceil-test"]["extras"]["unmeasured"], missing)
        self.edit("structure.yml", OUTLINE, "")
        self.assertEqual(self.model({}).nodes["ceil-test"]["extras"]["unmeasured"], ["outline", "thickness"])

    def test_one_that_goes_with_its_room_has_no_mesh(self):
        self.mark("rm-kitchen", "demolish")
        m = self.model({}, {"id": "ceil-that-stays", "status": "existing"})
        self.assertEqual(m.nodes["ceil-test"]["extras"]["status"], "demolish")
        self.assertEqual(["mesh" in m.nodes[e] for e in ("ceil-test", "ceil-that-stays")], [False, True])  # nor does it cut the other

    def test_no_faces_lie_on_those_of_a_roof_a_wall_or_another_ceiling(self):
        self.more("roofs", f"id: roof-a, level: lv-1, form: shed, low_side: 1, {OUTLINE.strip()}, eaves: 1 m, pitch: 45 deg, thickness: 0.3 m")
        both = {**FLAT, "thickness": "0.1 m", "height": "2.3 m"}  # its top is level with the walls
        cross = {"id": "ceil-b", "outline": "[[0 m, 0 m], [1 m, 0 m], [1 m, 3 m], [0 m, 3 m]]"}
        for each in ([{}], [{"thickness": "0.3 m"}], [both], [{**both, "outline": STRIP}, {**both, **cross}],
                     [{**FLAT, "outline": STRIP}, {**FLAT, **cross}], [{**both, "id": f"ceil-{i}"} for i in range(3)]):
            with self.subTest(each):
                found = overlaid(self.model(*each), ("ceil-", "roof-", "wall-", "rm-"))
                self.assertEqual({pair for pair in found if any("ceil" in n for n in pair)}, set())


class InABuildingModel(CeilingCase):
    def built(self, *each):
        self.sound(*each)
        return Building(ifc.render(self.house, KINDS))

    def solids(self, b, product):
        """[(whether it is closed, its volume, its faces in world coordinates)] of flat faces."""
        out = []
        for item in b.shape(product):
            points, closed, faces, _ = b.all[item][1]
            at = [b.world(product[5], p) for p in b.all[points][1][0]]
            rings = [[at[n - 1] for n in b.all[f][1][0]] for f in faces]
            edges = [e for ring in rings for e in zip(ring, ring[1:] + ring[:1], strict=True)]
            self.assertEqual(closed == ".T.", sorted(edges) == sorted(e[::-1] for e in edges))
            out.append((closed, sum(ax * (by * cz - bz * cy) + ay * (bz * cx - bx * cz) + az * (bx * cy - by * cx) for (ax, ay, az), *rest in rings
                                    for (bx, by, bz), (cx, cy, cz) in zip(rest, rest[1:], strict=False)) / 6, rings))
        return out

    def sizes(self, b, number):
        [given] = [b.all[v[5]] for v in b.of("IfcRelDefinesByProperties").values() if number in v[4] and b.all[v[5]][0] == "IFCELEMENTQUANTITY"]
        return {b.all[q][1][0]: b.all[q][1][3] for q in given[1][5]}

    def test_a_ceiling_covers_its_space(self):
        b = self.built({**GABLE, "thickness": "0.2 m", "holes": MIDDLE, "name": "Slope", "status": "new"})
        number, ceiling = b.one("IfcCovering", "ceil-test")
        space = b.one("IfcSpace", "rm-kitchen", 2)[0]
        self.assertEqual((ceiling[2], ceiling[8]), ("Slope", ".CEILING."))
        self.assertEqual(b.related("IfcRelCoversSpaces", 4, 5)[space], [number])
        self.assertIn(number, b.related("IfcRelContainedInSpatialStructure")[space])
        solids = self.solids(b, ceiling)
        self.assertEqual({closed for closed, *_ in solids}, {".T."})
        self.assertAlmostEqual(sum(volume for _, volume, _ in solids), 10 * 0.2 * RISE, places=4)
        self.close(self.sizes(b, number).values(), [0.2, 10 * RISE])
        [status] = [v for v in b.of("IfcPropertySet").values() if v[2] == "Pset_CoveringCommon"]
        self.assertIn("IFCLABEL('NEW')", b.text)
        self.assertEqual(len(status[4]), 1)

    def test_without_a_thickness_it_is_one_sheet_that_faces_the_room(self):
        [(closed, _, faces)] = self.solids(b := self.built(GABLE), b.one("IfcCovering", "ceil-test")[1])
        self.assertEqual((closed, len(faces)), (".F.", 2))
        for a, p, q, *_ in faces:
            self.assertLess((p[0] - a[0]) * (q[1] - a[1]) - (p[1] - a[1]) * (q[0] - a[0]), 0)
        self.assertIsNone(self.built({"height": None}).one("IfcCovering", "ceil-test")[1][6])

    def test_a_hole_with_a_corner_on_the_ridge_of_a_turned_room_leaves_no_face_without_area(self):
        def ring(*xy):
            return "[" + ", ".join(f"[{x} m, {y} m]" for x, y in xy) + "]"

        self.edit("structure.yml", OUTLINE, "")
        room = ring((3.443815, -13.064494), (-2.428769, -14.294438), (-1.608806, -18.209494), (4.263778, -16.979549))
        hole = ring((2.028352, -15.404339), (1.497119, -15.515600), (1.299632, -14.572663), (1.830865, -14.461402))
        b = self.built({**GABLE, "pitch": "30 deg", "thickness": "0.1 m", "outline": room, "holes": f"[{hole}]"})
        for _, _, faces in self.solids(b, b.one("IfcCovering", "ceil-test")[1]):
            for (ax, ay, az), *rest in faces:
                spans = [(x - ax, y - ay, z - az) for x, y, z in rest]
                normal = [sum(p[k - 2] * q[k - 1] - p[k - 1] * q[k - 2] for p, q in zip(spans, spans[1:], strict=False)) for k in range(3)]
                self.assertGreater(math.hypot(*normal), 1e-9)

    def test_a_space_goes_up_to_its_ceilings(self):
        flat, soffit = {**FLAT, "id": "ceil-b", "height": "2 m"}, {**FLAT, "outline": STRIP}
        for each, volume, height, solids in (([{}], 30, None, 1), ([GABLE], 33, None, 1), ([{"height": "0 m"}], 18, None, 1), ([FLAT], 28.8, 2.4, 1),
                                             ([{}, flat], 22, None, 1), ([soffit], 2.4 * 4 + 4 * 8, None, 2),
                                             ([{"height": None, "high": "2.8 m"}], 15.68, None, 1)):
            with self.subTest(each):
                b = self.built(*each)
                number, space = b.one("IfcSpace", "rm-kitchen", 2)
                self.assertAlmostEqual(b.volume(space), volume, places=4)
                self.assertEqual(len(b.solids(space)), solids)
                sizes = self.sizes(b, number)
                self.assertAlmostEqual(sizes["NetVolume"], volume)
                self.assertEqual((sizes.get("Height"), sizes["NetFloorArea"]), (height, 12))

    def test_under_a_ceiling_that_is_not_measured_a_space_is_its_outline(self):
        soffit = {**FLAT, "id": "ceil-b", "outline": STRIP}
        for each in ([{"pitch": None}], [{"height": None}], [{"pitch": None}, soffit], [{}, {**soffit, "height": None}]):
            with self.subTest(each):
                b = self.built(*each)
                number, space = b.one("IfcSpace", "rm-kitchen", 2)
                self.assertEqual((b.shape(space), len(b.shape(space, "FootPrint"))), ([], 1))
                self.assertEqual(self.sizes(b, number), {"NetFloorArea": 12})
        self.edit("structure.yml", OUTLINE, "    area: 12 m2\n")
        b = self.built(soffit)  # how much of the room lies under it nobody knows
        self.assertEqual(self.sizes(b, b.one("IfcSpace", "rm-kitchen", 2)[0]), {"NetFloorArea": 12})

    def test_without_a_height_beside_its_ceilings_a_space_is_its_outline(self):
        self.no_height()
        b = self.built({**FLAT, "outline": STRIP})
        self.assertEqual(b.shape(b.one("IfcSpace", "rm-kitchen", 2)[1]), [])


if __name__ == "__main__":
    unittest.main()
