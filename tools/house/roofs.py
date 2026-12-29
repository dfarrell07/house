"""Roofs: the sloping planes over an outline, their heights, area and solid, and the checks (docs/spec-format.md "Roofs").

A plane rises from a low side of the `outline` at the roof's one pitch, and the roof is the lowest of its planes at every point: one for
a `shed`, two that face each other for a `gable`, one per side for a `hip`, a level one for a `flat` roof. `eaves` and `ridge` are
heights of the underside over the `outline`, before the `overhang` carries the planes on past it."""

import math
from fractions import Fraction

from . import geometry, units
from .geometry import Misfit

SLACK_M = 0.05 + geometry.NOISE_M  # a stated ridge and pitch agree when the ridge is off by this or less ...
SLACK_DEG = 1.0  # ... or the pitch is
DEEP_M = 1.0  # a roof whose thickness nobody measured may reach this far up from its underside
SAME_M = 3e-6  # corners of two planes this near are one corner


def _size(item, key, dim="length"):
    found = units.size(item, key, dim)
    return None if found is None else float(found)


def _outline(item):
    """The corners as exact metres; raises when the form does not fit them."""
    pts, form = geometry.points(item["outline"], 3, "polygon"), item["form"]
    if min(math.dist(p, q) for p, q in geometry.sides(pts)) < 0.001:
        raise Misfit("outline", "has a side shorter than 1 mm")
    turns = {geometry.cross(a, b, c) > 0 if geometry.cross(a, b, c) else None
             for a, b, c in zip(pts, pts[1:] + pts[:1], pts[2:] + pts[:2], strict=True)}
    if form in ("gable", "hip") and None in turns:
        raise Misfit("outline", f"of a {form} roof has a point on a straight side: leave it out")
    if form == "gable" and (len(pts) != 4 or len(turns) > 1):
        raise Misfit("outline", "of a gable roof has four corners: write one roof per wing, or a shed roof per plane")
    if form == "hip" and len(turns) > 1:
        raise Misfit("outline", "of a hip roof turns the same way at every corner: write one roof per wing, or a shed roof per plane")
    if form in ("gable", "shed"):
        if "low_side" not in item:
            raise Misfit("low_side", f"is missing: a {form} roof says which side of its outline is low (1 is from the first point to "
                                     "the second)")
        if item["low_side"] > len(pts):
            raise Misfit("low_side", f"is more than the {len(pts)} sides of the outline")
    return pts


def _depth(p, side):
    """How far p lies inward of a side, in metres on the plan."""
    (ax, ay), (nx, ny) = side
    return (p[0] - ax) * nx + (p[1] - ay) * ny


def _lower(ring, side, other):
    """The part of a convex ring where the plane of `side` is not above that of `other`."""
    out = []
    for p, q in geometry.sides(ring):
        at_p, at_q = (_depth(r, other) - _depth(r, side) for r in (p, q))
        if at_p >= 0:
            out.append(p)
        if at_p * at_q < 0:
            k = at_p / (at_p - at_q)
            out.append((p[0] + (q[0] - p[0]) * k, p[1] + (q[1] - p[1]) * k))
    return out


def grown(ring, by):
    """A ring with a positive shoelace area with every side moved outward by `by`, its corners mitred. A side that the move uses up is
    left out, so its neighbours meet; None when they no longer do."""
    sides = []
    for a, b in geometry.sides(ring):
        ux, uy = (b[0] - a[0]) / math.dist(a, b), (b[1] - a[1]) / math.dist(a, b)
        sides.append(((a[0] + by * uy, a[1] - by * ux), (ux, uy)))
    while len(sides) > 2:
        out = []
        for (p, u), (q, v) in zip(sides[-1:] + sides[:-1], sides, strict=True):
            bend, gap = u[0] * v[1] - u[1] * v[0], (q[0] - p[0]) * v[1] - (q[1] - p[1]) * v[0]
            if abs(bend) < 1e-9:
                if u[0] * v[0] + u[1] * v[1] < 0 or abs(gap) > 1e-6:
                    return None
                out.append(q)
            else:
                out.append((p[0] + u[0] * gap / bend, p[1] + u[1] * gap / bend))
        along = [(q[0] - p[0]) * u[0] + (q[1] - p[1]) * u[1] for p, q, (_, u) in zip(out, out[1:] + out[:1], sides, strict=True)]
        if min(along) >= -1e-9:
            return out
        del sides[along.index(min(along))]
    return None


def layout(item):
    """(the planes over the outline, those with the overhang), each a list of (plan ring with a positive shoelace area, the low side it
    rises from as (a point, the inward direction), None for a flat roof), in metres as floats."""
    exact = _outline(item)
    pts = [(float(x), float(y)) for x, y in exact]
    turn = geometry.turn(exact)
    sides = [(p, (turn * (p[1] - q[1]) / math.dist(p, q), turn * (q[0] - p[0]) / math.dist(p, q)))
             for p, q in geometry.sides(pts)]
    ring, over = pts[::turn], _size(item, "overhang") or 0.0
    across = min(max(_depth(p, side) for p in pts) for side in sides)
    if across < 0.001:
        raise Misfit("outline", "is less than 1 mm wide")
    if over > across:
        raise Misfit("overhang", "is wider than the roof's outline: draw the outline at the roof's own edge and leave `overhang` out")
    wide = grown(ring, over) if over else ring
    if wide is None or over and geometry.polygon_problem([(Fraction(x), Fraction(y)) for x, y in wide]):
        raise Misfit("overhang", "closes a notch in the outline: draw the outline at the roof's own edge and leave `overhang` out")
    form, first = item["form"], item.get("low_side", 1) - 1
    if form == "flat":
        return [(ring, None)], [(wide, None)]
    low = sides if form == "hip" else [sides[first]] if form == "shed" else [sides[first], sides[first - 2]]
    near = sorted(range(1, len(low)), key=lambda n: min(n, len(low) - n))  # the neighbours first: they leave the least to cut

    def parts(whole):
        out = []
        for i, side in enumerate(low):
            part = whole
            for n in near:
                part = _lower(part, side, low[(i + n) % len(low)])
            out.append((part, side))
        return out
    return parts(ring), parts(wide)


def _slope(item, planes):
    """(metres up per metre inward, the greatest inward distance over the outline, the eaves); a slope or eaves that nobody says and the
    rest does not give is None. A stated ridge outranks a stated pitch, because it is read directly."""
    if item["form"] == "flat":
        return 0.0, 0.0, _size(item, "eaves")
    run = max(_depth(p, side) for ring, side in planes for p in ring)
    eaves, ridge, pitch = _size(item, "eaves"), _size(item, "ridge"), _size(item, "pitch", "angle")
    if eaves is not None and ridge is not None:
        return (ridge - eaves) / run, run, eaves
    slope = None if pitch is None else math.tan(math.radians(pitch))
    return slope, run, ridge - slope * run if eaves is None and None not in (ridge, slope) else eaves


def derived(item):
    """What is known of `pitch` (deg), `ridge` (the underside at its highest over the outline, metres above the floor) and `area` (m2 along
    the slopes, overhang included)."""
    if "outline" not in item:
        return {}
    planes, wide = layout(item)
    slope, run, eaves = _slope(item, planes)
    if slope is None:
        return {}
    plan = sum(geometry.area(ring) for ring, _ in wide)
    found = {"pitch": math.degrees(math.atan(slope)), "ridge": None if eaves is None else eaves + slope * run,
             "area": plan * math.hypot(1.0, slope)}
    return {k: round(v, 9) for k, v in found.items() if v is not None}


def eaves(item):
    """The eaves in metres above the floor, stated or worked out from a ridge and a pitch, else None."""
    return _slope(item, layout(item)[0])[2] if "outline" in item else _size(item, "eaves")


def unmeasured(item):
    """The fields without which the roof has no solid (only a face, for want of a `thickness` alone)."""
    sloped = item["form"] != "flat" and "pitch" not in item and "ridge" not in item
    given = {*item, *(["eaves"] if item["form"] != "flat" and {"pitch", "ridge"} <= item.keys() else [])}  # they give the eaves too
    return [k for k in ("outline", "eaves", "pitch", "thickness") if (sloped if k == "pitch" else k not in given)]


def solid(item):
    """(the underside of each plane, a ring of (x, y, height) that a plan polygon with a positive shoelace area lists; the outer edges of
    them all as pairs of points; how much higher the top is, None without a thickness), in metres to the micrometre."""
    planes, wide = layout(item)
    (slope, _, eaves), thick = _slope(item, planes), _size(item, "thickness")
    under, met = [], []
    for ring, side in wide:
        points = []
        for p in ring:
            at = tuple(round(v, 6) + 0.0 for v in (*p, eaves + (slope * _depth(p, side) if side else 0.0)))
            points.append(next((m for m in met if math.dist(m, at) < SAME_M), at))  # each plane works out a shared corner on its own
            met.append(points[-1])
        points = [p for before, p in zip(points[-1:] + points[:-1], points, strict=True) if p != before]
        if len(points) > 2:
            under.append(points)
    edges = [e for ring in under for e in geometry.sides(ring)]
    inner = {(q, p) for p, q in edges}
    return under, [e for e in edges if e not in inner], None if thick is None else thick * math.hypot(1.0, slope)


def _sound(item):
    """Whether the form is known and no field has a problem of its own (`spec.Check.element`); an empty `x-` key is no problem."""
    return item.get("form") is not None and all(v is not None or k.startswith("x-") for k, v in item.items())


def underside(item, up=0.0):
    """The underside with its overhang, `up` metres higher, as pieces of (convex plan ring, its height there: see `geometry.height`); none
    while it is not known or does not fit."""
    if not _sound(item) or {*unmeasured(item)} - {"thickness"}:
        return []
    try:
        planes, wide = layout(item)
    except Misfit:  # `check` reports it
        return []
    slope, _, low = _slope(item, planes)
    if slope < 0:  # and this
        return []
    out = []
    for ring, side in wide:
        plane = (low + up + slope * _depth((0.0, 0.0), side), slope * side[1][0], slope * side[1][1]) if side else low + up
        out += [(piece, plane) for piece in geometry.convex([ring])]
    return out


def lines(item, figures=derived):
    """What `show` adds for a roof, or for a ceiling with the `figures` of one."""
    try:
        found = figures(item)
    except (LookupError, TypeError, ValueError, ArithmeticError):  # `check` reports it
        return []
    if not found:
        return []
    top = found.get("ridge", found.get("highest"))
    ridge = "" if top is None else f", underside up to {top:.2f} m above the floor"
    twelve = 12 * math.tan(math.radians(found["pitch"]))
    return [f"pitch {found['pitch']:.1f} deg ({twelve:.1f} in 12){ridge}, {found['area']:.1f} m2 along the slope"]


def check(eid, item, f, err):
    def wrong(key, why):
        err(f, item, key, f"{eid}.{key} {why}")
    if not _sound(item):
        return
    form = item["form"]
    eaves, ridge, thick = (_size(item, key) for key in ("eaves", "ridge", "thickness"))
    pitch = _size(item, "pitch", "angle")
    if form == "flat":
        for key in ("pitch", "ridge"):
            if key in item:
                wrong(key, "does not go with a flat roof: one that falls even a little is a shed roof")
    if "low_side" in item and form in ("hip", "flat"):
        wrong("low_side", f"does not go with a {form} roof, only with a shed or a gable")
    if form != "flat" and None not in (eaves, ridge) and ridge - eaves < 0.001:
        wrong("ridge", "is not above `eaves`: both are heights of the underside above the level's floor")
        return
    try:
        found = derived(item)
    except Misfit as e:
        wrong(e.key, str(e))
        return
    top = found.get("ridge", ridge)
    lift = DEEP_M if thick is None else thick / math.cos(math.radians(found.get("pitch", 0.0)))
    if top is not None and top + lift < 0:
        wrong("eaves" if ridge is None else "ridge", "leaves the whole roof below the floor of its own level")
    if form != "flat" and "ridge" in found and None not in (eaves, ridge, pitch):
        by_pitch = eaves + (ridge - eaves) * math.tan(math.radians(pitch)) / math.tan(math.radians(found["pitch"]))
        if abs(by_pitch - ridge) > SLACK_M and abs(found["pitch"] - pitch) > SLACK_DEG:
            wrong("pitch", f"does not fit: from `eaves` to `ridge` over this outline is {found['pitch']:.1f} deg")
