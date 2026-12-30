"""The IFC4 building model: sound STEP text, stable GlobalIds, and walls, rooms and doors where the plan and the glTF model have them."""

import math
import os
import re
import unittest
import uuid
from collections import Counter
from unittest import mock

from support import KINDS, HouseCase
from test_gltf import Model

from tools.house import doors, geometry, gltf, ifc, query, spec, states, walls

UUID = "d17955e1-e678-4893-8514-a10b849594e3"  # of the example house
TOKEN = re.compile(r"\s*(?:#(\d+)|'((?:[^']|'')*)'|(\.\w+\.)|([A-Z]\w*)(?=\()|(-?\d+\.\d*(?:E-?\d+)?|-?\d+)|([(),$*]))")
NORTH = "    path: [[0 m, 0 m], [4 m, 0 m]]\n"
WINDOW = "offset: 1 m\n    width: 1.2 m\n    sill: 0.9 m"
UPPER = "  - id: lv-2\n    building: bld-main\n    name: Upper floor\n    elevation: 2.8 m\nrooms:\n"


class Ref(int):
    pass


def unescaped(text):
    def characters(match):
        size = 4 if match[1] == "2" else 8
        return "".join(chr(int(match[2][i:i + size], 16)) for i in range(0, len(match[2]), size))

    return re.sub(r"\\X([24])\\([0-9A-F]+)\\X0\\", characters, text.replace("''", "'")).replace("\\\\", "\\")


def values(text):
    """The values of a STEP parameter list: Ref, str, float, int, None for `$`, `*`, `.ENUM.`, lists and (TYPE, [values])."""
    stack, at, name = [[]], 0, None
    while at < len(text):
        m = TOKEN.match(text, at)
        assert m, text[at:at + 60]
        at = m.end()
        ref, string, enum, typed, number, mark = m.groups()
        if typed:
            name = typed
        elif mark == "(":
            stack.append([])
            stack[-1].append(name)
            name = None
        elif mark == ")":
            kind, *found = stack.pop()
            stack[-1].append((kind, found) if kind else found)
        elif mark != ",":
            stack[-1].append(Ref(ref) if ref else unescaped(string) if string is not None else enum if enum else
                             (float(number) if "." in number else int(number)) if number else None if mark == "$" else mark)
    assert len(stack) == 1
    return stack[0]


class Building:
    """The file as {number: (TYPE, [values])}, with the shapes worked out from the placements and outlines themselves."""

    def __init__(self, blob):
        self.text = blob.decode("ascii")
        head, data = self.text.split("DATA;\n")
        assert head.startswith("ISO-10303-21;\nHEADER;\n") and data.endswith("ENDSEC;\nEND-ISO-10303-21;\n")
        self.header = head
        self.all = {}
        for line in data.removesuffix("ENDSEC;\nEND-ISO-10303-21;\n").splitlines():
            number, kind, inside = re.fullmatch(r"#(\d+)=([A-Z0-9]+)\((.*)\);", line).groups()
            assert int(number) == len(self.all) + 1
            self.all[int(number)] = (kind, values(inside))

    def of(self, kind):
        return {n: v for n, (k, v) in self.all.items() if k == kind.upper()}

    def one(self, kind, tag, at=7):
        """(number, values) of the only `kind` that carries `tag`."""
        [found] = [(n, v) for n, v in self.of(kind).items() if v[at] == tag]
        return found

    def related(self, kind, one=5, many=4):
        """{the one: [the many]} over the relations of a kind, by number."""
        out = {}
        for v in self.of(kind).values():
            out.setdefault(int(v[one]), []).extend(v[many] if isinstance(v[many], list) else [v[many]])
        return out

    def axes(self, ref, p):
        """A point through an IfcAxis2Placement3D that only turns about z."""
        at, up, way = self.all[ref][1]
        (x, y, z), (ux, uy, _) = self.all[at][1][0], self.all[way][1][0] if way else (1.0, 0.0, 0.0)
        assert up is None or self.all[up][1][0] == [0.0, 0.0, 1.0]
        return x + p[0] * ux - p[1] * uy, y + p[0] * uy + p[1] * ux, z + p[2]

    def world(self, placement, p):
        while placement is not None:
            parent, axes = self.all[placement][1]
            placement, p = parent, self.axes(axes, p)
        return p

    def line(self, ref, steps=64):
        """The points of an IfcIndexedPolyCurve, an arc as short straight pieces."""
        points, segments, crosses = self.all[ref][1]
        points, out = self.all[points][1][0], []
        assert crosses == ".F." and all(a[1][0][-1] == b[1][0][0] for a, b in zip(segments, segments[1:], strict=False))
        for kind, [numbers] in segments:
            here = [tuple(points[n - 1]) for n in numbers]
            out += here if kind == "IFCLINEINDEX" else arc(*here, steps)
        return [p for p, q in zip(out, out[1:] + out[:1], strict=True) if p != q]

    def shape(self, product, name="Body"):
        return [i for r in (self.all[product[6]][1][2] if product[6] else []) if self.all[r][1][1] == name for i in self.all[r][1][3]]

    def solids(self, product):
        """[(rings in world coordinates, underside, top)] of a product; of a solid cut off along planes the top is a list of these."""
        out = []
        for item in self.shape(product):
            tops = []
            while self.all[item][0] == "IFCBOOLEANCLIPPINGRESULT":
                way, item, half = self.all[item][1]
                plane, agrees = self.all[half][1]
                at, up, along = (self.all[n][1][0] for n in self.all[self.all[plane][1][0]][1])
                assert (way, agrees) == (".DIFFERENCE.", ".F.") and abs(sum(a * b for a, b in zip(up, along, strict=True))) < 1e-8
                (x, y, z), (ox, oy, oz) = (self.world(product[5], p) for p in (at, (0.0, 0.0, 0.0)))
                ux, uy, uz = (a - b for a, b in zip(self.world(product[5], up), (ox, oy, oz), strict=True))
                tops.append((z + (x * ux + y * uy) / uz, -ux / uz, -uy / uz))
            profile, axes, way, depth = self.all[item][1]
            assert self.all[way][1][0] == [0.0, 0.0, 1.0] and depth > 0
            curves = [self.all[profile][1][2], *(self.all[profile][1] + [[]])[3]]
            rings = [[self.world(product[5], self.axes(axes, (*p, 0.0))) for p in self.line(c)] for c in curves]
            low, rings = rings[0][0][2], [[p[:2] for p in ring] for ring in rings]
            assert not tops or low + depth > filled(rings[0], low, tops)[1]  # it is pulled up past all of its top
            out.append((rings, low, tops or [low + depth]))
        return out

    def box(self, product):
        found = self.solids(product)
        xy = [p for rings, _, _ in found for p in rings[0]]
        return ([*(min(p[i] for p in xy) for i in (0, 1)), min(low for _, low, _ in found)],
                [*(max(p[i] for p in xy) for i in (0, 1)), max(filled(rings[0], low, tops)[1] for rings, low, tops in found)])

    def volume(self, product):
        return sum(filled(ring, low, tops)[0] * (-1 if n else 1) for rings, low, tops in self.solids(product) for n, ring in enumerate(rings))


def filled(ring, low, tops):
    """(the volume over a ring from `low` up to the lowest of some heights, the highest point of its top)."""
    volume, peak, ring = 0.0, low, geometry.positive(ring)
    for ear in geometry.triangles(ring):
        for part, _, top in geometry.filled([ring[n] for n in ear], [low], tops):
            over = [geometry.height(top, p) - low for p in part]
            peak = max(peak, *(low + up for up in over))
            for (a, b), (r, s) in zip(zip(part[1:], part[2:], strict=False), zip(over[1:], over[2:], strict=False), strict=True):
                volume += area((part[0], a, b)) * (over[0] + r + s) / 3
    return volume, peak


def area(ring):
    return abs(sum(x1 * y2 - x2 * y1 for (x1, y1), (x2, y2) in zip(ring, ring[1:] + ring[:1], strict=True))) / 2


def arc(a, b, c, steps):
    """Points of the circle through a, b and c, from a by way of b to c."""
    (ax, ay), (bx, by), (cx, cy) = a, b, c
    d = 2 * (ax * (by - cy) + bx * (cy - ay) + cx * (ay - by))
    ox, oy = (sum((x * x + y * y) * w for (x, y), w in zip((a, b, c), weights, strict=True)) / d
              for weights in ((by - cy, cy - ay, ay - by), (cx - bx, ax - cx, bx - ax)))
    first, middle, last = (math.atan2(y - oy, x - ox) for x, y in (a, b, c))
    sweep = (last - first) % (2 * math.pi)
    if (middle - first) % (2 * math.pi) > sweep:
        sweep -= 2 * math.pi
    r = math.dist(a, (ox, oy))
    return [(ox + r * math.cos(first + sweep * k / steps), oy + r * math.sin(first + sweep * k / steps)) for k in range(steps + 1)]


class Built(HouseCase):
    def blob(self, **kw):
        self.fine()
        return ifc.render(self.house, KINDS, **kw)

    def built(self):
        return Building(self.blob())

    def close(self, got, wanted, delta=2e-6):
        super().close(got, wanted, delta)  # text keeps more digits than the 3D model

    def north(self, path, window=WINDOW, more=""):
        """The wall wall-n-01, 140 mm thick and 2.4 m high, with another path, and the window in it."""
        self.edit("structure.yml", NORTH, f"    path: {path}\n{more}")
        self.edit("structure.yml", "    bounds: [rm-kitchen]\n", "")
        self.edit("structure.yml", WINDOW, window)
        b = self.built()
        return b, b.one("IfcWall", "wall-n-01")[1], b.one("IfcOpeningElement", "op-n-window")[1]


class File(Built):
    def test_every_reference_is_to_an_earlier_entity_and_every_entity_is_used_or_rooted(self):
        b, used = self.built(), set()

        def refs(v):
            return {v} if isinstance(v, Ref) else set().union(*map(refs, v)) if isinstance(v, (list, tuple)) else set()

        for number, (_, found) in b.all.items():
            here = refs(found)
            self.assertTrue(all(0 < r < number for r in here), number)
            used |= here
        self.assertEqual([v for n, v in b.all.items() if n not in used and not v[0].startswith("IFCREL")],
                         [("IFCGEOMETRICREPRESENTATIONSUBCONTEXT", ["FootPrint", "Model", *"****", 7, None, ".MODEL_VIEW.", None])])

    def test_the_header_names_the_schema_and_nobody(self):
        b = self.built()
        self.assertIn("FILE_SCHEMA(('IFC4'));", b.header)
        self.assertIn("FILE_NAME('example.ifc','1970-01-01T00:00:00',(''),(''),'tools.house ifc','tools.house ifc','');", b.header)

    def test_two_runs_are_identical(self):
        self.assertEqual(self.blob(), self.blob())

    def test_global_ids_are_the_uuid5_of_the_id_and_stay_when_something_else_changes(self):
        before = self.built()
        ids = [v[0] for _, v in before.all.values() if v and isinstance(v[0], str) and re.fullmatch(r"[0-3][0-9A-Za-z_$]{21}", v[0])]
        rooted = [k for k, v in before.all.values() if k.startswith("IFCREL")] + [
            k for k, v in before.all.values() if k in ("IFCWALL", "IFCDOOR", "IFCWINDOW", "IFCSPACE", "IFCOPENINGELEMENT", "IFCFURNITURE")]
        self.assertGreater(len(ids), len(rooted))
        self.assertEqual(max(Counter(ids).values()), 1)
        digits, number = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz_$", 0
        for c in before.one("IfcWall", "wall-n-01")[1][0]:
            number = number * 64 + digits.index(c)
        self.assertEqual(uuid.UUID(int=number), uuid.uuid5(uuid.UUID(UUID), "wall-n-01"))
        self.edit("structure.yml", NORTH, "    path: [[0 m, 0 m], [4.001 m, 0 m]]\n    name: North\n")
        self.edit("structure.yml", "furnishings:\n", "furnishings:\n  - {id: fur-a, room: rm-living, form: other, at: [6 m, 2 m]}\n")
        after = self.built()
        for kind, tag in (("IfcWall", "wall-n-01"), ("IfcDoor", "op-i-door"), ("IfcFurniture", "fur-lamp")):
            self.assertEqual(before.one(kind, tag)[1][0], after.one(kind, tag)[1][0])

    def test_text_is_escaped(self):
        for text, wanted in (("O'Neil", "'O''Neil'"), ("a\\b", "'a\\\\b'"), ("Pokój 2", "'Pok\\X2\\00F3\\X0\\j 2'"),
                             ("żó", "'\\X2\\017C00F3\\X0\\'"), ("a🏠é", "'a\\X4\\0001F3E0\\X0\\\\X2\\00E9\\X0\\'"), ("\ud800", "'?'"),
                             ("a\nb", "'a\\X2\\000A\\X0\\b'")):
            self.assertEqual(ifc.text_value(text), wanted)
        name = "Kuchnia 'mała' \\ 🏠);\\n#1=IFCWALL("
        self.edit("structure.yml", "    name: Kitchen\n", "    name: |\n      " + name + "\n")
        self.assertEqual(self.built().one("IfcSpace", name)[1][2], "rm-kitchen")

    def test_a_label_is_one_line_of_at_most_255_characters(self):
        self.edit("structure.yml", "    name: Kitchen\n", '    name: "a\\n b' + "x" * 300 + '"\n')
        self.assertEqual(self.built().one("IfcSpace", "rm-kitchen", 2)[1][7], "a b" + "x" * 252)

    def test_numbers_are_step_reals(self):
        self.assertEqual([ifc._value(x) for x in (0.0, -0.0, 1.0, -2.5, 1e-9, 1e-12, 1e16, 3)],
                         ["0.", "0.", "1.", "-2.5", "0.000000001", "0.", "10000000000000000.", "3"])
        self.edit("structure.yml", "    name: Living room\n    height: 8 ft\n", "    name: Living room\n    height: 1" + "0" * 400 + " m\n")
        with self.assertRaisesRegex(ifc.IfcError, "too large"):
            self.blob()

    def test_only_the_plain_spec_is_in_the_file(self):
        text = self.blob().decode()
        for path in (self.house / "inventory").rglob("*.yml"):
            doc = spec.load_yaml(path)
            for item in [*doc.get("containers", []), *doc.get("items", [])]:
                self.assertNotIn(item["id"], text)
                self.assertNotIn(str(item.get("name", item["id"])), text)
        for word in ("Invoice", "Example Furniture", "sha256", "/Users", "/home", UUID):
            self.assertNotIn(word, text)
        for kind, word in (("openings", "op-n-window"), ("furnishings", "fur-desk"), ("rooms", "rm-kitchen")):
            kinds = {**KINDS, kind: {**KINDS[kind], "sealed": True}}
            self.assertNotIn(word, ifc.render(self.house, kinds).decode())


class Tree(Built):
    def test_the_house_is_a_project_site_building_level_and_rooms(self):
        self.edit("structure.yml", "    elevation: 0 m\n", "    elevation: 0.3 m\n")
        b = self.built()
        parts = b.related("IfcRelAggregates", 4, 5)
        [(at, project)], names = b.of("IfcProject").items(), []
        self.assertEqual((project[2], project[5], project[6]), ("example", "Example cottage", None))
        while at in parts:
            names.append(sorted(b.all[p][1][2] for p in parts[at]))
            at = parts[at][0]
        self.assertEqual(names, [["Site"], ["bld-main"], ["lv-1"], ["rm-bedroom", "rm-kitchen", "rm-living", "rm-office"]])
        [level] = b.of("IfcBuildingStorey").values()
        self.assertEqual((level[7], level[9]), ("Ground floor", 0.3))
        self.assertEqual(b.world(level[5], (0, 0, 0)), (0.0, 0.0, 0.3))
        units = [v[1:] for v in b.of("IfcSIUnit").values()]
        self.assertIn([".LENGTHUNIT.", None, ".METRE."], units)

    def test_the_site_says_nothing_of_where_it_is(self):
        b = self.built()
        [site] = b.of("IfcSite").values()
        self.assertEqual(site[7:], [None, ".ELEMENT.", None, None, None, None, None])
        [building] = b.of("IfcBuilding").values()
        self.assertEqual(building[9:], [None, None, None])
        [context] = b.of("IfcGeometricRepresentationContext").values()
        self.assertEqual(context[5], None)  # true north
        self.assertNotRegex(b.text, "IFCPOSTALADDRESS|IFCMAPCONVERSION")

    def test_levels_and_buildings_hold_their_own(self):
        self.edit("structure.yml", "levels:\n", "  - {id: bld-shed, name: Shed}\nlevels:\n"
                  "  - {id: lv-0, building: bld-main, elevation: -2 m}\n  - {id: lv-shed, building: bld-shed, elevation: 1 m}\n")
        self.edit("structure.yml", "rooms:\n  - id: rm-kitchen\n", "rooms:\n  - {id: rm-shed, level: lv-shed}\n  - id: rm-kitchen\n")
        b = self.built()
        parts = {b.all[one][1][2]: [b.all[p][1][2] for p in many] for one, many in b.related("IfcRelAggregates", 4, 5).items()}
        self.assertEqual(parts["bld-main"], ["lv-0", "lv-1"])  # by height
        self.assertEqual((parts["bld-shed"], parts["lv-shed"], parts["Site"]), (["lv-shed"], ["rm-shed"], ["bld-main", "bld-shed"]))

    def test_every_element_is_there_once_and_in_its_level_or_room(self):
        b, idx = self.built(), query.index(self.house)
        inside = {n: b.all[one][1][2] for one, many in b.related("IfcRelContainedInSpatialStructure").items() for n in many}
        for eid, e in idx.items():
            if e[0] == "walls":
                self.assertEqual(inside[b.one("IfcWall", eid)[0]], "lv-1")
            elif e[0] == "furnishings":
                number, piece = b.one("IfcFurniture", eid)
                self.assertEqual((inside[number], piece[4]), (e[1]["room"], e[1]["form"]))
            elif e[0] == "openings" and e[1]["form"] != "passage":
                self.assertEqual(inside[b.one("IfcDoor" if e[1]["form"] == "door" else "IfcWindow", eid)[0]], "lv-1")
            elif e[0] == "ceilings":
                self.assertEqual(inside[b.one("IfcCovering", eid)[0]], e[1]["room"])
        self.assertEqual(len(inside), 13 + 8 + 4 + 2 + 4 + 1 + 6)
        self.assertEqual(b.one("IfcFurniture", "fur-desk")[1][8], ".DESK.")
        self.assertEqual(b.one("IfcFurniture", "fur-lamp")[1][8], ".USERDEFINED.")

    def test_an_opening_voids_its_wall_and_its_door_or_window_fills_it(self):
        b = self.built()
        voids = {int(v[5]): b.all[v[4]][1][7] for v in b.of("IfcRelVoidsElement").values()}
        fills = {int(v[4]): b.all[v[5]] for v in b.of("IfcRelFillsElement").values()}
        for oid, e in query.index(self.house).items():
            if e[0] == "openings":
                number, _ = b.one("IfcOpeningElement", oid)
                self.assertEqual(voids[number], e[1]["wall"])
                self.assertEqual(number in fills, e[1]["form"] != "passage")
        kind, window = fills[b.one("IfcOpeningElement", "op-n-window")[0]]
        self.assertEqual((kind, window[2], window[7:]), ("IFCWINDOW", "Kitchen window", ["op-n-window", 1.2, 1.2, None, None, None]))
        self.assertAlmostEqual(b.one("IfcDoor", "op-i-door")[1][8], 2.1)

    def test_status_is_in_the_standard_property_set(self):
        self.edit("structure.yml", "  - id: rm-office\n", "  - id: rm-office\n    status: new\n")
        self.edit("structure.yml", "  - id: op-i-door\n", "  - id: op-i-door\n    status: demolish\n")
        self.edit("structure.yml", "  - id: op-i-passage\n", "  - id: op-i-passage\n    status: demolish\n")
        self.edit("structure.yml", "  - id: fur-desk\n", "  - id: fur-desk\n    status: new\n")
        b, found = self.built(), {}
        for v in b.of("IfcRelDefinesByProperties").values():
            kind, given = b.all[v[5]]
            if kind == "IFCPROPERTYSET":
                [value] = given[4]
                self.assertEqual(b.all[value][1][0], "Status")
                [(_, [status])] = b.all[value][1][2]
                found |= {(b.all[e][0], b.all[e][1][2 if b.all[e][0] == "IFCSPACE" else 7]): (given[2], status) for e in v[4]}
        void = "Pset_OpeningElementCommon"
        self.assertEqual(found, {
            ("IFCWALL", "wall-n-01"): ("Pset_WallCommon", "EXISTING"), ("IFCWINDOW", "op-n-window"): ("Pset_WindowCommon", "EXISTING"),
            ("IFCOPENINGELEMENT", "op-n-window"): (void, "EXISTING"), ("IFCDOOR", "op-i-door"): ("Pset_DoorCommon", "DEMOLISH"),
            ("IFCOPENINGELEMENT", "op-i-door"): (void, "DEMOLISH"), ("IFCOPENINGELEMENT", "op-i-passage"): (void, "DEMOLISH"),
            ("IFCFURNITURE", "fur-desk"): ("Pset_FurnitureTypeCommon", "NEW"), ("IFCSPACE", "rm-office"): ("House_Common", "NEW")})

    def test_sizes_and_layers_are_given_as_quantities_and_materials(self):
        b, sizes = self.built(), {}
        for v in b.of("IfcRelDefinesByProperties").values():
            kind, given = b.all[v[5]]
            if kind == "IFCELEMENTQUANTITY":
                [element] = v[4]
                sizes[b.all[element][1][2]] = (given[2], {b.all[q][1][0]: b.all[q][1][3] for q in given[5]})
        self.assertEqual(sizes["rm-kitchen"], ("Qto_SpaceBaseQuantities", {"Height": 2.4384, "NetFloorArea": 12.0}))
        self.assertEqual(sizes["wall-n-01"], ("Qto_WallBaseQuantities", {"Length": 4.0, "Width": 0.14, "Height": 2.4}))
        self.assertAlmostEqual(sizes["wall-n-02"][1]["Length"], 2.1 + 2 * 4 * math.atan(1 / 3), places=6)  # 2 m times the angle of the bay
        layers = {b.all[e][1][7]: [(b.all[b.all[n][1][0]][1][0], b.all[n][1][1]) for n in b.all[v[5]][1][0]]
                  for v in b.of("IfcRelAssociatesMaterial").values() for e in v[4] if b.all[v[5]][0].upper() == "IFCMATERIALLAYERSET"}
        self.assertEqual(layers["wall-i-01"], [("drywall", 0.0125), ("timber frame", 0.075), ("drywall", 0.0125)])
        self.assertNotIn("wall-n-01", layers)
        self.assertEqual(len(b.of("IfcMaterial")), 5 + 1)  # and that of the deck

    def test_a_future_state_is_the_phase_and_keeps_the_ids(self):
        with states.derived_house(self.house, KINDS, set(), "kitchen-reno") as view:
            b = Building(ifc.render(view, KINDS, "kitchen-reno"))
        self.assertEqual([v[6] for v in b.of("IfcProject").values()], ["kitchen-reno"])
        self.assertIn("'example_kitchen-reno.ifc'", b.header)
        _, passage = b.one("IfcOpeningElement", "op-i-passage")
        self.assertEqual(passage[0], self.built().one("IfcOpeningElement", "op-i-passage")[1][0])
        self.close(sum(b.box(passage), []), [3.95 - 0.02, -2.4, 0, 4.05 + 0.02, -0.6, 2.1])


class Shape(Built):
    def test_everything_stands_where_the_gltf_model_has_it(self):
        self.edit("structure.yml", "    elevation: 0 m\n", "    elevation: 0.3 m\n")
        self.edit("structure.yml", "    rotation: 180 deg\n", "    rotation: 30 deg\n")
        with mock.patch.object(walls, "apart", list):  # each wall whole, as in the IFC file
            b, m, count = self.built(), Model(gltf.render(self.house, KINDS)), 0
        for kind in ("IfcWall", "IfcFurniture", "IfcSpace", "IfcSlab", "IfcFooting", "IfcColumn", "IfcBeam"):
            for v in b.of(kind).values():
                eid, count = v[7] if kind != "IfcSpace" else v[2], count + 1
                low, high = m.box(eid)  # y up, and its z runs down the page
                floor, top = low[1], high[1]
                if kind == "IfcSpace":
                    floor, top = 0.3, 0.3 + (2.3 + 2 * math.tan(math.radians(30)) if eid == "rm-bedroom" else 2.4384)
                self.close(sum(b.box(v), []), [low[0], -high[2], floor, high[0], -low[2], top], 1e-3 if eid == "wall-n-02" else 1e-5)
                if kind not in ("IfcWall", "IfcSpace"):
                    self.assertAlmostEqual(b.volume(v), m.volume(eid), places=5)
        self.assertEqual(count, 13 + 4 + 4 + 2 + 2 + 2 + 2)

    def test_the_model_is_not_mirrored(self):
        b = self.built()
        kitchen, living = (b.box(b.one("IfcSpace", r, 2)[1]) for r in ("rm-kitchen", "rm-living"))
        self.close(kitchen[0] + kitchen[1], [0, -3, 0, 4, 0, 2.4384])
        self.assertGreater(living[1][1], 0.39)  # the bay is at the top of the page, so it is on the +y side
        self.assertLess(living[0][1], -4.99)

    def test_an_opening_goes_through_its_wall_at_its_offset_sill_and_head(self):
        b = self.built()
        self.close(sum(b.box(b.one("IfcOpeningElement", "op-n-window")[1]), []), [1, -0.09, 0.9, 2.2, 0.09, 2.1])
        self.close(sum(b.box(b.one("IfcOpeningElement", "op-front-door")[1]), []), [6.5, -5.09, 0, 7.4, -4.91, 2.1])  # that path runs back
        self.close(b.world(b.one("IfcWindow", "op-n-window")[1][5], (0, 0, 0)), [1, 0, 0.9])

    def test_a_door_opens_toward_its_own_y_from_the_hinges_its_type_names(self):
        bay = "offset: 1.49 m\n    width: 1.6 m\n    sill: 0.6 m\n    head: 2.1 m\n"
        for hinge in ("start", "end"):
            for swing in ("left", "right"):
                hung = f"    hinge: {hinge}\n    swing: {swing}\n"
                self.setUp()
                self.edit("structure.yml", "    hinge: start\n    swing: right\n", hung)
                self.edit("structure.yml", "name: Bay window\n    form: window", "form: door")
                self.edit("structure.yml", bay, bay + hung)
                b, idx = self.built(), query.index(self.house)
                for oid in ("op-front-door", "op-i-door", "op-bay-window"):
                    item = idx[oid][1]
                    (hx, hy), _, (ox, oy), _ = doors.hang(item, *walls.line(idx[item["wall"]][1]))
                    _, door = b.one("IfcDoor", oid)
                    (x, y, _), (ax, ay, _), (fx, fy, _) = (b.world(door[5], p) for p in ((0, 0, 0), (0, 1, 0), (door[9], 0, 0)))
                    self.close((ax - x, ay - y), (ox, -oy), 1e-5)
                    side = "LEFT" if math.dist((x, y), (hx, -hy)) < math.dist((fx, fy), (hx, -hy)) else "RIGHT"  # +y ahead, +x to the right
                    self.assertEqual(door[11], f".SINGLE_SWING_{side}.")
        self.edit("structure.yml", hung, "")
        self.assertIsNone(self.built().one("IfcDoor", "op-i-door")[1][11])

    def test_a_curved_wall_has_true_arcs_and_a_window_cut_along_them(self):
        b = self.built()
        _, wall = b.one("IfcWall", "wall-n-02")
        angle = 4 * math.atan(1 / 3)
        self.assertAlmostEqual(b.volume(wall), (2.1 + 2 * angle + 0.14) * 0.14 * 2.4, places=3)
        [solid] = b.shape(wall)
        points, segments, _ = b.all[b.all[b.all[solid][1][0]][1][2]][1]
        self.assertEqual([k for k, _ in segments].count("IFCARCINDEX"), 2)
        centre = (6.2, -1.6)
        for kind, [numbers] in segments:
            if kind == "IFCARCINDEX":
                for n in numbers:
                    p = b.world(wall[5], (*b.all[points][1][0][n - 1], 0))[:2]
                    self.assertAlmostEqual(abs(math.dist(p, centre) - 2), 0.07, places=5)
        _, window = b.one("IfcOpeningElement", "op-bay-window")
        [([ring], low, [high])] = b.solids(window)
        self.assertAlmostEqual(area(ring), 1.6 * 0.18, places=3)  # its width along the arc, a little deeper than the wall
        self.close([math.dist(p, centre) for p in ring], [2] * len(ring), 0.091)
        self.close((low, high), (0.6, 2.1))

    def test_a_bent_wall_is_one_outline(self):
        b, wall, _ = self.north("[[0 m, 0 m], [4 m, 0 m], [4 m, -2 m]]")
        self.assertEqual(len(b.shape(wall)), 1)
        self.close(sum(b.box(wall), []), [-0.07, -0.07, 0, 4.07, 2.07, 2.4])
        self.assertAlmostEqual(b.volume(wall), 6.14 * 0.14 * 2.4, places=5)
        [axis] = b.shape(wall, "Axis")
        self.assertEqual([b.world(wall[5], (*p, 0)) for p in b.line(axis)], [(0, 0, 0), (4, 0, 0), (4, 2, 0)])

    def test_a_wall_that_one_outline_would_get_wrong_is_the_blocks_of_the_gltf_model(self):
        for path, more in (("[[0 m, -3 m], [4 m, -3 m], [4 m, -2.9 m], [1 m, -2.9 m]]", ""),  # it folds back within its own thickness
                           ("[[3.7 m, -4.835 m], [1.66 m, -2.633 m], [1.63 m, -2.633 m], [1.63 m, -2.433 m], [1.601 m, -2.439 m]]", ""),
                           # ^ stretches shorter than their corners: a simple line, but a little of the wall is outside it
                           ("[[0 m, -3 m], [4 m, -3 m], [0.5 m, -2 m]]", ""),  # a bend over the mitre limit
                           ("[[0 m, -3 m], [4 m, -3 m], [4 m, -5 m], [2 m, -5 m], [2 m, -3.1 m]]", ""),  # it runs into itself
                           ("[[0 m, -3 m], [3 m, -3 m], [3.1 m, -3 m]]", "    bulges: [0 m, 0.05 m]\n")):  # a tight arc
            self.setUp()
            b, wall, _ = self.north(path, more=more)
            with mock.patch.object(walls, "apart", list):  # blocks that overlap at the bends
                blocks, m = b.solids(wall), Model(gltf.render(self.house, KINDS))
            self.assertGreater(len(blocks), 1)
            low, high = m.box("wall-n-01")
            self.close(sum(b.box(wall), []), [low[0], -high[2], low[1], high[0], -low[2], high[1]])
            self.assertAlmostEqual(b.volume(wall) - 1.2 * 1.2 * 0.14, m.volume("wall-n-01"), places=5)

    def test_an_opening_in_an_arc_tighter_than_the_wall_is_cut_to_the_centre(self):
        tight = "    bulges: [0.05 m]\n"
        b, _, window = self.north("[[2 m, -3 m], [2.1 m, -3 m]]", "offset: 0.03 m\n    width: 0.1 m\n    sill: 0.9 m", tight)
        [([ring], _, _)] = b.solids(window)
        self.assertAlmostEqual(area(ring), 0.1 / 0.05 * (0.05 + 0.09) ** 2 / 2, places=5)  # a slice of the circle
        self.assertTrue(any(math.dist(p, (2.05, 3)) < 1e-5 for p in ring))

    def test_a_hole_in_a_room_is_a_hole_in_its_solid(self):
        self.edit("structure.yml", "    area: 12 m2\n", "    holes: [[[1 m, 1 m], [2 m, 1 m], [2 m, 1.5 m], [1 m, 1.5 m]]]\n")
        b = self.built()
        _, room = b.one("IfcSpace", "rm-kitchen", 2)
        [([_, hole], _, _)] = b.solids(room)
        self.assertEqual(sorted(hole), [(1, -1.5), (1, -1), (2, -1.5), (2, -1)])
        self.assertAlmostEqual(b.volume(room), 11.5 * 2.4384, places=5)

    def test_what_is_not_measured_is_not_invented(self):
        self.edit("structure.yml", "    width: 0.6 m\n    depth: 0.6 m\n", "")  # the chair: no footprint
        self.edit("structure.yml", "    height: 1.8 m\n", "")  # the shelving: a footprint only
        self.edit("structure.yml", "  height: 750 mm\n    source", "  source")  # the desk and so what stands on it
        self.edit("structure.yml", "    name: Office\n    height: 8 ft\n", "")
        self.edit("structure.yml", "    outline: [[0 m, 3 m], [4 m, 3 m], [4 m, 5 m], [0 m, 5 m]]\n", "")
        self.edit("structure.yml", "    path: [[4 m, 3 m], [4 m, 5 m]]\n", "")
        b = self.built()
        _, chair = b.one("IfcFurniture", "fur-chair")
        self.assertIsNone(chair[6])
        self.close(b.world(chair[5], (0, 0, 0)), [-1.5, -1.2, 0])
        self.assertIsNone(b.one("IfcFurniture", "fur-lamp")[1][6])
        for kind, tag, size, at in (("IfcFurniture", "fur-shelving", 1.2 * 0.4, 7), ("IfcSpace", "rm-office", 9, 2)):
            _, found = b.one(kind, tag, at)
            self.assertEqual(b.shape(found), [])
            [outline] = b.shape(found, "FootPrint")
            self.assertAlmostEqual(area(b.line(outline)), size, places=5)
        self.assertIsNone(b.one("IfcSpace", "rm-bedroom", 2)[1][6])
        for kind, tag in (("IfcWall", "wall-i-02"), ("IfcOpeningElement", "op-i-door"), ("IfcDoor", "op-i-door")):
            self.assertEqual(b.one(kind, tag)[1][5:7], [None, None])  # nobody has said where
        self.assertEqual(b.one("IfcDoor", "op-i-door")[1][8:10], [2.1, 0.8])

    def test_an_opening_too_narrow_to_model_is_named(self):
        with self.assertRaisesRegex(ifc.IfcError, "op-n-window"):
            self.north("[[0 m, 0 m], [2 m, 0 m], [4 m, 0 m]]", "offset: 1.9995 m\n    width: 1 mm\n    sill: 0.9 m")


class Stairs(Built):
    def stair(self, path, risers, flights=""):
        self.edit("structure.yml", "rooms:\n  - id: rm-kitchen\n", UPPER + "  - id: rm-kitchen\n")
        self.edit("structure.yml", "openings:\n", f"stairs:\n  - id: st-main\n    level: lv-1\n    to: lv-2\n    path: {path}\n"
                                                  f"    width: 0.8 m\n    risers: {risers}\n{flights}openings:\n")
        b = self.built()
        number, stair = b.one("IfcStair", "st-main")
        return b, stair, [b.all[p] for p in b.related("IfcRelAggregates", 4, 5)[number]]

    def test_a_straight_stair_is_one_flight(self):
        b, stair, [(kind, flight)] = self.stair("[[5 m, 2 m], [8 m, 2 m]]", 10)
        self.assertEqual((kind, stair[8], stair[6]), ("IFCSTAIRFLIGHT", ".STRAIGHT_RUN_STAIR.", None))
        self.assertEqual(flight[8:10], [10, 9])
        self.close(flight[10:12], [0.28, 3 / 9])
        self.close(sum(b.box(flight), []), [5, -2.4, 0, 8, -1.6, 2.8 - 0.28])

    def test_the_parts_of_a_stair_have_its_status_and_an_element_that_of_its_level(self):
        for more, wanted in (("    status: demolish\n", {"DEMOLISH"}), ("", {"NEW"})):
            self.setUp()
            self.edit("structure.yml", "  - id: lv-1\n", "  - id: lv-1\n    status: new\n")
            b, _, parts = self.stair("[[0 m, 0 m], [2 m, 0 m], [2 m, 2.2 m]]", 17, "    flights: [8, 9]\n" + more)
            found = {}
            for v in b.of("IfcRelDefinesByProperties").values():
                if b.all[v[5]][0] == "IFCPROPERTYSET":
                    [(_, [status])] = b.all[b.all[v[5]][1][4][0]][1][2]
                    found |= {b.all[e][1][0]: status for e in v[4]}
            self.assertEqual({found.get(v[0]) for _, v in parts}, wanted)
            self.assertEqual(found.get(b.one("IfcWall", "wall-w-02")[1][0]), "NEW")

    def test_flights_and_landings_stand_as_in_the_gltf_model(self):
        for path, risers, flights, wanted in (
                ("[[0 m, 0 m], [2 m, 0 m], [2 m, 2.2 m]]", 17, [8, 9], ["flight 1", "landing 1", "flight 2"]),
                ("[[0 m, 0 m], [2 m, 0 m], [2 m, 0.8 m], [0 m, 0.8 m]]", 16, [8, 0, 8], ["flight 1", "landing 1", "landing 2", "flight 3"]),
                ("[[0 m, 0 m], [2 m, 0 m], [4 m, 0 m], [6 m, 0 m]]", 11, [5, 1, 5],
                 ["flight 1", "landing 1", "flight 2", "landing 2", "flight 3"])):
            self.setUp()
            b, stair, parts = self.stair(path, risers, f"    flights: {flights}\n")
            self.assertEqual((stair[8], [v[2] for _, v in parts]), (None, [f"st-main {w}" for w in wanted]))
            self.assertEqual([v[8] for k, v in parts if k == "IFCSTAIRFLIGHT"], [f for f in flights if f])
            self.assertEqual({v[8] for k, v in parts if k == "IFCSLAB"}, {".LANDING."})
            m = Model(gltf.render(self.house, KINDS))
            self.assertAlmostEqual(sum(b.volume(v) for _, v in parts), m.volume("st-main"), places=5)
            boxes = [b.box(v) for _, v in parts if v[6]]
            low, high = ([side(p[k][i] for p in boxes) for i in range(3)] for k, side in ((0, min), (1, max)))
            a, z = m.box("st-main")
            self.close(low + high, [a[0], -z[2], a[1], z[0], -a[2], z[1]], 1e-5)


class Command(HouseCase):
    def test_writes_under_build_by_default_or_to_the_named_file(self):
        code, out, _ = self.command("ifc")
        path = self.tmp / "root" / "build" / "example.ifc"
        self.assertEqual((code, out), (0, f"{path}\n"))
        self.assertEqual(path.read_bytes(), ifc.render(self.house, KINDS))
        self.command("ifc", state="kitchen-reno")
        self.assertIn(b"'kitchen-reno'", (self.tmp / "root" / "build" / "example_kitchen-reno.ifc").read_bytes())
        target = self.tmp / "x.ifc"
        for _ in range(2):  # and over an older one
            self.assertEqual(self.command("ifc", out=str(target))[0], 0)
            self.assertEqual(target.read_bytes(), ifc.render(self.house, KINDS))
        for mask, mode in ((0o022, 0o644), (0o027, 0o640)):  # who may read it is up to the umask, as for any file
            self.addCleanup(os.umask, os.umask(mask))
            self.command("ifc", out=str(target))
            self.assertEqual(target.stat().st_mode & 0o777, mode)
        self.assertEqual([p.name for p in self.tmp.glob(".*")], [])

    def test_replaces_only_an_ifc_file_and_writes_no_other(self):
        other = self.tmp / "other.ifc"
        other.write_text("notes")
        for out, word in ((other, "not an IFC model"), (self.tmp / "x.glb", "must end in .ifc"), (self.tmp / "root" / "x.ifc", "under build/")):
            code, _, err = self.command("ifc", out=str(out))
            self.assertEqual(code, 1)
            self.assertIn(word, err)
        self.assertEqual(other.read_text(), "notes")

    def test_refuses_a_spec_that_fails_its_checks(self):
        self.edit("structure.yml", WINDOW, WINDOW.replace("1 m", "9 m"))
        code, out, err = self.command("ifc")
        self.assertEqual((code, out), (1, ""))
        self.assertIn("op-n-window", err)
        self.assertFalse((self.tmp / "root" / "build").exists())


if __name__ == "__main__":
    unittest.main()
