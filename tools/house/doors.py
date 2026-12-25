"""How a door hangs: the jamb its hinge is on and the side of the wall it opens to (docs/spec-format.md "Doors").

`hinge` is the jamb nearer the start or the end of the wall's path; `swing` is the side of the wall, left or right of the path as
drawn on the page (the left of a positive bulge). Both or neither: without them nothing is drawn or derived."""

import math

from . import geometry, units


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
