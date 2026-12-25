"""Stairs between two levels: where every riser stands, its steps and landings, and the checks (docs/spec-format.md "Stairs").

The `path` is the centreline of the walking line, from the first riser at the foot to the last riser, the edge of the upper floor,
drawn in the foot level's frame. Each segment is a straight flight and each vertex between two of them a landing that runs half
the stair's width to either side. `flights` counts the risers of each segment, so nothing is guessed. No building code is checked."""

import math
from bisect import bisect_right
from itertools import pairwise

from . import geometry, units
from .redact import shown_id

SLACK_M = 0.005  # landings may overlap by this much: a width in inches beside a path in centimetres
LEAST_GOING_M = 0.01  # a shallower tread is a mistake in the path or the counts
MAX_RISERS = 1000  # mirrors kinds.toml (a test checks it): no more are laid out


class StairError(geometry.GeometryError):
    """What does not fit together, and the field to blame."""

    def __init__(self, key, why):
        super().__init__(why)
        self.key = key


def _counts(item, segments):
    """The risers of each flight."""
    risers = item["risers"]
    if segments > 1 and "flights" not in item:
        raise StairError("flights", f"is missing: count the risers in each of the {segments} segments of the path")
    flights = item.get("flights", [risers])
    if len(flights) != segments:
        raise StairError("flights", f"has one count per segment of the path ({segments}), got {len(flights)}")
    if sum(flights) != risers:
        # a number typed here by mistake is not repeated
        total = f"adds up to {sum(flights)} risers" if sum(flights) <= 1000 else "adds up to far more"
        raise StairError("flights", f"{total}, but `risers` is {risers}")
    if not flights[0] or not flights[-1]:
        raise StairError("flights", "needs a riser in the first and the last flight: the path starts and ends at one")
    return flights


def _bend(before, after):
    """The tangent of half the turn from one direction to the next, positive when it turns from +x toward +y; huge when it folds back."""
    (ux, uy), (vx, vy) = before, after
    return math.tan(math.atan2(ux * vy - uy * vx, ux * vx + uy * vy) / 2)


def _segments(path, width):
    """(length of each segment, how far the landing at each point of the path runs from it: at a turn sharper than a right angle, to the
    inner corner, and nothing at the two ends)."""
    sizes = [math.dist(a, b) for a, b in pairwise(path)]
    ways = [((bx - ax) / (n or 1), (by - ay) / (n or 1)) for ((ax, ay), (bx, by)), n in zip(pairwise(path), sizes, strict=True)]
    return sizes, [0.0, *(width / 2 * max(1.0, abs(_bend(*pair))) for pair in pairwise(ways)), 0.0]


def layout(item):
    """(path, width, where each riser is along the path, the depth of the treads of each flight that has any), metres as floats."""
    path = [(float(x), float(y)) for x, y in geometry.points(item["path"], 2, "polyline")]
    width = float(units.to_si(item["width"], "length"))
    flights = _counts(item, len(path) - 1)
    sizes, reach = _segments(path, width)
    risers, goings, run = [], [], 0.0
    for i, (count, size) in enumerate(zip(flights, sizes, strict=True)):
        low, high = run + reach[i], run + size - reach[i + 1]
        if high < low - SLACK_M:
            raise StairError("path", f"segment {i + 1} is {size:.3f} m long, but its landings take {reach[i] + reach[i + 1]:.3f} m")
        high = max(low, high)
        if count > 1:
            goings.append((high - low) / (count - 1))
            if goings[-1] < LEAST_GOING_M:
                raise StairError("path", f"segment {i + 1} has {high - low:.3f} m, less its landings, for {count - 1} treads")
            risers += [low + goings[-1] * k for k in range(count - 1)] + [high]
        elif count:  # a lone riser: at the end of the path, or midway between two landings
            risers.append(low if i == 0 else run + size if i == len(flights) - 1 else (low + high) / 2)
        run += size
    return path, width, risers, goings


def sections(path, width, low, high):
    """The (left, right) edge points of the stair at `low` and `high` metres along the path and at each bend between, mitred."""
    out, run, before = [], 0.0, None
    for a, b in pairwise(path):
        size = math.dist(a, b)
        ux, uy = (b[0] - a[0]) / size, (b[1] - a[1]) / size
        at = [(low, ux, uy), (high, ux, uy)]
        if before and low < run < high:
            bend = _bend(before, (ux, uy))
            at.insert(0, (run, ux + bend * uy, uy - bend * ux))
        for s, dx, dy in at:
            if run <= s <= run + size:
                x, y = a[0] + ux * (s - run), a[1] + uy * (s - run)
                out.append(((x + dy * width / 2, y - dx * width / 2), (x - dy * width / 2, y + dx * width / 2)))
        run, before = run + size, (ux, uy)
    return out


def strip(path, width, low, high):
    """The plan polygon of the stair between two places along its path; corners nearer than the least tread is deep are one, as
    those of two landings that overlap are."""
    sides = [], []
    for ends in sections(path, width, low, high):
        for side, p in zip(sides, ends, strict=True):
            if not side or math.dist(side[-1], p) > LEAST_GOING_M - 1e-6:
                side.append(p)
    return sides[0] + sides[1][::-1]


def climb(item, elements):
    """Metres (exact) from its foot level up to the one it reaches, or None when a level or an elevation is missing or malformed."""
    try:
        top, foot = (units.to_si(elements[item[k]][1]["elevation"], "length") for k in ("to", "level"))
    except (KeyError, TypeError, units.UnitError):
        return None
    return top - foot


def derived(item, elements):
    """`rise`, the climb per riser, and `going`, the depth of the shallowest tread (none when there are landings only), in metres."""
    height = climb(item, elements)
    if height is None or not _whole(item):
        return {}
    goings = layout(item)[3]
    return {"rise": height / item["risers"], **({"going": min(goings)} if goings else {})}


def steps(item, elements):
    """(plan polygon, underside, top) of the blocks of every tread and landing, one riser high: what is under them is not said.

    A landing with several bends is cut between them, so that no block folds round onto itself."""
    path, width, risers, _ = layout(item)
    rise, cuts, run = float(climb(item, elements)) / item["risers"], list(risers), 0.0
    sizes, reach = _segments(path, width)
    for count, size, before, after in zip(_counts(item, len(sizes)), sizes, reach, reach[1:], strict=False):
        if not count:
            cuts.append(run + (size + before - after) / 2)
        run += size
    return [(strip(path, width, low, high), rise * (n - 1), rise * n)
            for low, high in pairwise(sorted(cuts)) for n in [bisect_right(risers, low)]]


def _whole(item):
    """True when every field `layout` reads is sound by itself; the field checks report the rest."""
    counts = [item.get("risers"), *(item["flights"] if isinstance(item.get("flights"), list) else [None] * ("flights" in item))]
    try:
        return (all(type(n) is int and n >= 0 for n in counts) and 2 <= counts[0] <= MAX_RISERS and units.to_si(item["width"], "length") > 0
                and not geometry.polyline_problem(geometry.points(item["path"], 2, "polyline")))
    except (KeyError, geometry.GeometryError, units.UnitError):
        return False


def check(eid, item, f, elements, err):
    height = climb(item, elements)
    if height is not None and height <= 0:
        err(f, item, "to", f"{eid}.to: {shown_id(item['to'])} is not higher than {shown_id(item['level'])}, the foot of the stair")
    if _whole(item):
        try:
            layout(item)
        except StairError as e:
            err(f, item, e.key, f"{eid}.{e.key} {e}")
