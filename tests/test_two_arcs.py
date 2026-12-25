"""Openings on a wall of two arcs, alone or with a straight piece between them: the check, the export, the plan and the model."""

import math
import sys
import unittest
import xml.etree.ElementTree as ET
from itertools import pairwise
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from test_gltf import Built, turned  # noqa: E402
from test_schema import KINDS  # noqa: E402

from tools.house import export, plan  # noqa: E402

LONG, SHORT = 5 * math.asin(4 / 5), 2.6 * math.asin(12 / 13)  # 4 m chord bowing 1 m: radius 2.5 m; 2.4 m bowing 0.8 m: 1.3 m
TWO, BENT, BACK = [(0, 0), (4, 0), (6.4, 0)], [(0, 0), (4, 0), (4, 1.5), (6.4, 1.5)], [(0, 0), (4, 0), (4, 1.5), (1.6, 1.5)]
WALLS = {  # path, bulges, how far along the wall the second arc starts
    "same way": (TWO, (1, 0.8), LONG), "same way, down": (TWO, (-1, -0.8), LONG),
    "s": (TWO, (1, -0.8), LONG), "s, down first": (TWO, (-1, 0.8), LONG),
    "straight between, s": (BENT, (1, 0, -0.8), LONG + 1.5), "straight between, same way": (BACK, (1, 0, 0.8), LONG + 1.5)}


def walk(path, bulges, along):
    """(x, y, heading) `along` metres down the wall: a chord of length 2 r sin(t / 2r) from the arc's start, turned t / 2r off its tangent."""
    for (a, b), s in zip(pairwise(path), bulges, strict=True):
        chord, way = math.dist(a, b), math.atan2(b[1] - a[1], b[0] - a[0])
        r = (chord ** 2 / 4 + s ** 2) / (2 * s) if s else math.inf  # signed: a positive bulge bows left, so the wall turns right (y is down)
        half = math.asin(chord / 2 / r)
        length = 2 * r * half if s else chord
        if along <= length:
            turn = along / r
            reach = 2 * r * math.sin(turn / 2) if s else along
            start = way - half
            return a[0] + reach * math.cos(start + turn / 2), a[1] + reach * math.sin(start + turn / 2), start + turn
        along -= length
    raise AssertionError("past the end of the wall")


class TwoArcs(Built):
    def wall(self, name, second=None, first=None):
        """wall-n-01 as in WALLS, its window 1.2 m wide at offset `second` (by default 0.6 m into the second arc) and op-first at `first`."""
        path, bulges, starts = WALLS[name]
        text = (ROOT / "fixtures" / "example" / "spec" / "structure.yml").read_text()
        (self.house / "spec" / "structure.yml").write_text(text)
        points = ", ".join(f"[{x} m, {y} m]" for x, y in path)
        self.edit("structure.yml", "path: [[0 m, 0 m], [4 m, 0 m]]", f"path: [{points}]\n    bulges: [{', '.join(f'{s} m' for s in bulges)}]")
        second = f"{starts + 0.6:.2f}" if second is None else second
        extra = f"  - id: op-first\n    wall: wall-n-01\n    form: window\n    offset: {first} m\n    width: 1.2 m\n    sill: 0.9 m\n    head: 2.1 m\n"
        self.edit("structure.yml", "    offset: 1 m\n    width: 1.2 m", f"    offset: {second} m\n    width: 1.2 m")
        self.edit("structure.yml", "openings:\n", "openings:\n" + (extra if first else ""))
        return path, bulges, {"op-n-window": float(second), **({"op-first": float(first)} if first else {})}

    def each(self, check):
        """`check(path, bulges, windows)` for every wall with a window on each arc, then with one on the second arc only."""
        for name in WALLS:
            for first in ("2.9", None):
                with self.subTest(wall=name, first=first):
                    check(*self.wall(name, first=first))

    def test_openings_within_one_arc_or_touching_a_vertex_are_fine(self):
        self.each(lambda *_: self.assertEqual(self.problems(), []))
        for name, (_, _, starts) in WALLS.items():  # one ends where the first arc does, the other starts where the second does
            with self.subTest(wall=name):
                self.wall(name, first=f"{LONG - 1.2:.4f}", second=f"{starts:.4f}")
                self.assertEqual(self.problems(), [])

    def test_an_opening_across_a_vertex_or_past_the_second_arc_is_refused(self):
        for name, (_, _, starts) in WALLS.items():
            with self.subTest(wall=name):
                for offset in {3.45, 4.0, starts - 0.01}:  # over the vertex by 14 mm, by half a metre, and 10 mm short of the second arc
                    self.wall(name, first=f"{offset:.3f}", second=f"{starts + 1.25:.3f}")
                    self.has("op-first", "runs across a bend of wall-n-01")
                self.wall(name, second=f"{starts + SHORT - 1.19:.3f}")
                self.has("op-n-window", "runs past the end of wall-n-01", f"{starts + SHORT:.3f} m long")

    def test_the_export_adds_up_both_arcs_and_keeps_the_openings_as_written(self):
        def check(path, _, windows):
            got = export.build(self.house, KINDS)
            self.assertAlmostEqual(got["derived"]["wall-n-01"]["length"]["si"], LONG + SHORT + 1.5 * (len(path) - 3), places=9)
            found = {o["id"]: (o["offset"]["text"], o["width"]["text"]) for o in got["elements"]["openings"] if o["wall"] == "wall-n-01"}
            self.assertEqual(found, {eid: (f"{at:g} m", "1.2 m") for eid, at in windows.items()})

        self.each(check)

    def test_the_plan_draws_each_opening_on_its_own_arc(self):
        def check(path, bulges, windows):
            root = ET.fromstring(plan.render(self.house, "Example cottage", KINDS))
            for eid, offset in windows.items():
                group = next(e for e in root.iter() if e.get("id") == eid)
                gap = next(e for e in group.iter() if e.tag.endswith("polyline")).get("points").split()
                for k, point in enumerate(gap):
                    x, y, _ = walk(path, bulges, offset + 1.2 * k / (len(gap) - 1))
                    self.assertLess(math.dist((x * 1000, y * 1000), map(float, point.split(","))), 0.1, (eid, k))  # mm, drawn to 0.1

        self.each(check)

    def test_the_model_is_open_at_each_window_and_solid_beside_it(self):
        def check(path, bulges, windows):
            self.clear("wall-i-01", "wall-n-02", "wall-n-03", "wall-w-02")  # each shares ground with it
            m = self.model()
            spans = [([(min(axis), max(axis)) for axis in zip(*t[0], strict=True)], t) for t in m.triangles("wall-n-01")]
            total = LONG + SHORT + 1.5 * (len(path) - 3)
            jambs = [at + d for at in windows.values() for d in (-0.01, 0.01, 1.19, 1.21)]  # 10 mm either side of each
            for along in [*jambs, *(0.02 + 0.1 * k for k in range(int(total / 0.1)))]:
                x, y, way = walk(path, bulges, along)
                side = (-math.sin(way), 0.0, math.cos(way))  # square to the wall; only what lies within 0.12 m of its middle counts
                close = [t for span, t in spans if all(a - 0.13 < v < b + 0.13 for v, (a, b) in zip((x, 1.5, y), span, strict=True))]
                m.triangles = lambda _, close=close: close  # the others are hit by both rays or by neither
                near, far = (m.hits("wall-n-01", (x + d * side[0], 1.5, y + d * side[2]), side) for d in (-0.12, 0.12))
                if any(at < along < at + 1.2 for at in windows.values()):
                    self.assertEqual(near, far, along)
                else:
                    self.assertGreaterEqual(near - far, 2, along)

        self.each(check)

    def test_each_opening_node_sits_on_its_arc_and_faces_along_it(self):
        def check(path, bulges, windows):
            nodes = self.model().nodes
            for eid, offset in windows.items():
                x, y, way = walk(path, bulges, offset + 0.6)
                self.close(nodes[eid]["translation"], (x, 0.9, y))
                self.close(turned(nodes[eid]["rotation"], (1, 0, 0)), (math.cos(way), 0, math.sin(way)))

        self.each(check)


if __name__ == "__main__":
    unittest.main()
