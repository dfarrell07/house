"""`python3 -m tools.house ifc`: the plain spec as a deterministic IFC4 building model (ISO 16739-1:2018, STEP text).

Where glTF holds meshes, this holds a building: a project, a site, buildings, levels and rooms; walls with the openings that void them,
doors and windows that fill those, stairs with their flights, roofs, slabs, posts, beams, braces, ceilings and furniture. The unit is the
metre and z is up. The plan's y runs down the page, so plan `(x, y, height)` becomes `(x, -y, height)` and the model looks as drawn, not
mirrored.

A body is a plan outline pulled upward, and cut off along the planes of the roof that a wall rises to or of the ceilings of a room; the arc
of a curved wall stays an arc. A GlobalId is the UUIDv5 of an element's id in the namespace of the house's `uuid`, so it is the same in
every export and state. Of a future state the model holds what it adds and, as it was, what it removes, each with its `Status`; an
opening that goes from a wall that the state moves is left out. The site has no coordinates, address or north, notes stay out, and a
size nobody has measured is not invented. The caller checks the spec first.
"""

import math
import re
import uuid
from itertools import pairwise
from typing import NamedTuple

from . import ceilings, furnishings, geometry, query, roofs, slabs, stairs, supports, units, walls
from .geometry import micro

MAGIC = b"ISO-10303-21;"
STRAIGHT_M = 0.0025  # a corner this near to the line past it: up to 2.1 mm IfcOpenShell, which many viewers use, left out windows there
MARGIN = 0.02  # metres an opening sticks out of each face of its wall: subtracting two faces in one place may leave a skin
_DIGITS = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz_$"
_FURNITURE = {"desk": "DESK", "table": "TABLE", "chair": "CHAIR", "seating": "SOFA", "bed": "BED", "shelving": "SHELF"}
_STATUS_SETS = {"walls": "Pset_WallCommon", "door": "Pset_DoorCommon", "window": "Pset_WindowCommon",
                "void": "Pset_OpeningElementCommon", "stairs": "Pset_StairCommon", "IfcStairFlight": "Pset_StairFlightCommon",
                "IfcSlab": "Pset_SlabCommon", "IfcFooting": "Pset_FootingCommon", "IfcColumn": "Pset_ColumnCommon",
                "IfcPile": "Pset_PileCommon", "IfcBeam": "Pset_BeamCommon", "IfcMember": "Pset_MemberCommon", "roofs": "Pset_RoofCommon",
                "ceilings": "Pset_CoveringCommon", "furnishings": "Pset_FurnitureTypeCommon"}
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


def _flat(blocks):
    """Blocks of a model (plan polygon, underside, top), their polygons as lines without arcs."""
    return [([(x, y, 0.0) for x, y in polygon], low, high) for polygon, low, high in blocks]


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


def _points(ring):
    """The points of a closed line, `[x, y, sweep to the next point]`, its arcs as short straight pieces."""
    out = []
    for p, q in geometry.sides(ring):
        steps = math.ceil(abs(p[2]) / math.pi * geometry.ARC_STEPS)
        out += [p[:2], *(_on_arc(p, q, p[2], k / steps) for k in range(1, steps))]
    return out


def _straightened(ring):
    """A closed line without its corners between sides that are nearly one line, as in a wall at an angle with its points in mm."""
    out, past = ring[:1], []
    for p, after in zip(ring[1:], ring[2:] + ring[:1], strict=True):
        past.append(p)
        if p[2] or out[-1][2] or any(geometry.point_gap(q, out[-1], after) > STRAIGHT_M for q in past):
            out.append(p)
            past = []
    return out


def _outline(pieces, half):
    """A wall as one closed line, `[x, y, sweep to the next point]`, or None where one line cannot be trusted to hold all of it: at a
    bend over the mitre limit, a stretch shorter than its bends need, or a line that meets itself (an arc tighter than half the wall)."""
    needs = [0.0, *(half * abs(geometry.bend(p.v, q.u)) for p, q in pairwise(pieces)), 0.0]
    short = any(p.length() < a + b for p, (a, b) in zip(pieces, pairwise(needs), strict=True))
    if short or max(needs) > half * math.sqrt(walls.MITRE ** 2 - 1):
        return None
    ring = _straightened(walls.outline(pieces, half))
    return None if geometry.polygon_problem(_points(ring)) else ring


def _gap(pieces, half):
    """The outline of an opening, a little deeper than its wall. An arc tighter than that has no inner face: it is cut to its centre."""
    reach, arc = half + MARGIN, pieces[0].arc
    if arc and arc[2] <= reach + 0.001:
        return [*walls.face(pieces, -math.copysign(reach, arc[4])), (*arc[:2], 0.0)]
    return walls.outline(pieces, reach)


class _File:
    def __init__(self, house, stays, new, gone, before):
        self.house, self.stays, self.new, self.gone, self.before = house, stays, new, gone, before
        self.elements, self.lines, self.seen, self.statuses = stays, [], {}, {}

    def among(self, eid):
        """The elements that one is in the house with, which the builders then read as `elements`: what goes, with the house as built."""
        self.elements = self.before if eid in self.gone else self.stays
        return self.elements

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
        return self.add("IfcAxis2Placement3D", self.add("IfcCartesianPoint", [micro(v) for v in (x, y, z)]), *(turn or (None, None)))

    def placement(self, parent, frame=_PLAN, z=0.0, within=_PLAN):
        """Where `frame` stands, `z` above the placement `parent`, whose own frame is `within`."""
        return self.add("IfcLocalPlacement", parent, self.axes(*within.local(frame.at), z, within.turned(frame.way)))

    def curve(self, frame, ring, closed=True):
        """A line on the plan, `[x, y, sweep to the next point]`, in a frame; None when nothing is left of it in micrometres."""
        found = [(tuple(map(micro, frame.local(p))), p) for p in ring]
        found = [f for f, after in zip(found, found[1:] + (found[:1] if closed else [(None, None)]), strict=True) if f[0] != after[0]]
        points, segments, run = [], [], [1]
        for i, (at, p) in enumerate(found):
            points.append(at)
            last = i == len(found) - 1
            if last and not closed:
                break
            q, here = found[(i + 1) % len(found)][1], len(points)
            if abs(math.dist(p[:2], q[:2]) * math.tan(p[2] / 4)) > 1e-5:  # else it is as good as straight
                points.append(tuple(map(micro, frame.local(_on_arc(p, q, p[2], 0.5)))))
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

    def above(self, frame, height):
        """All that is over a level or a slope (see `geometry.height`)."""
        at, slope = geometry.height(height, frame.at), height[1:] if isinstance(height, tuple) else (0.0, 0.0)
        x, y = frame.turned(slope)
        up, along = math.hypot(x, y, 1.0), math.hypot(x, 1.0)
        ways = [self.add("IfcDirection", way) for way in ((-x / up, -y / up, 1 / up), (1 / along, 0.0, x / along))]
        plane = self.add("IfcPlane", self.add("IfcAxis2Placement3D", self.add("IfcCartesianPoint", (0.0, 0.0, at)), *ways))
        return self.add("IfcHalfSpaceSolid", plane, _Raw(".F."))

    def body(self, frame, blocks):
        """Blocks of (outline or [outline, *holes], underside, top) as solids; one too small to see is left out. A top is a level, or a list
        of levels and slopes of which the lowest counts: with a slope among them every solid is pulled up past its top and cut off there."""
        out, sloping = [], any(isinstance(top, tuple) for *_, high in blocks if isinstance(high, list) for top in high)
        for rings, low, high in blocks:
            rings, tops = rings if isinstance(rings[0], list) else [rings], high if isinstance(high, list) else [high]
            high = 1.0 + min(max(geometry.height(top, p) for p in _points(rings[0])) for top in tops) if sloping else min(tops)
            low, high = micro(low), micro(high)
            outer, *inner = [self.curve(frame, ring) for ring in rings]
            if outer is None or high <= low:
                continue
            kind, holes = ("IfcArbitraryProfileDefWithVoids", [inner]) if inner else ("IfcArbitraryClosedProfileDef", [])
            profile = self.add(kind, _Raw(".AREA."), None, outer, *holes)
            out.append(self.add("IfcExtrudedAreaSolid", profile, self.axes(0.0, 0.0, low),
                                self.add("IfcDirection", (0.0, 0.0, 1.0)), high - low))
            for top in tops if sloping else ():
                out[-1] = self.add("IfcBooleanClippingResult", _Raw(".DIFFERENCE."), out[-1], self.above(frame, top))
        return "Body", "Clipping" if sloping else "SweptSolid", out

    def footprint(self, frame, rings):
        return "FootPrint", "Curve2D", [self.curve(frame, ring) for ring in rings]

    def faces(self, frame, faces, closed):
        """Flat faces, each a ring of (x, y, height), as one solid, or a sheet when they are not `closed`."""
        rings = [[tuple(map(micro, (*frame.local(p), p[2]))) for p in face] for face in faces]
        same = {}  # corners this near are one: each plane works out its own, and a side between them has no area
        for p in (p for ring in rings for p in ring):
            same.setdefault(p, next((q for q in same.values() if math.dist(p, q) < 3e-6), p))
        rings = [[p for p, q in geometry.sides([same[p] for p in ring]) if p != q] for ring in rings]
        number = {p: n for n, p in enumerate(dict.fromkeys(p for ring in rings for p in ring), 1)}
        return self.add("IfcPolygonalFaceSet", self.add("IfcCartesianPointList3D", list(number)), _Raw(".T." if closed else ".F."),
                        [self.add("IfcIndexedPolygonalFace", [number[p] for p in ring]) for ring in rings if len(ring) > 2], None)

    def relate(self, key, entity, one, many):
        """`one` holds or is given to `many`; an aggregate and what covers a room name the one first, every other relation last. Nothing
        for an empty `many`."""
        if many:
            self.root(key, entity, None, None, *((one, many) if entity in ("IfcRelAggregates", "IfcRelCoversSpaces") else (many, one)))

    def quantities(self, eid, element, name, sizes):
        """The known sizes of an element: (name, IfcQuantityLength, IfcQuantityArea or IfcQuantityVolume, value)."""
        found = [self.add(kind, label, None, None, value, None) for label, kind, value in sizes if value is not None]
        if found:
            self.relate(f"{eid}#quantities", "IfcRelDefinesByProperties",
                        self.root(f"{eid}#sizes", "IfcElementQuantity", name, None, None, found), [element])

    def layers(self, eid, item, element):
        """The `layers` of a wall or a slab as its material."""
        found = [self.add("IfcMaterialLayer", self.add("IfcMaterial", _label(layer["material"]), None, None),
                          units.size(layer, "thickness"), *[None] * 5) for layer in item.get("layers", [])]
        if found:
            self.relate(f"{eid}#material", "IfcRelAssociatesMaterial", self.add("IfcMaterialLayerSet", found, None, None), [element])

    def status(self, kind, eid, element):
        if eid in self.new or eid in self.gone:
            self.statuses.setdefault((_STATUS_SETS.get(kind, _OWN_SET), "NEW" if eid in self.new else "DEMOLISH"), []).append(element)

    def text(self, name):
        header = (f"FILE_DESCRIPTION(('ViewDefinition [DesignTransferView_V1.0]'),'2;1');\n"
                  f"FILE_NAME({text_value(name)},'1970-01-01T00:00:00',(''),(''),'tools.house ifc','tools.house ifc','');\n"
                  "FILE_SCHEMA(('IFC4'));\n")
        data = "".join(f"#{n}={line};\n" for n, line in enumerate(self.lines, 1))
        return f"{MAGIC.decode()}\nHEADER;\n{header}ENDSEC;\nDATA;\n{data}ENDSEC;\nEND-ISO-10303-21;\n"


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
    half its thickness), or None when the wall has no path."""
    form, sill, head = item["form"], float(units.size(item, "sill") or 0), float(units.size(item, "head"))
    at = shape = frame = None
    if place:
        parent, within, pieces, half = place
        pieces = walls.gap(item, pieces)
        if not pieces:
            raise IfcError(f"{oid}: too small to model")
        (ax, ay), (bx, by) = ends = pieces[0].a, pieces[-1].b
        frame = _Frame(ends[0], ((bx - ax) / math.dist(*ends), (by - ay) / math.dist(*ends)))
        at = out.placement(parent, frame, sill, within)
        shape = out.shape(oid, out.body(frame, [(_gap(pieces, half), 0.0, head - sill)]))
    void = out.root(oid if form == "passage" else f"{oid}#void", "IfcOpeningElement", _name(oid, item), None, None, at, shape, oid,
                    _Raw(".OPENING."))
    out.root(f"{oid}#voids", "IfcRelVoidsElement", None, None, wall, void)
    out.status("void", oid, void)
    if form == "passage":
        return None
    operation = None
    if "hinge" in item:  # a door opens toward its own +y, and is named for its hinges as seen that way
        operation = _Raw(f".SINGLE_SWING_{'LEFT' if (item['hinge'] == 'start') == (item['swing'] == 'left') else 'RIGHT'}.")
    if frame:
        turned = _Frame(ends[1], (-frame.way[0], -frame.way[1])) if item.get("swing") == "right" else frame
        at = out.placement(at, turned, 0.0, frame)
    found = out.root(oid, "IfcDoor" if form == "door" else "IfcWindow", _name(oid, item), None, None, at, None, oid, head - sill,
                     units.size(item, "width"), None, operation, None)
    out.root(f"{oid}#fills", "IfcRelFillsElement", None, None, void, found)
    out.status(form, oid, found)
    return found


def _solids(wall, pieces, half, high, cover):
    """A wall as its outline up to the roof; where the roof is not over all of it, or lower, up to its height, with blocks on top. Without
    one outline to trust it is all blocks."""
    ring, blocks = _outline(pieces, half), walls.blocks(wall, half, high, cover=cover)
    tops = list(dict.fromkeys(top for _, _, top in blocks))
    if ring and (tops == [high] or high not in tops):
        return [(ring, 0.0, tops)]
    blocks = [block for _, *block in walls.apart([(None, *block) for block in blocks])]  # they overlap at the bends
    if ring:
        blocks = [part for ground, low, top in blocks for part in geometry.filled(ground, [low, high], [top])]
    return [(ring, 0.0, [high])] * bool(ring) + [(polygon, 0.0 if isinstance(low, tuple) else low, [top])  # under a slope is wall too
                                                 for polygon, low, top in _flat(blocks)]


def _wall(out, eid, wall, openings, storey):
    """The wall and what fills its openings. A wall without a path keeps its sizes and has no place."""
    at = shape = length = place = None
    high, cover = units.size(wall, "height"), walls.cover(wall, out.elements)
    if "path" in wall:
        pieces, half = walls.line(wall)
        frame, blocks = _Frame(pieces[1].a, pieces[1].u), _solids(wall, pieces, half, float(high), cover)
        at, tops = out.placement(storey, frame), {top for *_, tops in blocks for top in tops}
        high = None if len(tops) > 1 or any(isinstance(top, tuple) for top in tops) else tops.pop()  # known where it is so all along
        axis = [(*p.a, p.sweep()) for p in pieces[1:-1]] + [(*pieces[-2].b, 0.0)]
        shape = out.shape(eid, ("Axis", "Curve2D", [out.curve(frame, axis, closed=False)]), out.body(frame, blocks))
        place = at, frame, pieces, half
        length = geometry.wall_length(wall)
    if walls.over(wall, out.elements) and not cover:  # it rises to a roof that is not measured yet
        high = None
    element = out.root(eid, "IfcWall", _name(eid, wall), None, None, at, shape, eid, None)
    out.quantities(eid, element, "Qto_WallBaseQuantities", [(name, "IfcQuantityLength", v) for name, v in (
        ("Length", length), ("Width", units.size(wall, "thickness")), ("Height", high))])
    out.layers(eid, wall, element)
    out.status("walls", eid, element)
    fills = [_opening(out, oid, item, element, place) for oid, item in openings]
    return [element, *(f for f in fills if f)]


def _below(rings, found, tops):
    """A room up to its ceilings, `found` as `ceilings.heights` gives them, as blocks for `body`: its whole outline when everywhere the
    lowest of all their planes is the one that counts."""
    if all(geometry.height(high, p) < geometry.height(top, p) + 1e-6 for piece, high in found for p in piece for top in tops):
        return [(rings, 0.0, tops)]
    return [(polygon, low, [top]) for piece, high in found for polygon, low, top in _flat(geometry.filled(piece, [0.0], [high]))]


def _room(out, eid, room, storey):
    """(the space, its placement). Without a height, or under a ceiling that is not measured, it is its outline on the floor."""
    at, shape, area, height = out.placement(storey), None, None, units.size(room, "height")
    over = ceilings.of(eid, out.elements)
    if over and not ceilings.measured(room, over):
        height = None
    if "area" in room:
        area = units.to_si(room["area"], "area")
    if "outline" in room:
        rings = geometry.room_rings(room)
        area = geometry.net_area(rings)
        found = ceilings.heights(geometry.convex(rings), eid, out.elements) if ceilings.measured(room, over) else []
        rings = [[(float(x), float(y), 0.0) for x, y in ring] for ring in rings]
        tops = list(dict.fromkeys(high for _, high in found)) or [height or math.inf]
        shape = out.shape(eid, out.footprint(_PLAN, rings) if math.inf in tops else out.body(_PLAN, _below(rings, found, tops)))
        height = None if len(tops) > 1 or isinstance(tops[0], tuple) or math.inf in tops else tops[0]  # known where it is so all over
    space = out.root(eid, "IfcSpace", eid, None, None, at, shape, _name(eid, room), _Raw(".ELEMENT."), None, None)
    out.quantities(eid, space, "Qto_SpaceBaseQuantities", (
        ("Height", "IfcQuantityLength", height), ("NetFloorArea", "IfcQuantityArea", area),
        ("NetVolume", "IfcQuantityVolume", ceilings.volume(eid, out.elements))))
    out.status("rooms", eid, space)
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
        shape = out.shape(eid, out.body(frame, _flat(steps))) if steps else None  # a lone riser has no tread
        parts.append(out.root(f"{eid}#{key}", entity, f"{eid} {key}", None, None, out.placement(at), shape, eid, *more))
        out.status(entity, eid, parts[-1])

    for n, risers in enumerate(flights, 1):
        if risers:
            going = next(goings) if risers > 1 else None
            part(f"flight {n}", "IfcStairFlight", [next(blocks) for _ in range(risers - 1)], risers, risers - 1, rise, going, None)
        if n < len(flights):
            part(f"landing {n}", "IfcSlab", [next(blocks)], _Raw(".LANDING."))
    out.relate(f"{eid}#parts", "IfcRelAggregates", stair, parts)
    out.status("stairs", eid, stair)
    return stair


def _hung(out, eid, frame, item, blocks, up):
    """The blocks of a roof or a ceiling, each as flat faces; without a thickness their upper (`up`) or under sides as one sheet."""
    found = [[[(*p, geometry.height(high, p)) for p in ground] for high in block] for ground, *block in blocks]
    if "thickness" in item:
        solids = [out.faces(frame, geometry.shell(under, over), closed=True) for under, over in found]
    else:
        solids = [out.faces(frame, [over[::-1] if up else under for under, over in found], closed=False)] if found else []
    return out.shape(eid, ("Body", "Tessellation", solids)) if solids else None


def _roof(out, eid, item, storey):
    frame = _Frame(tuple(map(float, geometry.point(item["outline"][0])))) if "outline" in item else _PLAN
    shape = _hung(out, eid, frame, item, roofs.blocks(item, 0.0), up=True)
    roof = out.root(eid, "IfcRoof", _name(eid, item), None, None, out.placement(storey, frame), shape, eid,
                    _Raw(f".{item['form'].upper()}_ROOF."))
    out.quantities(eid, roof, "Qto_RoofBaseQuantities", [("NetArea", "IfcQuantityArea", roofs.derived(item).get("area"))])
    out.status("roofs", eid, roof)
    return roof


def _slab(out, eid, item, storey):
    """The outline less its holes, down from the upper face; that outline alone without a thickness or a footing's `top`."""
    shape, known, (under, top) = None, slabs.derived(item), slabs.heights(item)
    if "outline" in item:
        rings = [[(float(x), float(y), 0.0) for x, y in ring] for ring in geometry.room_rings(item)]
        shape = out.shape(eid, out.footprint(_PLAN, rings) if under is None else out.body(_PLAN, [(rings, under - top, 0.0)]))
    form = {"ground": "BASESLAB", "floor": "FLOOR"}.get(item.get("form"), "NOTDEFINED")
    entity, thickness = "IfcFooting" if item.get("form") == "footing" else "IfcSlab", units.size(item, "thickness")
    slab = out.root(eid, entity, _name(eid, item), None, None, out.placement(storey, z=top or 0), shape, eid, _Raw(f".{form}."))
    sizes = [("NetVolume", "IfcQuantityVolume", known.get("volume"))]
    if entity == "IfcFooting":
        sizes.insert(0, ("Height", "IfcQuantityLength", thickness))
    else:  # the standard calls the thickness of a slab its width
        sizes[:0] = [("Width", "IfcQuantityLength", thickness), ("NetArea", "IfcQuantityArea", known.get("area"))]
    out.quantities(eid, slab, f"Qto_{entity[3:]}BaseQuantities", sizes)
    out.layers(eid, item, slab)
    out.status(entity, eid, slab)
    return slab


def _support(out, eid, elements, storey):
    """A post, a pile or a brace, or a beam with all of its row as solids of one element; without a shape while a size is missing."""
    kind, item, *_ = elements[eid]
    known, volume, shape = supports.derived(eid, elements), None, None
    if kind == "braces":
        entity, form = "IfcMember", "BRACE"
        if faces := supports.faces(eid, elements):
            shape = out.shape(eid, ("Body", "Tessellation", [out.faces(_PLAN, faces, closed=True)]))
            volume = geometry.area(supports.section(item)) * known["length"]
    else:
        entity = "IfcBeam" if kind == "beams" else "IfcPile" if item.get("form") == "pile" else "IfcColumn"
        form = "NOTDEFINED" if entity == "IfcPile" else "COLUMN" if kind == "posts" else "JOIST" if "count" in item else "BEAM"
        if blocks := supports.blocks(eid, elements):
            shape = out.shape(eid, out.body(_PLAN, _flat(blocks)))
            volume = sum(geometry.area(ring) * (high - low) for ring, low, high in blocks)
    support = out.root(eid, entity, _name(eid, item), None, None, out.placement(storey), shape, eid, _Raw(f".{form}."),
                       *([None] if entity == "IfcPile" else []))
    out.quantities(eid, support, f"Qto_{entity[3:]}BaseQuantities", [
        ("Length", "IfcQuantityLength", known.get("length")), ("NetVolume", "IfcQuantityVolume", volume)])
    if "material" in item:
        out.relate(f"{eid}#material", "IfcRelAssociatesMaterial", out.add("IfcMaterial", _label(item["material"]), None, None), [support])
    out.status(entity, eid, support)
    return support


def _ceiling(out, eid, item, room, at):
    shape = _hung(out, eid, _PLAN, item, ceilings.blocks(item, room, 0.0), up=False)
    ceiling = out.root(eid, "IfcCovering", _name(eid, item), None, None, out.placement(at), shape, eid, _Raw(".CEILING."))
    out.quantities(eid, ceiling, "Qto_CoveringBaseQuantities", (
        ("Width", "IfcQuantityLength", units.size(item, "thickness")),
        ("NetArea", "IfcQuantityArea", ceilings.derived(item, room).get("area"))))
    out.status("ceilings", eid, ceiling)
    return ceiling


def _furnishing(out, eid, item, elements, floor):
    """A piece as the few boxes of the glTF model: its footprint without a height, a place only when more is unknown."""
    (x, y), turn = geometry.point(item["at"]), math.radians(geometry.rotation(item))
    low, high = furnishings.base(item, elements), furnishings.size(item, elements, "height")
    outline, shape = furnishings.local_shape(item, elements), None
    if outline and low is not None and high is None:
        shape = out.shape(eid, out.footprint(_PLAN, [[(*p, 0.0) for p in outline]]))
    elif outline and low is not None:
        shape = out.shape(eid, out.body(_PLAN, _flat(furnishings.model(item, outline, high))))
    at = out.placement(floor, _Frame((float(x), float(y)), (math.cos(turn), math.sin(turn))), low or 0.0)
    piece = out.root(eid, "IfcFurniture", _name(eid, item), None, item["form"], at, shape, eid,
                     _Raw(f".{_FURNITURE.get(item['form'], 'USERDEFINED')}."))
    out.status("furnishings", eid, piece)
    return piece


def render(house_dir, kinds, state=None):
    """The .ifc as bytes; `state` names the future state `house_dir` holds."""
    house, stays, (new, gone) = query.meta(house_dir), query.plain_index(house_dir, kinds), query.changes(house_dir, kinds)
    elements = dict(sorted({**gone, **stays}.items()))
    out = _File(house["uuid"], stays, new, gone, getattr(house_dir, "before", {}))

    def fits(oid, wid):
        return oid not in gone or all(out.before[wid][1].get(key) == elements[wid][1].get(key) for key in ("path", "bulges", "thickness"))

    project, ground = _project(out, house, state), out.placement(None)
    site = out.root("site", "IfcSite", "Site", None, None, ground, None, None, _Raw(".ELEMENT."), *[None] * 5)
    out.relate("project#parts", "IfcRelAggregates", project, [site])
    buildings = []
    for bid, building in query.of(elements, "buildings"):
        base, storeys = out.placement(ground), []
        for lid, level in sorted(query.of(elements, "levels", building=bid), key=lambda found: units.size(found[1], "elevation")):
            high, spaces, holds = units.size(level, "elevation"), [], []
            floor = out.placement(base, z=high)
            for rid, room in query.of(elements, "rooms", level=lid):
                out.among(rid)
                space, at = _room(out, rid, room, floor)
                spaces.append(space)
                above = [_ceiling(out, eid, item, out.among(eid)[rid][1], at) for eid, item in query.of(elements, "ceilings", room=rid)]
                out.relate(f"{rid}#covers", "IfcRelCoversSpaces", space, above)
                out.relate(f"{rid}#holds", "IfcRelContainedInSpatialStructure", space, above + [
                    _furnishing(out, eid, item, out.among(eid), at) for eid, item in query.of(elements, "furnishings", room=rid)])
            for wid, wall in query.of(elements, "walls", level=lid):
                out.among(wid)
                openings = [(oid, item) for oid, item in query.of(elements, "openings", wall=wid) if fits(oid, wid)]
                holds += _wall(out, wid, wall, openings, floor)
            holds += [_stair(out, sid, item, out.among(sid), floor) for sid, item in query.of(elements, "stairs", level=lid)]
            holds += [_roof(out, rid, item, floor) for rid, item in query.of(elements, "roofs", level=lid)]
            holds += [_slab(out, sid, item, floor) for sid, item in query.of(elements, "slabs", level=lid)]
            holds += [_support(out, sid, out.among(sid), floor)
                      for kind in supports.SIZES for sid, _ in query.of(elements, kind, level=lid)]
            storeys.append(out.root(lid, "IfcBuildingStorey", lid, None, None, floor, None, _name(lid, level), _Raw(".ELEMENT."), high))
            out.relate(f"{lid}#rooms", "IfcRelAggregates", storeys[-1], spaces)
            out.relate(f"{lid}#holds", "IfcRelContainedInSpatialStructure", storeys[-1], holds)
            out.status("levels", lid, storeys[-1])
        buildings.append(out.root(bid, "IfcBuilding", bid, None, None, base, None, _name(bid, building), _Raw(".ELEMENT."), *[None] * 3))
        out.relate(f"{bid}#levels", "IfcRelAggregates", buildings[-1], storeys)
        out.status("buildings", bid, buildings[-1])
    out.relate("site#parts", "IfcRelAggregates", site, buildings)
    for (name, status), given_to in sorted(out.statuses.items()):
        value = out.add("IfcPropertyEnumeratedValue", "Status", None, [_Raw(f"IFCLABEL('{status}')")], None)
        given = out.root(f"{name}#{status}#set", "IfcPropertySet", name, None, [value])
        out.relate(f"{name}#{status}", "IfcRelDefinesByProperties", given, given_to)
    return out.text(f"{house['id']}{'_' + state if state else ''}.ifc").encode("ascii")
