"""`python3 -m tools.house plan`: one level as a deterministic SVG floor plan on stdout.

Only plain elements are drawn (sealed kinds never are): room outlines and names, walls as their centreline stroked at their
thickness, and openings placed by `offset` along the wall. Coordinates are millimetres of the level's local frame, x to the
right and y down the page. The spec holds no door swing, so none is drawn. The caller checks the spec first.
"""

import math
import re
from xml.sax.saxutils import escape, quoteattr

from . import geometry, query, units

# characters XML 1.0 cannot hold at all, escaped or not
_NOT_XML = re.compile("[^\t\n\r\x20-퟿-�\U00010000-\U0010ffff]")
NOTE = "Schematic only: not for construction."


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


def _opening(eid, item, wall):
    path, thick = _mm(wall["path"], 2, "polyline"), _length_mm(wall["thickness"])
    offset, width = _length_mm(item["offset"]), _length_mm(item["width"])
    (ax, ay), (ux, uy) = _along(path, offset + width / 2)
    ax, ay = ax - ux * width / 2, ay - uy * width / 2
    bx, by = ax + ux * width, ay + uy * width
    thin = max(thick / 10, 8.0)

    def line(side, **kw):  # a line across the gap, `side` thicknesses off the centreline
        dx, dy = -uy * thick * side, ux * thick * side
        return _tag("line", x1=ax + dx, y1=ay + dy, x2=bx + dx, y2=by + dy, **kw)

    out = [f"<g{_attrs(id=eid, class_='opening ' + item['form'])}>", line(0, stroke="#fff", stroke_width=thick + 2)]
    for x, y in ((ax, ay), (bx, by)):  # jambs
        dx, dy = -uy * thick / 2, ux * thick / 2
        out.append(_tag("line", x1=x - dx, y1=y - dy, x2=x + dx, y2=y + dy, stroke="#222", stroke_width=thin))
    if item["form"] == "door":
        out.append(line(0, stroke="#8a4b16", stroke_width=thick / 2))
    elif item["form"] == "window":
        out += [line(side, stroke="#1668b0", stroke_width=thin) for side in (-0.5, 0, 0.5)]
    else:
        out += [line(side, stroke="#666", stroke_width=thin, stroke_dasharray=f"{_n(thick)} {_n(thick)}") for side in (-0.5, 0.5)]
    return out + ["</g>"]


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


def render(house_dir, house_name, kinds, level=None, state=None):
    found = {e: v for e, v in query.index(house_dir).items() if v["kind"] in kinds and not kinds[v["kind"]].get("sealed")}
    level = _level(found, level)
    here = sorted((e, v["kind"], v["data"]) for e, v in found.items() if v["data"].get("level") == level)
    rooms = [(e, d, _mm(d["outline"], 3, "polygon")) for e, k, d in here if k == "rooms" and "outline" in d]
    walls = {e: d for e, k, d in here if k == "walls" and "path" in d}
    if not rooms and not walls:
        raise PlanError(f"level {level} has nothing to draw: no wall has a `path` and no room an `outline`")
    openings = sorted((e, v["data"]) for e, v in found.items() if v["kind"] == "openings" and v["data"]["wall"] in walls)

    extent = [p for _, _, pts in rooms for p in pts]
    for d in walls.values():
        half = _length_mm(d["thickness"]) / 2
        extent += [(x + s * half, y + s * half) for x, y in _mm(d["path"], 2, "polyline") for s in (-1, 1)]
    left, top = min(x for x, _ in extent), min(y for _, y in extent)
    right, bottom = max(x for x, _ in extent), max(y for _, y in extent)
    span = max(right - left, bottom - top)
    font = max(span / 45, 100.0)
    bar = _bar_length(span)
    x0, y0 = left - 2 * font, top - 4 * font
    width, height = max(right - left + 4 * font, 28 * font), bottom - y0 + 7 * font

    title = [house_name, str(found[level]["data"].get("name", level))] + ([f"future state {state}"] if state else [])
    title = " - ".join(title)
    out = [f"<svg{_attrs(xmlns='http://www.w3.org/2000/svg', width=width / 10, height=height / 10)}"
           f"{_attrs(viewBox=' '.join(map(_n, (x0, y0, width, height))), font_family='sans-serif', font_size=font)}>",
           _tag("title", title),
           _tag("rect", x=x0, y=y0, width=width, height=height, fill="#fff"),
           _tag("text", title, x=left, y=top - 2 * font, font_size=font * 1.3)]
    out += [_tag("polygon", id=e, class_="room", points=_points(pts), fill="#f3f1ea", stroke="#bbb", stroke_width=font / 20)
            for e, _, pts in rooms]
    out += [_tag("polyline", id=e, class_="wall", points=_points(_mm(d["path"], 2, "polyline")), fill="none", stroke="#222",
                 stroke_width=_length_mm(d["thickness"]), stroke_linecap="square") for e, d in walls.items()]
    for e, d in openings:
        out += _opening(e, d, walls[d["wall"]])
    for e, d, pts in rooms:
        x, y = _centre(pts)
        out.append(_tag("text", str(d.get("name", e)), x=x, y=y, text_anchor="middle"))
    y = bottom + 2 * font
    out.append(f"<g{_attrs(class_='scale-bar', stroke='#222', stroke_width=font / 8)}>")
    out.append(_tag("line", x1=left, y1=y, x2=left + bar, y2=y))
    out += [_tag("line", x1=x, y1=y - font / 2, x2=x, y2=y + font / 2) for x in (left, left + bar)]
    out.append("</g>")
    out.append(_tag("text", f"{_n(bar / 1000)} m" if bar >= 1000 else f"{_n(bar)} mm", x=left + bar + font, y=y + font / 3))
    out.append(_tag("text", NOTE, x=left, y=y + 3 * font))
    return "\n".join(out + ["</svg>"]) + "\n"
