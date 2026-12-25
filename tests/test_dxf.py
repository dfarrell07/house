"""The CAD drawing: valid DXF groups, y up, true arcs, walls cut at their openings, and names that stay text."""

import io
import math
import random
import re
import shutil
import sys
import unittest
import xml.etree.ElementTree as ET
from contextlib import redirect_stderr, redirect_stdout
from fractions import Fraction
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from test_schema import KINDS, HouseCase  # noqa: E402
from test_stairs import DOGLEG, ELL, StairCase  # noqa: E402

from tools.house import __main__ as cli  # noqa: E402
from tools.house import dxf, geometry, gltf, ifc, plan  # noqa: E402

NORTH = "    path: [[0 m, 0 m], [4 m, 0 m]]\n"  # wall-n-01, 140 mm thick, with the kitchen window at offset 1 m, 1.2 m wide
WINDOW = "offset: 1 m\n    width: 1.2 m"


def groups(text):
    """(code, value) pairs of a DXF text; fails when the lines do not pair up."""
    assert text.isascii() and text.endswith("\n")
    lines = text[:-1].split("\n")
    assert len(lines) % 2 == 0
    return [(int(code), value) for code, value in zip(lines[::2], lines[1::2], strict=True)]


def records(pairs):
    """[(type, [(code, value), ...])], one per group 0."""
    out = []
    for code, value in pairs:
        if code == 0:
            out.append((value, []))
        elif out:
            out[-1][1].append((code, value))
    return out


def entities(text):
    """[(type, layer, points or None, its groups)]: a polyline has its vertices as (x, y, bulge)."""
    found = records(groups(text))
    start = found.index(("SECTION", [(2, "ENTITIES")]))
    out = []
    for name, fields in found[start + 1:]:
        got = dict(fields)
        if name == "ENDSEC":
            return out
        if name == "VERTEX":
            assert got[8] == out[-1][1]
            out[-1][2].append((float(got[10]), float(got[20]), float(got.get(42, 0))))
        elif name != "SEQEND":
            out.append((name, got[8], [], got))
    raise AssertionError("no ENDSEC")


def circle(p, q):
    """(centre x, centre y, radius) of the arc a DXF bulge draws from vertex p to vertex q, by the format's own definition."""
    (x1, y1, b), (x2, y2, _) = p, q
    chord = math.dist((x1, y1), (x2, y2))
    sagitta, radius = b * chord / 2, chord * (1 + b * b) / (4 * abs(b))
    ux, uy = (x2 - x1) / chord, (y2 - y1) / chord
    away = math.copysign(radius, b) - sagitta  # a positive bulge bows to the right of the way from p to q, the centre is on the left
    return (x1 + x2) / 2 - uy * away, (y1 + y2) / 2 + ux * away, radius


def box(got):
    """(left, bottom, right, top) of a centred text that reads across or up the page, by the plan's generous estimate of its width."""
    x, y, height = (float(got[code]) for code in (10, 20, 40))
    long, up = plan._text_width(got[1]) * height / dxf.CAPITALS / 2, float(got[50]) == 90
    assert up or float(got[50]) == 0
    tail = 0.8 * height  # to the bottom of a g
    return (x - height / 2, y - long, x + tail, y + long) if up else (x - long, y - tail, x + long, y + height / 2)


def apart(a, b):
    return a[2] < b[0] or b[2] < a[0] or a[3] < b[1] or b[3] < a[1]


class Drawing(HouseCase):
    def text(self, **kw):
        return dxf.render(self.house, "Example cottage", KINDS, **kw)

    def lines(self, layer, **kw):
        return [pts for name, on, pts, _ in entities(self.text(**kw)) if name == "POLYLINE" and on == layer]

    def texts(self, layer="TEXT"):
        return [got[1] for name, on, _, got in entities(self.text()) if name == "TEXT" and on == layer]

    def north(self, path, bulges="", window=WINDOW):
        """The outlines of the north kitchen wall alone, with another path."""
        self.edit("structure.yml", NORTH, f"    path: {path}\n" + (f"    bulges: {bulges}\n" if bulges else ""))
        self.edit("structure.yml", WINDOW, window)
        self.assertEqual([p for p in self.problems() if "states" not in p], [])
        view = plan.drawing(self.house, "x", KINDS)
        out = dxf._wall("wall-n-01", view.walls["wall-n-01"], [(e, d) for e, d in view.openings if d["wall"] == "wall-n-01"], 50)
        wrapped = "  0\nSECTION\n  2\nENTITIES\n" + "".join(out) + "  0\nENDSEC\n"
        found = entities(wrapped)
        return [p for _, on, p, _ in found if on == "WALLS"], [p for _, on, p, _ in found if on == "WINDOWS"]

    def near(self, found, wanted, places=3):
        self.assertEqual(len(found), len(wanted), found)
        for a, b in zip(found, wanted, strict=True):
            for x, y in zip(a, b, strict=False):
                self.assertAlmostEqual(x, y, places=places)


class File(Drawing):
    def test_it_is_a_release_12_file_whose_layers_and_line_types_are_all_declared(self):
        found = records(groups(self.text()))
        self.assertEqual([dict(f)[2] for n, f in found if n == "SECTION"], ["HEADER", "TABLES", "ENTITIES"])
        self.assertIn((9, "$ACADVER"), found[0][1])
        self.assertIn((1, "AC1009"), found[0][1])
        self.assertEqual(found[-1], ("EOF", []))
        layers = {dict(f)[2]: dict(f) for n, f in found if n == "LAYER"}
        self.assertEqual(set(layers), {"ROOMS", "WALLS", "DOORS", "WINDOWS", "PASSAGES", "STAIRS", "FURNITURE", "TEXT", "IDS"})
        self.assertLessEqual({f[6] for f in layers.values()}, {dict(f)[2] for n, f in found if n == "LTYPE"})
        self.assertEqual({on for _, on, _, _ in entities(self.text())}, set(layers) - {"STAIRS"})  # the example has one level
        self.assertEqual([k for k, f in layers.items() if int(f[62]) < 0], ["IDS"])  # listed but switched off
        self.assertEqual([k for k, f in layers.items() if f[6] == "DASHED"], ["PASSAGES"])
        for name, fields in found:
            if name == "TABLE":
                self.assertEqual(int(dict(fields)[70]), sum(n == dict(fields)[2] for n, _ in found))

    def test_the_extents_in_the_header_are_those_of_the_layers_that_are_on(self):
        header = next(f for n, f in records(groups(self.text())) if n == "SECTION")
        low, high = ([float(v) for _, v in header[header.index((9, name)) + 1:][:2]] for name in ("$EXTMIN", "$EXTMAX"))
        shown = [(pts, got) for _, on, pts, got in entities(self.text()) if on != "IDS"]
        x, y = zip(*(p[:2] for pts, got in shown for p in pts or [(float(got[10]), float(got[20]))]), strict=True)
        self.near([low, high], [(min(x), min(y)), (max(x), 470)])  # the top is the outer face of the bay

    def test_two_runs_are_identical(self):
        self.assertEqual(self.text(), self.text())

    def test_numbers_have_no_exponent_and_no_negative_zero(self):
        self.assertEqual([dxf._n(x) for x in (0, -0.0, -1e-9, 4000, 1.23456, -70.5, 1e8)],
                         ["0.0", "0.0", "0.0", "4000.0", "1.2346", "-70.5", "100000000.0"])

    def test_the_unit_and_the_title_are_written_on_the_drawing(self):
        self.assertIn("Example cottage - Ground floor", self.texts())
        self.assertTrue(any("1 unit = 1 mm" in t and plan.NOTE in t for t in self.texts()))


class Shapes(Drawing):
    def test_rooms_are_closed_outlines_in_mm_with_y_up_and_their_name_and_area(self):
        found = [(pts, got) for name, on, pts, got in entities(self.text()) if on == "ROOMS"]
        self.assertIn([(0, 0, 0), (4000, 0, 0), (4000, -3000, 0), (0, -3000, 0)], [pts for pts, _ in found])
        self.assertEqual({got[70] for _, got in found}, {"1"})
        texts = self.texts()
        self.assertEqual(texts[texts.index("Kitchen") + 1], "12.00 m2")

    def test_a_hole_is_an_outline_of_its_own_and_leaves_the_area(self):
        self.edit("structure.yml", "    area: 12 m2\n", "    holes: [[[1 m, 1 m], [2 m, 1 m], [2 m, 1.5 m], [1 m, 1.5 m]]]\n")
        self.assertEqual(self.problems(), [])
        self.assertIn([(1000, -1000, 0), (2000, -1000, 0), (2000, -1500, 0), (1000, -1500, 0)], self.lines("ROOMS"))
        self.assertIn("11.50 m2", self.texts())

    def test_a_wall_is_its_two_faces_cut_at_the_opening(self):
        walls = self.lines("WALLS")
        self.assertEqual(len(walls), 13 + 9)  # one outline per wall and one more per opening
        ends = [{(x, y) for x, y, _ in w} for w in walls]
        self.assertIn({(-70, 70), (-70, -70), (1000, 70), (1000, -70)}, ends)  # square ends run on by half the thickness, as in the plan
        self.assertIn({(2200, 70), (2200, -70), (4070, 70), (4070, -70)}, ends)

    def test_each_form_has_its_own_layer_and_lines_in_the_gap(self):
        self.assertIn([(1000, -70, 0), (2200, -70, 0)], self.lines("WINDOWS"))
        self.assertIn([(1000, 70, 0), (2200, 70, 0)], self.lines("WINDOWS"))
        self.assertIn([(1000, 0, 0), (2200, 0, 0)], self.lines("WINDOWS"))
        self.assertIn([(7400, -5000, 0), (6500, -5000, 0)], self.lines("DOORS"))  # wall-s-01 runs from x 8.5 m leftwards
        self.assertEqual(sorted(self.lines("PASSAGES")), [[(3950, -1200, 0), (3950, -2200, 0)], [(4050, -1200, 0), (4050, -2200, 0)]])

    def test_outlines_are_closed_and_the_lines_in_a_gap_are_open(self):
        closed = {(on, got[70]) for name, on, _, got in entities(self.text()) if name == "POLYLINE"}
        self.assertEqual(closed, {*((k, "1") for k in ("ROOMS", "WALLS", "FURNITURE")), *((k, "0") for k in ("DOORS", "WINDOWS", "PASSAGES"))})

    def test_a_label_is_centred_on_its_point_and_the_notes_start_at_theirs(self):
        found = [got for name, _, _, got in entities(self.text()) if name == "TEXT"]
        notes = [got for got in found if "Example cottage" in got[1] or "1 unit" in got[1]]
        self.assertEqual([(got.get(72), got.get(73)) for got in notes], [(None, None)] * 2)
        for got in (got for got in found if got not in notes):
            self.assertEqual((got[72], got[73], got[11], got[21]), ("1", "2", got[10], got[20]))

    def test_furniture_is_its_turned_footprint_and_an_unmeasured_piece_is_a_point(self):
        shelves = [(-2920, -2500), (-2920, -1300), (-2520, -1300), (-2520, -2500)]  # 1.2 m x 0.4 m turned by 270 degrees
        self.assertTrue(any({(round(x), round(y)) for x, y, _ in p} == set(shelves) for p in self.lines("FURNITURE")))
        self.assertIn("Storage shelves", self.texts())
        before = len(self.lines("FURNITURE"))
        self.edit("structure.yml", "    rotation: 180 deg\n    width: 0.6 m\n    depth: 0.6 m\n", "")
        found = entities(self.text())
        self.assertEqual(len(self.lines("FURNITURE")), before - 1)
        self.assertEqual([(got[10], got[20]) for name, on, _, got in found if name == "POINT"], [("-1500.0", "-1200.0")])

    def test_the_name_of_a_long_piece_turns_and_stays_on_it_as_in_the_plan(self):
        shelves = next(got for _, on, _, got in entities(self.text()) if on == "TEXT" and got.get(1) == "Storage shelves")
        left, bottom, right, top = box(shelves)
        self.assertTrue(-2920 < left and right < -2520 and -2500 <= bottom and top <= -1300, box(shelves))
        size = float(re.search(r'font-size="(\S+)"[^>]*>Storage shelves<', plan.render(self.house, "x", KINDS))[1])
        self.assertEqual((float(shelves[50]), round(float(shelves[40]) / dxf.CAPITALS, 1)), (90, size))

    def test_every_drawn_element_has_its_id_on_the_ids_layer(self):
        ids = self.texts("IDS")
        self.assertEqual(len(ids), len(set(ids)))
        self.assertLessEqual({"rm-kitchen", "wall-n-01", "wall-i-03", "op-n-window", "op-i-passage", "fur-desk"}, set(ids))

    def test_an_id_along_a_wall_reads_upright(self):
        angles = {float(got[50]) for name, on, _, got in entities(self.text()) if name == "TEXT" and on == "IDS"}
        self.assertEqual((min(angles) > -90, max(angles)), (True, 90))

    def test_sealed_kinds_are_never_drawn(self):
        kinds = {**KINDS, "openings": {**KINDS["openings"], "sealed": True}}
        self.assertNotIn("op-n-window", dxf.render(self.house, "x", kinds))


class Curves(Drawing):
    """A 4 m chord bowing 0.8 m: radius (2^2 + 0.8^2) / 1.6 = 2.9 m."""

    def arcs(self, line):
        return [circle(p, q) for p, q in zip(line, line[1:] + line[:1], strict=True) if p[2]]

    def test_the_faces_and_the_window_lines_are_arcs_about_one_centre(self):
        for bulge, side in (("0.8 m", 1), ("-0.8 m", -1)):
            with self.subTest(bulge):
                self.setUp()
                walls, windows = self.north("[[0 m, 0 m], [4 m, 0 m]]", f"[{bulge}]")
                centre = (2000, -side * 2100)  # a positive bulge bows up the page, so the centre is below the chord
                self.assertEqual(len(walls), 2)
                for line in walls:
                    self.near(sorted(self.arcs(line), key=lambda c: c[2]), [(*centre, 2830), (*centre, 2970)], places=1)
                self.near(sorted((circle(*w) for w in windows), key=lambda c: c[2]), [(*centre, r) for r in (2830, 2900, 2970)], places=1)
                self.assertGreater(side * windows[0][0][1], 0)

    def test_the_opening_is_cut_along_the_arc(self):
        walls, windows = self.north("[[0 m, 0 m], [4 m, 0 m]]", "[0.8 m]")
        start = math.pi / 2 + math.asin(2 / 2.9)  # the way the centre sees the first point of the path
        jambs = [start - 1 / 2.9, start - 2.2 / 2.9]
        middle = next(w for w in windows if abs(circle(*w)[2] - 2900) < 1)
        self.near([p[:2] for p in middle], [(2000 + 2900 * math.cos(a), -2100 + 2900 * math.sin(a)) for a in jambs])
        for line, a in zip(walls, jambs, strict=True):
            for r in (2830, 2970):
                x, y = 2000 + r * math.cos(a), -2100 + r * math.sin(a)
                self.assertTrue(any(math.dist((x, y), p[:2]) < 0.001 for p in line))

    def test_an_inside_corner_beside_an_arc_is_where_the_faces_cross(self):
        # straight up the page, then an arc over to the right
        (first, *_), _ = self.north("[[0 m, 0 m], [0 m, -1 m], [4 m, -1 m]]", "[0 m, 0.8 m]", "offset: 1.5 m\n    width: 1.2 m")
        crossing = (70, -1100 + math.sqrt(2830**2 - 1930**2))  # x = 70 on the inner circle about (2000, -1100)
        self.assertTrue(any(math.dist(crossing, p[:2]) < 0.001 for p in first), first)
        self.assertIn((-70, -70, 0), first)
        self.assertFalse(any(math.dist((0, 1000), p[:2]) < 60 for p in first), first)  # nothing left of the ends inside the corner

    def test_the_inner_face_of_an_arc_tighter_than_half_the_wall_is_not_drawn_inside_out(self):
        (_, second), _ = self.north("[[0 m, 0 m], [4 m, 0 m], [4 m, 0.1 m], [0 m, 0.1 m]]", "[0 m, 50 mm, 0 m]")
        (centre,) = self.arcs(second)  # the outer face only: a half circle about the middle of the short segment
        self.near([centre], [(4000, -50, 120)])


class Swings(Drawing):
    """The office door as in test_doors: 0.8 m wide in a wall 140 mm thick, its jambs at y 2.7 m (the start) and 1.9 m."""

    HUNG = "    hinge: start\n    swing: left\n  - id: op-office-window"

    def swings(self, hung):
        self.edit("structure.yml", self.HUNG, hung + "  - id: op-office-window")
        found = [line for line in self.lines("DOORS") if len(line) == 3 and line[0][0] in (-70, 70)]
        self.edit("structure.yml", hung + "  - id: op-office-window", self.HUNG)
        return found

    def test_the_open_leaf_and_a_true_quarter_circle_about_the_hinge(self):
        for hinge, swing, y, shut in (("start", "left", -2700, -1900), ("end", "left", -1900, -2700),
                                      ("start", "right", -2700, -1900), ("end", "right", -1900, -2700)):
            with self.subTest(hinge=hinge, swing=swing):
                side = -1 if swing == "left" else 1
                (line,) = self.swings(f"    hinge: {hinge}\n    swing: {swing}\n")
                self.near([p[:2] for p in line], [(side * 70, y), (side * 870, y), (side * 70, shut)])
                self.assertEqual((line[0][2], line[2][2]), (0, 0))
                self.assertAlmostEqual(abs(line[1][2]), math.tan(math.pi / 8), places=9)
                self.near([circle(*line[1:])], [(side * 70, y, 800)])

    def test_a_door_that_does_not_say_how_it_hangs_is_its_line_in_the_gap_alone(self):
        self.assertEqual((len(self.lines("DOORS")), self.swings("")), (6, []))


class Stairs(StairCase):
    """A house of two levels and one stair, whose upper level has a room of its own."""

    CASES = (("[[5 m, 2 m], [8 m, 2 m]]", 16, None, "0.8 m"), ("[[8 m, 2 m], [5 m, 2 m]]", 16, None, "1.2 m"),
             ("[[2.5 m, 0 m], [2.5 m, -3.5 m]]", 16, None, "0.6 m"), ("[[2.5 m, -3.5 m], [2.5 m, 0 m]]", 16, None, "0.3 m"),
             ("[[1 m, 1 m], [1.5 m, 1 m]]", 3, None, "0.8 m"), (ELL, 17, "[8, 9]", "0.8 m"), (DOGLEG, 16, "[8, 0, 8]", "0.8 m"),
             ("[[8 m, 1 m], [7 m, 3.2 m], [5.4 m, 4.2 m]]", 15, "[8, 7]", "0.5 m"))

    def setUp(self):
        super().setUp()
        self.edit("structure.yml", "rooms:\n", "rooms:\n  - id: rm-up\n    level: lv-2\n    name: Upstairs\n"
                                               "    outline: [[0 m, 0 m], [8.5 m, 0 m], [8.5 m, 5 m], [0 m, 5 m]]\n")

    def each(self):
        for path, risers, flights, width in self.CASES:
            self.stair(path, risers, f"    flights: {flights}\n" if flights else "", width)
            self.assertEqual(self.problems(), [])
            for level in ("lv-1", "lv-2"):
                yield level, entities(dxf.render(self.house, "x", KINDS, level=level)), {"path": path, "width": width, "level": level}

    def test_on_both_levels_its_lines_are_those_of_the_plan(self):
        for level, found, case in self.each():
            with self.subTest(**case):
                drawn = [(got[70], [(x, -y) for x, y, _ in pts]) for _, on, pts, got in found if on == "STAIRS"]
                svg = ET.fromstring(plan.render(self.house, "x", KINDS, level=level))
                wanted = []
                for e in next(e for e in svg.iter() if e.get("id") == "st-main"):
                    if e.get("points"):
                        line = [tuple(map(float, p.split(","))) for p in e.get("points").split()]
                        wanted.append(("1" if e.tag.endswith("polygon") else "0", line))
                    elif e.get("x1"):
                        wanted.append(("0", [(float(e.get("x1")), float(e.get("y1"))), (float(e.get("x2")), float(e.get("y2")))]))
                self.assertEqual([(closed, len(pts)) for closed, pts in drawn], [(closed, len(pts)) for closed, pts in wanted])
                for (_, ours), (_, theirs) in zip(drawn, wanted, strict=True):
                    self.assertLess(max(map(math.dist, ours, theirs)), 0.1)  # the SVG has one decimal

    def test_the_word_and_the_id_stand_upright_on_either_side_of_the_arrow_inside_the_outline(self):
        for level, found, case in self.each():
            with self.subTest(**case):
                lines = [[(x, y) for x, y, _ in pts] for _, on, pts, _ in found if on == "STAIRS"]
                outline, (a, b) = lines[0], lines[-2][:2]
                sides = []
                for text, layer in (("up" if level == "lv-1" else "down", "TEXT"), ("st-main", "IDS")):
                    got = next(got for kind, on, _, got in found if kind == "TEXT" and on == layer and got[1] == text)
                    x, y, height, angle = (float(got[c]) for c in (10, 20, 40, 50))
                    self.assertTrue(-90 < angle <= 90, angle)
                    c, s, long = math.cos(math.radians(angle)), math.sin(math.radians(angle)), plan._text_width(text) * height / dxf.CAPITALS / 2
                    corners = [(x + p * c - q * s, y + p * s + q * c) for p in (-long, long) for q in (-height / 2, height / 2)]
                    self.assertEqual({geometry.locate(p, outline) for p in corners}, {"in"}, (text, corners))
                    sides.append({(b[0] - a[0]) * (q - a[1]) - (b[1] - a[1]) * (p - a[0]) > 0 for p, q in corners})
                self.assertEqual(sorted(map(len, sides)), [1, 1])  # the arrow runs through neither
                self.assertNotEqual(*sides)

    def test_the_arrow_points_the_way_one_walks(self):
        self.stair("[[5 m, 2 m], [8 m, 2 m]]")
        for level, way in (("lv-1", [(5000, -2000), (8000, -2000)]), ("lv-2", [(8000, -2000), (5000, -2000)])):
            lines = [[p[:2] for p in pts] for _, on, pts, _ in entities(dxf.render(self.house, "x", KINDS, level=level)) if on == "STAIRS"]
            self.assertEqual((lines[-2], lines[-1][1], len(lines)), (way, way[1], 1 + 14 + 2))  # outline, 16 risers less the ends, arrow


class Bends(Drawing):
    BENT = "[[0 m, 0 m], [0 m, -2 m], [4 m, -2 m]]"

    def test_a_bend_is_mitred_outside_and_trimmed_inside(self):
        (first, second), _ = self.north(self.BENT, window="offset: 3 m\n    width: 1.2 m")
        self.assertEqual(sorted(p[:2] for p in first), sorted([(-70, -70), (-70, 2070), (1000, 2070), (1000, 1930), (70, 1930), (70, -70)]))
        self.assertEqual(sorted(p[:2] for p in second), [(2200, 1930), (2200, 2070), (4070, 1930), (4070, 2070)])

    def test_a_sharp_bend_is_bevelled_as_in_the_plan(self):
        (_, line), _ = self.north("[[0 m, 0 m], [4 m, 0 m], [0 m, -0.5 m]]", window="offset: 0 m\n    width: 1.2 m")
        self.assertLess(max(x for x, _, _ in line), 4020)  # the mitre would reach 4.5 m

    def test_an_opening_at_a_bend_leaves_no_notch_in_the_outside_corner(self):
        for offset in ("2 m", "1.9995 m"):  # the checks allow 1 mm of slack past a bend
            with self.subTest(offset):
                self.setUp()
                (first, _), windows = self.north(self.BENT, window=f"offset: {offset}\n    width: 1.2 m")
                self.assertIn((-70, 2070, 0), first)
                self.assertEqual(sorted(windows)[1], [(0, 2000, 0), (1200 if offset == "2 m" else 1199.5, 2000, 0)])

    def test_a_slight_bend_keeps_the_thickness(self):
        (_, second), _ = self.north("[[0 m, 0 m], [5 m, 0 m], [10 m, 0.008 m]]")
        self.near(sorted((x, y) for x, y, _ in second if 4000 < x < 6000), [(4999.944, -70), (5000.056, 70)])

    def test_an_opening_that_starts_at_an_inside_corner_leaves_the_corner_clean(self):
        (first, _), _ = self.north(self.BENT, window="offset: 2.07 m\n    width: 0.9 m")
        self.assertEqual({p[:2] for p in first}, {(-70, -70), (-70, 2070), (70, 2070), (70, 1930), (70, -70)})

    def test_an_opening_nearer_to_a_bend_than_the_other_face_cuts_that_face_square(self):
        (first, _), _ = self.north(self.BENT, window="offset: 2.02 m\n    width: 0.9 m")
        self.assertEqual({p[:2] for p in first}, {(-70, -70), (-70, 2070), (20, 2070), (20, 1930), (70, 1930), (70, -70)})

    def test_the_post_between_two_openings_at_a_bend_keeps_the_outside_corner_and_stays_out_of_the_gap(self):
        self.edit("structure.yml", "zones:\n", "  - id: op-n-second\n    wall: wall-n-01\n    form: door\n    offset: 2 m\n    width: 0.8 m\n    head: 2 m\nzones:\n")
        for offset in ("2 m", "2.02 m"):
            with self.subTest(offset):
                self.edit("structure.yml", "offset: 2 m\n", f"offset: {offset}\n")
                (_, post, _), _ = self.north(self.BENT, window="offset: 1 m\n    width: 1 m")
                self.assertIn((-70, 2070, 0), post)
                self.assertFalse(any(x > 60 and y < 1990 for x, y, _ in post), post)
                self.edit("structure.yml", self.BENT, "[[0 m, 0 m], [4 m, 0 m]]")
                self.edit("structure.yml", "offset: 1 m\n    width: 1 m", WINDOW)

    def test_a_jog_shorter_than_half_the_thickness_is_one_plain_outline(self):
        (_, second), _ = self.north("[[0 m, 0 m], [3 m, 0 m], [3 m, 0.05 m], [5 m, 0.05 m]]")
        self.assertEqual([p[:2] for p in second], [(2200, -70), (2930, -70), (2930, -120), (5070, -120), (5070, 20), (3070, 20), (3070, 70), (2200, 70)])

    def test_a_vertex_on_a_straight_run_adds_no_point(self):
        (first, second), windows = self.north("[[0 m, 0 m], [1.5 m, 0 m], [4 m, 0 m]]")
        self.assertEqual([len(first), len(second), *map(len, windows)], [4, 4, 2, 2, 2])

    def test_a_vertex_just_past_a_bend_leaves_the_bend_as_it_is(self):
        plain, _ = self.north(self.BENT, window="offset: 3 m\n    width: 1.2 m")
        self.edit("structure.yml", "[4 m, -2 m]]", "[0.05 m, -2 m], [4 m, -2 m]]")
        self.edit("structure.yml", "offset: 3 m\n    width: 1.2 m", WINDOW)
        self.edit("structure.yml", self.BENT.replace("[4 m", "[0.05 m, -2 m], [4 m"), "[[0 m, 0 m], [4 m, 0 m]]")
        self.assertEqual(self.north(self.BENT.replace("[4 m", "[0.05 m, -2 m], [4 m"), window="offset: 3 m\n    width: 1.2 m")[0], plain)

    def test_points_apart_only_in_exact_numbers_are_one_point(self):
        (first, _), _ = self.north("[[0 m, 0 m], [4 m, 0 m], [4.00000000000000001 m, 0 m], [4 m, 1 m]]")
        self.assertEqual({p[:2] for p in first}, {(-70, -70), (-70, 70), (1000, 70), (1000, -70)})

    def test_openings_that_touch_leave_no_wall_between_them(self):
        self.edit("structure.yml", "zones:\n", "  - id: op-n-second\n    wall: wall-n-01\n    form: door\n    offset: 2.2 m\n    width: 0.8 m\n    head: 2 m\nzones:\n")
        self.assertEqual(len(self.north("[[0 m, 0 m], [4 m, 0 m]]")[0]), 2)


class Whole(unittest.TestCase):
    """An outline may cross itself, but every block of the 3D model's wall is inside it."""

    def lost(self, path, thickness, bulges=None):
        """Points of the wall's blocks, 3 mm or less within their edges, that its outline does not go round."""
        wall = {"path": [[f"{x} m", f"{y} m"] for x, y in path], "thickness": f"{thickness} m", "height": "2.4 m"}
        wall |= {"bulges": [f"{b} m" for b in bulges]} if bulges else {}
        line, blocks, found = dxf._outline(*dxf._pieces(wall)), ifc._Blocks(), []
        flat = [(x / 1000, y / 1000) for a, b in zip(line, line[1:] + line[:1], strict=True)
                for x, y in (a[:2], *(ifc._on_arc(a, b, a[2], k / 200) for k in range(1, 200) if a[2]))]
        gltf._wall(blocks, wall, [])
        for ring, _, _ in blocks:
            mx, my = (sum(p[i] for p in ring) / len(ring) for i in (0, 1))
            part = [max(1 - 0.003 / math.dist((mx, my), p[:2]), 0) for p in ring]
            corners = [(mx + (x - mx) * k, my + (y - my) * k) for (x, y, _), k in zip(ring, part, strict=True)]
            found += [(a + (c - a) * k / 8, b + (d - b) * k / 8) for (a, b), (c, d) in zip(corners, corners[1:] + corners[:1], strict=True)
                      for k in range(8)]
        return [p for p in found if not self.turns(p, flat)]

    def turns(self, p, line):
        ways = [math.atan2(y - p[1], x - p[0]) for x, y in line]
        return round(sum(math.remainder(b - a, 2 * math.pi) for a, b in zip(ways, ways[1:] + ways[:1], strict=True)) / (2 * math.pi))

    def test_a_thick_wall_with_very_short_stretches_loses_nothing(self):
        for case in (([(0, 0), (1.077, -1.077), (0.846, -1.119), (1.217, -1.119), (-0.049, -2.385)], 0.5),
                     ([(0, 0), (0.027, 1.636), (0.027, 1.604), (1.578, 1.604)], 0.5),
                     ([(3.7, -4.835), (1.66, -2.633), (1.63, -2.633), (1.63, -2.433), (1.601, -2.439)], 0.3),
                     ([(0, 0), (-0.193, 0), (-0.27, 0.033), (-0.111, -0.126)], 0.5),  # a slight bend, whose corner is wider than deep
                     ([(0, 0), (-1.428, 0.53), (-1.353, 0.482), (-1.353, -0.692)], 0.3),
                     ([(0, 0), (0.023, -0.022), (0.02, -0.019), (0.02, 0.098), (0.002, 0.098)], 0.3),
                     ([(0, 0), (0, 0.1), (0, 0.2)], 0.3, [-0.03, -0.05])):  # two arcs tighter than half the wall
            with self.subTest(case), patch.object(geometry, "ARC_STEPS", 300):  # else the model's flat pieces stick out of its arcs
                self.assertEqual(self.lost(*case), [])

    def test_no_random_wall_loses_anything(self):
        rng, count = random.Random(1), 0
        while count < 400:
            path = [(0.0, 0.0)]
            for _ in range(rng.randint(2, 6)):
                way, step = math.radians(rng.choice((0, 45, 90, 180, 270, rng.uniform(0, 360)))), rng.choice((rng.uniform(0.02, 0.4), 2))
                path.append((round(path[-1][0] + step * math.cos(way), 3), round(path[-1][1] + step * math.sin(way), 3)))
            if geometry.polyline_problem([tuple(Fraction(str(v)) for v in p) for p in path]):
                continue
            count += 1
            thickness = rng.choice((0.1, 0.3, 0.5))
            self.assertEqual(self.lost(path, thickness), [], (path, thickness))


class Status(Drawing):
    """What is new and what is to be demolished, each on a layer of its own over the house that stays."""

    def mark(self, eid, status):
        self.edit("structure.yml", f"  - id: {eid}\n", f"  - id: {eid}\n    status: {status}\n")

    def add(self, kind, text):
        self.edit("structure.yml", f"\n{kind}:\n", f"\n{kind}:\n  - {{{text}}}\n")

    def on(self, layer, **kw):
        """(the lines, the texts) on a layer."""
        self.assertEqual(self.problems(), [])
        found = [e for e in entities(self.text(**kw)) if e[1] == layer]
        return [pts for name, _, pts, _ in found if name == "POLYLINE"], [got[1] for name, _, _, got in found if name == "TEXT"]

    def corners(self, lines):
        return [{(x, y) for x, y, _ in line} for line in lines]

    def test_what_is_there_and_stays_is_drawn_as_when_nothing_is_said(self):
        before = self.text()
        for eid in ("wall-n-02", "op-front-door", "rm-kitchen", "fur-desk"):
            self.mark(eid, "existing")
        self.assertEqual(self.text(), before)

    def test_only_the_ids_are_off_and_frozen(self):
        layers = [dict(f) for n, f in records(groups(self.text())) if n == "LAYER"]
        self.assertEqual([f[2] for f in layers if f[70] == "1" or f[62].startswith("-")], ["IDS"])
        self.assertEqual([f[2] for f in layers if f[70] == "1"], ["IDS"])

    def test_a_layer_is_declared_and_explained_only_when_something_is_on_it(self):
        for eid, status, wanted, words in (("op-front-door", "new", [("NEW", "94", "CONTINUOUS")], "Layer NEW: new."),
                                           ("fur-lamp", "demolish", [("NEW", "94", "CONTINUOUS"), ("DEMOLISH", "1", "DASHED")],
                                            "Layer NEW: new. Layer DEMOLISH: to be demolished.")):
            self.mark(eid, status)
            found = records(groups(self.text()))
            layers = [dict(f) for n, f in found if n == "LAYER"]
            self.assertEqual([(f[2], f[62], f[6]) for f in layers[len(dxf.LAYERS):]], wanted)
            self.assertEqual(next(int(dict(f)[70]) for n, f in found if n == "TABLE" and dict(f)[2] == "LAYER"), len(layers))
            self.assertIn(words, self.texts())
            low = min(float(got[20]) for name, on, _, got in entities(self.text()) if name == "TEXT" and on == "TEXT")
            header = found[0][1]
            self.assertEqual(float(header[header.index((9, "$EXTMIN")) + 2][1]), low)

    def test_the_wall_is_whole_where_a_window_to_be_demolished_was(self):
        self.mark("op-n-window", "demolish")
        self.assertIn({(-70, 70), (-70, -70), (4070, 70), (4070, -70)}, self.corners(self.on("WALLS")[0]))
        lines, _ = self.on("DEMOLISH")
        self.assertEqual(self.corners(lines), [{(1000, 70), (1000, -70), (2200, -70), (2200, 70)}, {(1000, 0), (2200, 0)}])
        self.assertIn("op-n-window", self.on("IDS")[1])

    def test_a_new_window_cuts_the_wall_that_the_old_one_no_longer_does(self):
        self.mark("op-n-window", "demolish")
        self.add("openings", "id: op-n-wide, wall: wall-n-01, form: window, status: new, offset: 0.8 m, width: 1.9 m, sill: 1 m, head: 2 m")
        walls = self.corners(self.on("WALLS")[0])
        for wanted in ({(-70, 70), (-70, -70), (800, 70), (800, -70)}, {(2700, 70), (2700, -70), (4070, 70), (4070, -70)}):
            self.assertIn(wanted, walls)
        self.assertEqual(self.corners(self.on("NEW")[0]), [{(800, y), (2700, y)} for y in (70, 0, -70)])
        self.assertEqual(len(self.on("DEMOLISH")[0]), 2)

    def test_a_door_to_be_demolished_keeps_its_swing(self):
        doors = self.lines("DOORS")
        self.mark("op-office-door", "demolish")
        lines, _ = self.on("DEMOLISH")
        self.assertEqual([len(line) for line in lines], [4, 2, 3])
        self.assertEqual([line for line in doors if line not in self.on("DOORS")[0]], lines[1:])

    def test_a_wall_goes_with_its_unmarked_openings_and_one_switch_leaves_nothing_of_it(self):
        self.mark("wall-i-01", "demolish")
        self.assertEqual(self.corners(self.on("DEMOLISH")[0]), [
            {(3950, 50), (4050, 50), (4050, -1200), (3950, -1200)}, {(3950, -2200), (4050, -2200), (4050, -3050), (3950, -3050)},
            {(4050, -1200), (4050, -2200)}, {(3950, -1200), (3950, -2200)}])
        self.assertEqual((self.on("PASSAGES")[0], len(self.on("WALLS")[0])), ([], 13 + 9 - 2))

    def test_openings_to_be_demolished_may_overlap_in_a_wall_that_goes_too(self):
        self.mark("wall-n-01", "demolish")
        self.edit("structure.yml", "    status: demolish\n    level: lv-1\n    status: existing\n", "    status: demolish\n    level: lv-1\n")
        self.mark("op-n-window", "demolish")
        self.add("openings", "id: op-n-old, wall: wall-n-01, form: window, status: demolish, offset: 1.2 m, width: 0.5 m, sill: 1 m, head: 2 m")
        walls = [line for line in self.corners(self.on("DEMOLISH")[0]) if len(line) == 4]
        self.assertEqual(walls, [{(-70, 70), (-70, -70), (1000, 70), (1000, -70)}, {(2200, 70), (2200, -70), (4070, 70), (4070, -70)}])

    def test_a_new_wall_with_a_passage_whose_lines_stay_dashed(self):
        self.add("walls", "id: wall-more, level: lv-1, status: new, thickness: 100 mm, height: 2.4 m, path: [[6 m, 3 m], [8.5 m, 3 m]]")
        self.add("openings", "id: op-more, wall: wall-more, form: passage, offset: 1 m, width: 0.9 m, head: 2 m")
        found = [(len(pts), got.get(6)) for name, on, pts, got in entities(self.text()) if on == "NEW"]
        self.assertEqual(found, [(4, None), (4, None), (2, "DASHED"), (2, "DASHED")])

    def test_stairs(self):
        self.edit("structure.yml", "rooms:\n  - id", "  - {id: lv-2, building: bld-main, elevation: 2.8 m}\nrooms:\n  - id")
        self.edit("structure.yml", "furnishings:\n", "stairs:\nfurnishings:\n")
        for name, status in (("old", "demolish"), ("new", "new")):
            self.add("stairs", f"id: st-{name}, level: lv-1, to: lv-2, status: {status}, path: [[5 m, 2 m], [8 m, 2 m]], width: 0.8 m, risers: 16")
        for level, word in (("lv-1", "up"), ("lv-2", "down")):
            (old, texts), (new, words) = self.on("DEMOLISH", level=level), self.on("NEW", level=level)
            self.assertEqual((texts, words, len(old), len(new)), ([], [word], 1 + 14, 1 + 14 + 2))  # no arrow: the new one's lies there
            self.assertEqual(self.on("STAIRS", level=level), ([], []))
            self.assertLessEqual({"st-new", "st-old"}, set(self.on("IDS", level=level)[1]))

    def test_the_name_of_a_piece_that_goes_is_left_out_where_another_lies(self):
        self.edit("structure.yml", "    on: fur-desk\n", "")  # the lamp stays
        self.mark("fur-desk", "demolish")
        self.assertEqual(self.on("DEMOLISH")[1], ["Desk"])
        self.add("furnishings", "id: fur-bench, room: rm-office, form: table, status: new, at: [-1.5 m, 0.5 m], width: 1.4 m, depth: 0.7 m")
        (old, texts), (new, words) = self.on("DEMOLISH"), self.on("NEW")
        self.assertEqual((len(old), texts, len(new), words), (1, [], 1, ["table"]))

    def test_the_name_of_a_narrow_piece_that_goes_is_left_out_where_another_lies(self):
        self.add("furnishings", "id: fur-old, name: Old wardrobe, room: rm-living, form: other, status: demolish, at: [6 m, 2 m], "
                                "width: 0.4 m, depth: 2 m")
        self.assertEqual(self.on("DEMOLISH")[1], ["Old wardrobe"])  # it reads up the piece
        self.add("furnishings", "id: fur-bench, room: rm-living, form: table, status: new, at: [6 m, 2.5 m], width: 0.9 m, depth: 0.5 m")
        self.assertEqual(self.on("DEMOLISH")[1], [])

    def test_a_piece_of_unknown_size_is_a_point_on_its_layer(self):
        self.add("furnishings", "id: fur-old, room: rm-living, form: other, status: demolish, at: [6 m, 3 m]")
        self.assertEqual([(name, got.get(1)) for name, on, _, got in entities(self.text()) if on == "DEMOLISH"], [("POINT", None), ("TEXT", "other")])

    def test_the_name_of_a_new_room_keeps_off_the_one_it_takes_the_place_of(self):
        self.mark("rm-kitchen", "demolish")
        self.add("rooms", "id: rm-great, level: lv-1, name: Great room, status: new, outline: [[0 m, 0 m], [4 m, 0 m], [4 m, 3 m], [0 m, 3 m]]")
        self.assertEqual((self.on("DEMOLISH")[1], self.on("NEW")[1]), (["Kitchen", "12.00 m2"], ["Great room", "12.00 m2"]))
        old, new = ([box(got) for name, on, _, got in entities(self.text()) if name == "TEXT" and on == layer] for layer in ("DEMOLISH", "NEW"))
        for a in old:
            for b in new:
                self.assertTrue(apart(a, b), (a, b))

    def test_a_name_that_looks_like_a_layer_stays_a_name(self):
        self.mark("fur-desk", "new")
        for name in ("IDS", "PASSAGES", '"  8\\nPASSAGES"'):
            self.edit("structure.yml", "    name: Desk\n", f"    name: {name}\n")
            self.assertEqual(self.on("NEW")[1], [" ".join(name.strip('"').replace("\\n", " ").split())])
            self.edit("structure.yml", f"    name: {name}\n", "    name: Desk\n")


class Names(Drawing):
    def test_text_is_one_line_of_ascii_and_codes_are_not_read_as_codes(self):
        for name, wanted in (("Łazienka", "\\U+0141azienka"), ("café", "caf\\U+00E9"), ("a\r\n  0\nLINE", "a 0 LINE"), ("\x00a\x1b\x7f\x85b", "a b"),
                             ("C:\\P", "C:\\U+005CP"), ("\\U+0041", "\\U+005CU+0041"), ("^J", "^ J"), ("50%", "50%"),
                             ("%%c", "%%%%%%c"), ("\U0001f600", "?"), ("a\u2028b", "a b"), ("\x01", ""),
                             ("%\x01%c", "%%%%%%c")):
            with self.subTest(name):
                self.assertEqual(dxf.text_value(name), wanted)

    def test_a_long_name_is_cut_at_255_characters_and_never_inside_an_escape(self):
        self.assertEqual(dxf.text_value("a" * 300), "a" * 255)
        self.assertEqual(dxf.text_value("ł" * 300), "\\U+0142" * 36)

    def test_a_name_cannot_add_groups(self):
        plain = [(n, on, len(p)) for n, on, p, _ in entities(self.text())]
        for name in ('"Sypialnia\\n  0\\nENDSEC\\n  0\\nEOF"', '"\\r\\n  8\\r\\nWALLS"', '"\\x85 0\\x85LINE\\u2029"'):
            with self.subTest(name):
                self.setUp()
                self.edit("structure.yml", "name: Bedroom", f"name: {name}")
                self.edit("structure.yml", "name: Desk", f"name: {name}")
                self.assertEqual(self.problems(), [])
                self.assertEqual([(n, on, len(p)) for n, on, p, _ in entities(self.text())], plain)

    def test_a_name_with_no_printable_character_leaves_no_empty_text(self):
        self.edit("structure.yml", "name: Bedroom", 'name: "\\x01"')
        self.assertEqual(self.problems(), [])
        self.assertNotIn("", self.texts())


class RoomNames(Drawing):
    def closet(self, name, width, depth, more=""):
        """The groups of the name, the area and the id of a room of that size (metres) whose top left corner is at (-2 m, 6 m)."""
        text = (self.house / "spec" / "structure.yml").read_text()
        ring = ", ".join(f"[{x} m, {y} m]" for x, y in ((-2, 6), (width - 2, 6), (width - 2, 6 + depth), (-2, 6 + depth)))
        self.edit("structure.yml", "rooms:\n  - id: rm-kitchen", f"rooms:\n  - {{id: rm-closet, level: lv-1, name: {name}, "
                                                                 f"outline: [{ring}]{more}}}\n  - id: rm-kitchen")
        self.assertEqual([p for p in self.problems() if "states" not in p], [])
        found = [got for kind, _, _, got in entities(self.text()) if kind == "TEXT"]
        (self.house / "spec" / "structure.yml").write_text(text)
        at = next(i for i, got in enumerate(found) if got[1] == "rm-closet")
        self.assertEqual(found[at - 2][1], name)
        if not more:
            self.assertEqual(found[at - 1][1], f"{width * depth:.2f} m2")
        return found[at - 2:at + 1]

    def test_the_name_area_and_id_keep_apart_and_in_the_room(self):
        for name, width, depth, angle in (
                ("Walk-in closet", 1, 2, 90), ("Walk-in closet", 0.6, 2.4, 90), ("Laundry", 0.4, 1.5, 90), ("WC", 0.4, 1.5, 90),
                ("WC", 0.6, 2.4, 0), ("WC", 1, 1, 0), ("Walk-in closet", 1, 1, 0), ("Laundry", 3, 0.5, 0), ("Pantry", 4, 3, 0)):
            with self.subTest(name=name, width=width, depth=depth):
                found = self.closet(name, width, depth)
                self.assertEqual({float(got[50]) for got in found}, {angle})
                named, area, eid = boxes = [box(got) for got in found]
                self.assertTrue(apart(named, area) and apart(named, eid) and apart(area, eid), boxes)
                for left, bottom, right, top in boxes:
                    self.assertTrue(-2000 < left and right < width * 1000 - 2000 and -6000 - depth * 1000 < bottom and top < -6000, boxes)

    def test_the_area_is_under_the_name_as_one_reads_it(self):
        named, area, eid = (tuple(float(got[c]) for c in (10, 20)) for got in self.closet("Walk-in closet", 1, 2))
        self.assertTrue(eid[0] < named[0] < area[0] and eid[1] == named[1] == area[1])  # the page turned: down is to the right
        named, area, eid = (tuple(float(got[c]) for c in (10, 20)) for got in self.closet("WC", 1, 1))
        self.assertTrue(eid[1] > named[1] > area[1] and eid[0] == named[0] == area[0])

    def test_all_three_step_off_a_piece_but_not_out_of_the_room(self):
        self.edit("structure.yml", "furnishings:\n", "furnishings:\n  - {id: fur-rail, room: rm-closet, form: wardrobe, "
                                                     "at: [-1.5 m, 6.3 m], width: 0.8 m, depth: 0.4 m}\n")
        for _, bottom, _, top in map(box, self.closet("Closet", 1.2, 1.2)):
            self.assertTrue(-7200 < bottom and top < -6500, (bottom, top))

    def test_all_three_stay_on_the_floor_beside_a_stair_well(self):
        well = ", ".join(f"[{x} m, {y} m]" for x, y in ((-1.4, 6.3), (0.8, 6.3), (0.8, 8.7), (-1.4, 8.7)))
        for left, _, right, _ in map(box, self.closet("Hall", 3, 3, f", holes: [[{well}]]")):
            self.assertTrue(-2000 < left and right < -1400, (left, right))

    def test_letters_are_as_tall_as_in_the_plan(self):
        font = plan.drawing(self.house, "x", KINDS).font
        tall = {got[1]: float(got[40]) for kind, _, _, got in entities(self.text()) if kind == "TEXT"}
        self.assertAlmostEqual(tall["Kitchen"], 0.72 * font, places=3)  # the SVG gives the font height, a DXF text that of a capital
        self.assertAlmostEqual(tall["chair"], 0.72 * 0.6 * font, places=3)


class Command(Drawing):
    def command(self, **kw):
        root = self.tmp / "root"
        shutil.rmtree(root, ignore_errors=True)
        shutil.copytree(self.house, root / "fixtures" / "example")
        shutil.copytree(ROOT / "schemas", root / "schemas")
        shutil.copy(ROOT / "policy.toml", root / "policy.toml")
        args = type("A", (), {"cmd": "dxf", "house": "example", "level": None, "state": None, **kw})()
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = cli.run_query(args, root=root)
        return code, out.getvalue(), err.getvalue()

    def test_the_command_prints_the_drawing_and_a_future_state(self):
        self.assertEqual(self.command()[:2], (0, self.text()))
        code, out, _ = self.command(state="kitchen-reno")
        self.assertEqual(code, 0)
        self.assertIn("future state kitchen-reno", out)
        self.assertIn([(1000, 0, 0), (2800, 0, 0)], [p for _, on, p, _ in entities(out) if on == "WINDOWS"])

    def test_it_refuses_a_spec_that_fails_its_checks_and_an_unknown_level_as_plan_does(self):
        self.assertEqual(self.command(level="lv-9"), self.command(level="lv-9", cmd="plan"))
        self.edit("structure.yml", WINDOW, "offset: 9 m\n    width: 1.2 m")
        code, out, err = self.command()
        self.assertEqual((code, out), (1, ""))
        self.assertIn("op-n-window", err)
        self.assertEqual((code, out, err), self.command(cmd="plan"))

    def test_the_arguments_are_those_of_plan(self):
        out = io.StringIO()
        with redirect_stdout(out):
            self.assertEqual(cli.main(["dxf", "--house", "example", "--level", "lv-1", "--state", "as-built"]), 0)
        self.assertEqual(out.getvalue(), self.text())


if __name__ == "__main__":
    unittest.main()
