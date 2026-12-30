"""The SVG floor plan: deterministic, plain only, escaped, drawn from walls, openings and room outlines."""

import re
import shutil
import unittest
import xml.etree.ElementTree as ET
from types import SimpleNamespace

from support import KINDS, SVG, HouseCase, points

from tools.house import drawing, plan, query


class Plan(HouseCase):
    def parsed(self, **kw):
        return self.drawn(**kw)[0]

    def test_walls_openings_rooms_scale_bar_and_note(self):
        root = self.parsed()
        classes = [e.get("class") for e in root.iter() if e.get("class")]
        self.assertEqual(classes.count("wall"), 13)
        self.assertEqual(classes.count("room"), 4)
        self.assertEqual({c for c in classes if c.startswith("opening")}, {"opening door", "opening window", "opening passage"})
        self.assertIn("scale-bar", classes)
        texts = [e.text for e in root.iter(f"{SVG}text")]
        for wanted in ("Kitchen", "Living room", "Bedroom", "Office", "2 m", drawing.NOTE):
            self.assertIn(wanted, texts)

    def test_positions_come_from_path_thickness_and_offset(self):
        _, by_id = self.drawn()
        wall, gap = by_id["wall-n-01"], by_id["op-n-window"][0]
        self.assertEqual((wall.get("points"), wall.get("stroke-width")), ("0,0 4000,0", "140"))
        self.assertEqual([gap.get(k) for k in ("x1", "y1", "x2", "y2")], ["1000", "0", "2200", "0"])
        gap = by_id["op-front-door"][0]
        self.assertEqual((gap.get("x1"), gap.get("x2")), ("7400", "6500"))  # wall-s-01 runs from x 8.5 m leftwards

    def test_an_opening_at_the_end_of_a_wall_leaves_the_wall_that_it_meets_whole(self):
        self.add("levels", "id: lv-2, building: bld-main, elevation: 2.8 m")

        def gap(offset, other, more="", comes=False, goes=False):
            a, b = (f"id: {e}, level: lv-2, thickness: 0.3 m, height: 2.4 m, path: {path}"
                    for e, path in (("wall-a", "[[0 m, 0 m], [5 m, 0 m]]"), ("wall-b", other)))
            self.more("walls", a, *([] if comes else [b]))
            self.more("openings", f"id: op-a, wall: wall-a, form: door, offset: {offset} m, width: 0.9 m, head: 2.1 m", *([more] if more else []))
            self.fine()
            self.view = self.state(("walls", b)) if comes else self.state("wall-b") if goes else self.house
            return [round(float(self.drawn(level="lv-2")[1]["op-a"][0].get(k))) for k in ("x1", "x2")]

        self.assertEqual(gap(0, "[[0 m, 0 m], [0 m, 5 m]]"), [150, 900])
        self.assertEqual(gap(0, "[[0 m, 0 m], [0 m, 5 m]]", comes=True), [150, 900])
        self.assertEqual(gap(0, "[[0 m, 0 m], [0 m, 5 m]]", goes=True), [0, 900])
        self.assertEqual(gap(4.1, "[[5 m, -2 m], [5 m, 2 m]]"), [4100, 4850])
        self.assertEqual(gap(0, "[[-3 m, 0 m], [0 m, 0 m]]"), [150, 900])  # its square end
        self.assertEqual(gap(0.15, "[[0 m, 0 m], [0 m, 5 m]]"), [150, 1050])
        self.assertEqual(gap(1, "[[0 m, 0.2 m], [5 m, 0.2 m]]"), [1000, 1900])  # beside it all along, 10 cm of each in the other
        self.assertEqual(gap(0, "[[0 m, -2 m], [0 m, 2 m]]", "id: op-b, wall: wall-b, form: door, offset: 1.5 m, width: 1 m, head: 2 m"), [0, 900])

    def closet(self, name, width, depth):
        """The name drawn for a room of that size (metres) south of the office."""
        ring = ", ".join(f"[{x} m, {y} m]" for x, y in ((-2, 4), (width - 2, 4), (width - 2, 4 + depth), (-2, 4 + depth)))
        room = f"  - {{id: rm-closet, level: lv-1, name: {name}, outline: [{ring}]}}\n"
        with self.edited("structure.yml", "\nrooms:\n", f"\nrooms:\n{room}"):
            return next(t for t in self.parsed().iter(f"{SVG}text") if t.text == name)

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
        self.assertGreater(drawing._fit("WC", 100, 0, 0)[0], 0)  # a room as wide as its walls

    def test_a_turned_name_steps_off_a_piece_along_its_whole_length(self):
        self.add("furnishings", "id: fur-rail, room: rm-closet, form: shelving, at: [-1.55 m, 4.2 m], width: 0.9 m, depth: 0.4 m")
        name = self.closet("Storage room", 0.9, 2.4)
        middle = float(re.fullmatch(r"translate\(-1550 (\S+)\) rotate\(-90\)", name.get("transform"))[1])
        half = float(name.get("font-size")) * len("Storage room") * 0.55 / 2
        self.assertGreater(middle - half, 4400)  # below the shelf
        self.assertLess(middle + half, 6400)  # and in the room

    def test_the_name_of_a_room_is_not_printed_over_that_of_its_rug(self):
        self.piece("rug", "    name: Woven rug\n    width: 2 m\n    depth: 1.4 m\n")
        self.fine()
        room, rug = ((float(t.get("y")), float(t.get("font-size"))) for name in ("Kitchen", "Woven rug")
                     for t in self.parsed().iter(f"{SVG}text") if t.text == name)
        self.assertTrue(room[0] + room[1] / 4 <= rug[0] - rug[1] or rug[0] + rug[1] / 4 <= room[0] - room[1], (room, rug))

    def test_the_name_of_a_piece_is_left_out_where_another_lies_over_it(self):
        self.piece("rug", "    name: Woven rug\n    width: 2 m\n    depth: 1.4 m\n")
        self.add("furnishings", "id: fur-low, name: Low table, room: rm-kitchen, form: table, at: [1.9 m, 1.5 m], width: 0.5 m, depth: 1 m")
        self.fine()
        texts = [t.text for t in self.parsed().iter(f"{SVG}text")]
        self.assertIn("Low table", texts)
        self.assertNotIn("Woven rug", texts)

    def test_the_scale_bar_is_in_feet_when_most_rooms_are(self):
        def bar():
            root = self.parsed()
            line = next(g for g in root.iter(f"{SVG}g") if g.get("class") == "scale-bar")[0]
            text = next(t.text for t in root.iter(f"{SVG}text") if re.fullmatch(r"[0-9.]+ (ft|m|mm)", t.text))
            return text, float(line.get("x2")) - float(line.get("x1"))

        self.assertEqual(bar(), ("2 m", 2000))
        for n in range(5):  # five rooms in feet beside the four in metres
            self.add("rooms", f"id: rm-ft-{n}, level: lv-1, outline: [[{40 + n} ft, 0 ft], [{41 + n} ft, 0 ft], [{41 + n} ft, 2 ft]]")
        text, length = bar()
        self.assertEqual((text, round(length)), ("10 ft", 3048))
        self.assertEqual([plan._bar(*of)[1] for of in ((1, True), (3000, True), (1, False), (1600, False))], ["1 ft", "2 ft", "100 mm", "500 mm"])

    def under(self, name):
        """What is written right after the name of a room when it is a floor area: (its text, how far below, its size beside the name's)."""
        texts = list(self.parsed().iter(f"{SVG}text"))
        at = next(i for i, t in enumerate(texts) if t.text == name)
        (y, size), (down, small) = ((float(t.get("y")), float(t.get("font-size"))) for t in texts[at:at + 2])
        return (texts[at + 1].text, round((down - y) / size, 2), round(small / size, 2)) if texts[at + 1].text.endswith("\u00b2") else None

    def test_the_floor_area_is_under_the_name_of_a_room_in_the_units_of_its_outline(self):
        self.assertEqual(self.under("Kitchen"), ("12.00 m\u00b2", 1, 0.7))
        self.edit("structure.yml", "\nrooms:\n", "\nrooms:\n  - {id: rm-den, level: lv-1, name: Den, height: 2.4 m, "
                                                "outline: [[0 ft, 20 ft], [120 in, 20 ft], [120 in, 31 ft], [0 m, 31 ft]]}\n")
        self.fine()
        self.assertEqual(self.under("Den"), ("110.0 ft\u00b2", 1, 0.7))
        self.assertIn("110.0 ft2", self.command("dxf")[1].splitlines())

    def test_a_floor_area_that_has_no_room_is_left_out(self):
        self.piece("table", "    width: 3.6 m\n    depth: 1.8 m\n")
        self.assertEqual(self.under("Kitchen"), ("12.00 m\u00b2", 1, 0.7))
        self.edit("structure.yml", "    depth: 1.8 m\n", "    depth: 2.3 m\n")
        self.fine()
        self.assertIsNone(self.under("Kitchen"))
        for name, width, depth, there in (("WC", 1, 1, True), ("WC", 1, 0.5, False), ("Corridor to the garage", 1, 1, False)):
            ring = ", ".join(f"[{x} m, {y} m]" for x, y in ((-2, 4), (width - 2, 4), (width - 2, 4 + depth), (-2, 4 + depth)))
            with self.edited("structure.yml", "\nrooms:\n", f"\nrooms:\n  - {{id: rm-closet, level: lv-1, name: {name}, outline: [{ring}]}}\n"):
                self.assertEqual(bool(self.under(name)), there, (name, width, depth))

    def test_wide_letters_count_as_wide(self):
        self.assertEqual([drawing.text_width(c * 4) for c in "MWmw"], [4] * 4)
        self.assertLessEqual(float(self.closet("WWW MMM", 1, 1).get("font-size")) * 6, 1000)

    def test_text_is_escaped_and_control_characters_dropped(self):
        self.edit("structure.yml", "name: Bedroom", 'name: "<script>&\\"\\x01"')
        self.fine()
        self.assertNotIn("<script>", self.svg())
        self.assertIn('<script>&"', [e.text for e in self.parsed().iter(f"{SVG}text")])

    def test_levels_must_be_named_when_there_are_several(self):
        self.add("levels", "id: lv-2, building: bld-main, elevation: 3 m")
        with self.assertRaisesRegex(drawing.DrawingError, r"name the level with --level \(lv-1, lv-2\)"):
            self.svg()
        self.assertIn("wall-n-01", self.svg(level="lv-1"))
        with self.assertRaisesRegex(drawing.DrawingError, "level lv-2 has nothing to draw"):
            self.svg(level="lv-2")
        with self.assertRaisesRegex(drawing.DrawingError, "no level"):
            self.svg(level="lv-9")

    def test_a_level_with_nothing_drawable_is_an_error_message(self):
        (self.house / "spec" / "structure.yml").write_text(
            "schema_version: 1\nbuildings:\n  - id: bld-main\n    name: B\nlevels:\n  - id: lv-1\n    building: bld-main\n    elevation: 0 m\n"
            "rooms:\n  - id: rm-kitchen\n    level: lv-1\n  - id: rm-office\n    level: lv-1\nzones:\n  - id: zn-kitchen-reno\n    rooms: [rm-kitchen]\n    purpose: work_area\n")
        (self.house / "spec" / "ceilings.yml").unlink()
        shutil.rmtree(self.house / "states")
        code, out, err = self.command("plan")
        self.assertEqual((code, out), (1, ""))
        self.assertIn("nothing to draw", err)


class RoomNames(unittest.TestCase):
    def name(self, text, outline, boxes=(), holes=()):
        """((left, top, right, bottom) that the name of a room covers, by the estimate of its width, its size, whether it is turned)."""
        view = SimpleNamespace(font=150, boxes=list(boxes), rooms={"rm-x": [outline, *holes]}, elements={"rm-x": ("rooms", {"name": text})})
        x, y, size, up = drawing.room_label("rm-x", view)[:4]
        return drawing.label_box(text, x, y, size, up), size, up

    def test_a_name_keeps_off_a_stair_beside_its_middle_however_far_it_must_step(self):
        ring = [(0, 0), (3400, 0), (3400, 7000), (0, 7000)]
        for stair in ((50, 1500, 950, 5500), (2450, 2500, 3350, 6900)):
            (left, top, right, bottom), size, _ = self.name("Living and dining room", ring, [stair])
            self.assertTrue(left < stair[2] and right > stair[0])  # it is long enough to reach the stair
            self.assertTrue(0 < top and bottom <= stair[1] or stair[3] <= top and bottom < 7000, (top, bottom))
            self.assertEqual(size, 150)
        self.assertEqual(self.name("Study", ring, [(50, 1500, 950, 5500)]), self.name("Study", ring))  # a short one stays in the middle

    def test_a_name_beside_a_stair_well_is_sized_for_the_floor_left_there(self):
        well = [(1000, 500), (3200, 500), (3200, 4500), (1000, 4500)]
        (left, top, right, bottom), size, up = self.name("Upstairs landing", [(0, 0), (4000, 0), (4000, 5000), (0, 5000)], holes=[well])
        self.assertTrue(up and size == 150 and 0 < left and right < 1000 and 0 < top and bottom < 5000)
        well = [(500, 200), (2700, 200), (2700, 1400), (500, 1400)]
        (left, _, right, _), size, _ = self.name("Library and reading corner", [(0, 0), (4000, 0), (4000, 1600), (0, 1600)], holes=[well])
        self.assertTrue(2700 < left and right < 4000 and size < 150, (left, right, size))

    def test_the_name_of_a_room_with_a_corner_stays_out_of_the_next_room(self):
        hallway = [(0, 0), (6000, 0), (6000, 1200), (1200, 1200), (1200, 5000), (0, 5000)]
        for boxes in ((), [(0, 1300, 1200, 4000)]):  # also when it steps off a piece
            for ring in (hallway, [(x, 5000 - y) for x, y in hallway][::-1]):
                (left, top, right, bottom), _, _ = self.name("Hallway", ring, boxes)
                self.assertTrue(0 < left and right < 1200 and 0 <= top and bottom <= 5000, (left, top, right, bottom))
        for corner in (1600, 1800):  # just beside the middle of the name, on either side
            ring = [(0, 0), (corner, 0), (corner, 2400), (3400, 2400), (3400, 4200), (0, 4200)]
            (_, top, right, _), _, _ = self.name("Hall", ring)
            self.assertTrue(top >= 2400 or right <= corner, (corner, top, right))

    def test_a_wall_a_little_off_square_holds_a_name_back_too(self):
        ring = [(0, 0), (3000, 0), (3000, 3100), (1400, 3100), (1402, 1400), (0, 1400)]
        (_, _, _, bottom), _, _ = self.name("Living room", ring, [(1900, 800, 2900, 1700)])
        self.assertLess(bottom, 1400)
        turned = [(12000, 0), (14719, 1268), (13029, 4893), (10310, 3625)]  # but a slanted wall is not a piece as wide as its slant
        (_, top, _, bottom), _, _ = self.name("Hobby room", turned)
        self.assertTrue(2200 < top and bottom < 2700, (top, bottom))


class Status(HouseCase):
    """What a future state adds and what it removes, told apart from what is there and stays."""

    def drawn(self, **kw):
        self.fine()
        return super().drawn(**kw)

    def corners(self, e):
        return set(points(e))

    def dashed(self, e):
        self.assertEqual((e.get("fill"), e.get("stroke")), ("none", plan.GONE))
        self.assertTrue(e.get("stroke-dasharray"))

    def test_a_wall_that_goes_is_a_dashed_outline_and_so_are_the_jambs_of_its_openings(self):
        self.state("op-i-passage", "wall-i-01")
        _, by_id = self.drawn()
        wall, passage = by_id["wall-i-01"], by_id["op-i-passage"]
        self.dashed(wall)
        self.assertEqual(self.corners(wall), {(3950, -50), (4050, -50), (4050, 3050), (3950, 3050)})  # the ends reach as far as a cap
        self.assertEqual(passage.get("class"), "opening passage demolish")
        self.assertEqual([self.corners(e) for e in passage], [{(3950, 1200), (4050, 1200)}, {(3950, 2200), (4050, 2200)}])
        for e in passage:
            self.dashed(e)
        self.assertEqual(by_id["wall-n-01"].get("stroke"), "#222")

    def test_the_old_wall_shows_in_the_opening_of_the_new_one(self):
        path = query.index(self.house)["wall-i-03"][1]["path"]
        self.state("wall-i-03", ("walls", f"id: wall-more, level: lv-1, thickness: 150 mm, height: 2.4 m, path: {str(path).replace(chr(39), '')}"),
                    ("openings", "id: op-more, wall: wall-more, form: passage, offset: 0.5 m, width: 3 m, head: 2.1 m"))
        root, by_id = self.drawn()
        order = [e.get("id") for e in root.iter()]
        self.assertLess(order.index("op-more"), order.index("wall-i-03"))  # the dashes are drawn over the gap

    def test_a_curved_wall_that_goes_follows_its_arc(self):
        self.state("op-bay-window", "wall-n-02")
        _, by_id = self.drawn()
        self.dashed(by_id["wall-n-02"])
        self.assertAlmostEqual(min(y for _, y in self.corners(by_id["wall-n-02"])), -470, delta=1)

    def test_a_new_wall_is_light_and_lies_under_the_old_one_it_replaces(self):
        self.state("wall-i-03", ("walls", "id: wall-thick, level: lv-1, thickness: 200 mm, height: 2.4 m, path: [[0 m, 3 m], [4 m, 3 m]]"),
                    ("walls", "id: wall-more, level: lv-1, thickness: 100 mm, height: 2.4 m, path: [[6 m, 3 m], [8.5 m, 3 m]]"),
                    ("openings", "id: op-more, wall: wall-more, form: door, offset: 1 m, width: 0.9 m, head: 2 m"))
        root, by_id = self.drawn()
        walls = [e for e in root if e.get("class") in ("wall new", "inside", "wall demolish", "wall")]
        self.assertEqual([e.get("class") for e in walls], ["wall new"] * 2 + ["inside"] * 2 + ["wall demolish"] + ["wall"] * 12)
        self.assertEqual({(e.get("stroke"), float(e.get("stroke-width")) < 200) for e in walls[2:4]}, {(plan.NEW_FILL, True)})
        self.assertEqual((by_id["wall-thick"].get("stroke"), by_id["wall-thick"].get("stroke-width")), (plan.NEW, "200"))
        self.assertEqual(by_id["op-more"].get("class"), "opening door new")
        self.assertEqual({e.get("stroke") for e in by_id["op-more"]}, {"#fff", plan.NEW})

    def test_a_window_that_goes_closes_and_shows_over_the_wider_one_that_replaces_it(self):
        self.state("op-n-window", ("openings", "id: op-n-wide, wall: wall-n-01, form: window, offset: 0.8 m, width: 1.9 m, sill: 1 m, head: 2 m"))
        root, by_id = self.drawn()
        old, new, closed = by_id["op-n-window"], by_id["op-n-wide"], next(e for e in root if e.get("class") == "closed")
        self.assertEqual([closed.get(k) for k in ("x1", "x2", "y1", "stroke-width")], ["1000", "2200", "0", "140"])
        self.assertEqual({e.get("stroke") for e in new}, {plan.NEW, plan.NEW_FILL})
        for e in old:
            self.dashed(e)
        self.assertEqual(self.corners(old[0]), {(1000, -70), (2200, -70), (2200, 70), (1000, 70)})
        order = list(root)
        self.assertLess(order.index(closed), order.index(new))
        self.assertLess(order.index(new), order.index(old))

    def test_a_window_that_goes_is_drawn_in_its_wall_as_it_was_when_the_state_moves_the_wall(self):
        self.state("op-n-window", {"op": "set", "id": "wall-n-01", "expect": {"path": [["0 m", "0 m"], ["4 m", "0 m"]]},
                                    "to": {"path": [["0 m", "0.2 m"], ["2 m", "0.2 m"]]}})  # too short for it now, and elsewhere
        root, by_id = self.drawn()
        self.assertEqual(self.corners(by_id["op-n-window"][0]), {(1000, -70), (2200, -70), (2200, 70), (1000, 70)})
        self.assertEqual([e for e in root if e.get("class") == "closed"], [])  # no wall closes where none is any more
        self.assertEqual(by_id["wall-n-01"].get("class"), "wall new")

    def test_what_a_state_resizes_or_moves_is_drawn_as_new_and_what_it_renames_is_not(self):
        self.state({"op": "set", "id": "op-n-window", "expect": {"width": "1.2 m"}, "to": {"width": "1.8 m"}},
                    {"op": "set", "id": "rm-kitchen", "expect": {"name": "Kitchen"}, "to": {"name": "Galley"}})
        _, by_id = self.drawn()
        self.assertEqual([by_id[e].get("class") for e in ("op-n-window", "rm-kitchen", "wall-n-01")], ["opening window new", "room", "wall"])

    def test_a_window_that_becomes_a_door_and_a_door_in_another_wall_are_drawn_as_new(self):
        self.state({"op": "set", "id": "op-s-window", "expect": {"form": "window", "sill": "0.9 m"}, "to": {"form": "door", "sill": None}},
                    {"op": "set", "id": "op-office-door", "expect": {"wall": "wall-w-02"}, "to": {"wall": "wall-n-03"}},
                    {"op": "set", "id": "wall-n-03", "expect": {"bounds": ["rm-office"]}, "to": {"bounds": None}})
        _, by_id = self.drawn()
        self.assertEqual([by_id[e].get("class") for e in ("op-s-window", "op-office-door", "wall-n-03")],
                         ["opening door new", "opening door new", "wall"])

    def test_what_moves_to_another_level_goes_from_the_one_and_is_new_on_the_other(self):
        self.edit("structure.yml", "furnishings:\n", "stairs:\nfurnishings:\n")
        self.add("levels", "id: lv-2, building: bld-main, name: Upper floor, elevation: 2.8 m")
        self.add("levels", "id: lv-3, building: bld-main, name: Attic, elevation: 5.6 m")
        self.add("rooms", "id: rm-up, level: lv-2, name: Up, outline: [[0 m, 0 m], [4 m, 0 m], [4 m, 3 m], [0 m, 3 m]]")
        self.add("rooms", "id: rm-den, level: lv-1, name: Den, outline: [[10 m, 0 m], [14 m, 0 m], [14 m, 3 m], [10 m, 3 m]]")
        self.add("walls", "id: wall-low, level: lv-1, thickness: 100 mm, height: 2.4 m, path: [[10 m, 0 m], [13 m, 0 m]]")
        self.add("openings", "id: op-low, wall: wall-low, form: window, offset: 1 m, width: 1 m, sill: 1 m, head: 2 m")
        self.add("openings", "id: op-old, wall: wall-low, form: passage, offset: 2.2 m, width: 0.5 m, head: 2 m")
        self.add("furnishings", "id: fur-chest, room: rm-kitchen, form: other, at: [1 m, 1.5 m], width: 0.5 m, depth: 0.4 m")
        self.add("stairs", "id: st-up, level: lv-1, to: lv-2, path: [[5 m, 2 m], [8 m, 2 m]], width: 0.8 m, risers: 16")

        def put(eid, **fields):
            return {"op": "set", "id": eid, "expect": {k: old for k, (old, _) in fields.items()}, "to": {k: new for k, (_, new) in fields.items()}}

        self.state("op-old", put("wall-low", level=("lv-1", "lv-2")), put("rm-den", level=("lv-1", "lv-2")), put("fur-chest", room=("rm-kitchen", "rm-up")),
                   put("st-up", to=("lv-2", "lv-3")))
        moved = {"wall-low": "wall", "op-low": "opening window", "rm-den": "room", "fur-chest": "furnishing other"}
        for level, mark, stairs, legend in (("lv-1", "demolish", "stairs up new", "to be demolished"), ("lv-2", "new", "stairs down demolish", "new or changed"),
                                            ("lv-3", None, "stairs down new", "new or changed")):
            with self.subTest(level):
                root, by_id = self.drawn(level=level)
                self.assertEqual({e: by_id[e].get("class") for e in moved if e in by_id}, {e: f"{what} {mark}" for e, what in moved.items()} if mark else {})
                self.assertEqual(by_id["st-up"].get("class"), stairs)
                self.assertEqual("op-old" in by_id, level == "lv-1")  # it goes from the wall where that was
                self.assertIn(legend, [t.text for t in root.iter(f"{SVG}text")])
                self.assertEqual("DEMOLISH" in self.command("dxf", state="t", level=level)[1].splitlines(), level != "lv-3")

    def test_a_door_that_goes_keeps_its_dashed_swing(self):
        self.state("op-office-door")
        _, by_id = self.drawn()
        for name in ("leaf", "swing"):
            part = next(e for e in by_id["op-office-door"] if e.get("class") == name)
            self.assertEqual(part.get("stroke"), plan.GONE)
            self.assertTrue(part.get("stroke-dasharray"))
        self.assertNotIn(plan.GONE, [e.get("stroke") for e in by_id["op-i-door"]])

    def test_stairs(self):
        self.add("levels", "id: lv-2, building: bld-main, elevation: 2.8 m")
        self.edit("structure.yml", "furnishings:\n", "stairs:\nfurnishings:\n")
        stair = "level: lv-1, to: lv-2, path: [[5 m, 2 m], [8 m, 2 m]], width: 0.8 m, risers: 16"  # all in the same place
        for name in ("old", "kept"):
            self.add("stairs", f"id: st-{name}, {stair}")
        self.state("st-old", ("stairs", f"id: st-new, {stair}"))
        for level, way in (("lv-1", "up"), ("lv-2", "down")):
            _, by_id = self.drawn(level=level)
            self.assertEqual([by_id[f"st-{n}"].get("class") for n in ("old", "new", "kept")],
                             [f"stairs {way} demolish", f"stairs {way} new", f"stairs {way}"])
            for e in by_id["st-old"]:
                self.assertEqual(e.get("stroke"), plan.GONE)
                self.assertTrue(e.get("stroke-dasharray"))
            self.assertEqual([e.text for e in by_id["st-old"].iter(f"{SVG}text")], [])  # it would run into that of the new one
            self.assertEqual({e.get("stroke") for e in by_id["st-new"].iter() if e.get("stroke")}, {plan.NEW})
            self.assertEqual({e.get("stroke") for e in by_id["st-kept"].iter() if e.get("stroke")}, {"#555", "#222"})

    def test_furniture_and_the_names_of_what_goes(self):
        self.edit("structure.yml", "    on: fur-desk\n", "")  # the lamp stays
        stool = ("furnishings", "id: fur-stool, room: rm-office, form: chair, at: [-1 m, 2.5 m], width: 0.4 m, depth: 0.4 m")
        self.state("fur-desk", stool)
        _, by_id = self.drawn()
        desk, chair = by_id["fur-desk"], by_id["fur-stool"]
        self.dashed(next(desk.iter(f"{SVG}polygon")))
        self.assertEqual(next(desk.iter(f"{SVG}text")).get("text-decoration"), "line-through")
        shape = next(chair.iter(f"{SVG}polygon"))
        self.assertEqual((shape.get("fill"), shape.get("stroke")), (plan.NEW_FILL, plan.NEW))
        kept = next(by_id["fur-shelving"].iter(f"{SVG}polygon"))
        self.assertGreater(float(shape.get("stroke-width")), 1.9 * float(kept.get("stroke-width")))  # told apart in grey too
        self.state("fur-desk", stool, ("furnishings", "id: fur-bench, room: rm-office, form: table, at: [-1.5 m, 0.5 m], width: 1.4 m, depth: 0.7 m"))
        root, by_id = self.drawn()
        self.assertEqual(list(by_id["fur-desk"].iter(f"{SVG}text")), [])  # the new table lies there, with a name of its own
        self.assertGreater(list(root).index(by_id["fur-desk"]), list(root).index(by_id["fur-bench"]))

    def test_furniture_of_unknown_size(self):
        self.add("furnishings", "id: fur-old, room: rm-living, form: other, at: [6 m, 3 m]")
        self.state("fur-old", ("furnishings", "id: fur-young, room: rm-living, form: other, at: [7 m, 3 m]"))
        _, by_id = self.drawn()
        self.dashed(by_id["fur-old"][0])
        self.assertEqual(by_id["fur-young"][0].get("fill"), plan.NEW)

    def test_the_name_of_a_new_room_keeps_off_the_one_it_takes_the_place_of(self):
        outline = "outline: [[10 m, 0 m], [14 m, 0 m], [14 m, 2.5 m], [10 m, 2.5 m]]"
        self.add("rooms", f"id: rm-shed, level: lv-1, name: Shed, {outline}")
        self.state("rm-shed", ("rooms", f"id: rm-great, level: lv-1, name: Great room, {outline}"))
        root, by_id = self.drawn()
        old, new = (next(t for t in root.iter(f"{SVG}text") if t.text == name) for name in ("Shed", "Great room"))
        self.assertEqual((old.get("text-decoration"), old.get("fill"), new.get("fill")), ("line-through", plan.GONE, plan.NEW))
        self.assertGreaterEqual(abs(float(old.get("y")) - float(new.get("y"))), float(old.get("font-size")))
        self.assertEqual([t.get("fill") for t in root.iter(f"{SVG}text") if t.text == "10.00 m\u00b2"], [plan.NEW])  # once
        self.assertEqual(by_id["rm-shed"].get("fill"), "none")
        self.assertLess(list(root).index(by_id["rm-great"]), list(root).index(by_id["rm-shed"]))  # else its floor would hide it

    def test_the_title_is_whole_on_the_page_of_a_narrow_level(self):
        self.add("levels", "id: lv-2, building: bld-main, name: Upper floor, elevation: 2.8 m")
        self.add("walls", "id: wall-up, level: lv-2, thickness: 100 mm, height: 2.4 m, path: [[0 m, 0 m], [4 m, 0 m], [4 m, 14 m], [0 m, 14 m]]")
        self.fine()
        for state in (None, "kitchen-renovation-2027"):
            root = ET.fromstring(plan.render(self.house, "Example cottage", KINDS, "lv-2", state))
            title = root.find(f"{SVG}text")
            left, _, width, _ = map(float, root.get("viewBox").split())
            self.assertIn("Upper floor", title.text)
            self.assertLess(float(title.get("x")) + drawing.text_width(title.text) * float(title.get("font-size")), left + width)

    def test_the_legend_names_only_what_the_level_holds_and_is_on_the_page(self):
        def legend():
            root, _ = self.drawn(level="lv-1")
            left, top, width, height = map(float, root.get("viewBox").split())
            found = [g for g in root if g.get("class") == "legend"]
            for t in (t for g in found for t in g.iter(f"{SVG}text")):
                self.assertLess(float(t.get("y")), top + height)
                self.assertLess(float(t.get("x")) + drawing.text_width(t.text) * float(root.get("font-size")), left + width)
            return [t.text for g in found for t in g.iter(f"{SVG}text")]

        self.add("levels", "id: lv-2, building: bld-main, elevation: 2.8 m")
        self.add("walls", "id: wall-up, level: lv-2, thickness: 100 mm, height: 2.4 m, path: [[0 m, 0 m], [4 m, 0 m]]")
        door = ("openings", "id: op-side-door, wall: wall-s-01, form: door, offset: 0.1 m, width: 0.8 m, head: 2 m")
        for ops, wanted in ((["wall-up"], []), (["wall-up", door], ["new or changed"]), (["wall-up", door, "fur-lamp"], ["new or changed", "to be demolished"])):
            self.state(*ops)
            self.assertEqual(legend(), wanted)  # never the other level's
