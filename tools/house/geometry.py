"""Plan geometry in a level's local frame: points, polylines and polygons written as lists of quantities.

A point is `[x, y]`, two lengths with units ("3.5 m", "4 ft 2 in" is not a quantity: write "50 in"). The frame is local to
the level: its origin and axes are the owner's choice, and nothing here ties it to a place on Earth. Areas and the touching and
crossing tests are exact (`Fraction`, in metres), so they never depend on float rounding; only a path length is a float.
"""

import math
from fractions import Fraction
from itertools import combinations

from . import units
from .redact import shown_value


MAX_POINTS = 500  # per shape: a house outline has dozens; the simplicity test is quadratic
MAX_QUANTITY_CHARS = 24  # a coordinate's text: bounds the digits, so exact-fraction arithmetic stays fast
MAX_COORD_M = 100_000 # |x| and |y| in metres: a level's local frame is a building, not a country (also keeps floats finite)


class GeometryError(ValueError):
    pass


def point(value):
    """(x, y) in metres from `["1 m", "2 ft"]`."""
    if not isinstance(value, list) or len(value) != 2:
        raise GeometryError(f"a point is a list of two lengths, got {shown_value(value)}")
    if any(isinstance(v, str) and len(v) > MAX_QUANTITY_CHARS for v in value):
        raise GeometryError(f"a coordinate is longer than {MAX_QUANTITY_CHARS} characters (too many digits)")
    try:
        xy = tuple(units.to_si(v, "length") for v in value)
    except units.UnitError as e:
        raise GeometryError(str(e)) from None
    if any(abs(v) > MAX_COORD_M for v in xy):
        raise GeometryError(f"a coordinate is farther than {MAX_COORD_M // 1000} km from the origin")
    return xy


def points(value, least, what):
    if not isinstance(value, list) or len(value) < least:
        raise GeometryError(f"a {what} is a list of at least {least} points, got {shown_value(value)}")
    if len(value) > MAX_POINTS:
        raise GeometryError(f"a {what} has {len(value)} points; at most {MAX_POINTS} (split it)")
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


def _boxes_meet(a, b, c, d):
    return (min(a[0], b[0]) <= max(c[0], d[0]) and min(c[0], d[0]) <= max(a[0], b[0])
            and min(a[1], b[1]) <= max(c[1], d[1]) and min(c[1], d[1]) <= max(a[1], b[1]))


def _edges_problem(edges, closed):
    """`crosses or touches itself` / `folds back on itself` for a list of edges (a closed outline or an open path)."""
    n = len(edges)
    for (i, (a, b)), (j, (c, d)) in combinations(enumerate(edges), 2):
        if j == i + 1 or (closed and i == 0 and j == n - 1):
            # neighbours share one end point; they overlap only if collinear and folded back on each other
            shared = b if j == i + 1 else a
            far_i, far_j = (a if shared == b else b), (d if shared == c else c)
            if _cross(shared, far_i, far_j) == 0 and (_on_segment(shared, far_i, far_j) or _on_segment(shared, far_j, far_i)):
                return "folds back on itself"
        elif _boxes_meet(a, b, c, d) and segments_meet(a, b, c, d):
            return "crosses or touches itself"
    return None


def polygon_problem(pts):
    """Why a closed outline is not a simple polygon, else None. The closing edge is implied: do not repeat the first point."""
    first = {}
    for i, p in enumerate(pts):
        if p in first:
            return f"repeats a point (points {first[p] + 1} and {i + 1}; the outline closes by itself: do not repeat the first point)"
        first[p] = i
    return _edges_problem(list(zip(pts, pts[1:] + pts[:1], strict=True)), closed=True)  # all-collinear folds back on itself


def polyline_problem(pts):
    """Why an open path is not usable (equal neighbours have no direction; a path may not cross, touch or fold onto itself)."""
    for a, b in zip(pts, pts[1:], strict=False):
        if a == b:
            return "has two equal points in a row"
    return _edges_problem(list(zip(pts, pts[1:], strict=False)), closed=False)


def corner_between(pts, lo, hi, slack=0.001):
    """True when the stretch lo..hi (metres along the path) runs across a bend, i.e. a vertex lies strictly inside it."""
    at = 0.0
    for i, ((x1, y1), (x2, y2)) in enumerate(zip(pts, pts[1:], strict=False)):
        at += math.hypot(float(x2 - x1), float(y2 - y1))
        if i + 2 < len(pts) and float(lo) + slack < at < float(hi) - slack and _cross(pts[i], pts[i + 1], pts[i + 2]) != 0:
            return True  # a straight-through vertex is not a bend
    return False


MAX_HOLES = 32  # per room, and at most MAX_POINTS points over all of them, so the pairwise tests stay quick


def locate(p, pts):
    """`on`, `in` or `out`: where point p lies against a closed polygon (exact)."""
    inside = False
    for a, b in zip(pts, pts[1:] + pts[:1], strict=True):
        if _cross(a, b, p) == 0 and _on_segment(a, b, p):
            return "on"
        if (a[1] > p[1]) != (b[1] > p[1]) and p[0] < a[0] + Fraction(p[1] - a[1]) * (b[0] - a[0]) / (b[1] - a[1]):
            inside = not inside
    return "in" if inside else "out"


def _edges_meet(first, second):
    edges_b = list(zip(second, second[1:] + second[:1], strict=True))
    return any(_boxes_meet(a, b, c, d) and segments_meet(a, b, c, d)
               for a, b in zip(first, first[1:] + first[:1], strict=True) for c, d in edges_b)


def holes_problems(outline, holes):
    """(index, reason) for each hole not strictly inside the outline or meeting an earlier hole; every polygon is simple."""
    out = []
    for i, hole in enumerate(holes):
        if _edges_meet(hole, outline):
            out.append((i, "touches or crosses the outline"))
        elif locate(hole[0], outline) != "in":
            out.append((i, "is not inside the outline"))
        for j in range(i):
            if _edges_meet(hole, holes[j]):
                out.append((i, f"touches or crosses holes[{j}]"))
            elif locate(hole[0], holes[j]) == "in":
                out.append((i, f"lies inside holes[{j}]"))
            elif locate(holes[j][0], hole) == "in":
                out.append((i, f"encloses holes[{j}]"))
    return out


def too_many(raw):
    """True when a list of holes is longer than MAX_HOLES or has more than MAX_POINTS points in all (checked before any parsing)."""
    return len(raw) > MAX_HOLES or sum(len(h) for h in raw if isinstance(h, list)) > MAX_POINTS


def room_holes(item):
    """The holes of a room that parse as simple polygons, as lists of points; a malformed one is the field check's to report."""
    raw = item.get("holes")
    found = []
    for hole in raw if isinstance(raw, list) and not too_many(raw) else []:
        try:
            pts = points(hole, 3, "polygon")
        except GeometryError:
            continue
        if not polygon_problem(pts):
            found.append(pts)
    return found


def usable_holes(item, outline):
    """All the holes of a room when every one parses, there are not too many and they pass `holes_problems`; else None."""
    raw = item.get("holes", [])
    if not isinstance(raw, list) or too_many(raw):
        return None
    holes = room_holes(item)
    return holes if len(holes) == len(raw) and not holes_problems(outline, holes) else None


def net_area(outline, holes):
    """Area in m2 of the outline less its holes (exact); the holes are taken to be valid."""
    return area(outline) - sum(area(h) for h in holes)
