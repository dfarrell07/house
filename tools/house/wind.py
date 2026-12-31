"""The wind on a house on posts or piles, for a study of how to brace it (tools/house/studies.py): `parts` reads the outer walls, roofs,
raised floors, and posts and braces in the open from the spec, `forces` puts the coefficients to them for a wind that blows one way, and
`render` prints them for whoever checks. Where each number comes from: docs/study-methods.md "Wind"."""

import math
from itertools import pairwise, product

from . import geometry, query, roofs, slabs, supports, units, walls
from .links import reach

USE = "An estimate to discuss with a structural engineer, never proof that a support is safe."
# what goes from the least to the most together: walls, bars and the slopes that the wind blows up; the rest
RANGES = SIDEWAYS, LIFT = "wind_sideways", "wind_lift"
HALF_AIR = 0.613  # Pa for each (m/s)2
OPEN = (0.05, 2.0)  # the roughness of open flat ground in metres, and the height below which the wind is taken as no slower
TERRAIN = {"sea": (0.003, 1.0), "open": OPEN, "suburban": (0.3, 5.0)}
WALLS = ((0.25, 0.7, -0.3), (1.0, 0.8, -0.5), (5.0, 0.8, -0.7))  # height over depth along the wind: the windward face, the leeward one
TOGETHER = (0.85, 1.0)  # of the force on the two: what acts at one time
UP, DOWN, ALONG = "slope the wind blows up", "slope the wind blows down", "slope along the wind"
FLATTEST, STEEPEST = 5.0, 30.0  # degrees: the first and the last row for a slope, as (pitch, lowest, highest)
GABLE = {UP: ((5.0, -0.6, 0.0), (15.0, -0.3, 0.2), (30.0, -0.2, 0.4)),
         DOWN: ((5.0, -0.6, 0.2), (15.0, -1.0, 0.0), (30.0, -0.5, 0.0)),
         ALONG: ((5.0, -0.7, -0.6), (15.0, -0.6, -0.5), (30.0, -0.8, -0.5))}
SHED = {UP: ((5.0, -0.6, 0.0), (15.0, -0.3, 0.2), (30.0, -0.2, 0.4)),
        DOWN: ((5.0, -0.8, -0.8), (15.0, -0.9, -0.9), (30.0, -0.8, -0.8)),
        ALONG: ((5.0, -0.6, -0.5), (15.0, -0.8, -0.7), (30.0, -1.0, -0.8))}
FLAT = (-0.7, 0.2)
UNDER, CLEAR = (-1.10, 0.8), 1 / 3  # under a floor that is clear of the ground by this share of the height of the house, or more
SHARP, ROUND = (2.0, 2.0), (0.7, 2.0)
REACH = 0.1  # metres past the face of a wall: where its room is, or the open air
GAP = 0.1, 0.5  # metres that a wall may end below the roof over it, on average, and that the walls of a storey may lack on a side
LOWER = ", so the figures are a lower bound"  # what is left out only adds to what is counted
EAVES = 1.0  # metres that a corner of a roof may lie outside every room
QUARTER = math.cos(math.radians(45)) - 1e-9
DIAGONAL = 0.75  # of the force sideways of each of the two winds square to the house beside one along its diagonal


class WindError(ValueError):
    pass


def exposure(height, terrain):
    """K: the gust pressure `height` metres above ground of this terrain, over that 10 m above open flat ground."""
    return profile(height, *TERRAIN[terrain]) / profile(10.0, *OPEN)


def profile(height, rough, least):
    """The peak pressure over half the density of air times the square of the basic speed (EN 1991-1-4 (4.3) to (4.8))."""
    log = math.log(max(height, least) / rough)
    return (0.19 * (rough / OPEN[0]) ** 0.07 * log) ** 2 * (1 + 7 / log)


def between(rows, x):
    """The numbers of a table at x, in a straight line between its rows and those of the nearest row beyond them."""
    for (a, *low), (b, *high) in pairwise(rows):
        if x <= b:
            return [p + (q - p) * max(x - a, 0.0) / (b - a) for p, q in zip(low, high, strict=True)]
    return list(rows[-1][1:])


def _covers(roof, room):
    """Whether a roof is over more than a tenth of a room; its overhang does not count."""
    rings = [geometry.room_rings(item) for item in (roof, room) if "outline" in item]
    return len(rings) == 2 and geometry.shared_area(*rings) > geometry.net_area(rings[1]) / 10


def _wall(eid, wall, elements, floor):
    """The outer face of a wall in straight stretches; none for one between two rooms."""
    rooms, cover = [elements[room][1] for room in wall.get("bounds", [])], walls.cover(wall, elements)
    if len(rooms) > 1:
        if cover and not all(_covers(walls.over(wall, elements), room) for room in rooms):
            raise WindError(f"{wall['up_to']} is over one of its two rooms only: its part above a lower roof is outside and not counted")
        return []
    if not rooms or "path" not in wall or "outline" not in rooms[0]:
        raise WindError("its `path`, or the one room that it `bounds` with its `outline`, is not there: which side is outside?")
    ring = [tuple(map(float, p)) for p in geometry.points(rooms[0]["outline"], 3, "polygon")]
    (first, *pieces, _), half = walls.line(wall)
    high, run, out = float(units.size(wall, "height")), first.length(), []
    for a, b, long in (stretch for piece in pieces for stretch in piece.stretches()):
        ux, uy = ((q - p) / math.dist(a, b) for p, q in zip(a, b, strict=True))
        mid = (a[0] + b[0]) / 2, (a[1] + b[1]) / 2
        faces = [(x, y, 0.0) for x, y in ((uy, -ux), (-uy, ux))
                 if geometry.within((mid[0] - x * (half + REACH), mid[1] - y * (half + REACH)), ring)]
        if len(faces) != 1:
            raise WindError(f"the outline of {wall['bounds'][0]} does not say which side of it is outside")
        tops = walls.tops(wall, high, cover, run - 1e-9, run + long + 1e-9)
        area = sum((e - s) * (p + q) / 2 for s, e, p, q in tops)
        up = sum((e - s) * (p * p + p * q + q * q) / 6 for s, e, p, q in tops) / area
        out.append({"element": eid, "kind": "wall", "level": wall["level"], "area": area, "at": (*mid, floor + up), "out": faces[0],
                    "top": floor + max(max(p, q) for *_, p, q in tops), "plan": [
                        (x + faces[0][0] * way, y + faces[0][1] * way) for (x, y), way in ((a, half), (b, half), (b, -half), (a, -half))]})
        run += long
    return out


def _gap(wall, elements):
    """Refuses an outer wall that the spec ends below the roof over it."""
    if "up_to" in wall and not walls.cover(wall, elements):
        raise WindError(f"only up to its `height`: the roof that it goes up to is not there or not measured enough{LOWER}")
    room, high = elements[wall["bounds"][0]][1], float(units.size(wall, "height"))
    for rid in [rid for rid, roof in query.of(elements, "roofs", level=wall["level"]) if "up_to" not in wall and _covers(roof, room)]:
        tops = walls.tops(wall, high, walls.cover({**wall, "up_to": rid}, elements))
        if (gap := sum((e - s) * ((p + q) / 2 - high) for s, e, p, q in tops)) > GAP[0] * sum(e - s for s, e, *_ in tops):
            raise WindError(f"only up to its `height`: {gap:.1f} m2 more lie below {rid}, but it has no `up_to`{LOWER}")


def _roof(eid, roof, floor):
    """The planes of a roof, with its overhang and less its holes."""
    out = []
    for ring, plane in roofs.underside(roof, holes=geometry.room_holes(roof)):
        gx, gy = plane[1:] if isinstance(plane, tuple) else (0.0, 0.0)
        long, mid = math.hypot(1.0, gx, gy), geometry.middle([ring])
        out.append({"element": eid, "kind": "roof", "form": roof["form"], "area": geometry.area(ring) * long, "plan": ring,
                    "at": (*mid, floor + geometry.height(plane, mid)), "out": (-gx / long, -gy / long, 1 / long),
                    "top": floor + max(geometry.height(plane, p) for p in ring)})
    if not out:
        raise WindError("it is not measured enough: " + (", ".join(k for k in roofs.unmeasured(roof) if k != "thickness") or "its form"))
    if math.degrees(math.acos(out[0]["out"][2])) > STEEPEST + 1e-6:
        raise WindError(f"it is steeper than {STEEPEST:g} deg, for which no numbers were verified")
    return out


def _rooms(elements, building, fits):
    """The outlines of the rooms of a building on the levels whose elevation fits, by their ids."""
    return {rid: geometry.room_rings(room) for rid, room in query.of(elements, "rooms")
            if "outline" in room and (level := elements[room["level"]][1])["building"] == building and fits(units.size(level, "elevation"))}


def _open(roof, elements, building, floor):
    """Refuses a roof that the wind gets under: its figures are those of the roof of closed rooms."""
    rooms = _rooms(elements, building, floor.__eq__)
    if any(all(not geometry.within(p, ring) and min(geometry.point_gap(p, a, b) for a, b in geometry.sides(ring)) > EAVES
               for ring, *_ in rooms.values()) for p in geometry.points(roof["outline"], 3, "polygon")):
        raise WindError(f"it reaches more than {EAVES:g} m past the rooms under it, as over a porch: "
                        f"the wind under that is not counted{LOWER}")
    over = [geometry.room_rings(other) for _, other in query.of(elements, "roofs", level=roof["level"]) if "outline" in other]
    over += _rooms(elements, building, floor.__lt__).values()
    for rid, rings in rooms.items():
        if _covers(roof, elements[rid][1]) and sum(geometry.shared_area(one, rings) for one in over) < 0.9 * geometry.net_area(rings):
            raise WindError(f"{rid} is under a roof for a part only: the wind gets under it there, which is not counted{LOWER}")


def _floor(eid, slab, elements, on, building, floor):
    """The underside of a floor that beams carry to posts in the open, as far as rooms are over it, and how far `clear` of the ground."""
    beams = {at: to for at, to in on.items() if at == eid or elements[at][0] == "beams"}
    under = [elements[post][1] for post in reach(beams, eid) if elements[post][0] == "posts"]
    if slab.get("form") != "floor" or "outline" not in slab or not under:
        return []
    if not (grounds := [ground for post in under if (ground := supports.ground_of(post, elements)) is not None]):
        raise WindError("no post under it has the `ground` beside it: is it open below?")
    low, top = slabs.heights(slab)
    high, rings = float(floor + (top if low is None else low)), geometry.room_rings(slab)
    if below := [rid for rid, room in _rooms(elements, building, floor.__gt__).items() if geometry.shared_area(rings, room) > 0.01]:
        raise WindError(f"{', '.join(below)} under it: it is not open below all over, and no numbers were found for that")
    pieces = [shared for room in _rooms(elements, building, floor.__eq__).values()
              for one in geometry.convex(rings) for other in geometry.convex(room) if (shared := geometry.common(one, other))]
    return [{"element": eid, "kind": "floor", "area": geometry.area(p), "at": (*geometry.middle([p]), high), "out": (0.0, 0.0, -1.0),
             "clear": high - float(min(grounds)), "plan": p} for p in pieces]  # none under an open deck


def _bar(eid, kind, item, elements):
    """A post from the ground up, or a brace: its two ends and how `wide` its wider side is. A post that ends below the ground has none."""
    if lacks := [k for k in ("width", "depth") if k not in item]:
        raise WindError(f"{', '.join(lacks)} not measured")
    ground, axes = supports.ground_of(item, elements), supports.axes(eid, elements)
    if kind == "posts" and ground is None:
        raise WindError("no `ground` beside it: taken as out of the wind")
    if not axes:
        raise WindError("where it is, or how high, is not measured")
    (*at, low), high = axes[0]
    ends = ((*at, max(low, ground)), high) if kind == "posts" else axes[0]
    wide = float(max(units.size(item, "width"), units.size(item, "depth")))
    return [{"element": eid, "kind": "bar", "round": item.get("shape") == "round", "wide": wide, "ends": ends,
             "at": [(p + q) / 2 for p, q in zip(*ends, strict=True)]}][:kind != "posts" or ends[1][2] > ends[0][2]]


def _missing(faces, rings):
    """Metres of outer wall that a storey lacks on a side or on two opposite ones, by its walls and by how wide its rooms are."""
    (nx, ny, _), out = max(faces, key=lambda part: part["area"], default={"out": (1.0, 0.0, 0.0)})["out"], 0.0
    for x, y in ((nx, ny), (-ny, nx)):
        turned = [math.dist(*part["plan"][:2]) * (part["out"][0] * x + part["out"][1] * y) for part in faces]
        sides, wide, end = [sum(max(way * t, 0.0) for t in turned) for way in (1, -1)], 0.0, -math.inf
        for a, b in sorted((min(across), max(across)) for across in ([q * x - p * y for p, q in ring] for ring in rings)):
            wide, end = wide + max(b - max(a, end), 0.0), max(b, end)
        out = max(out, max(*sides, wide) - min(sides))
    return out


def place(elements):
    """Building -> (the middle of the outline of its outer walls at the lowest ground beside a post, a direction square to these walls)."""
    paths, grounds, out = {}, {}, {}
    for kind, item, *_ in elements.values():
        building = elements[item["level"]][1]["building"] if kind in ("walls", "posts") else None
        if kind == "walls" and len(item.get("bounds", [])) == 1 and "path" in item:
            paths.setdefault(building, []).append([tuple(map(float, p)) for p in geometry.points(item["path"], 2, "polyline")])
        elif kind == "posts" and (ground := supports.ground_of(item, elements)) is not None:
            grounds.setdefault(building, []).append(float(ground))
    for building in paths.keys() & grounds.keys():
        way = max((math.dist(a, b), math.degrees(math.atan2(b[1] - a[1], b[0] - a[0]))) for p in paths[building] for a, b in pairwise(p))[1]
        x, y = ((min(across) + max(across)) / 2 for across in zip(*(p for path in paths[building] for p in path), strict=True))
        out[building] = (x, y, min(grounds[building])), round(way, 3) % 90
    return out


def parts(elements):
    """Building -> (what the wind acts on there, what has no figures or too few -> why). A part is a face with its outline on the `plan`,
    `area`, middle `at` (x, y on the plan, elevation) and the direction `out` of it, or a bar."""
    found, on = {}, {eid: [to for to in item.get("on") or [] if to in elements] for eid, (_, item, *_) in elements.items()}
    for eid, (kind, item, *_) in elements.items():
        if kind not in ("walls", "roofs", "slabs", "posts", "braces"):
            continue
        level = elements[item["level"]][1]
        floor, building = units.size(level, "elevation"), level["building"]
        here, lacks = found.setdefault(building, ([], {}))
        try:
            new = (_wall(eid, item, elements, float(floor)) if kind == "walls" else _roof(eid, item, float(floor)) if kind == "roofs" else
                   _floor(eid, item, elements, on, building, floor) if kind == "slabs" else _bar(eid, kind, item, elements))
            here += new  # one refused below stays with its outside pressures: it is named, and what it lacks only adds to them
            if kind == "walls" and new:
                _gap(item, elements)
            if kind == "roofs":
                _open(item, elements, building, floor)
        except WindError as e:
            lacks[eid] = str(e)
    for building, (here, lacks) in found.items():
        if not any(elements[eid][0] == "roofs" for eid in (*lacks, *(part["element"] for part in here))):
            lacks[building] = "no roof is in the spec"
        for level in sorted({wall["level"] for _, wall in query.of(elements, "walls")}):
            rings = [geometry.room_rings(room)[0] for _, room in query.of(elements, "rooms", level=level)
                     if "outline" in room]
            if (elements[level][1]["building"] == building
                    and (gap := _missing([part for part in here if part.get("level") == level], rings)) > GAP[1]):
                lacks[level] = f"{gap:.1f} m of outer wall are missing on one side or two: not in the spec, named here, or a roof is there"
    return found


def height(here, ground):
    """How high the highest of some parts is above the ground."""
    if not (tops := [part["top"] for part in here if "top" in part]):
        raise WindError("it needs a measured outer wall or roof")
    return max(tops) - ground


def _on_face(part, turned, on_walls, high):
    """(how a wall, a roof or a floor stands to the wind, which of `RANGES` it goes with, its coefficients). `turned` is from -1, where its
    outside faces the wind, to 1, where it faces away; `on_walls` are the coefficients of a wall that does the one and the other."""
    if part["kind"] == "wall":
        side, one = ("windward", on_walls[0]) if turned < 0 else ("leeward", on_walls[1])
        return f"{side}, table 7.1", SIDEWAYS, [one * share for share in TOGETHER]
    if part["kind"] == "floor":
        return "underside", LIFT, [c * min(part["clear"] / high / CLEAR, 1.0) for c in UNDER]
    slope = UP if turned <= -QUARTER else DOWN if turned >= QUARTER else ALONG
    which, pitch = SIDEWAYS if slope == UP else LIFT, math.degrees(math.acos(part["out"][2]))
    if pitch < FLATTEST - 1e-6:
        return "flat, table 7.2", which, FLAT
    rows, table = (SHED, "7.3") if part["form"] == "shed" else (GABLE, "7.4")
    return f"{slope}, table {table}", which, between(rows[slope], pitch)


def forces(here, ground, toward):
    """What a wind `toward` so many degrees on the plan (0 to the right, 90 down the page) does to each part at a pressure of 1: (the part,
    how it stands to the wind, which of `RANGES` it goes with, and the coefficient and the force (x, y, upward) at both ends of that)."""
    dx, dy = (round(f(math.radians(toward)), 12) for f in (math.cos, math.sin))
    high, faced = height(here, ground), [x * dx + y * dy for part in here for x, y in part.get("plan", [])]
    on_walls, out = between(WALLS, high / (max(faced) - min(faced))), []
    for part in here:
        if part["kind"] == "bar":
            a, b = part["ends"]
            along = (b[0] - a[0]) * dx + (b[1] - a[1]) * dy
            area = part["wide"] * math.dist(a, (b[0] - along * dx, b[1] - along * dy, b[2]))
            push = area * dx, area * dy, 0.0
            faces, which, ends = "all round, 7.6 and 7.7", SIDEWAYS, ROUND if part["round"] else SHARP
        else:
            (nx, ny, nz), area = part["out"], part["area"]
            into = -(nx * dx + ny * dy) * area  # and nothing across the wind
            push = into * dx, into * dy, -nz * area
            faces, which, ends = _on_face(part, -into / area / (math.hypot(nx, ny) or 1.0), on_walls, high)
        way = push[2] if which == LIFT else push[0] * dx + push[1] * dy
        ends = sorted(ends, key=lambda c, way=way: c * way)  # the least lift or push along the wind first; what has none stays as it is
        out.append((part, faces, which, ends, [tuple(c * v for v in push) for c in ends]))
    return out


def ways(square):
    """The four ways square to the house and its four diagonals, in degrees on the plan."""
    return sorted(round((square + 45 * n) % 360, 3) % 360 for n in range(8))  # as `study_file.directions`


def diagonal(square, toward):
    return 1 < (toward - square) % 90 < 89


def blow(here, ground, square, toward):
    """The forces of a wind that goes toward one of these eight ways, as (number of the part in `here`, which of `RANGES`, the force at the
    least of it, at the most, number of the square wind that it is of). Along a diagonal each part is there once for each of the two winds
    beside it, with the sideways forces shared out and the lift whole: `stronger` says which one's lift is to count."""
    turned = diagonal(square, toward)
    winds = [forces(here, ground, way) for way in ((toward - 45, toward + 45) if turned else (toward,))]
    share = DIAGONAL if turned else 1.0
    return [(n, which, *([share * x, share * y, up] for x, y, up in ends), w)
            for w, wind in enumerate(winds) for n, (_, _, which, _, ends) in enumerate(wind)]


def stronger(blown, fraction):
    """The number of the wind of a diagonal whose lift is the greater, with each of `RANGES` so far (0 to 1) from its least to its most."""
    lift = {}
    for _, which, least, most, w in blown:
        lift[w] = lift.get(w, 0.0) + least[2] + (most[2] - least[2]) * fraction[which]
    return max(sorted(lift), key=lambda w: round(lift[w], 6), default=0)


def pressure(high, terrain, speed):
    """In Pa, of a 3 s gust of so many m/s 10 m above open flat ground, for a house so high."""
    return HALF_AIR * exposure(high, terrain) * speed ** 2


def _span(values, digits=1):
    low, high = (f"{round(v, digits) + 0.0:.{digits}f}" for v in (min(values), max(values)))
    return low if low == high else f"{low} to {high}"


def render(elements, speeds, terrain, as_built):
    """The wind on each building, from the first speed to the last: on the whole and on each part, for the four ways square to its walls."""
    places, lines = place(as_built), [USE, f"In kN and kN m, for a 3 s gust of {_span(speeds)} m/s 10 m above open flat ground. The tables "
                                           'are of EN 1991-1-4; all else is in docs/study-methods.md "Wind". A wind along a diagonal '
                                           f"takes {DIAGONAL:g} of the push of both ways beside it, and the lift of the stronger one"]
    for building, (here, lacks) in sorted(parts(elements).items()):
        if building not in places:
            lines.append(f"{building}: it needs a measured outer wall, and a post with the `ground` beside it")
            continue
        about, square = places[building]
        high = height(here, about[2])
        q = [pressure(high, terrain, speed) / 1e3 for speed in speeds]
        lines.append(f"{building}: {high:.2f} m high above the lowest ground beside a post, gust pressure ({terrain}) {_span(q, 3)} kPa; "
                     f"it tips over about x {about[0]:.2f} m, y {about[1]:.2f} m at that ground")
        for toward in (square + 90.0 * n for n in range(4)):
            dx, dy = math.cos(math.radians(toward)), math.sin(math.radians(toward))
            rows, whole = {}, {which: [[0.0] * 3, [0.0] * 3] for which in RANGES}
            for part, faces, which, ends, pushes in forces(here, about[2], toward):
                rx, ry, rz = (a - b for a, b in zip(part["at"], about, strict=True))
                own = rows.setdefault((part["element"], faces, _span(ends, 2)), [[0.0] * 3, [0.0] * 3])  # its planes and stretches together
                for n, (x, y, up) in enumerate(pushes):
                    along = x * dx + y * dy
                    for total in (whole[which][n], own[n]):
                        total[:] = map(sum, zip(total, (along, up, rz * along - (rx * dx + ry * dy) * up), strict=True))
            along, up, over = (_span([(one[k] + two[k]) * v for one, two in product(*whole.values()) for v in q]) for k in range(3))
            lines.append(f"toward {toward:g} deg: {along} sideways, {up} up, {over} tipping")
            for (eid, faces, ends), own in rows.items():
                if max(abs(v) for one in own for v in one[:2]) > 1e-6:  # a wall along the wind gets nothing
                    along, up = (_span([one[k] * v for one in own for v in q]) for k in (0, 1))
                    lines.append(f"  {eid}: {along} sideways, {up} up ({faces}, {ends})")
        lines += [f"INCOMPLETE, {eid}: {why}" for eid, why in sorted(lacks.items())]
    return "\n".join(lines) + "\n"
