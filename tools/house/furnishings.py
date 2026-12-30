"""Furniture and appliances in a room: size, footprint and the checks on them (docs/spec-format.md "Furniture").

The frame is the plan's: x right, y down the page, height up. `rotation` turns clockwise as drawn (from +x toward +y). `at` is the
centre of the footprint; at rotation 0 the width runs along x and the front faces the bottom of the page. A size comes from the
piece itself, else from its `product`, and is never guessed. Rotated corners are floats; the checks allow 1 mm."""

import math

from . import ceilings, geometry, phase, roofs, units, walls
from .redact import shown_id

SIZES = ("width", "depth", "height")
SLACK_M = 0.001  # a footprint may touch a wall face, and overlap it by rounding
PRODUCT_SLACK_M = 0.01 + geometry.NOISE_M  # own size and the maker's may differ by rounding of a catalogue figure
HEADROOM_SLACK_M = 0.05 + geometry.NOISE_M  # a piece may be this much higher than its room: no ceiling is level, and `8 ft` is nominal
EDGE_M = 0.05  # a piece is held against the ceilings over its footprint less this much all round: both are drawn to a few centimetres
BOXES = {"appliance", "cabinet", "desk", "shelving", "table", "wardrobe"}  # as high all over: the `height` of a bed is that of one end
RECESS_M = 0.1 + geometry.NOISE_M  # an underside this near the ceiling is a piece built into it (a downlight), which reaches above the room


def _metres(item, key):
    found = units.size(item, key)
    return None if found is None else float(found)


def product(item, elements, key):
    """The record of its product when that gives the piece's `key`, else nothing."""
    return elements[item["product"]][1] if key in SIZES and item.get("product") is not None else {}


def size(item, elements, key):
    """The piece's own `key`, else its product's, in metres, or None."""
    own = _metres(item, key)
    return _metres(product(item, elements, key), key) if own is None else own


def own_outline(item):
    """The `outline` in the piece's own frame (metres, relative to `at` before the turn), or None."""
    return [(float(x), float(y)) for x, y in geometry.points(item["outline"], 3, "polygon")] if item.get("outline") is not None else None


def local_shape(item, elements):
    """The footprint before it is turned and placed, or None when its size is unknown."""
    if "outline" in item:
        return own_outline(item)
    width, depth = size(item, elements, "width"), size(item, elements, "depth")
    if width is None or depth is None:
        return None
    if item.get("shape") == "round":
        return [(width / 2 * math.cos(i * math.pi / 16), depth / 2 * math.sin(i * math.pi / 16)) for i in range(32)]
    return _rectangle(-width / 2, width / 2, -depth / 2, depth / 2)


def degrees(item):
    """The turn, clockwise as drawn."""
    return float(units.size(item, "rotation", "angle") or 0)


def footprint(item, elements):
    """The corners in the level's frame (metres), or None when the position or the size is unknown."""
    shape = local_shape(item, elements)
    if shape is None or item.get("at") is None:
        return None
    (cx, cy), turn = map(float, geometry.point(item["at"])), math.radians(degrees(item))
    return [(cx + x * math.cos(turn) - y * math.sin(turn), cy + x * math.sin(turn) + y * math.cos(turn)) for x, y in shape]


def unmeasured(item, elements):
    """The sizes that neither the piece nor its product gives; an `outline` gives the width and the depth."""
    return [k for k in SIZES if size(item, elements, k) is None and (k == "height" or "outline" not in item)]


def _rectangle(x0, x1, y0, y1):
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]


def _overlap_area(shape, box):
    """The area of any simple polygon that lies within a convex one (Sutherland-Hodgman clipping)."""
    for a, b in geometry.sides(geometry.positive(box)):
        shape = geometry.clip(shape, a, b)
    return geometry.area(shape)


def _wall_boxes(wall):
    """Convex pieces covering a wall as it is drawn, pulled in by the slack."""
    if wall.get("path") is None or wall.get("thickness") is None:
        return []
    half = float(units.size(wall, "thickness")) / 2 - SLACK_M
    return [box for box, _, _ in walls.blocks(wall, half, 1.0)] if half > 0 else []


def _inside(point, outline):
    """True when the point is in the polygon or within the slack of its edge."""
    return geometry.within(point, outline) or any(geometry.point_gap(point, a, b) <= SLACK_M for a, b in geometry.sides(outline))


def base(item, elements):
    """The height of the underside above the floor: its own `base`, or the top of the piece it stands `on`. None if unknown."""
    seen, height = set(), 0.0
    while "on" in item:
        if item["on"] is None or item["on"] in seen:
            return None
        seen.add(item["on"])
        item = elements[item["on"]][1]
        own = size(item, elements, "height")
        if own is None:
            return None
        height += own
    return height + (_metres(item, "base") or 0.0)


def _disputed(item, elements, key):
    """True when the piece's own `key` and its product's differ by more than rounding."""
    own, maker = _metres(item, key), size({"product": item.get("product")}, elements, key)
    return None not in (own, maker) and abs(own - maker) > PRODUCT_SLACK_M


def _legs(shape, side):
    """A square leg just inside every outward corner of the footprint, or all of it when one would poke out."""
    turn, out = geometry.turn(shape), []
    for (a, _), (v, b) in zip(geometry.sides(shape[-1:] + shape[:-1]), geometry.sides(shape), strict=True):
        if turn * geometry.cross(a, v, b) <= 1e-12:
            continue
        ux, uy = (sum((p[n] - v[n]) / math.dist(p, v) for p in (a, b)) for n in (0, 1))
        size = math.hypot(ux, uy)
        x, y = v[0] + ux / size * side, v[1] + uy / size * side
        out.append(_rectangle(x - side / 2, x + side / 2, y - side / 2, y + side / 2))
    return out if all(_overlap_area(shape, leg) >= side * side * (1 - 1e-9) for leg in out) else [shape]


def model(item, shape, h):
    """A simple parametric model of one piece in its own frame, as blocks (plan polygon, underside, top): the footprint `shape` (front
    toward +y), 0 to `h` high."""
    (x0, *_, x1), (y0, *_, y1) = map(sorted, zip(*shape, strict=True))
    w, d, form = x1 - x0, y1 - y0, item["form"]
    top = min(0.03, h / 4)  # a board
    leg = min(0.05, w / 4, d / 4)
    back = min(0.06, d / 4)  # a back or headboard
    round_ = item.get("shape") == "round" and "outline" not in item

    def scaled(k):
        return [(x * k, y * k) for x, y in shape]

    if form in ("desk", "table"):
        stand = ([(scaled(0.5), 0, top), (scaled(0.12), top, h - top)] if round_ else [(part, 0, h - top) for part in _legs(shape, leg)])
        return [*stand, (shape, h - top, h)]
    if form == "lamp":
        return [(scaled(0.6), 0, h * 0.05), (scaled(0.1), h * 0.05, h * 0.7), (shape, h * 0.7, h)]
    if "outline" in item or round_:  # which side is the back of an odd shape is not said: its outline, filled
        return [(shape, 0, h)]
    if form == "shelving":
        side, count = min(0.03, w / 4), item.get("shelves", 2)
        board = min(top, h / (2 * max(count, 1)))  # however many, they do not run into each other
        lows = [(h - board) * (n / (count - 1) if count > 1 else 1) for n in range(count)]
        return [*((_rectangle(x, x + side, y0, y1), 0, h) for x in (x0, x1 - side)),
                *((_rectangle(x0 + side, x1 - side, y0, y1), low, low + board) for low in lows)]
    if form == "chair":
        seat = h * 0.45
        return [(shape, seat - top, seat), *((part, 0, seat - top) for part in _legs(shape, leg)),
                (_rectangle(x0, x1, y0, y0 + back), seat, h)]
    if form == "seating":
        seat, arm = h * 0.45, min(0.15, w / 8)
        return [(shape, 0, seat), (_rectangle(x0, x1, y0, y0 + d / 4), seat, h),
                *((_rectangle(x, x + arm, y0 + d / 4, y1), seat, h * 0.65) for x in (x0, x1 - arm))]
    if form == "bed":  # the headboard and the bed
        return [(_rectangle(x0, x1, y0, y0 + back), 0, h), (_rectangle(x0, x1, y0 + back, y1), 0, h * 0.6)]
    if form in ("cabinet", "wardrobe"):
        door, gap = min(0.02, d / 4), min(0.004, w / 10)
        return [(_rectangle(x0, x1, y0, y1 - door), 0, h), (_rectangle(x0, (x0 + x1 - gap) / 2, y1 - door, y1), 0, h),
                (_rectangle((x0 + x1 + gap) / 2, x1, y1 - door, y1), 0, h)]
    return [(shape, 0, h)]  # appliance, rug, other


def check(eid, item, f, elements, err):
    for key in SIZES:
        if _disputed(item, elements, key):
            err(f, item, key, f"{eid}.{key} and its product {item['product']} differ by more than 1 cm: "
                              "correct one, or name another product")
    if item.get("on") is not None:
        _check_stack(eid, item, f, elements, err)
    linked, linked_to = elements[item["device"]][:2] if item.get("device") is not None else (None, {})
    if linked not in (None, "devices", "equipment"):
        err(f, item, "device", f"{eid}.device: {shown_id(item['device'])} is not a dev- or eq- element")
        linked_to = {}
    for key, values in zip(("width", "depth"), zip(*own_outline(item) or [], strict=True), strict=False):
        stated = size(item, elements, key)
        if abs(max(values) + min(values)) > PRODUCT_SLACK_M:
            err(f, item, "outline", f"{eid}.outline must be centred on the piece: its {key} is not balanced around 0")
        elif stated is not None and abs(max(values) - min(values) - stated) > PRODUCT_SLACK_M:
            err(f, item, "outline", f"{eid}.outline and {key} differ by more than 1 cm")
    if item.get("room") is None:
        return
    room, where = elements[item["room"]][1], linked_to.get("room")
    if where not in (None, item["room"]) and "demolish" not in (item.get("status"), linked_to.get("status")):
        err(f, item, "device", f"{eid}.device: {shown_id(item['device'])} is in {where} but the piece is in {item['room']}: "
                               "correct the room of one of them, or leave `device` off this piece")
        return  # the room is in doubt, so nothing is measured against it
    if item.get("status") != "demolish":  # it may be left behind by the new outline or ceiling of its room, as a wall may
        _check_room(eid, item, f, room, elements, err)
    corners = footprint(item, elements)
    if not corners:
        return
    for wid, (kind, wall, _) in sorted(elements.items()):
        if kind == "walls" and wall.get("level") == room.get("level") and phase.meets(item.get("status"), phase.status(wall, elements)):
            if any(_overlap_area(corners, box) > 1e-9 for box in _wall_boxes(wall)):
                err(f, item, "at", f"{eid} crosses the face of {shown_id(wid)}: move, turn or resize it")


def _check_room(eid, item, f, room, elements, err):
    if not _disputed(item, elements, "height"):
        _check_height(eid, item, f, room, elements, err)
    if item.get("at") is None or room.get("outline") is None:
        return
    centre = geometry.point(item["at"])
    if not _inside(tuple(map(float, centre)), [(float(x), float(y)) for x, y in geometry.points(room["outline"], 3, "polygon")]):
        err(f, item, "at", f"{eid}.at is outside the outline of {item['room']}")
        return
    # exactly: a centre on a hole's edge is on the room's boundary, as allowed
    if hole := next((n for n, hole in enumerate(geometry.room_holes(room), 1) if geometry.locate(centre, hole) == "in"), None):
        err(f, item, "at", f"{eid}.at is inside hole {hole} of {item['room']}")


def _headroom(item, elements):
    """The heights of the ceiling at every corner it has over a piece, without end where nobody knows them. Of a piece so thin that
    `EDGE_M` all round leaves nothing it is the highest alone: a few centimetres decide what it is under."""
    def over(ring):
        found = ceilings.heights(geometry.convex([ring]), item["room"], elements, item.get("status"))
        return [geometry.height(high, p) for piece, high in found for p in piece]

    shape, whole = footprint(item, elements), _metres(elements[item["room"]][1], "height")
    whole = math.inf if whole is None else whole
    if not shape:
        return [whole]
    ring = geometry.positive(shape)
    inner = roofs.grown(ring, -EDGE_M)
    if inner and geometry.area(inner) > geometry.SLIVER_M:
        return over(inner) or [whole]
    return [max(over(ring), default=whole)]


def _check_height(eid, item, f, room, elements, err):
    """The top of a piece is not above the room's height or its ceilings there: the lowest over a piece that is as high all over, the
    highest over any other. One on a piece that is itself too high, or in another room, is not reported again. Of a piece with a `base`
    only its own height counts: a maker's includes the whole cord of a hanging lamp."""
    heights, own = _headroom(item, elements), _metres(item, "base")
    high = _metres(item, "height") if "base" in item else size(item, elements, "height")
    if high is None or ("base" in item and ("on" in item or own is None)):
        return
    under, ceiling = base(item, elements), (min if item.get("form") in BOXES else max)(heights)
    if under is None or under + high <= ceiling + HEADROOM_SLACK_M or (
            under and min(heights) - RECESS_M <= under <= max(heights) + RECESS_M):  # what stands on the floor does not hang from a slope
        return
    below = elements[item["on"]][1] if "on" in item else None
    if below is None or (under <= ceiling + HEADROOM_SLACK_M and below.get("room") == item["room"]
                         and not _disputed(below, elements, "height")):
        there = f"{ceiling:.4g} m high there: correct its height or place, or the ceiling (one cut to a slope is `form: other`)"
        whole = _metres(room, "height") == ceiling
        err(f, item, "height", f"{eid} reaches {under + high:.4g} m but {item['room']} is " + (
            f"{room['height'][:60]} high: correct its height, what is under it or the room's height" if whole else there))


def _check_stack(eid, item, f, elements, err):
    if "base" in item:
        err(f, item, "base", f"{eid}: give `base` or `on`, not both")
    below, seen = item["on"], {eid}
    while below is not None:
        if below in seen:
            err(f, item, "on", f"{eid}.on loops back")
            return
        seen.add(below)
        below = elements[below][1].get("on")
    direct = elements[item["on"]][1]
    if direct.get("room") != item.get("room"):
        err(f, item, "on", f"{eid}.on: {shown_id(item['on'])} is in another room")
        return
    if not phase.meets(item.get("status"), direct.get("status")):  # reported with all else that hangs on another (checks.py)
        return
    under = footprint(direct, elements)
    if under and item.get("at") is not None and not _inside(tuple(map(float, geometry.point(item["at"]))), under):
        err(f, item, "at", f"{eid}.at is not over {shown_id(item['on'])}, which it stands on")
