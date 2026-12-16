"""Plan geometry in a level's local frame: points, polylines and polygons written as lists of quantities.

A point is `[x, y]`, two lengths with units ("3.5 m", "4 ft 2 in" is not a quantity: write "50 in"). The frame is local to
the level: its origin and axes are the owner's choice, and nothing here ties it to a place on Earth. Areas and the touching and
crossing tests are exact (`Fraction`, in metres), so they never depend on float rounding; only a path length is a float.
"""

import math
from itertools import combinations

from . import units


class GeometryError(ValueError):
    pass


def point(value):
    """(x, y) in metres from `["1 m", "2 ft"]`."""
    if not isinstance(value, list) or len(value) != 2:
        raise GeometryError(f"a point is a list of two lengths, got {value!r}")
    try:
        return tuple(units.to_si(v, "length") for v in value)
    except units.UnitError as e:
        raise GeometryError(str(e)) from None


def points(value, least, what):
    if not isinstance(value, list) or len(value) < least:
        raise GeometryError(f"a {what} is a list of at least {least} points, got {value!r}")
    return [point(p) for p in value]


def length(pts):
    """Path length in metres as a float (for checks with a tolerance; never stored)."""
    return sum(math.hypot(float(x2 - x1), float(y2 - y1)) for (x1, y1), (x2, y2) in zip(pts, pts[1:], strict=False))


def area(pts):
    """Absolute area in m2 by the shoelace sum (exact)."""
    s = sum(x1 * y2 - x2 * y1 for (x1, y1), (x2, y2) in zip(pts, pts[1:] + pts[:1], strict=True))
    return abs(s) / 2


def _cross(o, a, b):
    return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])


def _on_segment(a, b, p):
    return min(a[0], b[0]) <= p[0] <= max(a[0], b[0]) and min(a[1], b[1]) <= p[1] <= max(a[1], b[1])


def segments_meet(a, b, c, d):
    """True when segment ab and segment cd share any point (touching included)."""
    d1, d2, d3, d4 = _cross(c, d, a), _cross(c, d, b), _cross(a, b, c), _cross(a, b, d)
    if ((d1 > 0 > d2) or (d1 < 0 < d2)) and ((d3 > 0 > d4) or (d3 < 0 < d4)):
        return True
    return ((d1 == 0 and _on_segment(c, d, a)) or (d2 == 0 and _on_segment(c, d, b))
            or (d3 == 0 and _on_segment(a, b, c)) or (d4 == 0 and _on_segment(a, b, d)))


def polygon_problem(pts):
    """Why a closed outline is not a simple polygon, else None. The closing edge is implied: do not repeat the first point."""
    if len(set(pts)) != len(pts):
        return "repeats a point (the outline closes by itself: do not repeat the first point)"
    edges = list(zip(pts, pts[1:] + pts[:1], strict=True))
    for (i, (a, b)), (j, (c, d)) in combinations(enumerate(edges), 2):
        adjacent = j == i + 1 or (i == 0 and j == len(edges) - 1)
        if adjacent:
            # neighbours share one end point; they overlap only if collinear and folded back on each other
            shared = b if j == i + 1 else a
            far_i, far_j = (a if shared == b else b), (d if shared == c else c)
            if _cross(shared, far_i, far_j) == 0 and (_on_segment(shared, far_i, far_j) or _on_segment(shared, far_j, far_i)):
                return "folds back on itself"
        elif segments_meet(a, b, c, d):
            return "crosses or touches itself"
    if area(pts) == 0:
        return "has no area (all points on one line)"
    return None


def polyline_problem(pts):
    """Why an open path is not usable (a repeated neighbour has no direction), else None."""
    for a, b in zip(pts, pts[1:], strict=False):
        if a == b:
            return "has two equal points in a row"
    return None
