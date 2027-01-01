"""What a drawing of one level shows and where its labels go, for the SVG plan (plan.py) and the CAD drawing (dxf.py): in mm of the
level's local frame, x to the right and y down the page (only `lines`, the walls, stay in metres). The caller checks the spec first."""

import math
from typing import NamedTuple

from . import doors, furnishings, geometry, query, stairs, units, walls

NOTE = "Schematic only: not for construction."
LEAST = 0.45  # the smallest label, in font heights


class DrawingError(ValueError):
    pass


class View(NamedTuple):
    """What a drawing of one level shows, by element id. Of a future state that is also what it removes, as it was."""

    title: str
    level: str
    shown: query.Shown
    rooms: dict  # id -> its outline and its holes
    lines: dict  # wall id -> what `walls.line` gives, in metres
    openings: list  # (id, element), like the pieces of furniture and the stairs, in the order in which they are drawn
    around: dict  # opening id -> the line of its wall, of one that goes as it was built
    pieces: list
    footprints: dict
    flights: list
    marks: dict  # id -> "new" for what comes and for what is resized, moved or of another form, "demolish" for what goes, else None
    boxes: list  # (left, top, right, bottom) of what the name of a room keeps off; names that are drawn first add theirs
    extent: tuple  # (left, top, right, bottom)
    font: float  # the height of a letter

    @property
    def elements(self):
        return self.shown.elements

    def stays(self, eid):
        return self.marks[eid] != "demolish"


def mm(line):
    """Points in metres, or a line of [x, y, sweep to the next point], in mm."""
    return [(float(x * 1000), float(y * 1000), *sweep) for x, y, *sweep in line]


def _level(levels, level):
    if level is None:
        if len(levels) != 1:
            raise DrawingError("name the level with --level (" + (", ".join(levels) or "the spec has none") + ")")
        return levels[0]
    if level not in levels:
        raise DrawingError(f"no level {level!r}; levels: " + ", ".join(levels))
    return level


def _on(level, elements):
    """The elements less all that is drawn on other levels only."""
    def there(kind, item):
        if key := {"openings": "wall", "furnishings": "room"}.get(kind):
            kind, item, *_ = elements[item[key]]
        return kind not in ("rooms", "walls", "stairs") or level in (item["level"], item.get("to"))

    return {e: found for e, found in elements.items() if there(*found[:2])}


def view(house_dir, house_name, kinds, level=None, state=None):
    """The `View` of a level; raises `DrawingError` when there is nothing to draw. What moves to another level goes from the one and is new
    on the other."""
    shown = query.shown(house_dir, kinds)
    level = _level([e for e, _ in query.of(shown.elements, "levels")], level)
    shown = query.Shown(_on(level, shown.before), _on(level, shown.after))
    elements = shown.elements

    def reshaped(eid):
        (kind, item, _), was = elements[eid], shown.before.get(eid)
        return was and any(item.get(key) != was[1].get(key) for key, fs in kinds[kind]["fields"].items()
                           if key in ("wall", "level", "to") or not ("ref" in fs or "items" in fs or fs.get("type") == "text"))

    rooms = {e: [mm(ring) for ring in geometry.room_rings(d)] for e, d in query.of(elements, "rooms") if "outline" in d}
    lines = {e: walls.line(d) for e, d in query.of(elements, "walls") if "path" in d}
    flights = query.of(elements, "stairs")
    if not (rooms or lines or flights):
        raise DrawingError(f"level {level} has nothing to draw: no wall has a `path`, no room an `outline` and no stair meets it")
    openings = sorted(((e, d) for e, d in query.of(elements, "openings") if d["wall"] in lines and "path" in shown.among(e)[d["wall"]][1]),
                      key=lambda o: -(units.size(o[1], "sill") or 0))  # a door is drawn over the window above it
    around = {e: walls.line(shown.among(e)[d["wall"]][1]) for e, d in openings}
    # rugs lie under everything, then from the floor up, so a piece on a desk is drawn over the desk
    pieces = sorted(query.of(elements, "furnishings"),
                    key=lambda p: (p[1]["form"] != "rug", _level_in_stack(p[1], shown.among(p[0])), p[0]))
    corners = [p for outline, *_ in rooms.values() for p in outline]
    for run, half in lines.values():
        ends = [end for piece in run[1:-1] for stretch in piece.stretches() for end in stretch[:2]]
        corners += mm((x + s * half, y + s * half) for x, y in ends for s in (-1, 1))
        corners += mm(p[:2] for p in walls.outline(run, half))  # the tip of a bend and the corner of a slanted end reach past those
    for e, d in openings:
        if e not in shown.after:
            run, half = around[e]
            gap = walls.gap(d, run)
            corners += mm(p[:2] for p in walls.outline(gap, half))
            for piece in gap:
                if piece.arc:
                    x, y, radius, *_ = piece.arc
                    r = radius + half
                    corners += mm(p for p in ((x - r, y), (x + r, y), (x, y - r), (x, y + r)) if 0 <= piece.along(p) <= piece.length())
        if hung := doors.hang(d, *around[e]):
            corners += mm(doors.reach(hung))
    wells = []
    for _, d in flights:
        path, width, risers, _ = stairs.layout(d)
        wells.append(stairs.strip(path, width, risers[0], risers[-1]))
        corners += mm(wells[-1])
    footprints = {e: furnishings.footprint(d, shown.among(e)) for e, d in pieces}
    for e, d in pieces:
        corners += mm(footprints[e] or [geometry.point(d["at"])])
    (left, *_, right), (top, *_, bottom) = map(sorted, zip(*corners, strict=True))
    solid = [footprints[e] for e, d in pieces if d["form"] != "rug"]
    title = [house_name, str(elements[level][1].get("name", level)), *([f"future state {state}"] if state else [])]
    drawn = (*rooms, *lines, *dict(flights), *dict(openings), *dict(pieces))
    marks = {e: shown.status.get(e, "new" if reshaped(e) else None) for e in drawn}
    font = max(max(right - left, bottom - top) / 45, 100.0)
    boxes = [_box(c) for c in solid + wells if c]
    boxes += [_name_box(d, shown.among(e), font) for e, d in pieces if d["form"] == "rug"]  # keep room names off rug labels
    return View(title=" - ".join(title), level=level, shown=shown, rooms=rooms, lines=lines, openings=openings, around=around,
                pieces=pieces, footprints=footprints, flights=flights, marks=marks, boxes=boxes,
                extent=(left, top, right, bottom), font=font)


def name(eid, view):
    return str(view.elements[eid][1].get("name", eid))


def in_feet(item):
    """True when most of the outline of a room is written in feet or inches."""
    feet = [v.split()[-1] in ("ft", "in") for p in item["outline"] for v in p]
    return sum(feet) > len(feet) / 2


def area(item):
    """The net floor area of a room, in the units that its outline is written in."""
    found = float(geometry.net_area(geometry.room_rings(item)))
    return f"{found / float(units.UNITS['ft2'][1]):.1f} ft2" if in_feet(item) else f"{found:.2f} m2"


def door(item, line):
    """(hinge, end of the shut leaf, its end when open at 90 degrees, leaf length, 1 when it opens clockwise as drawn or else -1); None
    when the spec does not say how the door hangs. `line` is what `walls.line` gives."""
    hung = doors.hang(item, *line)
    if hung is None:
        return None
    (ux, uy), (vx, vy) = hung[1:3]
    return *mm([hung[0], *doors.tips(hung)]), hung[3] * 1000, 1 if ux * vy > uy * vx else -1


def stair(item, up, font):
    """What a stair is drawn with: its outline, a line at every riser between the ends, an arrow the way one walks (`up` from
    the foot, else down from the top), the arrow's head, and the word by its first steps as (text, degrees, 1 when it runs along the
    arrow or -1 when that would be upside down, font height)."""
    path, width, risers, _ = stairs.layout(item)
    outline = mm(stairs.strip(path, width, risers[0], risers[-1]))
    treads = [mm(stairs.sections(path, width, at, at)[0]) for at in risers[1:-1]]
    way = mm(path if up else path[::-1])
    (ax, ay), (bx, by), (cx, cy), (dx, dy) = *way[:2], *way[-2:]
    size = math.dist((cx, cy), (dx, dy))
    wing = min(font / 2, width * 250, size / 2)
    ux, uy = (dx - cx) / size * wing, (dy - cy) / size * wing
    head = [(dx - ux - uy / 2, dy - uy + ux / 2), (dx, dy), (dx - ux + uy / 2, dy - uy - ux / 2)]
    word, turn = "up" if up else "down", math.degrees(math.atan2(by - ay, bx - ax))
    flip = -1 if turn >= 90 or turn < -90 else 1  # never upside down
    room = math.dist((ax, ay), (bx, by)) - wing  # the word stands on the first steps, along the arrow and clear of its head
    size = min(font * 0.8, width * 400, room / (1 + 0.7 * len(word)))
    return outline, treads, way, head, (word, turn if flip > 0 else turn - 180, flip, size)


def text_width(text):
    """A generous width of a label in font heights: the renderer picks the font, so it is estimated from the wide common ones."""
    return max(sum(1 if c > "\u2e7f" or c in "MWmw" else 0.75 if c.isupper() else 0.6 for c in text), 1)


def _fit(text, size, w, d, turn=0.0, oval=False):
    """(the largest font height up to `size` at which a label stays on a w by d piece turned by `turn` degrees, whether it then
    reads up the page). It reads across unless a quarter turn makes it clearly larger."""
    wide, far, w, d = text_width(text), math.hypot if oval else max, max(w, 1), max(d, 1)

    def largest(angle):  # two corners of the label in the piece's frame; the other two mirror them
        cos, sin = math.cos(math.radians(angle)), math.sin(math.radians(angle))
        return min(size, 1 / max(far(abs(wide * cos - k * sin) / w, abs(wide * sin + k * cos) / d) for k in (1, -1)))

    across, up = largest(turn), largest(turn + 90)
    return (up, True) if up > 1.1 * across else (across, False)


def label_box(text, x, y, size, up):
    """The (left, top, right, bottom) a label covers."""
    long = text_width(text) * size / 2
    return (x - size / 2, y - long, x + size / 2, y + long) if up else (x - long, y - size, x + long, y + size / 4)


def _box(corners):
    """The (left, top, right, bottom) of corners in metres."""
    xs, ys = zip(*mm(corners), strict=True)
    return min(xs), min(ys), max(xs), max(ys)


def piece_label(item, elements, font):
    """(the name of a piece, its font height, whether it reads up the page): as large as fits on the piece, if its size is known."""
    text, shape = str(item.get("name", item["form"])), furnishings.local_shape(item, elements)
    if shape is None:
        return text, font * 0.6, False
    w, d = (1000 * (max(v) - min(v)) for v in zip(*shape, strict=True))
    round_ = "outline" not in item and item.get("shape") == "round"
    return text, *_fit(text, font * 0.6, w, d, geometry.rotation(item), round_)


def _name_box(item, elements, font):
    [(x, y)], (text, size, up) = mm([geometry.point(item["at"])]), piece_label(item, elements, font)
    return label_box(text, x, y if up else y + size / 2.4, size, up)


def hidden(eid, view):
    """True when the name of a piece would run over another that stays or, unless it goes itself, under one: a rug below a table."""
    ids, pieces = [e for e, _ in view.pieces], dict(view.pieces)
    left, top, right, bottom = _name_box(pieces[eid], view.shown.among(eid), view.font)
    over = ids[ids.index(eid) + 1:] if view.stays(eid) else ids  # they are in the order in which they are drawn
    others = (view.footprints[e] for e in over if view.stays(e) and pieces[e]["form"] != "rug")
    return any(left < c and a < right and top < d and b < bottom for a, b, c, d in (_box(o) for o in others if o))


def _level_in_stack(item, elements):
    """(height, how many pieces are under it): the drawing order, also when a height below is unknown."""
    height, hops = 0.0, 0
    while True:
        height = max(height, furnishings.base(item, elements) or 0.0)
        if "on" not in item:
            return height, hops
        hops, item = hops + 1, elements[item["on"]][1]


def _floor(rings, at):
    """The (left, right) stretches of floor on the row `at` of an outline and its holes: even-odd, so between crossings 0-1, 2-3, ..."""
    crossings = sorted(x1 + (at - y1) * (x2 - x1) / (y2 - y1) for ring in rings
                       for (x1, y1), (x2, y2) in geometry.sides(ring) if (y1 > at) != (y2 > at))
    return list(zip(crossings[0::2], crossings[1::2], strict=True))


def _label_at(rings):
    """Where the name of a room goes, and the floor that it has there: the middle of the widest stretch on the row of the centroid, as
    (y, (left, right), (top, bottom))."""
    y = geometry.middle(rings[:1])[1]
    across = max(_floor(rings, y), key=lambda s: s[1] - s[0])
    turned = [[(y, x) for x, y in ring] for ring in rings]
    return y, across, min(_floor(turned, sum(across) / 2), key=lambda s: max(s[0] - y, y - s[1]))


def _clear_of(x, y, font, boxes, floor, above, below, across):
    """Where a room's name goes, the centre or the nearest step up or down where pieces cover less of it, best none; and whether that is
    none. The name reaches `above` and `below` that point and `across` to either side, and a step keeps it between the top and bottom of the
    `floor`."""
    def covered(at):
        return round(sum(max(min(at + below, bottom) - max(at - above, top), 0) for left, top, right, bottom in boxes
                         if left - across < x < right + across))

    first, last = floor[0] + above, floor[1] - below
    if first > last:  # it fits nowhere
        return y, False
    steps = [0, *(step for k in range(2, int((last - first) / font) + 2) for step in (k, -k))]
    best = min((min(max(y + step * font, first), last) for step in steps), key=covered)
    return best, not covered(best)


def room_label(eid, view, below=0.5):
    """(x, y, size, up, (width, depth) of the floor there, whether nothing covers it): where the name of a room goes and how large, on its
    floor and clear of the furniture when it can be. `below` is how far what is written there reaches under that point when it reads
    across, in font heights."""
    text, rings = name(eid, view), view.rooms[eid]
    y, (left, right), (top, bottom) = _label_at(rings)
    x, font = (left + right) / 2, view.font
    # the outline may run along the middle of the walls, so half a font height is left for them
    size, up = _fit(text, font, right - left - font / 2, bottom - top - font / 2)
    size = max(size, LEAST * font)  # a room always keeps its name
    along = text_width(text) * size / 2
    above, below, across = (along, along, below * size) if up else (size, below * size, along)
    # a step past a corner could take half the name into the next room, so the room's edges that are upright, or nearly, count as pieces
    edges = [(min(a, c), min(b, d), max(a, c), max(b, d)) for ring in rings
             for (a, b), (c, d) in geometry.sides(ring) if abs(a - c) < font / 4]
    y, clear = _clear_of(x, y, font, view.boxes + edges, (top, bottom), above, below, across)
    return x, y, size, up, (right - left, bottom - top), clear
