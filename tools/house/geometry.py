"""Plan geometry in a level's local frame: points, polylines and polygons written as lists of quantities.

A point is `[x, y]`, two lengths with units ("3.5 m", "4 ft 2 in" is not a quantity: write "50 in"). The frame is local to
the level: its origin and axes are the owner's choice, and nothing here ties it to a place on Earth. Areas and the touching and
crossing tests of straight lines are exact (`Fraction`, in metres), so they never depend on float rounding. Lengths, arcs (tested to
1e-9 m) and what only the drawings and models need (`within`, `clip`, `partings`) are floats.
"""

import math
from bisect import bisect_left
from fractions import Fraction
from itertools import chain, combinations, permutations

from . import units
from .redact import shown_value

MAX_POINTS = 500  # per shape: a house outline has dozens; the simplicity test is quadratic
MAX_QUANTITY_CHARS = 24  # a coordinate's text: bounds the digits, so exact-fraction arithmetic stays fast
MAX_COORD_M = 100_000  # |x| and |y| in metres: a level's local frame is a building, not a country (also keeps floats finite)
NOISE_M = Fraction(1, 10**9)  # what floats make of a size: part of every slack, so that what is off by just the slack passes
FIT_SLACK_M = 0.001 + NOISE_M  # an opening may run this far past a bend or the end of its wall: rounding


class GeometryError(ValueError):
    pass


class Misfit(GeometryError):
    """What does not fit together in an element, and the field to blame."""

    def __init__(self, key, why):
        super().__init__(why)
        self.key = key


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


def micro(x):
    """A length for a model file: rounded to the micrometre, and never `-0.0`."""
    return round(float(x), 6) + 0.0


def length(pts):
    """Path length in metres as a float (for checks with a tolerance; never stored)."""
    return sum(math.hypot(float(x2 - x1), float(y2 - y1)) for (x1, y1), (x2, y2) in zip(pts, pts[1:], strict=False))


def sides(ring):
    """The sides of a closed outline, as pairs of points."""
    return list(zip(ring, ring[1:] + ring[:1], strict=True))


def _shoelace(ring):
    """Twice the area of a closed outline, positive when it runs from +x toward +y; from its first point on, so that floats serve far
    from the origin too."""
    return sum(cross(ring[0], p, q) for p, q in zip(ring[1:], ring[2:], strict=False))


def turn(ring):
    """1 when a closed outline runs from +x toward +y (a positive shoelace sum), else -1."""
    return 1 if _shoelace(ring) > 0 else -1


def section(width, depth, shape=None):
    """A piece `width` by `depth` metres as an outline about its own middle: a rectangle, or when `round` the 32 corners of an ellipse."""
    if shape == "round":
        return [(width / 2 * math.cos(i * math.pi / 16), depth / 2 * math.sin(i * math.pi / 16)) for i in range(32)]
    return [(-width / 2, -depth / 2), (width / 2, -depth / 2), (width / 2, depth / 2), (-width / 2, depth / 2)]


def rotation(item):
    """How far a piece is turned in degrees, clockwise as drawn."""
    return float(units.size(item, "rotation", "angle") or 0)


def placed(shape, item):
    """A shape about its own middle, turned as the piece is and moved to where it is `at`: in the level's frame (metres)."""
    (cx, cy), turn = map(float, point(item["at"])), math.radians(rotation(item))
    return [(cx + x * math.cos(turn) - y * math.sin(turn), cy + x * math.sin(turn) + y * math.cos(turn)) for x, y in shape]


def positive(ring):
    """The outline listed so that its shoelace sum is positive."""
    return ring if turn(ring) > 0 else ring[::-1]


def area(pts):
    """Absolute area in m2 by the shoelace sum (exact)."""
    return abs(_shoelace(pts)) / 2


def cross(o, a, b):
    """Positive when o -> a -> b turns from +x toward +y, twice the area of the triangle."""
    return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])


def middle(rings):
    """The centre of what convex `rings` cover."""
    parts = [(abs(cross(ring[0], b, c)), ring[0], b, c) for ring in rings for b, c in zip(ring[1:], ring[2:], strict=False)]
    return [sum(twice * (a[k] + b[k] + c[k]) for twice, a, b, c in parts) / 3 / sum(twice for twice, *_ in parts) for k in (0, 1)]


def bend(before, after):
    """The tangent of half the turn from one direction to the next, positive when it turns from +x toward +y; huge when it folds back."""
    (ux, uy), (vx, vy) = before, after
    return math.tan(math.atan2(ux * vy - uy * vx, ux * vx + uy * vy) / 2)


def _on_segment(a, b, p):
    return min(a[0], b[0]) <= p[0] <= max(a[0], b[0]) and min(a[1], b[1]) <= p[1] <= max(a[1], b[1])


def segments_meet(a, b, c, d):
    """True when segment ab and segment cd share any point (touching included)."""
    d1, d2, d3, d4 = cross(c, d, a), cross(c, d, b), cross(a, b, c), cross(a, b, d)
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
            if cross(shared, far_i, far_j) == 0 and (_on_segment(shared, far_i, far_j) or _on_segment(shared, far_j, far_i)):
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
    return _edges_problem(sides(pts), closed=True)  # all-collinear folds back on itself


def polyline_problem(pts):
    """Why an open path is not usable (equal neighbours have no direction; a path may not cross, touch or fold onto itself)."""
    for a, b in zip(pts, pts[1:], strict=False):
        if [*map(float, a)] == [*map(float, b)]:  # every length and direction is worked out in floats
            return "has two equal points in a row"
    return _edges_problem(list(zip(pts, pts[1:], strict=False)), closed=False)


def corner_between(pts, lo, hi, sagittas=None):
    """True when the stretch lo..hi (metres along the path) runs across a bend, i.e. a vertex lies strictly inside it.

    A vertex between two straight segments in line is not a bend; one next to a curved segment always is (its tangent is not known)."""
    at = 0.0
    curved = sagittas or [0] * (len(pts) - 1)
    for i, ((x1, y1), (x2, y2)) in enumerate(zip(pts, pts[1:], strict=False)):
        at += arc_length((x1, y1), (x2, y2), curved[i])
        if i + 2 < len(pts) and float(lo) + FIT_SLACK_M < at < float(hi) - FIT_SLACK_M and (
                curved[i] or curved[i + 1] or cross(pts[i], pts[i + 1], pts[i + 2]) != 0):
            return True
    return False


MAX_HOLES = 32  # per element, and at most MAX_POINTS points over all of them, so the pairwise tests stay quick


def locate(p, pts):
    """`on`, `in` or `out`: where point p lies against a closed polygon (exact)."""
    inside = False
    for a, b in sides(pts):
        if cross(a, b, p) == 0 and _on_segment(a, b, p):
            return "on"
        if (a[1] > p[1]) != (b[1] > p[1]) and p[0] < a[0] + Fraction(p[1] - a[1]) * (b[0] - a[0]) / (b[1] - a[1]):
            inside = not inside
    return "in" if inside else "out"


def within(p, ring):
    """Whether point p lies in a closed outline, in floats; on its edge it may be either."""
    x, y, odd = *p, False
    for (x1, y1), (x2, y2) in sides(ring):
        if (y1 > y) != (y2 > y) and x < x1 + (y - y1) * (x2 - x1) / (y2 - y1):
            odd = not odd
    return odd


def _edges_meet(first, second):
    edges_b = sides(second)
    return any(_boxes_meet(a, b, c, d) and segments_meet(a, b, c, d)
               for a, b in sides(first) for c, d in edges_b)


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
    """The holes of an element, as lists of points."""
    return [points(hole, 3, "polygon") for hole in item.get("holes") or []]


def room_rings(item):
    """The outline of a room or a slab and its holes."""
    return [points(item["outline"], 3, "polygon"), *room_holes(item)]


def net_area(rings):
    """Area in m2 of an outline less its holes (exact); the holes are taken to be valid."""
    return area(rings[0]) - sum(map(area, rings[1:]))


def _strips(rings):
    """The sloping edges of an outline and its holes as (left x, right x, left y, right y, sign): the area is the signed sum of the
    strips under them. The signs follow the turn of each ring, which a hole reverses."""
    out = []
    for i, ring in enumerate(rings):
        sign = turn(ring) if i == 0 else -turn(ring)
        out += [(x1, x2, y1, y2, sign) if x1 < x2 else (x2, x1, y2, y1, -sign) for (x1, y1), (x2, y2) in sides(ring) if x1 != x2]
    return out


def shared_area(first, second):
    """Area in m2 that two shapes share (exact for `Fraction`s); each is `[outline, *holes]`, simple polygons, convex or not.

    What two strips share is the strip under the lower of their edges, so the shared area is a signed sum over pairs of edges."""
    total = 0
    others = sorted(_strips(second))
    lefts, widest = [strip[0] for strip in others], max(strip[1] - strip[0] for strip in others)
    for a0, a1, ay0, ay1, sign in _strips(first):
        slope = (ay1 - ay0) / (a1 - a0)
        for b0, b1, by0, by1, other in others[bisect_left(lefts, a0 - widest):bisect_left(lefts, a1)]:
            lo, hi = max(a0, b0), min(a1, b1)
            if lo >= hi:
                continue
            tilt = (by1 - by0) / (b1 - b0)
            left, right = ay0 + slope * (lo - a0), ay0 + slope * (hi - a0)
            over_l, over_r = left - by0 - tilt * (lo - b0), right - by0 - tilt * (hi - b0)  # how far the first lies above the second
            above = max(over_l, 0) + max(over_r, 0)
            if over_l * over_r < 0:  # they cross: only a triangle lies above
                above = above * above / (abs(over_l) + abs(over_r))
            total += sign * other * (hi - lo) * (left + right - above)
    return total / 2


# Convex pieces of the 3D model, in floats: lists of corners with a positive shoelace area.

SLIVER_M = 3e-6  # thinner than this is nothing: rounded to the micrometre for a model it could fold over


def kept(poly, values, slack):
    """The part of a polygon where a value is not below 0, given at each corner and even in between; within `slack` it is 0."""
    signs, out = [0.0 if abs(s) <= slack else s for s in values], []
    for p, q, s, t in zip(poly, poly[1:] + poly[:1], signs, signs[1:] + signs[:1], strict=True):
        if s >= 0:
            out.append(p)
        if s > 0 > t or s < 0 < t:
            out.append((p[0] + s / (s - t) * (q[0] - p[0]), p[1] + s / (s - t) * (q[1] - p[1])))
    return out


def clip(poly, a, b):
    """The part of a polygon to the left of the line a -> b (where `cross` is positive); a corner within 1 nm of the line is on it."""
    return kept(poly, [cross(a, b, p) for p in poly], 1e-9 * math.dist(a, b))


def convex_area(poly):
    """Area in m2 of a polygon with a positive shoelace area."""
    return _shoelace(poly) / 2


def triangles(poly):
    """Index triples of a simple polygon with a positive shoelace area, each of positive area too (ear clipping), or None."""
    left, out = list(range(len(poly))), []
    none = max(1e-12, 1e-15 * max(math.hypot(*p) for p in poly) * max(math.dist(poly[0], p) for p in poly))  # what floats make of no area
    while len(left) > 2:
        for n, b in enumerate(left):
            a, c = left[n - 1], left[(n + 1) % len(left)]
            corners = poly[a], poly[b], poly[c]
            if cross(*corners) > none and not any(
                    all(cross(corners[i - 1], corners[i], poly[p]) >= -none for i in range(3))
                    for p in left if p not in (a, b, c) and poly[p] not in corners):  # a bridge repeats vertices
                out.append((a, b, c))
                del left[n]
                break
        else:  # no ear: a vertex on a straight stretch adds no area
            for n, b in enumerate(left):
                if abs(cross(poly[left[n - 1]], poly[b], poly[left[(n + 1) % len(left)]])) <= none:
                    del left[n]
                    break
            else:
                return None
    return out


def _solid(poly):
    return convex_area(poly) > SLIVER_M / 2 * sum(math.dist(p, q) for p, q in sides(poly))


def _less(poly, other):
    """The convex pieces of `poly` outside `other`, cut along the edges of `other` in turn."""
    out = []
    for a, b in sides(other):
        out.append(clip(poly, b, a))
        poly = clip(poly, a, b)
    return [piece for piece in out if _solid(piece)]


def common(one, two):
    """What two convex polygons share, [] for nothing."""
    for a, b in sides(two):
        one = clip(one, a, b)
    return one if _solid(one) else []


def outside(poly, other):
    """The convex pieces of `poly` outside `other`, both convex: `poly` itself when they share nothing."""
    return _less(poly, other) if common(poly, other) else [poly]


def _pieces(ring):
    """An outline with a positive shoelace area as convex pieces: itself when it is one."""
    if all(cross(a, b, c) >= 0 for a, b, c in zip(ring, ring[1:] + ring[:1], ring[2:] + ring[:2], strict=True)):
        return [ring]
    return [piece for ear in triangles(ring) or [] if _solid(piece := [ring[n] for n in ear])]


def convex(rings):
    """An outline less its holes, `[outline, *holes]`, as convex pieces; none of an outline too fine for it."""
    pieces, *holes = (_pieces(positive([(float(x), float(y)) for x, y in ring])) for ring in rings)
    for part in chain(*holes):
        pieces = [left for piece in pieces for left in outside(piece, part)]
    return pieces


def partings(one, two):
    """The ways to part two convex polygons that overlap so that their pieces cover the same ground once: a list of (pieces of `one`,
    pieces of `two`), empty when they do not overlap. `one` or `two` is whole, or one line through the overlap cuts both."""
    both = common(one, two)
    if not both:
        return []
    out = [([one], _less(two, one)), (_less(one, two), [two])]
    ground = convex_area(one) + convex_area(two) - convex_area(both)
    for a, b in permutations(both, 2):
        halves = clip(one, a, b), clip(two, b, a)
        if sum(map(convex_area, halves)) > ground - 1e-9:
            out.append(tuple([half] if _solid(half) else [] for half in halves))
    return out


# Heights over the plan: a level is a number, a slope a plane (metres over the origin, metres up per metre of x, of y).

def height(slope, p):
    """The height of a level or a slope over a plan point."""
    return slope[0] + slope[1] * p[0] + slope[2] * p[1] if isinstance(slope, tuple) else slope


def lifted(slope, by):
    """A level or a slope `by` metres higher."""
    return (slope[0] + by, *slope[1:]) if isinstance(slope, tuple) else slope + by


def volume(poly, high):
    """The volume in m3 over convex ground up to a height."""
    return sum(cross(poly[0], p, q) * (height(high, poly[0]) + height(high, p) + height(high, q))
               for p, q in zip(poly[1:], poly[2:], strict=False)) / 6


def parted(poly, one, two):
    """Convex ground in two by which of two heights is the higher there: (where `one` is, or they are the same all over, where `two` is),
    [] for no ground."""
    over = [height(one, p) - height(two, p) for p in poly]
    if min(over, default=0.0) >= -1e-9:
        return poly, []
    halves = kept(poly, over, 1e-9), kept(poly, [-s for s in over], 1e-9)
    return next(((poly, []) if n else ([], poly) for n in (0, 1) if not _solid(halves[n])), halves)


def lowest(poly, heights, highest=False):
    """Convex ground cut so that one of the heights is the lowest (or the highest) all over each piece: [(piece, that height)]."""
    out = []
    for i, own in enumerate(heights):
        piece = poly
        for j, other in enumerate(heights):
            pair = (own, other) if highest else (other, own)
            if i != j:
                piece = parted(piece, *pair)[0] if i < j else parted(piece, *pair[::-1])[1]
        out += [(piece, own)] if piece else []
    return out


def filled(poly, lows, highs):
    """Convex ground filled from the highest of `lows` to the lowest of `highs`, as blocks (convex ground, its underside, its top)."""
    found = [(parted(piece, high, low)[0], low, high) for ground, high in lowest(poly, highs) for piece, low in lowest(ground, lows, True)]
    return [(piece, low, high) for piece, low, high in found if any(height(high, p) - height(low, p) > SLIVER_M for p in piece)]


def shell(under, over):
    """The faces of a solid between two flat rings of (x, y, height) with their corners in pairs. They look outward when `under`, seen from
    `over`, runs as a positive outline does on the plan."""
    return [under, over[::-1], *([p, over_p, over_q, q] for (p, q), (over_p, over_q) in zip(sides(under), sides(over), strict=True))]


def point_gap(p, a, b):
    """The distance in metres from p to the segment a-b (floats)."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    t = max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / (dx * dx + dy * dy))) if dx or dy else 0.0
    return math.hypot(p[0] - a[0] - t * dx, p[1] - a[1] - t * dy)


def near(path, outline, reach):
    """True when an open path comes within `reach` metres of an outline or runs inside it (floats: for checks with a tolerance)."""
    line, ring = ([(float(x), float(y)) for x, y in shape] for shape in (path, outline))
    if any(min(p[k] for p in one) - max(p[k] for p in two) > reach for one, two in ((line, ring), (ring, line)) for k in (0, 1)):
        return False
    if locate(path[0], outline) != "out":
        return True
    return any(segments_meet(a, b, c, d) or min(point_gap(a, c, d), point_gap(b, c, d), point_gap(c, a, b), point_gap(d, a, b)) <= reach
               for a, b in zip(line, line[1:], strict=False) for c, d in sides(ring))


def strays(ring, outline, reach):
    """True when a place on the edge of a ring is more than `reach` metres outside an outline (floats). No place on a stretch is farther out
    than its middle plus half its length, so stretches are halved until that says enough. Missed is at most 5 cm too much, or 1/2000 of
    a perimeter of more than 100 m."""
    own, other = ([(float(x), float(y)) for x, y in shape] for shape in (ring, outline))
    least = max(0.05, length([*own, own[0]]) / 2000)

    def out(p):
        return min(point_gap(p, a, b) for a, b in sides(other)) * (-1 if within(p, other) else 1)

    if max(map(out, own)) > reach:
        return True
    todo = sides(own)
    while todo:
        p, q = todo.pop()
        middle, half = ((p[0] + q[0]) / 2, (p[1] + q[1]) / 2), math.dist(p, q) / 2
        if (off := out(middle)) > reach:
            return True
        if off + half > reach and half > least:
            todo += [(p, middle), (middle, q)]
    return False


# Curved walls. A wall's `bulges` has one entry per segment of its path: the sagitta of that segment, the distance from the middle of
# the chord to the middle of the arc. 0 is straight; positive bows to the left of the direction of travel as drawn on the page
# (x right, y down), negative to the right. At most half the chord, so an arc is never more than half a circle.

MAX_CURVES = 8  # curved segments per wall: each is drawn as up to MAX_ARC_STEPS short straight pieces, and the simplicity test is quadratic
ARC_STEPS = 32  # least pieces of a half circle; a smaller arc gets proportionally fewer
ARC_GAP_M = 0.0025  # how far a piece may lie off its arc: as far as those of a half circle of 2 m radius do
MAX_ARC_STEPS = 128  # enough for that up to a half circle of 33 m radius


def bulges(wall, n_segments):
    """The sagittas of a wall as exact `Fraction`s, `None` when it has none, or raises `GeometryError` saying what is wrong."""
    if "bulges" not in wall:
        return None
    raw = wall["bulges"]
    if not isinstance(raw, list) or len(raw) != n_segments:
        raise GeometryError(f"bulges has one length per segment of the path ({n_segments}), got {shown_value(raw)}")
    if any(isinstance(v, str) and len(v) > MAX_QUANTITY_CHARS for v in raw):
        raise GeometryError(f"a bulge is longer than {MAX_QUANTITY_CHARS} characters (too many digits)")
    try:
        return [units.to_si(v, "length") for v in raw]
    except units.UnitError as e:
        raise GeometryError(str(e)) from None


def _arc(a, b, s):
    """(radius, whole angle) of the arc over chord a-b with sagitta |s|, as floats: tan(angle / 4) = 2 s / chord."""
    chord = math.hypot(float(b[0] - a[0]), float(b[1] - a[1]))
    if chord == 0:
        raise GeometryError("a curved segment has no length")
    angle = 4 * math.atan(2 * abs(float(s)) / chord)
    return chord / (2 * math.sin(angle / 2)), angle


def curve_problem(path, sagittas):
    """Why the bulges do not fit a path (a bulge over half the chord, or too many curved segments), else None."""
    if sagittas is None:
        return None
    curved = 0
    for (a, b), s in zip(zip(path, path[1:], strict=False), sagittas, strict=True):
        if s:
            curved += 1
            chord2 = (b[0] - a[0]) ** 2 + (b[1] - a[1]) ** 2
            if abs(s) < Fraction(1, 1000):
                return "has a bulge under 1 mm: write 0 m for a straight segment"
            if 4 * s * s > chord2:
                if abs(s) > 10**6:
                    return "has a bulge far over half its chord: at most half the chord"
                return f"has a bulge of {float(abs(s)):.3f} m on a chord of {math.sqrt(chord2):.3f} m: at most half the chord"
    return f"has {curved} curved segments; at most {MAX_CURVES}" if curved > MAX_CURVES else None


def arc_length(a, b, s):
    """Length in metres (float) of the segment a-b with sagitta s (exact); a straight one is its chord."""
    if not s:
        return math.hypot(float(b[0] - a[0]), float(b[1] - a[1]))
    radius, angle = _arc(a, b, s)
    return radius * angle


def curved_length(path, sagittas):
    """Path length in metres as a float, along the arcs."""
    if sagittas is None:
        return length(path)
    return sum(arc_length(a, b, s) for (a, b), s in zip(zip(path, path[1:], strict=False), sagittas, strict=True))


def circle(a, b, s):
    """(centre x, centre y, radius, first angle, signed sweep) of the arc over chord a-b with sagitta s, as floats."""
    radius, angle = _arc(a, b, s)
    ax, ay, bx, by = float(a[0]), float(a[1]), float(b[0]), float(b[1])
    dx, dy = bx - ax, by - ay
    chord, sag = math.hypot(dx, dy), abs(float(s))
    side = 1 if s > 0 else -1
    nx, ny = side * dy / chord, -side * dx / chord  # the unit normal toward the bulge (page-left for a positive one)
    mx, my = (ax + bx) / 2, (ay + by) / 2
    cx, cy = mx - nx * (radius - sag), my - ny * (radius - sag)  # the centre lies on the far side of the chord from the bulge
    first = math.atan2(ay - cy, ax - cx)
    middle = math.atan2(my + ny * sag - cy, mx + nx * sag - cx)
    sweep = 2 * ((middle - first + math.pi) % (2 * math.pi) - math.pi)  # the way round that passes the bulge
    return cx, cy, radius, first, sweep


def flat_arc(a, b, arc):
    """The points along a `circle` over chord a-b that cut it in short straight pieces, a and b as they are.

    A piece spans at most 180 / ARC_STEPS degrees, and less on a wide arc, to lie within ARC_GAP_M of it (radius * angle² / 8)."""
    cx, cy, radius, first, sweep = arc
    near = math.ceil(abs(sweep) * math.sqrt(radius / (8 * ARC_GAP_M)))
    steps = max(2, math.ceil(abs(sweep) / math.pi * ARC_STEPS), min(near, MAX_ARC_STEPS))
    return [a, *((cx + radius * math.cos(first + sweep * k / steps), cy + radius * math.sin(first + sweep * k / steps))
                 for k in range(1, steps)), b]


def flatten(path, sagittas):
    """The path with every arc replaced by short straight pieces: a list of (x, y), the original vertices as they were."""
    out = [path[0]]
    for a, b, s in zip(path, path[1:], sagittas or [0] * (len(path) - 1), strict=False):
        out += flat_arc(a, b, circle(a, b, s))[1:] if s else [b]
    return out


_EPS = 1e-9  # metres: points closer than this are the same point in the arc crossing test


def _on_arc(arc, px, py):
    cx, cy, _, first, sweep = arc
    turned = ((math.atan2(py - cy, px - cx) - first) * (1 if sweep > 0 else -1)) % (2 * math.pi)
    return turned <= abs(sweep) + 1e-12 or turned >= 2 * math.pi - 1e-12


def line_arc_points(a, b, arc):
    """Where the straight segment a-b meets the arc (list of (x, y))."""
    cx, cy, r, _, _ = arc
    ax, ay, bx, by = float(a[0]), float(a[1]), float(b[0]), float(b[1])
    dx, dy = bx - ax, by - ay
    length2 = dx * dx + dy * dy
    if not length2:
        return []
    along = ((cx - ax) * dx + (cy - ay) * dy) / length2  # where the foot of the centre lies on the segment
    foot = (ax + along * dx, ay + along * dy)
    h = math.hypot(foot[0] - cx, foot[1] - cy)
    if h > r + _EPS:
        return []
    half = math.sqrt(max(0.0, r * r - h * h)) / math.sqrt(length2)
    slack = _EPS / math.sqrt(length2)
    found = []
    for t in {along - half, along + half}:
        if -slack <= t <= 1 + slack:
            x, y = ax + t * dx, ay + t * dy
            if _on_arc(arc, x, y):
                found.append((x, y))
    return found


def arc_arc_points(one, two):
    """Where two arcs meet; arcs of one circle that overlap give a point of the overlap."""
    (x1, y1, r1, f1, w1), (x2, y2, r2, f2, w2) = one, two
    d = math.hypot(x2 - x1, y2 - y1)
    if d < _EPS:
        if abs(r1 - r2) > _EPS:
            return []
        ends = [(x1 + r1 * math.cos(f1 + w1 * k), y1 + r1 * math.sin(f1 + w1 * k)) for k in (0, 1)]
        ends += [(x2 + r2 * math.cos(f2 + w2 * k), y2 + r2 * math.sin(f2 + w2 * k)) for k in (0, 1)]
        return [p for p in ends if _on_arc(one, *p) and _on_arc(two, *p)]
    if d > r1 + r2 + _EPS or d < abs(r1 - r2) - _EPS:
        return []
    along = (r1 * r1 - r2 * r2 + d * d) / (2 * d)
    h = math.sqrt(max(0.0, r1 * r1 - along * along))
    mx, my = x1 + along * (x2 - x1) / d, y1 + along * (y2 - y1) / d
    points = [(mx + h * (y2 - y1) / d, my - h * (x2 - x1) / d), (mx - h * (y2 - y1) / d, my + h * (x2 - x1) / d)]
    return [p for p in points if _on_arc(one, *p) and _on_arc(two, *p)]


def curves_cross(path, sagittas):
    """True when the true arcs (not their flattened pieces) cross or touch another segment of the path, other than at the shared vertex.

    Straight segments against each other are the job of `polyline_problem`; this finds what involves an arc."""
    if sagittas is None or not any(sagittas):
        return False
    segments = [(a, b, circle(a, b, s) if s else None) for (a, b), s in zip(zip(path, path[1:], strict=False), sagittas, strict=True)]
    for i, (a1, b1, arc1) in enumerate(segments):
        for j in range(i + 1, len(segments)):
            a2, b2, arc2 = segments[j]
            if arc1 is None and arc2 is None:
                continue
            if arc1 is not None and arc2 is not None:
                points = arc_arc_points(arc1, arc2)
            elif arc1 is not None:
                points = line_arc_points(a2, b2, arc1)
            else:
                points = line_arc_points(a1, b1, arc2)
            shared = (float(b1[0]), float(b1[1])) if j == i + 1 else None
            if any(shared is None or math.hypot(x - shared[0], y - shared[1]) > 1e-6 for x, y in points):
                return True
    return any(_cusp(one, two) for one, two in zip(segments, segments[1:], strict=False) if one[2] or two[2])


def heading(segment, end):
    """The unit direction a segment (a, b, arc or None) travels at its end (True) or start (False)."""
    a, b, arc = segment
    if arc is None:
        dx, dy = float(b[0] - a[0]), float(b[1] - a[1])
        return dx / math.hypot(dx, dy), dy / math.hypot(dx, dy)
    _, _, _, first, sweep = arc
    angle = first + (sweep if end else 0.0)
    turn = 1 if sweep > 0 else -1
    return -math.sin(angle) * turn, math.cos(angle) * turn


def _cusp(one, two):
    """True when `two` leaves the shared vertex straight back along the way `one` came: a spike of no angle."""
    (ux, uy), (vx, vy) = heading(one, True), heading(two, False)
    return abs(ux * vy - uy * vx) < 1e-9 and ux * vx + uy * vy < 0


def wall_length(wall):
    """The length of a wall along its path in metres, as a float."""
    path = points(wall["path"], 2, "polyline")
    return curved_length(path, bulges(wall, len(path) - 1))


def curve_clash(path, sagittas):
    """Why a curved path touches itself, else None: the flattened pieces cross or touch, or the true arcs do."""
    flat = polyline_problem(flatten(path, sagittas))
    if flat:
        return flat
    return "an arc crosses, touches or folds back on another segment" if curves_cross(path, sagittas) else None


def wall_sagittas(wall, path):
    """The usable arcs of a wall (a list of exact sagittas) or None: drawing and placing never fail on a curve `check` reports."""
    try:
        sagittas = bulges(wall, len(path) - 1)
    except GeometryError:
        return None
    return None if not sagittas or not any(sagittas) or curve_problem(path, sagittas) or curves_cross(path, sagittas) else sagittas
