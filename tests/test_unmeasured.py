"""The list of what nobody has measured yet (tools/house/unmeasured.py)."""

import unittest

from support import KINDS, HouseCase

from tools.house import unmeasured


class Unmeasured(HouseCase):
    def lines(self):
        self.fine()
        return [tuple(line.split("\t")) for line in unmeasured.render(self.house, KINDS).splitlines()]

    def test_a_house_that_is_all_measured_has_none(self):
        self.assertEqual(self.lines(), [])

    def test_each_kind_names_what_it_lacks_and_where_it_is(self):
        self.more("rooms", "id: rm-den, level: lv-1", "id: rm-hall, level: lv-1, height: 8 ft, area: 4 m2")
        self.more("walls", "id: wall-x, level: lv-1, thickness: 0.1 m, height: 2.4 m",
                  "id: wall-loft, level: lv-1-loft, thickness: 0.1 m, height: 2.4 m",
                  "id: wall-new, level: lv-1, thickness: 0.1 m, height: 2.4 m, status: new",
                  "id: wall-old, level: lv-1, thickness: 0.1 m, height: 2.4 m, status: demolish")
        self.more("openings", *(f"id: op-{form}, wall: wall-x, form: {form}, offset: {at} m, width: 1 m, head: 2 m"
                                for at, form in enumerate(("door", "window", "passage"))),
                  "id: op-new, wall: wall-new, form: window, offset: 0 m, width: 1 m, head: 2 m")
        self.more("roofs", "id: roof-flat, level: lv-1, form: flat", "id: roof-hip, level: lv-1, form: hip, ridge: 5 m, pitch: 30 deg")
        self.more("slabs", "id: slab-x, level: lv-1")
        self.more("ceilings", "id: ceil-den, room: rm-den, form: flat, height: 2 m")
        self.more("products", "id: pd-x, maker: Example, model: X, width: 1 m, height: 1 m")
        self.more("stairs", "id: st-x, level: lv-1, to: lv-2, path: [[0 m, 9 m], [3 m, 9 m]], width: 1 m, risers: 14")
        self.more("levels", "id: lv-1-loft, building: bld-main, elevation: 2.6 m", "id: lv-2, building: bld-main, elevation: 2.7 m")
        self.more("posts", "id: post-x, level: lv-1, at: [9 m, 9 m], width: 0.1 m, top: 0 m", "id: post-y, level: lv-1, form: pile")
        self.more("beams", "id: beam-x, level: lv-1, spacing: 0.4 m")
        self.more("braces", "id: brace-x, level: lv-1, path: [[9 m, 9 m], [9.5 m, 9 m]]")
        self.more("furnishings", "id: fur-den, room: rm-den, form: other, at: [0 m, 0 m], product: pd-x",
                  "id: fur-kitchen, room: rm-kitchen, form: rug, at: [2 m, 1.5 m], outline: [[-0.2 m, -0.2 m], [0.2 m, -0.2 m], [0 m, 0.2 m]]")
        self.assertEqual(self.lines(), [
            ("lv-1/beam-x", "path, top, width, height, on, count"),
            ("lv-1/brace-x", "heights, width, depth, ties"),
            ("lv-1/post-x", "depth, on, ground"),
            ("lv-1/post-y", "at, top, width, depth, base, ground"),
            ("lv-1/rm-den", "outline, height"),
            ("lv-1/rm-den/ceil-den", "thickness"),  # its outline is that of the room
            ("lv-1/rm-den/fur-den", "depth"),
            ("lv-1/rm-hall", "outline"),
            ("lv-1/rm-kitchen/fur-kitchen", "height"),
            ("lv-1/roof-flat", "outline, eaves, thickness"),
            ("lv-1/roof-hip", "outline, thickness"),
            ("lv-1/slab-x", "outline, thickness"),
            ("lv-1/wall-old", "path"),
            ("lv-1/wall-x", "path"),
            ("lv-1/wall-x/op-door", "hinge, swing"),
            ("lv-1/wall-x/op-window", "sill"),
            ("lv-1-loft/wall-loft", "path"),
        ])

    def test_a_reading_that_the_element_lacks_is_not_to_be_measured_again(self):
        self.edit("structure.yml", "    sill: 0.9 m\n    head: 2.1 m\n  - id: op-front-door\n", "    head: 2.1 m\n  - id: op-front-door\n")
        self.more("roofs", "id: roof-x, level: lv-1, form: hip, outline: [[0 m, 0 m], [4 m, 0 m], [4 m, 3 m], [0 m, 3 m]]")
        self.more("products", "id: pd-x, maker: Example, model: X, width: 1 m, depth: 1 m")
        self.more("furnishings", "id: fur-x, room: rm-kitchen, form: rug, at: [2 m, 1.5 m], product: pd-x")
        readings = [f"id: ms-{i}, of: {of}, value: {value}, tol: 5 mm, on: 2026-12-01, method: tape" for i, (of, value) in enumerate((
            ("op-n-window.sill", "0.9 m"), ("op-n-window.width", "1.2 m"), ("roof-x.eaves", "2.6 m"), ("roof-x.ridge", "4 m"), ("pd-x.height", "1 cm")))]
        self.more("measurements", *readings)
        self.assertEqual(self.lines(), [("lv-1/rm-kitchen/fur-x", "height (measured)"),
                                        ("lv-1/roof-x", "eaves (measured), pitch (measured), thickness"),
                                        ("lv-1/wall-n-01/op-n-window", "sill (measured)")])
        self.more("measurements", readings[0].replace("tape", "estimate"))
        self.assertIn(("lv-1/wall-n-01/op-n-window", "sill"), self.lines())

    def test_the_command_reads_a_future_state(self):
        change = self.house / "states" / "kitchen-reno" / "changes" / "cs-kitchen-layout.yml"
        change.write_text(change.read_text().replace("to: {width: 1.8 m, sill: 1.05 m}", "to: {width: 1.8 m, sill: null}"))
        self.assertEqual(self.command("unmeasured"), (0, "", ""))
        self.assertEqual(self.command("unmeasured", state="kitchen-reno"), (0, "lv-1/wall-n-01/op-n-window\tsill\n", ""))


if __name__ == "__main__":
    unittest.main()
