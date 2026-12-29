"""A wall in plan: its line in pieces, its faces with the gaps of its openings, how high it goes, and the blocks it is built of. Every
drawing and model of a wall comes from here, in metres on the level's plan.

The line runs along the `path`, with a straight piece of half the thickness (a square end) before and after it, so a place along the
line is an `offset` plus half the thickness. A bend is mitred, or bevelled when the mitre would be longer than `MITRE`."""

import math
from itertools import combinations, pairwise
from typing import NamedTuple

from . import geometry, phase, roofs, units

SAME = 1e-7  # points closer than this are one point
LEAST = geometry.SLIVER_M  # shorter than this is nothing
MITRE = 4  # wall widths: a longer mitre is bevelled


class Piece(NamedTuple):
    """A stretch of a wall in metres on the plan: its ends, its unit direction at each, its circle (None when it is straight), and how
    far it went on before and after it was cut."""

    a: tuple
    b: tuple
    u: tuple
    v: tuple
    arc: tuple | None = None
    past: tuple = (0.0, 0.0)

    def length(self):
        return abs(self.arc[2] * self.arc[4]) if self.arc else math.dist(self.a, self.b)

    def sweep(self):
        """The angle of its arc as drawn: 0 when straight, and for the inner face of an arc tighter than half the wall."""
        return self.arc[4] if self.arc and self.arc[2] > SAME else 0.0

    def faceless(self):
        """True for the inner side of an arc tighter than half the wall."""
        return self.arc is not None and self.arc[2] <= SAME

    def line(self):
        """Its points as [x, y, sweep to the next point]; the inner side of an arc with no face there goes by its centre."""
        middle = [(*self.arc[:2], 0.0)] if self.faceless() else []
        return [(*self.a, self.sweep()), *middle, (*self.b, 0.0)]

    def stretches(self):
        """Its (start, end, length along the line) in straight stretches: an arc as `geometry.flatten` cuts it."""
        points = geometry.flat_arc(self.a, self.b, self.arc) if self.arc else [self.a, self.b]
        return [(a, b, self.length() / (len(points) - 1)) for a, b in zip(points, points[1:], strict=False)]

    def cut(self, start, end):
        """The part from `start` to `end` metres along it."""
        past = start, self.length() - end
        if self.arc is None:
            (x, y), (ux, uy) = self.a, self.u
            return self._replace(a=(x + ux * start, y + uy * start), b=(x + ux * end, y + uy * end), past=past)
        cx, cy, radius, first, sweep = self.arc
        turn = math.copysign(1, sweep)
        return _on_circle(cx, cy, radius, first + turn * start / radius, turn * (end - start) / radius)._replace(past=past)

    def along(self, p):
        """How far along it a point beside it is, in metres; below 0 before its start."""
        if self.arc is None:
            return (p[0] - self.a[0]) * self.u[0] + (p[1] - self.a[1]) * self.u[1]
        cx, cy, radius, first, sweep = self.arc
        turned = math.remainder(math.atan2(p[1] - cy, p[0] - cx) - first - sweep / 2, 2 * math.pi) + sweep / 2
        return turned * math.copysign(radius, sweep)

    def shifted(self, side):
        """The line `side` metres to its side (toward +y for a wall that runs toward +x)."""
        (ax, ay), (bx, by), (ux, uy), (vx, vy) = self[:4]
        arc = self.arc and (*self.arc[:2], self.arc[2] - side * math.copysign(1, self.arc[4]), *self.arc[3:])
        return self._replace(a=(ax - uy * side, ay + ux * side), b=(bx - vy * side, by + vx * side), arc=arc)


def _on_circle(cx, cy, radius, first, sweep):
    turn, last = math.copysign(1, sweep), first + sweep
    ends = [(cx + radius * math.cos(t), cy + radius * math.sin(t)) for t in (first, last)]
    return Piece(*ends, *((-math.sin(t) * turn, math.cos(t) * turn) for t in (first, last)), (cx, cy, radius, first, sweep))


def line(wall):
    """(the pieces of a wall's line, half its thickness)."""
    path, half = geometry.points(wall["path"], 2, "polyline"), float(units.size(wall, "thickness")) / 2
    out = []
    for a, b, s in zip(path, path[1:], geometry.wall_sagittas(wall, path) or [0] * (len(path) - 1), strict=False):
        ends = tuple(tuple(map(float, p)) for p in (a, b))
        segment = (*ends, geometry.circle(a, b, s) if s else None)
        out.append(Piece(*ends, geometry.heading(segment, False), geometry.heading(segment, True), segment[2]))
    (ax, ay), (ux, uy), (bx, by), (vx, vy) = out[0].a, out[0].u, out[-1].b, out[-1].v
    return [Piece((ax - ux * half, ay - uy * half), out[0].a, out[0].u, out[0].u), *out,
            Piece(out[-1].b, (bx + vx * half, by + vy * half), out[-1].v, out[-1].v)], half


def _mitred(dot):
    """Whether the mitre at a bend is within the limit, by the cosine of the turn."""
    return (1 + dot) / 2 >= 1 / MITRE ** 2  # cos²(turn / 2)


def between(pieces, start, end):
    """The pieces from `start` to `end` metres along; one that only touches an edge comes too, with no length, for its direction."""
    out, run = [], 0.0
    for piece in pieces:
        step = piece.length()
        low, high = max(start - run, 0.0), min(end - run, step)
        if high > low - 1e-9:
            out.append(piece.cut(min(low, high), high))
        run += step
    return out


def _meeting(one, two, vertex, tip, half):
    """Where two faces cross on the inside of a bend, or None when one is too short to get there.

    One of two straight faces may be short of it by half the thickness, as in a small jog or at an opening just past the bend."""
    if one.arc is None and two.arc is None:
        ahead = sum((t - a) * u for t, a, u in zip(tip, one.a, one.u, strict=True))
        left = sum((b - t) * u for b, t, u in zip(two.b, tip, two.u, strict=True))
        return tip if max(ahead, left) > -SAME and min(ahead, left) > -half - SAME else None
    if one.arc and two.arc:
        found = geometry.arc_arc_points(one.arc, two.arc)
    else:
        straight, curved = (two, one) if one.arc else (one, two)
        found = geometry.line_arc_points(straight.a, straight.b, curved.arc)
    return min((p for p in found if math.dist(p, vertex) < 8 * half), key=lambda p: math.dist(p, vertex), default=None)


def _part(piece, start=None, end=None):
    """The piece from point `start` or up to point `end`, a point on it (or in line with it when it is straight)."""
    if piece.arc is None:
        return piece._replace(a=start or piece.a, b=end or piece.b)
    cx, cy, radius, first, sweep = piece.arc
    turned = piece.along(start or end) / math.copysign(radius, sweep)
    return _on_circle(cx, cy, radius, first + turned, sweep - turned) if start else _on_circle(cx, cy, radius, first, turned)


def _run_on(one, two, side, other):
    """How far the wall on that side of one of two neighbours runs on into the `other`: to its end when they are in line, up to the
    mitre's tip when their bend is outside there. 0 when there is no other."""
    if other is None:
        return 0.0
    (ux, uy), (vx, vy) = one.v, two.u
    cross, dot = ux * vy - uy * vx, ux * vx + uy * vy
    if math.dist(one.v, two.u) < SAME:
        return other.length()
    mitred = cross * side < 0 and _mitred(dot)
    return min(abs(side * cross) / (1 + dot), other.length()) if mitred else 0.0


def _holds(earlier, before, after, later, side, corner):
    """True when both pieces at a bend reach over all of the inside corner that their faces share, so that nothing of the wall is lost
    where it is cut off. `corner` is where the faces cross and where each ends at the bend: that of the piece before, and after."""
    at, ending, starting = corner
    back = before.past[0] + _run_on(earlier, before, side, earlier)
    on = after.length() + after.past[1] + _run_on(after, later, side, later)
    return min(before.along(at), before.along(starting)) > -back - SAME and max(after.along(at), after.along(ending)) < on + SAME


def face(pieces, side):
    """The line `side` metres beside the pieces, as [x, y, sweep to the next point]: mitred outside a bend (or
    bevelled) and cut where the two faces cross inside it, when the wall runs that far both ways.
    Else the line goes by the vertex: it crosses itself, but nothing of the wall is outside it."""
    now, out = pieces[0].shifted(side), []
    for earlier, before, after, later in zip([None, *pieces], pieces, pieces[1:], [*pieces[2:], None], strict=False):
        following, corner = after.shifted(side), []
        (ux, uy), (vx, vy), vertex = before.v, after.u, before.b
        cross, dot = ux * vy - uy * vx, ux * vx + uy * vy
        if not (before.arc or after.arc) and math.dist(before.v, after.u) < SAME:  # a straight run goes on
            now = following._replace(a=now.a)
            continue
        if side and math.dist(now.b, following.a) > SAME:
            far = side / max(1 + dot, 1e-9)
            tip = vertex[0] - (uy + vy) * far, vertex[1] + (ux + vx) * far  # where the two faces, taken as straight, cross
            if cross * side < 0:
                if _mitred(dot):
                    corner = [tip]
                    now = now if now.arc else _part(now, end=tip)
                    following = following if following.arc else _part(following, start=tip)
            elif ((at := _meeting(now, following, vertex, tip, abs(side)))
                  and _holds(earlier, before, after, later, side, (at, now.b, following.a))):
                now, following = _part(now, end=at), _part(following, start=at)
            else:
                corner = [vertex]
        out += now.line() + [(*p, 0.0) for p in corner]
        now = following
    return tidy(out + now.line(), closed=False)


def tidy(line, closed):
    """The line without repeated points."""
    last = len(line) if closed else len(line) - 1
    return [p for i, p in enumerate(line) if i == last or math.dist(p[:2], line[(i + 1) % len(line)][:2]) > SAME]


def outline(pieces, half):
    """Pieces of a wall as one closed line, [x, y, sweep to the next point]: one face, the end, the other face back, the first end."""
    there, back = face(pieces, half), face(pieces, -half)
    return tidy(there + [(x, y, -before[2]) for (x, y, _), before in zip(back[::-1], back[-2::-1] + [(0, 0, 0.0)], strict=True)], True)


def span(opening, pieces):
    """Where an opening starts and ends along the line. An edge as near to a bend or an end as the checks allow past it is put on it."""
    marks = [pieces[0].length()]
    for piece in pieces[1:-1]:
        marks.append(marks[-1] + piece.length())

    def edge(at):
        near = min(marks, key=lambda m: abs(m - at))
        return near if abs(near - at) <= geometry.FIT_SLACK_M else at

    at, width = marks[0] + float(units.size(opening, "offset")), float(units.size(opening, "width"))
    return edge(at), edge(at + width)


def gap(opening, pieces):
    """The pieces of the line from one jamb of an opening to the other."""
    return [p for p in between(pieces, *span(opening, pieces)) if p.length() > LEAST]


def clear(opening, pieces, others):
    """That `gap` less what other walls fill of it from either jamb on, by its middle line. They are (pieces, half their thickness) each,
    without their own openings."""
    (low, high), cover = span(opening, pieces), []
    ends = [between(pieces, at, at)[0].a for at in (low, high)]
    for a, b, half in ((a, b, half) for line, half in others for piece in line for a, b, _ in piece.stretches()):
        long = math.dist(a, b)
        if long > LEAST and any(geometry.point_gap(p, a, b) < half for p in ends):
            cover.append((_ground(a, b, ((b[0] - a[0]) / long, (b[1] - a[1]) / long), half), None))
    for start, end in _covered(_stretches(pieces), geometry.FIT_SLACK_M, cover):
        low, high = end if start - SAME < low < end else low, start if start < high < end + SAME else high
    return [p for p in between(pieces, low, high) if p.length() > LEAST] or gap(opening, pieces)


def solids(pieces, spans):
    """The stretches of the wall between its openings; one with no length is left out, unless it is the post at a bend."""
    out, at = [], 0.0
    for low, high in [*sorted(spans), (sum(p.length() for p in pieces), 0.0)]:
        found = between(pieces, at, low) if low > at - 1e-9 else []
        if low - at > LEAST or (found and math.dist(found[0].u, found[-1].v) > 1e-6):
            out.append(found)
        at = max(at, high)  # openings to be demolished may overlap
    return out


def over(wall, elements):
    """The roof a wall rises to (`up_to`) when both are in the house at the same time, else None."""
    _, roof, *_ = elements.get(wall.get("up_to"), (None, None))
    return roof if roof and phase.meets(phase.status(wall, elements), phase.status(roof, elements)) else None


def cover(wall, elements):
    """The underside of that roof, as `roofs.underside` gives it, in heights above the floor of the wall; none while it is not known."""
    roof = over(wall, elements)
    if roof is None or None in (roof.get("level"), *map(wall.get, ("level", "path", "thickness"))):
        return []
    floors = [units.size(elements[item["level"]][1], "elevation") for item in (roof, wall)]
    return [] if None in floors else roofs.underside(roof, float(floors[0] - floors[1]))


def _stretches(pieces):
    """The line without its square ends in straight stretches: (from, to, its unit direction, where along the line it starts, its length
    along the line)."""
    out, run = [], pieces[0].length()
    for a, b, long in (stretch for piece in pieces[1:-1] for stretch in piece.stretches()):
        flat = math.dist(a, b)
        out.append((a, b, ((b[0] - a[0]) / flat, (b[1] - a[1]) / flat), run, long))
        run += long
    return out


def _ground(p, q, way, half):
    """The wall's width along a stretch from p to q."""
    dx, dy = -way[1] * half, way[0] * half
    return [(p[0] - dx, p[1] - dy), (q[0] - dx, q[1] - dy), (q[0] + dx, q[1] + dy), (p[0] + dx, p[1] + dy)]


def _covered(stretches, half, cover):
    """Where along the line the roof is over any of the wall's width, as (from, to). One that ends within half the thickness of an end of
    the `path`, at the corner there, is over all of that end."""
    found, out = [], []
    for a, b, way, run, long in stretches:
        scale = long / math.dist(a, b)
        for ring, _ in cover:
            along = [((x - a[0]) * way[0] + (y - a[1]) * way[1]) * scale for x, y in geometry.common(ring, _ground(a, b, way, half))]
            found += [(run + min(along), run + max(along))] if along else []
    end = stretches[-1][3] + stretches[-1][4] + half
    for low, high in sorted(found):
        if out and low < out[-1][1] + geometry.FIT_SLACK_M:
            before = out.pop()
            low, high = before[0], max(before[1], high)
        out.append((0.0 if low < 2 * half else low, end if high > end - 2 * half else high))
    return out


def tops(wall, high, cover, start=0.0, end=math.inf):
    """How high a wall of height `high` under a `cover` goes over its centreline, between two places along its line: (from, to, height at
    each) from one change to the next."""
    pieces, half = line(wall)
    stretches, out = _stretches(pieces), []
    spans, planes = _covered(stretches, half, cover), {plane for _, plane in cover}
    for a, b, _, run, long in stretches:
        under = [(geometry.height(plane, a), geometry.height(plane, b)) for plane in planes]
        cuts = [start, end, *(at for span in spans for at in span)]
        pairs = [(p - q, u - v) for (p, u), (q, v) in combinations([(high, high), *under], 2)]
        cuts += [run + long * one / (one - other) for one, other in pairs if one * other < 0]
        cuts = sorted({run, run + long, *(at for at in cuts if run < at < run + long)})
        for s, e in pairwise(cuts):
            if start <= s and e <= end:
                there = under if any(low < (s + e) / 2 < up for low, up in spans) else []
                out.append((s, e, *(max(high, min((p + (q - p) * (at - run) / long for p, q in there), default=high)) for at in (s, e))))
    return out


def blocks(wall, half, high, openings=(), cover=()):
    """A wall of half-thickness `half`, less its openings, as convex blocks (plan polygon, underside, top) that overlap at its bends. It is
    `high`, and where a `cover` is over it as high as that where that is higher, so a top is a level or a slope (`geometry.height`).
    The polygons have a positive shoelace area; an arc is short straight stretches, as `geometry.flatten` cuts it."""
    pieces = line(wall)[0]
    holes = [(*span(o, pieces), float(units.size(o, "sill") or 0), float(units.size(o, "head"))) for o in openings]
    stretches, planes, out = _stretches(pieces), list(dict.fromkeys(plane for _, plane in cover)), []
    spans = _covered(stretches, half, cover)

    def build(ground, at, slack=0.0):
        """What stands on a piece of the ground, `at` along the line."""
        under = planes if any(low - geometry.FIT_SLACK_M < at < up + geometry.FIT_SLACK_M for low, up in spans) else []
        parts = [part for piece, plane in geometry.lowest(ground, under)
                 for part in zip(geometry.parted(piece, plane, high), (plane, high), strict=True) if part[0]]
        for piece, top in parts or [(ground, high)]:
            low = 0.0
            for sill, head in [*sorted(hole[2:] for hole in holes if hole[0] + slack < at < hole[1] - slack), (top, 0.0)]:
                out.extend(geometry.filled(piece, [low], [sill, top]))
                low = max(low, head)

    for i, (a, b, way, run, long) in enumerate(stretches):
        scale = math.dist(a, b) / long
        ends = run - (0.0 if i else half), run + long + (0.0 if i < len(stretches) - 1 else half)
        cuts = sorted({*ends, *(at for cut in (*holes, *spans) for at in cut[:2] if ends[0] < at < ends[1])})
        for s, e in pairwise(cuts):
            if e - s >= LEAST:
                p, q = ((a[0] + way[0] * (at - run) * scale, a[1] + way[1] * (at - run) * scale) for at in (s, e))
                build(_ground(p, q, way, half), (s + e) / 2)
    for before, after in pairwise(stretches):
        if join := _join(before, after, half):
            build(join, after[3], SAME)
    return out


def _join(before, after, half):
    """The convex piece on the outside of the bend between two stretches of a wall, or None where it goes straight on."""
    (ux, uy), (vx, vy), (px, py) = before[2], after[2], after[0]
    cross, dot = ux * vy - uy * vx, ux * vx + uy * vy
    if abs(cross) < 1e-9:
        return None
    side = -half if cross > 0 else half
    first, second = (px - uy * side, py + ux * side), (px - vy * side, py + vx * side)
    tip = [(px - (uy + vy) * side / (1 + dot), py + (ux + vx) * side / (1 + dot))] if _mitred(dot) else []
    return geometry.positive([(px, py), first, *tip, second])


def _box(block):
    return [f(p[k] for p in block[1]) for k in (0, 1) for f in (min, max)]


def _left(block, other, pieces):
    """What is left of a block (owner, polygon, underside, top) when it keeps only `pieces` of its ground beside another, that is between
    the underside and the top of that; over and under the other it stays whole."""
    owner, ground, bottom, top = block
    if pieces == [ground]:
        return [block]
    low, high = other[2:]
    parts = [(ground, [bottom], [low, top]), *((piece, [bottom, low], [high, top]) for piece in pieces),
             (ground, [bottom, low, high], [top])]  # past the other's own ground its `low` may be over its `high`
    return [(owner, *found) for part in parts for found in geometry.filled(*part)]


def outside(blocks, others):
    """What is left of the blocks where others are, which stay whole."""
    for other in others:
        blocks = [left for block in blocks for left in _left(block, other, geometry.outside(block[1], other[1]))]
    return blocks


def _parted(one, two):
    """Two blocks as (blocks of the first, blocks of the second) that share no space and fill what they filled, or None when they are
    apart already. Of all the ways the one that leaves the fewest blocks, then the first whole."""
    shared = geometry.filled(geometry.common(one[1], two[1]), [one[2], two[2]], [one[3], two[3]])
    ways = [(_left(one, two, a), _left(two, one, b)) for a, b in geometry.partings(one[1], two[1])] if shared else []
    return min(ways, key=lambda way: (len(way[0] + way[1]), way[0] != [one]), default=None)


def apart(blocks):
    """The blocks with every overlap given to one of the two, so that no two faces lie on each other: at a corner, a T or a bend."""
    done, todo = [], [(block, 0) for block in blocks[::-1]]  # each still to be held against `done` from there on
    while todo:
        block, start = todo.pop()
        x0, x1, y0, y1 = _box(block)
        for i, (other, (u0, u1, v0, v1)) in enumerate(done[start:], start):
            found = _parted(other, block) if x0 < u1 and u0 < x1 and y0 < v1 and v0 < y1 else None
            if found:
                done[i:i + 1] = [(b, _box(b)) for b in found[0]]
                todo += [(b, i + len(found[0])) for b in found[1][::-1]]
                break
        else:
            done.append((block, (x0, x1, y0, y1)))
    return [block for block, _ in done]
