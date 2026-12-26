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
import os
import struct
import tempfile
from pathlib import Path

from . import furnishings, geometry, query, roofs, stairs, units

MATERIALS = ("wall", "floor", "furniture", "roof")
_COLOURS = ((0.85, 0.83, 0.79), (0.55, 0.45, 0.33), (0.30, 0.42, 0.55), (0.36, 0.22, 0.19))
WALL, FLOOR, FURNITURE, ROOF = range(4)
FOOTPRINT_LIFT = 0.001  # a piece of unknown height is its footprint only, just above what it stands on
_FLOAT, _TRIANGLES, _ARRAY_BUFFER = 5126, 4, 34962


class GltfError(ValueError):
    pass


def _r(x, places=6):
    return round(float(x), places) + 0.0  # never `-0.0`


def _si(text):
    return float(units.to_si(text, "length"))


def _xy(value, least, what):
    return [(float(x), float(y)) for x, y in geometry.points(value, least, what)]


def _cross(o, a, b):
    return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])


def _turn(poly):
    """1 or -1: the sign of the shoelace area."""
    return 1 if sum(x1 * y2 - x2 * y1 for (x1, y1), (x2, y2) in zip(poly, poly[1:] + poly[:1], strict=True)) > 0 else -1


def _triangulate(poly):
    """Index triples of a simple polygon with a positive shoelace area, each of positive area too (ear clipping), or None."""
    left, out = list(range(len(poly))), []
    while len(left) > 2:
        for n, b in enumerate(left):
            a, c = left[n - 1], left[(n + 1) % len(left)]
            corners = poly[a], poly[b], poly[c]
            if _cross(*corners) > 1e-12 and not any(
                    all(_cross(corners[i - 1], corners[i], poly[p]) >= -1e-12 for i in range(3))
                    for p in left if p not in (a, b, c) and poly[p] not in corners):  # a bridge repeats vertices
                out.append((a, b, c))
                del left[n]
                break
        else:  # no ear: a vertex on a straight stretch adds no area
            for n, b in enumerate(left):
                if abs(_cross(poly[left[n - 1]], poly[b], poly[left[(n + 1) % len(left)]])) <= 1e-12:
                    del left[n]
                    break
            else:
                return None
    return out


def _meets(a, b, c, d):
    """True when the segments ab and cd share any point (touching counts)."""
    d1, d2, d3, d4 = _cross(c, d, a), _cross(c, d, b), _cross(a, b, c), _cross(a, b, d)
    if ((d1 > 1e-12 and d2 < -1e-12) or (d1 < -1e-12 and d2 > 1e-12)) and ((d3 > 1e-12 and d4 < -1e-12) or (d3 < -1e-12 and d4 > 1e-12)):
        return True
    return any(abs(near) <= 1e-12 and min(p[0], q[0]) - 1e-12 <= r[0] <= max(p[0], q[0]) + 1e-12
               and min(p[1], q[1]) - 1e-12 <= r[1] <= max(p[1], q[1]) + 1e-12
               for p, q, r, near in ((c, d, a, d1), (c, d, b, d2), (a, b, c, d3), (a, b, d, d4)))


def _within(pt, poly):
    """Even-odd test of a point against a polygon (the point is not on its edge)."""
    x, y, odd = pt[0], pt[1], False
    for (x1, y1), (x2, y2) in zip(poly, poly[1:] + poly[:1], strict=True):
        if (y1 > y) != (y2 > y) and x < x1 + (y - y1) * (x2 - x1) / (y2 - y1):
            odd = not odd
    return odd


def _opens_onto(before, at, after, toward):
    """True when `toward` lies strictly inside the room's side (the left) of the corner before -> at -> after."""
    left_of_in, left_of_out = _cross(before, at, toward), _cross(at, after, toward)
    if _cross(before, at, after) > 1e-12:  # a convex corner: both
        return left_of_in > 1e-12 and left_of_out > 1e-12
    return left_of_in > 1e-12 or left_of_out > 1e-12  # a reflex or straight one: either


def _bridged(outline, holes):
    """A positive outline cut open along a bridge to each hole (the two bridge vertices repeat), or None when no bridge is clear.

    Each hole, the rightmost first, is joined to the polygon so far at its nearest pair of vertices whose bridge crosses no
    edge and runs through the room itself."""
    ring = list(outline)
    rest = sorted((h if _turn(h) < 0 else h[::-1] for h in holes), key=lambda h: -max(x for x, _ in h))
    while rest:
        hole = rest.pop(0)
        edges = [e for shape in (ring, hole, *rest) for e in zip(shape, shape[1:] + shape[:1], strict=True)]
        for _, i, j in sorted((math.dist(p, q), i, j) for i, p in enumerate(hole) for j, q in enumerate(ring)):
            p, q = hole[i], ring[j]
            mid = ((p[0] + q[0]) / 2, (p[1] + q[1]) / 2)
            if (_opens_onto(ring[j - 1], q, ring[(j + 1) % len(ring)], p)  # this copy of q, not another one of it
                    and _opens_onto(hole[i - 1], p, hole[(i + 1) % len(hole)], q)
                    and not any(_meets(p, q, a, b) for a, b in edges if p not in (a, b) and q not in (a, b))
                    and _within(mid, ring) and not any(_within(mid, h) for h in (hole, *rest))):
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
            self.normals += [tuple(_r(n / size) for n in normal)] * 3

    def cap(self, poly, height, up, holes=()):
        if holes:
            poly = _bridged(poly, holes)
            if poly is None:
                raise GltfError(f"{self.name}: its holes cannot be joined to its outline to model it")
        found = _triangulate(poly)
        if found is None:
            raise GltfError(f"{self.name}: its outline is too fine to model")
        for i, j, k in found:
            a, b, c = ((_r(poly[n][0]), _r(height), _r(poly[n][1])) for n in (i, j, k))
            self.triangle(a, c, b) if up else self.triangle(a, b, c)

    def prism(self, poly, low, high):
        """A plan polygon (either direction) filled from height `low` to `high`, faces outward."""
        poly = [(_r(x), _r(y)) for x, y in poly]
        if _turn(poly) < 0:
            poly = poly[::-1]
        low, high = _r(low), _r(high)
        self.cap(poly, high, up=True)
        self.cap(poly, low, up=False)
        for (px, py), (qx, qy) in zip(poly, poly[1:] + poly[:1], strict=True):
            self.triangle((px, low, py), (px, high, py), (qx, high, qy))
            self.triangle((px, low, py), (qx, high, qy), (qx, low, qy))

    def box(self, x0, x1, y0, y1, low, high):
        self.prism([(x0, y0), (x1, y0), (x1, y1), (x0, y1)], low, high)


def _legs(poly, side):
    """A square leg just inside every outward corner of the footprint, or None when one would poke out of it."""
    turn, out = _turn(poly), []
    for i, v in enumerate(poly):
        a, b = poly[i - 1], poly[(i + 1) % len(poly)]
        if turn * _cross(a, v, b) <= 1e-12:
            continue
        ux, uy = (sum((p[n] - v[n]) / math.dist(p, v) for p in (a, b)) for n in (0, 1))
        size = math.hypot(ux, uy) or 1.0
        x, y = v[0] + ux / size * side, v[1] + uy / size * side
        x0, x1, y0, y1 = x - side / 2, x + side / 2, y - side / 2, y + side / 2
        if furnishings._overlap_area(poly, [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]) < side * side * (1 - 1e-9):
            return None
        out.append((x0, x1, y0, y1))
    return out


def _model(mesh, item, shape, h):
    """A simple parametric model of one piece in its own frame: the footprint `shape` (front toward +y), 0 to `h` high."""
    x0, x1 = min(x for x, _ in shape), max(x for x, _ in shape)
    y0, y1 = min(y for _, y in shape), max(y for _, y in shape)
    w, d, form = x1 - x0, y1 - y0, item["form"]
    top = min(0.03, h / 4)  # a board
    leg = min(0.05, w / 4, d / 4)
    back = min(0.06, d / 4)  # a back or headboard

    def scaled(k):
        return [(x * k, y * k) for x, y in shape]

    round_ = item.get("shape") == "round" and "outline" not in item
    if form in ("desk", "table"):
        legs = None if round_ else _legs(shape, leg)
        if round_:
            mesh.prism(scaled(0.5), 0, top)
            mesh.prism(scaled(0.12), top, h - top)
        elif legs is None:  # too narrow for legs: the outline, filled
            mesh.prism(shape, 0, h - top)
        for square in legs or []:
            mesh.box(*square, 0, h - top)
        mesh.prism(shape, h - top, h)
    elif form == "lamp":
        mesh.prism(scaled(0.6), 0, h * 0.05)
        mesh.prism(scaled(0.1), h * 0.05, h * 0.7)
        mesh.prism(shape, h * 0.7, h)
    elif "outline" in item or round_:  # which side is the back of an odd shape is not said: its outline, filled
        mesh.prism(shape, 0, h)
    elif form == "shelving":
        side = min(0.03, w / 4)
        for x in (x0, x1 - side):
            mesh.box(x, x + side, y0, y1, 0, h)
        count = item.get("shelves")
        count = 2 if count is None else count
        board = min(top, h / (2 * max(count, 1)))  # however many, they do not run into each other
        for n in range(count):
            low = (h - board) * (n / (count - 1) if count > 1 else 1)
            mesh.box(x0 + side, x1 - side, y0, y1, low, low + board)
    elif form == "chair":
        seat = h * 0.45
        mesh.box(x0, x1, y0, y1, seat - top, seat)
        legs = _legs(shape, leg)
        if legs is None:  # rounding at absurd sizes: the outline, filled
            mesh.prism(shape, 0, seat - top)
        for square in legs or []:
            mesh.box(*square, 0, seat - top)
        mesh.box(x0, x1, y0, y0 + back, seat, h)
    elif form == "seating":
        seat, arm = h * 0.45, min(0.15, w / 8)
        mesh.box(x0, x1, y0, y1, 0, seat)
        mesh.box(x0, x1, y0, y0 + d / 4, seat, h)
        for x in (x0, x1 - arm):
            mesh.box(x, x + arm, y0 + d / 4, y1, seat, h * 0.65)
    elif form == "bed":
        mesh.box(x0, x1, y0, y0 + back, 0, h)  # headboard
        mesh.box(x0, x1, y0 + back, y1, 0, h * 0.6)
    elif form in ("cabinet", "wardrobe"):
        door, gap = min(0.02, d / 4), min(0.004, w / 10)
        mesh.box(x0, x1, y0, y1 - door, 0, h)
        mesh.box(x0, (x0 + x1 - gap) / 2, y1 - door, y1, 0, h)
        mesh.box((x0 + x1 + gap) / 2, x1, y1 - door, y1, 0, h)
    else:  # appliance, rug, other
        mesh.prism(shape, 0, h)


def _wall(mesh, wall, openings):
    """The wall as the plan draws it (square caps, joined bends) with its openings left out, in blocks that overlap at its bends."""
    points = geometry.points(wall["path"], 2, "polyline")
    sagittas = geometry.wall_sagittas(wall, points)
    flat, marks = geometry.flatten_marked(points, sagittas)
    path = [(float(x), float(y)) for x, y in flat]
    half, high = _si(wall["thickness"]) / 2, _si(wall["height"])
    stretches = [(a, b, math.dist(a, b)) for a, b in zip(path, path[1:], strict=False) if a != b]
    ways = [((b[0] - a[0]) / n, (b[1] - a[1]) / n) for a, b, n in stretches]
    # openings count along the arcs, a flattened piece is a little shorter: `along` is each stretch's length on that count
    along = [n for _, _, n in stretches] if sagittas is None else [
        m2 - m1 for (a, b), m1, m2 in zip(zip(path, path[1:], strict=False), marks, marks[1:], strict=False) if a != b]
    total = sum(along)
    closed = len(stretches) > 2 and path[0] == path[-1]
    holes = []  # (from, to) along the path, (sill, head) above the floor
    for o in openings:
        at = _si(o["offset"])
        holes.append((min(at, total), min(at + _si(o["width"]), total), _si(o.get("sill", "0 m")), _si(o["head"])))
    run, starts = 0.0, []  # starts: where along the wall each stretch starts
    for i, ((a, _, flat_length), (ux, uy), length) in enumerate(zip(stretches, ways, along, strict=True)):
        starts.append(run)
        if length <= 0:  # a piece too short to count along the wall
            continue
        scale = flat_length / length
        start = run - (0.0 if i or closed else half)
        end = run + length + (0.0 if i < len(stretches) - 1 or closed else half)
        cuts = sorted({start, end, *(at for hole in holes for at in hole[:2] if start < at < end)})
        for s, e in zip(cuts, cuts[1:], strict=False):
            if e - s < 1e-6:
                continue
            solid, low = [], 0.0
            for sill, head in sorted((sill, head) for x, y, sill, head in holes if x < (s + e) / 2 < y):
                solid.append((low, sill))
                low = max(low, head)
            solid.append((low, high))
            x1, y1, x2, y2 = (a[0] + ux * (s - run) * scale, a[1] + uy * (s - run) * scale,
                              a[0] + ux * (e - run) * scale, a[1] + uy * (e - run) * scale)
            dx, dy = -uy * half, ux * half
            for bottom, above in solid:
                if above - bottom > 1e-6:
                    mesh.prism([(x1 + dx, y1 + dy), (x2 + dx, y2 + dy), (x2 - dx, y2 - dy), (x1 - dx, y1 - dy)], bottom, above)
        run += length
    corners = {(float(x), float(y)) for x, y in points}
    for i, join in furnishings.wall_joins(stretches, ways, closed, half):
        slack = 0.002 if stretches[i][0] in corners else 0.0  # the check lets an opening run 1 mm past a corner, which stays whole
        bands, low = [], 0.0
        for sill, head in sorted((sill, head) for x, y, sill, head in holes if x + slack < starts[i] < y - slack):
            bands.append((low, sill))
            low = max(low, head)
        bands.append((low, high))
        for bottom, above in bands:
            if above - bottom > 1e-6:
                mesh.prism(join, bottom, above)


class _Blocks(list):
    """Stands in for a mesh and keeps the prisms it is given as (owner, convex polygon, underside, top)."""

    owner = None

    def prism(self, poly, low, high):
        self.append((self.owner, poly if _turn(poly) > 0 else poly[::-1], low, high))


def _box(block):
    return [f(p[k] for p in block[1]) for k in (0, 1) for f in (min, max)]


def _part(one, two):
    """Two blocks as (blocks of the first, blocks of the second) that share no space and fill what they filled, or None when they are
    apart already. Of all the ways the one that leaves the fewest blocks, then the first whole."""
    low, high = max(one[2], two[2]), min(one[3], two[3])

    def cut(block, pieces):
        owner, poly, bottom, top = block
        if pieces == [poly]:
            return [block]
        bands = [(poly, bottom, low), *((piece, low, high) for piece in pieces), (poly, high, top)]
        return [(owner, *band) for band in bands if band[2] - band[1] > 1e-6]
    ways = [(cut(one, a), cut(two, b)) for a, b in geometry.partings(one[1], two[1])] if high - low > 1e-6 else []
    return min(ways, key=lambda way: (len(way[0] + way[1]), way[0] != [one]), default=None)


def _apart(blocks):
    """The blocks with every overlap given to one of the two, so that no two faces lie on each other: at a corner, a T or a bend."""
    done, todo = [], [(block, 0) for block in blocks[::-1]]  # each still to be held against `done` from there on
    while todo:
        block, start = todo.pop()
        x0, x1, y0, y1 = _box(block)
        for i, (other, (u0, u1, v0, v1)) in enumerate(done[start:], start):
            found = _part(other, block) if x0 < u1 and u0 < x1 and y0 < v1 and v0 < y1 else None
            if found:
                done[i:i + 1] = [(b, _box(b)) for b in found[0]]
                todo += [(b, i + len(found[0])) for b in found[1][::-1]]
                break
        else:
            done.append((block, (x0, x1, y0, y1)))
    return [block for block, _ in done]


def _roof(mesh, item):
    """The planes of a roof, plumb at the edge; without a thickness only their upper faces."""
    under, rim, up = roofs.solid(item)

    def at(p, lift):
        return p[0], _r(p[2] + (lift or 0.0)), p[1]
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


def _shift(mesh, x, y):
    mesh.positions = [(_r(px - x), h, _r(py - y)) for px, h, py in mesh.positions]


def _yaw(clockwise):
    """A turn clockwise as drawn, as a quaternion about +Y."""
    half = math.radians(clockwise) / 2
    return [0.0, _r(-math.sin(half), 9), 0.0, _r(math.cos(half), 9)]


def _opening_node(item, wall):
    """Where the middle of the sill is, and which way the wall runs there."""
    points = geometry.points(wall["path"], 2, "polyline")
    width, sill = _si(item["width"]), _si(item.get("sill", "0 m"))
    sagittas = geometry.wall_sagittas(wall, points)
    if sagittas is not None:  # on an arc: the middle of the sill is on the curve, the opening faces along the chord between its jambs
        at = _si(item["offset"]) + width / 2
        (x, y), (ax, ay), (bx, by) = (geometry.point_along(points, sagittas, m) for m in (at, at - width / 2, at + width / 2))
        return ({"translation": [_r(x), _r(sill), _r(y)], "rotation": _yaw(math.degrees(math.atan2(by - ay, bx - ax))),
                 "extras": {"form": item["form"], "width": _r(width), "height": _r(_si(item["head"]) - sill)}})
    path = _xy(wall["path"], 2, "polyline")
    at, run = _si(item["offset"]) + width / 2, 0.0
    for a, b in zip(path, path[1:], strict=False):
        step = math.dist(a, b)
        ux, uy = (b[0] - a[0]) / step, (b[1] - a[1]) / step
        if at <= run + step:
            break
        run += step
    return ({"translation": [_r(a[0] + ux * (at - run)), _r(sill), _r(a[1] + uy * (at - run))],
             "rotation": _yaw(math.degrees(math.atan2(uy, ux))),
             "extras": {"form": item["form"], "width": _r(width), "height": _r(_si(item["head"]) - sill)}})


def _furnishing_node(item, elements):
    """(node fields, mesh in the piece's own frame or None)."""
    at = _xy([item["at"]], 1, "point")[0]
    base = furnishings.base(item, elements)
    shape = furnishings.local_shape(item, elements)
    high = furnishings.size(item, elements, "height")
    missing = [k for k in ("width", "depth") if shape is None and furnishings.size(item, elements, k) is None]
    missing += [k for k, v in (("height", high), ("base", base)) if v is None]
    node = {"translation": [_r(at[0]), _r(base or 0.0), _r(at[1])], "rotation": _yaw(furnishings.degrees(item)),
            "extras": {"form": item["form"], **({"unmeasured": missing} if missing else {})}}
    if shape is None or base is None:
        return node, None
    mesh = _Mesh(item["id"])
    if high is None:
        poly = [(_r(x), _r(y)) for x, y in shape]
        mesh.cap(poly if _turn(poly) > 0 else poly[::-1], FOOTPRINT_LIFT, up=True)
    else:
        _model(mesh, item, shape, high)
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


def _inside(root, path):
    """The folder of `path` that is `root` under whatever name (case, `..`, links), or None."""
    return next((p for p in (path, *path.parents) if p.exists() and os.path.samefile(p, root)), None)


def write(root, target, data, suffix=".glb", magic=b"glTF", kind="a glTF"):
    """Put a model at `target`: a file of that suffix that replaces only one that starts with `magic`, through no link, and in the
    checkout `root` only under build/."""
    if Path(target).suffix != suffix:
        raise GltfError(f"{target}: the output must end in {suffix}")
    parts = Path(os.getcwd(), target).parts
    real = Path(parts[0])
    for number, part in enumerate(parts[1:], 2):
        if part == "..":
            real = real.parent  # what is walked so far holds no link
            continue
        step = real / part
        if step.is_symlink():
            if number == len(parts) or _inside(root, real):
                raise GltfError(f"{step} is a symlink; refusing to write through it")
            step = step.resolve()  # a link outside the checkout, such as /var on macOS
        real = step
    home = _inside(root, real)
    if home:
        below = real.relative_to(home).parts
        if len(below) < 2 or below[0] != "build":
            raise GltfError(f"{target}: inside the checkout a model is written only under build/")
    if real.exists():
        if real.is_file():
            with real.open("rb") as f:
                start = f.read(len(magic))
        if not real.is_file() or start != magic:
            raise GltfError(f"{target} exists and is not {kind} model; refusing to replace it")
    real.parent.mkdir(parents=True, exist_ok=True)
    handle, temp = tempfile.mkstemp(prefix=f".{real.name}.", suffix=".new", dir=real.parent)  # O_CREAT | O_EXCL
    try:
        with os.fdopen(handle, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(temp, real)
    finally:
        Path(temp).unlink(missing_ok=True)


def _build(house_dir, kinds, state):
    found = {e: v for e, v in query.index(house_dir).items() if v["kind"] in kinds and not kinds[v["kind"]].get("sealed")}
    elements = {e: (v["kind"], v["data"]) for e, v in found.items()}
    of = {k: [(e, d) for e, (kind, d) in sorted(elements.items()) if kind == k]
          for k in ("levels", "rooms", "walls", "openings", "stairs", "roofs", "furnishings")}
    out, roots = _Document(), []

    def add(eid, node, mesh=None, material=None):
        kind, item = elements[eid]
        extras, status = {**node.get("extras", {}), "kind": kind}, query.status(item, found)
        if status in ("new", "demolish"):
            extras["status"] = status
        return out.node(eid, {**node, "extras": extras}, None if status == "demolish" else mesh, material)

    for level, data in of["levels"]:
        children = []
        for eid, room in of["rooms"]:
            if room.get("level") != level:
                continue
            fields, mesh = {}, None
            if "outline" in room:
                poly = [(_r(x), _r(y)) for x, y in _xy(room["outline"], 3, "polygon")]
                mesh = _Mesh(eid)
                holes = [[(_r(x), _r(y)) for x, y in h] for h in geometry.room_holes(room)]
                mesh.cap(poly if _turn(poly) > 0 else poly[::-1], 0.0, up=True, holes=holes)
                fields = {"translation": [poly[0][0], 0.0, poly[0][1]]}
                _shift(mesh, *poly[0])
            children.append(add(eid, fields, mesh, FLOOR))
        blocks = _Blocks()
        for eid, wall in of["walls"]:
            if wall.get("level") == level and "path" in wall and query.status(wall, found) != "demolish":
                blocks.owner = eid
                _wall(blocks, wall, [d for _, d in of["openings"] if d.get("wall") == eid and query.status(d, found) != "demolish"])
        whole, blocks = {b[0] for b in blocks}, _apart(blocks)
        for eid, wall in of["walls"]:
            if wall.get("level") != level:
                continue
            fields, mesh, here = {}, None, [(o, d) for o, d in of["openings"] if d.get("wall") == eid]
            if "path" in wall:
                first = tuple(map(_r, _xy(wall["path"], 2, "polyline")[0]))
                mine = [b[1:] for b in blocks if b[0] == eid]
                if mine or eid not in whole:  # one that lies wholly inside others has no mesh
                    mesh = _Mesh(eid)
                    for block in mine:
                        mesh.prism(*block)
                    _shift(mesh, *first)
                fields = {"translation": [first[0], 0.0, first[1]]}
            children.append(add(eid, fields, mesh, WALL))
            for oid, opening in here:
                nowhere = {"extras": {"form": opening["form"], "unmeasured": ["position"]}}
                node = _opening_node(opening, wall) if "path" in wall else nowhere
                node["extras"] |= {k: opening[k] for k in ("hinge", "swing") if k in opening}
                children.append(add(oid, node))
        for eid, item in of["stairs"]:
            if item.get("level") != level:
                continue
            first, mesh = tuple(map(_r, _xy(item["path"], 2, "polyline")[0])), _Mesh(eid)
            for step in stairs.steps(item, elements):
                mesh.prism(*step)
            _shift(mesh, *first)
            children.append(add(eid, {"translation": [first[0], 0.0, first[1]]}, mesh, FLOOR))
        for eid, item in of["roofs"]:
            if item.get("level") != level:
                continue
            missing, fields, mesh = roofs.unmeasured(item), {"extras": {"form": item["form"]}}, None
            if missing:
                fields["extras"]["unmeasured"] = missing
            if "outline" in item:
                first = tuple(map(_r, _xy(item["outline"], 3, "polygon")[0]))
                fields["translation"] = [first[0], 0.0, first[1]]
                if missing in ([], ["thickness"]):
                    mesh = _Mesh(eid)
                    _roof(mesh, item)
                    _shift(mesh, *first)
            children.append(add(eid, fields, mesh, ROOF))
        rooms = {e for e, d in of["rooms"] if d.get("level") == level}
        for eid, item in of["furnishings"]:
            if item.get("room") not in rooms:
                continue
            children.append(add(eid, *_furnishing_node(item, elements), FURNITURE))
        roots.append(add(level, {"translation": [0.0, _r(_si(data["elevation"])), 0.0], **({"children": children} if children else {})}))
    if not out.meshes:
        raise GltfError("nothing to draw: nothing that stays has an `outline`, a `path` or a size")
    return out.glb(roots, {"state": state} if state else {})


def render(house_dir, kinds, state=None):
    """The .glb as bytes; `state` names the future state `house_dir` holds."""
    try:
        return _build(house_dir, kinds, state)
    except OverflowError:
        raise GltfError("a size is too large for a glTF number") from None
