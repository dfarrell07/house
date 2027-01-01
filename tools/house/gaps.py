"""What braces leave open between posts: `gaps_with_braces` of a study (docs/spec-studies.md "The answer").

A brace stands in the gap between two posts that are next to each other along its line, whether it is tied to both, to one or passes
them. A gap is measured along the way from the middle of one post to that of the other, over the highest ground there."""

import math
from itertools import pairwise

from . import checks, frame, geometry, supports, units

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

    spans, heights, decks = [], {}, {}
    for eid, item in there.items():
        kind = elements[eid][0]
        if eid in pair or kind == "braces" or item.get("form") == "footing":
            continue
        pieces, low, high = supports.covers(eid, elements)
        if kind == "posts" and low is None:
            low = supports.ground_of(item, elements)
        heights[eid] = low, high
        for ring in pieces:
            if cut := geometry.common(way, geometry.positive(_along(a, b, ring))):
                if kind == "slabs" and low is not None:
                    decks.setdefault(eid, []).append(cut)
                xs = [x for x, _ in cut]
                spans.append((min(xs), max(xs), eid))
    beams = dict.fromkeys(eid for _, _, eid in spans if elements[eid][0] == "beams")
    if lost := _unknown([*pair, *beams, *braces], elements):
        return {"no_figures_because": lost}
    feet = [*(foot for _, foot, _ in known), *(supports.ground_of(there[post], elements) for post in pair)]
    ground = max(z for z in feet if z is not None)
    joined = _joined(decks, heights, there)
    floors, unplaced, unfinished = {}, [], []
    for eid, (low, z) in heights.items():
        if elements[eid][0] != "slabs" or z <= ground:
            continue
        item = there[eid]
        # Look for an edge only after joining the projected pieces of the deck.
        deck = joined.get(eid, {eid})
        reach = start
        for left, right in sorted((lo, hi) for lo, hi, slab in spans if slab in deck):
            if left <= reach + geometry.NOISE_M:
                reach = max(reach, right)
        floors[eid] = reach >= end - geometry.NOISE_M, item.get("form") == "ground"
        if low is None:
            # Layers may be incomplete. Even the highest possible underside may already limit the gap.
            total = sum(units.size(layer, "thickness") for layer in item.get("layers", []))
            heights[eid] = z - max(0, total - checks.LAYER_SLACK_M), z
            unfinished.append(eid)
        if "outline" not in item:
            # Preserve the standing warning for an unidentified surface beneath a higher beam.
            if "form" not in item and "on" not in item and any(z + geometry.NOISE_M < heights[bid][0] for bid in beams):
                return {"no_figures_because": [f"{eid}: where it is is not known, and one may stand on it there"]}
            unplaced.append(eid)
    slopes = {eid: _under(eid, a, b, elements) for eid in braces}
    for eid, (corners, _) in slopes.items():
        spans.extend((max(start, lo), min(end, hi), eid) for lo, hi in pairwise(corners) if lo < end and hi > start)
    least, free, uncertain = _clearance(start, end, ground, spans, heights, floors, slopes)
    if uncertain:
        return {"no_figures_because": [f"{eid}: the way onto it is not known" for eid in sorted(uncertain)]}
    # Compare with full coverage and the lowest possible undersides.
    if unplaced or unfinished:
        for eid in unfinished:
            heights[eid] = ground, heights[eid][1]
        worst = spans + [(start, end, eid) for eid in unplaced]
        low, width, possible = _clearance(start, end, ground, worst, heights, floors, slopes, unplaced)
        if standing := [eid for eid in unplaced if eid in possible]:
            return {"no_figures_because": [f"{eid}: where it is is not known, and one may stand on it there" for eid in standing]}
        if abs(max(low, 0) - max(least, 0)) > geometry.NOISE_M or abs(width - free) > geometry.NOISE_M:
            why = [f"{eid}: where it is is not known, and it may be overhead" for eid in unplaced]
            return {"no_figures_because": why + [f"{eid}: thickness is not measured" for eid in unfinished]}
    if math.isinf(least):
        return {"no_figures_because": ["nothing above the walking surface limits the height"]}
    found = end - start, max(least, 0.0), free
    return {key: round(v, 3) + 0.0 for key, v in zip(("width_m", "least_height_m", "walkable_width_m"), found, strict=True)}


def _joined(decks, heights, there):
    """Group matching slabs that touch inside the passage, even across several seams."""
    joined = {}
    for eid, cuts in decks.items():
        group = {eid}
        for other in joined:
            if other in group or there[eid].get("form") != there[other].get("form"):
                continue
            if any(abs(a - b) > geometry.NOISE_M for a, b in zip(heights[eid], heights[other], strict=True)):
                continue
            if any(geometry.near([*one, one[0]], two, geometry.NOISE_M) for one in cuts for two in decks[other]):
                group.update(joined[other])
        for slab in group:
            joined[slab] = group
    return joined


def _clearance(start, end, ground, spans, heights, floors, slopes, unplaced=()):
    """Between successive edges only the undersides of sloping braces can change height."""
    edges = sorted({start, end, *(x for lo, hi, _ in spans for x in (lo, hi))})
    least, blocked = math.inf, []
    # Follow the same continuous deck through every interval. A local step cannot take us onto the floor overhead.
    route = ground
    for z, eid in sorted((heights[eid][1], eid) for eid, (continuous, _) in floors.items() if continuous):
        if heights[eid][0] < route + WALK_M - geometry.NOISE_M:
            route = z
    # An unplaced floor could span the gap and carry the route even when its top is above head height.
    uncertain = {eid for eid in unplaced if heights[eid][1] > route and heights[eid][0] < route + WALK_M - geometry.NOISE_M}
    for left, right in pairwise(edges):
        if right - left <= geometry.NOISE_M:
            continue
        here = {eid for lo, hi, eid in spans if lo <= left and right <= hi}
        surface = route
        for z, eid in sorted((heights[eid][1], eid) for eid in here & floors.keys()):
            low = heights[eid][0]
            continuous, on_ground = floors[eid]
            if continuous or z <= surface or z >= surface + WALK_M - geometry.NOISE_M:
                continue
            if eid in unplaced or (not on_ground and low > surface + geometry.NOISE_M):
                uncertain.add(eid)
            surface = z
        head = surface + WALK_M - geometry.NOISE_M
        for eid in here:
            if eid in slopes:
                low, one, two = slopes[eid][1](left, right, surface, head)
            else:
                low, high = heights[eid]
                if high is None or high <= surface + geometry.NOISE_M or low is None:
                    continue
                one, two = left, right
            least = min(least, low - surface)
            if low < head:
                blocked.append((one, two))
    free, cursor = 0.0, start
    for left, right in sorted(blocked):
        free, cursor = max(free, left - cursor), max(cursor, right)
    return least, max(free, end - cursor), uncertain


def _under(eid, a, b, elements):
    """Project the square-cut brace onto the passage. Between corners both limits are linear."""
    level = elements[eid][1]["level"]
    floor = units.metres(elements[level][1], "elevation")
    edges = set()
    for face in supports.faces(eid, elements):
        points = [(_along(a, b, [(x, y)])[0][0], floor + z) for x, y, z in face]
        for p, q in geometry.sides(points):
            if p[0] != q[0]:
                edges.add((min(p, q), max(p, q)))

    def height(at, limit):
        return limit(z + (up - z) * (at - x) / (y - x) for (x, z), (y, up) in edges if x <= at <= y)

    def under(one, two, surface, head):
        # Clip to the part above the walker's feet before testing the underside at head height.
        a, b = height(one, max), height(two, max)
        if max(a, b) <= surface + geometry.NOISE_M:
            return math.inf, one, two
        if min(a, b) <= surface:
            cut = one + (two - one) * (surface - a) / (b - a)
            one, two = (one, cut) if a > b else (cut, two)
        low, high = height(one, min), height(two, min)
        if low < head <= high or high < head <= low:
            cut = one + (two - one) * (head - low) / (high - low)
            return min(low, high), *((one, cut) if low < head else (cut, two))
        return min(low, high), one, two

    return sorted({x for edge in edges for x, _ in edge}), under
