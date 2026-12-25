"""`python3 -m tools.house plan`: one level as a deterministic SVG floor plan on stdout.

Only plain elements are drawn (sealed kinds never are): room outlines and names, walls as their centreline stroked at their
thickness, openings placed by `offset` along the wall, a door with its swing when the spec says how it hangs, and stairs on both
levels they join. What is new is green, what is to be demolished a dashed red outline over the rest. Coordinates are millimetres of
the level's local frame, x to the right and y down the page. The caller checks the spec first.
"""

import math
import re
from types import SimpleNamespace
from xml.sax.saxutils import escape, quoteattr

from . import doors, furnishings, geometry, query, stairs, units

# characters XML 1.0 cannot hold at all, escaped or not
_NOT_XML = re.compile("[^\t\n\r\x20-퟿-�\U00010000-\U0010ffff]")
NOTE = "Schematic only: not for construction."
OPENING_STEPS = 8  # pieces of the line across an opening on a curved wall
LEAST = 0.45  # the smallest label, in font heights
NEW, NEW_FILL, GONE = "#1e8a3c", "#cfe8d4", "#c0392b"  # what is new, and what is to be demolished
STRUCK = {"fill": GONE, "text_decoration": "line-through"}


class PlanError(ValueError):
    pass


def _n(x):
    """A number as SVG text: at most one decimal, never `-0`."""
    text = f"{x:.1f}".removesuffix(".0")
    return "0" if text == "-0" else text


def _attrs(**kw):
    return "".join(f" {k.rstrip('_').replace('_', '-')}={quoteattr(_NOT_XML.sub('', _n(v) if isinstance(v, (int, float)) else v))}"
                   for k, v in kw.items())


def _tag(name, text=None, **kw):
    if text is None:
        return f"<{name}{_attrs(**kw)}/>"
    return f"<{name}{_attrs(**kw)}>{escape(_NOT_XML.sub('', text))}</{name}>"


def _mm(value, least, what):
    return [(float(x * 1000), float(y * 1000)) for x, y in geometry.points(value, least, what)]


def _length_mm(text):
    return float(units.to_si(text, "length") * 1000)


def _points(pts):
    return " ".join(f"{_n(x)},{_n(y)}" for x, y in pts)


def _along(path, at):
    """The point `at` mm along a path, and the unit direction of the stretch it is on."""
    run = 0.0
    for (x1, y1), (x2, y2) in zip(path, path[1:], strict=False):
        step = math.hypot(x2 - x1, y2 - y1)
        ux, uy = (x2 - x1) / step, (y2 - y1) / step
        if at <= run + step:
            break
        run += step
    return (x1 + ux * (at - run), y1 + uy * (at - run)), (ux, uy)


def _centre(pts):
    """Area centroid of a simple polygon."""
    ox, oy = pts[0]
    rel = [(x - ox, y - oy) for x, y in pts]
    cross = [(x1 * y2 - x2 * y1, x1 + x2, y1 + y2) for (x1, y1), (x2, y2) in zip(rel, rel[1:] + rel[:1], strict=True)]
    total = 3 * sum(c for c, _, _ in cross)
    return ox + sum(c * x for c, x, _ in cross) / total, oy + sum(c * y for c, _, y in cross) / total


def _hole_rings(room):
    """A room's holes in mm; one that does not parse as a simple polygon is the field check's to report, so it is not drawn."""
    return [[(float(x * 1000), float(y * 1000)) for x, y in hole] for hole in geometry.room_holes(room)]


def _floor(rings, at):
    """The (left, right) stretches of floor on the row `at` of an outline and its holes: even-odd, so between crossings 0-1, 2-3, ..."""
    crossings = sorted(x1 + (at - y1) * (x2 - x1) / (y2 - y1) for ring in rings
                       for (x1, y1), (x2, y2) in zip(ring, ring[1:] + ring[:1], strict=True) if (y1 > at) != (y2 > at))
    return list(zip(crossings[0::2], crossings[1::2], strict=True))


def _label_at(rings):
    """Where the name of a room goes, and the floor that it has there: the middle of the widest stretch on the row of the centroid, as
    (y, (left, right), (top, bottom))."""
    y = _centre(rings[0])[1]
    across = max(_floor(rings, y), key=lambda s: s[1] - s[0])
    turned = [[(y, x) for x, y in ring] for ring in rings]
    return y, across, min(_floor(turned, sum(across) / 2), key=lambda s: max(s[0] - y, y - s[1]))


def _wall_line(wall):
    """A wall's path in mm with its arcs drawn as short straight pieces (the same points when it has none)."""
    pts = geometry.points(wall["path"], 2, "polyline")
    sagittas = geometry.wall_sagittas(wall, pts)
    return [(float(x * 1000), float(y * 1000)) for x, y in geometry.flatten(pts, sagittas)]


def _faces(pts, half):
    """The outline of a line `half` wide to either side, as rings: one round an open line with square ends, two along a closed one."""
    pts = [p for p, q in zip(pts, [None, *pts], strict=False) if p != q]
    closed = len(pts) > 3 and pts[0] == pts[-1]
    ways = [((x2 - x1) / math.dist((x1, y1), (x2, y2)), (y2 - y1) / math.dist((x1, y1), (x2, y2)))
            for (x1, y1), (x2, y2) in zip(pts, pts[1:], strict=False)]
    before = [ways[-1] if closed else ways[0], *ways]
    after = [*ways, ways[0] if closed else ways[-1]]
    sides = []
    for side in (half, -half):
        ring = []
        for (x, y), (ux, uy), (vx, vy) in zip(pts, before, after, strict=True):
            k = side / max(1 + ux * vx + uy * vy, 0.25)  # the corner where the two faces meet, held back at a very sharp bend
            ring.append((x - (uy + vy) * k, y + (ux + vx) * k))
        sides.append(ring)
    if closed:
        return [ring[:-1] for ring in sides]
    for ring in sides:
        for end, (ux, uy), way in ((0, ways[0], -half), (-1, ways[-1], half)):
            ring[end] = (ring[end][0] + ux * way, ring[end][1] + uy * way)
    return [sides[0] + sides[1][::-1]]


def _dashed(font):
    return {"fill": "none", "stroke": GONE, "stroke_width": font / 14, "stroke_dasharray": f"{_n(font / 3)} {_n(font / 5)}"}


def _class(name, status):
    return f"{name} {status}" if status in ("new", "demolish") else name


def _across(item, wall):
    """((x, y, ux, uy) from one jamb of an opening to the other: points of the wall's line and its direction there, its thickness)."""
    path, thick = _mm(wall["path"], 2, "polyline"), _length_mm(wall["thickness"])
    offset, width = _length_mm(item["offset"]), _length_mm(item["width"])
    sagittas = geometry.wall_sagittas(wall, geometry.points(wall["path"], 2, "polyline"))
    if sagittas is None:
        (ax, ay), (ux, uy) = _along(path, offset + width / 2)
        ax, ay = ax - ux * width / 2, ay - uy * width / 2
        bx, by = ax + ux * width, ay + uy * width
        frames = [(ax, ay, ux, uy), (bx, by, ux, uy)]
    else:  # on an arc: the lines follow the curve, each jamb stands square to it
        pts = geometry.points(wall["path"], 2, "polyline")
        frames = []
        for k in range(OPENING_STEPS + 1):
            at = (offset + width * k / OPENING_STEPS) / 1000
            # a jamb is square to the wall inside the opening, not to a bend it ends at
            steps = (0, -0.001 * (k > 0), 0.001 * (k < OPENING_STEPS))
            (x, y), (x1, y1), (x2, y2) = (geometry.point_along(pts, sagittas, at + d) for d in steps)
            way = math.hypot(x2 - x1, y2 - y1) or 1.0
            frames.append((x * 1000, y * 1000, (x2 - x1) / way, (y2 - y1) / way))
    return frames, thick


def _beside(frames, side):
    return [(x - uy * side, y + ux * side) for x, y, ux, uy in frames]


def _line(pts, **kw):
    if len(pts) == 2:
        return _tag("line", x1=pts[0][0], y1=pts[0][1], x2=pts[1][0], y2=pts[1][1], **kw)
    return _tag("polyline", points=_points(pts), fill="none", **kw)


def _opening(eid, item, wall, status=None, gap="#fff"):
    frames, thick = _across(item, wall)
    thin, new = max(thick / 10, 8.0), status == "new"

    def line(side, **kw):  # a line across the gap, `side` thicknesses off the centreline
        return _line(_beside(frames, thick * side), **kw)

    out = [f"<g{_attrs(id=eid, class_=_class('opening ' + item['form'], status))}>",
           line(0, stroke=gap, stroke_width=thick + 2)]
    for x, y, ux, uy in (frames[0], frames[-1]):  # jambs
        dx, dy = -uy * thick / 2, ux * thick / 2
        out.append(_tag("line", x1=x - dx, y1=y - dy, x2=x + dx, y2=y + dy, stroke=NEW if new else "#222", stroke_width=thin))
    if item["form"] == "door":
        out.append(line(0, stroke=NEW if new else "#8a4b16", stroke_width=thick / 2))
        out += _swing(item, wall, thin, NEW if new else "#8a4b16")
    elif item["form"] == "window":
        out += [line(side, stroke=NEW if new else "#1668b0", stroke_width=thin) for side in (-0.5, 0, 0.5)]
    else:
        out += [line(side, stroke=NEW if new else "#666", stroke_width=thin, stroke_dasharray=f"{_n(thick)} {_n(thick)}")
                for side in (-0.5, 0.5)]
    return out + ["</g>"]


def _opening_gone(eid, item, wall, font, closes):
    """An opening to be demolished: its outline where the wall `closes`, else only its jambs, since the faces of the wall are dashed
    too; with the middle line of a window or the leaf and swing of a door."""
    frames, thick = _across(item, wall)
    look, (left, right) = _dashed(font), (_beside(frames, side * thick) for side in (-0.5, 0.5))
    out = [f"<g{_attrs(id=eid, class_=_class('opening ' + item['form'], 'demolish'))}>"]
    if closes:
        out.append(_tag("polygon", points=_points(left + right[::-1]), **look))
    else:
        out += [_tag("polyline", points=_points([left[end], right[end]]), **look) for end in (0, -1)]
    if item["form"] == "window":
        out.append(_tag("polyline", points=_points(_beside(frames, 0)), **look))
    return out + _swing(item, wall, font / 14, GONE, stroke_dasharray=look["stroke_dasharray"]) + ["</g>"]


def door_swing(item, wall):
    """(hinge, end of the shut leaf, its end when open at 90 degrees, leaf length, 1 when it opens clockwise as drawn or else -1), in mm;
    None when the spec does not say how the door hangs."""
    hung = doors.hang(item, wall)
    if hung is None:
        return None
    (ux, uy), (vx, vy) = hung[1:3]
    return *((x * 1000, y * 1000) for x, y in (hung[0], *doors.tips(hung))), hung[3] * 1000, 1 if ux * vy > uy * vx else -1


def _swing(item, wall, thin, ink, **more):
    """The open leaf of a door and the quarter circle its end follows; nothing when the spec does not say how it hangs."""
    swing = door_swing(item, wall)
    if swing is None:
        return []
    (hx, hy), shut, (tx, ty), length, turn = swing
    radius = _n(length)
    arc = f"M{_points([shut])} A{radius},{radius} 0 0 {max(turn, 0)} {_points([(tx, ty)])}"
    return [_tag("line", class_="leaf", x1=hx, y1=hy, x2=tx, y2=ty, stroke=ink, stroke_width=thin, **more),
            _tag("path", class_="swing", d=arc, fill="none", stroke=ink, stroke_width=thin / 2, **more)]


def stair_lines(item, up, font):
    """What a stair is drawn with, in mm: its outline, a line at every riser between the ends, an arrow the way one walks (`up` from
    the foot, else down from the top), the arrow's head, and the word by its first steps as (text, degrees, 1 when it runs along the
    arrow or -1 when that would be upside down, font height)."""
    path, width, risers, _ = stairs.layout(item)

    def mm(pts):
        return [(x * 1000, y * 1000) for x, y in pts]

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


def _stair(eid, item, up, font, status=None):
    """The outline, a line at every riser and the arrow with its word. One to be demolished has no arrow, since what replaces it may
    lie in the same place."""
    outline, treads, way, head, (word, turn, flip, size) = stair_lines(item, up, font)
    new, gone = status == "new", status == "demolish"
    thin = _dashed(font) if gone else {"fill": "none", "stroke": NEW if new else "#555", "stroke_width": font / (7 if new else 20)}
    out = [f"<g{_attrs(id=eid, class_=_class('stairs ' + word, status))}>", _tag("polygon", points=_points(outline), **thin)]
    del thin["fill"]
    out += [_tag("line", x1=x1, y1=y1, x2=x2, y2=y2, **thin) for (x1, y1), (x2, y2) in treads]
    if gone:
        return out + ["</g>"]
    ink = NEW if new else "#222"
    out += [_tag("polyline", points=_points(pts), fill="none", stroke=ink, stroke_width=font / 12) for pts in (way, head)]
    return out + [f"<g{_attrs(transform=f'translate({_n(way[0][0])} {_n(way[0][1])}) rotate({_n(turn)})')}>",
                  _tag("text", word, x=flip * size, y=-0.3 * size, text_anchor="start" if flip > 0 else "end", font_size=size,
                       fill=ink), "</g>", "</g>"]


def _lines(form, w, d):
    """A few strokes that tell the forms apart, in the piece's own frame (front toward +y), as (x1, y1, x2, y2)."""
    x, y = w / 2, d / 2
    if form == "bed":
        return [(-x, -y + d * 0.22, x, -y + d * 0.22)]
    if form in ("chair", "seating"):
        return [(-x, -y + d * 0.2, x, -y + d * 0.2)]
    if form in ("cabinet", "wardrobe"):
        return [(-x, -y, x, y), (-x, y, x, -y)]
    if form == "shelving":
        parts = max(int(w // 600) + 1, 2)
        return [(-x + w * i / parts, -y, -x + w * i / parts, y) for i in range(1, parts)]
    if form == "appliance":
        return [(-x * 0.7, y * 0.7, x * 0.7, y * 0.7)]
    return []


def _text_width(text):
    """A generous width of a label in font heights: the renderer picks the font, so it is estimated from the wide common ones."""
    return max(sum(1 if c > "\u2e7f" or c in "MWmw" else 0.75 if c.isupper() else 0.6 for c in text), 1)


def _fit(text, size, w, d, turn=0.0, oval=False):
    """(the largest font height up to `size` at which a label stays on a w by d piece turned by `turn` degrees, whether it then
    reads up the page). It reads across unless a quarter turn makes it clearly larger."""
    wide, far, w, d = _text_width(text), math.hypot if oval else max, max(w, 1), max(d, 1)

    def largest(angle):  # two corners of the label in the piece's frame; the other two mirror them
        cos, sin = math.cos(math.radians(angle)), math.sin(math.radians(angle))
        return min(size, 1 / max(far(abs(wide * cos - k * sin) / w, abs(wide * sin + k * cos) / d) for k in (1, -1)))

    across, up = largest(turn), largest(turn + 90)
    return (up, True) if up > 1.1 * across else (across, False)


def _label(text, x, y, size, up, **kw):
    """A label centred on x, its baseline at y; `up` turns it to read up the page, centred on (x, y)."""
    if up:
        kw["transform"] = f"translate({_n(x)} {_n(y)}) rotate(-90)"
        x, y = 0, size * 0.35
    return _tag("text", text, x=x, y=y, text_anchor="middle", font_size=size, **kw)


def _label_box(text, x, y, size, up):
    """The (left, top, right, bottom) a label covers."""
    long = _text_width(text) * size / 2
    return (x - size / 2, y - long, x + size / 2, y + long) if up else (x - long, y - size, x + long, y + size / 4)


def piece_label(text, item, shape, font):
    """(font height, whether it reads up the page): how the name of a piece fits on it, `shape` its corners in its own frame, in metres."""
    w, d = (1000 * (max(v) - min(v)) for v in zip(*shape, strict=True))
    return _fit(text, font * 0.6, w, d, furnishings.degrees(item), "outline" not in item and item.get("shape") == "round")


def _furnishing(eid, item, found, font, status=None, taken=()):
    """A piece with its name; the name of one to be demolished is left out where it would run over a piece that stays (`taken`)."""
    new, gone = status == "new", status == "demolish"
    ink = STRUCK if gone else {"fill": "#444"}
    elements = {e: (v["kind"], v["data"]) for e, v in found.items()}
    try:
        at = _mm([item["at"]], 1, "point")[0]
    except (KeyError, geometry.GeometryError):
        return []
    label, size = str(item.get("name", item["form"])), font * 0.6
    shape = furnishings.local_shape(item, elements)
    group = f"<g{_attrs(id=eid, class_=_class('furnishing ' + item['form'], status))}>"
    if shape is None:  # a size nobody has measured is not invented: a marker only
        r = font / 3
        mark = [(at[0], at[1] - r), (at[0] + r, at[1]), (at[0], at[1] + r), (at[0] - r, at[1])]
        return [group, _tag("polygon", points=_points(mark), **(_dashed(font) if gone else {"fill": NEW if new else "#777"})),
                _label(label, at[0], at[1] + font / 4, size, False, **ink), "</g>"]
    pts = [(x * 1000, y * 1000) for x, y in shape]
    w, d = max(x for x, _ in pts) - min(x for x, _ in pts), max(y for _, y in pts) - min(y for _, y in pts)
    style = {"fill": NEW_FILL if new else "none" if item["form"] == "rug" else "#e4ded0", "stroke": NEW if new else "#555",
             "stroke_width": font / (7 if new else 14)}
    if gone:
        style = _dashed(font)
    elif item["form"] == "rug":
        style["stroke_dasharray"] = f"{_n(font / 3)} {_n(font / 4)}"
    out = [group, f"<g{_attrs(transform=f'translate({_n(at[0])} {_n(at[1])}) rotate({_n(furnishings.degrees(item))})')}>",
           _tag("polygon", points=_points(pts), **style)]
    oval = "outline" not in item and item.get("shape") == "round"
    if "outline" not in item and not oval and not gone:
        out += [_tag("line", x1=a, y1=b, x2=c, y2=e, stroke="#777", stroke_width=font / 20)
                for a, b, c, e in _lines(item["form"], w, d)]
    out.append("</g>")
    size, up = piece_label(label, item, shape, font)
    x, y = at[0], at[1] if up else at[1] + size / 2.4
    left, top, right, bottom = _label_box(label, x, y, size, up)
    hidden = any(left < c and a < right and top < d and b < bottom for a, b, c, d in taken)
    if size >= LEAST * font and not hidden:  # a smaller one is hard to read, a larger one hides the piece and what is beside it
        out.append(_label(label, x, y, size, up, **ink))
    return out + ["</g>"]


def _level_in_stack(item, elements):
    """(height, how many pieces are under it): the drawing order, also when a height below is unknown."""
    height, hops, seen = 0.0, 0, set()
    while True:
        height = max(height, furnishings.base(item, elements) or 0.0)
        below = item.get("on")
        if not isinstance(below, str) or below in seen or elements.get(below, ("",))[0] != "furnishings":
            return height, hops
        seen.add(below)
        hops, item = hops + 1, elements[below][1]


def _clear_of(x, y, font, boxes, floor, above, below, across):
    """Where a room's name goes: the centre, or the nearest step up or down where pieces cover less of it, best none. The name reaches
    `above` and `below` that point and `across` to either side, and a step keeps it between the top and bottom of the `floor`."""
    def covered(at):
        return round(sum(max(min(at + below, bottom) - max(at - above, top), 0) for left, top, right, bottom in boxes
                         if left - across < x < right + across))

    first, last = floor[0] + above, floor[1] - below
    if first > last:  # it fits nowhere
        return y
    steps = [0, *(step for k in range(2, int((last - first) / font) + 2) for step in (k, -k))]
    return min((min(max(y + step * font, first), last) for step in steps), key=covered)


def _bar_length(extent_mm):
    """The longest 1, 2 or 5 times a power of ten (mm) that is at most a third of the plan."""
    best = 100
    for power in range(2, 9):
        for k in (1, 2, 5):
            if k * 10**power <= extent_mm / 3:
                best = k * 10**power
    return best


def _level(found, level):
    levels = sorted(e for e, v in found.items() if v["kind"] == "levels")
    if level is None:
        if len(levels) != 1:
            raise PlanError("name the level with --level (" + (", ".join(levels) or "the spec has none") + ")")
        return levels[0]
    if level not in levels:
        raise PlanError(f"no level {level!r}; levels: " + ", ".join(levels))
    return level


def _box(corners):
    """The (left, top, right, bottom) in mm of corners in metres."""
    xs, ys = zip(*((x * 1000, y * 1000) for x, y in corners), strict=True)
    return min(xs), min(ys), max(xs), max(ys)


def drawing(house_dir, house_name, kinds, level=None, state=None):
    """What every drawing of one level shows, in mm (the SVG here, the CAD file in dxf.py); raises `PlanError` when there is nothing."""
    found = {e: v for e, v in query.index(house_dir).items() if v["kind"] in kinds and not kinds[v["kind"]].get("sealed")}
    level = _level(found, level)
    here = sorted((e, v["kind"], v["data"]) for e, v in found.items() if v["data"].get("level") == level)
    rooms = [(e, d, _mm(d["outline"], 3, "polygon")) for e, k, d in here if k == "rooms" and "outline" in d]
    walls = {e: d for e, k, d in here if k == "walls" and "path" in d}
    flights = [(e, v["data"]) for e, v in sorted(found.items())
               if v["kind"] == "stairs" and level in (v["data"].get("level"), v["data"].get("to"))]
    if not rooms and not walls and not flights:
        raise PlanError(f"level {level} has nothing to draw: no wall has a `path`, no room an `outline` and no stair meets it")
    openings = sorted((e, v["data"]) for e, v in found.items() if v["kind"] == "openings" and v["data"]["wall"] in walls)
    extent = [p for _, _, pts in rooms for p in pts]
    for d in walls.values():
        half = _length_mm(d["thickness"]) / 2
        extent += [(x + s * half, y + s * half) for x, y in _wall_line(d) for s in (-1, 1)]
    for _, d in openings:
        hung = doors.hang(d, walls[d["wall"]])
        extent += [(x * 1000, y * 1000) for x, y in doors.reach(hung)] if hung else []
    wells = []
    for _, d in flights:
        path, width, risers, _ = stairs.layout(d)
        wells.append(stairs.strip(path, width, risers[0], risers[-1]))
        extent += [(x * 1000, y * 1000) for x, y in wells[-1]]
    left, top = min(x for x, _ in extent), min(y for _, y in extent)
    right, bottom = max(x for x, _ in extent), max(y for _, y in extent)
    in_rooms = {e for e, k, _ in here if k == "rooms"}
    pieces = [(e, v["data"]) for e, v in found.items() if v["kind"] == "furnishings" and v["data"].get("room") in in_rooms]
    plain = {e: (v["kind"], v["data"]) for e, v in found.items()}
    # rugs lie under everything, then from the floor up, so a piece on a desk is drawn over the desk
    pieces.sort(key=lambda p: (p[1].get("form") != "rug", _level_in_stack(p[1], plain), p[0]))
    corners = [furnishings.footprint(d, plain) for _, d in pieces if d.get("form") != "rug"]
    boxes = [_box(c) for c in corners + wells if c]
    title = [house_name, str(found[level]["data"].get("name", level))] + ([f"future state {state}"] if state else [])
    status = {e: query.status(d, found) for e, d in (*((e, d) for e, d, _ in rooms), *flights, *walls.items(), *openings, *pieces)}
    return SimpleNamespace(title=" - ".join(title), level=level, found=found, plain=plain, rooms=rooms, walls=walls,
                           openings=openings, pieces=pieces, flights=flights, status=status, boxes=boxes, extent=(left, top, right, bottom),
                           font=max(max(right - left, bottom - top) / 45, 100.0))


def room_label(name, outline, room, view, below=0.5):
    """(x, y, size, up, (width, depth) of the floor there): where the name of a room goes and how large, on its floor and clear of the
    furniture when it can be. `below` is how far what is written there reaches under that point when it reads across, in font heights."""
    rings = [outline, *_hole_rings(room)]
    y, (left, right), (top, bottom) = _label_at(rings)
    x, font = (left + right) / 2, view.font
    # the outline may run along the middle of the walls, so half a font height is left for them
    size, up = _fit(name, font, right - left - font / 2, bottom - top - font / 2)
    size = max(size, LEAST * font)  # a room always keeps its name
    along = _text_width(name) * size / 2
    above, below, across = (along, along, below * size) if up else (size, below * size, along)
    # a step past a corner could take half the name into the next room, so the room's edges that are upright, or nearly, count as pieces
    edges = [(min(a, c), min(b, d), max(a, c), max(b, d)) for ring in rings
             for (a, b), (c, d) in zip(ring, ring[1:] + ring[:1], strict=True) if abs(a - c) < font / 4]
    return x, _clear_of(x, y, font, view.boxes + edges, (top, bottom), above, below, across), size, up, (right - left, bottom - top)


def _walls(walls, status, font, openings):
    """The new walls, light inside once all their edges are drawn so that they join, with their `openings`; over them the outline of
    those to be demolished, which they may replace; over both, where they meet it, what stays."""
    def line(e, ink, inside=0.0):
        pts, thick = _wall_line(walls[e]), _length_mm(walls[e]["thickness"])
        closed = len(pts) > 3 and pts[0] == pts[-1]  # drawn as closed, so its first corner is joined like the others
        name = {"class_": "inside"} if inside else {"id": e, "class_": _class("wall", status[e])}
        return _tag("polygon" if closed else "polyline", **name, points=_points(pts[:-1] if closed else pts), fill="none", stroke=ink,
                    stroke_width=max(thick - inside, 0), stroke_linecap="square")

    new = [e for e in walls if status[e] == "new"]
    out = [line(e, NEW) for e in new] + [line(e, NEW_FILL, font / 7) for e in new] + openings
    for e, d in walls.items():
        if status[e] == "demolish":
            rings = _faces(_wall_line(d), _length_mm(d["thickness"]) / 2)
            out.append(_tag("path", id=e, class_="wall demolish", d=" ".join(f"M{_points(r)} Z" for r in rings), **_dashed(font)))
    return out + [line(e, "#222") for e in walls if status[e] not in ("new", "demolish")]


def _legend(found, x, y, font):
    """What the colours mean, for the statuses `found` on the level; nothing when all of it is there and stays."""
    out = []
    for status, name, look in (("new", "new", {"fill": NEW_FILL, "stroke": NEW, "stroke_width": font / 7}),
                               ("demolish", "to be demolished", _dashed(font))):
        if status in found:
            out += [_tag("rect", x=x, y=y - 0.8 * font, width=1.6 * font, height=font, **look), _tag("text", name, x=x + 2.2 * font, y=y)]
            x += (3.5 + _text_width(name)) * font
    return [f"<g{_attrs(class_='legend')}>", *out, "</g>"] if out else []


def render(house_dir, house_name, kinds, level=None, state=None):
    view = drawing(house_dir, house_name, kinds, level, state)
    (left, top, right, bottom), font, title = view.extent, view.font, view.title
    bar = _bar_length(max(right - left, bottom - top))
    x0, y0 = left - 2 * font, top - 4 * font
    width, height = max(right - left + 4 * font, 28 * font), bottom - y0 + 7 * font
    status = view.status
    key = _legend(status.values(), left, bottom + 7 * font, font)
    height += 2 * font if key else 0
    out = [f"<svg{_attrs(xmlns='http://www.w3.org/2000/svg', width=width / 10, height=height / 10)}"
           f"{_attrs(viewBox=' '.join(map(_n, (x0, y0, width, height))), font_family='sans-serif', font_size=font)}>",
           _tag("title", title),
           _tag("rect", x=x0, y=y0, width=width, height=height, fill="#fff"),
           _tag("text", title, x=left, y=top - 2 * font, font_size=font * 1.3)]

    def stays(e):
        return status[e] != "demolish"

    for e, d, pts in sorted(view.rooms, key=lambda r: not stays(r[0])):
        look = {"fill": "#f3f1ea", "stroke": "#bbb", "stroke_width": font / 20}
        if not stays(e):
            look |= {"fill": "none", "stroke_dasharray": _dashed(font)["stroke_dasharray"]}
        holes = _hole_rings(d)
        if holes:  # one path, even-odd: each hole is cut out of the room and shows the page
            rings = [pts] + holes
            out.append(_tag("path", id=e, class_=_class("room", status[e]),
                            d=" ".join("M" + _points(r).replace(" ", " L") + " Z" for r in rings), fill_rule="evenodd", **look))
        else:
            out.append(_tag("polygon", id=e, class_=_class("room", status[e]), points=_points(pts), **look))
    for e, d in view.flights:
        out += _stair(e, d, d["level"] == view.level, font, status[e])

    def cut(new):  # in a new wall, itself light green, the gap stays white
        return [tag for e, d in view.openings if stays(e) and (status[d["wall"]] == "new") == new
                for tag in _opening(e, d, view.walls[d["wall"]], status[e], NEW_FILL if status[e] == "new" and not new else "#fff")]

    out += _walls(view.walls, status, font, cut(True))
    gone = [(e, d, view.walls[d["wall"]]) for e, d in view.openings if not stays(e)]
    for _, d, wall in gone:
        if stays(d["wall"]):  # the wall closes there
            frames, thick = _across(d, wall)
            out.append(_line(_beside(frames, 0), class_="closed", stroke="#bbb", stroke_width=thick))
    out += cut(False)
    for e, d, wall in gone:
        out += _opening_gone(e, d, wall, font, stays(d["wall"]))
    for e, d in view.pieces:
        if stays(e):
            out += _furnishing(e, d, view.found, font, status[e])
    corners = [furnishings.footprint(d, view.plain) for e, d in view.pieces if stays(e) and d["form"] != "rug"]
    for e, d in view.pieces:
        if not stays(e):
            out += _furnishing(e, d, view.found, font, status[e], [_box(c) for c in corners if c])
    for e, d, pts in sorted(view.rooms, key=lambda r: stays(r[0])):
        name = str(d.get("name", e))
        x, y, size, up, _ = room_label(name, pts, d, view)
        out.append(_label(name, x, y, size, up, **{"new": {"fill": NEW}, "demolish": STRUCK}.get(status[e], {})))
        if not stays(e):  # the name of the room that takes its place keeps off this one
            view.boxes.append(_label_box(name, x, y, size, up))
    y = bottom + 2 * font
    out.append(f"<g{_attrs(class_='scale-bar', stroke='#222', stroke_width=font / 8)}>")
    out.append(_tag("line", x1=left, y1=y, x2=left + bar, y2=y))
    out += [_tag("line", x1=x, y1=y - font / 2, x2=x, y2=y + font / 2) for x in (left, left + bar)]
    out.append("</g>")
    out.append(_tag("text", f"{_n(bar / 1000)} m" if bar >= 1000 else f"{_n(bar)} mm", x=left + bar + font, y=y + font / 3))
    out.append(_tag("text", NOTE, x=left, y=y + 3 * font))
    return "\n".join(out + key + ["</svg>"]) + "\n"
