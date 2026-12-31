"""Where the loads of a study come down on the frame."""

import math

from support import KINDS, SEALED
from test_studies import StudyCase

from tools.house import solve, spec, study_file, study_loads
from tools.house.frame import less
from tools.house.solve import cross


class Loading(StudyCase):
    def state(self, sid="as-built"):
        self.assertEqual(self.told(), [])
        self.doc = spec.load_yaml(self.file)
        self.given = {label: study_file.levels(row) for label, row in study_file.labels(self.doc)}
        state = study_loads.State(self.house, KINDS, SEALED, sid, self.doc, self.given)
        self.assertEqual(state.why, [])
        return state

    def test_each_joist_gets_the_floor_that_is_nearest(self):
        state = self.state()
        model, loads = state.model(self.given, {}), state.loads(self.doc, self.given, {}, 90.0)
        self.assertAlmostEqual(state.areas["slab-deck"], 2.9 * 3)
        long = {bar.name: (bar.line, math.dist(model.at[bar.a], model.at[bar.b])) for bar in model.bars if bar.of == "beam-deck-joists"}
        self.assertEqual(loads.bars.keys(), long.keys())
        by_line = {line: sum(-loads.bars[name][2] * m for name, (own, m) in long.items() if own == line) for line in (1, 2, 3)}
        for line, wide in ((1, 0.75), (2, 1.4), (3, 0.75)):  # 5.5 to 8.4 m, joists at 5.55, 6.95 and 8.35
            self.assertAlmostEqual(by_line[line], 2000 * wide * 3, delta=15)
        self.assertAlmostEqual(sum(by_line.values()), 2000 * 8.7, 3)
        self.assertAlmostEqual(sum(f[1] for f in loads.nodes.values()), -2000, 6)  # 90 deg is down the page
        self.assertAlmostEqual(sum(f[0] for f in loads.nodes.values()), 0, 6)
        rests = {k.b for k in model.links if k.of == "beam-deck-joists"}
        self.assertEqual(loads.nodes.keys(), rests)

    def test_a_floor_right_on_posts(self):
        self.more("posts", *(f"id: post-{n}, level: lv-1, at: [{x} m, {y} m], width: 0.2 m, depth: 0.2 m, top: 1 m, on: [slab-ground], ground: 0 m, material: oak"
                             for n, x, y in (("a", 1, 1), ("b", 3, 1), ("c", 1, 4), ("d", 3, 4))))
        self.more("slabs", "id: slab-t, level: lv-1, form: floor, top: 1.1 m, thickness: 0.1 m, on: [post-a, post-b, post-c, post-d], "
                           "outline: [[0 m, 0 m], [4 m, 0 m], [4 m, 5 m], [0 m, 5 m]]")
        self.fine()
        self.study(("down, on: slab-deck", "down, on: slab-t"), ("[treated pine]", "[treated pine, oak]"))
        state = self.state()
        loads = state.loads(self.doc, self.given, {}, None)
        self.assertEqual({name.split(":")[0]: round(-f[2]) for name, f in loads.nodes.items()}, dict.fromkeys(("post-a", "post-b", "post-c", "post-d"), 10000))

    def test_the_supports_carry_all_the_weight_of_the_example(self):
        """In m3: three joists of 3 x 0.045 x 0.145 m, a beam of 2.9 x 0.09 x 0.195 m, two posts of 0.09 x 0.09 x 0.512 m, two braces of
        0.045 x 0.045 x 0.2546 m and boards of 2.9 x 3 x 0.028 m, in all 0.362545. At 500 kg/m3 that is 1777.7 N."""
        self.edit("slabs.yml", "ties: [post-deck-2, beam-deck]", "ties: [post-deck-2, beam-deck]\n    pulls_only: true")  # it hangs on its ends
        self.study(("loads:\n", "  - {name: density, materials: [treated pine], low: 500 kg/m3, high: 500 kg/m3, source: guess}\n"
                                 "  - {name: density, of: [slab-deck], low: 500 kg/m3, high: 500 kg/m3, source: guess}\nloads:\n  - {kind: weight}\n"),
                   ("kind: down,", "kind: down, case: party,"), ("kind: push,", "kind: push, case: party,"))
        state = self.state()
        model = state.model(self.given, {})
        weight = state.weight(model, self.given, {})
        loads = state.loads(self.doc, self.given, {}, None, None, weight)
        long = {bar.name: math.dist(model.at[bar.a], model.at[bar.b]) for bar in model.bars}
        self.assertFalse([name for name in loads.bars if name.startswith("brace-deck-2")])
        self.assertAlmostEqual(sum(weight[0].values()) + sum(size * long[name] for name, size in weight[1].items()), 1777.7, delta=0.1)
        _, moved, _ = solve.settled(model, loads, solve.OWN)
        self.assertAlmostEqual(sum(solve.hold(k, model.at, moved)[2] for k in model.links if k.ends), -1777.7, delta=0.1)
        self.assertLess(max(abs(v) for six in moved.values() for v in six[:3]), 0.002)
        self.assertEqual(state.look, [])  # nor the walls of the house, which are beside the deck

    def test_the_weight_of_a_wall_and_a_roof(self):
        """The wall is 4 x 3 m less a door of 1 x 2 m, 0.1 m thick: 1 m3. The roof covers 4 x 4 m at 45 deg: 16 x 1.41421 m2, 0.2 m thick, 4.5255 m3."""
        self.tower("3 m", load="{kind: weight}")
        self.more("openings", "id: op-t, wall: wall-t, form: door, offset: 1 m, width: 1 m, head: 2 m")
        self.more("roofs", "id: roof-t, level: lv-2, form: shed, low_side: 4, eaves: 1 m, pitch: 45 deg, thickness: 0.2 m, on: [wall-t], "
                           "outline: [[20 m, 1 m], [24 m, 1 m], [24 m, 5 m], [20 m, 5 m]]")
        self.fine()
        self.file.write_text(self.file.read_text().replace("loads:\n", "".join(
            f"  - {{name: density, {what}, low: 100 kg/m3, high: 100 kg/m3, source: guess}}\n" for what in (
                "materials: [treated pine]", "of: [slab-t, wall-t, roof-t]")) + "loads:\n"))
        state = self.state()
        self.assertEqual({eid: [round(volume, 4) for _, volume in made_of] for eid, made_of in state.solids.items()},
                         {"slab-t": [0.32], "wall-t": [1.0], "roof-t": [4.5255]})
        self.edit("walls-more.yml", ", on: [slab-t]", "")
        self.assertEqual(self.answer()["warnings"], ["as-built: the weight of wall-t is not counted: it has no `on`, and may lie on beam-j, slab-t",
                                                    "as-built: the weight of roof-t is not counted: what it is on comes down on nothing in the frame"])

    def test_a_push_has_the_moment_of_its_height(self):
        """What the frame gets comes to the push at half the height of the wall: the same force, and the same moment about any point."""
        for toward, on, wall, middle in ((0, "slab-t", None, (22, -3, 2.41)), (0, "wall-t", "3 m", (22, -3, 3.92)), (90, "wall-t", "3 m", (22, -3, 3.92)),
                                         (30, "wall-t", "6 m", (22, -3, 5.42))):
            with self.subTest(on=on, toward=toward):
                self.doCleanups(), self.setUp()
                self.tower(wall, load=f"{{kind: push, on: {on}, toward: [{toward} deg], low: 10 kN, high: 10 kN, source: guess}}")
                state = self.state()
                model, loads = state.model(self.given, {}), state.loads(self.doc, self.given, {}, float(toward))
                force = 1e4 * math.cos(math.radians(toward)), -1e4 * math.sin(math.radians(toward)), 0.0
                self.close([sum(six[k] for six in loads.nodes.values()) for k in range(3)], force, 1e-6)
                turns = [(cross(model.at[name], six[:3]), six[3:]) for name, six in loads.nodes.items()]
                self.close([sum(a[k] + b[k] for a, b in turns) for k in range(3)], cross(middle, force), 1e-3)

    def test_a_wall_on_one_beam_under_a_stiff_floor_tips_on_all_its_places(self):
        """Linked to the beam under it or to the floor, it bends the piles alike; on the places of its beam alone it would twist that beam."""
        bends = []
        for on in ("slab-t", "beam-s"):
            self.doCleanups(), self.setUp()
            self.tower("3 m", load="{kind: push, on: wall-t, toward: [90 deg], low: 10 kN, high: 10 kN, source: guess}")
            walls = self.house / "spec" / "walls-more.yml"
            walls.write_text(walls.read_text().replace("[[22 m, 1 m], [22 m, 5 m]]", "[[20 m, 1 m], [24 m, 1 m]]").replace("on: [slab-t]", f"on: [{on}]"))
            answer = self.answer()
            bends.append(next(row["best"] for row in answer["states"]["as-built"]["figures"] if row["figure"] == "largest bending stress in a pile"))
        self.assertAlmostEqual(bends[1] / bends[0], 1, delta=0.05)

    def test_a_push_needs_a_height(self):
        self.edit("slabs.yml", "    thickness: 28 mm\n", "")
        for state in self.answer()["states"].values():
            self.assertEqual(state["no_figures_because"], ["slab-deck: how high it is, which a push needs, is not known"])

    def test_a_floor_lies_evenly_on_a_long_beam(self):
        for long in (5.0, 24.0):
            at = {f"n{k}": (k / 2, 0.0, 0.0) for k in range(round(long * 2) + 1)}
            bars = [solve.Bar(f"b{k}", "beam-a", 1, "beam", "wood", False, f"n{k}", f"n{k + 1}", ("rect", 0.1, 0.2), (0, 1, 0)) for k in range(len(at) - 1)]
            rests = [name for k, name in enumerate(at) if k % 5 == 0]  # each 2.5 m, and a loose end
            one = study_loads._Line(bars, solve.Model(at, {}, bars, [solve.Link("g", n, (1, 0, 0), (1, 1), (1, 0), "beam-a") for n in rests]))
            on_bars, on_rests = dict.fromkeys(range(len(bars)), 0.0), dict.fromkeys(range(len(rests)), 0.0)
            for _, a, b, share in study_loads._laid([[(0.0, -1.0), (long, -1.0), (long, 1.0), (0.0, 1.0)]], [one]):
                for shares, parting in ((on_bars, one.stops[:-1]), (on_rests, one.halfway)):
                    for n, part in study_loads._over(parting, a, b):
                        shares[n] += share * part
            self.close(on_bars.values(), [0.5 / long] * len(bars), 1e-9)
            last = long - 2.5 * (len(rests) - 1) + 1.25
            self.close(on_rests.values(), [w / long for w in (1.25, *[2.5] * (len(rests) - 2), last)], 1e-9)

    def test_a_floor_on_beams_across_the_first(self):
        for long, count in ((24.0, 24), (2.4, 12)):
            lines = [study_loads._Line([bar], solve.Model({"a": a, "b": b}, {}, [bar], [])) for bar, a, b in (
                (solve.Bar("b", f"beam-{n}", 1, "beam", "wood", False, "a", "b", ("rect", 0.1, 0.2), (0, 1, 0)), *ends) for n, ends in enumerate(
                    [((0.0, -9.0, 0.0), (long, -9.0, 0.0)), *(((x, 0.0, 0.0), (x, 2.0, 0.0)) for x in ((n + 0.5) * long / count for n in range(count)))]))]
            by_line = dict.fromkeys(lines, 0.0)
            for one, *_, share in study_loads._laid([[(0.0, 0.0), (long, 0.0), (long, 2.0), (0.0, 2.0)]], lines):
                by_line[one] += share
            self.close(by_line.values(), [0, *[1 / count] * count], 1e-9)

    def test_what_tips_goes_into_forces_but_for_places_in_one_line(self):
        corners = {f"{x}{y}": (x, y, 1.0) for x in (0.0, 4.0) for y in (0.0, 4.0)}
        for name, six in study_loads._tipped(corners, (0, 800.0, 0)).items():  # about y: up on the left
            self.close(six, (0, 0, 100 if name.startswith("0") else -100, 0, 0, 0), 0.01)
        for places in ({"a": (0.0, 0.0, 1.0), "b": (0.0, 4.0, 1.0)}, {"a": (0.0, 0.0, 1.0)}):
            for six in study_loads._tipped(places, (0, 800.0, 0)).values():
                self.close(six, (0, 0, 0, 0, 800 / len(places), 0), 0.01)

    def test_a_floor_on_very_many_beams_is_laid_out_more_coarsely(self):
        lines = []
        for n in range(300):
            at = {"a": (n / 5, 0.0, 0.0), "b": (n / 5, 10.0, 0.0)}
            bar = solve.Bar("b", f"beam-{n}", 1, "beam", "wood", False, "a", "b", ("rect", 0.1, 0.2), (1, 0, 0))
            lines.append(study_loads._Line([bar], solve.Model(at, {}, [bar], [])))
        laid = study_loads._laid([[(-0.1, 0.0), (59.9, 0.0), (59.9, 10.0), (-0.1, 10.0)]], lines)
        self.assertLess(len(laid) * len(lines), 6e6)
        by_line = dict.fromkeys(lines, 0.0)
        for one, *_, share in laid:
            by_line[one] += share
        self.close(by_line.values(), [1 / 300] * 300, 0.4 / 300)

    def test_a_stiff_floor_keeps_its_places_together(self):
        state = self.state()
        model = state.model(self.given, {})
        plate = [k for k in model.links if k.of == "slab-deck"]
        self.assertEqual(len(plate), 6)  # three joists, each on the slab and on the beam
        moved = solve.settled(model, state.loads(self.doc, self.given, {}, 0.0), solve.OWN)[1]
        for one in plate:
            u, r = moved[plate[0].a], less(model.at[one.b], model.at[one.a])
            self.close(moved[one.b][:2], [u[0] - u[5] * r[1], u[1] + u[5] * r[0]], 1e-8)

    def test_a_load_that_misses_the_frame_gives_no_figures(self):
        for on, words in (("slab-ground", "rests on nothing in the frame"), ("wall-n-01", "rests on nothing in the frame")):
            self.study(("push, on: slab-deck", f"push, on: {on}"))
            for state in self.answer()["states"].values():
                self.assertIsNone(state["figures"])
                self.assertIn(words, state["no_figures_because"][0])
