"""`python3 -m tools.house gltf`: the plain spec as a self-contained, deterministic glTF 2.0 binary (.glb).

Plan `(x, y, height)` becomes glTF `(x, height, y)` in metres (Y up). The plan's y runs down the page, so this keeps the
model the way it is drawn, not mirrored. Each level is a node at its elevation; under it one node per room, wall, opening, stair, roof and
furnishing, named by element id, so a renderer can swap a better model in: a piece's mesh is in its own frame (origin at the
centre of its footprint at the underside, front toward +Z), an opening's node runs +X along its wall from the middle of its
sill. Names, notes and other free text stay out. The model is the house as it will stand: what is to be demolished keeps its node
but has no mesh and cuts nothing. A size nobody has measured is not invented. The caller checks the spec first.
"""

import json
import math
import struct

from . import furnishings, geometry, phase, query, roofs, stairs, units, walls
from .geometry import micro

MATERIALS = ("wall", "floor", "furniture", "roof")
_COLOURS = ((0.85, 0.83, 0.79), (0.55, 0.45, 0.33), (0.30, 0.42, 0.55), (0.36, 0.22, 0.19))
WALL, FLOOR, FURNITURE, ROOF = range(4)
FOOTPRINT_LIFT = 0.001  # a piece of unknown height is its footprint only, just above what it stands on
_FLOAT, _TRIANGLES, _ARRAY_BUFFER = 5126, 4, 34962


class GltfError(ValueError):
    pass


def _si(text):
    return float(units.to_si(text, "length"))


def _xy(value, least, what):
    return [(float(x), float(y)) for x, y in geometry.points(value, least, what)]


def _triangulate(poly):
    """Index triples of a simple polygon with a positive shoelace area, each of positive area too (ear clipping), or None."""
    left, out = list(range(len(poly))), []
    while len(left) > 2:
        for n, b in enumerate(left):
            a, c = left[n - 1], left[(n + 1) % len(left)]
            corners = poly[a], poly[b], poly[c]
            if geometry.cross(*corners) > 1e-12 and not any(
                    all(geometry.cross(corners[i - 1], corners[i], poly[p]) >= -1e-12 for i in range(3))
                    for p in left if p not in (a, b, c) and poly[p] not in corners):  # a bridge repeats vertices
                out.append((a, b, c))
                del left[n]
                break
        else:  # no ear: a vertex on a straight stretch adds no area
            for n, b in enumerate(left):
                if abs(geometry.cross(poly[left[n - 1]], poly[b], poly[left[(n + 1) % len(left)]])) <= 1e-12:
                    del left[n]
                    break
            else:
                return None
    return out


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
        found = _triangulate(poly)
        if found is None:
            raise GltfError(f"{self.name}: its outline is too fine to model")
        for i, j, k in found:
            a, b, c = ((micro(poly[n][0]), micro(height), micro(poly[n][1])) for n in (i, j, k))
            self.triangle(a, c, b) if up else self.triangle(a, b, c)

    def prism(self, poly, low, high):
        """A plan polygon (either direction) filled from height `low` to `high`, faces outward."""
        poly = geometry.positive([(micro(x), micro(y)) for x, y in poly])
        low, high = micro(low), micro(high)
        self.cap(poly, high, up=True)
        self.cap(poly, low, up=False)
        for (px, py), (qx, qy) in geometry.sides(poly):
            self.triangle((px, low, py), (px, high, py), (qx, high, qy))
            self.triangle((px, low, py), (qx, high, qy), (qx, low, qy))

    def prisms(self, blocks):
        for block in blocks:
            self.prism(*block)


def _roof(mesh, item):
    """The planes of a roof, plumb at the edge; without a thickness only their upper faces."""
    under, rim, up = roofs.solid(item)

    def at(p, lift):
        return p[0], micro(p[2] + (lift or 0.0)), p[1]
    for ring in under:
        found = _triangulate([p[:2] for p in ring])
        if found is None and len(under) > 1:  # a plane of a gable or a hip turns one way; rounding can fold it by a micrometre
            found = [(0, n, n + 1) for n in range(1, len(ring) - 1)]
        if found is None:
            raise GltfError(f"{mesh.name}: its outline is too fine to model")
        for a, b, c in ([ring[n] for n in ear] for ear in found):
            mesh.triangle(at(a, up), at(c, up), at(b, up))
            if up:
                mesh.triangle(at(a, 0), at(b, 0), at(c, 0))
    for p, q in rim if up else ():
        mesh.triangle(at(p, 0), at(p, up), at(q, up))
        mesh.triangle(at(p, 0), at(q, up), at(q, 0))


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
    at = _xy([item["at"]], 1, "point")[0]
    base = furnishings.base(item, elements)
    shape = furnishings.local_shape(item, elements)
    high = furnishings.size(item, elements, "height")
    missing = [k for k in ("width", "depth") if shape is None and furnishings.size(item, elements, k) is None]
    missing += [k for k, v in (("height", high), ("base", base)) if v is None]
    node = {"translation": [micro(at[0]), micro(base or 0.0), micro(at[1])], "rotation": _yaw(furnishings.degrees(item)),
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
        shown = 1 + max(FURNITURE, *(m["primitives"][0]["material"] for m in self.meshes))  # `roof` only where there is one
        doc = {"asset": {"version": "2.0", "generator": "tools.house gltf"}, "scene": 0,
               "scenes": [{"nodes": roots, "extras": extras}], "nodes": self.nodes, "meshes": self.meshes,
               "materials": [{"name": n, "pbrMetallicRoughness": {"baseColorFactor": [*c, 1.0], "metallicFactor": 0.0,
                                                                  "roughnessFactor": 0.9}}
                             for n, c in zip(MATERIALS[:shown], _COLOURS[:shown], strict=True)],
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


def _room_node(eid, room):
    if "outline" not in room:
        return {}, None
    outline, *holes = [[(micro(x), micro(y)) for x, y in ring]
                       for ring in (geometry.points(room["outline"], 3, "polygon"), *geometry.room_holes(room))]
    mesh = _Mesh(eid)
    mesh.cap(geometry.positive(outline), 0.0, up=True, holes=holes)
    return _anchored(room, "outline", mesh)


def _wall_blocks(level, elements):
    """The blocks of every wall of a level that stays, no two in one place: id -> blocks. One that lies wholly inside others has none."""
    found = {}
    for eid, wall in query.of(elements, "walls", level=level):
        if "path" in wall and phase.status(wall, elements) != "demolish":
            openings = [o for _, o in query.of(elements, "openings", wall=eid) if phase.status(o, elements) != "demolish"]
            found[eid] = walls.blocks(wall, _si(wall["thickness"]) / 2, _si(wall["height"]), openings)
    out = {eid: [] for eid in found}
    for eid, *block in walls.apart([(eid, *block) for eid, blocks in found.items() for block in blocks]):
        out[eid].append(block)
    return {eid: blocks or (None if found[eid] else []) for eid, blocks in out.items()}


def _wall_node(eid, wall, blocks):
    if "path" not in wall:
        return {}, None
    mesh = _Mesh(eid)
    mesh.prisms(blocks or [])
    node, mesh = _anchored(wall, "path", mesh)
    return node, None if blocks is None else mesh


def _stair_node(eid, item, elements):
    mesh = _Mesh(eid)
    mesh.prisms(stairs.steps(item, elements))
    return _anchored(item, "path", mesh)


def _roof_node(eid, item):
    missing = roofs.unmeasured(item)
    extras = {"form": item["form"], **({"unmeasured": missing} if missing else {})}
    if "outline" not in item:
        return {"extras": extras}, None
    mesh, whole = _Mesh(eid), missing in ([], ["thickness"])
    if whole:
        _roof(mesh, item)
    node, mesh = _anchored(item, "outline", mesh, **extras)
    return node, mesh if whole else None


def _build(house_dir, kinds, state):
    elements, out, roots = query.plain_index(house_dir, kinds), _Document(), []

    def add(eid, node, mesh=None, material=None):
        kind, item, _ = elements[eid]
        extras, status = {**node.get("extras", {}), "kind": kind}, phase.status(item, elements)
        if status in ("new", "demolish"):
            extras["status"] = status
        return out.node(eid, {**node, "extras": extras}, None if status == "demolish" else mesh, material)

    for level, data in query.of(elements, "levels"):
        rooms, blocks = query.of(elements, "rooms", level=level), _wall_blocks(level, elements)
        children = [add(eid, *_room_node(eid, room), FLOOR) for eid, room in rooms]
        for eid, wall in query.of(elements, "walls", level=level):
            children.append(add(eid, *_wall_node(eid, wall, blocks.get(eid, [])), WALL))
            children += [add(oid, _opening_node(opening, wall)) for oid, opening in query.of(elements, "openings", wall=eid)]
        children += [add(eid, *_stair_node(eid, item, elements), FLOOR) for eid, item in query.of(elements, "stairs", level=level)]
        children += [add(eid, *_roof_node(eid, item), ROOF) for eid, item in query.of(elements, "roofs", level=level)]
        children += [add(eid, *_furnishing_node(item, elements), FURNITURE)
                     for eid, item in query.of(elements, "furnishings") if item["room"] in dict(rooms)]
        roots.append(add(level, {"translation": [0.0, micro(_si(data["elevation"])), 0.0], **({"children": children} if children else {})}))
    if not out.meshes:
        raise GltfError("nothing to draw: nothing that stays has an `outline`, a `path` or a size")
    return out.glb(roots, {"state": state} if state else {})


def render(house_dir, kinds, state=None):
    """The .glb as bytes; `state` names the future state `house_dir` holds."""
    try:
        return _build(house_dir, kinds, state)
    except OverflowError:
        raise GltfError("a size is too large for a glTF number") from None
