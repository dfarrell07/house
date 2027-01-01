"""What braces leave open between posts: `gaps_with_braces` of a study (docs/spec-studies.md "The answer").

A brace stands in the gap between two posts that are next to each other along its line, whether it is tied to both, to one or passes
them. A gap is measured along the way from the middle of one post to that of the other, over the highest ground there."""

import math
from itertools import pairwise

from . import frame, geometry, supports, units

WALK_M = 2.0  # enough to walk upright
SIZES = ("path", "heights", "width", "depth", "at", "top", "height", "ground")  # without one of these nobody can say how much room there is


def braced(elements, buildings):
    """One row for each gap that a brace of these buildings stands in, and one for each brace that stands in none or nobody knows where."""
    members = {bid: {} for bid in sorted(buildings)}
    for eid, (kind, item, *_) in elements.items():
        if kind in ("posts", "beams", "braces", "slabs"):
            bid = elements[item["level"]][1]["building"]
            if bid in members:
                members[bid][eid] = item
    return [row for there in members.values() for row in _braced(there, elements)]


def _braced(there, elements):
    posts, between, out = [eid for eid in there if elements[eid][0] == "posts"], {}, []
    placed = [eid for eid in posts if "at" in there[eid]]
    for eid in there:
        if elements[eid][0] == "braces":
            nowhere = [to for to in there[eid].get("ties", []) if to in posts and to not in placed]
            known = not nowhere and {"path", "heights"} <= there[eid].keys()
            pairs = _pairs(eid, placed, elements) if known else []
            for pair in pairs:
                between.setdefault(pair, []).append(eid)
            if not pairs:
                why = ["it stands between no two posts"] if known else _unknown([eid, *nowhere], elements)
                out.append({"between": None, "braces": [eid], "no_figures_because": why})
    rows = [{"between": list(pair), "braces": braces, **_room(pair, braces, there, elements)} for pair, braces in sorted(between.items())]
    return rows + out


def _unknown(eids, elements):
    return [f"{eid}: {key} is not measured" for eid in eids for key in frame.lacks(*elements[eid][:2], elements) if key in SIZES]


def _along(a, b, points):
    """Points of the plan as (how far along the line from a to b, how far beside it)."""
    ux, uy = ((q - p) / math.dist(a, b) for p, q in zip(a, b, strict=True))
    return [((x - a[0]) * ux + (y - a[1]) * uy, (y - a[1]) * ux - (x - a[0]) * uy) for x, y in points]


def _pairs(eid, posts, elements):
    """The posts next to each other along the line of a brace, where more of it is between the two than what laps past a post."""
    (*a, low), (*b, high) = supports.axes(eid, elements)[0]
    near = []
    for post in posts:
        (ring, *_), foot, _ = supports.covers(post, elements)
        along, beside = zip(*_along(a, b, ring), strict=True)
        # not a post of the floor above
        if min(beside) < supports.LOOSE_M and max(beside) > -supports.LOOSE_M and (foot is None or foot < max(low, high)):
            near.append((min(along), max(along), post))
    return [tuple(sorted((one, two))) for (_, start, one), (end, _, two) in pairwise(sorted(near))
            if min(end, math.dist(a, b)) - max(start, 0.0) > supports.TIED_M]


def _room(pair, braces, there, elements):
    """How wide a gap is, the least room in height anywhere on the way, and the widest stretch of it where one can walk upright."""
    known = [supports.covers(post, elements) for post in pair]
    rings = [ring for (ring, *_), _, _ in known]
    a, b = (geometry.middle([ring]) for ring in rings)
    own, other = (_along(a, b, ring) for ring in rings)
    start, end = max(at for at, _ in own), min(at for at, _ in other)
    half = max(abs(beside) for _, beside in (*own, *other)) + supports.NEAR_M
    way = geometry.positive([(start, -half), (end, -half), (end, half), (start, half)])

    def over(eid):
        return [cut for ring in supports.covers(eid, elements)[0] if (cut := geometry.common(way, geometry.positive(_along(a, b, ring))))]

    beams = {eid: cuts for eid in there if elements[eid][0] == "beams" and (cuts := over(eid))}
    if lost := _unknown([*pair, *beams, *braces], elements):
        return {"no_figures_because": lost}
    feet = [*(foot for _, foot, _ in known), *(supports.ground_of(there[post], elements) for post in pair)]
    ground = max(z for z in feet if z is not None)
    top = min((z for *_, z in known if z > ground), default=ground)
    crossings = []
    for eid, cuts in beams.items():
        _, low, high = supports.covers(eid, elements)
        if high > ground + geometry.NOISE_M:
            crossings.extend((eid, low, high, cut) for cut in cuts)

    # Walk on the highest surface below the post tops. A suspended floor over a beam belongs
    # upstairs, but a ground slab raises the surface. Beams and braces obstruct only their own spans.
    surface = ground
    for eid, item in there.items():
        if elements[eid][0] != "slabs" or item.get("form") == "footing":
            continue
        z = supports.top_of(eid, elements)
        if not surface < z < top:
            continue
        # Without an outline we cannot place the slab beside the beam, so keep the beam underside as the limit.
        cuts = over(eid) if "outline" in item else None
        if item.get("form") != "ground" and any(
            ground + geometry.NOISE_M < low <= z
            and (cuts is None or bid in item.get("on", ()) or any(geometry.common(beam, slab) for slab in cuts))
            for bid, low, _, beam in crossings
        ):
            continue
        if cuts is None:
            return {"no_figures_because": [f"{eid}: where it is is not known, and one may stand on it there"]}
        if cuts:
            surface = z
    head = surface + WALK_M - geometry.NOISE_M
    lowest, free = top, [(start, end)] if top >= head else []
    obstacles = [_under(eid, a, b, (start, end), head, elements) for eid in braces]
    for _, low, high, cut in crossings:
        if high > surface + geometry.NOISE_M:
            along = [x for x, _ in cut]
            obstacles.append((low, min(along), max(along)))
    for low, one, two in obstacles:
        lowest = min(lowest, low)
        if low >= head:
            continue
        free = [cut for left, right in free for cut in ((left, min(right, one)), (max(left, two), right)) if cut[0] < cut[1]]
    found = end - start, max(lowest - surface, 0.0), max((right - left for left, right in free), default=0.0)
    return {key: round(v, 3) + 0.0 for key, v in zip(("width_m", "least_height_m", "walkable_width_m"), found, strict=True)}


def _under(eid, a, b, gap, head, elements):
    """The lowest that a brace comes in a gap on the line from a to b, and from where to where it is lower than `head` there."""
    ends = supports.axes(eid, elements)[0]
    (s, z), (t, up) = sorted((_along(a, b, [p[:2]])[0][0], p[2]) for p in ends)
    long, half = math.dist(*ends), float(units.size(elements[eid][1], "depth")) / 2
    flat = math.sqrt(long**2 - (up - z) ** 2)
    slope, thick, corner = (up - z) / (t - s), half * long / flat, min(z, up) - half * flat / long
    # its ends are cut square, so that it reaches past them, and its lowest point is a corner
    past = half * abs(up - z) / long
    one, two = max(s - past, gap[0]), min(t + past, gap[1])
    low, high = (max(z + slope * (at - s) - thick, corner) for at in (one, two))
    if low < head <= high or high < head <= low:
        cut = s + (head + thick - z) / slope
        return min(low, high), *((one, cut) if low < head else (cut, two))
    return min(low, high), *((one, two) if low < head else (gap[1], gap[1]))
