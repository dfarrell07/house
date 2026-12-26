"""How a door hangs: the jamb its hinge is on and the side of the wall it opens to (docs/spec-format.md "Doors").

`hinge` is the jamb nearer the start or the end of the wall's path; `swing` is the side of the wall, left or right of the path as
drawn on the page (the left of a positive bulge). Both or neither: without them nothing is drawn or derived."""

import math

from . import furnishings, geometry, phase, units
from .furnishings import SLACK_M

OPEN = 90.0  # degrees: as far as a door is taken to turn


def check(eid, item, f, err):
    given = [k for k in ("hinge", "swing") if k in item]
    if given and item.get("form") in ("window", "passage"):
        err(f, item, given[0], f"{eid}.{given[0]}: only a door has a hinge and a swing, and this is a {item['form']}")
    elif len(given) == 1:
        err(f, item, given[0], f"{eid}: give `hinge` (the jamb it hangs on) and `swing` (the side it opens to) together, "
                               "or neither when one is unknown")


def hang(item, wall):
    """The leaf of a door in metres as floats, (hinge, along, out, length), or None when the spec does not say how it hangs.

    `hinge` is the corner of its jamb at the wall face on the swing side, `along` the unit direction of the shut leaf (to the same
    corner of the other jamb, so a chord on a curved wall) and `out` that of the leaf open at 90 degrees."""
    if item.get("hinge") not in ("start", "end") or item.get("swing") not in ("left", "right") or "path" not in wall:
        return None
    path = geometry.points(wall["path"], 2, "polyline")
    offset, width, thick = (float(units.to_si(v, "length")) for v in (item["offset"], item["width"], wall["thickness"]))
    sagittas = geometry.wall_sagittas(wall, path)
    (ax, ay), (mx, my), (bx, by) = (geometry.point_along(path, sagittas, offset + width * k) for k in (0, 0.5, 1))
    chord = math.hypot(bx - ax, by - ay)
    if not chord:
        return None
    ux, uy = (bx - ax) / chord, (by - ay) / chord
    # on an arc each jamb is square to the curve, so half the arc's angle off the chord's normal
    lean = 2 * math.atan(2 * ((mx - ax) * uy - (my - ay) * ux) / chord)
    side = 1 if item["swing"] == "left" else -1
    out, half = (side * uy, -side * ux), side * thick / 2
    back, up = half * math.sin(lean), half * math.cos(lean)
    length = chord + 2 * back
    if length <= 0:  # the inside of a bend tighter than the wall is thick
        return None
    if item["hinge"] == "start":
        return (ax - ux * back + uy * up, ay - uy * back - ux * up), (ux, uy), out, length
    return (bx + ux * back + uy * up, by + uy * back - ux * up), (-ux, -uy), out, length


def tips(hung):
    """The end of the leaf when shut and when open at 90 degrees."""
    (x, y), along, out, length = hung
    return [(x + dx * length, y + dy * length) for dx, dy in (along, out)]


def reach(hung):
    """The corners of the square on the shut and the open leaf, which holds all the leaf passes over."""
    (x, y), (dx, dy), (ex, ey), length = hung
    return [(x, y), *tips(hung), (x + (dx + ex) * length, y + (dy + ey) * length)]


def _angles(a, b, far):
    """The angles (degrees from the shut leaf) at the two ends of what the segment a-b has within a leaf's sweep, none when it stays out.

    The sweep is convex and holds the hinge at its corner, so along the segment the angle only grows or only falls."""
    (ax, ay), (dx, dy) = a, (b[0] - a[0], b[1] - a[1])
    square = dx * dx + dy * dy
    along = ax * dx + ay * dy
    inside = along * along - square * (ax * ax + ay * ay - far * far)  # negative: the line misses the circle
    if not square or inside < 0:
        return []
    low, high = max(0.0, (-along - math.sqrt(inside)) / square), min(1.0, (-along + math.sqrt(inside)) / square)
    for start, end in ((ax - SLACK_M, b[0] - SLACK_M), (ay, b[1])):  # past the hinge, and on the swing side of the wall face
        if start < 0 and end < 0:
            return []
        if start < 0:
            low = max(low, start / (start - end))
        elif end < 0:
            high = min(high, start / (start - end))
    if low > high:
        return []
    return [math.degrees(math.atan2(max(ay + t * dy, 0.0), ax + t * dx)) for t in (low, high)]


def turn(hung, shape):
    """How far the leaf turns (degrees, at most 90) before it meets a polygon: the smallest angle at which any of it lies in the sweep.

    A piece may touch the jambs or pass them by the slack of 1 mm, as it may a wall face."""
    (hx, hy), (ux, uy), (vx, vy), length = hung
    own = [((x - hx) * ux + (y - hy) * uy, (x - hx) * vx + (y - hy) * vy) for x, y in shape]  # x along the shut leaf, y the way it opens
    far = length - SLACK_M
    if geometry.locate((far, 0.0), own) == "in":  # it covers the shut leaf's end, perhaps the whole sweep
        return 0.0
    return min([OPEN, *(angle for a, b in zip(own, own[1:] + own[:1], strict=True) for angle in _angles(a, b, far))])


def opens(item, elements):
    """How far a door turns before its leaf meets a piece of furniture on its level, in degrees up to 90, or None when unknown.

    Left out: rugs, a piece known to start at or above the door's head, one whose size nobody has measured, and one that is not in the
    house together with the door (`phase.meets`)."""
    wall = elements.get(item.get("wall"), ("", {}))[1]
    hung = hang(item, wall)
    if hung is None:
        return None
    head = float(units.to_si(item["head"], "length")) - SLACK_M
    rooms = {e for e, (kind, room, _) in elements.items() if kind == "rooms" and room.get("level") == wall["level"]}
    least, own = OPEN, phase.status(item, elements)
    for kind, piece, _ in elements.values():
        if (kind != "furnishings" or piece["form"] == "rug" or piece["room"] not in rooms
                or not phase.meets(own, piece.get("status"))):
            continue
        base, shape = furnishings.base(piece, elements), furnishings.footprint(piece, elements)
        if shape and (base is None or base < head):
            least = min(least, turn(hung, shape))
    return round(least, 6)
