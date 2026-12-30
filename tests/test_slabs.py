"""Slabs: which outlines, holes and layers fit, what is derived from them, and their solids beside walls, stairs and each other."""

import math
import random
import unittest
from fractions import Fraction

from support import KINDS, HouseCase
from test_gltf import Model, overlaid
from test_ifc import Building

from tools.house import export, geometry, gltf, ifc, quantities, query, slabs, walls

RECT = "[[20 m, 0 m], [28 m, 0 m], [28 m, 6 m], [20 m, 6 m]]"  # beside the example house
OUTER = "[[19.9 m, -0.1 m], [28.1 m, -0.1 m], [28.1 m, 6.1 m], [19.9 m, 6.1 m]]"  # over walls of 0.2 m along it
WELL = "[[21 m, 1 m], [25 m, 1 m], [25 m, 2 m], [21 m, 2 m]]"
ROOF = f"id: roof-t, level: lv-1, form: shed, low_side: 4, eaves: 2.7 m, ridge: 6.7 m, overhang: 0.2 m, outline: {RECT}"  # up along x
STAIR = "id: st-test, level: lv-1, to: lv-2, width: 0.9 m, risers: 15, path: "
BOARDS = "[{material: drywall, thickness: 12.5 mm}, {material: drywall, thickness: 10 mm}]"


class SlabCase(HouseCase):
    """The example house with `slab-test` beside it, 8 m x 6 m and 0.25 m thick, and a level `lv-2` 2.7 m up, in place of its own slab."""

    def setUp(self):
        super().setUp()
        (self.house / "spec" / "slabs.yml").unlink()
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
        self.assertEqual(query.show(self.house, KINDS, "slab-test").splitlines()[-2:],
                         ["slab-test.thickness cannot be read: run `make check`", "48.0 m2"])

    def test_show_names_a_stair_that_comes_up_where_there_is_no_hole(self):
        self.edit("structure.yml", "elevation: 0 m", "elevation: -2.7 m")
        up, lacks = "[[21 m, 1.5 m], [25 m, 1.5 m]]", "no hole over st-test, which has a tread less than 1 m under the slab"
        half = "[[23.5 m, 0 m], [28 m, 0 m], [28 m, 6 m], [23.5 m, 6 m]]"
        for named, path, status, fields in ((True, up, "existing", {}), (True, up, "existing", {"thickness": "0.1 m", "outline": half}),
                                            (True, up, "existing", {"top": "-4.5 m"}),  # low over the foot of the stair
                                            (False, up, "demolish", {}), (False, up, "new", {"status": "demolish"}),
                                            (False, up, "existing", {"holes": f"[{WELL}]"}),
                                            (False, "[[16 m, 1.5 m], [20.03 m, 1.5 m]]", "existing", {}),  # it ends at the edge, give or take
                                            (False, up, "existing", {"level": "lv-1", "top": "0.5 m", "thickness": "0.6 m"}),  # it stands on this one
                                            (False, up, "existing", {"level": "lv-1", "top": "1 m", "outline": half})):  # and is over this one
            self.more("stairs", f"{STAIR}{path}, status: {status}")
            self.built(**{"level": "lv-2", **fields})
            self.assertEqual(self.last() == lacks, named, (path, status, fields))

    def test_a_stair_that_cannot_be_read_is_named_and_the_figures_stay(self):
        path = "[[21 m, 1.5 m], [25 m, 1.5 m]]"
        for stair, said in (((path, "flights: x"), "st-test.flights cannot be read: run `make check`"),
                            ((path, "flights: [3]"), "the figures cannot be worked out: run `make check`")):
            self.more("stairs", STAIR + ", ".join(stair))
            self.slab(level="lv-2")
            self.assertEqual({*query.show(self.house, KINDS, "slab-test").splitlines()[-2:]}, {said, "48.0 m2, 12.00 m3"})

    def test_a_slab_keeps_to_its_own_building(self):
        self.more("buildings", "id: bld-shed, name: Shed")
        self.more("levels", "id: lv-shed, building: bld-shed, elevation: 0 m")
        self.more("stairs", f"{STAIR}[[21 m, 1.5 m], [25 m, 1.5 m]]".replace("level: lv-1", "level: lv-shed"))
        self.more("walls", "id: wall-shed, level: lv-shed, thickness: 0.2 m, height: 2.7 m, path: [[20 m, 0 m], [28 m, 0 m]]")
        self.built(level="lv-2")
        self.assertNotIn("no hole over", self.last())
        m = Model(gltf.render(self.house, KINDS))
        self.assertAlmostEqual(m.volume("wall-shed"), 0.2 * 8.2 * 2.7, places=4)
        self.assertAlmostEqual(m.box("st-test")[1][1], 14 * 0.18, places=4)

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

    def test_no_piece_is_a_sliver_far_from_the_origin(self):
        corners = ((-1426.790095, 1166.516776), (-1415.262299, 1166.516776), (-1415.262299, 1169.319197), (-1421.026197, 1169.319197),
                   (-1421.026197, 1172.121618), (-1426.790095, 1172.121618))  # its triangles include one of no width
        pieces = geometry.convex([corners])
        self.assertGreater(min(map(geometry.convex_area, pieces)), 1)
        self.assertAlmostEqual(sum(map(geometry.convex_area, pieces)), geometry.area(corners), places=5)

    def test_a_whole_block_stays_one(self):
        block = (None, [(0, 0), (4, 0), (4, 1), (0, 1)], 0, (3, 0.1, 0))
        for ground, low, high in (([(5, 0.5), (6, 0.4), (6, 0.9)], 0, 9), ([(1, 0), (2, 0), (2, 1)], -1, 0), ([(1, 0), (2, 0), (2, 1)], 4, 5)):
            self.assertEqual(walls.outside([block], [(None, ground, low, high)]), [block])


class InTheModel(SlabCase):
    def model(self, *others, given=(), **fields):
        """The model with walls, each (level, height, more), along the first side of the slab. No two of its faces lie on each other."""
        if given:
            self.more("walls", *(f"id: wall-t{level[-1]}, level: {level}, thickness: 0.2 m, height: {high} m, path: [[20 m, 0 m], [28 m, 0 m]]{more}"
                                 for level, high, more in given))
        self.built(*others, **fields)
        m = Model(gltf.render(self.house, KINDS))
        self.assertEqual(overlaid(m, ("wall-", "slab-", "rm-", "st-")), set(), fields)
        return m

    def spans(self, m, *names):
        """The lowest and the highest point of each node."""
        return [tuple(round(corner[1], 4) for corner in m.box(name)) for name in names]

    def test_its_node_and_its_solid_open_at_the_holes(self):
        flue = "[[26 m, 4 m], [26 m, 5 m], [27 m, 5 m], [27 m, 4 m]]"  # listed the other way round
        m = self.model(holes=f"[{WELL}, {flue}]", top="-0.15 m", form="ground", status="new")
        node = m.nodes["slab-test"]
        self.assertEqual((m.parent["slab-test"], node["translation"], node["extras"]),
                         ("lv-1", [20, 0, 0], {"form": "ground", "kind": "slabs", "status": "new"}))
        self.assertAlmostEqual(m.volume("slab-test"), (48 - 4 - 1) * 0.25, places=4)
        self.close(sum(m.box("slab-test"), []), [20, -0.4, 0, 28, -0.15, 6])
        self.assertEqual([m.hits("slab-test", (x, -1.0, z), (0.0, 1.0, 0.0)) for x, z in ((23.1, 1.55), (26.4, 4.55), (23.1, 3.05))], [0, 0, 2])

    def test_one_turned_far_from_the_origin_is_modelled_too(self):
        ell = "[[1560.580 m, -1466.850 m], [1568.223 m, -1464.486 m], [1567.336 m, -1461.620 m], [1563.515 m, -1462.802 m], " \
              "[1562.628 m, -1459.936 m], [1558.807 m, -1461.118 m]]"
        self.assertAlmostEqual(self.model(outline=ell, thickness="0.2 m").volume("slab-test"), 36 * 0.2, delta=1e-3)

    def test_a_material_that_nothing_has_is_not_listed(self):
        def materials():
            m = self.model()
            names = [x["name"] for x in m.doc["materials"]]
            self.assertEqual(names[m.doc["meshes"][m.nodes["slab-test"]["mesh"]]["primitives"][0]["material"]], "slab")
            return names
        self.assertEqual(materials(), ["wall", "floor", "furniture", "roof", "slab"])
        (self.house / "spec" / "roofs.yml").unlink()
        for name in ("roof-main", "roof-office"):
            self.edit("structure.yml", f"    up_to: {name}", "    #")
        self.assertEqual(materials(), ["wall", "floor", "furniture", "slab"])

    def test_what_is_missing_is_named_and_one_to_be_demolished_cuts_nothing(self):
        for missing in (["outline"], ["thickness"], ["outline", "thickness"]):
            node = self.model(**dict.fromkeys(missing)).nodes["slab-test"]
            self.assertEqual((node.get("mesh"), node["extras"]), (None, {"kind": "slabs", "unmeasured": missing}))
        m = self.model(given=[("lv-1", 2.7, "")], level="lv-2", status="demolish")
        self.assertNotIn("mesh", m.nodes["slab-test"])
        self.assertEqual(self.spans(m, "wall-t1"), [(0, 2.7)])

    def test_a_floor_lies_a_hair_above_a_slab_or_a_wall_that_ends_there(self):
        self.more("rooms", f"id: rm-test, level: lv-1, outline: {RECT}", f"id: rm-up, level: lv-2, outline: {RECT}")
        for fields, lifted in (({}, [1, 0]), ({"top": "-0.1 m"}, [0, 0]), ({"top": "0.1 m"}, [0, 0]), ({"level": "lv-2", "top": "-2.7 m"}, [1, 0]),
                               ({"level": "lv-2"}, [0, 1]), ({"status": "demolish"}, [0, 0]), ({"thickness": None}, [0, 0]),
                               ({"thickness": None, "given": [("lv-1", 2.7, "")]}, [0, 1]),
                               ({"thickness": None, "given": [("lv-1", 2.7, ", status: demolish")]}, [0, 0])):
            m = self.model(**fields)
            for name, floor, n in zip(("rm-test", "rm-up"), (0, 2.7), lifted, strict=True):
                self.assertAlmostEqual(m.box(name)[0][1], floor + n * gltf.FLOOR_LIFT, delta=2e-7, msg=(fields, name))
        self.assertLess(gltf.FLOOR_LIFT, gltf.FOOTPRINT_LIFT)  # a piece of unknown height lies on the floor

    def test_a_wall_of_any_level_stops_under_a_slab_and_starts_on_it(self):
        both = [("lv-1", 2.7, ""), ("lv-2", 2.4, "")]
        m = self.model(given=both, level="lv-2", outline=OUTER)
        self.assertEqual(self.spans(m, "wall-t1", "slab-test", "wall-t2"), [(0, 2.45), (2.45, 2.7), (2.7, 5.1)])
        self.assertAlmostEqual(m.volume("slab-test"), 8.2 * 6.2 * 0.25, places=4)  # whole
        m = self.model(given=both, level="lv-2", outline=OUTER, top="0.1 m")
        self.assertEqual(self.spans(m, "wall-t1", "wall-t2"), [(0, 2.55), (2.8, 5.1)])

    def test_only_what_the_slab_fills_is_taken_from_a_wall(self):
        for outline, holes, shared in ((RECT, None, 8 * 0.1),  # drawn to the centreline
                                       (RECT, "[[[22 m, 0.05 m], [23 m, 0.05 m], [23 m, 2 m], [22 m, 2 m]]]", 8 * 0.1 - 0.05),
                                       ("[[24 m, -1 m], [28 m, -1 m], [28 m, 6 m], [24 m, 6 m]]", None, 4 * 0.2)):
            m = self.model(given=[("lv-1", 3.2, "")], level="lv-2", outline=outline, holes=holes)
            self.assertAlmostEqual(m.volume("wall-t1"), (8.2 * 3.2 * 0.2) - shared * 0.25, places=4)
        m = self.model(given=[("lv-1", 0.2, "")], top="0.25 m", outline=OUTER)
        self.assertNotIn("mesh", m.nodes["wall-t1"])  # wholly inside
        self.close(m.nodes["wall-t1"]["translation"], (20, 0, 0))

    def test_a_wall_that_rises_to_a_roof_gives_way_too(self):
        self.more("roofs", ROOF)  # its underside is as high as the slab's upper face at x = 20, and 0.5 m higher per metre from there
        whole = 0.2 * 8.2 * (2.7 + 2)
        for fields, shared in (({}, 0.2 * (8.2 * 0.25 - 0.1 * 0.05 / 2)), ({"top": "1.25 m"}, 0.2 * (0.5 * 0.25 / 2 + 5.6 * 0.25))):
            m = self.model(given=[("lv-1", 2.4, ", up_to: roof-t")], level="lv-2", outline=OUTER, **fields)
            self.assertAlmostEqual(m.volume("wall-t1"), whole - shared, places=4)

    def test_slabs_that_run_into_each_other_share_no_space(self):
        for top, thick, shared in (("0 m", 0.25, 0.25), ("-0.15 m", 0.2, 0.1), ("0.1 m", 0.4, 0.25), ("-0.25 m", 0.1, 0)):
            m = self.model(f"id: slab-u, level: lv-1, top: {top}, thickness: {thick} m, outline: [[27.5 m, 1 m], [31 m, 1 m], [31 m, 4 m], [27.5 m, 4 m]]")
            self.assertAlmostEqual(m.volume("slab-test"), 12, places=4)
            self.assertAlmostEqual(m.volume("slab-u"), 10.5 * thick - 1.5 * shared, places=4)
        m = self.model("id: slab-u, level: lv-1, thickness: 0.2 m, outline: [[21 m, 1 m], [22 m, 1 m], [22 m, 2 m]]")
        self.assertNotIn("mesh", m.nodes["slab-u"])

    def test_a_stair_that_comes_up_where_there_is_no_hole_gives_way(self):
        self.more("stairs", f"{STAIR}[[21 m, 1.5 m], [25 m, 1.5 m]]")
        tread = 4 / 14 * 0.9 * 0.18  # 2.7 m in 15 risers, 4 m in 14 treads
        for fields, treads in (({"holes": f"[{WELL}]"}, 14), ({}, 13), ({"thickness": "2.7 m"}, 0)):  # the last tread and the slab have one underside
            m = self.model(**{"level": "lv-2", "thickness": "0.36 m", **fields})
            self.assertAlmostEqual(m.volume("st-test") if "mesh" in m.nodes["st-test"] else 0, treads * tread, places=4)


class InABuildingModel(SlabCase):
    def one_of(self, **fields):
        self.built(**fields)
        b = Building(ifc.render(self.house, KINDS))
        return b, *b.one("IfcSlab", "slab-test")

    def test_the_solid_is_that_of_the_3d_model(self):
        b, _, slab = self.one_of(holes=f"[{WELL}]", top="-0.15 m", form="ground")
        self.assertEqual((slab[8], [len(rings) for rings, _, _ in b.solids(slab)]), (".BASESLAB.", [2]))
        self.assertAlmostEqual(b.volume(slab), 11, places=5)
        self.close(sum(b.box(slab), []), [20, -6, -0.4, 28, 0, -0.15])
        self.assertEqual([self.one_of(form=form)[2][8] for form in ("floor", None)], [".FLOOR.", ".NOTDEFINED."])

    def test_its_sizes_layers_status_and_level(self):
        b, number, _ = self.one_of(holes=f"[{WELL}]", status="new", layers=BOARDS)
        given = {b.all[one][1][2]: b.all[one] for one, many in b.related("IfcRelDefinesByProperties").items() if number in many}
        self.assertEqual({b.all[q][1][0]: b.all[q][1][3] for q in given["Qto_SlabBaseQuantities"][1][5]},
                         {"Width": 0.25, "NetArea": 44.0, "NetVolume": 11.0})
        self.assertEqual(b.all[given["Pset_SlabCommon"][1][4][0]][1][2], [("IFCLABEL", ["NEW"])])
        [layers] = [b.all[one][1][0] for one, many in b.related("IfcRelAssociatesMaterial").items() if number in many]
        self.assertEqual([(b.all[b.all[n][1][0]][1][0], b.all[n][1][1]) for n in layers], [("drywall", 0.0125), ("drywall", 0.01)])
        self.assertEqual([b.all[one][1][2] for one, many in b.related("IfcRelContainedInSpatialStructure").items() if number in many], ["lv-1"])

    def test_without_a_thickness_it_is_its_outline_and_without_an_outline_it_has_no_shape(self):
        b, _, slab = self.one_of(thickness=None, top="-0.15 m", holes=f"[{WELL}]")
        self.assertEqual((b.shape(slab), len(b.shape(slab, "FootPrint"))), ([], 2))
        self.close(b.world(slab[5], (0.0, 0.0, 0.0)), (0.0, 0.0, -0.15))
        self.assertIsNone(self.one_of(outline=None)[2][6])


if __name__ == "__main__":
    unittest.main()
