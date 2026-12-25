"""`python3 -m tools.house ifc`: the plain spec as a deterministic IFC4 building model (ISO 16739-1:2018, STEP text).

Where glTF holds meshes, this holds a building: a project, a site, buildings, levels and rooms; walls with the openings that void them,
doors and windows that fill those, stairs with their flights, roofs and furniture. The unit is the metre and z is up. The plan's y runs down
the page, so plan `(x, y, height)` becomes `(x, -y, height)` and the model looks as drawn, not mirrored.

A body is a plan outline pulled upward; the arc of a curved wall stays an arc. A GlobalId is the UUIDv5 of an element's id in the
namespace of the house's `uuid`, so it is the same in every export and state. The site has no coordinates, address or north, notes
stay out, and a size nobody has measured is not invented. The caller checks the spec first.
"""

import math
import re
import uuid
from itertools import pairwise
from typing import NamedTuple

from . import dxf, furnishings, geometry, gltf, query, roofs, spec, stairs, units

MAGIC = b"ISO-10303-21;"
MARGIN = 0.02  # metres an opening sticks out of each face of its wall: subtracting two faces in one place may leave a skin
MITRE = 3.87  # tan(turn / 2) at the sharpest bend that is still mitred, as in the plan
_DIGITS = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz_$"
_FURNITURE = {"desk": "DESK", "table": "TABLE", "chair": "CHAIR", "seating": "SOFA", "bed": "BED", "shelving": "SHELF"}
_STATUS_SETS = {"walls": "Pset_WallCommon", "door": "Pset_DoorCommon", "window": "Pset_WindowCommon",
                "void": "Pset_OpeningElementCommon", "stairs": "Pset_StairCommon", "IfcStairFlight": "Pset_StairFlightCommon",
                "IfcSlab": "Pset_SlabCommon", "roofs": "Pset_RoofCommon", "furnishings": "Pset_FurnitureTypeCommon"}
_OWN_SET = "House_Common"  # for a kind whose standard set has no Status
_SHARED = {"IfcCartesianPoint", "IfcDirection", "IfcAxis2Placement3D", "IfcMaterial"}  # written once however often they are used


class IfcError(ValueError):
    pass


class _Raw(str):
    """STEP text that is written as it is: a reference, an enumeration value or a typed value."""


class _Frame(NamedTuple):
    """A local frame on the plan: x runs along the unit vector `way`, y to its left as drawn."""

    at: tuple = (0.0, 0.0)
    way: tuple = (1.0, 0.0)

    def turned(self, way):
        (dx, dy), (ux, uy) = way, self.way
        return dx * ux + dy * uy, dx * uy - dy * ux

    def local(self, p):
        return self.turned((p[0] - self.at[0], p[1] - self.at[1]))


_PLAN = _Frame()


class _Blocks(list):
    """Stands in for a glTF mesh and keeps the prisms it is given as (ring, underside, top)."""

    box = gltf._Mesh.box

    def prism(self, poly, low, high):
        self.append(([(x, y, 0.0) for x, y in poly], low, high))


def guid(house, key):
    """The 22 characters of an IFC GlobalId: 128 bits, six at a time, the first character only two."""
    number = uuid.uuid5(uuid.UUID(house), key).int
    return "".join(_DIGITS[number >> 6 * i & 63] for i in range(21, -1, -1))


def text_value(text):
    """Any text as a STEP string: quotes and backslashes doubled, the rest beyond printable ASCII as hex."""
    text = str(text).encode("utf-8", "replace").decode().replace("\\", "\\\\").replace("'", "''")  # half a surrogate pair becomes `?`
    text = re.sub(r"[\U00010000-\U0010ffff]+", lambda m: f"\\X4\\{''.join(f'{ord(c):08X}' for c in m[0])}\\X0\\", text)
    return "'" + re.sub(r"[^ -~]+", lambda m: f"\\X2\\{''.join(f'{ord(c):04X}' for c in m[0])}\\X0\\", text) + "'"


def _value(v):
    if v is None:
        return "$"
    if isinstance(v, _Raw):
        return v
    if isinstance(v, str):
        return text_value(v)
    if isinstance(v, int):
        return str(v)
    if isinstance(v, (list, tuple)):
        return f"({','.join(map(_value, v))})"
    return f"{round(float(v), 9) + 0.0:.9f}".rstrip("0")  # a STEP real has a point, and never `-0.`


def _label(text):
    return " ".join(str(text).split())[:255]


def _on_arc(p, q, sweep, part):
    """The point `part` of the way along the arc from p to q that turns by `sweep` from +x toward +y."""
    dx, dy = q[0] - p[0], q[1] - p[1]
    k = 1 / (2 * math.tan(sweep / 2))
    cx, cy = (p[0] + q[0]) / 2 - dy * k, (p[1] + q[1]) / 2 + dx * k
    cos, sin, ax, ay = math.cos(sweep * part), math.sin(sweep * part), p[0] - cx, p[1] - cy
    return cx + ax * cos - ay * sin, cy + ax * sin + ay * cos


def _outline(pieces, half):
    """A wall as one closed line, `[x, y, sweep to the next point]`, or None where one line cannot be trusted to hold all of it: at a
    bend over the mitre limit, a stretch shorter than its bends need, or a line that meets itself (an arc tighter than half the wall)."""
    needs = [0.0, *(half * abs(stairs._bend(p.v, q.u)) for p, q in pairwise(pieces)), 0.0]
    short = any(p.length() < a + b for p, (a, b) in zip(pieces, pairwise(needs), strict=True))
    if short or max(needs) > MITRE * half:
        return None
    ring, flat = [(x / 1000, y / 1000, sweep) for x, y, sweep in dxf._outline(pieces, half)], []
    for p, q in zip(ring, ring[1:] + ring[:1], strict=True):
        steps = math.ceil(abs(p[2]) / math.pi * geometry.ARC_STEPS)
        flat += [p[:2], *(_on_arc(p, q, p[2], k / steps) for k in range(1, steps))]
    return None if geometry.polygon_problem(flat) else ring


def _gap(pieces, half):
    """The outline of an opening, a little deeper than its wall. An arc tighter than that has no inner face: it is cut to its centre."""
    reach, arc = half + MARGIN, pieces[0].arc
    if arc and arc[2] <= reach + 0.001:
        return [*dxf._face(pieces, -math.copysign(reach, arc[4])), (*arc[:2], 0.0)]
    return [(x / 1000, y / 1000, sweep) for x, y, sweep in dxf._outline(pieces, reach)]


class _File:
    def __init__(self, house, found):
        self.house, self.found, self.lines, self.seen, self.statuses = house, found, [], {}, {}

    def add(self, entity, *values):
        text = f"{entity.upper()}{_value(values)}"
        if text in self.seen:
            return self.seen[text]
        self.lines.append(text)
        ref = _Raw(f"#{len(self.lines)}")
        if entity in _SHARED:
            self.seen[text] = ref
        return ref

    def root(self, key, entity, *values):
        """An entity with an identity; `key` is the element's id, with a `#` and a word for what only this file needs."""
        return self.add(entity, guid(self.house, key), None, *values)

    def axes(self, x, y, z, way=(1.0, 0.0)):
        turn = [] if math.dist(way, (1.0, 0.0)) < 1e-9 else [self.add("IfcDirection", d) for d in ((0.0, 0.0, 1.0), (*way, 0.0))]
        return self.add("IfcAxis2Placement3D", self.add("IfcCartesianPoint", [gltf._r(v) for v in (x, y, z)]), *(turn or (None, None)))

    def placement(self, parent, frame=_PLAN, z=0.0, within=_PLAN):
        """Where `frame` stands, `z` above the placement `parent`, whose own frame is `within`."""
        return self.add("IfcLocalPlacement", parent, self.axes(*within.local(frame.at), z, within.turned(frame.way)))

    def curve(self, frame, ring, closed=True):
        """A line on the plan, `[x, y, sweep to the next point]`, in a frame; None when nothing is left of it in micrometres."""
        found = [(tuple(map(gltf._r, frame.local(p))), p) for p in ring]
        found = [f for f, after in zip(found, found[1:] + (found[:1] if closed else [(None, None)]), strict=True) if f[0] != after[0]]
        points, segments, run = [], [], [1]
        for i, (at, p) in enumerate(found):
            points.append(at)
            last = i == len(found) - 1
            if last and not closed:
                break
            q, here = found[(i + 1) % len(found)][1], len(points)
            if abs(math.dist(p[:2], q[:2]) * math.tan(p[2] / 4)) > 1e-5:  # else it is as good as straight
                points.append(tuple(map(gltf._r, frame.local(_on_arc(p, q, p[2], 0.5)))))
                follows = 1 if last else len(points) + 1
                segments += [("IFCLINEINDEX", run), ("IFCARCINDEX", [here, here + 1, follows])]
                run = [follows]
            else:
                run.append(1 if last else len(points) + 1)
        if len(points) < (3 if closed else 2):
            return None
        segments = [_Raw(f"{kind}({_value(numbers)})") for kind, numbers in [*segments, ("IFCLINEINDEX", run)] if len(numbers) > 1]
        return self.add("IfcIndexedPolyCurve", self.add("IfcCartesianPointList2D", points), segments, _Raw(".F."))

    def shape(self, eid, *views):
        """The shape of an element from (its identifier, its type, its items)."""
        if any(not items or None in items for _, _, items in views):
            raise IfcError(f"{eid}: too small to model (under a micrometre)")
        found = [self.add("IfcShapeRepresentation", self.contexts[name], name, type_, items) for name, type_, items in views]
        return self.add("IfcProductDefinitionShape", None, None, found)

    def body(self, frame, blocks):
        """Blocks of (outline or [outline, *holes], underside, top) as solids; one too small to see is left out."""
        out = []
        for rings, low, high in blocks:
            low, high = gltf._r(low), gltf._r(high)
            outer, *inner = [self.curve(frame, ring) for ring in (rings if isinstance(rings[0], list) else [rings])]
            if outer is None or high <= low:
                continue
            kind, holes = ("IfcArbitraryProfileDefWithVoids", [inner]) if inner else ("IfcArbitraryClosedProfileDef", [])
            profile = self.add(kind, _Raw(".AREA."), None, outer, *holes)
            out.append(self.add("IfcExtrudedAreaSolid", profile, self.axes(0.0, 0.0, low),
                                self.add("IfcDirection", (0.0, 0.0, 1.0)), high - low))
        return "Body", "SweptSolid", out

    def footprint(self, frame, rings):
        return "FootPrint", "Curve2D", [self.curve(frame, ring) for ring in rings]

    def relate(self, key, entity, one, many):
        """`one` holds or is given to `many`; an aggregate names the one first, every other relation last. Nothing for an empty `many`."""
        if many:
            self.root(key, entity, None, None, *((many, one) if entity != "IfcRelAggregates" else (one, many)))

    def quantities(self, eid, element, name, sizes):
        """The known sizes of an element: (name, IfcQuantityLength or IfcQuantityArea, value)."""
        found = [self.add(kind, label, None, None, value, None) for label, kind, value in sizes if value is not None]
        if found:
            self.relate(f"{eid}#quantities", "IfcRelDefinesByProperties",
                        self.root(f"{eid}#sizes", "IfcElementQuantity", name, None, None, found), [element])

    def status(self, kind, item, element):
        if status := query.status(item, self.found):
            self.statuses.setdefault((_STATUS_SETS.get(kind, _OWN_SET), status.upper()), []).append(element)

    def text(self, name):
        header = (f"FILE_DESCRIPTION(('ViewDefinition [DesignTransferView_V1.0]'),'2;1');\n"
                  f"FILE_NAME({text_value(name)},'1970-01-01T00:00:00',(''),(''),'tools.house ifc','tools.house ifc','');\n"
                  "FILE_SCHEMA(('IFC4'));\n")
        data = "".join(f"#{n}={line};\n" for n, line in enumerate(self.lines, 1))
        return f"{MAGIC.decode()}\nHEADER;\n{header}ENDSEC;\nDATA;\n{data}ENDSEC;\nEND-ISO-10303-21;\n"


def _size(item, key):
    return units.to_si(item[key], "length") if key in item else None


def _name(eid, item):
    return _label(item.get("name", "")) or eid


def _project(out, house, state):
    """The project with its units and contexts; it returns the project."""
    names = {"LENGTH": "METRE", "AREA": "SQUARE_METRE", "VOLUME": "CUBIC_METRE", "PLANEANGLE": "RADIAN"}
    unit = [out.add("IfcSIUnit", _Raw("*"), _Raw(f".{kind}UNIT."), None, _Raw(f".{name}.")) for kind, name in names.items()]
    model = out.add("IfcGeometricRepresentationContext", None, "Model", 3, 1e-6, out.axes(0.0, 0.0, 0.0), None)
    same = [_Raw("*")] * 4  # as in the context it is a part of
    out.contexts = {name: out.add("IfcGeometricRepresentationSubContext", name, "Model", *same, model, None, _Raw(f".{view}_VIEW."), None)
                    for name, view in (("Body", "MODEL"), ("Axis", "GRAPH"), ("FootPrint", "MODEL"))}
    return out.root("project", "IfcProject", house["id"], None, None, _name(house["id"], house), state, [model],
                    out.add("IfcUnitAssignment", unit))


def _opening(out, oid, item, wall, place):
    """What stands in the opening (a door, a window or None) and the void itself. `place` is (the wall's placement, its frame, its pieces,
    half its thickness, where the opening starts and ends along them), or None when the wall has no path."""
    form, sill, head = item["form"], float(_size(item, "sill") or 0), float(_size(item, "head"))
    at = shape = frame = None
    if place:
        parent, within, pieces, half, (low, high) = place
        pieces = [p for p in dxf._between(pieces, low, high) if p.length() > 1e-6]
        if not pieces:
            raise IfcError(f"{oid}: too small to model")
        (ax, ay), (bx, by) = ends = pieces[0].a, pieces[-1].b
        frame = _Frame(ends[0], ((bx - ax) / math.dist(*ends), (by - ay) / math.dist(*ends)))
        at = out.placement(parent, frame, sill, within)
        shape = out.shape(oid, out.body(frame, [(_gap(pieces, half), 0.0, head - sill)]))
    void = out.root(oid if form == "passage" else f"{oid}#void", "IfcOpeningElement", _name(oid, item), None, None, at, shape, oid,
                    _Raw(".OPENING."))
    out.root(f"{oid}#voids", "IfcRelVoidsElement", None, None, wall, void)
    out.status("void", item, void)
    if form == "passage":
        return None
    operation = None
    if "hinge" in item:  # a door opens toward its own +y, and is named for its hinges as seen that way
        operation = _Raw(f".SINGLE_SWING_{'LEFT' if (item['hinge'] == 'start') == (item['swing'] == 'left') else 'RIGHT'}.")
    if frame:
        turned = _Frame(ends[1], (-frame.way[0], -frame.way[1])) if item.get("swing") == "right" else frame
        at = out.placement(at, turned, 0.0, frame)
    found = out.root(oid, "IfcDoor" if form == "door" else "IfcWindow", _name(oid, item), None, None, at, None, oid, head - sill,
                     _size(item, "width"), None, operation, None)
    out.root(f"{oid}#fills", "IfcRelFillsElement", None, None, void, found)
    out.status(form, item, found)
    return found


def _wall(out, eid, wall, openings, storey):
    """The wall and what fills its openings. A wall without a path keeps its sizes and has no place."""
    at = shape = length = None
    places = [None] * len(openings)
    if "path" in wall:
        pieces, half = dxf._pieces(wall)
        frame, high = _Frame(pieces[1].a, pieces[1].u), float(_size(wall, "height"))
        at = out.placement(storey, frame)
        ring = _outline(pieces, half)
        blocks = _Blocks([(ring, 0.0, high)] if ring else [])
        if not ring:
            gltf._wall(blocks, wall, [])
        axis = [(*p.a, p.sweep()) for p in pieces[1:-1]] + [(*pieces[-2].b, 0.0)]
        shape = out.shape(eid, ("Axis", "Curve2D", [out.curve(frame, axis, closed=False)]), out.body(frame, blocks))
        places = [(at, frame, pieces, half, span) for span in dxf._spans(openings, pieces, half)]
        points = geometry.points(wall["path"], 2, "polyline")
        length = geometry.curved_length(points, geometry.wall_sagittas(wall, points))
    element = out.root(eid, "IfcWall", _name(eid, wall), None, None, at, shape, eid, None)
    out.quantities(eid, element, "Qto_WallBaseQuantities", [(name, "IfcQuantityLength", v) for name, v in (
        ("Length", length), ("Width", _size(wall, "thickness")), ("Height", _size(wall, "height")))])
    layers = [out.add("IfcMaterialLayer", out.add("IfcMaterial", _label(layer["material"]), None, None), _size(layer, "thickness"),
                      *[None] * 5) for layer in wall.get("layers", [])]
    if layers:
        out.relate(f"{eid}#material", "IfcRelAssociatesMaterial", out.add("IfcMaterialLayerSet", layers, None, None), [element])
    out.status("walls", wall, element)
    fills = [_opening(out, oid, item, element, place) for (oid, item), place in zip(openings, places, strict=True)]
    return [element, *(f for f in fills if f)]


def _room(out, eid, room, storey):
    """(the space, its placement). Without a height it is its outline on the floor."""
    at, shape, area, height = out.placement(storey), None, None, _size(room, "height")
    if "area" in room:
        area = units.to_si(room["area"], "area")
    if "outline" in room:
        points, holes = geometry.points(room["outline"], 3, "polygon"), geometry.room_holes(room)
        area = geometry.net_area(points, holes)
        rings = [[(float(x), float(y), 0.0) for x, y in ring] for ring in (points, *holes)]
        shape = out.shape(eid, out.footprint(_PLAN, rings) if height is None else out.body(_PLAN, [(rings, 0.0, height)]))
    space = out.root(eid, "IfcSpace", eid, None, None, at, shape, _name(eid, room), _Raw(".ELEMENT."), None, None)
    out.quantities(eid, space, "Qto_SpaceBaseQuantities",
                   (("Height", "IfcQuantityLength", height), ("NetFloorArea", "IfcQuantityArea", area)))
    out.status("rooms", room, space)
    return space, at


def _stair(out, eid, item, elements, storey):
    """The stair as its flights, each of the treads between its risers, and its landings, with the blocks of the glTF model."""
    path, _, _, goings = stairs.layout(item)
    size = math.dist(*path[:2])
    frame = _Frame(path[0], tuple((b - a) / size for a, b in zip(*path[:2], strict=True)))
    flights = item.get("flights", [item["risers"]])
    blocks, goings, rise = iter(stairs.steps(item, elements)), iter(goings), stairs.climb(item, elements) / item["risers"]
    at, parts = out.placement(storey, frame), []
    straight = _Raw(".STRAIGHT_RUN_STAIR.") if len(flights) == 1 else None
    stair = out.root(eid, "IfcStair", _name(eid, item), None, None, at, None, eid, straight)

    def part(key, entity, steps, *more):
        found = _Blocks()
        for step in steps:
            found.prism(*step)
        shape = out.shape(eid, out.body(frame, found)) if found else None  # a lone riser has no tread
        parts.append(out.root(f"{eid}#{key}", entity, f"{eid} {key}", None, None, out.placement(at), shape, eid, *more))
        out.status(entity, item, parts[-1])

    for n, risers in enumerate(flights, 1):
        if risers:
            going = next(goings) if risers > 1 else None
            part(f"flight {n}", "IfcStairFlight", [next(blocks) for _ in range(risers - 1)], risers, risers - 1, rise, going, None)
        if n < len(flights):
            part(f"landing {n}", "IfcSlab", [next(blocks)], _Raw(".LANDING."))
    out.relate(f"{eid}#parts", "IfcRelAggregates", stair, parts)
    out.status("stairs", item, stair)
    return stair


def _roof(out, eid, item, storey):
    """The solid of the glTF model as one set of flat faces; without a thickness only the upper ones."""
    frame, shape = _PLAN, None
    if roofs.unmeasured(item) in ([], ["thickness"]):
        first = tuple(map(float, geometry.point(item["outline"][0])))
        frame, (under, rim, up) = _Frame(first), roofs.solid(item)
        faces = [[(x, y, z + (up or 0.0)) for x, y, z in ring[::-1]] for ring in under]
        if up:
            faces += [*under, *([p, (*p[:2], p[2] + up), (*q[:2], q[2] + up), q] for p, q in rim)]
        faces = [[tuple(map(gltf._r, (*frame.local(p), p[2]))) for p in face] for face in faces]
        number = {p: n for n, p in enumerate(dict.fromkeys(p for face in faces for p in face), 1)}
        solid = out.add("IfcPolygonalFaceSet", out.add("IfcCartesianPointList3D", list(number)), _Raw(".T." if up else ".F."),
                        [out.add("IfcIndexedPolygonalFace", [number[p] for p in face]) for face in faces], None)
        shape = out.shape(eid, ("Body", "Tessellation", [solid]))
    roof = out.root(eid, "IfcRoof", _name(eid, item), None, None, out.placement(storey, frame), shape, eid,
                    _Raw(f".{item['form'].upper()}_ROOF."))
    out.quantities(eid, roof, "Qto_RoofBaseQuantities", [("GrossArea", "IfcQuantityArea", roofs.derived(item).get("area"))])
    out.status("roofs", item, roof)
    return roof


def _furnishing(out, eid, item, elements, floor):
    """A piece as the few boxes of the glTF model: its footprint without a height, a place only when more is unknown."""
    (x, y), turn = geometry.point(item["at"]), math.radians(furnishings.degrees(item))
    low, high = furnishings.base(item, elements), furnishings.size(item, elements, "height")
    outline, shape, blocks = furnishings.local_shape(item, elements), None, _Blocks()
    if outline and low is not None and high is None:
        shape = out.shape(eid, out.footprint(_PLAN, [[(*p, 0.0) for p in outline]]))
    elif outline and low is not None:
        gltf._model(blocks, item, outline, high)
        shape = out.shape(eid, out.body(_PLAN, blocks))
    at = out.placement(floor, _Frame((float(x), float(y)), (math.cos(turn), math.sin(turn))), low or 0.0)
    piece = out.root(eid, "IfcFurniture", _name(eid, item), None, item["form"], at, shape, eid,
                     _Raw(f".{_FURNITURE.get(item['form'], 'USERDEFINED')}."))
    out.status("furnishings", item, piece)
    return piece


def _build(house_dir, kinds, state):
    house = spec.load_yaml(house_dir / "house.yml")
    found = {e: v for e, v in sorted(query.index(house_dir).items()) if v["kind"] in kinds and not kinds[v["kind"]].get("sealed")}
    elements = {e: (v["kind"], v["data"]) for e, v in found.items()}

    def of(kind, key=None, ref=None):
        return [(e, d) for e, (k, d) in elements.items() if k == kind and (key is None or d.get(key) == ref)]

    out = _File(house["uuid"], found)
    project, ground = _project(out, house, state), out.placement(None)
    site = out.root("site", "IfcSite", "Site", None, None, ground, None, None, _Raw(".ELEMENT."), *[None] * 5)
    out.relate("project#parts", "IfcRelAggregates", project, [site])
    buildings = []
    for bid, building in of("buildings"):
        base, storeys = out.placement(ground), []
        for lid, level in sorted(of("levels", "building", bid), key=lambda found: _size(found[1], "elevation")):
            high, spaces, holds = _size(level, "elevation"), [], []
            floor = out.placement(base, z=high)
            for rid, room in of("rooms", "level", lid):
                space, at = _room(out, rid, room, floor)
                spaces.append(space)
                out.relate(f"{rid}#holds", "IfcRelContainedInSpatialStructure", space,
                           [_furnishing(out, eid, item, elements, at) for eid, item in of("furnishings", "room", rid)])
            for wid, wall in of("walls", "level", lid):
                holds += _wall(out, wid, wall, of("openings", "wall", wid), floor)
            holds += [_stair(out, sid, item, elements, floor) for sid, item in of("stairs", "level", lid)]
            holds += [_roof(out, rid, item, floor) for rid, item in of("roofs", "level", lid)]
            storeys.append(out.root(lid, "IfcBuildingStorey", lid, None, None, floor, None, _name(lid, level), _Raw(".ELEMENT."), high))
            out.relate(f"{lid}#rooms", "IfcRelAggregates", storeys[-1], spaces)
            out.relate(f"{lid}#holds", "IfcRelContainedInSpatialStructure", storeys[-1], holds)
            out.status("levels", level, storeys[-1])
        buildings.append(out.root(bid, "IfcBuilding", bid, None, None, base, None, _name(bid, building), _Raw(".ELEMENT."), *[None] * 3))
        out.relate(f"{bid}#levels", "IfcRelAggregates", buildings[-1], storeys)
        out.status("buildings", building, buildings[-1])
    out.relate("site#parts", "IfcRelAggregates", site, buildings)
    for (name, status), given_to in sorted(out.statuses.items()):
        value = out.add("IfcPropertyEnumeratedValue", "Status", None, [_Raw(f"IFCLABEL('{status}')")], None)
        given = out.root(f"{name}#{status}#set", "IfcPropertySet", name, None, [value])
        out.relate(f"{name}#{status}", "IfcRelDefinesByProperties", given, given_to)
    return out.text(f"{house['id']}{'_' + state if state else ''}.ifc")


def render(house_dir, kinds, state=None):
    """The .ifc as bytes; `state` names the future state `house_dir` holds."""
    try:
        return _build(house_dir, kinds, state).encode("ascii")
    except OverflowError:
        raise IfcError("a size is too large for a number in an IFC file") from None
