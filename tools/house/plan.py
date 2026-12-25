"""`python3 -m tools.house plan`: one level as a deterministic SVG floor plan on stdout.

Only plain elements are drawn (sealed kinds never are): room outlines and names, walls as their centreline stroked at their
thickness, openings placed by `offset` along the wall, a door with its swing when the spec says how it hangs, and stairs on both
levels they join. Coordinates are millimetres of the level's local frame, x to the right and y down the page. The caller checks
the spec first.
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


def _label_at(pts, holes):
    """Where the name of a room goes: its centroid, or when that falls in a hole, the middle of the widest floor on that row."""
    x, y = _centre(pts)
    if not holes:
        return x, y
    crossings = sorted(
        x1 + (y - y1) * (x2 - x1) / (y2 - y1)
        for ring in (pts, *holes) for (x1, y1), (x2, y2) in zip(ring, ring[1:] + ring[:1], strict=True) if (y1 > y) != (y2 > y))
    floor = list(zip(crossings[0::2], crossings[1::2], strict=False))  # even-odd: the stretches between crossings 0-1, 2-3, ...
    if any(a <= x <= b for a, b in floor) or not floor:
        return x, y
    a, b = max(floor, key=lambda s: s[1] - s[0])
    return (a + b) / 2, y


def _wall_line(wall):
    """A wall's path in mm with its arcs drawn as short straight pieces (the same points when it has none)."""
    pts = geometry.points(wall["path"], 2, "polyline")
    sagittas = geometry.wall_sagittas(wall, pts)
    return [(float(x * 1000), float(y * 1000)) for x, y in geometry.flatten(pts, sagittas)]


def _opening(eid, item, wall):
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
            (x, y), (x1, y1), (x2, y2) = (geometry.point_along(pts, sagittas, at + d) for d in (0, -0.001, 0.001))
            way = math.hypot(x2 - x1, y2 - y1) or 1.0
            frames.append((x * 1000, y * 1000, (x2 - x1) / way, (y2 - y1) / way))
    thin = max(thick / 10, 8.0)

    def line(side, **kw):  # a line across the gap, `side` thicknesses off the centreline
        pts = [(x - uy * thick * side, y + ux * thick * side) for x, y, ux, uy in frames]
        if len(pts) == 2:
            return _tag("line", x1=pts[0][0], y1=pts[0][1], x2=pts[1][0], y2=pts[1][1], **kw)
        return _tag("polyline", points=_points(pts), fill="none", **kw)

    out = [f"<g{_attrs(id=eid, class_='opening ' + item['form'])}>", line(0, stroke="#fff", stroke_width=thick + 2)]
    for x, y, ux, uy in (frames[0], frames[-1]):  # jambs
        dx, dy = -uy * thick / 2, ux * thick / 2
        out.append(_tag("line", x1=x - dx, y1=y - dy, x2=x + dx, y2=y + dy, stroke="#222", stroke_width=thin))
    if item["form"] == "door":
        out.append(line(0, stroke="#8a4b16", stroke_width=thick / 2))
        out += _swing(item, wall, thin)
    elif item["form"] == "window":
        out += [line(side, stroke="#1668b0", stroke_width=thin) for side in (-0.5, 0, 0.5)]
    else:
        out += [line(side, stroke="#666", stroke_width=thin, stroke_dasharray=f"{_n(thick)} {_n(thick)}") for side in (-0.5, 0.5)]
    return out + ["</g>"]


def door_swing(item, wall):
    """(hinge, end of the shut leaf, its end when open at 90 degrees, leaf length, 1 when it opens clockwise as drawn or else -1), in mm;
    None when the spec does not say how the door hangs."""
    hung = doors.hang(item, wall)
    if hung is None:
        return None
    (ux, uy), (vx, vy) = hung[1:3]
    return *((x * 1000, y * 1000) for x, y in (hung[0], *doors.tips(hung))), hung[3] * 1000, 1 if ux * vy > uy * vx else -1


def _swing(item, wall, thin):
    """The open leaf of a door and the quarter circle its end follows."""
    swing = door_swing(item, wall)
    if swing is None:
        return []
    (hx, hy), shut, (tx, ty), length, turn = swing
    radius = _n(length)
    arc = f"M{_points([shut])} A{radius},{radius} 0 0 {max(turn, 0)} {_points([(tx, ty)])}"
    return [_tag("line", class_="leaf", x1=hx, y1=hy, x2=tx, y2=ty, stroke="#8a4b16", stroke_width=thin),
            _tag("path", class_="swing", d=arc, fill="none", stroke="#8a4b16", stroke_width=thin / 2)]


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


def _stair(eid, item, up, font):
    outline, treads, way, head, (word, turn, flip, size) = stair_lines(item, up, font)
    thin = {"stroke": "#555", "stroke_width": font / 20}
    out = [f"<g{_attrs(id=eid, class_='stairs ' + word)}>", _tag("polygon", points=_points(outline), fill="none", **thin)]
    out += [_tag("line", x1=x1, y1=y1, x2=x2, y2=y2, **thin) for (x1, y1), (x2, y2) in treads]
    out += [_tag("polyline", points=_points(pts), fill="none", stroke="#222", stroke_width=font / 12) for pts in (way, head)]
    return out + [f"<g{_attrs(transform=f'translate({_n(way[0][0])} {_n(way[0][1])}) rotate({_n(turn)})')}>",
                  _tag("text", word, x=flip * size, y=-0.3 * size, text_anchor="start" if flip > 0 else "end", font_size=size,
                       fill="#222"), "</g>", "</g>"]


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


def _furnishing(eid, item, found, font):
    elements = {e: (v["kind"], v["data"]) for e, v in found.items()}
    try:
        at = _mm([item["at"]], 1, "point")[0]
    except (KeyError, geometry.GeometryError):
        return []
    label, size = str(item.get("name", item["form"])), font * 0.6
    shape = furnishings.local_shape(item, elements)
    group = f"<g{_attrs(id=eid, class_='furnishing ' + item['form'])}>"
    if shape is None:  # a size nobody has measured is not invented: a marker only
        r = font / 3
        mark = [(at[0], at[1] - r), (at[0] + r, at[1]), (at[0], at[1] + r), (at[0] - r, at[1])]
        return [group, _tag("polygon", points=_points(mark), fill="#777"),
                _label(label, at[0], at[1] + font / 4, size, False, fill="#444"), "</g>"]
    pts = [(x * 1000, y * 1000) for x, y in shape]
    w, d = max(x for x, _ in pts) - min(x for x, _ in pts), max(y for _, y in pts) - min(y for _, y in pts)
    style = {"fill": "none" if item["form"] == "rug" else "#e4ded0", "stroke": "#555", "stroke_width": font / 14}
    if item["form"] == "rug":
        style["stroke_dasharray"] = f"{_n(font / 3)} {_n(font / 4)}"
    out = [group, f"<g{_attrs(transform=f'translate({_n(at[0])} {_n(at[1])}) rotate({_n(furnishings.degrees(item))})')}>",
           _tag("polygon", points=_points(pts), **style)]
    oval = "outline" not in item and item.get("shape") == "round"
    if "outline" not in item and not oval:
        out += [_tag("line", x1=a, y1=b, x2=c, y2=e, stroke="#777", stroke_width=font / 20)
                for a, b, c, e in _lines(item["form"], w, d)]
    out.append("</g>")
    size, up = _fit(label, size, w, d, furnishings.degrees(item), oval)
    if size >= LEAST * font:  # a smaller one is hard to read, a larger one hides the piece and what is beside it
        out.append(_label(label, at[0], at[1] if up else at[1] + size / 2.4, size, up, fill="#444"))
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


def _clear_of(x, y, font, boxes, room, above, below):
    """Where a room's name goes: the centre, or the nearest step up or down where pieces cover less of it, best none. The name reaches
    `above` and `below` that point, and a step keeps it between the top and bottom of the `room`."""
    def covered(at):
        return round(sum(max(min(at + below, bottom) - max(at - above, top), 0) for left, top, right, bottom in boxes
                         if left - font < x < right + font))

    return min([y] + [min(max(y + step * font, room[0] + above), room[1] - below) for step in (2, -2, 3, -3, 4, -4)], key=covered)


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
        wells.append([(x * 1000, y * 1000) for x, y in stairs.strip(path, width, risers[0], risers[-1])])
        extent += wells[-1]
    left, top = min(x for x, _ in extent), min(y for _, y in extent)
    right, bottom = max(x for x, _ in extent), max(y for _, y in extent)
    in_rooms = {e for e, k, _ in here if k == "rooms"}
    pieces = [(e, v["data"]) for e, v in found.items() if v["kind"] == "furnishings" and v["data"].get("room") in in_rooms]
    plain = {e: (v["kind"], v["data"]) for e, v in found.items()}
    # rugs lie under everything, then from the floor up, so a piece on a desk is drawn over the desk
    pieces.sort(key=lambda p: (p[1].get("form") != "rug", _level_in_stack(p[1], plain), p[0]))
    corners = [furnishings.footprint(d, plain) for _, d in pieces if d.get("form") != "rug"]
    boxes = [(min(x for x, _ in c), min(y for _, y in c), max(x for x, _ in c), max(y for _, y in c))
             for c in [[(x * 1000, y * 1000) for x, y in c] for c in corners if c] + wells]
    title = [house_name, str(found[level]["data"].get("name", level))] + ([f"future state {state}"] if state else [])
    return SimpleNamespace(title=" - ".join(title), level=level, found=found, plain=plain, rooms=rooms, walls=walls,
                           openings=openings, pieces=pieces, flights=flights, boxes=boxes, extent=(left, top, right, bottom),
                           font=max(max(right - left, bottom - top) / 45, 100.0))


def room_label(name, outline, room, view, below=0.5):
    """(x, y, size, up): where the name of a room goes and how large, on its floor and clear of the furniture when it can be.
    `below` is how far what is written there reaches under that point when it reads across, in font heights."""
    x, y = _label_at(outline, _hole_rings(room))
    font, (xs, ys) = view.font, zip(*outline, strict=True)
    # the outline may run along the middle of the walls, so half a font height is left for them
    size, up = _fit(name, font, max(xs) - min(xs) - font / 2, max(ys) - min(ys) - font / 2)
    size = max(size, LEAST * font)  # a room always keeps its name
    above, below = (_text_width(name) * size / 2,) * 2 if up else (size, below * size)
    return x, _clear_of(x, y, font, view.boxes, (min(ys), max(ys)), above, below), size, up


def render(house_dir, house_name, kinds, level=None, state=None):
    view = drawing(house_dir, house_name, kinds, level, state)
    (left, top, right, bottom), font, title = view.extent, view.font, view.title
    bar = _bar_length(max(right - left, bottom - top))
    x0, y0 = left - 2 * font, top - 4 * font
    width, height = max(right - left + 4 * font, 28 * font), bottom - y0 + 7 * font
    out = [f"<svg{_attrs(xmlns='http://www.w3.org/2000/svg', width=width / 10, height=height / 10)}"
           f"{_attrs(viewBox=' '.join(map(_n, (x0, y0, width, height))), font_family='sans-serif', font_size=font)}>",
           _tag("title", title),
           _tag("rect", x=x0, y=y0, width=width, height=height, fill="#fff"),
           _tag("text", title, x=left, y=top - 2 * font, font_size=font * 1.3)]
    for e, d, pts in view.rooms:
        look = {"fill": "#f3f1ea", "stroke": "#bbb", "stroke_width": font / 20}
        holes = _hole_rings(d)
        if holes:  # one path, even-odd: each hole is cut out of the room and shows the page
            rings = [pts] + holes
            out.append(_tag("path", id=e, class_="room", d=" ".join("M" + _points(r).replace(" ", " L") + " Z" for r in rings),
                            fill_rule="evenodd", **look))
        else:
            out.append(_tag("polygon", id=e, class_="room", points=_points(pts), **look))
    for e, d in view.flights:
        out += _stair(e, d, d["level"] == view.level, font)
    for e, d in view.walls.items():
        pts = _wall_line(d)
        closed = len(pts) > 3 and pts[0] == pts[-1]  # drawn as closed, so its first corner is joined like the others
        out.append(_tag("polygon" if closed else "polyline", id=e, class_="wall", points=_points(pts[:-1] if closed else pts),
                        fill="none", stroke="#222", stroke_width=_length_mm(d["thickness"]), stroke_linecap="square"))
    for e, d in view.openings:
        out += _opening(e, d, view.walls[d["wall"]])
    for e, d in view.pieces:
        out += _furnishing(e, d, view.found, font)
    for e, d, pts in view.rooms:
        name = str(d.get("name", e))
        out.append(_label(name, *room_label(name, pts, d, view)))
    y = bottom + 2 * font
    out.append(f"<g{_attrs(class_='scale-bar', stroke='#222', stroke_width=font / 8)}>")
    out.append(_tag("line", x1=left, y1=y, x2=left + bar, y2=y))
    out += [_tag("line", x1=x, y1=y - font / 2, x2=x, y2=y + font / 2) for x in (left, left + bar)]
    out.append("</g>")
    out.append(_tag("text", f"{_n(bar / 1000)} m" if bar >= 1000 else f"{_n(bar)} mm", x=left + bar + font, y=y + font / 3))
    out.append(_tag("text", NOTE, x=left, y=y + 3 * font))
    return "\n".join(out + ["</svg>"]) + "\n"
