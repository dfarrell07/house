"""Quantities as CSV: rooms, walls, openings and materials of the example house, unknown sizes, states, refusals and safe cells."""

import csv
import io
import math
import shutil
import sys
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from test_schema import KINDS, SEALED, HouseCase  # noqa: E402

from tools.house import __main__ as cli  # noqa: E402
from tools.house import quantities, states  # noqa: E402

WALL = "    path: [[0 m, 0 m], [4 m, 0 m]]\n"  # wall-n-01, 2.4 m high, with the kitchen window (1.2 m x 1.2 m) on it
KITCHEN = "    outline: [[0 m, 0 m], [4 m, 0 m], [4 m, 3 m], [0 m, 3 m]]\n"
LIVING = """\
    # the curved bay in its north wall is written point by point: an outline has straight edges only
    outline: [[4 m, 0 m], [5 m, 0 m], [5.4 m, -0.233 m], [5.8 m, -0.36 m], [6.2 m, -0.4 m], [6.6 m, -0.36 m],
              [7 m, -0.233 m], [7.4 m, 0 m], [8.5 m, 0 m], [8.5 m, 5 m], [4 m, 5 m]]
"""
LAYERS = "    layers: [{material: drywall, thickness: 12.5 mm}, {material: cork, thickness: 1 cm}]\n"


class QuantityCase(HouseCase):
    def table(self, name, house=None):
        """id (or material, thickness_mm, status) -> row, after the spec passed its checks."""
        self.assertEqual(self.problems(), [])
        text = quantities.render(house or self.house, KINDS, name)
        rows = list(csv.DictReader(io.StringIO(text)))
        keys = [(r["material"], r["thickness_mm"], r["status"]) if name == "materials" else r["id"] for r in rows]
        self.assertEqual(len(set(keys)), len(keys))
        order = [k[0].removeprefix("'") for k in keys] if name == "materials" else keys
        self.assertEqual(order, sorted(order))
        return dict(zip(keys, rows, strict=True))

    def structure(self, old, new):
        """Replace the first match only: the fixture repeats many values."""
        p = self.house / "spec" / "structure.yml"
        self.assertIn(old, p.read_text())
        p.write_text(p.read_text().replace(old, new, 1))


class Rooms(QuantityCase):
    def test_the_example(self):
        self.assertEqual(quantities.render(self.house, KINDS, "rooms"), """\
id,name,level,status,floor_area_m2,perimeter_m,height_m,volume_m3
rm-bedroom,Bedroom,lv-1,,8.000,12.000,2.438,19.507
rm-kitchen,Kitchen,lv-1,,12.000,14.000,2.438,29.261
rm-living,Living room,lv-1,,23.134,19.169,2.438,56.411
rm-office,Office,lv-1,,9.000,12.000,2.438,21.946
""")

    def test_a_hole_leaves_the_area_and_not_the_perimeter(self):
        self.structure("    area: 12 m2\n" + KITCHEN, KITCHEN + "    holes: [[[1 m, 1 m], [2 m, 1 m], [2 m, 2 m], [1 m, 2 m]]]\n")
        room = self.table("rooms")["rm-kitchen"]
        self.assertEqual((room["floor_area_m2"], room["perimeter_m"], room["volume_m3"]), ("11.000", "14.000", "26.822"))

    def test_what_the_spec_does_not_say_stays_empty(self):
        self.structure("    name: Kitchen\n    height: 8 ft\n    area: 12 m2\n" + KITCHEN, "    area: 12 m2\n")
        self.structure(LIVING, "")
        rooms = self.table("rooms")
        self.assertEqual(list(rooms["rm-kitchen"].values()), ["rm-kitchen", "", "lv-1", "", "12.000", "", "", ""])
        self.assertEqual(list(rooms["rm-living"].values()), ["rm-living", "Living room", "lv-1", "", "", "", "2.438", ""])

    def test_the_status_of_a_room_is_shown(self):
        self.structure("    name: Kitchen\n", "    name: Kitchen\n    status: new\n")
        self.assertEqual({r["id"]: r["status"] for r in self.table("rooms").values()},
                         {"rm-bedroom": "", "rm-kitchen": "new", "rm-living": "", "rm-office": ""})


class Walls(QuantityCase):
    def test_the_example(self):
        walls = self.table("walls")
        self.assertEqual(len(walls), 13)
        self.assertEqual(list(walls["wall-n-01"].values()),
                         ["wall-n-01", "", "lv-1", "rm-kitchen", "existing", "4.000", "2.400", "0.140", "9.600", "1.440", "8.160"])
        # the bay: chord 2.4 m, 0.4 m deep, so radius 2 m and arc 4 asin(0.6) = 2.574 m, between 1 m and 1.1 m of straight wall
        self.assertEqual(list(walls["wall-n-02"].values()),
                         ["wall-n-02", "", "lv-1", "rm-living", "", "4.674", "2.400", "0.140", "11.218", "2.400", "8.818"])
        self.assertEqual(list(walls["wall-i-03"].values()),
                         ["wall-i-03", "", "lv-1", "rm-kitchen rm-bedroom", "", "4.000", "2.400", "0.100", "9.600", "0.000", "9.600"])

    def test_the_name_and_the_rooms_are_as_written(self):
        self.structure("    status: existing\n    bounds: [rm-kitchen]\n", "    name: Sink wall\n")
        wall = self.table("walls")["wall-n-01"]
        self.assertEqual((wall["name"], wall["rooms"], wall["status"]), ("Sink wall", "", ""))

    def test_a_curved_wall_counts_along_its_centreline_arc(self):
        self.structure(WALL, WALL + "    bulges: [2 m]\n")
        wall = self.table("walls")["wall-n-01"]
        self.assertEqual((wall["length_m"], wall["gross_area_m2"], wall["net_area_m2"]),
                         (f"{2 * math.pi:.3f}", f"{4.8 * math.pi:.3f}", f"{4.8 * math.pi - 1.44:.3f}"))

    def test_without_a_path_only_the_openings_are_known(self):
        self.structure(WALL, "")
        self.assertEqual(list(self.table("walls")["wall-n-01"].values())[5:], ["", "2.400", "0.140", "", "1.440", ""])

    def replaced(self):
        """The kitchen window (1.44 m2) is to be demolished for one of 2.4 m2 in the same place."""
        self.structure("    name: Kitchen window\n", "    status: demolish\n")
        self.structure("openings:\n", "openings:\n  - {id: op-n-new, wall: wall-n-01, form: window, status: new, offset: 1 m, "
                                      "width: 2 m, sill: 0.9 m, head: 2.1 m}\n")

    def cuts(self):
        return list(self.table("walls")["wall-n-01"].values())[-2:]

    def test_an_opening_to_be_demolished_cuts_nothing_from_a_wall_that_stays(self):
        self.structure("    name: Kitchen window\n", "    status: demolish\n")
        self.assertEqual(self.cuts(), ["0.000", "9.600"])

    def test_a_window_and_the_one_that_replaces_it_are_not_both_cut(self):
        self.replaced()
        self.assertEqual(self.cuts(), ["2.400", "7.200"])
        self.structure(WALL, WALL + LAYERS)
        self.assertEqual(list(self.table("materials")["cork", "10.000", "existing"].values())[3:5], ["7.200", "0.072"])

    def test_a_wall_to_be_demolished_has_the_openings_it_has_until_then(self):
        self.structure("    status: existing\n", "    status: demolish\n")
        self.assertEqual(self.cuts(), ["1.440", "8.160"])
        self.structure("    name: Kitchen window\n", "    status: demolish\n")
        self.assertEqual(self.cuts(), ["1.440", "8.160"])

    def test_the_status_is_that_of_what_the_element_is_part_of(self):
        self.structure("    building: bld-main\n", "    building: bld-main\n    status: new\n")
        self.assertEqual({k: r["status"] for k, r in self.table("walls").items() if r["status"] != "new"}, {"wall-n-01": "existing"})
        self.assertEqual({k: r["status"] for k, r in self.table("openings").items() if r["status"] != "new"}, {"op-n-window": "existing"})
        self.assertEqual({r["status"] for r in self.table("rooms").values()}, {"new"})
        self.assertEqual({r["status"] for r in self.table("materials").values()}, {"new"})

    def test_an_opening_a_millimetre_over_its_wall_leaves_no_negative_area(self):
        self.structure("    offset: 1 m\n    width: 1.2 m\n    sill: 0.9 m\n    head: 2.1 m\n",
                       "    offset: 0 m\n    width: 4.001 m\n    head: 2.4 m\n")
        self.assertEqual(self.table("walls")["wall-n-01"]["net_area_m2"], "0.000")

    def test_a_product_rounds_as_written_not_by_the_float_of_a_length(self):
        self.structure("    height: 2.4 m\n" + WALL, "    height: 2.75 m\n    path: [[0 m, 0 m], [2.506 m, 0 m]]\n")  # 6.8915 m2, a tie
        self.assertEqual(self.table("walls")["wall-n-01"]["gross_area_m2"], "6.892")


class Openings(QuantityCase):
    def test_the_example(self):
        openings = self.table("openings")
        self.assertEqual(len(openings), 9)
        self.assertEqual(list(openings["op-n-window"].values()),
                         ["op-n-window", "Kitchen window", "wall-n-01", "window", "existing", "1.200", "1.200", "1.440", "0.900"])
        self.assertEqual(list(openings["op-front-door"].values()),
                         ["op-front-door", "", "wall-s-01", "door", "", "0.900", "2.100", "1.890", "0.000"])


class Materials(QuantityCase):
    def test_the_example(self):
        self.assertEqual(quantities.render(self.house, KINDS, "materials"), """\
material,thickness_mm,status,net_area_m2,volume_m3,walls,walls_without_area
drywall,12.500,,29.098,0.364,wall-e-01 wall-i-01 wall-n-02,
insulated timber frame,95.000,,18.898,1.795,wall-e-01 wall-n-02,
sheathing board,12.500,,18.898,0.236,wall-e-01 wall-n-02,
timber frame,75.000,,5.100,0.382,wall-i-01,
wood siding,20.000,,18.898,0.378,wall-e-01 wall-n-02,
""")

    def test_the_example_layers_fill_their_walls(self):
        thick = {w: float(r["thickness_m"]) * float(r["net_area_m2"]) for w, r in self.table("walls").items()}
        volume = sum(float(r["volume_m3"]) for r in self.table("materials").values())
        self.assertAlmostEqual(volume, thick["wall-e-01"] + thick["wall-i-01"] + thick["wall-n-02"], delta=0.003)

    def test_walls_of_another_status_are_another_row(self):
        self.structure(WALL, WALL + LAYERS)
        was = "existing"
        for status in ("existing", "new", "demolish"):
            with self.subTest(status=status):
                self.structure(f"    status: {was}\n", f"    status: {status}\n")
                was = status
                found = self.table("materials")
                self.assertEqual(list(found["cork", "10.000", status].values()),
                                 ["cork", "10.000", status, "8.160", "0.082", "wall-n-01", ""])
                self.assertEqual(list(found["drywall", "12.500", status].values())[3:], ["8.160", "0.102", "wall-n-01", ""])
                self.assertEqual(list(found["drywall", "12.500", ""].values())[3:],
                                 ["29.098", "0.364", "wall-e-01 wall-i-01 wall-n-02", ""])

    def test_boards_of_another_thickness_are_another_row(self):
        self.structure("{material: drywall, thickness: 12.5 mm}", "{material: drywall, thickness: 5/8 in}")  # wall-n-02
        self.structure("{material: drywall, thickness: 12.5 mm}", "{material: drywall, thickness: 1.25 cm}")  # wall-e-01, as thick
        found = {k: list(r.values())[3:] for k, r in self.table("materials").items() if k[0] == "drywall"}
        self.assertEqual(found, {("drywall", "12.500", ""): ["20.280", "0.254", "wall-e-01 wall-i-01", ""],
                                 ("drywall", "15.875", ""): ["8.818", "0.140", "wall-n-02", ""]})

    def test_thinner_boards_come_first(self):
        self.structure(WALL, WALL + "    layers: [{material: cork, thickness: 10 cm}, {material: cork, thickness: 9 mm}]\n")
        self.assertEqual([k[1] for k in self.table("materials") if k[0] == "cork"], ["9.000", "100.000"])

    def test_rows_of_one_board_are_in_order_of_status(self):
        self.structure("  - id: wall-e-01\n    level: lv-1\n", "  - id: wall-e-01\n    level: lv-1\n    status: new\n")  # the first wall by id
        self.assertEqual([k[2] for k in self.table("materials") if k[0] == "drywall"], ["", "new"])

    def test_a_wall_of_unknown_area_is_named_not_counted(self):
        self.structure("    status: existing\n", "")
        self.structure(WALL, LAYERS)
        found = self.table("materials")
        self.assertEqual(list(found["cork", "10.000", ""].values()), ["cork", "10.000", "", "", "", "", "wall-n-01"])
        self.assertEqual(list(found["drywall", "12.500", ""].values())[3:],
                         ["29.098", "0.364", "wall-e-01 wall-i-01 wall-n-02", "wall-n-01"])


class Cells(QuantityCase):
    def test_text_a_spreadsheet_would_run_is_prefixed(self):
        for written, wanted in ((r"=1+1", "'=1+1"), ("+1", "'+1"), ("-1", "'-1"), ("@SUM(A1)", "'@SUM(A1)"), (r"\t=1", "'\t=1"), (r"\0=1", "'\x00=1"),
                                (r"\t1", "'\t1"), (r"\r1", "' 1"),
                                ("\uff1d1+1", "'\uff1d1+1"), ("\uff0b1", "'\uff0b1"), ("\uff0d1", "'\uff0d1"), ("\uff201", "'\uff201"),
                                (r"\r=1", "' =1"), (r"\n=1", "' =1"), (" =1", "' =1"), (r"a\r=1", "a =1"), ("a, =1", "a, =1"),
                                ("Flat-top", "Flat-top")):
            with self.subTest(written=written):
                shutil.copytree(ROOT / "fixtures" / "example", self.house, dirs_exist_ok=True)
                self.structure("name: Kitchen\n", f'name: "{written}"\n')
                self.structure("material: wood siding", f'material: "{written}"')
                self.assertEqual(self.table("rooms")["rm-kitchen"]["name"], wanted)
                self.assertIn((wanted, "20.000", ""), self.table("materials"))
                self.assertEqual(quantities.render(self.house, KINDS, "rooms").count("\n"), 5)
                self.assertNotIn("\r", quantities.render(self.house, KINDS, "materials"))

    def test_every_size_is_a_bare_number_with_its_unit_in_the_header(self):
        for name, (_, header) in quantities.TABLES.items():
            for row in self.table(name).values():
                self.assertEqual(list(row), list(header))
                for column in (c for c in header if c.endswith(("_mm", "_m", "_m2", "_m3"))):
                    self.assertRegex(row[column], r"\A[0-9]+\.[0-9]{3}\Z")

    def test_a_huge_size_is_a_number_not_a_crash(self):
        self.structure("    height: 8 ft\n", f"    height: 1{'0' * 400} m\n")
        self.assertEqual(self.table("rooms")["rm-kitchen"]["height_m"], f"1{'0' * 400}.000")


class Command(QuantityCase):
    def root(self):
        root = self.tmp / "root"
        shutil.copytree(self.house, root / "fixtures" / "example")
        shutil.copytree(ROOT / "schemas", root / "schemas")
        shutil.copy(ROOT / "policy.toml", root / "policy.toml")
        return root

    def run_in(self, root, **args):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = cli.run_query(type("A", (), {"cmd": "quantities", "house": "example", "table": "openings", **args})(), root=root)
        return code, out.getvalue(), err.getvalue()

    def test_the_command_prints_each_table_of_a_valid_spec(self):
        for name in quantities.TABLES:
            out = io.StringIO()
            with redirect_stdout(out):
                self.assertEqual(cli.main(["quantities", "--house", "example", "--table", name]), 0)
            self.assertEqual(out.getvalue(), quantities.render(ROOT / "fixtures" / "example", KINDS, name))

    def test_the_table_is_required_and_closed(self):
        for args in ([], ["--table", "doors"], ["--table", ""]):
            with redirect_stderr(io.StringIO()) as err, self.assertRaises(SystemExit):
                cli.main(["quantities", "--house", "example", *args])
            self.assertIn("--table", err.getvalue())

    def test_a_spec_that_fails_its_checks_is_refused(self):
        self.edit("systems.yml", "breaker: 20 A", "breaker: 20 V")
        code, out, err = self.run_in(self.root())
        self.assertEqual((code, out), (1, ""))
        self.assertIn("breaker", err)

    def test_a_state_gives_the_numbers_of_the_state(self):
        root = self.root()
        code, out, _ = self.run_in(root, state="kitchen-reno")
        self.assertEqual(code, 0)
        self.assertIn("op-i-passage,,wall-i-01,passage,,1.800,2.100,3.780,0.000\n", out)
        self.assertIn("op-i-passage,,wall-i-01,passage,,1.000,2.100,2.100,0.000\n", self.run_in(root, state="as-built")[1])
        self.assertEqual(self.run_in(root, state="nothing")[:2], (1, ""))
        with states.derived_house(self.house, KINDS, SEALED, "kitchen-reno") as view:
            found = self.table("materials", view)
        self.assertEqual(found["drywall", "12.500", ""]["net_area_m2"], "25.738")
        self.assertEqual(found["timber frame", "75.000", ""]["net_area_m2"], "3.420")

    def test_sealed_kinds_never_appear(self):
        for table, kind in (("rooms", "rooms"), ("walls", "walls"), ("openings", "openings"), ("materials", "walls")):
            kinds = {**KINDS, kind: {**KINDS[kind], "sealed": True}}
            self.assertEqual(quantities.render(self.house, kinds, table).count("\n"), 1)

    def test_a_kind_the_schema_lacks_is_an_empty_table(self):
        for table in ("rooms", "walls", "openings"):
            kinds = {k: v for k, v in KINDS.items() if k != table}
            self.assertEqual(quantities.render(self.house, kinds, table).count("\n"), 1)
        walls = quantities.render(self.house, {k: v for k, v in KINDS.items() if k != "openings"}, "walls")
        self.assertIn("wall-n-01,,lv-1,rm-kitchen,existing,4.000,2.400,0.140,9.600,0.000,9.600\n", walls)


if __name__ == "__main__":
    unittest.main()
