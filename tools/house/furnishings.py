"""Furniture and appliances in a room: size, footprint and the checks on them (docs/spec-format.md "Furniture").

The frame is the plan's: x right, y down the page, height up. `rotation` turns clockwise as drawn (from +x toward +y). `at` is the
centre of the footprint; at rotation 0 the width runs along x and the front faces the bottom of the page. A size comes from the
piece itself, else from its `product`, and is never guessed. Rotated corners are floats; the checks allow 1 mm."""

import math

from . import geometry, units
from .redact import shown_id

SIZES = ("width", "depth", "height")
SLACK_M = 0.001  # a footprint may touch a wall face, and overlap it by rounding
PRODUCT_SLACK_M = 0.01  # own size and the maker's may differ by rounding of a catalogue figure


def _metres(item, key):
    try:
        v = units.to_si(item[key], "length") if key in item else None
    except units.UnitError:
        return None  # its own check reports that
    return None if v is None else float(v)


def size(item, elements, key):
    """The piece's own `key`, else its product's, in metres, or None."""
    own = _metres(item, key)
    if own is not None:
        return own
    product = elements.get(item.get("product")) if isinstance(item.get("product"), str) else None
    return _metres(product[1], key) if product and product[0] == "products" else None


def own_outline(item):
    """The `outline` in the piece's own frame (metres, relative to `at` before the turn), or None."""
    try:
        pts = geometry.points(item["outline"], 3, "polygon") if "outline" in item else None
    except geometry.GeometryError:
        return None
    return None if pts is None or geometry.polygon_problem(pts) else [(float(x), float(y)) for x, y in pts]


def local_shape(item, elements):
    """The footprint before it is turned and placed, or None when its size is unknown."""
    if "outline" in item:
        return own_outline(item)
    width, depth = size(item, elements, "width"), size(item, elements, "depth")
    if width is None or depth is None:
        return None
    if item.get("shape") == "round":
        return [(width / 2 * math.cos(i * math.pi / 16), depth / 2 * math.sin(i * math.pi / 16)) for i in range(32)]
    return [(-width / 2, -depth / 2), (width / 2, -depth / 2), (width / 2, depth / 2), (-width / 2, depth / 2)]


def degrees(item):
    """The turn, clockwise as drawn."""
    try:
        return float(units.to_si(item["rotation"], "angle")) if "rotation" in item else 0.0
    except units.UnitError:
        return 0.0


def footprint(item, elements):
    """The corners in the level's frame (metres), or None when the position or the size is unknown."""
    shape = local_shape(item, elements)
    try:
        cx, cy = (float(v) for v in geometry.point(item["at"]))
    except (KeyError, geometry.GeometryError):
        return None
    if shape is None:
        return None
    cos, sin = math.cos(math.radians(degrees(item))), math.sin(math.radians(degrees(item)))
    return [(cx + x * cos - y * sin, cy + x * sin + y * cos) for x, y in shape]


def _overlap_area(shape, box):
    """The area of any simple polygon that lies within a convex one (Sutherland-Hodgman clipping)."""
    turn = 1 if sum(x1 * y2 - x2 * y1 for (x1, y1), (x2, y2) in zip(box, box[1:] + box[:1], strict=True)) > 0 else -1
    for (ax, ay), (bx, by) in zip(box, box[1:] + box[:1], strict=True):
        def side(p, ax=ax, ay=ay, bx=bx, by=by):
            return turn * ((bx - ax) * (p[1] - ay) - (by - ay) * (p[0] - ax))

        kept = []
        for p, q in zip(shape, shape[1:] + shape[:1], strict=True):
            sp, sq = side(p), side(q)
            if sp >= 0:
                kept.append(p)
            if (sp > 0 > sq) or (sp < 0 < sq):
                t = sp / (sp - sq)
                kept.append((p[0] + t * (q[0] - p[0]), p[1] + t * (q[1] - p[1])))
        shape = kept
        if len(shape) < 3:
            return 0.0
    return abs(sum(x1 * y2 - x2 * y1 for (x1, y1), (x2, y2) in zip(shape, shape[1:] + shape[:1], strict=True))) / 2


def _clockwise(polygon):
    """The orientation `_overlap_area` expects of the clipping polygon: negative signed area."""
    area = sum(x1 * y2 - x2 * y1 for (x1, y1), (x2, y2) in zip(polygon, polygon[1:] + polygon[:1], strict=True))
    return polygon if area < 0 else polygon[::-1]


def _wall_boxes(wall):
    """Convex pieces covering a wall as the plan draws it, pulled in by the slack: a rectangle per straight stretch and, at
    each bend, the join on the outside (a mitre up to SVG's default limit of 4, else a bevel). Open ends run on by half the
    thickness, as the drawn square caps do; a closed path is joined at its first point too."""
    try:
        points = geometry.points(wall["path"], 2, "polyline")
        path = [(float(x), float(y)) for x, y in geometry.flatten(points, geometry.wall_sagittas(wall, points))]
    except (KeyError, geometry.GeometryError):
        return []
    thickness = _metres(wall, "thickness")
    if thickness is None or thickness <= 2 * SLACK_M:
        return []
    half = thickness / 2 - SLACK_M
    stretches = [(a, b, math.hypot(b[0] - a[0], b[1] - a[1])) for a, b in zip(path, path[1:], strict=False) if a != b]
    ways = [((b[0] - a[0]) / n, (b[1] - a[1]) / n) for a, b, n in stretches]
    closed = len(stretches) > 2 and path[0] == path[-1]
    out = []
    for i, ((a, b, length), (ux, uy)) in enumerate(zip(stretches, ways, strict=True)):
        start = 0.0 if i or closed else -half  # the cap of an open end
        end = 0.0 if i < len(stretches) - 1 or closed else -half
        if length <= start + end:
            continue
        x1, y1, x2, y2 = a[0] + ux * start, a[1] + uy * start, b[0] - ux * end, b[1] - uy * end
        dx, dy = -uy * half, ux * half
        out.append([(x1 + dx, y1 + dy), (x2 + dx, y2 + dy), (x2 - dx, y2 - dy), (x1 - dx, y1 - dy)])
    return out + [join for _, join in wall_joins(stretches, ways, closed, half)]


def wall_joins(stretches, ways, closed, half):
    """(i, the convex piece on the outside of the bend where stretch i starts) for each bend of a wall of half-thickness `half`, from
    its stretches and their directions."""
    out = []
    for i in range(0 if closed else 1, len(stretches)):
        (ux, uy), (vx, vy), (px, py) = ways[i - 1], ways[i], stretches[i][0]
        cross, dot = ux * vy - uy * vx, ux * vx + uy * vy
        if abs(cross) < 1e-9:
            continue
        side = -half if cross > 0 else half
        first, second = (px - uy * side, py + ux * side), (px - vy * side, py + vx * side)
        join = [(px, py), first, second]
        if (1 + dot) / 2 >= 1 / 16:  # cos²(turn / 2): the mitre is at most 4 wall widths long
            tip = (px - (uy + vy) * side / (1 + dot), py + (ux + vx) * side / (1 + dot))
            join = [(px, py), first, tip, second]
        out.append((i, _clockwise(join)))
    return out


def _inside(point, outline):
    """True when the point is in the polygon or within the slack of its edge."""
    x, y = point
    inside = False
    for (x1, y1), (x2, y2) in zip(outline, outline[1:] + outline[:1], strict=True):
        dx, dy = x2 - x1, y2 - y1
        t = max(0.0, min(1.0, ((x - x1) * dx + (y - y1) * dy) / (dx * dx + dy * dy))) if dx or dy else 0.0
        if math.hypot(x - x1 - t * dx, y - y1 - t * dy) <= SLACK_M:
            return True
        if (y1 > y) != (y2 > y) and x < x1 + (y - y1) / (y2 - y1) * dx:
            inside = not inside
    return inside


def base(item, elements):
    """The height of the underside above the floor: its own `base`, or the top of the piece it stands `on`. None if unknown."""
    seen, height = set(), 0.0
    while "on" in item:
        below = elements.get(item["on"]) if isinstance(item.get("on"), str) else None
        if not below or below[0] != "furnishings" or item["on"] in seen:
            return None
        seen.add(item["on"])
        item = below[1]
        own = size(item, elements, "height")
        if own is None:
            return None
        height += own
    return height + (_metres(item, "base") or 0.0)


def check(eid, item, f, elements, err):
    product = elements.get(item.get("product")) if isinstance(item.get("product"), str) else None
    if product and product[0] == "products":
        for key in SIZES:
            own, maker = _metres(item, key), _metres(product[1], key)
            if own is not None and maker is not None and abs(own - maker) > PRODUCT_SLACK_M:
                err(f, item, key, f"{eid}.{key} and its product {item['product']} differ by more than 1 cm: "
                                  "correct one, or name another product")
    if "on" in item:
        _check_stack(eid, item, f, elements, err)
    linked = elements.get(item.get("device")) if isinstance(item.get("device"), str) else None
    if linked and linked[0] not in ("devices", "equipment"):
        err(f, item, "device", f"{eid}.device: {shown_id(item['device'])} is not a dev- or eq- element")
    shape = own_outline(item)
    if shape:
        for key, values in (("width", [x for x, _ in shape]), ("depth", [y for _, y in shape])):
            stated = size(item, elements, key)
            if abs(max(values) + min(values)) > PRODUCT_SLACK_M:
                err(f, item, "outline", f"{eid}.outline must be centred on the piece: its {key} is not balanced around 0")
            elif stated is not None and abs(max(values) - min(values) - stated) > PRODUCT_SLACK_M:
                err(f, item, "outline", f"{eid}.outline and {key} differ by more than 1 cm")
    room = elements.get(item.get("room")) if isinstance(item.get("room"), str) else None
    if not room or room[0] != "rooms":
        return
    try:
        centre = tuple(float(v) for v in geometry.point(item["at"]))
    except (KeyError, geometry.GeometryError):
        return
    if "outline" in room[1]:
        try:
            outline = [(float(x), float(y)) for x, y in geometry.points(room[1]["outline"], 3, "polygon")]
        except geometry.GeometryError:
            outline = None
        if outline and not geometry.polygon_problem(outline) and not _inside(centre, outline):
            err(f, item, "at", f"{eid}.at is outside the outline of {item['room']}")
        elif outline:
            exact = geometry.point(item["at"])
            for n, hole in enumerate(geometry.room_holes(room[1]), 1):
                if geometry.locate(exact, hole) == "in":  # exactly: a centre on a hole's edge is on the room's boundary, as allowed
                    err(f, item, "at", f"{eid}.at is inside hole {n} of {item['room']}")
                    break
    corners = footprint(item, elements)
    if not corners:
        return
    for wid, (kind, wall, _) in sorted(elements.items()):
        if kind == "walls" and wall.get("level") == room[1].get("level"):
            if any(_overlap_area(corners, box) > 1e-9 for box in _wall_boxes(wall)):
                err(f, item, "at", f"{eid} crosses the face of {shown_id(wid)}: move, turn or resize it")


def _check_stack(eid, item, f, elements, err):
    if "base" in item:
        err(f, item, "base", f"{eid}: give `base` or `on`, not both")
    below, seen = item.get("on"), {eid}
    while isinstance(below, str) and below in elements and elements[below][0] == "furnishings":
        if below in seen:
            err(f, item, "on", f"{eid}.on loops back")
            return
        seen.add(below)
        below = elements[below][1].get("on")
    direct = elements.get(item.get("on")) if isinstance(item.get("on"), str) else None
    if not direct or direct[0] != "furnishings":
        return
    if direct[1].get("room") != item.get("room"):
        err(f, item, "on", f"{eid}.on: {shown_id(item['on'])} is in another room")
        return
    under = footprint(direct[1], elements)
    try:
        centre = tuple(float(v) for v in geometry.point(item["at"]))
    except (KeyError, geometry.GeometryError):
        return
    if under and not _inside(centre, under):
        err(f, item, "at", f"{eid}.at is not over {shown_id(item['on'])}, which it stands on")
