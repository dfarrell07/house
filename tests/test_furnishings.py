"""Furniture in a room (tools/house/furnishings.py) and its drawing."""

import unittest

from support import SVG, HouseCase

from tools.house import furnishings


class Checks(HouseCase):
    def test_the_fictional_office_is_valid(self):
        self.fine()

    def test_the_centre_must_be_in_the_room(self):
        self.edit("structure.yml", "at: [-1.5 m, 1.2 m]", "at: [1.5 m, 1.2 m]")
        self.has("fur-chair.at is outside the outline of rm-office")

    def test_a_centre_may_be_on_the_edge_within_a_millimetre(self):
        self.edit("structure.yml", "    width: 0.6 m\n    depth: 0.6 m\n", "")  # an unmeasured chair crosses no wall
        for at, why in (("0 m, 1.2 m", None), ("1 mm, 1.2 m", None), ("1.1 mm, 1.2 m", "outside the outline of rm-office"), ("0 m, 0 m", None)):
            with self.subTest(at=at), self.edited("structure.yml", "at: [-1.5 m, 1.2 m]", f"at: [{at}]"):
                self.one(f"fur-chair.at is {why}") if why else self.fine()

    def test_a_piece_may_touch_a_wall_face_but_not_cross_it(self):
        self.edit("structure.yml", "at: [-1.5 m, 0.48 m]", "at: [-1.5 m, 0.47 m]")  # back exactly on the face at y = 0.07
        self.fine()
        self.edit("structure.yml", "at: [-1.5 m, 0.47 m]", "at: [-1.5 m, 0.46 m]")
        self.has("fur-desk crosses the face of 'wall-n-03'")

    def in_the_wall(self, wall, piece, holder=""):
        """Whether a table that stands across the wall between kitchen and living room is refused, by the `status` of both."""
        path = self.house / "spec" / "structure.yml"
        before = path.read_text()
        self.edit("structure.yml", "  - id: wall-i-01\n", f"  - id: wall-i-01\n{f'    status: {wall}' if wall else ''}\n")
        self.edit("structure.yml", "    building: bld-main\n", f"    building: bld-main\n{holder}")
        self.edit("structure.yml", "furnishings:\n", "furnishings:\n  - {id: fur-table, room: rm-kitchen, form: table, at: [3.9 m, 0.6 m], "
                                                      f"width: 1 m, depth: 0.6 m{f', status: {piece}' if piece else ''}}}\n")
        found = self.problems()
        path.write_text(before)
        self.assertEqual([p for p in found if "fur-table crosses the face of 'wall-i-01'" not in p], [])
        return bool(found)

    def test_what_comes_may_stand_where_a_wall_goes_and_what_goes_where_a_wall_comes(self):
        free = {("demolish", "new"), ("demolish", "existing"), ("demolish", None), ("new", "demolish")}  # a kept table may move there too
        for wall in (None, "existing", "new", "demolish"):
            for piece in (None, "existing", "new", "demolish"):
                with self.subTest(wall=wall, piece=piece):
                    self.assertEqual(self.in_the_wall(wall, piece), (wall, piece) not in free)

    def test_a_wall_goes_with_its_level(self):
        self.assertFalse(self.in_the_wall(None, "new", holder="    status: demolish\n"))
        self.assertTrue(self.in_the_wall("existing", "new", holder="    status: demolish\n"))

    def test_a_level_that_names_itself_or_a_list_is_a_problem_not_a_hang(self):
        for extra in ("    level: lv-1\n", "    wall: wall-i-01\n"):
            self.edit("structure.yml", "    building: bld-main\n", f"    building: bld-main\n{extra}")
            self.has("lv-1: unknown field")
            self.edit("structure.yml", extra + "    order: 1\n", "    order: 1\n")
        self.edit("structure.yml", "    building: bld-main\n", "    building: [bld-main]\n")
        self.has("lv-1.building")

    def test_a_piece_to_be_demolished_may_be_left_behind_by_its_changed_room(self):
        self.edit("structure.yml", "outline: [[0 m, 0 m], [4 m, 0 m], [4 m, 3 m], [0 m, 3 m]]",
                  "outline: [[0 m, 0 m], [4 m, 0 m], [4 m, 3 m], [0 m, 3 m]]\n    holes: [[[2.5 m, 0.5 m], [3.5 m, 0.5 m], [3.5 m, 1.5 m], [2.5 m, 1.5 m]]]")
        self.edit("structure.yml", "    area: 12 m2\n", "")
        for at, height, why in (("[1 m, 4 m]", "1 m", "fur-old.at is outside the outline"), ("[3 m, 1 m]", "1 m", "fur-old.at is inside hole 1"),
                                ("[1 m, 1 m]", "2.6 m", "fur-old reaches 2.6 m")):
            with self.subTest(at=at):
                piece = f"  - {{id: fur-old, room: rm-kitchen, form: other, at: {at}, width: 1 m, depth: 1 m, height: {height}, status: new}}\n"
                self.edit("structure.yml", "furnishings:\n", "furnishings:\n" + piece)
                self.has(why)
                self.edit("structure.yml", piece, gone := piece.replace("new", "demolish"))
                self.fine()
                self.edit("structure.yml", gone, "")

    def test_the_turn_counts_at_a_wall(self):
        self.edit("structure.yml", "rotation: 270 deg", "rotation: 0 deg")  # 1.2 m wide now runs into the west wall
        self.has("fur-shelving crosses the face of 'wall-w-03'")

    def test_a_concave_outline_may_wrap_around_what_it_misses(self):
        # an L whose notch is at the north-west: its rectangle would cross both walls there, the outline does not
        ell = ("  - id: fur-desk-2\n    room: rm-office\n    form: desk\n    at: [-2.33 m, 0.67 m]\n    outline: "
               "[[0 m, -0.6 m], [0.6 m, -0.6 m], [0.6 m, 0.6 m], [-0.6 m, 0.6 m], [-0.6 m, 0 m], [0 m, 0 m]]\nproducts:")
        self.edit("structure.yml", "products:", ell)
        self.edit("structure.yml", "at: [-2.1 m, 0.3 m]", "at: [-1.5 m, 0.3 m]")
        self.assertEqual([p for p in self.problems() if "crosses" in p], [])
        self.edit("structure.yml", "at: [-2.33 m, 0.67 m]", "at: [-2.6 m, 0.67 m]")
        self.has("fur-desk-2 crosses the face of 'wall-w-03'")

    def test_an_outline_is_centred_and_matches_a_stated_size(self):
        self.edit("structure.yml", "    height: 1.1 m\n", "    height: 1.1 m\n    outline: [[0 m, 0 m], [0.6 m, 0 m], [0 m, 0.6 m]]\n")
        self.has("fur-chair.outline must be centred")
        self.edit("structure.yml", "[[0 m, 0 m], [0.6 m, 0 m], [0 m, 0.6 m]]", "[[-0.2 m, -0.3 m], [0.2 m, -0.3 m], [0 m, 0.3 m]]")
        self.has("fur-chair.outline and width differ")
        self.edit("structure.yml", "[[-0.2 m, -0.3 m], [0.2 m, -0.3 m], [0 m, 0.3 m]]", "[[-0.296 m, -0.3 m], [0.296 m, -0.3 m], [0 m, 0.3 m]]")
        self.fine()  # 0.592 m, where the width says 0.6 m

    def test_own_size_must_agree_with_the_product(self):
        self.edit("structure.yml", "    product: pd-desk-160\n", "    product: pd-desk-160\n    width: 1.4 m\n")
        self.has("fur-desk.width and its product pd-desk-160 differ")

    def test_a_measured_size_must_agree_with_the_product_too(self):
        reading = "id: ms-desk, of: fur-desk.width, tol: 1 cm, on: 2026-12-02"
        self.more("measurements", f"{reading}, value: 1.9 m")
        self.one("fur-desk.width is 1.6 m by its product pd-desk-160 but the latest measurement ms-desk reads 1.9 m ± 1 cm",
                 "give the piece its own `width`, or another product when more than 1 cm off")
        self.more("measurements", f"{reading}, value: 1.61 m")
        self.fine()
        self.more("measurements", f"{reading}, value: 1.9 m")
        self.edit("structure.yml", "    product: pd-desk-160\n", "    product: pd-desk-160\n    width: wide\n")
        self.one("fur-desk.width")  # a size with a problem of its own is not replaced by that of the product
        self.edit("structure.yml", "    product: pd-desk-160\n    width: wide\n", "")
        self.fine()  # nobody says how wide it is
        self.more("measurements", reading.replace("width", "height") + ", value: 30 cm")
        self.edit("structure.yml", "    on: fur-desk\n", "")
        self.edit("structure.yml", "    name: Desk\n", "    name: Desk\n    product: pd-desk-160\n")
        self.one("fur-desk.height is 750 mm by its product")
        self.edit("structure.yml", "    name: Desk\n", "    name: Desk\n    base: 1.6 m\n")
        self.fine()  # that of what hangs is without the cord, which the maker counts

    def test_device_is_a_dev_or_eq_element(self):
        self.edit("structure.yml", "    shelves: 4\n", "    shelves: 4\n    device: rm-office\n")
        self.has("is not a dev- or eq- element")

    def test_stacking(self):
        self.edit("structure.yml", "    on: fur-desk\n", "    on: fur-desk\n    base: 1 m\n")
        self.has("give `base` or `on`, not both")
        self.edit("structure.yml", "    base: 1 m\n", "")
        self.edit("structure.yml", "    product: pd-desk-160\n", "    product: pd-desk-160\n    on: fur-lamp\n")
        self.has("on loops back")

    def test_what_stays_does_not_stand_on_what_goes(self):
        self.edit("structure.yml", "  - id: fur-desk\n", "  - id: fur-desk\n    status: demolish\n")
        self.has("fur-lamp stands on 'fur-desk', which is to be demolished")
        self.edit("structure.yml", "  - id: fur-lamp\n", "  - id: fur-lamp\n    status: demolish\n")
        self.fine()

    def test_a_stacked_piece_is_in_the_same_room(self):
        self.edit("structure.yml", "    room: rm-office\n    form: lamp", "    room: rm-kitchen\n    form: lamp")
        self.has("fur-lamp.on: 'fur-desk' is in another room")

    def test_a_stacked_piece_is_over_the_one_below(self):
        self.edit("structure.yml", "at: [-2.1 m, 0.3 m]", "at: [-2.5 m, 2.6 m]")
        self.has("fur-lamp.at is not over 'fur-desk'")

    def test_the_outside_corner_of_a_bent_wall_is_wall(self):
        wall = {"path": [["0 m", "0 m"], ["1 m", "0 m"], ["1 m", "-1 m"]], "thickness": "140 mm"}
        piece = {"at": ["1.235 m", "0.235 m"], "width": "0.4 m", "depth": "0.4 m"}
        corners = furnishings.footprint(piece, {})
        self.assertTrue(any(furnishings._overlap_area(corners, box) > 1e-9 for box in furnishings._wall_boxes(wall)))
        straight = {**wall, "path": [["0 m", "0 m"], ["1 m", "0 m"]]}
        past_the_cap = furnishings.footprint({**piece, "at": ["1.3 m", "0.235 m"]}, {})
        self.assertFalse(any(furnishings._overlap_area(past_the_cap, box) > 1e-9 for box in furnishings._wall_boxes(straight)))
        self.assertTrue(any(furnishings._overlap_area(corners, box) > 1e-9 for box in furnishings._wall_boxes(straight)))

    def test_a_piece_round_a_short_wall_kilometres_from_the_origin_is_clear_of_it(self):
        wall = {"path": [["7999.6405 m", "7999.8247 m"], ["8000.3595 m", "8000.1753 m"]], "thickness": "0.14 m"}
        shape = (-1.5, -0.626), (1.5, -0.626), (1.5, 0.521), (0.505, 0.521), (0.505, -0.105), (-0.505, -0.105), (-0.505, 0.521), (-1.5, 0.521)
        piece = {"at": ["8000 m", "8000 m"], "rotation": "26 deg", "outline": [[f"{x} m", f"{y} m"] for x, y in shape]}  # 3 cm off at least
        for box in furnishings._wall_boxes(wall):
            self.assertLess(furnishings._overlap_area(furnishings.footprint(piece, {}), box), 1e-9)

    def test_wall_joins_follow_the_drawn_mitre_and_bevel(self):
        def covered(path, at):
            wall = {"path": [[f"{x} m", f"{y} m"] for x, y in path], "thickness": "140 mm"}
            x, y = at
            piece = [(x - 0.005, y - 0.005), (x + 0.005, y - 0.005), (x + 0.005, y + 0.005), (x - 0.005, y + 0.005)]
            return any(furnishings._overlap_area(piece, box) > 1e-9 for box in furnishings._wall_boxes(wall))

        sharp = [(0, 0), (1, 0), (0.5, -0.866)]  # a 120 degree turn: the mitre tip reaches well past the bend
        self.assertTrue(covered(sharp, (1.09, 0.05)))
        self.assertFalse(covered(sharp, (1.13, 0.09)))
        back = [(0, 0), (1, 0), (0, -0.1)]  # nearly doubling back: past the mitre limit, so bevelled
        self.assertFalse(covered(back, (1.3, 0.05)))
        square = [(0, 0), (1, 0), (1, 1), (0, 1), (0, 0)]
        for corner in ((-0.05, -0.05), (1.05, -0.05), (1.05, 1.05), (-0.05, 1.05)):
            self.assertTrue(covered(square, corner), corner)

    def test_height_of_the_underside_follows_the_piece_below(self):
        elements = {"fur-a": ("furnishings", {"height": "750 mm", "base": "1 mm"}),
                    "fur-b": ("furnishings", {"on": "fur-a", "height": "10 cm"}),
                    "fur-c": ("furnishings", {"on": "fur-b"})}
        self.assertAlmostEqual(furnishings.base(elements["fur-c"][1], elements), 0.851)

    def test_a_quarter_turn_is_clockwise_as_drawn(self):
        item = {"at": ["0 m", "0 m"], "rotation": "90 deg", "width": "2 m", "depth": "1 m"}
        first = furnishings.footprint(item, {})[0]  # the back left corner (-1, -0.5) goes to the back right
        self.assertEqual([round(v, 6) for v in first], [0.5, -1.0])


class Drawing(HouseCase):
    def parsed(self):
        return self.drawn()[0]

    def groups(self):
        return [g for g in self.parsed().iter(f"{SVG}g") if (g.get("class") or "").startswith("furnishing")]

    def test_pieces_are_drawn_in_stacking_order_and_turned(self):
        ids = [g.get("id") for g in self.groups()]
        self.assertEqual(ids, ["fur-chair", "fur-desk", "fur-shelving", "fur-lamp"])
        shelving = next(g for g in self.groups() if g.get("id") == "fur-shelving")
        self.assertEqual(shelving[0].get("transform"), "translate(-2720 1900) rotate(270)")
        self.assertEqual(shelving[0][0].get("points"), "-600,-200 600,-200 600,200 -600,200")

    def test_labels_do_not_hide_small_pieces_or_sit_on_furniture(self):
        lamp = next(g for g in self.groups() if g.get("id") == "fur-lamp")
        self.assertEqual([c.tag for c in lamp], [f"{SVG}g"])
        office = next(t for t in self.parsed().iter(f"{SVG}text") if t.text == "Office")
        self.assertGreater(float(office.get("y")), 1500)  # below the chair, not on it

    def label(self, turn, name="Storage shelves", size=("1.2 m", "0.4 m"), more=""):
        """The label of one piece in the middle of the living room, or None."""
        text = (self.house / "spec" / "structure.yml").read_text()
        piece = (f"  - {{id: fur-test, room: rm-living, form: table, name: {name}, at: [6.2 m, 2.5 m], width: {size[0]}, "
                 f"depth: {size[1]}, rotation: {turn} deg{more}}}\n")
        self.edit("structure.yml", "furnishings:\n", "furnishings:\n" + piece)
        self.fine()
        found = next(g for g in self.groups() if g.get("id") == "fur-test").find(f"{SVG}text")
        (self.house / "spec" / "structure.yml").write_text(text)
        return found

    def test_a_label_turns_and_shrinks_to_stay_on_its_piece(self):
        shelves = next(t for t in self.parsed().iter(f"{SVG}text") if t.text == "Storage shelves")  # 0.4 m wide, 1.2 m tall
        self.assertEqual(shelves.get("transform"), "translate(-2720 1900) rotate(-90)")
        size = float(shelves.get("font-size"))
        self.assertLess(size * len("Storage shelves") * 0.55, 1200)
        self.assertGreater(size, 110)
        for turn, up in ((0, False), (90, True), (180, False), (270, True)):
            self.assertEqual("rotate(-90)" in (self.label(turn).get("transform") or ""), up, turn)
            self.assertEqual(self.label(turn).get("font-size"), shelves.get("font-size"))

    def test_a_label_that_cannot_stay_on_its_piece_is_left_out(self):
        self.assertIsNone(self.label(45))
        self.assertIsNone(self.label(0, size=("0.6 m", "0.6 m")))
        self.assertIsNotNone(self.label(0, name="Desk", size=("0.6 m", "0.6 m")))
        self.assertIsNotNone(self.label(45, size=("2.5 m", "1.6 m")))

    def test_a_round_piece_takes_the_same_label_at_every_turn(self):
        sizes = {self.label(turn, "Round table", ("0.9 m", "0.9 m"), ", shape: round").get("font-size") for turn in (0, 30, 45, 90)}
        self.assertEqual(len(sizes), 1)
        self.assertLess(float(sizes.pop()) * len("Round table") * 0.55, 900)

    def test_a_piece_is_drawn_over_the_one_it_stands_on_even_without_its_height(self):
        self.edit("structure.yml", "    height: 1.8 m\n    shelves: 4\n",
                  "    shelves: 4\n  - id: fur-appliance\n    room: rm-office\n    form: appliance\n"
                  "    at: [-2.72 m, 1.9 m]\n    on: fur-shelving\n    width: 0.2 m\n    depth: 0.2 m\n")
        ids = [g.get("id") for g in self.groups()]
        self.assertLess(ids.index("fur-shelving"), ids.index("fur-appliance"))

    def test_an_unmeasured_piece_is_a_marker(self):
        self.edit("structure.yml", "    width: 0.6 m\n    depth: 0.6 m\n", "")
        chair = next(g for g in self.groups() if g.get("id") == "fur-chair")
        self.assertEqual([c.tag for c in chair], [f"{SVG}polygon", f"{SVG}text"])
        self.edit("structure.yml", "    form: chair\n", "    form: chair\n    name: A chair with a very long name\n")
        chair = next(g for g in self.groups() if g.get("id") == "fur-chair")
        self.assertEqual(chair[1].text, "A chair with a very long name")


if __name__ == "__main__":
    unittest.main()
