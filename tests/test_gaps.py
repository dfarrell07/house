"""Gaps: what braces leave open between posts."""

import json
import math

from support import KINDS, SEALED, HouseCase

from tools.house import gaps, query, study_text, supports


class Gaps(HouseCase):
    """Three piles 0.2 m thick in a row, 3 m free between two, and the ground at 0 m."""

    def setUp(self):
        super().setUp()
        self.piles()

    def piles(self, *more, ground="ground: 0 m, "):
        self.more("posts", *(f"id: post-{n}, level: lv-1, at: [{x} m, 1 m], width: 0.2 m, depth: 0.2 m, form: pile, {ground}top: 2.7 m"
                             for n, x in (("a", 20), ("b", 23.2), ("c", 26.4))), *more)

    def brace(self, name, start, end, low, high, ties="post-a, post-b", y=1.125):
        return (f"id: brace-{name}, level: lv-1, path: [[{start} m, {y} m], [{end} m, {y} m]], heights: [{low} m, {high} m], width: 0.05 m, "
                f"depth: 0.14 m, ties: [{ties}]")

    def found(self, *braces):
        """The rows of these braces, without those under the deck."""
        self.more("braces", *braces)
        self.fine()
        self.elements = query.plain_index(self.house, KINDS)
        return [row for row in gaps.braced(self.elements, {"bld-main"}) if "brace-deck-1" not in row["braces"]]

    def sampled(self, names, start, end, step=0.002):
        """(least height, widest stretch with 2 m of it) as the faces of the braces have it, place by place."""
        least, free, best = math.inf, 0.0, 0.0
        lines = [line for eid in names for face in supports.faces(eid, self.elements) for line in zip(face, [*face[1:], face[0]], strict=True)]
        for at in (start + step * n for n in range(1, int((end - start) / step))):
            low = min((z + (v - z) * (at - x) / (u - x) for (x, _, z), (u, _, v) in lines if u != x and min(x, u) <= at <= max(x, u)), default=2.7)
            least, free = min(least, low), free + step if low > 2 - 1e-9 else 0.0
            best = max(best, free)
        return least, best

    def test_a_gap_is_as_low_as_its_lowest_place(self):
        """A cross shuts it, with 1.3 m under its middle; one diagonal leaves a corner, a knee brace most of it."""
        one, other = self.brace("x", 20.1, 23.1, 0.1, 2.6), self.brace("y", 20.1, 23.1, 2.6, 0.1, y=0.875)
        knee, two = self.brace("k", 20.1, 20.8, 1.9, 2.6, "post-a"), self.brace("l", 23.1, 22.4, 1.9, 2.6, "post-b")
        for braces, least, walk in (((one, other), 0.046, 0.0), ((one,), 0.046, 0.611), ((knee,), 1.851, 2.801), ((knee, two), 1.851, 2.602),
                                    *(((self.brace("h", 20.1, 23.1, z, z),), z - 0.07, walk) for z, walk in ((2.3, 3), (2.07, 3), (0.5, 0)))):
            with self.subTest(braces):
                row, = self.found(*braces)
                names = [text.split(",")[0][4:] for text in braces]
                self.assertEqual((row["between"], row["braces"], row["width_m"]), (["post-a", "post-b"], names, 3.0))
                self.close((row["least_height_m"], row["walkable_width_m"]), (least, walk), 0.0011)
                self.close((least, walk), self.sampled(names, 20.1, 23.1), 0.01)

    def test_other_building_does_not_split_or_lower_a_gap(self):
        self.more("buildings", "id: bld-other, name: Shed")
        self.add("levels", "id: lv-other, building: bld-other, elevation: 0 m")
        self.piles("id: post-z, level: lv-other, at: [21.6 m, 1 m], width: 0.2 m, depth: 0.2 m, ground: 0 m, top: 2.7 m")
        self.more("beams", "id: beam-z, level: lv-other, path: [[20 m, 1 m], [24 m, 1 m]], width: 0.1 m, height: 0.3 m, top: 2 m")
        self.found(self.brace("x", 20.1, 23.1, 2.3, 2.3))
        self.assertEqual(gaps.braced(self.elements, {"bld-main", "bld-other"}), gaps.braced(self.elements, {"bld-main"}))

    def test_which_gaps_a_brace_stands_in(self):
        for brace, pairs in ((self.brace("x", 20.1, 26.3, 0.1, 2.6, "post-a, post-c"), ["ab", "bc"]),  # past the one in the middle
                             (self.brace("x", 23.3, 24, 1.9, 2.6, "post-b"), ["bc"]),
                             (self.brace("x", 20.1, 23.2, 0.1, 2.6), ["ab"]),  # it ends beside the second pile
                             (self.brace("x", 23.3, 20, 0.1, 2.6), ["ab"])):
            with self.subTest(brace):
                self.assertEqual([row["between"] for row in self.found(brace)], [[f"post-{n}" for n in pair] for pair in pairs])
        self.piles("id: post-u, level: lv-1, at: [21.6 m, 1 m], width: 0.1 m, depth: 0.1 m, base: 2.8 m, top: 4 m")  # one of a porch over it
        self.assertEqual(self.found(self.brace("x", 20.1, 23.1, 0.1, 2.6))[0]["between"], ["post-a", "post-b"])
        self.piles("id: post-u, level: lv-1, at: [21.6 m, 1 m], width: 0.1 m, depth: 0.1 m, form: post, ground: 0 m, top: 1.5 m")
        self.assertEqual(self.found(self.brace("k", 20.1, 20.8, 1.9, 2.6, "post-a"))[0]["between"], ["post-a", "post-u"])  # a short one too
        self.assertEqual(self.found(self.brace("x", 26.5, 27.2, 1.9, 2.6, "post-c")),
                         [{"between": None, "braces": ["brace-x"], "no_figures_because": ["it stands between no two posts"]}])

    def test_crossing_beam_only_blocks_its_own_width(self):
        beam = "id: beam-t, level: lv-1, path: [[21 m, 0 m], [21 m, 2 m]], width: 0.1 m, height: 0.3 m, top: {} m"
        for top, low, least in ((0.3, 2.3, 0.0), (2.2, 1.9, 1.851), (2.2, 2.3, 1.9)):
            with self.subTest(top=top, low=low):
                self.more("beams", beam.format(top))
                row, = self.found(self.brace("k", 20.1, 20.8, low, 2.6, "post-a"))
                self.assertEqual((row["least_height_m"], row["walkable_width_m"]), (least, 2.05))
        self.more("beams", beam.format(2.2))
        self.more("slabs", "id: slab-t, level: lv-1, form: floor, top: 2.3 m, thickness: 0.1 m, "
                  "outline: [[20.9 m, 0 m], [22 m, 0 m], [22 m, 2 m], [20.9 m, 2 m]]")
        row, = self.found(self.brace("k", 20.1, 20.8, 2.3, 2.6, "post-a"))
        self.assertEqual((row["least_height_m"], row["walkable_width_m"]), (1.9, 2.05))

    def test_beam_at_ground_does_not_hide_a_raised_slab(self):
        self.piles(ground="ground: 0.1 m, ")
        self.more("slabs", "id: slab-t, level: lv-1, form: ground, top: 0.25 m, "
                  "outline: [[21.1 m, 0 m], [24 m, 0 m], [24 m, 2 m], [21.1 m, 2 m]]")
        for top, height in ((0.4, 0.3), (0.5, 0.4)):
            with self.subTest(top=top):
                self.more("beams", "id: beam-t, level: lv-1, path: [[21 m, 0 m], [21 m, 2 m]], width: 0.1 m, "
                          f"height: {height} m, top: {top} m")
                row, = self.found(self.brace("x", 20.1, 23.1, 2.23, 2.23))
                # Bare ground left of the beam has 2.06 m under the brace; the raised slab right of it has less.
                self.assertEqual(row["walkable_width_m"], 0.85)

    def test_low_beam_beside_a_raised_slab(self):
        self.more("beams", "id: beam-t, level: lv-1, path: [[21 m, 0 m], [21 m, 2 m]], width: 0.1 m, height: 0.15 m, top: 0.2 m")
        self.more("slabs", "id: slab-t, level: lv-1, form: ground, top: 0.25 m, thickness: 0.1 m, "
                  "outline: [[21.1 m, 0 m], [24 m, 0 m], [24 m, 2 m], [21.1 m, 2 m]]")
        row, = self.found(self.brace("x", 20.1, 23.1, 2.4, 2.4))
        self.assertEqual((row["least_height_m"], row["walkable_width_m"]), (0.05, 2.05))

    def test_clearance_along_a_crossing_beam_and_slab(self):
        # The horizontal brace leaves 2.16 m over zero, only 1.91 m over the raised slab.
        # ground, beam centre/width/top/depth, slab fields/start/top, least height, widest upright stretch.
        # Each position takes its own surface and lowest obstruction: a beam beside the slab is measured from bare
        # ground, a floor above the brace is overhead, and a beam touching the ground still blocks only its own width.
        cases = (
            (0.1, 20.15, 0.1, 0.45, 0.3, "form: ground", 20.2, 0.25, 0.05, 0),
            (0.1, 20.15, 0.1, 0.45, 0.3, "form: ground", 20.1, 0.25, 0, 0),
            (0.1, 20.2, 0.2, 0.401, 0.3, "form: ground", 20.3, 0.25, 0.001, 0),
            (0.1, 20.2, 0.2, 0.399, 0.3, "form: ground", 20.3, 0.25, 0, 0),
            (0.1, 20.2, 0.2, 0.25, 0.3, "form: ground", 20.1, 0.25, 1.91, 0),
            (0.1, 21, 0.1, 0.4, 0.3, "form: ground", 21.1, 0.25, 0, 0.85),
            (0.1, 21, 0.1, 0.5, 0.4, "form: ground", 21.1, 0.25, 0, 0.85),
            (0, 21, 0.1, 0.3, 0.3, "form: ground", 20.1, 0, 0, 2.05),
            (0, 21, 0.1, 0.2, 0.2, "form: floor, on: [beam-t]", 20.1, 0.3, 1.86, 0),
            # A partial slab crossing head height obstructs the way even if labelled ground.
            (0, 21, 0.1, 2.6, 0.3, "form: ground", 20.9, 2.05, 1.95, 0.8),
            (0, 21, 0.1, 2.2, 0.3, "form: floor", 20.9, 2.3, 1.9, 2.05),
            (0, 21, 0.1, 2.6, 0.3, "form: floor", 20.9, 2.3, 2.16, 3),
            (0, 21, 0.1, 2.2, 0.3, "on: [beam-t]", 20.9, 2.3, 1.9, 2.05),
            # The 0.45 m cutoff assumed this partial suspended floor was a step. Its approach is unknown.
            (0.1, 20.15, 0.1, 0.45, 0.3, "form: floor", 20.2, 0.25, None, None),
            (0.1, 21, 0.2, 2.5, 0.3, "form: ground", 20.1, 0.25, 1.91, 0),
            (0, 21, 0.2, 2.2, 0.3, "form: ground", 20.1, 0.1, 1.8, 2),
        )
        for ground, x, width, top, depth, fields, left, surface, least, walk in cases:
            with self.subTest(ground=ground, x=x, top=top, left=left, fields=fields):
                self.piles(ground=f"ground: {ground} m, ")
                self.more("beams", f"id: beam-t, level: lv-1, path: [[{x} m, 0 m], [{x} m, 2 m]], width: {width} m, "
                          f"height: {depth} m, top: {top} m")
                self.more("slabs", f"id: slab-t, level: lv-1, {fields}, top: {surface} m, thickness: 0.1 m, "
                          f"outline: [[{left} m, 0 m], [24 m, 0 m], [24 m, 2 m], [{left} m, 2 m]]")
                row, = self.found(self.brace("x", 20.1, 23.1, 2.23, 2.23))
                if least is None:
                    self.assertEqual(row["no_figures_because"], ["slab-t: the way onto it is not known"])
                else:
                    self.assertEqual((row["width_m"], row["least_height_m"], row["walkable_width_m"]), (3, least, walk))

    def test_low_deck_over_a_crossing_beam(self):
        for low in (0, 0.01, 0.05):
            with self.subTest(low=low):
                self.more("beams", "id: beam-t, level: lv-1, path: [[21.6 m, 0 m], [21.6 m, 2 m]], width: 0.1 m, "
                          f"height: 0.2 m, top: {low + 0.2:.2f} m")
                self.more("slabs", "id: slab-t, level: lv-1, form: floor, on: [beam-t], thickness: 0.1 m, "
                          f"top: {low + 0.3:.2f} m, outline: [[21.1 m, 0 m], [24 m, 0 m], [24 m, 2 m], [21.1 m, 2 m]]")
                row, = self.found(self.brace("x", 20.1, 23.1, 2.5, 2.5))
                # All three passed the old 0.45 m cutoff. The beam supports the deck but gives no way onto it.
                self.assertEqual(row["no_figures_because"], ["slab-t: the way onto it is not known"])

    def test_deck_beside_a_knee_brace(self):
        self.more("levels", "id: lv-new, building: bld-main, elevation: 0.3 m")
        self.more("beams", "id: beam-q, level: lv-1, path: [[32 m, 0 m], [32 m, 2 m]], width: 0.2 m, height: 0.15 m, top: 0.2 m")
        for top, level in ((2.2, "lv-1, top: 0.3 m"), (2.7, "lv-new")):
            with self.subTest(level=level):
                self.more("posts", *(f"id: post-{n}, level: lv-1, at: [{x} m, 1 m], width: 0.2 m, depth: 0.2 m, form: pile, "
                                     f"ground: 0 m, top: {top} m" for n, x in (("a", 30), ("b", 33.2))))
                self.more("slabs", f"id: slab-q, level: {level}, form: floor, on: [beam-q], thickness: 0.1 m, "
                          "outline: [[31 m, 0 m], [34 m, 0 m], [34 m, 2 m], [31 m, 2 m]]")
                row, = self.found(self.brace("k", 30.1, 30.8, 2.1, 2.16, "post-a"))
                # Both levels passed the old 0.45 m cutoff. Neither tells how to reach the suspended top.
                self.assertEqual(row["no_figures_because"], ["slab-q: the way onto it is not known"])

    def test_unmeasured_upper_floor(self):
        self.more("levels", "id: lv-new, building: bld-main, elevation: 2.05 m")
        outline = ", outline: [[21 m, 0 m], [24 m, 0 m], [24 m, 2 m], [21 m, 2 m]]"
        layers = ", layers: [{material: boards, thickness: 100 mm}]"
        for measured, where in ((layers, outline), (layers, ""), ("", outline), ("", "")):
            with self.subTest(measured=measured, where=where):
                self.more("slabs", f"id: slab-q, level: lv-new, form: floor{measured}{where}")
                row, = self.found(self.brace("k", 20.1, 20.8, 2.1, 2.16, "post-a"))
                self.assertIn("slab-q", row["no_figures_because"][0])
        self.more("slabs", f"id: slab-q, level: lv-new, form: floor, thickness: 100 mm{layers}{outline}")
        row, = self.found(self.brace("k", 20.1, 20.8, 2.1, 2.16, "post-a"))
        self.assertEqual((row["least_height_m"], row["walkable_width_m"]), (1.95, 0.9))

    def test_braces_below_and_across_a_deck(self):
        self.more("slabs", "id: slab-q, level: lv-1, form: floor, top: 0.45 m, thickness: 0.1 m, "
                  "outline: [[20 m, 0 m], [24 m, 0 m], [24 m, 2 m], [20 m, 2 m]]")
        upper = self.brace("u", 20.1, 23.1, 2.6, 2.6, y=0.875)
        # The top of the sloping board is 70 mm above its axis measured normal to the slope.
        crossing = (0.45 - 0.12 - 0.07 * math.hypot(1, 0.2)) / 0.2
        for a, b, least, width in ((0.12, 0.23, 2.08, 3), (0.38, 0.38, 2.08, 3), (0.12, 0.72, 0, crossing), (0.72, 0.12, 0, crossing)):
            with self.subTest(a=a, b=b):
                row, = self.found(self.brace("l", 20.1, 23.1, a, b), upper)
                self.close((row["least_height_m"], row["walkable_width_m"]), (least, width), 0.001)

        row, = self.found(self.brace("l", 20.1, 23.1, 0.12, 0.23))
        self.assertIn("no_figures_because", row)

    def test_unplaced_floor_on_a_post(self):
        self.more("levels", "id: lv-new, building: bld-main, elevation: 2.4 m")
        self.piles("id: post-q, level: lv-1, at: [23.6 m, 1 m], width: 0.2 m, depth: 0.2 m, form: pile, ground: 0 m, top: 2.3 m")
        for beam, form in ((False, ""), (False, ", form: floor"), (True, "")):
            with self.subTest(beam=beam, form=form):
                if beam:
                    self.more("beams", "id: beam-q, level: lv-1, path: [[22 m, 0 m], [22 m, 2 m]], width: 0.2 m, height: 0.15 m, top: 2.4 m")
                self.more("slabs", f"id: slab-q, level: lv-new, thickness: 0.1 m, on: [post-q]{form}")
                row, = self.found(self.brace("h", 20.1, 23.1, 2.16, 2.16))
                self.assertEqual((row["least_height_m"], row["walkable_width_m"]), (2.09, 3))

    def test_continuous_deck_and_unknown_step(self):
        for top, least in ((0.44, 2.09), (0.45, 2.08), (0.46, 2.07), (0.6, 1.93)):
            with self.subTest(top=top):
                self.more("slabs", f"id: slab-q, level: lv-1, form: floor, top: {top} m, thickness: 0.1 m, "
                          "outline: [[19 m, 0 m], [24 m, 0 m], [24 m, 2 m], [19 m, 2 m]]")
                row, = self.found(self.brace("x", 20.1, 23.1, 2.6, 2.6))
                self.assertEqual((row["least_height_m"], row["walkable_width_m"]), (least, 3 if least >= 2 else 0))

        for left, right in ((21, 24), (19, 22)):
            with self.subTest(left=left):
                self.more("slabs", "id: slab-q, level: lv-1, form: floor, top: 0.6 m, thickness: 0.1 m, "
                          f"outline: [[{left} m, 0 m], [{right} m, 0 m], [{right} m, 2 m], [{left} m, 2 m]]")
                row, = self.found(self.brace("x", 20.1, 23.1, 2.6, 2.6))
                self.assertEqual(row["no_figures_because"], ["slab-q: the way onto it is not known"])

    def test_floor_above_the_pile_tops(self):
        self.more("posts", *(f"id: post-{n}, level: lv-1, at: [{x} m, 1 m], width: 0.2 m, depth: 0.2 m, form: pile, "
                             "ground: 0 m, top: 2.05 m" for n, x in (("a", 20), ("b", 23.2))))
        for thickness, walk in (("", None), (", thickness: 0.10 m", 2.272), (", thickness: 0.25 m", 0.272)):
            with self.subTest(thickness=thickness):
                self.more("slabs", f"id: slab-q, level: lv-1, form: floor, top: 2.15 m{thickness}, "
                          "outline: [[21.1 m, 0 m], [24 m, 0 m], [24 m, 2 m], [21.1 m, 2 m]]")
                row, = self.found(self.brace("x", 20.1, 20.8, 1.95, 1.65, "post-a"))
                if walk is None:
                    self.assertEqual(row["no_figures_because"], ["slab-q: thickness is not measured"])
                else:
                    self.assertEqual(row["walkable_width_m"], walk)

    def test_upper_floor_across_walking_height(self):
        for low, walk in ((1.95, 1), (1.99, 1), (2, 3), (2.01, 3)):
            with self.subTest(low=low):
                self.more("levels", f"id: lv-t, building: bld-main, elevation: {low + 0.1:.2f} m")
                self.piles(f"id: post-z, level: lv-1, at: [23.8 m, 1 m], width: 0.2 m, depth: 0.2 m, form: pile, ground: 0 m, top: {low} m")
                self.more("slabs", "id: slab-t, level: lv-t, form: floor, on: [post-z], thickness: 0.1 m, "
                          "outline: [[21.1 m, 0 m], [24 m, 0 m], [24 m, 2 m], [21.1 m, 2 m]]")
                row, = self.found(self.brace("x", 20.1, 20.8, 2.23, 2.23, "post-a"))
                self.assertEqual((row["least_height_m"], row["walkable_width_m"]), (low, walk))

    def test_unplaced_floor_can_reduce_either_figure(self):
        self.more("levels", "id: lv-t, building: bld-main, elevation: 2.3 m")
        self.more("beams", "id: beam-t, level: lv-1, path: [[21.6 m, 0 m], [21.6 m, 2 m]], width: 0.1 m, height: 0.3 m, top: 2.6 m")
        self.more("slabs", "id: slab-t, level: lv-t, thickness: 0.1 m")
        row, = self.found(self.brace("x", 20.1, 23.1, 2.23, 2.23))
        self.assertEqual((row["least_height_m"], row["walkable_width_m"]), (2.16, 3))

        # Under the beam the minimum is already lower, but a wider slab could still block the passage.
        for low, beam, expected in ((1.95, True, None), (2, True, (1.8, 1.45)), (2.05, False, None), (2.16, False, (2.16, 3))):
            with self.subTest(low=low, beam=beam):
                self.more("levels", f"id: lv-t, building: bld-main, elevation: {low + 0.1:.2f} m")
                on = ""
                if beam:
                    self.more("beams", "id: beam-t, level: lv-1, path: [[21.6 m, 0 m], [21.6 m, 2 m]], width: 0.1 m, "
                              f"height: 0.2 m, top: {low} m")
                    on = ", on: [beam-t]"
                else:
                    (self.house / "spec" / "beams-more.yml").unlink(missing_ok=True)
                self.more("slabs", f"id: slab-t, level: lv-t, form: floor, thickness: 0.1 m{on}")
                row, = self.found(self.brace("x", 20.1, 20.8, 2.23, 2.23, "post-a"))
                if expected is None:
                    self.assertIn("slab-t", row["no_figures_because"][0])
                else:
                    self.assertEqual((row["least_height_m"], row["walkable_width_m"]), expected)

    def test_clearance_under_an_upper_slab(self):
        self.add("levels", "id: lv-t, building: bld-main, elevation: 2.5 m")
        self.piles("id: post-z, level: lv-1, at: [23.8 m, 1 m], width: 0.2 m, depth: 0.2 m, form: pile, ground: 0 m, top: 2.4 m")
        # Beam top, slab fields, left edge, least height and walkable width.
        cases = (
            (2.4, "", 20.9, 2.01, 3),
            (2.4, ", on: [post-z]", 20.9, 2.01, 3),
            (2.4, ", form: floor, on: [post-z]", 21.05, 2.01, 3),
            (2.4, ", form: floor, on: [post-z]", 21.1, 2.01, 3),
            (2.4, ", form: floor, on: [beam-t]", 21.05, 2.01, 3),
            (2.4, ", on: [beam-t]", 21.05, 2.01, 3),
            (2.4, ", form: floor, on: [beam-t]", None, 2.01, 3),
            (2.4, ", on: [beam-t]", None, 2.01, 3),
            (2.4, ", form: floor, on: [post-z]", None, 2.01, 3),
            (2.4, ", on: [post-z]", None, 2.01, 3),
            (2.4, ", form: floor", None, 2.01, 3),
            (2.4, "", None, 2.01, 3),
            (2.9, "", None, None, None),
        )
        for top, fields, left, least, walk in cases:
            with self.subTest(top=top, fields=fields, left=left):
                self.more("beams", "id: beam-t, level: lv-1, path: [[21 m, 0 m], [21 m, 2 m]], width: 0.1 m, "
                          f"height: 0.3 m, top: {top} m")
                outline = "" if left is None else f", outline: [[{left} m, 0 m], [24 m, 0 m], [24 m, 2 m], [{left} m, 2 m]]"
                self.more("slabs", f"id: slab-t, level: lv-t, thickness: 0.1 m{fields}{outline}")
                row, = self.found(self.brace("x", 20.1, 23.1, 2.08, 2.08))
                if least is None:
                    self.assertEqual(row["no_figures_because"], ["slab-t: where it is is not known, and one may stand on it there"])
                else:
                    self.assertNotIn("no_figures_because", row)
                    self.assertEqual((row["least_height_m"], row["walkable_width_m"]), (least, walk))

    def test_square_end_above_a_step(self):
        for start, end, post, left, right in ((20.1, 20.8, "post-a", 20.8, 24), (23.1, 22.4, "post-b", 19, 22.4)):
            with self.subTest(post=post):
                self.more("slabs", "id: slab-t, level: lv-1, form: ground, top: 0.15 m, thickness: 0.15 m, "
                          f"outline: [[{left} m, 0 m], [{right} m, 0 m], [{right} m, 2 m], [{left} m, 2 m]]")
                row, = self.found(self.brace("k", start, end, 2.6, 2.17, post))
                self.assertEqual((row["least_height_m"], row["walkable_width_m"]), (2.02, 3))

    def test_what_is_over_and_under_the_way(self):
        knee, slab = self.brace("k", 20.1, 20.8, 1.9, 2.6, "post-a"), "id: slab-t, level: lv-1, form: {}, top: {} m{}"
        here = ", outline: [[19 m, 0 m], [24 m, 0 m], [24 m, 2 m], [19 m, 2 m]]"
        for form, top, outline, least, walk in (("ground", 0.1, here, 1.751, 2.701), ("footing", 0.1, here, 1.851, 2.801),
                                                # Above the piles, the old figures require a known underside.
                                                ("floor", 2.8, here + ", thickness: 0.1 m", 1.851, 2.801),
                                                ("ground", 0.1, here.replace(" 2 m]", " 0.5 m]"), 1.851, 2.801)):
            with self.subTest(form, top=top, outline=outline):
                self.more("slabs", slab.format(form, top, outline))
                row, = self.found(knee)
                self.close((row["least_height_m"], row["walkable_width_m"]), (least, walk), 0.0011)
        self.more("slabs", slab.format("floor", 2.8, here))
        self.assertEqual(self.found(knee)[0]["no_figures_because"], ["slab-t: thickness is not measured"])
        self.more("slabs", slab.format("ground", 0.1, ""))
        self.assertEqual(self.found(knee)[0]["no_figures_because"], ["slab-t: where it is is not known, and one may stand on it there"])
        (self.house / "spec" / "slabs-more.yml").unlink()
        beam = "id: beam-t, level: lv-1, path: [[20 m, {0} m], [23.2 m, {0} m]], width: 0.1 m, height: 0.3 m, top: 2.2 m, on: [post-a, post-b]"
        for y, walk in ((1.15, 0.0), (1.4, 2.801)):  # bolted to the side of the piles, nobody walks upright under it
            self.more("beams", beam.format(y).replace(", on: [post-a, post-b]", "" if y > 1.2 else ", on: [post-a, post-b]"))
            self.close([self.found(knee)[0]["walkable_width_m"]], [walk], 0.0011)

    def test_a_size_that_nobody_measured_is_named(self):
        whole = self.brace("x", 20.1, 23.1, 0.1, 2.6)
        self.assertEqual(self.found(whole.replace("heights: [0.1 m, 2.6 m], ", "")),
                         [{"between": None, "braces": ["brace-x"], "no_figures_because": ["brace-x: heights is not measured"]}])
        knee = self.brace("k", 20.1, 20.8, 1.9, 2.6, "post-a")  # the figures of the gap wait for all of its braces
        self.assertEqual(self.found(knee, whole.replace("depth: 0.14 m, ", "")), [{
            "between": ["post-a", "post-b"], "braces": ["brace-k", "brace-x"], "no_figures_because": ["brace-x: depth is not measured"]}])
        self.piles(ground="")
        self.assertEqual(self.found(whole), [{"between": ["post-a", "post-b"], "braces": ["brace-x"], "no_figures_because": [
            "post-a: ground is not measured", "post-b: ground is not measured"]}])
        self.piles()
        self.more("beams", "id: beam-t, level: lv-1")  # nobody knows where it is, so its height says nothing of the gap
        self.close([self.found(whole.replace("post-b]", "post-b, beam-t]"))[0]["walkable_width_m"]], [0.611], 0.0011)
        self.piles("id: post-d, level: lv-1, form: pile, ground: 0 m, top: 2.7 m")
        self.assertEqual(self.found(whole.replace("post-b]", "post-d]"))[0]["no_figures_because"], [
            f"post-d: {key} is not measured" for key in ("at", "width", "depth")])

    def test_printed_gap_beside_an_unrestricted_deck(self):
        self.edit("slabs.yml", "spacing: 0.4 m\n    count: 8", "spacing: 1.4 m\n    count: 3")
        self.found(self.brace("x", 20.1, 23.1, 0.1, 2.6), self.brace("y", 20.1, 23.1, 2.6, 0.1, y=0.875))
        args = self.house, KINDS, SEALED, "deck-post"
        whole, _ = study_text.render(*args, whole=True)
        rows = json.loads(whole)["gaps_with_braces"]["as-built"]
        self.assertEqual(rows, gaps.braced(self.elements, {"bld-main"}))
        measured, deck = rows
        self.assertEqual((measured["least_height_m"], measured["walkable_width_m"]), (0.046, 0))
        self.assertEqual(deck["no_figures_because"], ["nothing above the walking surface limits the height"])
        printed, _ = study_text.render(*args)
        self.assertIn("as-built: post-a to post-b, the worst of 1: 0.046 high at the lowest, 0 of 3 to walk upright", printed)
        self.assertIn("as-built: nothing above the walking surface limits the height (post-deck-1 to post-deck-2)", printed)

    def test_landing_beneath_a_continuous_floor(self):
        for left, right, start, end, post in ((21.1, 24, 20.1, 20.8, "post-a"), (19, 22.1, 23.1, 22.4, "post-b")):
            with self.subTest(post=post):
                self.more("slabs", "id: slab-upper, level: lv-1, form: floor, top: 2.25 m, thickness: 0.15 m, "
                          "outline: [[19 m, 0 m], [24 m, 0 m], [24 m, 2 m], [19 m, 2 m]]",
                          "id: slab-step, level: lv-1, form: ground, top: 0.2 m, thickness: 0.25 m, "
                          f"outline: [[{left} m, 0 m], [{right} m, 0 m], [{right} m, 2 m], [{left} m, 2 m]]")
                row, = self.found(self.brace("k", start, end, 1.85, 1.95, post))
                self.assertEqual(row["walkable_width_m"], 0.29)

    def test_adjoining_slabs_make_one_deck(self):
        def slab(name, left, right, bottom=0, top=2):
            return (f"id: slab-{name}, level: lv-1, form: floor, top: 0.3 m, thickness: 0.1 m, "
                    f"outline: [[{left} m, {bottom} m], [{right} m, {bottom} m], [{right} m, {top} m], [{left} m, {top} m]]")

        brace = self.brace("x", 20.1, 23.1, 2.5, 2.5)
        self.more("slabs", slab("whole", 20, 24))
        joined, = self.found(brace)
        self.assertEqual((joined["least_height_m"], joined["walkable_width_m"]), (2.13, 3))
        self.more("slabs", slab("one", 20, 21.6), slab("two", 21.6, 24))
        self.assertEqual(self.found(brace), [joined])
        # Their projections meet, but these slabs do not.
        self.more("slabs", slab("one", 20, 21.6, top=0.95), slab("two", 21.6, 24, bottom=1.05))
        row, = self.found(brace)
        self.assertIn("no_figures_because", row)

    def test_unplaced_floor_can_lift_the_route_above_a_brace(self):
        full = ", outline: [[20 m, 0 m], [24 m, 0 m], [24 m, 2 m], [20 m, 2 m]]"
        partial = ", outline: [[21 m, 0 m], [24 m, 0 m], [24 m, 2 m], [21 m, 2 m]]"
        for thickness, outline, expected in (
            (0.3, "", None),
            (0.16, "", None),
            (0.15, "", (0.038, 0)),
            (0.14, "", (0.038, 0)),
            (0.3, full, (2.4, 3)),
            (0.3, partial, (0.038, 0)),
        ):
            with self.subTest(thickness=thickness, outline=outline):
                self.more("slabs", f"id: slab-t, level: lv-1, form: floor, top: 2.15 m, thickness: {thickness} m{outline}",
                          f"id: slab-u, level: lv-1, form: floor, top: 4.85 m, thickness: 0.3 m{full}")
                row, = self.found(self.brace("x", 20.1, 23.1, 0.1, 1.7))
                if expected is None:
                    self.assertIn("slab-t", row.get("no_figures_because", [""])[0], row)
                else:
                    self.assertEqual((row["least_height_m"], row["walkable_width_m"]), expected)
