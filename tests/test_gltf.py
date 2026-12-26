"""The glTF model: a self-contained, deterministic .glb of the plain spec, true to its sizes, turns and openings."""

import io
import json
import math
import random
import shutil
import struct
import sys
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from test_schema import KINDS, HouseCase  # noqa: E402

from tools.house import __main__ as cli  # noqa: E402
from tools.house import furnishings, geometry, gltf, spec, states, walls  # noqa: E402

FORMS = KINDS["furnishings"]["fields"]["form"]["enum"]


def load(blob):
    """(the JSON document, the binary chunk) of a .glb."""
    magic, version, total = struct.unpack_from("<4sII", blob)
    assert (magic, version, total) == (b"glTF", 2, len(blob))
    size, kind = struct.unpack_from("<I4s", blob, 12)
    assert kind == b"JSON" and size % 4 == 0
    doc = json.loads(blob[20:20 + size])
    more, kind = struct.unpack_from("<I4s", blob, 20 + size)
    assert kind == b"BIN\0" and more % 4 == 0 and 28 + size + more == total
    return doc, blob[28 + size:]


def vectors(doc, data, number):
    a = doc["accessors"][number]
    view = doc["bufferViews"][a["bufferView"]]
    return [struct.unpack_from("<3f", data, view["byteOffset"] + 12 * i) for i in range(a["count"])]


def turned(q, p):
    """`p` turned by the quaternion (0, y, 0, w)."""
    _, y, _, w = q
    cos, sin = w * w - y * y, 2 * w * y
    return (cos * p[0] + sin * p[2], p[1], -sin * p[0] + cos * p[2])


class Model:
    def __init__(self, blob):
        self.doc, self.data = load(blob)
        self.nodes = {n["name"]: n for n in self.doc["nodes"]}
        self.parent = {self.doc["nodes"][c]["name"]: n["name"] for n in self.doc["nodes"] for c in n.get("children", [])}

    def place(self, name, p, direction=False):
        while name:
            n = self.nodes[name]
            p = turned(n.get("rotation", [0, 0, 0, 1]), p)
            if not direction:
                p = tuple(a + b for a, b in zip(p, n.get("translation", [0, 0, 0]), strict=True))
            name = self.parent.get(name)
        return p

    def triangles(self, name):
        """[(corners, stored normal)] in world coordinates."""
        prim = self.doc["meshes"][self.nodes[name]["mesh"]]["primitives"][0]
        pos = [self.place(name, p) for p in vectors(self.doc, self.data, prim["attributes"]["POSITION"])]
        normal = [self.place(name, p, True) for p in vectors(self.doc, self.data, prim["attributes"]["NORMAL"])]
        return [(pos[i:i + 3], normal[i]) for i in range(0, len(pos), 3)]

    def box(self, name):
        pts = [p for corners, _ in self.triangles(name) for p in corners]
        return [min(p[i] for p in pts) for i in range(3)], [max(p[i] for p in pts) for i in range(3)]

    def volume(self, name):
        return sum(dot(a, cross(b, c)) for (a, b, c), _ in self.triangles(name)) / 6

    def hits(self, name, origin, way):
        """How many triangles of the node the ray from `origin` along `way` goes through."""
        count = 0
        for (a, b, c), _ in self.triangles(name):
            e1, e2 = sub(b, a), sub(c, a)
            h = cross(way, e2)
            det = dot(e1, h)
            if abs(det) < 1e-9:
                continue
            s = sub(origin, a)
            u = dot(s, h) / det
            q = cross(s, e1)
            v = dot(way, q) / det
            if u >= 0 and v >= 0 and u + v <= 1 and dot(e2, q) / det > 0:
                count += 1
        return count


def sub(a, b):
    return tuple(x - y for x, y in zip(a, b, strict=True))


def dot(a, b):
    return sum(x * y for x, y in zip(a, b, strict=True))


def cross(a, b):
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


class Built(HouseCase):
    def blob(self, **kw):
        return gltf.render(self.house, KINDS, **kw)

    def model(self, **kw):
        return Model(self.blob(**kw))

    def piece(self, form, extra="", at="[2 m, 1.5 m]", room="rm-kitchen"):
        self.edit("structure.yml", "products:", f"  - id: fur-test\n    room: {room}\n    form: {form}\n    at: {at}\n{extra}products:")

    def clear(self, *walls):
        """Take walls out of the model, so that the one under test keeps the ground they share."""
        for eid in walls:
            self.edit("structure.yml", f"  - id: {eid}\n", f"  - id: {eid}\n    status: demolish\n")

    def close(self, got, wanted):
        for a, b in zip(got, wanted, strict=True):
            self.assertAlmostEqual(a, b, delta=1e-5, msg=f"{got} != {wanted}")


class Gltf(Built):
    def test_structure(self):
        m = self.model()
        doc, data = m.doc, m.data
        self.assertEqual(doc["asset"]["version"], "2.0")
        self.assertEqual(len(doc["buffers"]), 1)
        self.assertNotIn("uri", doc["buffers"][0])
        self.assertLessEqual(doc["buffers"][0]["byteLength"], len(data))
        for view in doc["bufferViews"]:
            self.assertEqual(view["byteOffset"] % 4, 0)
            self.assertLessEqual(view["byteOffset"] + view["byteLength"], doc["buffers"][0]["byteLength"])
        for number, a in enumerate(doc["accessors"]):
            self.assertEqual((a["componentType"], a["type"]), (5126, "VEC3"))
            self.assertEqual(doc["bufferViews"][a["bufferView"]]["byteLength"], 12 * a["count"])
            self.assertEqual(a["count"] % 3, 0)
            got = vectors(doc, data, number)
            self.assertEqual(a["min"], [min(v[i] for v in got) for i in range(3)])
            self.assertEqual(a["max"], [max(v[i] for v in got) for i in range(3)])
        self.assertEqual([x["name"] for x in doc["materials"]], ["wall", "floor", "furniture", "roof"])
        for mesh in doc["meshes"]:
            prim = mesh["primitives"][0]
            self.assertLess(prim["material"], len(doc["materials"]))
            attributes = prim["attributes"]
            self.assertEqual(doc["accessors"][attributes["POSITION"]]["count"], doc["accessors"][attributes["NORMAL"]]["count"])
        self.assertTrue(all(n.get("children") != [] for n in doc["nodes"]))

    def test_one_node_per_element_named_by_id_under_its_level(self):
        m = self.model()
        self.assertEqual(len(m.nodes), len(m.doc["nodes"]))
        self.assertEqual([m.doc["nodes"][i]["name"] for i in m.doc["scenes"][0]["nodes"]], ["lv-1"])
        for name in ("rm-kitchen", "wall-n-01", "op-n-window", "fur-desk", "fur-lamp"):
            self.assertEqual(m.parent[name], "lv-1")
        self.assertNotIn("mesh", m.nodes["op-n-window"])
        self.assertEqual(sum(n.startswith("wall-") for n in m.nodes), 13)

    def test_floors_walls_and_the_plan_axes(self):
        m = self.model()
        low, high = m.box("rm-office")  # west of the kitchen: negative x
        self.close(low, (-3, 0, 0))
        self.close(high, (0, 0, 3))
        self.close(m.box("rm-bedroom")[0], (0, 0, 3))  # further down the page: larger z
        low, high = m.box("wall-n-01")
        self.close(low, (-0.07, 0, -0.07))
        self.close(high, (4.07, 2.4, 0.07))

    def test_a_level_stands_at_its_elevation(self):
        self.edit("structure.yml", "elevation: 0 m", "elevation: -2.5 m")
        m = self.model()
        self.close(m.box("rm-kitchen")[0], (0, -2.5, 0))
        self.assertAlmostEqual(m.box("wall-n-01")[1][1], -0.1, delta=1e-5)
        self.assertAlmostEqual(m.box("fur-lamp")[0][1], -1.75, delta=1e-5)

    def test_openings_are_holes(self):
        m = self.model()
        north = (0.0, 0.0, 1.0)

        def through(x, y):
            return m.hits("wall-n-01", (x, y, -1.0), north)

        for x in (1.01, 1.6, 2.19):
            for y in (0.91, 1.5, 2.09):
                self.assertEqual(through(x, y), 0, (x, y))
        for x, y in ((0.99, 1.5), (2.21, 1.5), (1.6, 0.89), (1.6, 2.11), (3.5, 1.5)):
            self.assertGreaterEqual(through(x, y), 2, (x, y))
        # a path that runs backwards counts the offset from its first point: the front door is at x 6.5 to 7.4
        for x, hole in ((6.45, False), (6.55, True), (7.35, True), (7.45, False)):
            self.assertEqual(m.hits("wall-s-01", (x, 1.0, 6.0), (0.0, 0.0, -1.0)) == 0, hole, x)
        self.assertGreaterEqual(m.hits("wall-s-01", (7.0, 2.2, 6.0), (0.0, 0.0, -1.0)), 2)
        self.close(m.nodes["op-front-door"]["translation"], (6.95, 0, 5))
        self.assertEqual(m.nodes["op-front-door"]["extras"], {"form": "door", "height": 2.1, "hinge": "start", "kind": "openings",
                                                               "swing": "right", "width": 0.9})
        self.assertEqual(m.nodes["op-i-passage"]["extras"], {"form": "passage", "height": 2.1, "kind": "openings", "width": 1.0})

    def test_an_opening_across_a_straight_vertex_and_a_bent_wall(self):
        self.edit("structure.yml", "path: [[0 m, 0 m], [4 m, 0 m]]", "path: [[0 m, 0 m], [1.6 m, 0 m], [4 m, 0 m], [4 m, -1 m]]")
        self.clear("wall-i-01", "wall-n-02")  # they would share the corner
        m = self.model()
        for x in (1.55, 1.65):
            self.assertEqual(m.hits("wall-n-01", (x, 1.5, -0.5), (0.0, 0.0, 1.0)), 0)
        self.assertGreater(m.hits("wall-n-01", (4.05, 3.0, 0.05), (0.0, -1.0, 0.0)), 0)  # the outer corner is filled

    def test_a_bend_whose_outer_corner_meets_a_vertex_in_a_window_keeps_that_corner(self):
        self.edit("structure.yml", "path: [[0 m, 0 m], [4 m, 0 m]]",
                  "path: [[0 m, 0 m], [1.5 m, 0 m], [4 m, 0 m], [4 m, -2 m], [1.5 m, -2 m], [1.5 m, -0.07 m], [3 m, -0.07 m]]")
        self.assertEqual(self.problems(), [])
        m = self.model()
        for y in (0.5, 1.5, 2.2):  # the corner reaches from (1.5, -0.07) to the vertex (1.5, 0), in the window from 1 m to 2.2 m
            self.assertGreater(m.hits("wall-n-01", (1.465, y, -0.02), (0.0, 0.0, 1.0)), 0, y)
        self.assertEqual(m.hits("wall-n-01", (1.2, 1.5, -0.02), (0.0, 0.0, 1.0)), 0)

    def test_an_opening_that_ends_at_a_corner_or_a_hair_past_it_leaves_the_corner_whole(self):
        self.edit("structure.yml", "path: [[0 m, 0 m], [4 m, 0 m]]", "path: [[0 m, 0 m], [1.4 m, 0 m], [1.4 m, -1 m]]")
        was = "    offset: 1 m\n    width: 1.2 m"
        for width in ("1.1 m", "1.1009 m"):  # 0.3 + 1.1 is over 1.4 in floats; the check allows 1 mm past the corner
            now = f"    offset: 0.3 m\n    width: {width}"
            self.edit("structure.yml", was, now)
            was = now
            self.assertEqual(self.problems(), [])
            m = self.model()
            self.assertEqual(m.hits("wall-n-01", (1.435, 1.5, 0.035), (0.0, 0.0, 1.0)), 1, width)
            self.assertEqual(m.hits("wall-n-01", (1.3, 1.5, 1.0), (0.0, 0.0, -1.0)), 0, width)

    def test_bounding_boxes_follow_size_place_and_turn(self):
        self.piece("other", "    width: 1.2 m\n    depth: 0.4 m\n    height: 0.9 m\n    base: 0.25 m\n    rotation: 0 deg\n")
        for form in FORMS:
            last = "0 deg"
            self.edit("structure.yml", "form: other\n    at: [2 m, 1.5 m]", f"form: {form}\n    at: [2 m, 1.5 m]")
            for turn in (0, 37, 90, 180, 270, 360):
                self.edit("structure.yml", f"rotation: {last}\nproducts", f"rotation: {turn} deg\nproducts")
                last = f"{turn} deg"
                c, s = abs(math.cos(math.radians(turn))), abs(math.sin(math.radians(turn)))
                x, z = 0.6 * c + 0.2 * s, 0.6 * s + 0.2 * c
                low, high = self.model().box("fur-test")
                with self.subTest(form=form, turn=turn):
                    self.close(low, (2 - x, 0.25, 1.5 - z))
                    self.close(high, (2 + x, 1.15, 1.5 + z))
            self.edit("structure.yml", f"form: {form}\n    at: [2 m, 1.5 m]", "form: other\n    at: [2 m, 1.5 m]")
            self.edit("structure.yml", f"rotation: {last}\nproducts", "rotation: 0 deg\nproducts")

    def test_round_and_outlined_pieces_keep_their_size(self):
        self.piece("other", "    width: 1 m\n    depth: 0.6 m\n    height: 0.7 m\n    shape: round\n")
        for form in FORMS:
            self.edit("structure.yml", "form: other\n    at: [2 m, 1.5 m]", f"form: {form}\n    at: [2 m, 1.5 m]")
            low, high = self.model().box("fur-test")
            with self.subTest(form=form):
                self.close(low, (1.5, 0, 1.2))
                self.close(high, (2.5, 0.7, 1.8))
            self.edit("structure.yml", f"form: {form}\n    at: [2 m, 1.5 m]", "form: other\n    at: [2 m, 1.5 m]")

    def test_the_model_is_not_mirrored(self):
        # an L whose notch is at the front left as drawn (low x, high y), and a chair whose back is away from the front
        self.piece("other", "    height: 1 m\n    outline: [[-0.5 m, -0.5 m], [0.5 m, -0.5 m], [0.5 m, 0.5 m], [0 m, 0.5 m], "
                            "[0 m, 0 m], [-0.5 m, 0 m]]\n")
        m = self.model()

        def filled(x, z):
            return m.hits("fur-test", (x, 2.0, z), (0.0, -1.0, 0.0)) > 0

        self.assertEqual([filled(2 + dx, 1.5 + dz) for dx, dz in ((-0.3, -0.3), (0.3, -0.31), (0.31, 0.3), (-0.3, 0.31))],
                         [True, True, True, False])
        self.assertAlmostEqual(m.volume("fur-test"), 0.75, delta=1e-5)
        desk_table = self.house / "spec" / "structure.yml"
        desk_table.write_text(desk_table.read_text().replace("form: other\n    at: [2 m", "form: desk\n    at: [2 m"))
        m = self.model()
        self.assertEqual([filled(2 + dx, 1.5 + dz) for dx, dz in ((-0.3, -0.3), (-0.3, 0.31))], [True, False])
        for turn, side, sign in ((0, 2, -1), (90, 0, 1), (180, 2, 1), (270, 0, -1)):
            desk_table.write_text((ROOT / "fixtures" / "example" / "spec" / "structure.yml").read_text())
            self.piece("chair", f"    width: 0.6 m\n    depth: 0.6 m\n    height: 1 m\n    rotation: {turn} deg\n")
            pts = [p for corners, _ in self.model().triangles("fur-test") for p in corners if p[1] > 0.99]
            middle = (2, 0, 1.5)[side]
            self.assertTrue(all((p[side] - middle) * sign > 0.1 for p in pts), (turn, pts))

    def test_faces_wind_outward(self):
        self.piece("other", "    width: 1 m\n    depth: 0.5 m\n    height: 0.8 m\n    rotation: 33 deg\n")
        m = self.model()
        self.assertAlmostEqual(m.volume("fur-test"), 0.4, delta=1e-5)
        low, high = m.box("fur-test")
        centre = tuple((a + b) / 2 for a, b in zip(low, high, strict=True))
        for corners, normal in m.triangles("fur-test"):
            self.assertGreater(dot(sub(corners[0], centre), normal), 0)
        for name, node in m.nodes.items():
            if "mesh" not in node:
                continue
            for (a, b, c), normal in m.triangles(name):
                face = cross(sub(b, a), sub(c, a))
                self.assertAlmostEqual(dot(face, normal) / math.sqrt(dot(face, face)), 1, delta=1e-3, msg=name)
            if name.startswith("rm-"):
                self.assertTrue(all(n[1] > 0.99 for _, n in m.triangles(name)), name)
            else:
                self.assertGreater(m.volume(name), 0, name)

    def test_a_concave_floor_is_covered_exactly_either_way_round(self):
        points = [(0, 0), (2, 0), (4, 0), (4, 3), (2, 3), (2, 1), (0, 1)]
        for outline in (points, points[::-1]):
            text = (ROOT / "fixtures" / "example" / "spec" / "structure.yml").read_text()
            written = ", ".join(f"[{x} m, {y} m]" for x, y in outline)
            (self.house / "spec" / "structure.yml").write_text(
                text.replace("    area: 12 m2\n    outline: [[0 m, 0 m], [4 m, 0 m], [4 m, 3 m], [0 m, 3 m]]", f"    outline: [{written}]"))
            triangles = self.model().triangles("rm-kitchen")
            total = 0.0
            for (a, b, c), _ in triangles:
                area = cross(sub(b, a), sub(c, a))[1] / 2
                self.assertGreater(area, 0)
                total += area
            self.assertAlmostEqual(total, 8, delta=1e-5)

    def floor(self, outline, holes):
        text = (ROOT / "fixtures" / "example" / "spec" / "structure.yml").read_text()
        write = lambda shape: "[" + ", ".join(f"[{x} m, {y} m]" for x, y in shape) + "]"  # noqa: E731
        (self.house / "spec" / "structure.yml").write_text(text.replace(
            "    area: 12 m2\n    outline: [[0 m, 0 m], [4 m, 0 m], [4 m, 3 m], [0 m, 3 m]]",
            f"    outline: {write(outline)}\n    holes: [{', '.join(write(h) for h in holes)}]"))
        return self.model().triangles("rm-kitchen")

    def covered(self, triangles, area, holes):
        """The floor is facing up, its triangles add up to `area`, and none has its centre in a hole."""
        total = 0.0
        for (a, b, c), normal in triangles:
            size = cross(sub(b, a), sub(c, a))[1] / 2
            self.assertGreater(size, 0)
            self.assertEqual(normal, (0.0, 1.0, 0.0))
            total += size
            centre = ((a[0] + b[0] + c[0]) / 3, (a[2] + b[2] + c[2]) / 3)
            for hole in holes:
                self.assertFalse(min(x for x, _ in hole) < centre[0] < max(x for x, _ in hole)
                                 and min(y for _, y in hole) < centre[1] < max(y for _, y in hole), (centre, hole))
        self.assertAlmostEqual(total, area, delta=1e-4)

    def test_a_floor_with_a_hole_is_open_there(self):
        hole = [(1, 1), (2, 1), (2, 2), (1, 2)]
        for h in (hole, hole[::-1]):
            self.covered(self.floor([(0, 0), (4, 0), (4, 3), (0, 3)], [h]), 11, [hole])

    def test_a_floor_with_several_holes(self):
        holes = [(1, 1), (1.5, 1), (1.5, 1.5), (1, 1.5)], [(2.5, 1), (3.5, 1), (3.5, 2), (2.5, 2)], [(0.5, 2.2), (1, 2.2), (0.5, 2.8)]
        self.assertFalse(self.problems())
        got = self.floor([(0, 0), (4, 0), (4, 3), (0, 3)], list(holes))
        self.assertAlmostEqual(sum(cross(sub(b, a), sub(c, a))[1] / 2 for (a, b, c), _ in got), 12 - 0.25 - 1 - 0.15, delta=1e-4)

    def test_a_hole_in_a_concave_floor_and_a_wide_hole(self):
        ell = [(0, 0), (6, 0), (6, 2), (2, 2), (2, 6), (0, 6)]
        hole = [(0.5, 0.5), (5.5, 0.5), (5.5, 1.5), (0.5, 1.5)]
        self.covered(self.floor(ell, [hole]), 20 - 5, [hole])

    def assert_tiled(self, outline, holes):
        """`outline` less `holes` is tiled exactly by positive triangles that no hole edge crosses or sits inside."""
        ring = gltf._bridged(outline if geometry.turn(outline) > 0 else outline[::-1], holes)
        self.assertIsNotNone(ring, (outline, holes))
        found = gltf._triangulate(ring)
        self.assertIsNotNone(found, (outline, holes))
        edges = [e for h in holes for e in zip(h, h[1:] + h[:1], strict=True)]
        total = 0.0
        for a, b, c in found:
            corners = ring[a], ring[b], ring[c]
            size = geometry.cross(*corners) / 2
            self.assertGreater(size, 0)
            total += size
            centre = (sum(p[0] for p in corners) / 3, sum(p[1] for p in corners) / 3)
            self.assertTrue(geometry.within(centre, outline) and not any(geometry.within(centre, h) for h in holes), (corners, centre))
            for (p, q), (r, s) in ((e, f) for e in zip(corners, corners[1:] + corners[:1], strict=True) for f in edges):
                d = [geometry.cross(r, s, p), geometry.cross(r, s, q), geometry.cross(p, q, r), geometry.cross(p, q, s)]
                self.assertFalse(d[0] * d[1] < -1e-9 and d[2] * d[3] < -1e-9, ((p, q), (r, s)))  # a proper crossing
        area = lambda poly: abs(sum(x1 * y2 - x2 * y1 for (x1, y1), (x2, y2) in zip(poly, poly[1:] + poly[:1], strict=True))) / 2  # noqa: E731
        self.assertAlmostEqual(total, area(outline) - sum(area(h) for h in holes), delta=1e-6)

    def test_holes_either_side_of_a_shared_bridge_vertex(self):
        outline = [(0, 0), (4, 0), (4, 4), (0, 4)]
        self.assert_tiled(outline, [[(0.9, 1), (2.9, 1), (2.9, 1.5), (0.9, 1.5)], [(1.2, 0.5), (2.0, 0.5), (2.0, 0.8), (1.2, 0.8)]])

    def test_two_holes_nearest_the_same_corner(self):
        for outline in ([(0, 0), (10, 0), (10, 10), (0, 10)], [(0, 0), (10, 0), (10, 10), (0, 10)][::-1]):
            self.assert_tiled(outline, [[(1.1, 0.7), (2.1, 0.7), (2.1, 0.5), (1.1, 0.5)], [(1.7, 4.4), (3.7, 2.4), (1.7, 2.4)]])

    def test_many_shapes_of_holes_in_flat_and_concave_outlines(self):
        rng = random.Random(7)
        for outline in ([(0, 0), (20, 0), (20, 20), (0, 20)], [(0, 0), (20, 0), (20, 8), (8, 8), (8, 20), (0, 20)]):
            for _ in range(40):
                holes = []
                for cx in range(1, 16, 4):
                    for cy in range(1, 16, 4):
                        if rng.random() < 0.4 or (len(outline) == 6 and cx >= 5 and cy >= 5):
                            continue
                        x, y, w, h = cx + rng.random(), cy + rng.random(), 0.5 + 2 * rng.random(), 0.5 + 2 * rng.random()
                        holes.append(rng.choice([
                            [(x, y), (x + w, y), (x + w, y + h), (x, y + h)],
                            [(x, y), (x + w, y), (x, y + h)],
                            [(x, y), (x + w, y), (x + w, y + h / 2), (x + w / 2, y + h / 2), (x + w / 2, y + h), (x, y + h)]]))
                if holes:
                    self.assert_tiled(outline, holes)

    def test_a_row_of_holes_is_modelled(self):
        holes = [[(0.1 + 0.12 * i, 1), (0.2 + 0.12 * i, 1), (0.2 + 0.12 * i, 2), (0.1 + 0.12 * i, 2)] for i in range(32)]
        got = self.floor([(0, 0), (4, 0), (4, 3), (0, 3)], holes)
        self.assertAlmostEqual(sum(cross(sub(b, a), sub(c, a))[1] / 2 for (a, b, c), _ in got), 12 - 32 * 0.1, delta=1e-4)

    def test_the_model_with_holes_is_deterministic(self):
        hole = [(1, 1), (2, 1), (2, 2), (1, 2)]
        self.floor([(0, 0), (4, 0), (4, 3), (0, 3)], [hole])
        self.assertEqual(self.blob(), self.blob())

    def test_stacking_and_parts(self):
        m = self.model()
        self.close((m.box("fur-desk")[1][1], m.box("fur-lamp")[0][1], m.box("fur-lamp")[1][1]), (0.75, 0.75, 1.2))
        down = (0.0, -1.0, 0.0)
        self.assertEqual(m.hits("fur-desk", (-1.5, 0.3, 0.48), down), 0)  # a desk is a top and legs: air under the middle
        self.assertGreater(m.hits("fur-desk", (-1.5, 1.0, 0.48), down), 0)
        boards = sum(1 for corners, n in m.triangles("fur-shelving") if n[1] > 0.99) // 2
        self.assertEqual(boards, 4 + 2)  # four shelves and the tops of two uprights

    def test_what_is_not_measured_is_not_invented(self):
        self.edit("structure.yml", "    width: 0.6 m\n    depth: 0.6 m\n", "")  # the chair: no footprint
        self.edit("structure.yml", "    height: 1.8 m\n", "")  # the shelving: a footprint only
        self.edit("structure.yml", "  height: 750 mm\n    source", "  source")  # the desk and so what stands on it
        m = self.model()
        self.assertNotIn("mesh", m.nodes["fur-chair"])
        low, high = m.box("fur-shelving")
        self.close((low[1], high[1]), (0.001, 0.001))
        self.assertEqual(m.nodes["fur-desk"]["extras"]["unmeasured"], ["height"])
        self.assertNotIn("mesh", m.nodes["fur-lamp"])
        self.assertEqual(m.nodes["fur-lamp"]["extras"]["unmeasured"], ["base"])

    def test_two_runs_are_identical(self):
        self.assertEqual(self.blob(), self.blob())

    def test_only_plain_geometry_is_in_the_file(self):
        blob = self.blob()
        for path in (self.house / "inventory").rglob("*.yml"):
            doc = spec.load_yaml(path)
            for item in [*doc.get("containers", []), *doc.get("items", [])]:
                self.assertNotIn(item["id"].encode(), blob)
                self.assertNotIn(str(item.get("name", item["id"])).encode(), blob)
        for word in (b"Example cottage", b"Kitchen window", b"Invoice", b"Example Furniture", b"Desk", b"sha256", b"/Users"):
            self.assertNotIn(word, blob)
        kinds = {**KINDS, "openings": {**KINDS["openings"], "sealed": True}}
        self.assertNotIn(b"op-n-window", gltf.render(self.house, kinds))

    def test_a_future_state_is_marked_and_cut(self):
        with states.derived_house(self.house, KINDS, set(), "kitchen-reno") as view:
            m = Model(gltf.render(view, KINDS, "kitchen-reno"))
        self.assertEqual(m.doc["scenes"][0]["extras"]["state"], "kitchen-reno")
        self.assertEqual(m.hits("wall-i-01", (3.5, 1.5, 0.7), (1.0, 0.0, 0.0)), 0)

    def test_nothing_to_draw_and_sizes_beyond_float_are_errors(self):
        self.piece("other", f"    width: 1{'0' * 60} m\n    depth: 1 m\n    height: 1 m\n", room="rm-living", at="[6 m, 2 m]")
        with self.assertRaisesRegex(gltf.GltfError, "too large"):
            self.blob()
        (self.house / "spec" / "structure.yml").write_text("schema_version: 1\nbuildings:\n  - id: bld-main\n    name: B\n")
        (self.house / "spec" / "systems.yml").unlink()
        with self.assertRaisesRegex(gltf.GltfError, "nothing to draw"):
            self.blob()


class Status(Built):
    """The model is the house as it will stand: without what is to be demolished, with what is new."""

    def mark(self, eid, status):
        self.edit("structure.yml", f"  - id: {eid}\n", f"  - id: {eid}\n    status: {status}\n")

    def checked(self):
        self.assertEqual(self.problems(), [])
        return self.model()

    def extras(self, m, *ids):
        return [m.nodes[e]["extras"].get("status") for e in ids]

    def test_a_window_to_be_demolished_leaves_its_wall_whole_and_a_new_one_cuts_it(self):
        whole = 4.14 * 2.4 * 0.14
        ray = ((1.1, 1.5, -1.0), (0.0, 0.0, 1.0))  # through the old window, beside the new one
        self.assertEqual(self.model().hits("wall-n-01", *ray), 0)
        self.mark("op-n-window", "demolish")
        m = self.checked()
        self.assertEqual(m.hits("wall-n-01", *ray), 2)
        self.assertAlmostEqual(m.volume("wall-n-01"), whole, places=5)
        self.edit("structure.yml", "\nopenings:\n", "\nopenings:\n  - {id: op-n-new, wall: wall-n-01, form: window, status: new, "
                                                    "offset: 1.5 m, width: 1 m, sill: 1 m, head: 2 m}\n")
        m = self.checked()
        self.assertEqual((m.hits("wall-n-01", *ray), m.hits("wall-n-01", (1.6, 1.5, -1.0), ray[1])), (2, 0))
        self.assertAlmostEqual(m.volume("wall-n-01"), whole - 0.14, places=5)
        self.assertEqual(self.extras(m, "op-n-window", "op-n-new", "wall-n-01"), ["demolish", "new", None])

    def test_what_is_to_be_demolished_keeps_its_node_and_has_no_mesh(self):
        self.edit("structure.yml", "    on: fur-desk\n", "")  # the lamp stays
        self.edit("structure.yml", "\nfurnishings:\n", "\nstairs:\n  - id: st-old\n    level: lv-1\n    to: lv-2\n    path: [[5 m, 2 m], [8 m, 2 m]]\n"
                                                       "    width: 0.8 m\n    risers: 16\nfurnishings:\n")
        self.edit("structure.yml", "rooms:\n  - id", "  - {id: lv-2, building: bld-main, elevation: 2.8 m}\nrooms:\n  - id")
        before, gone = self.checked(), ("rm-kitchen", "wall-i-01", "fur-desk", "st-old")
        for eid in gone:
            self.mark(eid, "demolish")
        m = self.checked()
        self.assertEqual(set(m.nodes), set(before.nodes))
        self.assertEqual({e for e, n in before.nodes.items() if "mesh" in n} - {e for e, n in m.nodes.items() if "mesh" in n}, set(gone))
        self.assertEqual(m.nodes["wall-i-01"]["translation"], before.nodes["wall-i-01"]["translation"])
        self.assertEqual(self.extras(m, *gone, "op-i-passage"), ["demolish"] * 5)  # the passage goes with its wall
        self.assertEqual(m.box("fur-lamp"), before.box("fur-lamp"))

    def test_what_stays_is_not_marked_and_the_model_of_it_is_the_same(self):
        before = self.blob()
        self.assertNotIn(b'"status"', before)
        self.mark("wall-n-02", "existing")
        self.assertEqual(self.blob(), before)

    def test_a_new_level_marks_what_is_on_it(self):
        self.mark("lv-1", "new")
        m = self.checked()
        self.assertEqual(self.extras(m, "lv-1", "rm-kitchen", "wall-n-02", "op-bay-window", "wall-n-01", "op-n-window", "fur-desk"),
                         ["new"] * 4 + [None] * 3)  # wall-n-01 says it is there already, and a desk is not part of the level

    def test_nothing_that_stays_is_nothing_to_draw(self):
        self.edit("structure.yml", "    status: existing\n", "")
        self.mark("bld-main", "demolish")
        text = (self.house / "spec" / "structure.yml").read_text()
        (self.house / "spec" / "structure.yml").write_text(text[:text.index("furnishings:")])
        with self.assertRaisesRegex(gltf.GltfError, "nothing that stays"):
            self.blob()


def overlaid(m):
    """The pairs of wall nodes with faces that look the same way and lie on each other, over more than 1 mm2."""
    planes, found = {}, set()
    for name in sorted(n for n, v in m.nodes.items() if n.startswith("wall-") and "mesh" in v):
        for corners, normal in m.triangles(name):
            axis = max(range(3), key=lambda i: abs(normal[i]))
            flat = [tuple(p[i] for i in range(3) if i != axis) for p in corners]
            if geometry.area(flat) > 1e-6:
                planes.setdefault((axis, normal[axis] > 0), []).append((name, flat, normal, dot(corners[0], normal)))
    for faces in planes.values():
        faces.sort(key=lambda f: f[3])
        for i, (name, flat, normal, at) in enumerate(faces):
            for other, more, way, there in faces[i + 1:]:
                if there - at > 1e-5:
                    break
                if dot(normal, way) > 1 - 1e-9 and geometry.shared_area([flat], [more]) > 1e-6:
                    found.add((name, other))
    return found


class Corners(Built):
    """Where walls meet, the ground they share belongs to one of them. The walls under test stand on their own, up the page."""

    def stand(self, *walls):
        """wall-t-0, wall-t-1 and so on, each (path, thickness, height, more); the model, and the sum of their volumes."""
        text = (ROOT / "fixtures" / "example" / "spec" / "structure.yml").read_text()
        written = "".join(f"  - {{id: wall-t-{i}, level: lv-1, thickness: {thickness} m, height: {high} m, path: "
                          f"[{', '.join(f'[{x} m, {y - 20} m]' for x, y in path)}]{more}}}\n"
                          for i, (path, thickness, high, more) in enumerate(walls))
        (self.house / "spec" / "structure.yml").write_text(text.replace("\nopenings:\n", f"\n{written}openings:\n"))
        self.assertEqual(self.problems(), [])
        m = self.model()
        return m, sum(m.volume(f"wall-t-{i}") for i in range(len(walls)) if "mesh" in m.nodes[f"wall-t-{i}"])

    def test_no_faces_of_the_example_lie_on_each_other(self):
        self.assertEqual(overlaid(self.model()), set())

    def test_no_faces_lie_on_each_other_where_two_walls_meet_and_no_space_is_lost(self):
        along, half = [(0, 0), (4, 0)], 0.07
        for name, first, second, shared in (  # shared: the ground both cover, in m2
                ("L", (along, 0.14, 2.4), ([(0, 0), (0, 3)], 0.14, 2.4), 0.14 ** 2),
                ("L, not as thick", (along, 0.14, 2.4), ([(0, 3), (0, 0)], 0.3, 2.4), 0.14 * 0.22),
                ("L, not as high", (along, 0.14, 2.4), ([(0, 0), (0, 3)], 0.14, 1.1), 0.14 ** 2),
                ("T", (along, 0.14, 2.4), ([(2, 0), (2, 3)], 0.14, 2.4), 0.14 ** 2),
                ("T, the end first", ([(2, 3), (2, 0)], 0.1, 2.4), (along, 0.14, 3), 0.1 * 0.12),
                ("T, the end through", (along, 0.1, 2.4), ([(2, 0), (2, 3)], 0.3, 2.4), 0.03),
                ("X", (along, 0.14, 2.4), ([(2, -1), (2, 3)], 0.14, 2.4), 0.14 ** 2),
                ("in line", (along, 0.14, 2.4), ([(4, 0), (6, 0)], 0.14, 2.4), 0.14 ** 2),
                ("slanted T", (along, 0.14, 2.4), ([(2, 0), (3, 1)], 0.14, 2.4), None),
                ("slanted L", (along, 0.14, 2.4), ([(0, 0), (-2, 3)], 0.14, 3), None),
                ("sharp L", (along, 0.14, 2.4), ([(0, 0), (4, 1)], 0.2, 2.4), None)):
            with self.subTest(name):
                m, volume = self.stand((*first, ""), (*second, ""))
                self.assertEqual(overlaid(m), set())
                boxes = []
                for path, thickness, _ in (first, second):
                    (ax, ay), (bx, by) = path
                    size = math.dist(*path)
                    ux, uy, half = (bx - ax) / size * thickness / 2, (by - ay) / size * thickness / 2, thickness / 2
                    ends = [(ax - ux - uy, ay - uy + ux), (bx + ux - uy, by + uy + ux), (bx + ux + uy, by + uy - ux), (ax - ux + uy, ay - uy - ux)]
                    boxes.append((ends, (size + 2 * half) * thickness))
                both = geometry.shared_area([boxes[0][0]], [boxes[1][0]])
                if shared is not None:
                    self.assertAlmostEqual(both, shared, places=9)
                whole = boxes[0][1] * first[2] + boxes[1][1] * second[2] - both * min(first[2], second[2])
                self.assertAlmostEqual(volume, whole, delta=2e-5)

    def test_a_wall_ends_on_a_curved_one_and_a_curve_on_a_wall(self):
        bay = ([(0, 0), (1, 0), (3.4, 0), (4.5, 0)], 0.14, 2.4, ", bulges: [0 m, 0.4 m, 0 m]")
        for x, y in ((1, 0), (2.2, -0.4), (3.4, 0)):
            m, _ = self.stand(bay, ([(x, y), (x, 3)], 0.1, 2.4, ""))
            self.assertEqual(overlaid(m), set(), x)
            self.assertAlmostEqual(m.box("wall-t-1")[1][2], 3.05 - 20, places=4)
        m, _ = self.stand(([(0, 0), (4, 0)], 0.14, 2.4, ", bulges: [1 m]"), ([(4, -2), (4, 2)], 0.2, 3, ""))
        self.assertEqual(overlaid(m), set())

    def test_the_end_stops_at_the_face_and_the_higher_wall_goes_on_above(self):
        m, _ = self.stand(([(2, 0), (2, 3)], 0.14, 2.4, ""), ([(0, 0), (4, 0)], 0.14, 2.4, ""))
        self.close(m.box("wall-t-0")[0], (1.93, 0, 0.07 - 20))  # not at the outer face, though it is the first
        self.assertEqual(len(m.triangles("wall-t-1")), 12)
        m, _ = self.stand(([(0, 0), (4, 0)], 0.14, 1.1, ""), ([(2, 0), (2, 3)], 0.14, 2.4, ""))
        down = (0.0, -1.0, 0.0)
        self.assertEqual([m.hits(e, (1.98, 3.0, 0.01 - 20), down) for e in ("wall-t-0", "wall-t-1")], [2, 2])
        self.close(m.box("wall-t-1")[0], (1.93, 0, -0.07 - 20))

    def test_a_closed_loop_with_openings_at_its_corners(self):
        ring = [(0, 0), (4, 0), (4, 3), (0, 3), (0, 0)]
        for paths, more in (([ring[i:i + 2] for i in range(4)], 0), ([ring[:3], ring[2:]], 0.07 ** 2), ([ring[:4], ring[3:]], 0.07 ** 2)):
            m, volume = self.stand(*((path, 0.14, 2.4, "") for path in paths))
            self.assertEqual(overlaid(m), set())
            self.assertAlmostEqual(volume, (4.14 * 3.14 - 3.86 * 2.86) * 2.4, delta=2e-5)
            self.edit("structure.yml", "\nopenings:\n",
                      "\nopenings:\n  - {id: op-t, wall: wall-t-0, form: door, offset: 0 m, width: 1 m, head: 2 m}\n"
                      "  - {id: op-u, wall: wall-t-0, form: window, offset: 3 m, width: 1 m, sill: 1 m, head: 2 m}\n")
            self.assertEqual(self.problems(), [])
            m = self.model()
            self.assertEqual(overlaid(m), set())
            filled = lambda x: sum(m.hits(f"wall-t-{i}", (x, 1.5, -21), (0.0, 0.0, 1.0)) for i in range(len(paths)))  # noqa: E731, B023
            self.assertEqual([filled(x) for x in (0.1, 0.9, 1.1, 2.9, 3.1, 3.9)], [2, 2, 4, 4, 2, 2])  # 2: the wall across the room
            left = sum(m.volume(f"wall-t-{i}") for i in range(len(paths)))
            self.assertAlmostEqual(left, volume - (0.93 * 2 + 0.93) * 0.14 - more, delta=2e-5)  # `more`: a bend has no square end

    def test_one_to_be_demolished_takes_no_part_and_one_wholly_inside_another_has_no_mesh(self):
        ell = ([(0, 0), (4, 0)], 0.14, 2.4, ""), ([(0, 0), (0, 3)], 0.14, 2.4, "")
        for gone, stays, long in ((0, 1, 3), (1, 0, 4)):
            marked = [(*w[:3], ", status: demolish" if i == gone else ", status: new") for i, w in enumerate(ell)]
            m, _ = self.stand(*marked)
            self.assertNotIn("mesh", m.nodes[f"wall-t-{gone}"])
            self.assertAlmostEqual(m.volume(f"wall-t-{stays}"), (long + 0.14) * 0.14 * 2.4, places=5)
        m, volume = self.stand(ell[0], ([(1, 0), (3, 0)], 0.1, 2, ""))
        self.assertNotIn("mesh", m.nodes["wall-t-1"])
        self.close(m.nodes["wall-t-1"]["translation"], (1, 0, -20))
        self.assertAlmostEqual(volume, 4.14 * 0.14 * 2.4, places=5)

    def test_a_thickness_typed_with_too_many_zeros_does_not_hang_the_model(self):
        blocks, rng = [], random.Random(1)
        for zeros in (12, 15, 30):
            path = [[f"{rng.uniform(-9, 9):.3f} m", f"{rng.uniform(-9, 9):.3f} m"] for _ in range(3)]
            wall = {"path": path, "thickness": f"14{'0' * zeros} m"}
            blocks += [(zeros, *block) for block in walls.blocks(wall, float(f"7{'0' * zeros}"), 2.4)]
        self.assertTrue(walls.apart(blocks))

    def test_what_any_walls_fill_is_filled_once_and_nothing_else(self):
        rng = random.Random(3)
        for _ in range(60):
            blocks = []
            for owner in range(rng.randint(1, 4)):
                path, half, high = [(0.0, 0.0)], rng.choice((0.05, 0.07, 0.15)), rng.choice((1.1, 2.4))
                for _ in range(rng.randint(1, 3)):
                    path.append(tuple(c + rng.uniform(-2, 2) for c in path[-1]))
                wall = {"path": [[f"{x:.3f} m", f"{y:.3f} m"] for x, y in path], "thickness": f"{2 * half} m",
                        "bulges": [rng.choice(("0 m", "0.05 m"))] * (len(path) - 1)}
                window = {"offset": f"{rng.choice((0, 0.2))} m", "width": "0.4 m", "sill": "0.5 m", "head": "2 m"}
                blocks += [(owner, *block) for block in walls.blocks(wall, half, high, [window])]
            after = walls.apart(blocks)
            for _ in range(300):
                x, y = (c + rng.uniform(-0.3, 0.3) for c in rng.choice(rng.choice(blocks)[1]))
                z = rng.uniform(0, 2.4)
                before, now = ([b for b in some if b[2] < z < b[3] and geometry.within((x, y), b[1])] for some in (blocks, after))
                self.assertEqual(len(now), min(len(before), 1), (x, y, z))


class Curved(Built):
    """wall-n-01 made a half circle of 2 m radius about (2, 0) bowing up the page, its window moved to 4 m to 5.2 m along the arc."""

    def setUp(self):
        super().setUp()
        self.edit("structure.yml", "path: [[0 m, 0 m], [4 m, 0 m]]", "path: [[0 m, 0 m], [4 m, 0 m]]\n    bulges: [2 m]")
        self.edit("structure.yml", "    offset: 1 m\n    width: 1.2 m", "    offset: 4 m\n    width: 1.2 m")

    def ray(self, m, along, high):
        """Triangles of the wall hit by a ray from the circle's centre out through the arc `along` metres from its start."""
        angle = math.pi + along / 2
        return m.hits("wall-n-01", (2.0, high, 0.0), (math.cos(angle), 0.0, math.sin(angle)))

    def test_the_wall_follows_the_arc_and_its_window_is_at_its_offset_along_it(self):
        m = self.model()
        self.assertEqual(self.problems(), [])
        low, high = m.box("wall-n-01")
        self.assertAlmostEqual(low[2], -2.07, delta=0.01)  # the apex, and half the thickness beyond it
        self.assertAlmostEqual(high[0], 4.07, delta=0.01)
        for along in (4.05, 4.6, 5.15):
            self.assertEqual(self.ray(m, along, 1.5), 0, along)
            self.assertGreaterEqual(self.ray(m, along, 0.5), 2, along)
        for along in (3.9, 5.25, 1.0):
            self.assertGreaterEqual(self.ray(m, along, 1.5), 2, along)

    def test_nothing_stands_in_the_window_at_any_point_along_it(self):
        m = self.model()
        for k in range(1, 120):
            along = 4.0 + 1.2 * k / 120
            self.assertEqual(self.ray(m, along, 1.5), 0, along)  # also just past the bends between the flat pieces
        for k in range(21, 27):  # each bend between two flat pieces in the window, from the first (4.12 m) to the last (5.11 m)
            along = 2 * math.pi * k / geometry.ARC_STEPS
            self.assertEqual(self.ray(m, along + 0.001, 1.5), 0, along)

    def test_a_window_that_ends_a_hair_past_a_bend_inside_the_arc_cuts_that_bend_too(self):
        self.edit("structure.yml", "    offset: 4 m\n    width: 1.2 m", "    offset: 4 m\n    width: 1.3033 m")
        self.assertEqual(self.problems(), [])
        bend = 2 * math.pi * 27 / geometry.ARC_STEPS  # 5.3014 m along
        self.assertEqual(self.ray(self.model(), bend - 0.002, 1.5), 0)

    def test_a_repeated_point_in_a_curved_wall_does_not_crash_the_model(self):
        self.edit("structure.yml", "path: [[0 m, 0 m], [4 m, 0 m]]\n    bulges: [2 m]", "path: [[0 m, 0 m], [4 m, 0 m], [4 m, 0 m]]\n    bulges: [2 m, 0 m]")
        self.assertTrue(self.problems())  # the check names it
        self.assertTrue(self.blob())

    def test_the_opening_node_sits_on_the_arc(self):
        node = self.model().nodes["op-n-window"]
        angle = math.pi + 4.6 / 2
        self.close(node["translation"], (2 + 2 * math.cos(angle), 0.9, 2 * math.sin(angle)))
        self.assertEqual(node["extras"]["width"], 1.2)


class Small(Built):
    def test_a_room_too_small_to_model_is_named(self):
        self.edit("structure.yml", "    area: 12 m2\n    outline: [[0 m, 0 m], [4 m, 0 m], [4 m, 3 m], [0 m, 3 m]]",
                  "    outline: [[0 m, 0 m], [0.0000004 m, 0 m], [0.0000004 m, 0.0000004 m], [0 m, 0.0000004 m]]")
        with self.assertRaisesRegex(gltf.GltfError, "rm-kitchen"):
            self.blob()

    def test_legs_that_do_not_fit_give_the_filled_outline(self):
        self.piece("desk", "    height: 1 m\n    outline: [[-0.5 m, -0.3 m], [0.5 m, -0.3 m], [0.5 m, 0.3 m], [0.46 m, 0.3 m], "
                           "[0.46 m, -0.26 m], [-0.5 m, -0.26 m]]\n")
        self.assertAlmostEqual(self.model().volume("fur-test"), 0.04 + 0.04 * 0.56, delta=1e-6)

    def test_a_chair_too_large_for_the_leg_arithmetic_is_still_drawn(self):
        self.piece("chair", "    width: 0.5 m\n    depth: 0.5 m\n    height: 1 m\n")
        with mock.patch.object(furnishings, "_overlap_area", return_value=0.0):  # as rounding does for a billion-metre chair
            self.assertIn("fur-test", self.model().nodes)

    def test_an_opening_on_a_wall_without_a_path_has_no_position(self):
        self.edit("structure.yml", "    path: [[0 m, 0 m], [4 m, 0 m]]\n", "")
        node = self.model().nodes["op-n-window"]
        self.assertEqual(node["extras"]["unmeasured"], ["position"])
        self.assertNotIn("translation", node)


class Command(HouseCase):
    def command(self, before=None, **kw):
        root = self.tmp / "root"
        shutil.rmtree(root, ignore_errors=True)
        shutil.copytree(self.house, root / "fixtures" / "example")
        shutil.copytree(ROOT / "schemas", root / "schemas")
        shutil.copy(ROOT / "policy.toml", root / "policy.toml")
        if before:
            before(root)
        args = type("A", (), {"cmd": "gltf", "house": "example", "state": None, "out": None, **kw})()
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = cli.run_query(args, root=root)
        return code, out.getvalue(), err.getvalue(), root

    def test_writes_under_build_by_default_or_to_the_named_file(self):
        code, out, _, root = self.command()
        path = root / "build" / "example.glb"
        self.assertEqual((code, out), (0, f"{path}\n"))
        self.assertEqual(path.read_bytes(), gltf.render(self.house, KINDS))
        code, _, _, root = self.command(state="kitchen-reno")
        self.assertTrue((root / "build" / "example_kitchen-reno.glb").is_file())
        target = self.tmp / "deep" / "x.glb"
        self.assertEqual(self.command(out=str(target))[0], 0)
        self.assertEqual(target.read_bytes(), gltf.render(self.house, KINDS))

    def refused(self, out, word, before=None, keep=()):
        code, printed, err, root = self.command(out=str(out), before=before)
        self.assertEqual((code, printed), (1, ""), err)
        self.assertIn(word, err)
        for path in keep:
            self.assertEqual((root / path).read_bytes(), (self.house / path.removeprefix("fixtures/example/")).read_bytes())
        self.assertEqual([p for p in self.tmp.rglob("*.new")], [])

    def test_never_overwrites_what_is_not_a_model(self):
        root, spec_file = self.tmp / "root", "fixtures/example/house.yml"
        self.refused(root / spec_file, ".glb", keep=[spec_file])
        other = self.tmp / "other.glb"
        other.write_text("notes")
        self.refused(other, "not a glTF")
        self.assertEqual(other.read_text(), "notes")
        (self.tmp / "dir.glb").mkdir()
        self.refused(self.tmp / "dir.glb", "not a glTF")
        other.write_bytes(b"glTF old")
        self.assertEqual(self.command(out=str(other))[0], 0)
        self.assertEqual(other.read_bytes(), gltf.render(self.house, KINDS))

    def test_inside_the_checkout_only_build_is_written(self):
        root = self.tmp / "root"
        for out in ("x.glb", "fixtures/example/x.glb", "build/../fixtures/example/x.glb", "build/../x.glb"):
            self.refused(root / out, "under build/")
            self.assertFalse((root / out).exists(), out)
        self.assertEqual(self.command(out=str(root / "build" / "a" / "x.glb"))[0], 0)
        self.assertEqual(self.command(out=str(root / "build" / ".." / ".." / "beside.glb"))[0], 0)
        self.assertTrue((self.tmp / "beside.glb").is_file())
        (self.tmp / "outside").symlink_to(root / "fixtures")
        self.refused(self.tmp / "outside" / "x.glb", "under build/")
        if (self.tmp / "ROOT").exists():  # a case-insensitive filesystem: the same folder by another name
            self.refused(self.tmp / "ROOT" / "x.glb", "under build/")

    def test_no_symlink_is_written_through(self):
        spec_file = "fixtures/example/house.yml"

        def linked_file(root):
            (root / "build").mkdir()
            (root / "build" / "example.glb").symlink_to(root / spec_file)

        def linked_folder(root):
            (root / "build").symlink_to(root / "fixtures" / "example")

        def linked_elsewhere(root):
            (root / "build").symlink_to(self.tmp)

        for before in (linked_file, linked_folder, linked_elsewhere):
            code, out, err, root = self.command(before=before)
            self.assertEqual((code, out), (1, ""), before.__name__)
            self.assertIn("symlink", err)
            self.assertEqual((root / spec_file).read_bytes(), (self.house / "house.yml").read_bytes())
            self.assertFalse((root / "fixtures" / "example" / "example.glb").exists())
            self.assertFalse((self.tmp / "example.glb").exists())
        (self.tmp / "real.glb").write_bytes(b"glTF")
        (self.tmp / "link.glb").symlink_to(self.tmp / "real.glb")
        self.refused(self.tmp / "link.glb", "symlink")

    def test_default_names_cannot_collide(self):
        self.assertNotIn("_", "".join(spec.SLUG.pattern))
        _, out, _, root = self.command(state="kitchen-reno")
        self.assertEqual(out, f"{root / 'build' / 'example_kitchen-reno.glb'}\n")

    def test_refuses_a_spec_that_fails_its_checks(self):
        self.edit("structure.yml", "offset: 1 m\n    width: 1.2 m", "offset: 9 m\n    width: 1.2 m")
        code, out, err, root = self.command()
        self.assertEqual((code, out), (1, ""))
        self.assertIn("op-n-window", err)
        self.assertFalse((root / "build").exists())

    def test_the_parser_knows_the_command(self):
        with redirect_stdout(io.StringIO()), self.assertRaises(SystemExit) as done:
            cli.main(["gltf", "--help"])
        self.assertEqual(done.exception.code, 0)


if __name__ == "__main__":
    unittest.main()
