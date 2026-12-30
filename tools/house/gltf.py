"""`python3 -m tools.house gltf`: the plain spec as a self-contained, deterministic glTF 2.0 binary (.glb).

Plan `(x, y, height)` becomes glTF `(x, height, y)` in metres (Y up). The plan's y runs down the page, so this keeps the model the way it
is drawn, not mirrored. Each level is a node at its elevation; under it one node per room, slab, post, beam, brace, wall, opening, stair,
roof, ceiling and furnishing, named by element id, so a renderer can swap a better model in: a piece's mesh is in its own frame (origin at
the centre of its footprint at the underside, front toward +Z), an opening's node runs +X along its wall from the middle of its sill. Names,
notes and other free text stay out. The model is the house as it will stand: what is to be demolished keeps its node but has no mesh and
cuts nothing. A size nobody has measured is not invented. The caller checks the spec first.
"""

import json
import math
import struct
from itertools import pairwise

from . import ceilings, furnishings, geometry, phase, query, roofs, slabs, stairs, supports, units, walls
from .geometry import micro

MATERIALS = ("wall", "floor", "furniture", "roof", "slab", "support")
_COLOURS = ((0.85, 0.83, 0.79), (0.55, 0.45, 0.33), (0.30, 0.42, 0.55), (0.36, 0.22, 0.19), (0.62, 0.62, 0.60), (0.66, 0.50, 0.30))
WALL, FLOOR, FURNITURE, ROOF, SLAB, SUPPORT = range(6)
FOOTPRINT_LIFT = 0.001  # a piece of unknown height is its footprint only, just above what it stands on
FLOOR_LIFT = 0.0005  # a room's floor lies this much higher on a level where the top of a slab or a wall is level with it
NUDGE = (0.0001, -0.001, 0.0002)  # a ceiling is drawn this much aside and low, out of the faces of a floor, a roof or a wall in one plane
_FLOAT, _TRIANGLES, _ARRAY_BUFFER = 5126, 4, 34962


class GltfError(ValueError):
    pass


def _si(text):
    return float(units.to_si(text, "length"))


def _meets(a, b, c, d):
    """True when the segments ab and cd share any point (touching counts)."""
    d1, d2, d3, d4 = geometry.cross(c, d, a), geometry.cross(c, d, b), geometry.cross(a, b, c), geometry.cross(a, b, d)
    if ((d1 > 1e-12 and d2 < -1e-12) or (d1 < -1e-12 and d2 > 1e-12)) and ((d3 > 1e-12 and d4 < -1e-12) or (d3 < -1e-12 and d4 > 1e-12)):
        return True
    return any(abs(near) <= 1e-12 and min(p[0], q[0]) - 1e-12 <= r[0] <= max(p[0], q[0]) + 1e-12
               and min(p[1], q[1]) - 1e-12 <= r[1] <= max(p[1], q[1]) + 1e-12
               for p, q, r, near in ((c, d, a, d1), (c, d, b, d2), (a, b, c, d3), (a, b, d, d4)))


def _opens_onto(before, at, after, toward):
    """True when `toward` lies strictly inside the room's side (the left) of the corner before -> at -> after."""
    left_of_in, left_of_out = geometry.cross(before, at, toward), geometry.cross(at, after, toward)
    if geometry.cross(before, at, after) > 1e-12:  # a convex corner: both
        return left_of_in > 1e-12 and left_of_out > 1e-12
    return left_of_in > 1e-12 or left_of_out > 1e-12  # a reflex or straight one: either


def _bridged(outline, holes):
    """A positive outline cut open along a bridge to each hole (the two bridge vertices repeat), or None when no bridge is clear.

    Each hole, the rightmost first, is joined to the polygon so far at its nearest pair of vertices whose bridge crosses no
    edge and runs through the room itself."""
    ring = list(outline)
    rest = sorted((geometry.positive(h)[::-1] for h in holes), key=lambda h: -max(x for x, _ in h))
    while rest:
        hole = rest.pop(0)
        edges = [e for shape in (ring, hole, *rest) for e in geometry.sides(shape)]
        for _, i, j in sorted((math.dist(p, q), i, j) for i, p in enumerate(hole) for j, q in enumerate(ring)):
            p, q = hole[i], ring[j]
            mid = ((p[0] + q[0]) / 2, (p[1] + q[1]) / 2)
            if (_opens_onto(ring[j - 1], q, ring[(j + 1) % len(ring)], p)  # this copy of q, not another one of it
                    and _opens_onto(hole[i - 1], p, hole[(i + 1) % len(hole)], q)
                    and not any(_meets(p, q, a, b) for a, b in edges if p not in (a, b) and q not in (a, b))
                    and geometry.within(mid, ring) and not any(geometry.within(mid, h) for h in (hole, *rest))):
                ring = ring[:j + 1] + hole[i:] + hole[:i + 1] + ring[j:]
                break
        else:
            return None
    return ring


class _Mesh:
    """Triangles with one normal per face; points are (x, height, y), so a positive plan polygon faces down as listed."""

    def __init__(self, name):
        self.name, self.positions, self.normals = name, [], []

    def triangle(self, a, b, c):
        u, v = [q - p for p, q in zip(a, b, strict=True)], [q - p for p, q in zip(a, c, strict=True)]
        normal = (u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2], u[0] * v[1] - u[1] * v[0])
        size = math.hypot(*normal)
        if size:
            self.positions += [a, b, c]
            self.normals += [tuple(micro(n / size) for n in normal)] * 3

    def cap(self, poly, height, up, holes=()):
        if holes:
            poly = _bridged(poly, holes)
            if poly is None:
                raise GltfError(f"{self.name}: its holes cannot be joined to its outline to model it")
        found = geometry.triangles(poly)
        if found is None:
            raise GltfError(f"{self.name}: its outline is too fine to model")
        for i, j, k in found:
            a, b, c = ((micro(poly[n][0]), micro(geometry.height(height, poly[n])), micro(poly[n][1])) for n in (i, j, k))
            self.triangle(a, c, b) if up else self.triangle(a, b, c)

    def prism(self, poly, low, high):
        """A plan polygon (either direction) filled from height `low` to `high` (see `geometry.height`), faces outward."""
        poly = geometry.positive([(micro(x), micro(y)) for x, y in poly])
        self.cap(poly, high, up=True)
        self.cap(poly, low, up=False)
        edges = [((x, micro(geometry.height(low, (x, y))), y), (x, micro(geometry.height(high, (x, y))), y)) for x, y in poly]
        for (p, over_p), (q, over_q) in geometry.sides(edges):
            self.triangle(p, over_p, over_q)
            self.triangle(p, over_q, q)

    def shell(self, faces):
        """Flat convex faces of (x, y, height), listed as those of `geometry.shell`."""
        for face in faces:
            first, *rest = ((micro(x), micro(high), micro(y)) for x, y, high in face)
            for a, b in pairwise(rest):
                self.triangle(first, a, b)

    def prisms(self, blocks):
        for block in blocks:
            self.prism(*block)


def _hung(mesh, item, blocks, up):
    """The blocks of a roof or a ceiling; without a thickness only the faces seen from above (`up`) or below."""
    for ground, low, high in blocks:
        mesh.prism(ground, low, high) if "thickness" in item else mesh.cap(ground, high if up else low, up)


def _yaw(clockwise):
    """A turn clockwise as drawn, as a quaternion about +Y."""
    half = math.radians(clockwise) / 2
    return [0.0, round(-math.sin(half), 9) + 0.0, 0.0, round(math.cos(half), 9)]


def _opening_node(item, wall):
    """Where the middle of the sill is, and which way the wall runs there: on an arc, along the chord between the jambs."""
    extras = {k: item[k] for k in ("form", "hinge", "swing") if k in item}
    if "path" not in wall:
        return {"extras": {**extras, "unmeasured": ["position"]}}
    pieces, sill = walls.line(wall)[0], _si(item.get("sill", "0 m"))
    low, high = walls.span(item, pieces)
    (x, y), (ax, ay), (bx, by) = (walls.between(pieces, at, at)[0].a for at in ((low + high) / 2, low, high))
    return {"translation": [micro(x), micro(sill), micro(y)], "rotation": _yaw(math.degrees(math.atan2(by - ay, bx - ax))),
            "extras": {**extras, "width": micro(_si(item["width"])), "height": micro(_si(item["head"]) - sill)}}


def _furnishing_node(item, elements):
    """(node fields, mesh in the piece's own frame or None)."""
    x, y = map(micro, geometry.point(item["at"]))
    base = furnishings.base(item, elements)
    shape = furnishings.local_shape(item, elements)
    high = furnishings.size(item, elements, "height")
    missing = [k for k in ("width", "depth") if shape is None and furnishings.size(item, elements, k) is None]
    missing += [k for k, v in (("height", high), ("base", base)) if v is None]
    node = {"translation": [x, micro(base or 0.0), y], "rotation": _yaw(furnishings.degrees(item)),
            "extras": {"form": item["form"], **({"unmeasured": missing} if missing else {})}}
    if shape is None or base is None:
        return node, None
    mesh = _Mesh(item["id"])
    if high is None:
        mesh.cap(geometry.positive([(micro(x), micro(y)) for x, y in shape]), FOOTPRINT_LIFT, up=True)
    else:
        mesh.prisms(furnishings.model(item, shape, high))
    return node, mesh


class _Document:
    def __init__(self):
        self.nodes, self.meshes, self.accessors, self.views, self.data = [], [], [], [], bytearray()

    def _accessor(self, vectors):
        packed = b"".join(struct.pack("<3f", *v) for v in vectors)
        stored = list(struct.iter_unpack("<3f", packed))
        self.views.append({"buffer": 0, "byteOffset": len(self.data), "byteLength": len(packed), "target": _ARRAY_BUFFER})
        self.accessors.append({"bufferView": len(self.views) - 1, "componentType": _FLOAT, "count": len(stored), "type": "VEC3",
                               "min": [min(v[i] for v in stored) for i in range(3)],
                               "max": [max(v[i] for v in stored) for i in range(3)]})
        self.data += packed
        return len(self.accessors) - 1

    def node(self, name, fields, mesh=None, material=None):
        node = {"name": name, **fields}
        if mesh:
            if not mesh.positions:
                raise GltfError(f"{name}: too small to model (under a micrometre)")
            attributes = {"POSITION": self._accessor(mesh.positions), "NORMAL": self._accessor(mesh.normals)}
            self.meshes.append({"name": name, "primitives": [{"attributes": attributes, "material": material, "mode": _TRIANGLES}]})
            node["mesh"] = len(self.meshes) - 1
        self.nodes.append(node)
        return len(self.nodes) - 1

    def glb(self, roots, extras):
        drawn = [m["primitives"][0] for m in self.meshes]
        shown = sorted({WALL, FLOOR, FURNITURE, *(d["material"] for d in drawn)})  # the others only where there is one
        for d in drawn:
            d["material"] = shown.index(d["material"])
        doc = {"asset": {"version": "2.0", "generator": "tools.house gltf"}, "scene": 0,
               "scenes": [{"nodes": roots, "extras": extras}], "nodes": self.nodes, "meshes": self.meshes,
               "materials": [{"name": MATERIALS[n], "pbrMetallicRoughness": {"baseColorFactor": [*_COLOURS[n], 1.0], "metallicFactor": 0.0,
                                                                             "roughnessFactor": 0.9}} for n in shown],
               "accessors": self.accessors, "bufferViews": self.views, "buffers": [{"byteLength": len(self.data)}]}
        text = json.dumps(doc, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False).encode("ascii")
        text += b" " * (-len(text) % 4)
        data = bytes(self.data)  # whole floats, so already a multiple of four
        return b"".join((struct.pack("<4sII", b"glTF", 2, 28 + len(text) + len(data)),
                         struct.pack("<I4s", len(text), b"JSON"), text, struct.pack("<I4s", len(data), b"BIN\0"), data))


def _anchored(item, key, mesh, **extras):
    """(a node at the first point of the item's `key`, the mesh in its frame)."""
    x, y = map(micro, geometry.point(item[key][0]))
    mesh.positions = [(micro(px - x), h, micro(py - y)) for px, h, py in mesh.positions]
    return {"translation": [x, 0.0, y], "extras": extras}, mesh


def _room_node(eid, room, lift):
    if "outline" not in room:
        return {}, None
    outline, *holes = [[(micro(x), micro(y)) for x, y in ring] for ring in geometry.room_rings(room)]
    mesh = _Mesh(eid)
    mesh.cap(geometry.positive(outline), lift, up=True, holes=holes)
    return _anchored(room, "outline", mesh)


def _slab_blocks(building, elements):
    """The blocks of every slab of a building that stays, (id, plan polygon, underside, top) in heights of the house; one gives way to
    those before it. What stands in another building may be drawn in another frame, so it never gives way."""
    out = []
    for eid, item in sorted(query.of(elements, "slabs"), key=lambda found: found[1].get("form") == "footing"):  # it gives way
        if elements[item["level"]][1]["building"] == building and not slabs.unmeasured(item) and phase.status(item, elements) != "demolish":
            low, high = (float(units.size(elements[item["level"]][1], "elevation") + at) for at in slabs.heights(item))
            out += walls.outside([(eid, piece, low, high) for piece in geometry.convex(geometry.room_rings(item))], out)
    return out


def _wall_blocks(level, elements, solid):
    """The blocks of every wall of a level that stays, no two in one place and none in the blocks of `solid`: id -> blocks. One that lies
    wholly inside others has none."""
    found = {}
    for eid, wall in query.of(elements, "walls", level=level):
        if "path" in wall and phase.status(wall, elements) != "demolish":
            openings = [o for _, o in query.of(elements, "openings", wall=eid) if phase.status(o, elements) != "demolish"]
            found[eid] = walls.blocks(wall, _si(wall["thickness"]) / 2, _si(wall["height"]), openings, walls.cover(wall, elements))
    out = {eid: [] for eid in found}
    for eid, *block in walls.outside(walls.apart([(eid, *block) for eid, blocks in found.items() for block in blocks]), solid):
        out[eid].append(block)
    return {eid: blocks or (None if found[eid] else []) for eid, blocks in out.items()}


def _wall_node(eid, wall, blocks, elements):
    if "path" not in wall:
        return {}, None
    mesh = _Mesh(eid)
    mesh.prisms(blocks or [])
    unknown = walls.over(wall, elements) and not walls.cover(wall, elements)
    node, mesh = _anchored(wall, "path", mesh, **({"unmeasured": ["up_to"]} if unknown else {}))
    return node, None if blocks is None else mesh


def _slab_node(eid, item, blocks):
    extras = {k: v for k, v in (("form", item.get("form")), ("unmeasured", slabs.unmeasured(item))) if v}
    if "outline" not in item:
        return {"extras": extras}, None
    mesh = _Mesh(eid)
    mesh.prisms(blocks)
    node, mesh = _anchored(item, "outline", mesh, **extras)
    return node, mesh if blocks else None


def _support_node(eid, elements):
    """A post, a brace, or a beam with all of its row in one mesh."""
    kind, item, *_ = elements[eid]
    mesh, missing = _Mesh(eid), supports.unmeasured(kind, item)
    find, draw = (supports.faces, mesh.shell) if kind == "braces" else (supports.blocks, mesh.prisms)
    extras, key = {"unmeasured": missing} if missing else {}, "at" if kind == "posts" else "path"
    if key not in item:
        return {"extras": extras}, None
    draw(solid := find(eid, elements))
    node, mesh = _anchored({key: [item[key]] if kind == "posts" else item[key]}, key, mesh, **extras)
    return node, mesh if solid else None


def _stair_node(eid, item, elements, solid):
    mesh, blocks = _Mesh(eid), walls.outside([(eid, *step) for step in stairs.steps(item, elements)], solid)
    mesh.prisms(block for _, *block in blocks)
    node, mesh = _anchored(item, "path", mesh)
    return node, mesh if blocks else None


def _roof_node(eid, item, elements):
    mesh, missing = _Mesh(eid), roofs.unmeasured(item)
    extras = {"form": item["form"], **({"unmeasured": missing} if missing else {})}
    if "outline" in missing:
        return {"extras": extras}, None
    blocks = roofs.blocks(item, FOOTPRINT_LIFT if query.of(elements, "walls", up_to=eid) else 0.0)  # off the walls that end in it
    _hung(mesh, item, blocks, up=True)
    node, mesh = _anchored(item, "outline", mesh, **extras)
    return node, mesh if blocks else None


def _ceiling_blocks(rooms, elements):
    """The blocks of every ceiling of the rooms that stays, (id, plan polygon, underside, top), no two in one place."""
    return walls.apart([(eid, *block) for rid, room in rooms for eid, item in query.of(elements, "ceilings", room=rid)
                        if phase.status(item, elements) != "demolish" for block in ceilings.blocks(item, room, 0.001)])


def _ceiling_node(eid, item, room, blocks):
    """A ceiling as its solid, without a thickness as a face seen from below only."""
    mesh, missing = _Mesh(eid), ceilings.unmeasured(item, room)
    extras = {"form": item["form"], **({"unmeasured": missing} if missing else {})}
    if "outline" in missing:
        return {"extras": extras}, None
    _hung(mesh, item, blocks, up=False)
    node, mesh = _anchored(ceilings.as_roof(item, room), "outline", mesh, **extras)
    node["translation"] = [micro(at + by) for at, by in zip(node["translation"], NUDGE, strict=True)]
    return node, mesh if blocks else None


def _build(house_dir, kinds, state):
    elements, out, roots = query.plain_index(house_dir, kinds), _Document(), []
    solid = {building: _slab_blocks(building, elements) for building, _ in query.of(elements, "buildings")}
    tops = [high for blocks in solid.values() for *_, high in blocks]
    tops += [_si(elements[wall["level"]][1]["elevation"]) + _si(wall["height"]) for _, wall in query.of(elements, "walls")
             if "path" in wall and phase.status(wall, elements) != "demolish"]

    def add(eid, node, mesh=None, material=None):
        kind, item, _ = elements[eid]
        extras, status = {**node.get("extras", {}), "kind": kind}, phase.status(item, elements)
        if status in ("new", "demolish"):
            extras["status"] = status
        return out.node(eid, {**node, "extras": extras}, None if status == "demolish" else mesh, material)

    for level, data in query.of(elements, "levels"):
        at = _si(data["elevation"])
        here = [(eid, ground, low - at, high - at) for eid, ground, low, high in solid[data["building"]]]
        rooms, blocks = query.of(elements, "rooms", level=level), _wall_blocks(level, elements, here)
        lift = FLOOR_LIFT if any(abs(top - at) < 1e-5 for top in tops) else 0.0
        children = [add(eid, *_room_node(eid, room, lift), FLOOR) for eid, room in rooms]
        children += [add(eid, *_slab_node(eid, item, [block for own, *block in here if own == eid]), SLAB)
                     for eid, item in query.of(elements, "slabs", level=level)]
        children += [add(eid, *_support_node(eid, elements), SUPPORT)
                     for kind in supports.SIZES for eid, _ in query.of(elements, kind, level=level)]
        for eid, wall in query.of(elements, "walls", level=level):
            children.append(add(eid, *_wall_node(eid, wall, blocks.get(eid, []), elements), WALL))
            children += [add(oid, _opening_node(opening, wall)) for oid, opening in query.of(elements, "openings", wall=eid)]
        children += [add(eid, *_stair_node(eid, item, elements, here), FLOOR) for eid, item in query.of(elements, "stairs", level=level)]
        children += [add(eid, *_roof_node(eid, item, elements), ROOF) for eid, item in query.of(elements, "roofs", level=level)]
        hung = _ceiling_blocks(rooms, elements)
        children += [add(eid, *_ceiling_node(eid, item, room, [block for own, *block in hung if own == eid]), WALL)
                     for rid, room in rooms for eid, item in query.of(elements, "ceilings", room=rid)]
        children += [add(eid, *_furnishing_node(item, elements), FURNITURE)
                     for eid, item in query.of(elements, "furnishings") if item["room"] in dict(rooms)]
        roots.append(add(level, {"translation": [0.0, micro(at), 0.0], **({"children": children} if children else {})}))
    if not out.meshes:
        raise GltfError("nothing to draw: nothing that stays has enough sizes for a shape")
    return out.glb(roots, {"state": state} if state else {})


def render(house_dir, kinds, state=None):
    """The .glb as bytes; `state` names the future state `house_dir` holds."""
    try:
        return _build(house_dir, kinds, state)
    except OverflowError:
        raise GltfError("a size is too large for a glTF number") from None
