"""`python3 -m tools.house plan`: one level as a deterministic SVG floor plan on stdout.

Only plain elements are drawn (sealed kinds never are): room outlines and names, walls as their centreline stroked at their
thickness, openings placed by `offset` along the wall, a door with its swing when the spec says how it hangs, and stairs on both
levels they join. What is new is green, what is to be demolished a dashed red outline over the rest. Coordinates are millimetres of
the level's local frame, x to the right and y down the page. The caller checks the spec first.
"""

import math
import re
from xml.sax.saxutils import escape, quoteattr

from . import drawing, furnishings, geometry, walls

# characters XML 1.0 cannot hold at all, escaped or not
_NOT_XML = re.compile("[^\t\n\r\x20-퟿-�\U00010000-\U0010ffff]")
NEW, NEW_FILL, GONE = "#1e8a3c", "#cfe8d4", "#c0392b"  # what is new, and what is to be demolished
STRUCK = {"fill": GONE, "text_decoration": "line-through"}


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


def _points(pts):
    return " ".join(f"{_n(x)},{_n(y)}" for x, y, *_ in pts)


def _dashed(font):
    return {"fill": "none", "stroke": GONE, "stroke_width": font / 14, "stroke_dasharray": f"{_n(font / 3)} {_n(font / 5)}"}


def _class(name, status):
    return f"{name} {status}" if status in ("new", "demolish") else name


def _steps(line):
    """A line of [x, y, sweep to the next point] as the commands of an SVG path."""
    out = [f"M{_points([line[0]])}"]
    for (x, y, *sweep), after in zip(line, line[1:], strict=False):
        if sweep and sweep[0]:
            radius = _n(math.dist((x, y), after[:2]) / 2 / math.sin(abs(sweep[0]) / 2))
            out.append(f"A{radius},{radius} 0 0 {int(sweep[0] > 0)} {_points([after])}")
        else:
            out.append(f"L{_points([after])}")
    return " ".join(out)


def _curved(line):
    return any(any(sweep) for _, _, *sweep in line)


def _line(line, **kw):
    if _curved(line):
        return _tag("path", d=_steps(line), **{"fill": "none", **kw})
    if len(line) == 2:
        return _tag("line", x1=line[0][0], y1=line[0][1], x2=line[1][0], y2=line[1][1], **kw)
    return _tag("polyline", points=_points(line), **{"fill": "none", **kw})


def _face(pieces, side):
    return drawing.mm(walls.face(pieces, side))


def _outline(pieces, half, **kw):
    ring = drawing.mm(walls.outline(pieces, half))
    return _tag("path", d=_steps([*ring, ring[0]]) + " Z", **kw)


def _opening(eid, item, line, others, status=None, gap="#fff"):
    pieces, half = line
    between, thick, new = walls.clear(item, pieces, others), half * 2000, status == "new"
    thin, (left, middle, right) = max(thick / 10, 8.0), (_face(between, side * half) for side in (-1, 0, 1))
    out = [f"<g{_attrs(id=eid, class_=_class('opening ' + item['form'], status))}>", _line(middle, stroke=gap, stroke_width=thick + 2)]
    out += [_line([left[end][:2], right[end][:2]], stroke=NEW if new else "#222", stroke_width=thin) for end in (0, -1)]  # jambs
    if item["form"] == "door":
        out.append(_line(middle, stroke=NEW if new else "#8a4b16", stroke_width=thick / 2))
        out += _swing(item, line, thin, NEW if new else "#8a4b16")
    elif item["form"] == "window":
        out += [_line(side, stroke=NEW if new else "#1668b0", stroke_width=thin) for side in (left, middle, right)]
    else:
        out += [_line(side, stroke=NEW if new else "#666", stroke_width=thin, stroke_dasharray=f"{_n(thick)} {_n(thick)}")
                for side in (left, right)]
    return out + ["</g>"]


def _opening_gone(eid, item, line, font, closes):
    """An opening to be demolished: its outline where the wall `closes`, else only its jambs, since the faces of the wall are dashed
    too; with the middle line of a window or the leaf and swing of a door."""
    pieces, half = line
    look, between = _dashed(font), walls.gap(item, pieces)
    out = [f"<g{_attrs(id=eid, class_=_class('opening ' + item['form'], 'demolish'))}>"]
    if closes:
        out.append(_outline(between, half, **look))
    else:
        left, right = (_face(between, side) for side in (-half, half))
        out += [_line([left[end][:2], right[end][:2]], **look) for end in (0, -1)]
    if item["form"] == "window":
        out.append(_line(_face(between, 0), **look))
    return out + _swing(item, line, font / 14, GONE, stroke_dasharray=look["stroke_dasharray"]) + ["</g>"]


def _swing(item, line, thin, ink, **more):
    """The open leaf of a door and the quarter circle its end follows; nothing when the spec does not say how it hangs."""
    door = drawing.door(item, line)
    if door is None:
        return []
    (hx, hy), shut, opened, _, turn = door
    return [_tag("line", class_="leaf", x1=hx, y1=hy, x2=opened[0], y2=opened[1], stroke=ink, stroke_width=thin, **more),
            _tag("path", class_="swing", d=_steps([(*shut, turn * math.pi / 2), opened]), fill="none", stroke=ink, stroke_width=thin / 2,
                 **more)]


def _stair(eid, item, up, font, status=None):
    """The outline, a line at every riser and the arrow with its word. One to be demolished has no arrow, since what replaces it may
    lie in the same place."""
    outline, treads, way, head, (word, turn, flip, size) = drawing.stair(item, up, font)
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


def _label(text, x, y, size, up, **kw):
    """A label centred on x, its baseline at y; `up` turns it to read up the page, centred on (x, y)."""
    if up:
        kw["transform"] = f"translate({_n(x)} {_n(y)}) rotate(-90)"
        x, y = 0, size * 0.35
    return _tag("text", text, x=x, y=y, text_anchor="middle", font_size=size, **kw)


def _furnishing(eid, item, view):
    """A piece with its name; that of one to be demolished is left out where it would run over a piece that stays."""
    font, status = view.font, view.status[eid]
    new, gone = status == "new", status == "demolish"
    [(cx, cy)], shape = drawing.mm([geometry.point(item["at"])]), furnishings.local_shape(item, view.elements)
    look = _dashed(font) if gone else {"fill": NEW_FILL if new else "none" if item["form"] == "rug" else "#e4ded0",
                                       "stroke": NEW if new else "#555", "stroke_width": font / (7 if new else 14)}
    out = [f"<g{_attrs(id=eid, class_=_class('furnishing ' + item['form'], status))}>"]
    if shape is None:  # a size nobody has measured is not invented: a marker only
        r = font / 3
        mark = [(cx, cy - r), (cx + r, cy), (cx, cy + r), (cx - r, cy)]
        out.append(_tag("polygon", points=_points(mark), **(look if gone else {"fill": NEW if new else "#777"})))
    else:
        if item["form"] == "rug" and not gone:
            look["stroke_dasharray"] = f"{_n(font / 3)} {_n(font / 4)}"
        corners = drawing.mm(shape)
        out += [f"<g{_attrs(transform=f'translate({_n(cx)} {_n(cy)}) rotate({_n(geometry.rotation(item))})')}>",
                _tag("polygon", points=_points(corners), **look)]
        if "outline" not in item and item.get("shape") != "round" and not gone:
            out += [_tag("line", x1=a, y1=b, x2=c, y2=e, stroke="#777", stroke_width=font / 20)
                    for a, b, c, e in _lines(item["form"], *(max(v) - min(v) for v in zip(*corners, strict=True)))]
        out.append("</g>")
    text, size, up = drawing.piece_label(item, view.elements, view.font)
    if size >= drawing.LEAST * font and not (gone and drawing.hidden(item, view)):  # a smaller one is hard to read
        out.append(_label(text, cx, cy if up else cy + size / 2.4, size, up, **(STRUCK if gone else {"fill": "#444"})))
    return out + ["</g>"]


def _room_name(eid, view):
    """The name of a room and, where there is room for both clear of what stands there, its floor area below. A name that reads up the page
    has it on its right."""
    text, area, status = drawing.name(eid, view), drawing.area(view.elements[eid][1])[:-1] + "\u00b2", view.status[eid]
    x, y, size, up, spans, clear = drawing.room_label(eid, view, below=1.3)
    small, look = 0.7 * size, {"fill": NEW} if status == "new" else {}
    fits = small >= drawing.LEAST * view.font and drawing.text_width(area) * small < spans[up] - view.font / 2
    if status != "demolish" and clear and fits:
        return [_label(text, x, y, size, up, **look), _label(area, x + size * up, y + size * (not up), small, up, **look)]
    x, y, size, up, *_ = drawing.room_label(eid, view)
    return [_label(text, x, y, size, up, **(STRUCK if status == "demolish" else look))]


def _bar_length(extent_mm):
    """The longest 1, 2 or 5 times a power of ten (mm) that is at most a third of the plan."""
    best = 100
    for power in range(2, 9):
        for k in (1, 2, 5):
            if k * 10**power <= extent_mm / 3:
                best = k * 10**power
    return best


def _walls(view, openings):
    """The new walls, light inside once all their edges are drawn so that they join, with their `openings`; over them the outline of
    those to be demolished, which they may replace; over both, where they meet it, what stays."""
    def centre(e, ink, inside=0.0):
        pieces, half = view.lines[e]
        name = {"class_": "inside"} if inside else {"id": e, "class_": _class("wall", view.status[e])}
        line = _face(pieces[1:-1], 0)
        shape = {"d": _steps(line)} if _curved(line) else {"points": _points(line)}
        return _tag("path" if _curved(line) else "polyline", **name, **shape, fill="none", stroke=ink,
                    stroke_width=max(half * 2000 - inside, 0), stroke_linecap="square")

    new = [e for e in view.lines if view.status[e] == "new"]
    out = [centre(e, NEW) for e in new] + [centre(e, NEW_FILL, view.font / 7) for e in new] + openings
    out += [_outline(*line, id=e, class_="wall demolish", **_dashed(view.font)) for e, line in view.lines.items() if not view.stays(e)]
    return out + [centre(e, "#222") for e in view.lines if view.status[e] not in ("new", "demolish")]


def _legend(found, x, y, font):
    """What the colours mean, for the statuses `found` on the level; nothing when all of it is there and stays."""
    out = []
    for status, name, look in (("new", "new or changed", {"fill": NEW_FILL, "stroke": NEW, "stroke_width": font / 7}),
                               ("demolish", "to be demolished", _dashed(font))):
        if status in found:
            out += [_tag("rect", x=x, y=y - 0.8 * font, width=1.6 * font, height=font, **look), _tag("text", name, x=x + 2.2 * font, y=y)]
            x += (3.5 + drawing.text_width(name)) * font
    return [f"<g{_attrs(class_='legend')}>", *out, "</g>"] if out else []


def render(house_dir, house_name, kinds, level=None, state=None):
    view = drawing.view(house_dir, house_name, kinds, level, state)
    (left, top, right, bottom), font, status, stays = view.extent, view.font, view.status, view.stays
    bar = _bar_length(max(right - left, bottom - top))
    x0, y0 = left - 2 * font, top - 4 * font
    key = _legend(status.values(), left, bottom + 7 * font, font)
    width = max(right - left + 4 * font, 28 * font, (1.3 * drawing.text_width(view.title) + 3) * font)  # the note and the title fit too
    height = bottom - y0 + (9 if key else 7) * font
    out = [f"<svg{_attrs(xmlns='http://www.w3.org/2000/svg', width=width / 10, height=height / 10)}"
           f"{_attrs(viewBox=' '.join(map(_n, (x0, y0, width, height))), font_family='sans-serif', font_size=font)}>",
           _tag("title", view.title),
           _tag("rect", x=x0, y=y0, width=width, height=height, fill="#fff"),
           _tag("text", view.title, x=left, y=top - 2 * font, font_size=font * 1.3)]
    for e in sorted(view.rooms, key=lambda e: not stays(e)):
        look = {"fill": "#f3f1ea", "stroke": "#bbb", "stroke_width": font / 20}
        if not stays(e):
            look |= {"fill": "none", "stroke_dasharray": _dashed(font)["stroke_dasharray"]}
        outline, *holes = view.rooms[e]
        if holes:  # one path, even-odd: each hole is cut out of the room and shows the page
            out.append(_tag("path", id=e, class_=_class("room", status[e]), d=" ".join(f"{_steps(ring)} Z" for ring in (outline, *holes)),
                            fill_rule="evenodd", **look))
        else:
            out.append(_tag("polygon", id=e, class_=_class("room", status[e]), points=_points(outline), **look))
    for e, d in view.flights:
        out += _stair(e, d, d["level"] == view.level, font, status[e])

    solid = {}
    for e in filter(stays, view.lines):
        pieces, half = view.lines[e]
        gaps = [walls.span(d, pieces) for o, d in view.openings if d["wall"] == e and stays(o)]
        solid[e] = [(part, half) for part in walls.solids(pieces, gaps)]

    def cut(new):  # in a new wall, itself light green, the gap stays white
        return [tag for e, d in view.openings if stays(e) and (status[d["wall"]] == "new") == new
                for tag in _opening(e, d, view.lines[d["wall"]], [part for w in solid if w != d["wall"] for part in solid[w]], status[e],
                                    NEW_FILL if status[e] == "new" and not new else "#fff")]

    gone = [(e, d, view.around[e]) for e, d in view.openings if not stays(e)]
    out += _walls(view, cut(True))
    out += [_line(_face(walls.gap(d, pieces), 0), class_="closed", stroke="#bbb", stroke_width=half * 2000)
            for _, d, (pieces, half) in gone if stays(d["wall"]) and (pieces, half) == view.lines[d["wall"]]]  # the wall closes there
    out += cut(False)
    for e, d, line in gone:
        out += _opening_gone(e, d, line, font, stays(d["wall"]))
    for e, d in sorted(view.pieces, key=lambda piece: not stays(piece[0])):
        out += _furnishing(e, d, view)
    for e in sorted(view.rooms, key=stays):
        out += _room_name(e, view)
        if not stays(e):  # the name of the room that takes its place keeps off this one
            view.boxes.append(drawing.label_box(drawing.name(e, view), *drawing.room_label(e, view)[:4]))
    y = bottom + 2 * font
    out.append(f"<g{_attrs(class_='scale-bar', stroke='#222', stroke_width=font / 8)}>")
    out.append(_tag("line", x1=left, y1=y, x2=left + bar, y2=y))
    out += [_tag("line", x1=x, y1=y - font / 2, x2=x, y2=y + font / 2) for x in (left, left + bar)]
    out.append("</g>")
    out.append(_tag("text", f"{_n(bar / 1000)} m" if bar >= 1000 else f"{_n(bar)} mm", x=left + bar + font, y=y + font / 3))
    out.append(_tag("text", drawing.NOTE, x=left, y=y + 3 * font))
    return "\n".join(out + key + ["</svg>"]) + "\n"
