"""Roofs: which outlines, heights and overhangs fit a form, what is derived from them, and the solid."""

import math
import unittest
from collections import Counter

from support import KINDS, SEALED, HouseCase
from test_gltf import Model
from test_ifc import Building

from tools.house import export, geometry, gltf, ifc, quantities, query, roofs, states

RECT = "[[0 m, 0 m], [8 m, 0 m], [8 m, 6 m], [0 m, 6 m]]"  # side 1 is 8 m long: a gable over it has a run of 3 m
ELL = "[[0 m, 0 m], [8 m, 0 m], [8 m, 3 m], [4 m, 3 m], [4 m, 6 m], [0 m, 6 m]]"
SIX = "[[2 m, 0 m], [6 m, 0 m], [8 m, 3 m], [6 m, 6 m], [2 m, 6 m], [0 m, 3 m]]"
GABLE = {"form": "gable", "low_side": 1, "outline": RECT, "eaves": "2.4 m", "pitch": "45 deg"}


def roof(**fields):
    """A gable of 45 degrees over 8 m x 6 m; a field given as None is left out."""
    item = {k: v for k, v in {**GABLE, **fields}.items() if v is not None}
    return {**item, "outline": [p.split(", ") for p in item["outline"][2:-2].split("], [")]} if "outline" in item else item


class RoofCase(HouseCase):
    """The example house with one more roof, in the copy only."""

    def roof(self, **fields):
        given = {k: v for k, v in {**GABLE, **fields}.items() if v is not None}
        self.path = self.house / "spec" / "roof.yml"
        self.path.write_text("schema_version: 1\nroofs:\n  - id: roof-test\n    level: lv-1\n"
                             + "".join(f"    {k}: {v}\n" for k, v in given.items()))

    def fine(self, **fields):
        self.roof(**fields)
        self.assertEqual(self.problems(), [], fields)

    def one(self, field, why, **fields):
        self.roof(**fields)
        found = self.problems()
        self.assertEqual(len(found), 1, (fields, found))
        self.assertIn(f"roof-test.{field} ", found[0])
        self.assertIn(why, found[0])


class Layout(unittest.TestCase):
    def test_the_planes_of_each_form_share_out_the_outline(self):
        for fields, areas in (({}, [24, 24]), ({"low_side": 2}, [24, 24]), ({"form": "shed"}, [48]), ({"form": "shed", "outline": ELL}, [36]),
                              ({"form": "hip"}, [15, 9, 15, 9]), ({"form": "flat", "outline": ELL}, [36])):
            for turned in (False, True):  # the same roof listed the other way round
                item = roof(**fields)
                if turned:
                    item["outline"] = item["outline"][1::-1] + item["outline"][:1:-1]
                planes = roofs.layout(item)[0]
                self.assertEqual(sorted(round(float(geometry.area(ring)), 9) for ring, _ in planes), sorted(areas), fields)
                for ring, side in planes:
                    self.assertGreater(sum(p[0] * q[1] - q[0] * p[1] for p, q in zip(ring, ring[1:] + ring[:1], strict=True)), 0)
                    self.assertTrue(side is None or all(roofs._depth(p, side) >= -1e-9 for p in ring))

    def test_no_plane_is_lost_far_from_the_origin(self):
        outline = "[[517.952581 m, -275.964509 m], [475.617727 m, -317.478695 m], [482.732529 m, -324.532315 m]]"
        item = roof(form="hip", low_side=None, outline=outline, pitch="80 deg")
        self.assertAlmostEqual(sum(map(geometry.convex_area, (ring for ring, _ in roofs.underside(item)))),
                               float(geometry.area(geometry.points(item["outline"], 3, "polygon"))), places=4)

    def test_a_shed_rises_from_the_side_it_names(self):
        for side, high in ((1, (8, 6)), (2, (0, 0)), (3, (0, 0)), (4, (8, 6))):
            (_, low), = roofs.layout(roof(form="shed", low_side=side))[0]
            self.assertAlmostEqual(roofs._depth(high, low), 6 if side % 2 else 8)

    def test_the_overhang_widens_every_side_and_keeps_the_ridge(self):
        inner, outer = roofs.layout(roof(form="hip", overhang="0.5 m"))
        self.assertAlmostEqual(sum(float(geometry.area(ring)) for ring, _ in outer), 9 * 7)
        self.assertAlmostEqual(max(roofs._depth(p, s) for ring, s in outer for p in ring), 3)
        self.assertAlmostEqual(min(roofs._depth(p, s) for ring, s in outer for p in ring), -0.5)
        self.assertAlmostEqual(sum(float(geometry.area(ring)) for ring, _ in inner), 48)
        ring = roofs.layout(roof(form="flat", outline=ELL, overhang="0.5 m"))[1][0][0]
        self.assertAlmostEqual(float(geometry.area(ring)), 9 * 4 + 5 * 3)  # the inner corner moves out with its sides
        ring = roofs.layout(roof(form="shed", outline=RECT.replace("[8 m, 0 m]", "[4 m, 0 m], [8 m, 0 m]"), overhang="0.5 m"))[1][0][0]
        self.assertEqual((float(geometry.area(ring)), len(ring)), (9 * 7, 5))  # two sides in one line move together


class Derived(unittest.TestCase):
    def close(self, item, **wanted):
        found = roofs.derived(item)
        self.assertEqual(set(found), set(wanted))
        for key, value in wanted.items():
            self.assertAlmostEqual(found[key], value, places=6, msg=key)

    def test_pitch_ridge_and_area(self):
        root = math.sqrt(2)
        self.close(roof(), pitch=45, ridge=5.4, area=48 * root)
        self.close(roof(low_side=2), pitch=45, ridge=6.4, area=48 * root)
        self.close(roof(form="hip", low_side=None), pitch=45, ridge=5.4, area=48 * root)
        self.close(roof(form="shed"), pitch=45, ridge=8.4, area=48 * root)
        self.close(roof(form="flat", low_side=None, pitch=None), pitch=0, ridge=2.4, area=48)
        self.close(roof(overhang="0.5 m"), pitch=45, ridge=5.4, area=63 * root)  # the overhang adds area, not height
        self.close(roof(form="hip", low_side=None, outline=SIX), pitch=45, ridge=2.4 + 3, area=36 * root)
        open_ = roof(holes=[[["1 m", "1 m"], ["3 m", "1 m"], ["3 m", "2 m"]]])
        self.close(open_, pitch=45, ridge=5.4, area=47 * root)
        self.assertEqual(roofs.underside(open_), roofs.underside(roof()))  # for a wall under it the hole is not there

    def test_a_stated_ridge_gives_the_pitch_and_outranks_a_stated_one(self):
        self.close(roof(pitch=None, ridge="5.4 m"), pitch=45, ridge=5.4, area=48 * math.sqrt(2))
        self.close(roof(pitch="44.5 deg", ridge="5.4 m"), pitch=45, ridge=5.4, area=48 * math.sqrt(2))

    def test_nothing_is_made_of_what_nobody_measured(self):
        self.close(roof(outline=None))
        self.close(roof(pitch=None))
        self.close(roof(pitch=None, eaves=None, ridge="5 m"))
        self.close(roof(eaves=None), pitch=45, area=48 * math.sqrt(2))

    def test_a_ridge_and_a_pitch_give_the_eaves(self):
        item = roof(eaves=None, ridge="5.4 m", thickness="0.3 m")
        self.close(item, pitch=45, ridge=5.4, area=48 * math.sqrt(2))
        self.assertEqual(roofs.unmeasured(item), [])
        self.assertAlmostEqual(roofs.eaves(item), 2.4)


class Checks(RoofCase):
    def test_every_form_passes_whole_or_with_things_left_out(self):
        for fields in ({}, {"low_side": 4}, {"form": "hip", "low_side": None}, {"form": "hip", "low_side": None, "outline": SIX},
                       {"form": "shed", "outline": ELL}, {"form": "flat", "low_side": None, "pitch": None, "outline": ELL},
                       {"outline": None}, {"eaves": None}, {"pitch": None}, {"overhang": "0.5 m", "thickness": "0.3 m"},
                       {"outline": "[[0 m, 0 m], [8 m, 0.03 m], [8.02 m, 6 m], [0 m, 5.98 m]]"},  # no house is quite square
                       {"eaves": "-0.4 m", "pitch": "60 deg"},  # the roof of an A-frame, down past a raised floor
                       {"form": "hip", "low_side": None, "outline": "[[0 m, 0 m], [6 m, 0 m], [6 m, 6 m], [0 m, 6 m]]"}):
            self.fine(**fields)

    def test_roofs_may_run_into_each_other(self):
        self.fine()
        self.path.write_text(self.path.read_text() + "  - id: roof-wing\n    level: lv-1\n    form: gable\n    low_side: 2\n"
                             "    outline: [[2 m, 3 m], [6 m, 3 m], [6 m, 9 m], [2 m, 9 m]]\n    eaves: 2.4 m\n    pitch: 45 deg\n")
        self.assertEqual(self.problems(), [])

    def test_the_outline_fits_the_form(self):
        self.one("outline", "four corners: write one roof per wing", outline=ELL)
        self.one("outline", "four corners", outline="[[0 m, 0 m], [8 m, 0 m], [3 m, 2 m], [0 m, 6 m]]")
        self.one("outline", "turns the same way at every corner", form="hip", low_side=None, outline=ELL)
        for fields in ({"form": "hip", "low_side": None}, {}):
            self.one("outline", "has a point on a straight side: leave it out", outline="[[0 m, 0 m], [4 m, 0 m], [8 m, 0 m], [8 m, 6 m]]", **fields)
        self.one("outline", "shorter than 1 mm", form="shed", outline="[[0 m, 0 m], [8 m, 0 m], [8 m, 6 m], [8 m, 6.00000000000000001 m]]")
        self.one("outline", "less than 1 mm wide", form="shed", outline="[[0 m, 0 m], [8 m, 0 m], [4 m, 0.00000000000000000001 m]]")

    def test_which_side_is_low_is_said_for_a_gable_and_a_shed_only(self):
        for form in ("gable", "shed"):
            self.one("low_side", f"is missing: a {form} roof", form=form, low_side=None)
            self.one("low_side", "is more than the 4 sides of the outline", form=form, low_side=5)  # not repeated: it may be a phone number
        self.one("low_side", "does not go with a hip roof", form="hip")
        self.one("low_side", "does not go with a flat roof", form="flat", pitch=None)

    def test_a_flat_roof_has_no_pitch(self):
        self.one("pitch", "is a shed roof", form="flat", low_side=None)
        self.one("ridge", "is a shed roof", form="flat", low_side=None, pitch=None, ridge="3 m")

    def test_the_ridge_is_above_the_eaves(self):
        for outline in (RECT, None):
            self.one("ridge", "is not above `eaves`", ridge="2.4 m", outline=outline)
            self.one("ridge", "is not above `eaves`", ridge="2.4000000000001 m", pitch="1 deg", outline=outline)
        self.one("ridge", "is not above `eaves`", ridge="2.4 m", **{"x-supplier": "null"})  # an empty note stops no check

    def test_a_roof_is_not_wholly_below_its_own_floor(self):
        self.one("eaves", "below the floor of its own level", eaves="-4.1 m")
        self.fine(eaves="-2.9 m")
        flat = {"form": "flat", "low_side": None, "pitch": None}
        self.one("eaves", "below the floor", eaves="-0.31 m", thickness="0.3 m", **flat)
        self.fine(eaves="0 m", **flat)  # a level at the top of the walls, with the roof lying on it
        self.fine(eaves="-0.3 m", thickness="0.3 m", **flat)  # the terrace is the floor of its level
        self.fine(eaves="-0.3 m", **flat)  # ... also when nobody measured how thick it is
        self.one("ridge", "below the floor", outline=None, eaves=None, ridge="-1.1 m")

    def test_the_overhang_fits_the_outline(self):
        self.one("overhang", "is wider than the roof's outline", overhang="6.1 m")
        self.fine(overhang="5.9 m")
        notched = "[[0 m, 0 m], [8 m, 0 m], [8 m, 6 m], [5 m, 6 m], [5 m, 5 m], [4.5 m, 5 m], [4.5 m, 6 m], [0 m, 6 m]]"
        self.fine(form="shed", outline=notched, overhang="0.2 m")
        self.one("overhang", "closes a notch", form="shed", outline=notched, overhang="0.3 m")

    def test_the_overhang_of_a_round_bay_does_not_cut_back_into_the_roof(self):
        bay = "[[0 m, 0 m], [3 m, 0 m], [3.03 m, -0.26 m], [3.13 m, -0.5 m], [3.29 m, -0.71 m], [3.5 m, -0.87 m], [3.74 m, -0.97 m], " \
              "[4 m, -1 m], [8 m, -1 m], [8 m, 6 m], [0 m, 6 m]]"
        flat = roof(form="flat", low_side=None, pitch=None, outline=bay, overhang="0.6 m")
        [(ring, _)] = roofs.layout(flat)[1]
        edge = [y for x, y in ring if 0 < x < 3.4]
        self.assertTrue(edge)
        self.assertEqual(max(edge), -0.6)  # the straight edge goes on until it meets the bay's
        self.fine(form="flat", low_side=None, pitch=None, outline=bay, overhang="0.6 m")

    def test_a_stated_ridge_and_pitch_agree_within_what_a_tape_and_a_level_can_tell(self):
        self.fine(ridge="5.4 m")
        narrow = "[[0 m, 0 m], [8 m, 0 m], [8 m, 1 m], [0 m, 1 m]]"  # 0.5 m from eaves to ridge, so 4 cm are 2 degrees
        self.fine(ridge="2.94 m", outline=narrow)
        self.one("pitch", "is 48.2 deg", ridge="2.96 m", outline=narrow)
        self.fine(ridge="5.4 m", pitch="44.1 deg")  # 9 cm, but within a degree
        self.one("pitch", "from `eaves` to `ridge` over this outline is 45.0 deg", ridge="5.4 m", pitch="43.5 deg")
        self.fine(ridge="5.4 m", eaves=None, pitch="10 deg")  # nothing to hold it against

    def test_a_malformed_field_is_reported_once(self):
        for fields in ({"pitch": "95 deg"}, {"pitch": "0 deg"}, {"pitch": "6 in"}, {"eaves": "high"}, {"overhang": "-1 m"}, {"form": "dome"},
                       {"low_side": "0"}, {"low_side": "north"}, {"outline": "[[0 m, 0 m], [8 m, 0 m]]"}, {"thickness": "0 m"},
                       {"eaves": f"1{'0' * 400} m"}, {"overhang": f"1{'0' * 400} m"},
                       {"outline": "[[0 m, 0 m], [8 m, 6 m], [8 m, 0 m], [0 m, 6 m]]"}, {"outline": "[[0 m, 0 m], [4 m, 0 m], [8 m, 0 m]]"},
                       {"form": None}):
            self.roof(**fields)
            found = self.problems()
            self.assertEqual(len(found), 1, (fields, found))


    def test_a_hole_lies_inside_the_outline_not_only_in_the_overhang(self):
        self.fine(holes="[[[1 m, 1 m], [2 m, 1 m], [2 m, 2 m]]]")
        self.roof(overhang="1 m", holes="[[[-0.5 m, 1 m], [-0.2 m, 1 m], [-0.2 m, 2 m]]]")
        self.assertIn("roof-test.holes[0] is not inside the outline", self.has("roof-test"))
        self.roof(outline=None, holes="[[[1 m, 1 m], [2 m, 1 m], [2 m, 2 m]]]")
        self.assertIn("roof-test.holes: a roof with holes needs an `outline`", self.has("roof-test"))


class Shown(RoofCase):
    def derived(self):
        return export.build(self.house, KINDS)["derived"].get("roof-test")

    def test_the_export_carries_the_derived_values_with_their_units(self):
        self.fine()
        self.assertEqual(self.derived(), {"pitch": {"si": 45.0, "unit": "deg"}, "ridge": {"si": 5.4, "unit": "m"},
                                          "area": {"si": round(48 * math.sqrt(2), 9), "unit": "m2"}})
        self.fine(eaves=None)
        self.assertEqual(set(self.derived()), {"pitch", "area"})
        self.fine(outline=None)
        self.assertIsNone(self.derived())  # nothing follows

    def test_show_says_what_a_roofer_asks(self):
        self.fine(overhang="0.5 m")
        self.assertEqual(query.show(self.house, KINDS, "roof-test").splitlines()[-1],
                         "pitch 45.0 deg (12.0 in 12), underside up to 5.40 m above the floor, 89.1 m2 along the slope")
        self.fine(eaves=None)
        self.assertEqual(query.show(self.house, KINDS, "roof-test").splitlines()[-1], "pitch 45.0 deg (12.0 in 12), 67.9 m2 along the slope")
        broken = "the figures cannot be worked out: run `make check`"
        for fields, said in (({"outline": None}, "referenced by: nothing"), ({"outline": ELL}, broken), ({"form": None}, broken),
                             ({"pitch": "steep"}, "roof-test.pitch cannot be read: run `make check`"),
                             ({"low_side": -9}, "roof-test.low_side cannot be read: run `make check`")):
            self.roof(**fields)
            self.assertEqual(query.show(self.house, KINDS, "roof-test").splitlines()[-1], said, fields)

    def test_the_table_of_roofs(self):
        self.fine(overhang="0.5 m", thickness="300 mm", name="=Main", status="new")
        header, *rows = quantities.render(self.house, KINDS, "roofs").splitlines()
        self.assertEqual(header, "id,name,level,form,status,pitch_deg,eaves_m,ridge_m,overhang_m,thickness_m,area_m2")
        self.assertIn("roof-test,'=Main,lv-1,gable,new,45.000,2.400,5.400,0.500,0.300,89.095", rows)
        self.fine(pitch=None)
        self.assertIn("roof-test,,lv-1,gable,,,2.400,,,,", quantities.render(self.house, KINDS, "roofs").splitlines())
        self.fine(eaves=None, ridge="5.4 m")  # worked out, as the solid has it
        self.assertIn("roof-test,,lv-1,gable,,45.000,2.400,5.400,,,67.882", quantities.render(self.house, KINDS, "roofs").splitlines())

    def test_a_state_may_assert_the_height_and_the_pitch(self):
        self.fine()
        folder = self.house / "states" / "roof-check"
        (folder / "changes").mkdir(parents=True)
        (folder / "changes" / "cs-roof.yml").write_text(
            "schema_version: 1\nintent: A lower roof\nrationale: The view\n"
            "operations:\n  - {op: set, id: roof-test, expect: {pitch: 45 deg}, to: {pitch: 30 deg}}\n")
        for limit, problems in (("4.2 m", 0), ("4.1 m", 1)):  # 2.4 m and 3 m x tan 30
            (folder / "state.yml").write_text("schema_version: 1\nname: Lower roof\nbase: as-built\nchanges: [cs-roof]\nchecks:\n"
                                              f"  - {{id: roof-test, derived: ridge, is: le, value: {limit}}}\n"
                                              "  - {id: roof-test, derived: pitch, is: eq, value: 30 deg}\n")
            found = states.validate_states(self.house, KINDS, SEALED)
            self.assertEqual(len(found), problems, found)


class Solid(RoofCase):
    def model(self, **fields):
        self.fine(**fields)
        return Model(gltf.render(self.house, KINDS))

    def test_the_solid_is_closed_and_as_thick_as_said(self):
        for fields, plan in (({}, 48), ({"low_side": 2}, 48), ({"overhang": "0.5 m"}, 63), ({"form": "hip", "low_side": None}, 48),
                             ({"form": "hip", "low_side": None, "outline": SIX, "overhang": "0.4 m"}, None),
                             ({"form": "hip", "low_side": None, "outline": "[[0 m, 0 m], [6 m, 0 m], [6 m, 6 m], [0 m, 6 m]]"}, 36),
                             ({"form": "shed", "outline": ELL}, 36), ({"form": "shed", "outline": ELL, "low_side": 3, "overhang": "0.5 m"}, 51),
                             ({"outline": "[[1 m, 1 m], [7 m, 3 m], [6 m, 6 m], [0 m, 4 m]]"}, 20),
                             ({"outline": "[[0 m, 0 m], [8 m, 0.03 m], [8.02 m, 6 m], [0 m, 5.98 m]]"}, None)):
            m = self.model(thickness="0.3 m", **fields)
            if plan:
                self.assertAlmostEqual(m.volume("roof-test"), plan * 0.3 * math.sqrt(2), delta=1e-3, msg=fields)
            edges = Counter()
            for corners, normal in m.triangles("roof-test"):
                a, b, c = (tuple(round(v, 4) for v in p) for p in corners)
                edges.update(((a, b), (b, c), (c, a)))
                self.assertAlmostEqual(math.hypot(*normal), 1, places=5)
            self.assertEqual({e: n for e, n in edges.items() if edges[e[::-1]] != n}, {}, fields)

    def test_a_hole_is_cut_plumb_through_every_plane_it_meets(self):
        sky, ridge = "[[1 m, 0.5 m], [1.8 m, 0.5 m], [1.8 m, 1.7 m], [1 m, 1.7 m]]", "[[3.4 m, 2.5 m], [4.2 m, 2.5 m], [3.9 m, 3.4 m]]"
        for fields, plan, holes in (({}, 48, 1.32), ({"overhang": "0.5 m"}, 63, 1.32), ({"form": "hip", "low_side": None}, 48, 1.32),
                                    ({"form": "shed"}, 48, 1.32), ({"form": "shed", "outline": ELL}, 36, 0.96)):
            m = self.model(thickness="0.3 m", holes=f"[{sky}]" if fields.get("outline") else f"[{sky}, {ridge}]", **fields)
            self.assertAlmostEqual(m.volume("roof-test"), (plan - holes) * 0.3 * math.sqrt(2), delta=1e-3, msg=fields)
            self.assertEqual(m.hits("roof-test", (1.41, 0, 1.1), (0, 1, 0)), 0)  # straight up through the skylight
            self.assertGreater(m.hits("roof-test", (2.01, 0, 1.13), (0, 1, 0)), 0)

    def test_a_hole_beside_a_seam_leaves_the_roof_whole(self):
        outline = "[[0 m, 0 m], [12.417213 m, 0 m], [6.208607 m, 1.51396 m], [6.208607 m, 3.02792 m], [0 m, 3.02792 m]]"
        m = self.model(form="flat", low_side=None, pitch=None, outline=outline, holes="[[[1.8 m, 0.9 m], [1.8 m, 1.2 m], [1.5 m, 1.2 m]]]",
                       thickness="0.3 m")
        self.assertAlmostEqual(m.volume("roof-test"), (6.208607 * 3.02792 + 6.208606 * 1.51396 / 2 - 0.045) * 0.3, delta=1e-3)

    def test_a_turret_whose_planes_meet_within_a_micrometre_is_closed_too(self):
        corners = ((22.04030, 31.66626), (19.77669, 33.92986), (16.57546, 33.92986), (14.31186, 31.66626), (14.31186, 28.46503),
                   (16.57546, 26.20142), (19.77669, 26.20142), (22.04030, 28.46503))
        outline = "[" + ", ".join(f"[{x} ft, {y} ft]" for x, y in corners) + "]"
        m = self.model(form="hip", low_side=None, outline=outline, pitch="60 deg", thickness="0.3 m")
        plan = float(geometry.area([(x * 0.3048, y * 0.3048) for x, y in corners]))
        self.assertAlmostEqual(m.volume("roof-test"), plan * 0.6, delta=1e-3)

    def test_where_a_gable_stands(self):
        m = self.model(thickness="0.3 m", overhang="0.5 m")
        up = 0.3 * math.sqrt(2)
        self.close([*m.box("roof-test")[0], *m.box("roof-test")[1]], [-0.5, 1.9, -0.5, 8.5, 5.4 + up, 6.5])
        ridge = {round(p[2], 4) for corners, _ in m.triangles("roof-test") for p in corners if p[1] > 5.4 + up - 1e-4}
        self.assertEqual(ridge, {3.0})  # along the middle, parallel to side 1
        self.assertEqual((m.parent["roof-test"], m.nodes["roof-test"]["extras"]), ("lv-1", {"form": "gable", "kind": "roofs"}))

    def test_a_shed_is_low_at_its_low_side(self):
        for side, at in ((1, 0), (2, 8), (3, 6), (4, 0)):
            m = self.model(form="shed", low_side=side, thickness="0.3 m")
            low = {round(p[0 if side in (2, 4) else 2], 4) for corners, _ in m.triangles("roof-test") for p in corners if p[1] < 2.4001}
            self.assertEqual(low, {at}, side)

    def test_a_roof_has_its_own_material_and_a_house_without_one_has_none(self):
        m = self.model()
        prim, = m.doc["meshes"][m.nodes["roof-test"]["mesh"]]["primitives"]
        self.assertEqual(m.doc["materials"][prim["material"]]["name"], "roof")
        for path in (self.path, self.house / "spec" / "roofs.yml"):
            path.unlink(missing_ok=True)
        self.assertEqual([x["name"] for x in Model(gltf.render(self.house, KINDS)).doc["materials"]], ["wall", "floor", "furniture", "slab", "support"])

    def test_what_is_missing_is_named_and_not_made_up(self):
        m = self.model()
        self.assertEqual(m.nodes["roof-test"]["extras"]["unmeasured"], ["thickness"])
        self.assertTrue(all(normal[1] > 0 for _, normal in m.triangles("roof-test")))  # one face, seen from above
        for fields, missing in (({"outline": None}, ["outline", "thickness"]), ({"eaves": None, "thickness": "0.3 m"}, ["eaves"]),
                                ({"pitch": None, "thickness": "0.3 m"}, ["pitch"])):
            m = self.model(**fields)
            self.assertNotIn("mesh", m.nodes["roof-test"])
            self.assertEqual(m.nodes["roof-test"]["extras"]["unmeasured"], missing)

    def test_a_roof_to_be_demolished_has_no_mesh(self):
        m = self.model(status="demolish", thickness="0.3 m")
        self.assertNotIn("mesh", m.nodes["roof-test"])
        self.assertEqual(m.nodes["roof-test"]["extras"]["status"], "demolish")


class InABuildingModel(RoofCase):
    def roofs(self, **fields):
        self.fine(**fields)
        b = Building(ifc.render(self.house, KINDS))
        return b, b.one("IfcRoof", "roof-test")[1]

    def test_the_faces_are_those_of_the_3d_model(self):
        for fields, kind in (({"overhang": "0.5 m"}, "GABLE"), ({"form": "hip", "low_side": None, "outline": SIX}, "HIP"),
                             ({"form": "shed", "outline": ELL}, "SHED"), ({"form": "flat", "low_side": None, "pitch": None}, "FLAT")):
            b, roof = self.roofs(thickness="0.3 m", **fields)
            self.assertEqual(roof[8], f".{kind}_ROOF.")
            at = []
            for solid in b.shape(roof):  # one or more to a plane
                points, closed, faces, _ = b.all[solid][1]
                here = [b.world(roof[5], p) for p in b.all[points][1][0]]
                faces = [[here[n - 1] for n in b.all[f][1][0]] for f in faces]
                edges = Counter(e for face in faces for e in geometry.sides(face))
                self.assertEqual((closed, set(edges.values())), (".T.", {1}))
                self.assertEqual(set(edges), {e[::-1] for e in edges})
                at += here
            low, high = Model(gltf.render(self.house, KINDS)).box("roof-test")
            for i, (sign, a, z) in enumerate(((1, low[0], high[0]), (-1, high[2], low[2]), (1, low[1], high[1]))):  # y up the page
                self.assertAlmostEqual(min(p[i] for p in at), sign * a, delta=1e-5)
                self.assertAlmostEqual(max(p[i] for p in at), sign * z, delta=1e-5)

    def test_without_a_thickness_it_is_open_and_without_a_height_it_has_no_shape(self):
        b, roof = self.roofs(status="new")
        [face] = b.shape(roof)
        self.assertEqual((b.all[face][1][1], len(b.all[face][1][2])), (".F.", 2))
        self.assertIn("IFCROOF", {b.all[e][0] for v in b.of("IfcRelDefinesByProperties").values() for e in v[4]})
        self.assertIn("Pset_RoofCommon", b.text)
        self.assertRegex(b.text, r"IFCQUANTITYAREA\('NetArea',\$,\$,67\.88")
        self.assertIsNone(self.roofs(eaves=None)[1][6])


if __name__ == "__main__":
    unittest.main()
