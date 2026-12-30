"""Supports: posts, beams, braces and what each part of the structure stands on: the links that fit, the spans, and the solids."""

import math
import random
import unittest

from support import KINDS, ROOT, HouseCase
from test_gltf import Model
from test_ifc import Building

from tools.house import export, frame, gltf, ifc, links, quantities, query

PAD = "[[19.8 m, {y0} m], [20.2 m, {y0} m], [20.2 m, {y1} m], [19.8 m, {y1} m]]"
FLOOR = "[[19 m, 0 m], [25 m, 0 m], [25 m, 8 m], [19 m, 8 m]]"


class SupportCase(HouseCase):
    """Beside the example house `beam-t`, 6 m along y over three posts 2.9 m apart that begin 1 m below the floor."""

    BEAM = {"id": "beam-t", "level": "lv-1", "path": "[[20 m, 0 m], [20 m, 6 m]]", "width": "0.1 m", "height": "0.2 m", "top": "0 m",
            "on": "[post-a, post-b, post-c]"}

    def build(self, *beams, posts=None, **fields):
        """`beam-t` with other fields, None for one left out, more beams, and other fields for the posts."""
        given = {**self.BEAM, **fields}
        self.more("beams", ", ".join(f"{k}: {v}" for k, v in given.items() if v is not None), *beams)
        self.more("posts", *(", ".join(f"{k}: {v}" for k, v in {
            "id": f"post-{name}", "level": "lv-1", "at": f"[20 m, {y} m]", "width": "0.2 m", "depth": "0.2 m", "top": "-0.2 m",
            "base": "-1 m", **(posts or {}).get(name, {})}.items() if v is not None) for name, y in (("a", 0.1), ("b", 3), ("c", 5.9))))

    def shown(self, eid="beam-t"):
        """What `show` adds under the links to an element."""
        text = query.show(self.house, KINDS, eid).splitlines()
        return text[1 + next(i for i, line in enumerate(text) if line.startswith("referenced by")):]

    def derived(self, eid="beam-t"):
        self.fine()
        found = export.build(self.house, KINDS)["derived"].get(eid, {})
        return {k: found[k]["si"] for k in ("length", "free", "clear_span", "overhang", "angle", "clear_height") if k in found}


class Links(SupportCase):
    def test_all_that_can_be_carried_may_be_on_what_carries(self):
        self.build("id: beam-over, level: lv-1, path: [[19 m, 1 m], [21 m, 1 m]], width: 0.1 m, height: 0.1 m, top: 0.1 m, on: [beam-t]")
        self.more("slabs", f"id: slab-t, level: lv-1, form: floor, outline: {FLOOR}, top: 0.12 m, thickness: 20 mm, on: [beam-over, beam-t]")
        self.more("walls", "id: wall-t, level: lv-1, path: [[20 m, 0 m], [20 m, 6 m]], thickness: 0.1 m, height: 2.4 m, on: [slab-t]")
        self.more("roofs", f"id: roof-t, level: lv-1, form: flat, outline: {FLOOR}, eaves: 2.4 m, thickness: 0.2 m, on: [wall-t]")
        self.fine()
        self.assertEqual(self.shown("roof-t")[-2:],
                         ["rests on: wall-t; and through that maybe: slab-t, beam-over, beam-t, post-a, post-b, post-c",
                          "nothing says what carries post-a, post-b, post-c"])

    def test_a_link_to_what_carries_nothing_is_refused(self):
        for wrong in ("rm-living", "roof-main", "fur-desk", "lv-1"):
            self.build(on=f"[post-a, {wrong}]")
            self.one(f"beam-t.on[1]: '{wrong}' is not a beam-, post-, slab- or wall- id")

    def test_a_post_right_under_a_beam_that_does_not_name_it_is_told(self):
        """Not one that stands beside the beam, ends well below it or carries it through another."""
        other = "id: beam-u, level: lv-1, path: [[{0} m, 3 m], [{0} m, 6 m]], width: 0.1 m, height: 0.2 m, top: {1} m, on: [{2}]"
        for x, top, on, told in ((20.1, 0, "post-c", True), (20.1, 0, "post-b", False), (20.1, 0, "beam-t", False), (20.1, 0.04, "post-c", True),
                                 (20.1, -0.012, "post-c", True), (20.1, 0.1, "post-c", False), (20.1, -0.1, "post-c", False),
                                 (20.15, 0, "post-c", False), (20.145, 0, "post-c", False), (20.13, 0, "post-c", True)):
            with self.subTest(x=x, top=top, on=on):
                self.build(other.format(x, top, on))
                self.assertEqual(any("right under beam-u" in line for line in self.shown("post-b")), told)
                self.assertEqual(any("right over post-b" in line for line in self.shown("beam-u")), told)
                self.assertEqual("post-b" in frame.build(self.house, KINDS)["touches_without_a_link"], told)
        self.build(other.format(20.1, 0, "post-c"))
        self.assertIn("right over post-b, which its `on` does not name: add each that carries this", self.shown("beam-u"))
        self.assertIn("right under beam-u, whose `on` does not name it: add it there if it carries that", self.shown("post-b"))
        self.build(other.format(20.1, 0, "post-c"), other.format(19.9, 0, "post-c").replace("-u", "-v"))  # a line each, for `make state-diff`
        self.assertEqual(len([line for line in self.shown("post-b") if line.startswith("right under")]), 2)
        self.build(other.format(20.1, 0, "post-c") + ", status: new", posts={"b": {"status": "demolish"}}, on="[post-a, post-c]")
        self.assertFalse([line for line in self.shown("post-b") if "right under" in line])
        self.build(path="[[20 m, 3.09 m], [20 m, 6 m]]", on="[post-c]")  # it ends 1 cm over the edge of the post, and there is room for error
        self.assertFalse([line for line in self.shown() if "right over" in line])
        self.build(path="[[19 m, 0 m], [19 m, 6 m]]", spacing="0.5 m", count="4", on="[post-c]")  # the third of a row is over all three
        self.assertIn("right over post-a, post-b, which its `on` does not name: add each that carries this", self.shown())

    def test_a_beam_right_under_another_that_does_not_name_it_is_told(self):
        """Here a girder under a row of joists. Not what lies beside them, at a clear gap, in another building, or hangs from them."""
        self.add("buildings", "id: bld-shed, name: Shed")
        self.add("levels", "id: lv-s, building: bld-shed, order: 1, elevation: 0 m")
        joists = {"id": "beam-j", "level": "lv-1", "path": "[[19 m, 2 m], [21 m, 2 m]]", "spacing": "0.4 m", "count": "5", "width": "40 mm",
                  "height": "0.15 m", "top": "0.15 m", "on": "[post-a]"}
        for name, told, fields, girder in (
                ("on it", True, {}, {}), ("named", False, {"on": "[beam-t]"}, {}), ("read 4 cm too high", True, {"top": "0.19 m"}, {}),
                ("only the last of the row", True, {"path": "[[19 m, 7.5 m], [21 m, 7.5 m]]"}, {}), ("nobody counted them", True, {"count": None}, {}),
                ("a clear gap", False, {"top": "0.21 m"}, {}), ("in hangers", False, {"top": "0 m", "path": "[[20.05 m, 2 m], [22 m, 2 m]]"}, {}),
                ("in hangers, drawn to the middle", False, {"top": "0 m", "path": "[[20 m, 2 m], [22 m, 2 m]]"}, {}),
                ("thin and in hangers", False, {"height": "40 mm", "top": "0 m", "path": "[[20 m, 2 m], [22 m, 2 m]]"}, {}),
                ("ends on the edge", False, {"path": "[[20.045 m, 2 m], [22 m, 2 m]]"}, {}),
                ("doubled", False, {"path": "[[20.07 m, 0 m], [20.07 m, 6 m]]", "count": None, "spacing": None, "top": "0 m"}, {}),
                ("another building", False, {"level": "lv-s", "on": None}, {}), ("not there together", False, {"status": "new"}, {"status": "demolish"}),
                ("hangs from them", False, {}, {"on": "[post-a, post-b, post-c, beam-j]"})):
            with self.subTest(name):
                self.build(", ".join(f"{k}: {v}" for k, v in {**joists, **fields}.items() if v is not None), **girder)
                found = [line for eid in ("beam-j", "beam-t") for line in self.shown(eid) if line.startswith("right ")]
                self.assertEqual(found, told * ["right over beam-t, which its `on` does not name: add each that carries this",
                                                "right under beam-j, whose `on` does not name it: add it there if it carries that"])
                touches = frame.build(self.house, KINDS)["touches_without_a_link"]
                self.assertEqual({k: v for k, v in touches.items() if k == "beam-t"}, {"beam-t": ["beam-j"]} if told else {})

    def test_a_link_elsewhere_is_refused(self):
        self.build(posts={"b": {"at": "[20.19 m, 3 m]"}})  # 4 cm from the face of the beam
        self.fine()
        self.build(posts={"b": {"at": "[20.25 m, 3 m]"}})  # 10 cm
        self.one("beam-t.on: post-b is nowhere near it on the plan")
        self.build(posts={"b": {"at": "[20.25 m, 3 m]", "width": None}})  # how wide it is could explain it
        self.fine()
        self.build(posts={"b": {"at": "[20.5 m, 3 m]", "width": None}})
        self.one("beam-t.on: post-b is nowhere near it on the plan")
        self.build(on="[post-a, wall-n-01]")
        self.one("beam-t.on: wall-n-01 is nowhere near it")
        self.build(on="[post-a, post-c]", posts={"b": {"on": "[slab-ground]", "base": None, "top": "0.5 m"}})
        self.one("post-b.on: slab-ground is nowhere near it")
        self.more("slabs", f"id: slab-t, level: lv-1, form: floor, outline: {FLOOR}, on: [slab-u]",
                  f"id: slab-u, level: lv-1, form: floor, outline: {FLOOR.replace('19 m', '18 m').replace('25 m', '18.97 m')}")
        self.build()
        self.fine()  # edge to edge, 3 cm apart

    def test_a_row_that_nobody_counted_is_not_taken_for_one_beam(self):
        self.build("id: beam-j, level: lv-1, path: [[21 m, 0 m], [21 m, 4 m]], spacing: 0.4 m, width: 40 mm",
                   "id: beam-k, level: lv-1, path: [[20 m, 1 m], [26 m, 1 m]], width: 40 mm, on: [beam-t, beam-j]")
        self.more("walls", "id: wall-t, level: lv-1, path: [[25 m, 0 m], [25 m, 4 m]], thickness: 0.1 m, height: 1 m, on: [beam-j]")
        self.fine()
        self.assertEqual(self.derived("beam-k"), {"length": 6})

    def test_a_link_between_heights_far_apart_is_refused_and_a_gap_shown(self):
        for top, words in (("-0.36 m", "post-b is 0.16 m below it"), ("0.16 m", None), ("-0.34 m", None)):
            with self.subTest(top):
                self.build(posts={"b": {"top": top}})
                self.one(f"beam-t.on: {words}") if words else self.fine()
        self.assertIn("0.14 m above post-b, which carries it", self.shown())
        self.build(posts={"b": {"top": "-0.2 m"}})
        self.assertFalse([line for line in self.shown() if "which carries it" in line])
        self.build(top="-0.3 m", posts=dict.fromkeys("abc", {"top": "0.5 m", "base": "-0.1 m"}))  # the posts begin over the beam
        self.assertEqual([p.split(": ", 1)[1] for p in self.problems()],
                         [f"beam-t.on: post-{n} is 0.20 m above it: correct a height, or name what is between them" for n in "abc"])

    def test_a_wall_may_go_down_to_its_footing(self):
        self.more("walls", "id: wall-t, level: lv-1, path: [[20 m, 0 m], [20 m, 6 m]], thickness: 0.1 m, height: 1 m, on: [slab-t]")
        self.more("slabs", f"id: slab-t, level: lv-1, form: footing, top: -0.3 m, outline: {FLOOR}")
        self.fine()
        self.assertIn("0.30 m above slab-t, which carries it", self.shown("wall-t"))
        self.edit("slabs-more.yml", "top: -0.3 m", "top: 0.3 m")
        self.edit("walls-more.yml", "height: 1 m", "height: 0.1 m")
        self.fine()  # its underside is not known

    def test_heights_count_from_the_level_of_each(self):
        self.add("levels", "id: lv-2, building: bld-main, order: 2, elevation: 2.7 m")
        self.build(level="lv-2", top="-2.7 m")
        self.fine()
        self.assertFalse([line for line in self.shown() if "which carries it" in line])
        self.edit("structure.yml", "buildings:\n", "buildings:\n  - {id: bld-2, name: Shed}\n")
        self.edit("structure.yml", "id: lv-2, building: bld-main", "id: lv-2, building: bld-2")
        self.build(level="lv-2", path="[[0 m, 0 m], [0 m, 6 m]]")  # another building may be drawn in another frame
        self.fine()

    def test_a_circle_is_reported_once(self):
        beam = "id: beam-{0}, level: lv-1, on: [beam-{1}]"
        self.build(beam.format("u", "v"), beam.format("v", "u"), beam.format("w", "u"), on="[beam-w]")
        self.one("beam-u.on loops back through beam-u -> beam-v -> beam-u")
        self.build(on="[beam-t]")
        self.one("beam-t.on loops back through beam-t -> beam-t")
        self.build("id: beam-u, level: lv-1, on: [beam-t, post-b]", on="[post-a, beam-u]")  # though each has a way down of its own
        self.one("beam-t.on loops back through beam-t -> beam-u -> beam-t")
        self.assertIn("carries: beam-u", self.shown())

    def test_what_stays_is_not_on_what_goes(self):
        self.build(posts={"b": {"status": "demolish"}})
        self.one("beam-t.on: 'post-b' is to be demolished")
        self.build(on="[post-a, post-c]", posts={"b": {"status": "demolish"}})
        self.assertAlmostEqual(self.derived()["clear_span"], 5.6)

    def test_a_footing_may_stand_on_piles(self):
        self.build(posts={"b": {"form": "pile", "base": None, "ground": "0 m"}})
        self.more("slabs", f"id: slab-t, level: lv-1, form: footing, outline: {FLOOR}, top: 0.1 m, thickness: 0.3 m, on: [post-b]")
        self.fine()
        self.assertEqual(self.shown("slab-t"), ["48.0 m2, 14.40 m3", "rests on: post-b"])

    def test_a_roof_is_held_against_what_is_under_it_there(self):
        roof = f"id: roof-t, level: lv-1, form: gable, low_side: 4, outline: {FLOOR}, eaves: 2.4 m, ridge: 4 m, overhang: 1 m, on: [beam-t]"
        self.more("roofs", roof)
        for path, top, words in (("[[22 m, 0 m], [22 m, 8 m]]", "4 m", None), ("[[22 m, 0 m], [22 m, 8 m]]", "2.4 m", "is 1.57 m below it"),
                                 ("[[18.5 m, 0 m], [18.5 m, 8 m]]", "2.1 m", None), ("[[17.5 m, 0 m], [17.5 m, 8 m]]", "2.1 m", "is nowhere near it"),
                                 ("[[19 m, 0 m], [19 m, 8 m]]", "3.9 m", "is 0.27 m above it")):
            self.build(path=path, top=top, on=None, posts=dict.fromkeys("abc", {"top": None, "base": None}))
            self.one(f"roof-t.on: beam-t {words}") if words else self.fine()

    def test_a_wall_is_held_against_what_it_stands_on(self):
        self.build()
        for elevation, words in (("0.1 m", None), ("0.2 m", "beam-t is 0.20 m below it")):
            self.more("levels", f"id: lv-t, building: bld-main, elevation: {elevation}")
            self.more("walls", "id: wall-t, level: lv-t, path: [[20 m, 0 m], [20 m, 6 m]], thickness: 0.1 m, height: 2.4 m, on: [beam-t]")
            self.one(f"wall-t.on: {words}") if words else self.fine()


class Sizes(SupportCase):
    def test_sizes_that_exclude_each_other_are_refused(self):
        for fields, words in (({"path": "[[20 m, 0 m], [20 m, 3 m], [20 m, 6 m]]"}, "beam-t.path goes round a corner"),
                              ({"path": "[[20 m, 0 m], [20.0000001 m, 0 m]]"}, "beam-t.path is less than 1 mm long"),
                              ({"count": "3"}, "beam-t.count goes with a `spacing`"),
                              ({"spacing": "0.05 m", "count": "3"}, "beam-t.spacing is less than its `width`"),
                              ({"posts": {"b": {"top": "-1 m"}}, "on": "[post-a, post-c]"}, "post-b.top is not above its `base`"),
                              ({"posts": {"b": {"on": "[slab-ground]"}}}, "post-b has both `on` and `base`"),
                              ({"posts": {"b": {"on": "[slab-ground]", "base": None}}}, "post-b.top is not above what it stands on")):
            with self.subTest(words):
                self.build(**fields)
                self.has(words)

    def test_anything_but_the_level_may_be_left_out(self):
        for key in ("path", "width", "height", "top", "on"):
            self.build(**{key: None})
            self.fine()
            self.assertEqual(self.shown()[-1], f"not measured: {key}")
        for key in ("at", "width", "depth", "top"):
            self.build(posts={"b": {key: None}})
            self.fine()
            self.assertEqual(self.shown("post-b")[-1], f"not measured: {key}")
        for fields, missing in (({}, "on"), ({"form": "post"}, "on"), ({"form": "pile"}, "base")):
            self.build(posts={"b": {"base": None, **fields}})
            self.assertEqual(self.shown("post-b")[-1], f"not measured: {missing}")
        self.build(spacing="0.4 m")
        self.fine()
        self.assertEqual((self.shown()[0], self.shown()[-1]), ("6.00 m long, longest clear span 2.70 m, longest overhang 0.00 m", "not measured: count"))
        self.more("posts", "id: post-t, level: lv-1")
        self.more("beams", "id: beam-t, level: lv-1")
        self.fine()
        gltf.render(self.house, KINDS)
        ifc.render(self.house, KINDS)
        for table in ("posts", "beams"):
            quantities.render(self.house, KINDS, table)

    def test_a_malformed_field_is_reported_once(self):
        for fields in ({"path": "[[20 m, 0 m]]"}, {"width": "wide"}, {"top": "low"}, {"on": "post-a"}, {"on": "[post-x]"}, {"level": "lv-9"},
                       {"on": "[post-a, post-a]"}, {"height": "0 m"}, {"spacing": "0 m", "count": "2"}, {"spacing": "1 m", "count": "1"},
                       {"spacing": "1 m", "count": "300000000"}, {"width": f"1{'0' * 400} m"}):
            with self.subTest(fields):
                self.build(**fields)
                self.one("beam-t")
                self.shown()
        for fields in ({"at": "here"}, {"top": "high"}, {"on": "slab-ground", "base": None}, {"shape": "oval"}, {"base": "deep"}, {"outline": "round"}):
            with self.subTest(fields):
                self.build(posts={"b": fields})
                self.one("post-b")
                self.shown("post-b")

    def test_a_post_begins_on_what_it_stands_on(self):
        self.more("slabs", f"id: slab-pad, level: lv-1, form: footing, outline: {PAD.format(y0=2.8, y1=3.2)}, top: -0.9 m, thickness: 0.3 m")
        self.build(posts={"b": {"on": "[slab-pad]", "base": None, "ground": "-0.5 m"}, "c": {"ground": "-0.6 m", "form": "pile"}})
        self.close(self.derived("post-b").values(), (0.7, 0.3))
        self.assertEqual(self.shown("post-b"), ["0.70 m long, 0.30 m above the ground", "rests on: slab-pad", "carries: beam-t",
                                                "without it beam-t has a clear span of 5.60 m there"])
        self.assertEqual(self.shown("post-c")[0], "0.80 m long, 0.40 m above the ground")
        self.assertNotIn("nothing says what carries post-c", self.shown("post-c"))  # a pile
        self.build(posts={"a": {"ground": "-1 m"}})
        self.assertIn("nothing says what carries post-a", self.shown("post-a"))  # it stands on the ground, on nothing that is written
        self.close(self.derived("post-a").values(), (0.8, 0.8))
        for base, ground, free in ((None, "-2.5 m", 2.3), ("-1 m", "0 m", 0), ("-1 m", "-1.5 m", 0.8)):  # a pile, one under the ground, a stub
            self.build(posts={"a": {"base": base, "ground": ground}})
            self.assertAlmostEqual(self.derived("post-a")["free"], free)


class Spans(SupportCase):
    def test_the_clear_stretches_between_and_past_the_supports(self):
        self.build()
        self.close(self.derived().values(), (6, 2.7, 0))
        self.build(on="[post-a, post-b]")
        self.close(self.derived().values(), (6, 2.7, 2.9))
        self.build(on="[post-b]")  # one place does not hold it
        self.close(self.derived().values(), (6,))
        self.assertIn("rests on fewer than two places of what it is on", self.shown())
        self.build(posts={"b": {"at": None}})  # nobody knows how far it is from there to the others
        self.close(self.derived().values(), (6,))
        self.assertFalse([line for line in self.shown() if "fewer" in line])
        self.assertEqual(self.shown("post-a")[-1], "without it beam-t is left on post-b, post-c")
        self.build(on=None)
        self.close(self.derived().values(), (6,))

    def test_of_a_row_the_worst_one_counts(self):
        beams = [f"id: beam-{n}, level: lv-1, path: {path}, width: 0.2 m, height: 0.2 m, top: 0 m" for n, path in
                 (("u", "[[19 m, 0.1 m], [23 m, 0.1 m]]"), ("v", "[[19 m, 5 m], [21.4 m, 5 m]]"), ("w", "[[21.5 m, 3 m], [23 m, 3 m]]"))]
        up_the_page = {"path": "[[22 m, 6 m], [22 m, 0 m]]", "spacing": "1 m", "count": 3, "top": "0.2 m"}  # so the row goes to the left
        given = ", ".join(f"{k}: {v}" for k, v in {**self.BEAM, **up_the_page, "on": "[beam-u, beam-v, beam-w]"}.items())
        self.more("beams", given, *beams)
        self.close(self.derived().values(), (6, 4.7, 2.9))  # the one at 22 m past beam-w, those at 21 m and 20 m from beam-v to beam-u
        self.assertEqual(self.shown()[0], "3 of them, each 6.00 m long, longest clear span 4.70 m, longest overhang 2.90 m")
        self.assertEqual(self.shown("beam-w")[-2], "without it 1 of the 3 beam-t rest on fewer than two places")

    def test_beams_of_a_row_that_rest_on_too_little_are_counted(self):
        self.build(spacing="1 m", count="3")
        self.close(self.derived().values(), (6,))
        self.assertIn("2 of 3 rest on fewer than two places of what it is on", self.shown())

    def row(self, path, spacing="0.4 m", **ends):
        """28 joists from 20 m to 30.8 m, or with the `path` the other way from 20 m to 9.2 m, on beams that reach from x to x."""
        self.build(*(f"id: beam-{n}, level: lv-1, path: [[{a} m, {y} m], [{b} m, {y} m]], width: 0.1 m, height: 0.2 m, top: 0 m"
                     for (n, (a, b)), y in zip(ends.items(), (0.5, 5.5), strict=False)),
                   path=path, spacing=spacing, count=28, top="0.2 m", on=f"[{', '.join(f'beam-{n}' for n in ends)}]")

    RIGHT, WRONG = "[[20 m, 0 m], [20 m, 6 m]]", "[[20 m, 6 m], [20 m, 0 m]]"

    def test_a_row_on_the_wrong_side_of_what_carries_it_is_refused(self):
        self.row(self.WRONG, u=(19.9, 31), v=(19.9, 31))
        self.one("beam-t: 27 of its 28 beams are over nothing that it is `on`, and turned round only 0: reverse its `path`")
        self.row(self.WRONG, u=(17, 31), v=(17, 31))
        self.one("beam-t: 20 of its 28 beams are over nothing that it is `on`, and turned round only 0: reverse its `path`")

    def test_a_row_that_turned_round_is_no_better_is_not_refused(self):
        """Its `spacing` may be rounded, or what carries it half written down."""
        for path, spacing, ends in ((self.RIGHT, "0.4 m", {"u": (19.9, 31), "v": (19.9, 31)}), (self.RIGHT, "0.42 m", {"u": (19.9, 31), "v": (19.9, 31)}),
                                    (self.WRONG, "0.4 m", {"u": (9, 31), "v": (9, 31)}),
                                    (self.RIGHT, "0.4 m", {"u": (19.9, 24)}), (self.RIGHT, "0.4 m", {"u": (19.9, 24), "v": (19.9, 24)}),
                                    (self.RIGHT, "0.4 m", {"u": (19.9, 31), "v": (19.9, 24)}), (self.RIGHT, "0.4 m", {"u": (15, 24)})):
            with self.subTest(path=path, spacing=spacing, ends=ends):
                self.row(path, spacing, **ends)
                self.fine()
        self.row(self.RIGHT, u=(19.9, 24), v=(19.9, 24))
        self.assertIn("17 of 28 rest on fewer than two places of what it is on", self.shown())

    def test_a_beam_across_at_a_slant(self):
        turned = [f"id: beam-{n}, level: lv-1, path: [[{x} m, {y} m], [{x + 6} m, {y + 6} m]], width: 0.1 m, height: 0.2 m, top: 0 m"
                  for n, x, y in (("u", 17, -2), ("v", 17, 1))]  # they cross at 45 degrees, 3 m apart along it
        self.build(*turned, on="[beam-u, beam-v]", top="0.2 m")
        crossing = 0.1 * math.sqrt(2) + 0.1  # along the beam: the width across, and as much as its own width slides by
        self.close(self.derived().values(), (6, 3 - crossing, 2 - crossing / 2))

    def test_a_beam_along_a_wall_has_no_span(self):
        self.more("walls", "id: wall-t, level: lv-1, path: [[20 m, 1 m], [20 m, 8 m]], thickness: 0.2 m, height: 2.4 m")
        self.build(top="2.6 m", on="[wall-t]", posts=None)
        self.close(self.derived().values(), (6, 0.9))

    def test_a_joist_in_a_hanger_reaches_the_face_of_its_beam(self):
        self.build("id: beam-u, level: lv-1, path: [[20.05 m, 1 m], [23 m, 1 m]], width: 40 mm, height: 0.2 m, top: 0 m, on: [beam-t, beam-v]",
                   "id: beam-v, level: lv-1, path: [[23.07 m, 0 m], [23.07 m, 6 m]], width: 0.1 m, height: 0.2 m, top: 0 m")
        self.close(self.derived("beam-u").values(), (2.95, 2.95, 0), 1e-6)

    def test_a_beam_of_unknown_width_rests_where_its_links_may_be(self):
        # up to 30 cm away while a width is missing, as for the checks and the frame
        self.build(width=None, path="[[20.2 m, 0 m], [20.2 m, 6 m]]")
        self.assertIn("clear_span", self.derived())
        self.assertNotIn("fewer", " ".join(self.shown()))

    def test_what_a_beam_does_without_a_support(self):
        self.build()
        self.assertEqual(self.shown("post-a")[-1], "without it beam-t has an overhang of 2.90 m there")
        self.build(on="[post-b]")
        self.assertEqual(self.shown("post-b")[-1], "without it nothing carries beam-t")
        self.build(on="[post-a, post-b]")
        self.assertEqual(self.shown("post-b")[-1], "without it beam-t rests on fewer than two places")
        self.build("id: beam-u, level: lv-1, path: [[20 m, 0 m], [20 m, 6 m]], width: 0.1 m, height: 0.2 m, top: 0 m", on="[post-a, post-b, beam-u]")
        self.assertEqual(self.shown("post-b")[-1], "without it beam-t rests on the others as before")
        self.build(spacing="1 m", count="2", on="[post-b, post-far]")
        self.edit("posts-more.yml", "\n  - {id: post-a", "\n  - {id: post-far, level: lv-1, at: [21 m, 3 m], width: 0.2 m, depth: 0.2 m, top: -0.2 m}\n  - {id: post-a")
        self.fine()
        self.assertIn("without it 1 of the 2 beam-t rest on fewer than two places", self.shown("post-far"))

    def test_a_longer_stretch_is_named_though_another_is_longer_still(self):
        self.build(path="[[20 m, 0 m], [20 m, 20 m]]", posts={"a": {"at": "[20 m, 0.1 m]"}, "b": {"at": "[20 m, 3 m]"}, "c": {"at": "[20 m, 8 m]"}},
                   on="[post-a, post-b, post-c, beam-u]", top="0.2 m")
        self.edit("beams-more.yml", "\n  - {id: beam-t", "\n  - {id: beam-u, level: lv-1, path: [[19 m, 19.9 m], [21 m, 19.9 m]], width: 0.2 m}\n  - {id: beam-t")
        self.edit("posts-more.yml", "top: -0.2 m", "top: 0 m")
        self.fine()
        self.assertEqual(self.shown("post-b")[-1], "without it beam-t has a clear span of 7.70 m there")

    def test_the_words_in_the_docs(self):
        text = "\n".join(self.shown("post-deck-1"))
        self.assertIn(f"$ make show ID=post-deck-1 HOUSE=example\n{text}\n```", (ROOT / "docs" / "spec-supports.md").read_text())


class Solids(SupportCase):
    def test_the_models_and_tables_hold_posts_beams_and_rows(self):
        self.build("id: beam-row, level: lv-1, path: [[19 m, 0 m], [19 m, 2 m]], spacing: 0.5 m, count: 3, width: 0.1 m, height: 0.2 m, top: 1 m",
                   posts={"b": {"shape": "round", "ground": "-0.5 m", "form": "pile"}, "c": {"rotation": "45 deg", "status": "new"}})
        self.fine()
        m, b = Model(gltf.render(self.house, KINDS)), Building(ifc.render(self.house, KINDS))
        round_ = math.pi / 4 * 0.04 * 0.8
        for eid, volume, entity, form in (("beam-t", 0.12, "IfcBeam", "BEAM"), ("beam-row", 0.12, "IfcBeam", "JOIST"),
                                          ("post-a", 0.032, "IfcColumn", "COLUMN"), ("post-b", round_, "IfcPile", "NOTDEFINED")):
            with self.subTest(eid):
                self.assertAlmostEqual(m.volume(eid), volume, delta=volume / 100)
                _, element = b.one(entity, eid)
                self.assertAlmostEqual(b.volume(element), volume, delta=volume / 100)
                self.assertIn(form, str(element))
        self.close(sum(m.box("beam-row"), []), (18.95, 0.8, 0, 20.05, 1, 2))
        self.close(sum(m.box("post-c"), []), (20 - math.sqrt(0.02), -1, 5.9 - math.sqrt(0.02), 20 + math.sqrt(0.02), -0.2, 5.9 + math.sqrt(0.02)))
        rows = [line.split(",") for table in ("posts", "beams") for line in quantities.render(self.house, KINDS, table).splitlines()]
        by_id = {row[0]: row for row in rows}
        self.assertEqual(by_id["post-b"][6:], ["0.200", "0.200", "0.800", "0.300", f"{round_:.3f}"])
        self.assertEqual(by_id["beam-row"][6:], ["3", "0.100", "0.200", "2.000", "", "", "6.000", "0.120"])

    def test_without_a_size_there_is_a_place_and_no_solid(self):
        self.build(height=None, posts={"a": {"at": None}})
        m = Model(gltf.render(self.house, KINDS))
        self.assertEqual([m.nodes[e]["extras"]["unmeasured"] for e in ("beam-t", "post-a")], [["height"], ["at"]])
        self.assertFalse({"mesh"} & (m.nodes["beam-t"].keys() | m.nodes["post-a"].keys()))
        self.assertIn("translation", m.nodes["beam-t"])

    def test_a_footing_gives_way_to_a_floor_and_is_not_guessed(self):
        self.edit("slabs.yml", "    top: -0.9 m\n", "")
        self.fine()
        self.assertEqual(self.shown("slab-footing-1")[0], "0.2 m2, 0.05 m3")
        self.assertEqual(Model(gltf.render(self.house, KINDS)).nodes["slab-footing-1"]["extras"]["unmeasured"], ["top"])
        ifc.render(self.house, KINDS)
        self.more("slabs", "id: slab-a, level: lv-1, form: footing, outline: [[1 m, 1 m], [2 m, 1 m], [2 m, 2 m], [1 m, 2 m]], top: 0 m, thickness: 0.4 m")
        m = Model(gltf.render(self.house, KINDS))
        self.assertAlmostEqual(m.volume("slab-a"), 0.15, places=5)  # what the ground slab leaves


class Speed(unittest.TestCase):
    def test_a_size_beyond_all_reason_is_an_unknown_one(self):
        case = SupportCase()
        case.setUp()
        self.addCleanup(case.doCleanups)
        case.build(on="[wall-t, slab-t]")
        huge = f"1{'0' * 400} m"
        case.more("walls", f"id: wall-t, level: lv-1, path: [[20 m, 0 m], [20 m, 6 m]], thickness: {huge}, height: {huge}")
        case.more("slabs", f"id: slab-t, level: lv-1, form: floor, thickness: {huge}, outline: {FLOOR}")
        self.assertFalse([p for p in case.problems() if "stopped" in p])
        case.shown()

    def test_rows_across_rows(self):
        case = SupportCase()
        case.setUp()
        self.addCleanup(case.doCleanups)
        row = "level: lv-1, width: 20 mm, height: 0.1 m, spacing: 0.1 m, count: 200"
        case.more("beams", *(f"id: beam-{n}, {row}, path: [[20 m, {n} m], [20 m, {n + 20} m]], top: 0 m" for n in range(6)),
                  f"id: beam-t, {row}, path: [[20 m, 25 m], [0 m, 25 m]], top: 0.1 m, on: [{', '.join(f'beam-{n}' for n in range(6))}]")
        case.shown("beam-0")
        self.assertTrue(export.build(case.house, KINDS)["derived"]["beam-t"])

    def test_a_long_chain_and_a_large_circle_are_quick(self):
        chain = {f"beam-{n}": [f"beam-{n + 1}"] for n in range(20000)}
        self.assertEqual(links.circles(chain), [])
        self.assertEqual(len(links.circles({**chain, "beam-20000": ["beam-0"]})), 1)

    def test_what_is_told_goes_round_and_nothing_twice(self):
        draw = random.Random(1)
        for _ in range(400):
            web = {n: draw.sample(range(7), draw.choice((0, 1, 1, 2))) for n in range(7)}
            found = links.circles(web)
            for loop in found:
                self.assertEqual(loop[0], min(loop))
                self.assertTrue(all(b in web[a] for a, b in zip(loop, loop[1:] + loop[:1], strict=True)))
            self.assertEqual(len({*sum(found, [])}), len(sum(found, [])))
            self.assertEqual(bool(found), any(n in links.reach(web, to) for n in web for to in web[n]))

    def test_a_tall_stack_of_posts_and_a_slab_full_of_holes(self):
        case = SupportCase()
        case.setUp()
        self.addCleanup(case.doCleanups)
        case.more("posts", *(f"id: post-{n}, level: lv-1, at: [20 m, 3 m], width: 0.1 m, depth: 0.1 m, top: {2 * n + 2} mm, "
                             + ("base: 0 m" if n == 0 else f"on: [post-{n - 1}]") for n in range(600)))
        case.fine()
        case.assertEqual(len(case.shown("post-599")), 3)
        hole = "[[21 m, 1 m], [22 m, 1 m], [22 m, 2 m]]"
        case.more("slabs", f"id: slab-t, level: lv-1, form: floor, thickness: 1 m, outline: {FLOOR}, holes: [{', '.join([hole] * 1000)}]")
        case.more("posts", "id: post-t, level: lv-1, at: [20 m, 3 m], top: 1 m, on: [slab-t]")
        case.one("at most 32 holes")
        case.shown("post-t")


class Braces(SupportCase):
    """`brace-t` from the foot of post-a up to the head of post-b, 2.9 m along and 0.8 m up."""

    BRACE = {"id": "brace-t", "level": "lv-1", "path": "[[20 m, 0.1 m], [20 m, 3 m]]", "heights": "[-1 m, -0.2 m]", "width": "40 mm",
             "depth": "0.1 m", "ties": "[post-a, post-b]"}

    def tie(self, *braces, posts=None, **fields):
        """The beam and its posts, `brace-t` with other fields, None for one left out, and more braces."""
        self.build(posts=posts)
        self.more("braces", ", ".join(f"{k}: {v}" for k, v in {**self.BRACE, **fields}.items() if v is not None), *braces)

    def test_what_is_worked_out(self):
        self.tie(posts={"a": {"ground": "-0.9 m"}, "b": {"ground": "-0.8 m"}})
        self.fine()
        long = math.hypot(2.9, 0.8)
        under = 0.2 - 0.05 * long / 2.9  # its middle is at -0.6 m
        self.close(self.derived("brace-t").values(), (long, math.degrees(math.atan(0.8 / 2.9)), under))
        self.assertEqual(self.shown("brace-t"), ["3.01 m long, rises at 15 deg, 0.15 m clear under its middle"])
        self.tie(heights="[-0.2 m, -1 m]", path="[[20 m, 3 m], [20 m, 0.1 m]]", ties="[post-a, post-b, beam-t]", posts={"a": {"ground": "-0.9 m"}})
        self.close(self.derived("brace-t").values(), (long, math.degrees(math.atan(0.8 / 2.9))))  # drawn the other way; no ground at post-b

    def test_show_names_the_braces_of_a_part(self):
        self.tie("id: brace-s, level: lv-1, ties: [post-a]")
        self.fine()
        self.assertEqual(self.shown("post-a")[-1], "braces tied to it: brace-s, brace-t")
        self.assertEqual(self.shown("post-b")[-1], "braces tied to it: brace-t")
        self.assertNotIn("braces", " ".join(self.shown("post-c")))

    def test_a_tie_elsewhere_or_to_no_structure_is_refused(self):
        self.more("slabs", "id: slab-t, level: lv-1, form: footing, top: -1.4 m, outline: [[19 m, 0 m], [21 m, 0 m], [21 m, 1 m], [19 m, 1 m]]")
        self.more("walls", "id: wall-t, level: lv-1, path: [[19 m, 0 m], [21 m, 0 m]], thickness: 0.2 m, height: 1 m")  # down to a footing
        for ties, words in (("[post-a, post-c]", "post-c is nowhere near it on the plan"), ("[brace-t, post-a]", "names itself"),
                            ("[rm-living]", "[0]: 'rm-living' is not a beam-, brace-, post-, slab- or wall- id"), ("[slab-t]", "slab-t is 0.35 m below it"), ("[wall-t, beam-t]", None)):
            with self.subTest(ties):
                self.tie(ties=ties)
                self.one("brace-t.ties", words) if words else self.fine()
        # over the ground of post-a, but higher than its head there, though the other end is as low as its foot
        self.tie(ties="[post-a]", heights="[0.5 m, -1 m]", posts={"a": {"width": "0.1 m", "depth": "0.1 m"}})
        self.one("brace-t.ties: post-a is 0.62 m below it")
        self.tie(ties="[post-a]", heights="[0.5 m, -1 m]", depth=None, width=None, posts={"a": {"top": None}})
        self.fine()

    PILES = tuple(f"id: post-p{n}, level: lv-1, at: [{x} m, 0 m], width: 254 mm, depth: 254 mm, shape: round, top: 0 m, ground: -3 m"
                  for n, x in ((1, 20), (2, 23)))

    def between(self, *more, path="[[20.127 m, 0 m], [22.873 m, 0 m]]", heights="[-2.5 m, -0.5 m]", **fields):
        """Two round piles 3 m apart, `brace-t`, a 38 x 184 mm board, between them, and more braces."""
        self.more("posts", *self.PILES)
        self.more("braces", ", ".join(f"{k}: {v}" for k, v in {**self.BRACE, "path": path, "heights": heights, "width": "38 mm", "depth": "184 mm",
                                                              "ties": "[post-p1, post-p2]", **fields}.items()), *more)

    def test_a_real_fastening_need_not_touch(self):
        self.more("beams", *(f"id: beam-{n}, level: lv-1, path: [[20 m, {y} m], [23 m, {y} m]], width: 38 mm, height: 0.3 m, top: 0.3 m"
                             for n, y in (("n", -0.073), ("s", 0.073))))  # twins, 108 mm apart
        for path, heights, fields in (
                ("[[20.187 m, 0 m], [22.813 m, 0 m]]", "[-2.5 m, -0.5 m]", {"shape": "round", "width": "20 mm", "depth": "20 mm"}),  # a clevis
                ("[[20 m, 0.21 m], [23 m, 0.21 m]]", "[-2.5 m, -0.5 m]", {}),  # blocked out past its twin
                ("[[20.127 m, 0 m], [20.627 m, 0 m]]", "[-0.5 m, 0 m]", {"ties": "[post-p1, beam-n, beam-s]"}),
                ("[[20.205 m, 0 m], [20.705 m, 0 m]]", "[-0.866 m, 0 m]", {"ties": "[post-p1, beam-n]"}),  # at 60 deg, its square end in the pile
                ("[[20.31 m, 0 m], [20.41 m, 0 m]]", "[-2 m, -1 m]", {"ties": "[post-p1]"})):  # steeper still: 18 cm off, less 9 cm
            with self.subTest(path):
                self.between(path=path, heights=heights, **fields)
                self.fine()
        self.between(path="[[20.3 m, 0 m], [22.7 m, 0 m]]", heights="[-1 m, -1 m]", ties="[post-p1]")
        self.one("brace-t.ties: post-p1 is nowhere near it on the plan")

    def test_braces_tied_to_each_other(self):
        self.between("id: brace-u, level: lv-1, path: [[22.873 m, 0.04 m], [20.127 m, 0.04 m]], heights: [-2.5 m, -0.5 m], width: 38 mm,"
                     " depth: 184 mm, ties: [post-p1, post-p2, brace-t]", ties="[post-p1, post-p2, brace-u]")
        self.fine()
        self.assertEqual(self.shown("brace-t")[-1], "braces tied to it: brace-u")
        export.build(self.house, KINDS)
        k = "id: brace-u, level: lv-1, path: [[21.5 m, 0 m], [21.5 m, 2 m]], heights: [{} m, 0 m], width: 38 mm, depth: 89 mm, ties: [brace-t]"
        self.between(k.format(-1.5))  # it ends in the middle of brace-t
        self.fine()
        self.between(k.format(-2.5))
        self.one("brace-u.ties: brace-t is 0.83 m above it")
        self.between(k.format(-1.5).replace("0 m], [21.5 m", "1 m], [21.5 m"))
        self.one("brace-u.ties: brace-t is nowhere near it")

    def test_a_steep_piece_ends_above_the_ground(self):
        rod = {"shape": "round", "width": "20 mm", "depth": "20 mm", "ties": "[post-p1]"}
        for path, heights in (("[[20.15 m, 0 m], [20.152 m, 0 m]]", "[-2 m, 0 m]"), ("[[20.15 m, 0.002 m], [20.15 m, 0 m]]", "[0 m, -2 m]")):
            self.between(path=path, heights=heights, **rod)
            self.assertEqual(self.shown("brace-t"), ["2.00 m long, rises at 90 deg, 1.00 m clear under its middle"])
        self.between(path="[[20.15 m, 0 m], [20.45 m, 0 m]]", heights="[-2 m, 0 m]", **{**rod, "depth": "0.5 m"})  # out through its square end
        self.assertAlmostEqual(self.derived("brace-t")["clear_height"], 3 - 1 - (4 + 0.09) / 2 / 2, delta=1e-6)

    def test_the_room_under_a_brace_is_counted_from_what_one_stands_on(self):
        slab = "id: slab-{0}, level: lv-1, form: {1}, top: {2} m, outline: [[{3} m, -1 m], [{4} m, -1 m], [{4} m, 1 m], [{3} m, 1 m]]"
        under = 1.5 - 0.092 * math.hypot(2.746, 2) / 2.746  # over the ground, 3 m down
        both, post = "[post-p1, post-p2, slab-t]", "[slab-t]"
        for slabs, ties, on, clear in (
                ([], None, None, under),
                ([slab.format("t", "ground", -2.6, 19, 24)], both, None, under - 0.4),
                ([slab.format("t", "ground", -2.6, 19, 20.5)], None, post, under - 0.4),  # post-p1 stands on a pad beside the middle
                ([slab.format("t", "footing", -3.4, 19, 20.5)], None, post, under),
                ([slab.format("t", "ground", -2.6, 19, 24)], None, None, None),  # one that nothing links to the brace
                ([slab.format("t", "ground", -2.6, 19, 20.5)], None, None, under),
                ([slab.format("t", "footing", -2.6, 19, 24)], None, None, under),
                ([slab.format("t", "ground", -3.2, 19, 24)], None, None, under),
                ([slab.format("t", "floor", -0.4, 19, 24)], "[post-p1, post-p2, slab-t]", None, under),  # over it
                (["id: slab-t, level: lv-1, form: ground, top: -2.6 m"], None, None, None),  # nobody knows where it is
                ([slab.format("t", "ground", -2.6, 19, 24) + ", status: demolish"], None, None, under),
                ([slab.format("t", "ground", -2.6, 19, 24)], post, None, under - 0.4),
                ([slab.format("t", "footing", -2.6, 19, 24)], post, None, None)):  # how high the ground is nobody says
            with self.subTest(slabs, ties=ties, on=on):
                self.more("slabs", *slabs) if slabs else None
                self.between(**({"ties": ties} if ties else {}))
                if on:
                    self.edit("posts-more.yml", "id: post-p1,", f"id: post-p1, on: {on},")
                self.close([v for k, v in self.derived("brace-t").items() if k == "clear_height"], [clear] if clear else [])

    def test_a_post_upside_down_is_one_mistake(self):
        self.between(ties="[post-p1]")
        self.edit("posts-more.yml", "id: post-p1,", "id: post-p1, base: 1 m,")
        self.one("post-p1.top is not above its `base`")

    def test_a_brace_carries_nothing(self):
        self.tie("id: brace-u, level: lv-1, on: [post-a]")
        self.one("brace-u: unknown field 'on'")
        self.tie()
        self.build(on="[post-a, post-b, brace-t]")
        self.one("beam-t.on[2]: 'brace-t' is not a beam-, post-, slab- or wall- id")

    def test_what_stays_is_not_tied_to_what_goes(self):
        self.tie(posts={"b": {"status": "demolish"}})
        self.edit("beams-more.yml", "post-b, ", "")
        self.one("brace-t.ties: 'post-b' is to be demolished")
        self.tie(posts={"b": {"status": "demolish"}}, status="demolish")
        self.edit("beams-more.yml", "post-b, ", "")
        self.fine()

    def test_a_mistake_is_reported_once_and_show_goes_on(self):
        for field, wrong in (("path", "[[20 m, 0 m]]"), ("path", "[[20 m, 0 m], [20 m, 0 m]]"), ("path", "[[20 m, 0 m], [20 m, 1 m], [21 m, 2 m]]"),
                             ("path", "[[20 m, 0 m], [20.0001 m, 0 m]]"), ("path", "up"), ("heights", "[0 m]"), ("heights", "[-1 m, 0 m, 0 m]"),
                             ("heights", "[]"), ("heights", "low"), ("heights", "[low, 0 m]"), ("heights", f"[-1 m, 1{'0' * 400} m]"), ("ties", "post-a"),
                             ("ties", "[post-x]"), ("ties", "[[post-a]]"), ("width", "0 m"), ("depth", "[1 m]"), ("shape", "flat"),
                             ("pulls_only", "often"), ("level", "lv-9")):
            with self.subTest(field, wrong=wrong):
                self.tie(**{field: wrong})
                self.one(f"brace-t.{field}")
                for eid in ("brace-t", "post-a"):
                    self.shown(eid)

    def test_anything_but_the_level_may_be_left_out(self):
        for key in ("path", "heights", "width", "depth", "ties"):
            self.tie(**{key: None})
            self.fine()
            self.assertEqual(self.shown("brace-t")[-1], f"not measured: {key}")
            m = Model(gltf.render(self.house, KINDS))
            self.assertEqual(("mesh" in m.nodes["brace-t"], m.nodes["brace-t"]["extras"]["unmeasured"]), (key == "ties", [key]))
            self.assertEqual("IfcProductDefinitionShape".upper() in self.product("brace-t"), key == "ties")
            quantities.render(self.house, KINDS, "braces")

    def product(self, eid):
        """The entities that make up the shape of a brace in the IFC file, by name."""
        b = Building(ifc.render(self.house, KINDS))
        _, member = b.one("IfcMember", eid)
        self.assertEqual(member[8], ".BRACE.")
        found, todo = {}, [member[6]] if member[6] else []
        while todo:
            name, values = b.all[todo.pop()]
            found.setdefault(name, []).append(values)
            todo += [v for value in values for v in (value if isinstance(value, list) else [value]) if type(v).__name__ == "Ref"]
        return found

    def test_the_models_and_the_table_hold_a_board_and_a_rod(self):
        self.tie("id: brace-rod, level: lv-1, path: [[20 m, 5.9 m], [23 m, 1.9 m]], heights: [-1 m, 11 m], width: 20 mm, depth: 20 mm, shape: round,"
                 " pulls_only: true, ties: [post-c], material: steel")
        self.fine()
        m = Model(gltf.render(self.house, KINDS))
        long, lean = math.hypot(2.9, 0.8), math.atan(0.8 / 2.9)
        across, up = 0.05 * math.sin(lean), 0.05 * math.cos(lean)  # what the square ends add
        box = (19.98, -1 - up, 0.1 - across, 20.02, -0.2 + up, 3 + across)
        self.close(sum(m.box("brace-t"), []), box)
        for eid, volume in (("brace-t", 0.004 * long), ("brace-rod", math.pi * 0.01**2 * 13)):
            self.assertAlmostEqual(m.volume(eid), volume, delta=volume / 100)
            shape = self.product(eid)
            corners = [(x, z, -y) for x, y, z in shape["IFCCARTESIANPOINTLIST3D"][0][0]]
            self.assertAlmostEqual(self.enclosed(corners, [face for [face] in shape["IFCINDEXEDPOLYGONALFACE"]]), volume, delta=volume / 100)
            self.close([f(p[i] for p in corners) for f in (min, max) for i in range(3)], sum(m.box(eid), []))
        rows = [line.split(",") for line in quantities.render(self.house, KINDS, "braces").splitlines()]
        self.assertEqual(rows[-2], ["brace-rod", "", "lv-1", "post-c", "", "steel", "0.020", "0.020", "13.000", "67.380", "", "0.004"])
        self.assertEqual(rows[-1][6:], ["0.040", "0.100", "3.008", "15.422", "", "0.012"])

    @staticmethod
    def enclosed(corners, faces):
        """The volume inside faces that look outward."""
        found = 0.0
        for face in faces:
            (ax, ay, az), *rest = (corners[n - 1] for n in face)
            for (bx, by, bz), (cx, cy, cz) in zip(rest, rest[1:], strict=False):
                found += (ax * (by * cz - bz * cy) + ay * (bz * cx - bx * cz) + az * (bx * cy - by * cx)) / 6
        return found


if __name__ == "__main__":
    unittest.main()
