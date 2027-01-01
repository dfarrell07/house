"""Studies: the runs and what is told of them, and the solver against formulas and, where it is installed, OpenSees."""

import importlib
import json
import math
import random
import re
import subprocess
import sys
import types
import unittest
from unittest import mock

from support import KINDS, ROOT, SEALED, HouseCase

from tools.house import frame, solve, states, studies, study_file, study_text
from tools.house.frame import less
from tools.house.solve import Loads, Unsolved, cross

E, FORCE = 8e9, 1000.0
GROUND = {"on": None, "form": "pile", "how": None, "ground": 0.0, "base": None, "in_ground": None}
STUDY = ROOT / "fixtures" / "example" / "studies" / "deck-post.yml"


SOLVERS = [solve.OWN]
try:
    SOLVERS.append(solve.opensees())
except solve.NotInstalled:
    pass


def made(*pieces, joints=(), supports=()):
    """A frame as `frame.build` gives it. A piece is (id, kind, its places, width, depth, more fields); node `id:n` is at the n-th place."""
    out = {"nodes": [], "members": [], "joints": [], "supports": [], "load_paths": [{"element": "slab-g", "form": "ground", "on": []}],
           "missing": [], "doubts": [], "left_out": []}
    for eid, kind, places, wide, deep, more in pieces:
        out["nodes"] += [{"id": f"{eid}:{n}", **dict(zip("xyz", p, strict=True))} for n, p in enumerate(places)]
        x, y, z = less(places[1], places[0])
        across = (1.0, 0.0, 0.0) if not (x or y) else (-y / math.hypot(x, y), x / math.hypot(x, y), 0.0)
        out["members"] += [{"id": f"{eid}/{n}", "of": eid, "line": 1, "kind": kind, "from": f"{eid}:{n - 1}", "to": f"{eid}:{n}", "material": "wood",
                            "pulls_only": False, **more, "section": {"shape": "rect", "width": wide, "depth": deep, "across": across}}
                           for n in range(1, len(places))]
    out["joints"] = [{"of": node.split(":")[0], "node": node, "to": to.split(":")[0], "to_node": to, "how": how} for node, to, how in joints]
    out["supports"] = [{"of": node.split(":")[0], "node": node, "on": "slab-g", "form": "ground", "how": "rests", "carried_by": [], **more}
                       for node, more in supports]
    return out


class Formulas(unittest.TestCase):
    """Each solver against the textbook, within 0.5%."""

    def solved(self, model, loads):
        """The solution by each solver; what holds the frame must carry all the load."""
        long = {bar.name: math.dist(model.at[bar.a], model.at[bar.b]) for bar in model.bars}
        down = sum(f[2] for f in loads.nodes.values()) + sum(f[2] * long[name] for name, f in loads.bars.items())
        found = [solve.settled(model, loads, solver) for solver in SOLVERS]
        for one in found:
            self.assertAlmostEqual(sum(solve.hold(k, model.at, one[1])[2] for k in model.links if k.ends), down, delta=1e-3)
            self.assertLess(solve.apart(found[0][1:], one[1:]), 1e-4)
        return found

    def near(self, value, wanted):
        self.assertAlmostEqual(value / wanted, 1, delta=0.005)

    def test_a_pile_pushed_at_its_top(self):
        for base in (None, -3.0):  # known to go deeper or not, it is held 1.5 m down
            places = [(0, 0, z) for z in (*([base] if base else []), 0.0, 2.4)]
            pile = made(("post-a", "pile", places, 0.25, 0.25, {}),
                        supports=[("post-a:0", {"on": None, "form": "pile", "how": None, "ground": 0.0, "base": base, "in_ground": base and 3.0})])
            model = solve.assemble(pile, {"wood": E}, depth=1.5)
            top = model.bars[-1].b
            for now, moved, forces in self.solved(model, Loads({top: (FORCE, 0, 0, 0, 0, 0)}, {})):
                self.near(moved[top][0], FORCE * 3.9**3 / 3 / (E * 0.25**4 / 12))
                self.near(max(solve.bend(bar, now.at, forces[bar.name])[1] for bar in now.bars), FORCE * 3.9 / (0.25**3 / 6))

    def test_a_beam_on_two_places(self):
        for long, turn in ((4.0, 0.0), (3.5, 0.6)):  # the middle of the second is in the middle of a bar
            places = [(0, 0, 0), (long * math.cos(turn), long * math.sin(turn), 0)]
            beam = made(("beam-a", "beam", places, 0.05, 0.2, {}), supports=[("beam-a:0", {}), ("beam-a:1", {})])
            model, inertia = solve.assemble(beam, {"wood": E}), 0.05 * 0.2**3 / 12
            loads = Loads({}, {bar.name: (0.0, 0.0, -FORCE) for bar in model.bars})
            for now, moved, forces in self.solved(model, loads):
                stress = [solve.bend(bar, now.at, forces[bar.name], loads.bars[bar.name]) for bar in now.bars]
                self.near(max(most for _, most, _ in stress), FORCE * long**2 / 8 * 0.1 / inertia)
                for (_, one), (two, _) in zip([s[0] for s in stress], [s[0] for s in stress][1:], strict=False):
                    self.assertAlmostEqual(one, two, delta=1e-3 * max(one, two, 1))  # no jump from one bar to the next
                if long == 4.0:
                    self.near(-min(six[2] for six in moved.values()), 5 * FORCE * long**4 / 384 / E / inertia)

    def test_a_beam_shorter_than_a_bar_moves_between_its_ends(self):
        """0.4 m of 20 mm across and 30 deep at 8 GPa on two places, with 1 kN on each metre: 5 w l^4 / (384 E I) at its middle, down or aside."""
        for turn, way, inertia, figure in ((0.0, (0, 0, -FORCE), 0.02 * 0.03**3 / 12, studies.SAG), (0.7, (0, 0, -FORCE), 0.02 * 0.03**3 / 12, studies.SAG),
                                           (0.0, (0, FORCE, 0), 0.03 * 0.02**3 / 12, studies.SIDEWAYS)):
            beam = made(("beam-a", "beam", [(0, 0, 0), (0.4 * math.cos(turn), 0.4 * math.sin(turn), 0)], 0.02, 0.03, {}),
                        supports=[("beam-a:0", {}), ("beam-a:1", {})])
            model = solve.assemble(beam, {"wood": E})
            loads = Loads({}, {bar.name: way for bar in model.bars})
            self.assertEqual(len(model.bars), 1)
            for now, moved, forces in self.solved(model, loads):
                self.near(studies._figures((now, moved, forces), loads)[figure][0], 5 * FORCE * 0.4**4 / 384 / E / inertia)

    def test_the_two_ways_of_a_section(self):
        beam = made(("beam-a", "beam", [(0, 0, 0), (4, 0, 0)], 0.05, 0.2, {}), supports=[("beam-a:0", {}), ("beam-a:1", {})])
        model = solve.assemble(beam, {"wood": E})
        for now, _, forces in self.solved(model, Loads({"beam-a/1@4": (0, FORCE, 0, 0, 0, 0)}, {})):  # P L / 4, on the flat
            self.near(max(solve.bend(bar, now.at, forces[bar.name])[1] for bar in now.bars), FORCE * 4 / 4 / (0.2 * 0.05**2 / 6))

    def test_bending_about_both_axes_peaks_between_the_peaks_of_each(self):
        """A bar of 0.5 m with a section of 0.1 m, and moments about both axes that are 0.875 N m at its middle, where their sum peaks."""
        at, force, spread = {"a": (0, 0, 0), "b": (0.5, 0, 0)}, (0, 2, -6, 0, 0.125, -0.875, 0, 6, -2, 0, 0.875, -0.125), (0, -16, 16)
        for shape in ("rect", "round"):
            bar = solve.Bar("p", "post-a", 1, "pile", "wood", False, "a", "b", (shape, 0.1, 0.1), (0, 0, 1))
            one = 0.05 / (0.1**4 * (math.pi / 64 if shape == "round" else 1 / 12))
            sampled = max((lambda m, n: math.hypot(*(one * v for v in (m, n))) if shape == "round" else one * (abs(m) + abs(n)))(
                -force[5] + force[1] * x - 8 * x * x, -force[4] - force[2] * x - 8 * x * x) for x in (k * 0.5 / 5000 for k in range(5001)))
            self.assertAlmostEqual(solve.bend(bar, at, force, spread)[1] / sampled, 1, delta=1e-6, msg=shape)
            self.assertAlmostEqual(sampled, 10500 if shape == "rect" else 12604, delta=1)

    def portal(self, pulls=True, braces=2):
        """Two posts 4 m apart and 3 m high that stand loose on a slab, a beam on them, and rods from the foot of each to the top of the other."""
        feet, tops = [(0, 0, 0), (4, 0, 0)], [(0, 0, 3), (4, 0, 3)]
        rods = [(f"brace-{n}", "brace", [feet[n], tops[1 - n]], 0.02, 0.02, {"pulls_only": pulls}) for n in range(braces)]
        joints = [("beam-a:0", "post-0:1", "rests"), ("beam-a:1", "post-1:1", "rests")]
        joints += [j for n in range(braces) for j in ((f"brace-{n}:0", f"post-{n}:0", "tied"), (f"brace-{n}:1", f"post-{1 - n}:1", "tied"))]
        # out of its own plane the frame is held by struts, which take no part, for they tip at both ends
        struts = [(f"beam-s{n}", "beam", [tops[n], (4 * n, 3, 3)], 0.1, 0.1, {}) for n in (0, 1)]
        joints += [(f"beam-s{n}:0", f"post-{n}:1", "rests") for n in (0, 1)]
        return made(*((f"post-{n}", "post", [feet[n], tops[n]], 0.2, 0.2, {}) for n in (0, 1)), ("beam-a", "beam", tops, 0.1, 0.3, {}), *rods, *struts,
                    joints=joints, supports=[("post-0:0", {}), ("post-1:0", {}), ("beam-s0:1", {}), ("beam-s1:1", {})])

    def test_a_portal_with_a_cross_that_only_pulls(self):
        give = 5e6
        model = solve.assemble(self.portal(), {"wood": E}, joint=give)
        for now, moved, forces in self.solved(model, Loads({"beam-a:0": (FORCE, 0, 0, 0, 0, 0)}, {})):
            self.assertEqual({bar.of for bar in now.bars if bar.slack}, {"brace-1"})
            pull = FORCE * 5 / 4  # in the rod of 5 m over a bay of 4
            self.near(max(row[6] for name, row in forces.items() if name.startswith("brace-0")), pull)
            rod, post = pull * 5 / (E * 0.02**2) + 2 * pull / give, FORCE * 3 / 4 * 3 / (E * 0.2**2)
            self.near(moved["post-1:1"][0], rod * 5 / 4 + post * 3 / 4)

    def test_a_brace_that_pushes_too_takes_its_half(self):
        for now, _, forces in self.solved(solve.assemble(self.portal(pulls=False), {"wood": E}, joint=5e6), Loads({"beam-a:0": (FORCE, 0, 0, 0, 0, 0)}, {})):
            self.assertFalse([bar for bar in now.bars if bar.slack])
            self.assertAlmostEqual(forces["brace-0/1.1"][6] / -forces["brace-1/1.1"][6], 1, delta=0.05)

    def flat(self, **more):
        """The same without the struts."""
        d = self.portal(**more)
        kept = {key: [x for x in d[key] if not x["of"].startswith("beam-s")] for key in ("members", "joints", "supports")}
        return d | kept | {"nodes": [n for n in d["nodes"] if not n["id"].startswith("beam-s")]}

    def test_a_portal_without_a_brace_falls_over(self):
        model = solve.assemble(self.flat(braces=0), {"wood": E})
        for solver in SOLVERS:
            with self.subTest(solver.name):
                with self.assertRaisesRegex(Unsolved, "nothing in the model holds it"):
                    solve.settled(model, Loads({"beam-a:0": (FORCE, 0, 0, 0, 0, 0)}, {}), solver)
                solve.settled(model, Loads({}, {"beam-a/1.4": (0, 0, -FORCE)}), solver)  # it stands under a load down alone

    def test_a_round_section(self):
        size, twist, deep, wide = solve.area(("round", 0.2, 0.2))
        self.near(size, math.pi * 0.01)
        self.assertAlmostEqual(deep, wide)
        self.near(twist, 2 * deep)
        self.near(solve.area(("rect", 0.1, 0.1))[1], 0.1406 * 0.1**4)

    def test_a_link_holds_by_a_rigid_arm(self):
        at = {"a": (0, 0, 0), "b": (0.3, -0.2, 0.5)}
        turn = (1e-3, -2e-3, 3e-3)
        whole = [0.1, 0.2, 0.3, *turn, *(p + q for p, q in zip((0.1, 0.2, 0.3), cross(turn, at["b"]), strict=True)), *turn]
        link = solve.Link("a", "b", solve.unit((1, 2, 3)), (7.0, 5.0), (3.0, 2.0))
        self.assertAlmostEqual(solve.hold(link, at, {"a": whole[:6], "b": whole[6:]})[2], 0, 12)
        self.assertAlmostEqual(solve.hold(link, at, {"a": whole[:6], "b": [*whole[6:8], whole[8] + 0.1, *turn]})[2], 0.1 * (5 + 2 * 9 / 14))

    def test_a_stiff_floor_turns_in_plan(self):
        corners = {"a": (-2, -2), "b": (2, -2), "c": (-2, 2), "d": (2, 2)}
        d = made(*((f"post-{n}", "pile", [(x, y, 0.0), (x, y, 2.0)], 0.2, 0.2, {}) for n, (x, y) in corners.items()), supports=[
            (f"post-{n}:0", GROUND) for n in corners])
        model = solve.assemble(d, {"wood": E}, depth=1.0, floors=[("slab-t", [f"post-{n}:1" for n in corners])])
        k = 3 * E * 0.2**4 / 12 / 3.0**3
        for _, moved, _ in self.solved(model, Loads({"post-d:1": (0, FORCE, 0, 0, 0, 0)}, {})):
            turn = FORCE * 2 / (k * 4 * 8)  # each pile is 8 ** 0.5 m from the middle
            for n, (x, y) in corners.items():
                for got, wanted in zip(moved[f"post-{n}:1"], (-turn * y, FORCE / 4 / k + turn * x), strict=False):
                    self.assertAlmostEqual(got, wanted, delta=0.002 * FORCE / k)

    def test_the_house_may_sway_less_than_what_stands_beside_it(self):
        corners = {"a": (-2, -2), "b": (2, -2), "c": (-2, 2), "d": (2, 2), "porch": (5, 0)}
        d = made(*((f"post-{n}", "pile", [(x, y, 0.0), (x, y, 2.0)], 0.2, 0.2, {}) for n, (x, y) in corners.items()), supports=[
            (f"post-{n}:0", GROUND) for n in corners])
        model = solve.assemble(d, {"wood": E}, depth=1.0, floors=[("slab-t", [f"post-{n}:1" for n in "abcd"])])
        loads, k = Loads({"post-a:1": (4 * FORCE, 0, 0, 0, 0, 0), "post-porch:1": (3 * FORCE, 0, 0, 0, 0, 0)}, {}), 3 * E * 0.2**4 / 12 / 3.0**3
        found = studies._figures(solve.settled(model, loads, solve.OWN), loads)
        shift, turn = FORCE / k, 4 * FORCE * 2 / (k * 4 * 8)
        for figure, value, of in (("largest sideways movement", 3 * FORCE / k, "post-porch"),
                                  ("largest sideways movement of slab-t", math.hypot(shift + 2 * turn, 2 * turn), "slab-t")):  # a corner of it
            self.near(found[figure][0], value)
            self.assertEqual(found[figure][1], of)

    def test_how_far_the_end_of_a_beam_turns(self):
        beam = made(("beam-a", "beam", [(0, 0, 0), (4, 0, 0)], 0.05, 0.2, {}), supports=[("beam-a:0", {}), ("beam-a:1", {})])
        model = solve.assemble(beam, {"wood": E})
        for _, moved, _ in self.solved(model, Loads({"beam-a:0": (0, 0, 0, 0, FORCE, 0)}, {})):
            self.near(moved["beam-a:0"][4], FORCE * 4 / 3 / (E * 0.05 * 0.2**3 / 12))
        beam = made(("beam-a", "beam", [(0, 0, 0), (0.4, 0, 0)], 0.05, 0.2, {}), supports=[("beam-a:0", {}), ("beam-a:1", {})])
        model = solve.assemble(beam, {"wood": E})  # of one bar
        for _, moved, _ in self.solved(model, Loads({}, {"beam-a/1": (0, 0, -FORCE)})):
            self.near(moved["beam-a:0"][4], FORCE * 0.4**3 / 24 / (E * 0.05 * 0.2**3 / 12))

    def test_a_part_pushed_askew(self):
        """One that is round bends most on the side it is pushed to, a square one in a corner."""
        for shape, inertia, far in (("round", math.pi * 0.2**4 / 64, 0.1), ("rect", 0.2**4 / 12, 0.1 * math.sqrt(2))):
            pile = made(("post-a", "pile", [(0, 0, 0), (0, 0, 2)], 0.2, 0.2, {}), supports=[("post-a:0", GROUND)])
            pile["members"][0]["section"]["shape"] = shape
            model = solve.assemble(pile, {"wood": E}, depth=1.0)
            for now, _, forces in self.solved(model, Loads({"post-a:1": (FORCE, FORCE, 0, 0, 0, 0)}, {})):
                self.near(max(solve.bend(bar, now.at, forces[bar.name])[1] for bar in now.bars), math.sqrt(2) * FORCE * 3 * far / inertia)

    def test_a_beam_in_balance_on_one_post_is_not_held(self):
        """Neither an even load nor a push sideways shows it: a stiff floor keeps the beam from swinging round. At 2.5 and at 4 m an uneven
        one down happens to balance too."""
        for half in (2, 2.5, 4):
            d = made(("post-a", "pile", [(0, 0, 0), (0, 0, 2)], 0.2, 0.2, {}), ("post-b", "pile", [(0, 3, 0), (0, 3, 2)], 0.2, 0.2, {}),
                     ("beam-a", "beam", [(-half, 0, 2), (0, 0, 2), (half, 0, 2)], 0.1, 0.2, {}), joints=[("beam-a:1", "post-a:1", "rests")],
                     supports=[("post-a:0", GROUND), ("post-b:0", GROUND)])
            model = solve.assemble(d, {"wood": E}, depth=1.0, floors=[("slab-t", ["beam-a:0", "beam-a:2", "post-b:1"])])
            for solver in SOLVERS:
                with self.subTest(solver.name, half=half), self.assertRaisesRegex(Unsolved, "under a small"):
                    solve.steady(model, solver)

    def test_a_single_pile_is_held(self):
        """All of it is on one line, which a twist does not move."""
        d = made(("post-a", "pile", [(0, 0, 0), (0, 0, 2)], 0.2, 0.2, {}), supports=[("post-a:0", GROUND)])
        for solver in SOLVERS:
            solve.steady(solve.assemble(d, {"wood": E}, depth=1.0), solver)

    def test_the_force_along_a_brace_that_is_pulled_or_pushed(self):
        model = solve.assemble(self.portal(pulls=False, braces=1), {"wood": E}, joint=5e6)
        for push in (FORCE, -FORCE):
            loads = Loads({"beam-a:0": (push, 0, 0, 0, 0, 0)}, {})
            for solution in self.solved(model, loads):
                value, of = studies._figures(solution, loads)["largest force along a brace"]
                self.near(value, FORCE * 5 / 4)
                self.assertEqual(of, "brace-0")

    def test_two_solutions_in_which_no_bar_carries_anything_are_alike(self):
        """The load goes straight into the supports: what is left in the bars is the noise of each program, not a difference."""
        moved, still = {"a": [2e-4, 0, 0, 0, 0, 0]}, [0.0] * 5
        self.assertLess(solve.apart((moved, {"b": [3e-13, *still]}), (moved, {"b": [-7e-13, *still]})), 1e-6)
        self.assertGreater(solve.apart((moved, {"b": [3.0, *still]}), (moved, {"b": [3.1, *still]})), 0.03)
        self.assertGreater(solve.apart((moved, {"b": still + [0.0]}), ({"a": [3e-4, 0, 0, 0, 0, 0]}, {"b": still + [0.0]})), 0.3)

    def test_the_pull_off_a_ledger(self):
        """A beam beside a wall at one end and on a post at the other, pushed away from the wall there: its fastening takes that."""
        d = made(("beam-a", "beam", [(0, 0, 3), (0, 4, 3)], 0.05, 0.2, {}), ("post-a", "post", [(0, 4, 0), (0, 4, 3)], 0.2, 0.2, {}),
                 joints=[("beam-a:1", "post-a:1", "rests")], supports=[("beam-a:0", {"how": "beside"}), ("post-a:0", {})])
        loads = Loads({"beam-a:0": (0, FORCE, -FORCE, 0, 0, 0)}, {})
        for solution in self.solved(solve.assemble(d, {"wood": E}, joint=5e6), loads):
            found = studies._figures(solution, loads)
            self.near(found[studies.OFF][0], FORCE)
            self.assertEqual((found[studies.OFF][1], found[studies.SLIDE][0] < 1), ("beam-a", True))

    def test_what_buckles_a_post_or_a_brace(self):
        """A brace between two places where it is held, a post over twice its whole length, each about its weaker side; a rod and a beam have none."""
        d = made(("post-a", "pile", [(0, 0, 0), (0, 0, 1), (0, 0, 4)], 0.2, 0.1, {}), ("brace-a", "brace", [(3, 0, 0), (0, 0, 1)], 0.05, 0.15, {}),
                 ("brace-r", "brace", [(3, 0, 0), (0, 0, 4)], 0.02, 0.02, {"pulls_only": True}), ("beam-a", "beam", [(0, 0, 4), (2, 0, 4)], 0.1, 0.1, {}),
                 joints=[("brace-a:1", "post-a:1", "tied"), ("beam-a:0", "post-a:2", "rests")], supports=[("post-a:0", GROUND)])
        model = solve.assemble(d, {"wood": E}, joint=5e6, depth=1.0)
        found, by = studies._buckles(model), {}
        for bar in model.bars:
            if bar.name in found:
                by.setdefault(bar.of, []).append(found[bar.name])
        self.assertEqual({of: len(rows) for of, rows in by.items()}, {"post-a": 10, "brace-a": 7})
        # the brace holds the pile along x alone, so that it is no pin: 5 m from 1 m below the ground, with a top that sways
        for value, wide, deep, long in ((min(by["post-a"]), 0.2, 0.1, 10), (max(by["post-a"]), 0.2, 0.1, 10), (by["brace-a"][3], 0.15, 0.05, math.sqrt(10))):
            self.near(value, math.pi**2 * E * wide * deep**3 / 12 / long**2)

    def test_rods_that_a_heavy_load_slackens_pull_again(self):
        """Both rods are pushed by the weight; the push then makes one of them pull, and only that is judged."""
        model = solve.assemble(self.portal(), {"wood": E}, joint=5e6)
        loads = Loads({"beam-a:0": (FORCE, 0, -300 * FORCE, 0, 0, 0), "beam-a:1": (0, 0, -300 * FORCE, 0, 0, 0)}, {})
        for now, moved, _ in self.solved(model, loads):
            self.assertEqual(len({bar.of for bar in now.bars if bar.slack}), 1)
            self.assertLess(abs(moved["beam-a:0"][0]), 0.01)

    def test_a_frame_is_held_or_not_whatever_the_load(self):
        for solver in SOLVERS:
            solve.steady(solve.assemble(self.portal(), {"wood": E}, joint=5e6), solver)

    def test_frames_of_all_kinds_are_in_balance(self):
        """What holds a frame answers all that lies on it, whatever its angles, its fastenings and its rods."""
        rng = random.Random(60)
        for n in range(60):
            turn, high, step = rng.uniform(0, 2 * math.pi), rng.uniform(1.5, 3), rng.uniform(1.5, 3)
            at = [(step * k * math.cos(turn) - (k % 2) * math.sin(turn), step * k * math.sin(turn) + (k % 2) * math.cos(turn)) for k in range(3)]
            piles = [(f"post-{k}", "pile", [(*p, 0), (*p, high / 3), (*p, high)], 0.2, rng.uniform(0.1, 0.3), {}) for k, p in enumerate(at)]
            beams = [(f"beam-{k}", "beam", [(*at[k], high), (*at[k + 1], high)], 0.1, 0.2, {}) for k in (0, 1)]
            braces = [(f"brace-{k}", "brace", [(*at[k], high / 3), (*at[k + 1], high)], 0.05, 0.1, {"pulls_only": rng.random() < 0.5}) for k in (0, 1)]
            joints = [(f"{kind}-{k}:{end}", f"post-{k + end}:{2 if kind == 'beam' or end else 1}", how)
                      for kind, how in (("beam", "rests"), ("brace", "tied")) for k in (0, 1) for end in (0, 1)]
            model = solve.assemble(made(*piles, *beams, *braces, joints=joints, supports=[(f"post-{k}:0", GROUND) for k in range(3)]),
                                   {"wood": rng.uniform(5e9, 2e10)}, joint=10 ** rng.uniform(4, 9), depth=rng.uniform(0.3, 1.5))
            loads = Loads({f"post-{k}:2": tuple(rng.uniform(-100, 100) for _ in range(6)) for k in range(3)},
                          {bar.name: tuple(rng.uniform(-100, 100) for _ in range(3)) for bar in model.bars if bar.kind != "brace"})
            on = [(model.at[name], six) for name, six in loads.nodes.items()]
            for bar in model.bars:
                a, b = model.at[bar.a], model.at[bar.b]
                on += [([(p + q) / 2 for p, q in zip(a, b, strict=True)], [math.dist(a, b) * f for f in loads.bars.get(bar.name, (0, 0, 0))] + [0] * 3)]
            with self.subTest(n):
                found = [solve.settled(model, loads, solver) for solver in SOLVERS]
                back = [(model.at[k.b], solve.hold(k, model.at, found[0][1])) for k in model.links if k.ends]
                (force, turned), (its_force, its_turned) = ([[sum(row[k] for row in rows) for k in range(3)] for rows in (
                    [six[:3] for _, six in some], [[u + v for u, v in zip(cross(p, six[:3]), six[3:], strict=True)] for p, six in some])] for some in (on, back))
                for one, two in ((force, its_force), (turned, its_turned)):
                    self.assertLess(math.dist(one, two) / math.hypot(*one), 1e-8)
                self.assertLess(solve.apart(found[0][1:], found[-1][1:]), 1e-4)

    def test_what_nothing_holds_is_named_by_the_push_that_moves_it_farthest(self):
        roundabout = made(*((f"post-{n}", "post", [(2 * n, 0, 0), (2 * n, 0, 2)], 0.2, 0.2, {}) for n in range(3)),  # on the pile in its middle
                          supports=[("post-0:0", {}), ("post-1:0", GROUND), ("post-2:0", {})])
        for d, push, floors in ((self.portal(braces=0), "push toward 0 deg", ()), (self.flat(), "push toward 90 deg", ()),
                                (self.portal(braces=1), "push toward 180 deg", ()),  # one rod holds one way
                                (roundabout, "twist", [("slab-t", [f"post-{n}:1" for n in range(3)])])):
            for solver in SOLVERS:
                with self.subTest(push, solver=solver.name), self.assertRaisesRegex(Unsolved, f"under a small {push}: .*nothing in the model holds it that way"):
                    solve.steady(solve.assemble(d, {"wood": E}, 5e6, 1.0, floors), solver)

    def test_a_push_along_a_beam_spread_over_its_places(self):
        """The largest force is that at one place, not the sum."""
        for count in (2, 5):
            places = [(4 * k / (count - 1), 0, 0) for k in range(count)]
            model = solve.assemble(made(("beam-a", "beam", places, 0.1, 0.2, {}), supports=[(f"beam-a:{k}", {}) for k in range(count)]), {"wood": E})
            loads = Loads({}, {bar.name: (0, FORCE / 4, FORCE / 4) for bar in model.bars})
            found = studies._figures(solve.settled(model, loads, solve.OWN), loads)
            for figure in ("largest pull at one place on a support", "largest sideways force at one place where a part only rests"):
                self.near(found[figure][0], {2: FORCE / 2, 5: FORCE * 2 / 7}[count])  # 2/7: a beam over four equal spans

    def test_a_rod_that_goes_slack_makes_no_other_part_anew(self):
        model = solve.assemble(self.portal(), {"wood": E}, joint=5e6)
        for kept in (solve._part, solve._order, solve._factored):
            kept.cache_clear()
        solve.OWN.solve(model, Loads({}, {}))
        parts = solve._part.cache_info().misses
        rod = next(bar.name for bar in model.bars if bar.pulls_only)
        solve.OWN.solve(model._replace(bars=[bar._replace(slack=bar.name == rod) for bar in model.bars]), Loads({}, {}))
        self.assertEqual((solve._part.cache_info().misses - parts, solve._order.cache_info().misses), (1, 1))

    def test_rods_that_go_slack_and_tight_in_turn(self):
        model = solve.assemble(self.portal(), {"wood": E}, joint=5e6)
        turning = solve.Solver("", lambda now, _: ({}, {bar.name: [1.0 if bar.slack else -1e9] * 12 for bar in now.bars}))
        with self.assertRaisesRegex(Unsolved, "slack and tight in turn"):
            solve.settled(model, Loads({}, {}), turning)


class Assembly(unittest.TestCase):
    def test_a_share_just_over_one_is_named_though_it_rounds_to_one(self):
        """The row says 1 for 1.004, and the warning is of what is above 1."""
        figure, broken = studies.BUCKLING["post"], studies.BENDING_IN.format("brace-a")
        state = types.SimpleNamespace(clear=None, frame={"members": [], "joints": [], "missing": []}, why=[], lacks={}, look=[])
        for share in (0.999, 1.0, 1.004, 1.5):
            with self.subTest(share):
                run = {studies.SIDEWAYS: (0.0, None), studies.SAG: (0.0, None), figure: (share, ("post-a", None)), broken: (share, ("brace-a", None))}
                past, _ = studies._warnings({"loads": []}, {"as-built": state}, {"as-built": [run]})
                said = [text for text in past if "post-a" in text or "brace-a" in text]
                self.assertEqual(len(said), 3 if share > 1 else 0, said)  # the post, and the brace at best and in some run
                if share == 1.004:
                    self.assertTrue(all("1.004 " in text for text in said), said)

    def test_where_the_frame_ends_must_be_a_fixed_point(self):
        for more, paths, words in (
                ({"on": None, "form": None}, {}, "nothing says what carries beam-a"),
                ({"on": "slab-f", "form": "floor"}, {"slab-f": ("floor", [])}, "nothing says what carries slab-f"),
                ({"on": "slab-f", "form": "floor"}, {"slab-f": ("floor", ["beam-b"])}, "which beam-b carries"),
                ({"how": None}, {}, "a height is missing"),
                ({"on": "wall-a", "form": "wall"}, {"wall-a": (None, ["slab-g"])}, None),
                ({"on": "wall-a", "form": "wall"}, {"wall-a": (None, [])}, None)):
            d = made(("beam-a", "beam", [(0, 0, 0), (4, 0, 0)], 0.05, 0.2, {}), supports=[("beam-a:0", more), ("beam-a:1", {})])
            d["load_paths"] += [{"element": eid, "form": form, "on": on} for eid, (form, on) in paths.items()]
            with self.subTest(words):
                if words:
                    with self.assertRaisesRegex(Unsolved, words):
                        solve.assemble(d, {"wood": E})
                else:
                    self.assertEqual(len(solve.assemble(d, {"wood": E}).links), 2)

    def test_a_pile_shorter_than_the_depth_assumed_is_refused(self):
        pile = {"on": None, "form": "pile", "how": None, "ground": 0.0, "base": -1.0, "in_ground": 1.0}
        d = made(("post-a", "pile", [(0, 0, -1), (0, 0, 0), (0, 0, 2)], 0.25, 0.25, {}), supports=[("post-a:0", pile)])
        with self.assertRaisesRegex(Unsolved, "post-a goes 1.00 m into the ground, less than the fixed_depth of 1.50 m"):
            solve.assemble(d, {"wood": E}, depth=1.5)
        self.assertEqual(solve.assemble(d, {"wood": E}, depth=1.0).at["post-a:held"], (0, 0, -1))

    def test_what_cannot_be_put_in_a_model_is_refused(self):
        for how, depth, floors, words in ((None, 2.5, (), "how brace-a meets post-a is not known: a height is missing"),
                                          ("tied", 1.0, (), "something is fastened to post-a deeper in the ground than the fixed_depth of 1.00 m"),
                                          ("tied", 2.5, [("slab-t", ["post-a:2"])], "slab-t rests on one place only")):
            d = made(("post-a", "pile", [(0, 0, -3), (0, 0, -2), (0, 0, 2)], 0.25, 0.25, {}), ("brace-a", "brace", [(0, 0, -2), (2, 0, 0)], 0.1, 0.1, {}),
                     joints=[("brace-a:0", "post-a:1", how)], supports=[("post-a:0", GROUND | {"base": -3.0, "in_ground": 3.0})])
            with self.subTest(words), self.assertRaisesRegex(Unsolved, words):
                solve.assemble(d, {"wood": E}, 5e6, depth, floors)

    def test_a_beam_without_end_is_refused(self):
        d = made(("beam-a", "beam", [(0, 0, 0), (1e9, 0, 0)], 0.05, 0.2, {}), supports=[("beam-a:0", {}), ("beam-a:1", {})])
        with self.assertRaisesRegex(Unsolved, "more than 20000 pieces"):
            solve.assemble(d, {"wood": E})

    def test_opensees_is_asked_for_where_it_is_not_there_or_of_another_version(self):
        for version, words in (({"return_value": "3.7.0.0"}, "version 3.7.0.0 is there"),
                               ({"side_effect": importlib.metadata.PackageNotFoundError("openseespy")}, "No package")):
            with mock.patch.object(importlib.metadata, "version", **version), self.assertRaises(solve.NotInstalled) as caught:
                solve.opensees()
            self.assertRegex(str(caught.exception), rf"^a study is checked with OpenSees 3\.8\.0\.0, .*{words}.*\.venv/bin/pip install openseespy==3\.8\.0\.0$")


class StudyCase(HouseCase):
    """The example with a deck on three joists, which is solved in no time."""

    def setUp(self):
        super().setUp()
        self.edit("slabs.yml", "spacing: 0.4 m\n    count: 8", "spacing: 1.4 m\n    count: 3")
        self.file = self.house / "studies" / "deck-post.yml"
        self.text = self.file.read_text()

    def study(self, *changes):
        text = self.text
        for old, new in changes:
            self.assertIn(old, text)
            text = text.replace(old, new)
        self.file.write_text(text)

    def told(self):
        return study_file.validate_studies(self.house, KINDS, SEALED)

    def answer(self, **kw):
        self.assertEqual(self.told(), [])
        return studies.build(self.house, KINDS, SEALED, "deck-post", **kw)

    def tower(self, wall=None, foot="form: pile, ground: 0 m, base: -4 m", load="{kind: push, on: slab-t, toward: [0 deg], low: 10 kN, high: 10 kN, source: guess}"):
        """A floor of 4 x 4 m on five joists, two beams and four piles 2 m high, a wall across it, and a study of these alone."""
        posts = [(n, x, y) for n, x, y in (("a", 20, 1), ("b", 24, 1), ("c", 20, 5), ("d", 24, 5))]
        pine = "width: 0.1 m, height: 0.2 m, material: treated pine"
        self.more("posts", *(f"id: post-{n}, level: lv-1, at: [{x} m, {y} m], width: 0.25 m, depth: 0.25 m, {foot}, top: 2 m, material: treated pine"
                             for n, x, y in posts))
        self.more("beams", f"id: beam-s, level: lv-1, path: [[20 m, 1 m], [24 m, 1 m]], top: 2.2 m, on: [post-a, post-b], {pine}",
                  f"id: beam-t, level: lv-1, path: [[20 m, 5 m], [24 m, 5 m]], top: 2.2 m, on: [post-c, post-d], {pine}",
                  f"id: beam-j, level: lv-1, path: [[20 m, 1 m], [20 m, 5 m]], spacing: 1 m, count: 5, top: 2.4 m, on: [beam-s, beam-t], {pine}")
        square = "outline: [[20 m, 1 m], [24 m, 1 m], [24 m, 5 m], [20 m, 5 m]]"
        self.more("slabs", f"id: slab-t, level: lv-1, form: floor, top: 2.42 m, thickness: 0.02 m, on: [beam-j], {square}",
                  f"id: slab-pad, level: lv-1, form: footing, top: 0 m, thickness: 0.3 m, {square.replace('24', '25').replace('20', '19').replace('[1', '[0')}")
        if wall:
            self.add("levels", "id: lv-2, building: bld-main, order: 2, elevation: 2.42 m")
            self.more("walls", f"id: wall-t, level: lv-2, path: [[22 m, 1 m], [22 m, 5 m]], thickness: 0.1 m, height: {wall}, on: [slab-t]")
        self.fine()
        self.study(*self.NARROW[:2], ("low: 1 m, high: 2 m", "low: 1 m, high: 1 m"), ("on: slab-deck, source", "on: slab-t, source"),
                   ("states: [as-built, deck-post]", "states: [as-built]"))
        text = self.file.read_text()
        self.file.write_text(f"{text[:text.index('loads:')]}loads:\n  - {load}\n{text[text.index('stiff_floors:'):]}")

    def pair(self, base=", base: -3 m"):
        """A floor of 2 x 2 m on a beam of 2 m on two piles of 0.2 m that stand 2 m out of the ground."""
        self.more("posts", *(f"id: post-{n}, level: lv-1, at: [{x} m, 1 m], width: 0.2 m, depth: 0.2 m, top: 2 m, form: pile, ground: 0 m{base}, "
                             "material: treated pine" for n, x in (("a", 20), ("b", 22))))
        self.more("beams", "id: beam-t, level: lv-1, path: [[20 m, 1 m], [22 m, 1 m]], width: 0.1 m, height: 0.2 m, top: 2.2 m, on: [post-a, post-b], "
                           "material: treated pine")
        self.more("slabs", "id: slab-t, level: lv-1, form: floor, top: 2.3 m, thickness: 0.1 m, on: [beam-t], "
                           "outline: [[20 m, 0 m], [22 m, 0 m], [22 m, 2 m], [20 m, 2 m]]")

    def pair_with(self, *loads, densities=()):
        """The answer of a study of these loads on that floor."""
        self.pair()
        self.fine()
        self.study(*self.NARROW[:2], ("low: 8 MPa, best: 12 MPa, high: 16 MPa", "low: 12 MPa, high: 12 MPa"), ("low: 1 m, high: 2 m", "low: 1 m, high: 1 m"),
                   ("on: slab-deck, source", "on: slab-t, source"), ("states: [as-built, deck-post]", "states: [as-built]"))
        text = self.file.read_text()
        rows = [f"  - {{{row}{'' if 'weight' in row else ', source: guess'}}}\n" for row in (*densities, *loads)]
        self.file.write_text(text[:text.index("loads:")] + "".join([*rows[:len(densities)], "loads:\n", *rows[len(densities):]]))
        return self.answer()

    NARROW = (("low: 6 GPa, best: 8 GPa, high: 11 GPa", "low: 8 GPa, high: 8 GPa"), ("low: 1 kN/mm, best: 5 kN/mm, high: 10 kN/mm", "low: 5 kN/mm, high: 5 kN/mm"),
              ("low: 0.5 kPa, best: 2 kPa, high: 4 kPa", "low: 1 kPa, high: 3 kPa"), ("low: 1 kN, high: 3 kN", "low: 2 kN, high: 2 kN"),
              ("[0 deg, 90 deg, 180 deg, 270 deg]", "[0 deg]"))  # two ranges are left: the load down, and the limit


class Answer(StudyCase):
    def figures(self, answer, sid):
        return {row["figure"]: row for row in answer["states"][sid]["figures"]}

    def test_the_third_post_against_the_deck_as_it_is(self):
        self.study(*self.NARROW)
        answer = self.answer()
        self.assertEqual((answer["runs"]["count"], answer["cases"]), (9, ["down", "down and push toward 0 deg"]))
        before, after = (self.figures(answer, s) for s in ("as-built", "deck-post"))
        beam = "largest bending stress in beam-deck"
        for row in (*before.values(), *after.values()):
            self.assertLessEqual(row["low"], row["best"])
            self.assertLessEqual(row["best"], row["high"])
        self.assertLess(after[beam]["best"], before[beam]["best"] / 2)
        self.assertEqual(before["largest bending stress in a beam"]["element"], "beam-deck-joists")
        self.assertAlmostEqual(before[beam]["high"] / before[beam]["low"], 3 * 2, delta=0.3)  # three times the load, half the limit, the same push
        ranking = {row["figure"]: row["order"] for row in answer["ranking"]}
        self.assertEqual(ranking[beam], "deck-post < as-built")
        self.assertIn("largest push along a post against what buckles it", before)  # but it says nothing of which braces are best
        self.assertNotIn("largest push along a post against what buckles it", ranking)
        self.assertNotIn("largest bending stress in beam-deck-joists", before)  # it would repeat that of its kind
        joist = "largest bending stress in a beam"  # w l^2 / 8 of the middle one, less for its overhang and the give of the beam
        span = 2000 * 1.4 * 2.7**2 / 8 / (0.045 * 0.145**2 / 6) / 12e6
        self.assertAlmostEqual(before[joist]["best"], span, delta=0.06 * span)

    def test_the_room_that_the_braces_of_each_state_leave(self):
        """Also of a state that gets no figures, as here, where nobody knows how stiff the wood is."""
        self.study(*self.NARROW, ("name: stiffness, materials: [treated pine]", "name: stiffness, materials: [oak]"))
        rows = self.answer()["gaps_with_braces"]
        self.assertEqual({s: [row["between"] for row in found] for s, found in rows.items()}, {
            "as-built": [["post-deck-1", "post-deck-2"]], "deck-post": [["post-deck-1", "post-deck-3"], ["post-deck-2", "post-deck-3"]]})
        # The 0.45 m cutoff put the walker below this continuous deck. All braces are below its top.
        self.assertEqual(rows["as-built"][0]["no_figures_because"], ["nothing above the walking surface limits the height"])
        text = (self.house / "spec" / "slabs.yml").read_text()
        (self.house / "spec" / "slabs.yml").write_text(text[:text.index("braces:\n")] + text[text.index("posts:\n"):])
        self.assertNotIn("gaps_with_braces", self.answer())

    def test_a_push_on_a_wall_pulls_at_the_piles_behind_it(self):
        for wall, arm in (("3 m", 3.92 - 2.1), ("6 m", 5.42 - 2.1)):  # from the axis of the beams, where the push goes in, up to its middle
            self.doCleanups(), self.setUp()
            self.tower(wall, load="{kind: push, on: wall-t, toward: [0 deg], low: 10 kN, high: 10 kN, source: guess}")
            found = self.figures(self.answer(), "as-built")
            for figure in ("largest pull at one place on a support", "largest push along a post"):  # two piles 4 m from the other two
                self.assertAlmostEqual(found[figure]["best"], 10 * arm / 4 / 2, delta=0.02)
            self.assertAlmostEqual(found["largest sideways force at one place where a part only rests"]["best"], 10 / 4, delta=0.1)  # a beam on a pile

    def test_the_push_along_a_post(self):
        self.tower(load="{kind: down, on: slab-t, low: 40 kN, high: 80 kN, source: guess}")
        row = self.figures(self.answer(), "as-built")["largest push along a post"]
        self.close([row[k] for k in ("low", "best", "high")], (10, 15, 20), 0.05)
        self.assertEqual(row["unit"], "kN")

    def test_a_part_bent_past_its_limit_and_a_pile_without_a_base_are_named(self):
        for foot, deep in (("form: pile, ground: 0 m, base: -4 m", False), ("form: pile, ground: 0 m", True)):
            self.doCleanups(), self.setUp()
            self.tower(foot=foot, load="{kind: down, on: slab-t, low: 40 kN, high: 80 kN, source: guess}")
            answer = self.answer()
            said = "\n".join(answer["past_a_limit"] + answer.get("warnings", []))
            self.assertRegex(said, r"as-built: beam-j bends to 1\.9 times its limit in some run, and [1-9] more parts past theirs")
            self.assertEqual("nobody gave the `base` of post-a, post-b, post-c, post-d: " in said, deep)

    def test_a_thin_post_whose_top_may_sway_is_named(self):
        """Posts of 0.1 m, 3 m from where they are held, under 10 to 20 kN: half of what buckles them on pins, twice that if their tops sway."""
        self.tower(load="{kind: down, on: slab-t, low: 40 kN, high: 80 kN, source: guess}")
        posts = self.house / "spec" / "posts-more.yml"
        posts.write_text(posts.read_text().replace("0.25 m", "0.1 m"))
        answer = self.answer()
        row = self.figures(answer, "as-built")["largest push along a post against what buckles it"]
        self.assertAlmostEqual(row["high"], 20e3 / (math.pi**2 * 8e9 * 0.1**4 / 12 / 6**2), delta=0.01)
        self.assertRegex("\n".join(answer["past_a_limit"]), "as-built: post-[a-d] is pushed with [0-9.]+ times what buckles it at the best numbers and 1.1 at most, .*free to sway at its top")

    def test_loose_posts_get_no_figures_though_the_load_is_even(self):
        self.tower(foot="on: [slab-pad], ground: 0 m", load="{kind: down, on: slab-t, low: 1 kPa, high: 1 kPa, source: guess}")
        for solver in SOLVERS:
            with self.subTest(solver.name), mock.patch.object(solve, "OWN", solver):
                state = self.answer()["states"]["as-built"]
                self.assertIsNone(state["figures"])
                self.assertRegex(state["no_figures_because"][0], "under a small push toward .* deg: beam-j would .*nothing in the model holds it .*little$")

    def test_a_deck_that_stands_once_its_floor_is_stiff(self):
        """Braces on three of its four sides: without a stiff floor the posts of the fourth swing."""
        brace = ("id: brace-{0}{1}, level: lv-1, path: [[{2} m, {3} m], [{4} m, {5} m]], heights: [0.2 m, 1.8 m], width: 0.05 m, depth: 0.15 m, "
                 "ties: [post-{0}, post-{1}], material: treated pine")
        self.tower(foot="on: [slab-pad], ground: 0 m")
        self.more("braces", *(brace.format(*one) for one in (("a", "b", 20, 1.15, 24, 1.15), ("a", "c", 20.15, 1, 20.15, 5), ("b", "d", 24.15, 1, 24.15, 5))))
        self.assertIsNotNone(self.answer()["states"]["as-built"]["figures"])
        text = self.file.read_text()
        self.file.write_text(text[:text.index("stiff_floors:")])
        self.assertRegex(self.answer()["states"]["as-built"]["no_figures_because"][0],
                         r"^under a small push toward .* deg: beam-\w would move more .* With slab-t in `stiff_floors` it is held: list it if .*$")

    def test_a_state_that_its_loads_move_far_keeps_its_figures_and_is_named(self):
        """Else one run too many at the high end of the loads takes a state, and most often the house as it is, out of the comparison."""
        push = "{{kind: push, on: slab-t, toward: [0 deg], low: 10 kN, high: {} kN, source: guess}}"
        self.tower(load=push.format(20))
        self.assertNotIn("moves up to", json.dumps(self.answer()))
        self.doCleanups(), self.setUp()
        self.tower(load=push.format(800))
        answer = self.answer()
        row = self.figures(answer, "as-built")["largest sideways movement"]
        self.assertGreater(row["high"], 500)
        runs = answer["runs"]["count"]
        self.assertTrue([text for text in answer["warnings"] if re.match(
            rf"as-built: {row['element']} moves up to 0\.\d+ m, and more than 0\.5 m in \d of {runs} runs: take that as far too much", text)])
        self.doCleanups(), self.setUp()
        self.tower(load=push.format(20000))
        state = self.answer()["states"]["as-built"]
        self.assertIsNone(state["figures"])
        self.assertRegex(state["no_figures_because"][0], "^under push toward 0 deg.*: beam-j would move more than 5 m, so nothing")

    def test_two_loads_of_a_kind_on_one_element(self):
        """What always lies there and what comes and goes, and a push of another size for another direction."""
        load = "{{name: {}, kind: down, on: slab-t, low: {}, high: {}, source: guess}}"
        push = "{{name: from {}, kind: push, on: slab-t, toward: [{} deg], low: {} kN, high: {} kN, source: guess}}"
        self.tower(load="\n  - ".join((load.format("boards", "20 kN", "20 kN"), load.format("people", "0 kN", "60 kN"),
                                       push.format("the left", 0, 1, 1), push.format("the right", 180, 2, 2))))
        answer = self.answer()
        self.assertEqual([row["of"] for row in answer["loads"]], ["boards", "people", "from the left", "from the right"])
        found = self.figures(answer, "as-built")
        self.assertEqual(found["largest sideways movement"]["case"], "down and push toward 180 deg")
        lever = 2 * (2.41 - 2.1) / 4 / 2
        self.close([found["largest push along a post"][k] for k in ("low", "high")], (5 + lever, 20 + lever), 0.1)

    def test_it_says_whether_all_combinations_were_tried(self):
        self.study(*self.NARROW[1:])
        self.assertRegex(self.answer()["runs"]["how"], "^every combination of the low and the high ends.*goes below its `low` between them")
        with mock.patch.object(studies, "ALL", 0):
            answer = self.answer()
        self.assertIn("the ends of each figure may lie further out, and the states may come in another order", answer["runs"]["how"])

    def test_one_range_at_a_time_still_finds_the_worst_of_a_plain_frame(self):
        self.tower(load="{kind: down, on: slab-t, low: 1 kPa, high: 3 kPa, source: guess}\n"
                        "  - {kind: push, on: slab-t, toward: [0 deg], low: 1 kN, high: 10 kN, source: guess}")
        text = self.file.read_text()
        for old, new in (("low: 8 GPa, high: 8 GPa", "low: 6 GPa, high: 11 GPa"), ("low: 1 m, high: 1 m", "low: 0.5 m, high: 2 m")):
            self.assertIn(old, text)
            text = text.replace(old, new)
        self.file.write_text(text)
        every = self.figures(self.answer(), "as-built")
        with mock.patch.object(studies, "ALL", 0):
            some = self.figures(self.answer(), "as-built")
        for figure in ("largest movement down", "largest sideways movement", "largest bending stress in beam-s", "largest bending stress in a pile"):
            self.close((some[figure]["low"] / every[figure]["low"], some[figure]["high"] / every[figure]["high"]), (1, 1), 0.02)

    def test_what_to_measure_first(self):
        """A stress goes with 1 / the limit and a sway of wood alone with 1 / its stiffness, so from the low to the high end they change by
        12/8 - 12/16 and 8/6 - 8/11 of what they are at the best."""
        self.tower()
        self.file.write_text(self.file.read_text().replace("low: 8 GPa, high: 8 GPa", "low: 6 GPa, best: 8 GPa, high: 11 GPa"))
        rows = self.answer()["measure_first"]
        self.assertNotIn("measure_first", self.answer(members=True))
        with mock.patch.object(studies, "ALL", 0):
            self.assertEqual(self.answer()["measure_first"], rows)
        self.assertEqual([row["of"] for row in rows], ["bending_limit of treated pine", "stiffness of treated pine"])
        self.assertEqual([row["largest bending stress in a pile"] for row in rows], [0.75, 0.0])
        self.assertEqual(rows[0]["largest sideways movement"], 0.0)
        self.assertAlmostEqual(rows[1]["largest sideways movement"], 8 / 6 - 8 / 11, delta=0.02)

    def test_what_it_does_not_cover_is_always_said(self):
        self.study(*self.NARROW)
        for members in (False, True):
            answer = self.answer(members=members)
            self.assertIn("an estimate to discuss with a structural engineer, never proof that a support is safe", answer["use"])
            for word in ("soil", "washed out", "waves", "uplift", "fastenings", "rot", "compression", "shear"):
                self.assertIn(word, " ".join(answer["not_covered"]))
            text = json.dumps(answer).lower()
            for word in ("unsafe", "passes", "fails", "adequate"):
                self.assertNotIn(word, text)

    def test_the_parts_for_a_viewer(self):
        self.study(*self.NARROW)
        for state in self.answer(members=True)["states"].values():
            self.assertEqual(state["cases"].keys(), {"down", "down and push toward 0 deg"})
            for rows in state["cases"].values():
                self.assertEqual(len(rows), len(state["parts"]))
                for part, row in zip(state["parts"], rows, strict=True):
                    self.assertEqual([len(part["from"]), len(part["to"]), *map(len, row["moved"])], [3] * 4)
                    self.assertEqual((len(row["bending"]), len(row["along"]), row["slack"]), (2, 2, False))
                    self.assertEqual(row["moved"], [[round(v, 7) for v in end] for end in row["moved"]])
                    self.assertGreaterEqual(row["share"] * 12e6 * 1.001, max(row["bending"]) - 1)

    def test_a_state_that_is_not_complete_gets_no_figures_and_says_why(self):
        self.study(*self.NARROW)
        change = self.house / "states" / "deck-post" / "changes" / "cs-deck-post.yml"
        change.write_text(change.read_text().replace(", material: treated pine", ""))
        # nor is a lamp post, which is on the same ground as the deck, but the ground links nothing
        self.more("posts", "id: post-lamp, level: lv-1, at: [1 m, 1 m], width: 0.1 m, depth: 0.1 m, top: 2 m, on: [slab-ground], ground: 0 m")
        answer = self.answer()
        self.assertEqual([state["not_connected"] for state in answer["states"].values()], [["post-lamp"]] * 2)
        self.assertIsNone(answer["states"]["deck-post"]["figures"])
        self.assertEqual(answer["states"]["deck-post"]["no_figures_because"], ["post-deck-3: material is not measured"])
        self.assertEqual({m["element"] for m in answer["states"]["deck-post"]["missing"]}, {"post-deck-3", "post-lamp"})
        self.assertTrue(answer["states"]["as-built"]["figures"])
        self.assertEqual(answer["ranking"], [])

    def test_a_part_that_is_not_finished_stands_in_the_way_when_it_is_linked_or_near(self):
        self.tower(load="{kind: down, on: slab-t, low: 1 kPa, high: 1 kPa, source: guess}")
        self.file.write_text(self.file.read_text().replace("stiff_floors:", "x-floors:"))
        self.add("buildings", "id: bld-shed, name: Shed")
        self.add("levels", "id: lv-shed, building: bld-shed, order: 1, elevation: 0 m")
        far, near, pine = "at: [30 m, 1 m], base: 0 m", "at: [22 m, 3 m], base: 0 m", "material: treated pine"
        linked, not_linked = ("[24 m, 1 m]], top: 2.2 m, on: [post-a, post-b", "[30 m, 1 m]], top: 2.2 m, on: [post-a, post-b, post-lamp"), ("", "")
        for text, beam, why in (
                (f"{far}, top: 2 m", not_linked, None), (f"{far}, {pine}", not_linked, None),
                (f"{far}, top: 2 m", linked, "material is not measured"), (f"{near}, top: 2 m", not_linked, "material is not measured"),
                (f"{near}, top: 2 m, level: lv-shed", not_linked, None),  # another building may be drawn in a frame of its own
                (f"at: [22 m, 1 m], top: 3 m, on: [beam-s], level: lv-shed, {pine}", not_linked, "it has no place on beam-s"),
                (f"{near}, top: 2 m, {pine}", not_linked, "nothing says what carries post-lamp"), (f"{near}, {pine}", not_linked, "it has no place"),
                (f"top: 2 m, base: 0 m, {pine}", not_linked, "at is not measured")):
            post = f"posts:\n  - {{id: post-lamp, width: 0.1 m, depth: 0.1 m, ground: 0 m, {text}{'' if 'level' in text else ', level: lv-1'}}}\n"
            with self.subTest(text, beam=beam[1]), self.edited("posts-more.yml", "posts:\n", post), self.edited("beams-more.yml", *beam):
                self.fine()
                state = self.answer()["states"]["as-built"]
                self.assertEqual("post-lamp" in state["not_connected"], not why)
                self.assertIn("beam-deck", state["not_connected"])
                if why:
                    self.assertIsNone(state["figures"])
                    self.assertIn(f"post-lamp: {why}", state["no_figures_because"])
                else:
                    self.assertTrue(state["figures"])

    def test_a_support_whose_link_was_forgotten_is_named(self):
        self.study(*self.NARROW)
        self.assertEqual(self.answer()["touches_without_a_link"], {"as-built": {}, "deck-post": {}})
        change = self.house / "states" / "deck-post" / "changes" / "cs-deck-post.yml"
        change.write_text(change.read_text().split("  - op: set")[0])
        state = self.house / "states" / "deck-post" / "state.yml"
        state.write_text(state.read_text().split("checks:")[0])
        answer = self.answer()
        self.assertEqual(answer["touches_without_a_link"], {"as-built": {}, "deck-post": {"post-deck-3": ["beam-deck"]}})
        self.assertEqual(answer["ranking"], [])  # it does nothing

    def test_what_a_brace_ties_is_named_too_when_the_beam_over_it_leaves_it_out(self):
        """A post under a beam, and a whole girder under the joists."""
        self.tower()
        pile = "level: lv-1, width: 0.25 m, depth: 0.25 m, form: pile, ground: 0 m, top: 2 m, material: treated pine"
        self.edit("posts-more.yml", "posts:\n", "posts:\n" + "".join(
            f"  - {{id: post-{n}, at: [{x} m, {y} m], {pile}}}\n" for n, x, y in (("mid", 22, 1), ("e", 20, 3), ("f", 24, 3))))
        self.edit("beams-more.yml", "beams:\n", "beams:\n  - {id: beam-mid, level: lv-1, path: [[20 m, 3 m], [24 m, 3 m]], width: 0.1 m, "
                                                 "height: 0.2 m, top: 2.2 m, on: [post-e, post-f], material: treated pine}\n")
        wood = "level: lv-1, heights: [0.3 m, 1.8 m], width: 0.1 m, depth: 0.1 m, material: treated pine"
        self.more("braces", f"id: brace-mid, path: [[20.2 m, 1 m], [21.8 m, 1 m]], ties: [post-a, post-mid], {wood}",
                  f"id: brace-e, path: [[20 m, 1.2 m], [20 m, 2.8 m]], ties: [post-a, post-e], {wood}")
        for wanted in ({"beam-mid": ["beam-j"], "post-mid": ["beam-s"]}, {}):
            self.fine()
            answer = self.answer()
            self.assertTrue(answer["states"]["as-built"]["figures"])
            self.assertTrue({"beam-mid", "post-mid"}.isdisjoint(answer["states"]["as-built"]["not_connected"]))
            self.assertEqual(answer["touches_without_a_link"], {"as-built": wanted})
            if wanted:
                self.edit("beams-more.yml", "on: [post-a, post-b]", "on: [post-a, post-b, post-mid]")
                self.edit("beams-more.yml", "on: [beam-s, beam-t]", "on: [beam-s, beam-t, beam-mid]")

    def test_only_what_may_hold_a_part_is_named(self):
        """Not what lies on it, is too far off, or is the ground beside a pile."""
        self.tower(load="{kind: down, on: slab-t, low: 1 kPa, high: 1 kPa, source: guess}")
        self.add("levels", "id: lv-2, building: bld-main, order: 2, elevation: 2.42 m")
        wood = "level: lv-1, width: 0.1 m, depth: 0.1 m, material: treated pine"
        self.more("walls", "id: wall-under, level: lv-1, path: [[20.3 m, 1 m], [23 m, 1 m]], thickness: 0.1 m, height: 1.95 m, on: [slab-pad]",
                  "id: wall-low, level: lv-1, path: [[20.3 m, 2 m], [23 m, 2 m]], thickness: 0.1 m, height: 1.5 m, on: [slab-pad]",
                  "id: wall-over, level: lv-2, path: [[20.3 m, 3 m], [23 m, 3 m]], thickness: 0.1 m, height: 1 m",
                  "id: wall-long, level: lv-2, path: [[20.5 m, 4 m], [26 m, 4 m]], thickness: 0.1 m, height: 1 m, on: [slab-t]")
        self.edit("posts-more.yml", "posts:\n", "posts:\n" + "".join(
            f"  - {{id: post-{n}, at: [{x} m, {y} m], form: pile, ground: 0 m, top: {top} m, {wood}}}\n"
            for n, x, y, top in (("beside", 21.5, 5.13, 3), ("off", 21.5, 5.2, 3), ("end", 25.5, 4, 2.42), ("by-end", 25.8, 4, 3))))
        self.more("braces", f"id: brace-by, path: [[20.2 m, 1 m], [20.2 m, 2 m]], heights: [0.5 m, 1 m], ties: [wall-under, wall-low], {wood}")
        self.fine()
        self.assertEqual(self.answer()["touches_without_a_link"], {
            "as-built": {"brace-by": ["post-a"], "post-beside": ["beam-t"], "post-end": ["wall-long"], "wall-under": ["beam-s"]}})

    def test_a_joint_as_stiff_as_any(self):
        """The stiffness must be symmetrical to the last digit, zeros included."""
        self.study(*self.NARROW[:1], *self.NARROW[2:], ("low: 1 kN/mm, best: 5 kN/mm, high: 10 kN/mm", "low: 1.1 kN/mm, high: 1.1 kN/mm"))
        for state in self.answer()["states"].values():
            self.assertTrue(state["figures"])

    def test_a_wall_on_a_floor_on_piles_that_nobody_knows_the_foot_of(self):
        self.pair(base="")
        self.add("levels", "id: lv-2, building: bld-main, order: 2, elevation: 2.3 m")
        self.more("walls", "id: wall-t, level: lv-2, path: [[21 m, 0 m], [21 m, 2 m]], thickness: 0.1 m, height: 1 m, on: [slab-t]")
        self.fine()
        self.study(*self.NARROW[:2], ("down, on: slab-deck, low: 0.5 kPa, best: 2 kPa, high: 4 kPa", "down, on: wall-t, low: 0 kN, high: 0 kN"),
                   ("push, on: slab-deck, toward: [0 deg, 90 deg, 180 deg, 270 deg], low: 1 kN, high: 3 kN", "push, on: wall-t, toward: [90 deg], low: 2 kN, high: 2 kN"))
        answer = self.answer()
        state = answer["states"]["as-built"]
        self.assertEqual(state["missing"], [{"element": f"post-{n}", "field": "base"} for n in "ab"])
        self.assertIn("nobody gave the `base` of post-a, post-b: ", answer["warnings"][-1])
        pile, stiff = self.figures(answer, "as-built"), 8e9 * 0.2**4 / 12
        self.assertEqual(answer["runs"]["count"], 9)  # the depth and the limit
        share = [1000 * (2.8 + d) / (0.2**3 / 6) / limit for d, limit in ((1, 16e6), (1.5, 12e6), (2, 8e6))]  # up to the middle of the wall
        self.close([pile["largest bending stress in a pile"][k] for k in ("low", "best", "high")], share, 0.002)
        # the pile up to 2 m, its load 0.8 m above that; what moves farthest is the beam, 0.1 m above it
        bent = [1e6 * (long**3 / 3 + 0.8 * long**2 / 2 + 0.1 * (long**2 / 2 + 0.8 * long)) / stiff for long in (3, 3.5, 4)]
        self.close([pile["largest sideways movement"][k] for k in ("low", "best", "high")], bent, 0.06)

    def test_an_assumption_that_is_needed_and_not_there_is_named(self):
        for old, new, words in (("  - {name: joint_stiffness", "  # {name: joint_stiffness", "the study gives no joint_stiffness"),
                                ("name: stiffness, materials: [treated pine]", "name: stiffness, materials: [oak]", "the study gives no stiffness of treated pine"),
                                ("name: bending_limit, materials: [treated pine]", "name: bending_limit, materials: [oak]",
                                 "the study gives no bending_limit of treated pine")):
            self.study((old, new))
            answer = self.answer()  # nothing is solved
            self.assertEqual([s["no_figures_because"] for s in answer["states"].values()], [[words]] * 2)
        self.assertEqual([a["of"] for a in answer["assumptions"] if a.get("used") is False],
                         ["stiffness of treated pine", "bending_limit of oak", "joint_stiffness", "fixed_depth"])

    def test_a_second_program_that_differs_is_not_passed_over(self):
        self.study(*self.NARROW)

        def other(by):
            def solved(model, loads):
                moved, forces = solve.OWN.solve(model, loads)
                return {name: [v * by for v in six] for name, six in moved.items()}, forces
            return solve.Solver("Other 1.0", solved)

        self.assertEqual(self.answer(second=other(1.0005))["checked_with"], "Other 1.0")
        self.assertIsNone(self.answer()["checked_with"])
        with self.assertRaisesRegex(study_file.StudyError, "Other 1.0 differs by 0.20% under down"):
            self.answer(second=other(1.002))

    def test_the_second_program_gets_the_best_the_lowest_and_the_highest(self):
        """A range of the limit, which is no run of its own, does not push one of them out."""
        self.study(*self.NARROW)
        pressed = []

        def noted(model, loads):
            pressed.append(round(sum(-f[2] * 3 / 6 for name, f in loads.bars.items() if name.startswith("beam-deck-joists/1"))))
            return solve.OWN.solve(model, loads)

        self.answer(second=solve.Solver("", noted))
        self.assertEqual(len(pressed), 2 * 3 * 2)  # states, runs and cases
        best, low, high = pressed[:6:2]
        self.close((low / best, high / best), (0.5, 1.5), 0.01)

    def test_the_command(self):
        self.study(*self.NARROW)
        with mock.patch.object(solve, "opensees", lambda: solve.OWN):
            for given in ({"json": True}, {"members": True}, {"verify": True, "json": True}):
                code, out, err = self.command("study", **{"study": "deck-post", "members": False, "verify": False, "json": False, **given})
                self.assertEqual((code, err), (0, ""))
                self.assertEqual(json.loads(out)["study"], "deck-post")
                self.assertEqual("by_case" in out, "members" not in given)
            self.assertRegex(out, r'"as-built": \[[\d.e-]+, [\d.e-]+, [\d.e-]+\],\n')  # three numbers in a line
        with mock.patch.object(importlib.metadata, "version", return_value="0"):
            code, out, err = self.command("study", study="deck-post", members=False, verify=True, json=False)
            self.assertEqual((code, out), (1, ""))
            self.assertRegex(err, r"^error: .*pip install openseespy==3\.8\.0\.0\n$")
        change = self.house / "states" / "deck-post" / "changes" / "cs-deck-post.yml"
        change.write_text(change.read_text().replace("id: beam-deck\n", "id: beam-dock\n"))
        code, out, err = self.command("study", study="deck-post", members=False, verify=False, json=False)
        self.assertEqual((code, out), (1, ""))
        self.assertIn("beam-dock", err)
        self.assertNotIn("there is no state", err)
        self.edit("slabs.yml", "    width: 90 mm\n", "    width: 90\n")
        self.assertEqual(self.command("study", study="deck-post", members=False, verify=False, json=False)[:2], (1, ""))

    def test_the_answer_in_words(self):
        """Short, with what differs first and nothing that says nothing; a state without figures is told at the top, on stderr and by the exit status."""
        self.study(*self.NARROW)
        code, out, err = self.command("study", study="deck-post", members=False, verify=False, json=False)
        self.assertEqual((code, err), (0, ""))
        self.assertLess(len(lines := out.splitlines()), 80)
        self.assertEqual(lines[1], studies.USE)
        self.assertRegex(out, r"\n +as-built +deck-post\n  bending stress in a beam, share +1\.31! \(0\.49-3\) +1\.31! \(0\.49-3\)\n")
        self.assertIn("  bending stress in a post: deck-post < as-built", lines)
        self.assertNotIn("  bending stress in a beam: deck-post < as-built", lines)  # they are alike
        self.assertNotRegex(out, "  pull at|bending stress in a brace|weight of all parts|NO FIGURES")
        self.assertIn("as-built: nothing above the walking surface limits the height", out)
        self.assertEqual(out.count("safe"), 1)  # in what it is for, and nowhere as a finding
        self.assertIn("\nNot covered:\n  - soil that yields", out)
        self.study(*self.NARROW, ("states: [as-built, deck-post]", "states: [as-built]"), ("low: 1 kPa, high: 3 kPa", "low: 0.1 kPa, high: 0.2 kPa"))
        out = self.command("study", study="deck-post", members=False, verify=False, json=False)[1]
        self.assertIn(" as if it held:\n  No share that is counted goes above 1 in these runs. That says little: ", out)
        self.assertRegex(out, r"\n +as-built\n  bending stress in a beam, share +[\d.]+ \(")
        self.assertNotIn("Where they differ", out)
        self.study(("states: [as-built, deck-post]", "states: [as-built]"), ("name: stiffness, materials: [treated pine]", "name: stiffness, materials: [oak]"))
        for whole in (True, False):
            code, out, err = self.command("study", study="deck-post", members=False, verify=False, json=whole)
            self.assertEqual((code, err), (1, "error: as-built has no figures: the study gives no stiffness of treated pine\n"))
        self.assertEqual(out.splitlines()[3:5], ["NO FIGURES, so these states are not compared:", "  as-built: the study gives no stiffness of treated pine"])

    def test_the_example_in_the_docs(self):
        answer = studies.build(ROOT / "fixtures" / "example", KINDS, SEALED, "deck-post")
        self.assertEqual(answer["runs"]["count"], 43)
        shown = re.search(r'(?s)\{"figure".*?\}', (ROOT / "docs" / "spec-studies.md").read_text())[0]
        self.assertIn(json.loads(shown), answer["states"]["as-built"]["figures"])

    @unittest.skipUnless(len(SOLVERS) > 1, "OpenSees is not installed")
    def test_the_example_with_opensees(self):
        run = subprocess.run([sys.executable, "-m", "tools.house", "study", "--house", "example", "--study", "deck-post", "--verify", "--json"], cwd=ROOT,
                             capture_output=True, text=True, check=False)
        self.assertEqual((run.returncode, run.stderr), (0, ""))  # nor does OpenSees say good-bye
        self.assertEqual(json.loads(run.stdout)["checked_with"], "OpenSees 3.8.0.0")
        self.study(*self.NARROW)
        with mock.patch.object(solve, "OWN", SOLVERS[1]):
            there = self.answer()
        self.assertEqual(there | {"solved_with": solve.OWN.name}, self.answer())


class Cases(StudyCase):
    BOARDS, PEOPLE = "name: boards, kind: down, on: slab-t, low: 10 kN, high: 10 kN", "name: people, kind: down, on: slab-t, low: 20 kN, high: 20 kN"
    SUCTION = "kind: up, on: slab-t, low: 30 kN, high: 30 kN"
    PULL, PRESS, HELD = "largest pull at one place on a support", "largest push along a post", "largest pull at one place where a part only rests"

    def found(self, answer):
        return {row["figure"]: row for row in answer["states"]["as-built"]["figures"]}

    def test_cases_do_not_mix(self):
        """Each pile gets half. In the storm 30 kN go up against the boards of 10: a pull of 10 kN at each. At the party 10 and 20 go down: 15 kN
        on each. All at once would be in balance."""
        answer = self.pair_with(self.BOARDS, f"{self.PEOPLE}, case: party", f"{self.SUCTION}, case: [storm, calm]",
                                "kind: push, on: slab-t, toward: [90 deg], case: storm, low: 0 kN, high: 0 kN")
        self.assertEqual(answer["cases"], ["down", "party: down", "storm: down and up", "storm: down and up and push toward 90 deg", "calm: down and up"])
        self.assertEqual([row.get("case") for row in answer["loads"]], [None, ["party"], ["storm", "calm"], ["storm"]])
        found = self.found(answer)
        for figure, best, case in ((self.PULL, 10, "storm: down and up"), (self.HELD, 10, "storm: down and up"), (self.PRESS, 15, "party: down")):
            self.assertAlmostEqual(found[figure]["best"], best, 2)
            self.assertEqual(found[figure]["case"], case)

    def test_the_loads_without_a_case_are_also_solved_alone(self):
        """The boards push 5 kN on each pile, which the storm takes off; a load that has a case is not there without it."""
        found = self.found(answer := self.pair_with(self.BOARDS, f"{self.SUCTION}, case: storm"))
        self.assertEqual((found[self.PRESS]["best"], found[self.PRESS]["case"]), (5, "down"))
        self.assertEqual(answer["cases"], ["down", "storm: down and up"])
        self.assertEqual(self.pair_with(f"{self.BOARDS}, case: party", f"{self.SUCTION}, case: storm")["cases"], ["party: down", "storm: up"])

    def test_without_a_case_all_act_together(self):
        answer = self.pair_with(self.BOARDS, self.PEOPLE, self.SUCTION)
        self.assertEqual(answer["cases"], ["down and up"])
        self.assertTrue({self.PULL, self.PRESS}.isdisjoint(self.found(answer)))  # both are 0, and what is 0 throughout is not told
        self.assertNotIn("uplift", " ".join(answer["not_covered"]))

    def test_a_case_without_the_weight_of_the_house_is_named(self):
        """A load down may stand for it where nothing goes up; that the people hold the roof down is to be seen."""
        push = "kind: push, on: slab-t, toward: [90 deg], low: 1 kN, high: 1 kN"
        answer = self.pair_with(f"{self.PEOPLE}, case: [party, storm]", f"{self.SUCTION}, case: storm", push)
        self.assertEqual([re.match("(.*): the weight of the house .* is not in it", line)[1] for line in answer["warnings"]], ["without a `case`", "storm"])
        self.doCleanups(), self.setUp()
        self.assertRegex(self.pair_with(push)["warnings"][0], "^the weight of the house .* is not in it, so the pulls it gives are too large")

    def test_a_pull_that_is_there_at_one_end_alone_is_named(self):
        """8 kN along the beam lift one pile by about 1 kN. The floor holds it down with 0.2 to 4.7 kN, 2.4 at the best: no pull to take a share of."""
        block = "name: density, of: [slab-t], low: 100 kg/m3, high: 2400 kg/m3"
        with mock.patch.object(studies, "ALL", 0):
            answer = self.pair_with("kind: weight", "kind: push, on: slab-t, toward: [0 deg], low: 8 kN, high: 8 kN", densities=(self.PINE, block))
        self.assertEqual(self.found(answer)["largest pull at one place where a part only rests"]["best"], 0)
        first = answer["measure_first"][0]
        self.assertEqual((first["of"], first["appears"]), ("density of slab-t", ["largest pull at one place where a part only rests"]))

    def test_one_range_at_a_time_finds_the_largest_pull_and_push(self):
        """Up to 20 kN go up against 2 down, 9 kN at each pile, and as little as 10 against 40, 15 kN on each."""
        with mock.patch.object(studies, "ALL", 0):
            answer = self.pair_with("kind: down, on: slab-t, low: 2 kN, high: 40 kN", "kind: up, on: slab-t, low: 10 kN, high: 20 kN")
        self.close([self.found(answer)[figure]["high"] for figure in (self.PULL, self.PRESS)], (9, 15), 0.01)
        self.assertIn("loads down and the weight low, for the pulls", answer["runs"]["how"])
        for loads in (self.BOARDS, self.SUCTION), ("kind: down, on: slab-t, low: 2 kN, high: 40 kN",):  # no range of a load, no load up
            with mock.patch.object(studies, "ALL", -1):
                self.assertNotIn("also tried", self.pair_with(*loads)["runs"]["how"])

    def test_a_beam_on_the_ground_gets_the_pull_of_a_support_and_of_what_only_rests(self):
        """A beam of 2 m on a footing, held down at its two ends and resting on them: the pull is that of both."""
        self.more("slabs", "id: slab-pad, level: lv-1, form: footing, top: 0 m, thickness: 0.3 m, outline: [[19 m, -1 m], [23 m, -1 m], [23 m, 3 m], [19 m, 3 m]]",
                  "id: slab-t, level: lv-1, form: floor, top: 0.3 m, thickness: 0.1 m, on: [beam-t], outline: [[20 m, 0 m], [22 m, 0 m], [22 m, 2 m], [20 m, 2 m]]")
        self.more("beams", "id: beam-t, level: lv-1, path: [[20 m, 1 m], [22 m, 1 m]], width: 0.1 m, height: 0.2 m, top: 0.2 m, on: [slab-pad], "
                           "material: treated pine")
        self.fine()
        self.study(*self.NARROW[:2], ("low: 8 MPa, best: 12 MPa, high: 16 MPa", "low: 12 MPa, high: 12 MPa"), ("low: 1 m, high: 2 m", "low: 1 m, high: 1 m"),
                   ("on: slab-deck, source", "on: slab-t, source"), ("states: [as-built, deck-post]", "states: [as-built]"))
        text = self.file.read_text()
        self.file.write_text(text[:text.index("loads:")] + f"loads:\n  - {{{self.SUCTION.replace('30 kN', '4 kN')}, source: guess}}\n"
                             + text[text.index("stiff_floors:"):])
        found = self.found(self.answer())
        self.assertGreater(found[self.PULL]["best"], 0.5)
        self.assertAlmostEqual(found[self.HELD]["best"], found[self.PULL]["best"], 6)

    PINE, BLOCK = "name: density, materials: [treated pine], low: 500 kg/m3, high: 500 kg/m3", "name: density, of: [slab-t], low: 2400 kg/m3, high: 2400 kg/m3"

    def test_the_weight_of_a_block_against_a_load_up(self):
        """The floor of 2 x 2 x 0.1 m at 2400 kg/m3 is 960 kg, 9.414 kN. The beam, 2 x 0.1 x 0.2 m at 500 kg/m3, is 20 kg, 0.196 kN, and each pile,
        0.2 x 0.2 m and 3 m down to where it is held, 60 kg, 0.588 kN: in all 1100 kg, 10.787 kN. 30 kN up leave a pull of (30 - 10.787) / 2 at
        the foot of each pile and of (30 - 9.414 - 0.196) / 2 where the beam rests on it."""
        answer = self.pair_with("kind: weight", f"{self.SUCTION}, case: storm", f"{self.PEOPLE}, case: party", densities=(self.PINE, self.BLOCK))
        found = self.found(answer)
        self.assertEqual((answer["cases"], answer.get("warnings")), (["weight", "storm: weight and up", "party: weight and down"], None))
        self.assertEqual(found["weight of all parts"], {"figure": "weight of all parts", "unit": "kN", "low": 10.8, "best": 10.8, "high": 10.8})
        for figure, best in ((self.PULL, 9.6063), (self.HELD, 10.195), (self.PRESS, (10.787 + 20) / 2)):
            self.assertAlmostEqual(found[figure]["best"], best, delta=0.01 + best * 5e-3)
        self.assertNotIn("weight of the parts themselves", " ".join(answer["not_covered"]))
        self.assertIn("water in the wood", answer["not_covered"][-1])
        self.assertEqual([row["unit"] for row in answer["assumptions"][-2:]], ["kg/m3"] * 2)

    def test_a_low_weight_goes_with_a_high_load_up(self):
        """The floor of 0.4 m3 at 500 kg/m3 is 1.961 kN and the rest 1.373 kN, so (30 - 3.334) / 2 at each pile."""
        with mock.patch.object(studies, "ALL", 0):
            answer = self.pair_with("kind: weight", "kind: up, on: slab-t, low: 0 kN, high: 30 kN",
                                    densities=(self.PINE, self.BLOCK.replace("low: 2400", "low: 500")))
        self.assertAlmostEqual(self.found(answer)[self.PULL]["high"], 13.333, delta=0.05)

    def test_the_largest_pull_may_be_at_either_end_of_fixed_depth(self):
        """A pile held less deep weighs less, but where a brace makes a frame of the two, a push pulls harder at deeper ones."""
        for push in (0, 15):
            with self.subTest(push):
                self.doCleanups(), self.setUp()
                self.pair_with("kind: weight", "kind: up, on: slab-t, low: 3 kN, high: 9 kN", densities=(self.PINE, self.BLOCK.replace("low: 2400", "low: 500")))
                self.more("braces", "id: brace-t, level: lv-1, path: [[20 m, 1 m], [22 m, 1 m]], heights: [0.3 m, 2.1 m], width: 0.1 m, depth: 0.1 m, "
                                    "ties: [post-a, post-b], material: treated pine")
                text = self.file.read_text().replace("low: 1 m, high: 1 m", "low: 1 m, high: 3 m")
                self.file.write_text(f"{text}  - {{kind: push, on: slab-t, toward: [0 deg], low: {push} kN, high: {push} kN, source: guess}}\n")
                most = self.found(self.answer())[self.PULL]["high"]
                with mock.patch.object(studies, "ALL", 0):
                    self.assertEqual(self.found(self.answer())[self.PULL]["high"], most)

    def test_a_brace_that_sags_or_slips_is_no_movement_of_the_house(self):
        """One of 140 x 38 mm, laid flat, 2 m along and 1.7 m up. Its own 26.09 N/m bend it as a beam on two pins, w l^2 / 8 of what goes across it."""
        push, stress = "kind: push, on: slab-t, toward: [0 deg], low: 1 kN, high: 1 kN", "largest bending stress in a brace"
        for loads, densities, bent in ((("kind: weight", push), (self.PINE, self.BLOCK), 26.09 * 2 * math.hypot(2, 1.7) / 8 / (0.14 * 0.038**2 / 6) / 12e6),
                                       ((push,), (), 0)):
            with self.subTest(loads):
                self.doCleanups(), self.setUp()
                bare = self.found(self.pair_with(*loads, densities=densities))
                self.more("braces", "id: brace-t, level: lv-1, path: [[20 m, 1 m], [22 m, 1 m]], heights: [0.2 m, 1.9 m], width: 0.14 m, depth: 0.038 m, "
                                    "ties: [post-a, post-b], material: treated pine")
                found = self.found(self.answer())
                self.assertLess(found["largest sideways movement"]["best"], bare["largest sideways movement"]["best"] / 2)
                self.assertAlmostEqual(found["largest movement down"]["best"], bare["largest movement down"]["best"], delta=0.02)
                self.assertAlmostEqual(found.get(stress, {"best": 0})["best"], bent, delta=bent * 5e-3)

    def test_a_layer_of_the_beams_under_it_is_named(self):
        self.pair_with("kind: weight", self.SUCTION, densities=(self.PINE, self.BLOCK))
        self.edit("slabs-more.yml", "on: [beam-t]", "on: [beam-t], layers: [{material: treated pine, thickness: 0.1 m}]")
        self.assertNotIn("warnings", self.answer())  # the study gives the density of all of it
        self.file.write_text("".join(line for line in self.file.read_text().splitlines(True) if "of: [slab-t]" not in line))
        said, = self.answer()["warnings"]
        self.assertRegex(said, "^as-built: slab-t has a layer of the same material as beam-t, .* weighed twice")

    def test_what_a_floor_is_made_of(self):
        """20 mm at 1000 and 80 mm at 200 kg/m3 on 4 m2 are 80 and 64 kg; with the 140 kg of the wood 2.785 kN."""
        boards, felt = ("name: density, materials: [{}], low: {} kg/m3, high: {} kg/m3".format(*row) for row in (("boards", 1000, 1000), ("felt", 200, 200)))
        layers = "layers: [{material: boards, thickness: 20 mm}, {material: felt, thickness: 80 mm}]"
        for made_of, densities, why in (
                (layers, (boards, felt), None), (layers, (boards,), "the study gives no density of felt"),
                (layers.replace("80", "76"), (boards, felt), None),  # rounded
                (layers.replace("80", "60"), (boards, felt), "slab-t: no layer says what 20 mm of it is, so the study must give the density `of` it"),
                ("", (), "slab-t: no layer says what 100 mm of it is"), ("", (self.BLOCK,), None)):
            with self.subTest(made_of, densities=densities):
                self.doCleanups(), self.setUp()
                self.pair_with("kind: weight", self.SUCTION, densities=(self.PINE, *densities))
                self.edit("slabs-more.yml", "on: [beam-t]", f"on: [beam-t], {made_of}" if made_of else "on: [beam-t]")
                state = self.answer()["states"]["as-built"]
                if why:
                    self.assertIsNone(state["figures"])
                    self.assertIn(why, state["no_figures_because"][0])
                else:
                    self.assertTrue(state["figures"])
                    if "80" in made_of:
                        self.assertEqual(self.found({"states": {"as-built": state}})["weight of all parts"]["best"], 2.79)
        self.edit("slabs-more.yml", "thickness: 0.1 m, ", "")
        self.assertEqual(self.answer()["states"]["as-built"]["no_figures_because"], ["slab-t: its thickness, which its weight needs, is not known"])

    def test_a_thin_floor_without_layers_needs_a_density_too(self):
        """The 5 mm that rounding may leave out of layers is not a floor that needs no density."""
        for thin, mm in (("5 mm", 5), ("6 mm", 6), ("0.1 m", 100)):
            with self.subTest(thin):
                self.doCleanups(), self.setUp()
                self.pair_with("kind: weight", self.SUCTION, densities=(self.PINE,))
                self.edit("slabs-more.yml", "thickness: 0.1 m", f"thickness: {thin}")
                state = self.answer()["states"]["as-built"]
                self.assertIsNone(state["figures"])
                self.assertIn(f"slab-t: no layer says what {mm} mm of it is", state["no_figures_because"][0])


class Runs(unittest.TestCase):
    def test_every_combination_or_one_range_at_a_time(self):
        names = ["stiffness of pine", "fixed_depth", "down on slab-a"]
        for every, count in ((True, 1 + 2 * 3 + 2**3), (False, 1 + 4 + 2 * 3)):
            runs = studies._runs(names, every)
            self.assertEqual((len(runs), len({tuple(run.items()) for run in runs})), (count, count))
            self.assertEqual((runs[0], runs[1], runs[-1]), tuple(dict.fromkeys(names, end) for end in ("best", "low", "high")))
            self.assertIn(dict(zip(names, ("low", "high", "high"), strict=True)), runs)  # a pile held deeper is a longer one
            self.assertIn(dict(zip(names, ("high", "low", "low"), strict=True)), runs)
            self.assertEqual(studies._runs([], every), [{}])
        self.assertIn({"stiffness of pine": "low", "density of pine": "high"}, studies._runs(["stiffness of pine", "density of pine"], False))

    def test_the_order_that_no_run_turns_round(self):
        """Crosses and knees change places, and both are below the house without braces in each run, but for one in which all are alike."""
        def order(**columns):
            return studies._order({s.replace("_", "-"): [(value, None) for value in column] for s, column in columns.items()})

        self.assertEqual(order(as_built=(9, 5, 20), knees=(4, 5, 8), crosses=(3, 5, 9)), "crosses, knees < as-built")
        self.assertEqual(order(as_built=(9, 5, 20), knees=(4, 5, 21), crosses=(3, 5, 9)), "crosses < knees, as-built")
        self.assertEqual(order(b=(1.005, 2), a=(1, 1)), "a, b")
        self.assertEqual(order(a=(0, 0, 6), b=(0, 0, 0)), "b < a")  # alike at best, and one of them is never worse

    def test_the_cases_that_are_told(self):
        """The worst first, those that are alike in one line, and none of less than half the worst."""
        cases = {"weight": (0.1, 0.2), "toward 0 deg": (2, 1), "toward 90 deg": (4, 3), "toward 180 deg": (2, 1)}
        cases = {case: {s: [0, v, 0] for s, v in zip("ab", some, strict=True)} for case, some in cases.items()}
        self.assertEqual(study_text._cases(cases, "ab"), [("toward 90 deg", ["4", "3"]), ("toward 0 deg / toward 180 deg", ["2", "1"])])

    def test_a_stress_is_held_against_the_limit_of_its_material(self):
        given = {f"bending_limit of {m}": {"low": low, "best": low * 2, "high": low * 4} for m, low in (("oak", 10.0), ("pine", 5.0))}
        found = {studies._Stress("beam", m, eid): (value, (eid, "x")) for m, eid, value in (("oak", "beam-a", 20.0), ("pine", "beam-b", 12.0))}
        shares = [studies._shares(found, given, run) for run in studies._runs(list(given), True)]
        row = studies._row("largest bending stress in a beam", [share["largest bending stress in a beam"] for share in shares])
        self.assertEqual(row, {"figure": "largest bending stress in a beam", "unit": "share of the assumed limit", "low": 0.6, "best": 1.2, "high": 2.4,
                               "element": "beam-b", "case": "x"})
        self.assertEqual([share["largest bending stress in beam-a"][0] for share in shares], [1.0, 2.0, 2.0, 0.5, 1.0, 1.0, 2.0, 0.5, 0.5])

    def test_a_study_too_large_to_solve_is_refused_at_once(self):
        case = StudyCase()
        case.setUp()
        self.addCleanup(case.doCleanups)
        with mock.patch.object(studies, "WORK", 6000):  # too much for every combination, not for one range at a time
            self.assertIn("one range at a time", case.answer()["runs"]["how"])
        with mock.patch.object(studies, "WORK", 500), mock.patch.object(studies, "_worked_out", side_effect=AssertionError("solved")), \
                self.assertRaisesRegex(study_file.StudyError, "bars to solve, more than"):
            case.answer()

    def test_the_frames_of_the_fixture_are_not_changed(self):
        case = StudyCase()
        case.setUp()
        self.addCleanup(case.doCleanups)
        d = frame.build(states.derived_house(case.house, KINDS, SEALED, "deck-post"), KINDS)
        text = json.dumps(d)
        solve.assemble(d, {"treated pine": E}, joint=1e6)
        self.assertEqual(json.dumps(d), text)
