"""The SVG floor plan: deterministic, plain only, escaped, drawn from walls, openings and room outlines."""

import io
import re
import shutil
import sys
import unittest
import xml.etree.ElementTree as ET
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from test_schema import KINDS, HouseCase  # noqa: E402

from tools.house import __main__ as cli  # noqa: E402
from tools.house import plan  # noqa: E402

SVG = "{http://www.w3.org/2000/svg}"


class Plan(HouseCase):
    def svg(self, **kw):
        return plan.render(self.house, "Example cottage", KINDS, **kw)

    def parsed(self, **kw):
        return ET.fromstring(self.svg(**kw))

    def command(self, **kw):
        root = self.tmp / "root"
        shutil.rmtree(root, ignore_errors=True)
        shutil.copytree(self.house, root / "fixtures" / "example")
        shutil.copytree(ROOT / "schemas", root / "schemas")
        shutil.copy(ROOT / "policy.toml", root / "policy.toml")
        args = type("A", (), {"cmd": "plan", "house": "example", "level": None, "state": None, **kw})()
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = cli.run_query(args, root=root)
        return code, out.getvalue(), err.getvalue()

    def test_walls_openings_rooms_scale_bar_and_note(self):
        root = self.parsed()
        classes = [e.get("class") for e in root.iter() if e.get("class")]
        self.assertEqual(classes.count("wall"), 13)
        self.assertEqual(classes.count("room"), 4)
        self.assertEqual({c for c in classes if c.startswith("opening")}, {"opening door", "opening window", "opening passage"})
        self.assertIn("scale-bar", classes)
        texts = [e.text for e in root.iter(f"{SVG}text")]
        for wanted in ("Kitchen", "Living room", "Bedroom", "Office", "2 m", plan.NOTE):
            self.assertIn(wanted, texts)

    def test_positions_come_from_path_thickness_and_offset(self):
        root = self.parsed()
        wall = next(e for e in root.iter(f"{SVG}polyline") if e.get("id") == "wall-n-01")
        self.assertEqual((wall.get("points"), wall.get("stroke-width")), ("0,0 4000,0", "140"))
        gap = next(e for e in root.iter(f"{SVG}g") if e.get("id") == "op-n-window")[0]
        self.assertEqual([gap.get(k) for k in ("x1", "y1", "x2", "y2")], ["1000", "0", "2200", "0"])

    def test_a_reversed_wall_counts_offsets_from_its_first_point(self):
        gap = next(e for e in self.parsed().iter(f"{SVG}g") if e.get("id") == "op-front-door")[0]
        self.assertEqual((gap.get("x1"), gap.get("x2")), ("7400", "6500"))  # wall-s-01 runs from x 8.5 m leftwards

    def closet(self, name, width, depth):
        """The name drawn for a room of that size (metres) south of the office."""
        text = (self.house / "spec" / "structure.yml").read_text()
        ring = ", ".join(f"[{x} m, {y} m]" for x, y in ((-2, 4), (width - 2, 4), (width - 2, 4 + depth), (-2, 4 + depth)))
        self.edit("structure.yml", "rooms:\n  - id: rm-kitchen", f"rooms:\n  - {{id: rm-closet, level: lv-1, name: {name}, "
                                                                 f"outline: [{ring}]}}\n  - id: rm-kitchen")
        found = next(t for t in self.parsed().iter(f"{SVG}text") if t.text == name)
        (self.house / "spec" / "structure.yml").write_text(text)
        return found

    def test_the_name_of_a_small_room_turns_or_shrinks_to_stay_in_it(self):
        full = next(t for t in self.parsed().iter(f"{SVG}text") if t.text == "Kitchen").get("font-size")
        tall = self.closet("Walk-in closet", 1, 2)
        self.assertEqual(tall.get("transform"), "translate(-1500 5000) rotate(-90)")
        self.assertLess(float(tall.get("font-size")) * len("Walk-in closet") * 0.55, 2000)
        small = self.closet("Utility", 1, 1)
        self.assertIsNone(small.get("transform"))
        self.assertLess(float(small.get("font-size")) * len("Utility") * 0.55, 1000)
        self.assertEqual(self.closet("WC", 1, 1).get("font-size"), full)
        for size in (1, 0.1):  # too small for any size: the name stays readable
            self.assertGreater(float(self.closet("Corridor to the garage", size, size).get("font-size")), 100)
        self.assertGreater(plan._fit("WC", 100, 0, 0)[0], 0)  # a room as wide as its walls

    def test_the_name_of_a_small_room_steps_off_a_piece_but_not_out_of_the_room(self):
        self.edit("structure.yml", "furnishings:\n", "furnishings:\n  - {id: fur-rail, room: rm-closet, form: wardrobe, "
                                                     "at: [-1.5 m, 4.3 m], width: 0.8 m, depth: 0.4 m}\n")
        self.assertTrue(4600 < float(self.closet("Closet", 1, 1).get("y")) < 4950)

    def test_a_turned_name_steps_off_a_piece_along_its_whole_length(self):
        self.edit("structure.yml", "furnishings:\n", "furnishings:\n  - {id: fur-rail, room: rm-closet, form: shelving, "
                                                     "at: [-1.55 m, 4.2 m], width: 0.9 m, depth: 0.4 m}\n")
        name = self.closet("Storage room", 0.9, 2.4)
        middle = float(re.fullmatch(r"translate\(-1550 (\S+)\) rotate\(-90\)", name.get("transform"))[1])
        half = float(name.get("font-size")) * len("Storage room") * 0.55 / 2
        self.assertGreater(middle - half, 4400)  # below the shelf
        self.assertLess(middle + half, 6400)  # and in the room

    def test_wide_letters_count_as_wide(self):
        self.assertEqual([plan._text_width(c * 4) for c in "MWmw"], [4] * 4)
        self.assertLessEqual(float(self.closet("WWW MMM", 1, 1).get("font-size")) * 6, 1000)

    def test_two_runs_are_identical(self):
        self.assertEqual(self.svg(), self.svg())
        self.assertTrue(self.svg().endswith("</svg>\n"))

    def test_text_is_escaped_and_control_characters_dropped(self):
        self.edit("structure.yml", "name: Bedroom", 'name: "<script>&\\"\\x01"')
        self.assertEqual(self.problems(), [])
        self.assertNotIn("<script>", self.svg())
        self.assertIn('<script>&"', [e.text for e in self.parsed().iter(f"{SVG}text")])

    def test_sealed_kinds_are_never_drawn(self):
        kinds = {**KINDS, "openings": {**KINDS["openings"], "sealed": True}}
        self.assertNotIn("op-n-window", plan.render(self.house, "x", kinds))

    def test_levels_must_be_named_when_there_are_several(self):
        self.edit("structure.yml", "rooms:\n", "  - id: lv-2\n    building: bld-main\n    elevation: 3 m\nrooms:\n")
        with self.assertRaisesRegex(plan.PlanError, "lv-1, lv-2"):
            self.svg()
        self.assertIn("wall-n-01", self.svg(level="lv-1"))
        with self.assertRaisesRegex(plan.PlanError, "level lv-2 has nothing to draw"):
            self.svg(level="lv-2")
        with self.assertRaisesRegex(plan.PlanError, "no level"):
            self.svg(level="lv-9")

    def test_the_command_prints_the_plan(self):
        code, out, _ = self.command()
        self.assertEqual(code, 0)
        self.assertEqual(out, self.svg())

    def test_the_command_refuses_a_spec_that_fails_its_checks(self):
        self.edit("structure.yml", "offset: 1 m\n    width: 1.2 m", "offset: 9 m\n    width: 1.2 m")
        code, out, err = self.command()
        self.assertEqual((code, out), (1, ""))
        self.assertIn("op-n-window", err)

    def test_a_level_with_nothing_drawable_is_an_error_message(self):
        (self.house / "spec" / "structure.yml").write_text(
            "schema_version: 1\nbuildings:\n  - id: bld-main\n    name: B\nlevels:\n  - id: lv-1\n    building: bld-main\n    elevation: 0 m\n"
            "rooms:\n  - id: rm-kitchen\n    level: lv-1\nzones:\n  - id: zn-kitchen-reno\n    rooms: [rm-kitchen]\n    purpose: work_area\n")
        shutil.rmtree(self.house / "states")
        code, out, err = self.command()
        self.assertEqual((code, out), (1, ""))
        self.assertIn("nothing to draw", err)


if __name__ == "__main__":
    unittest.main()
