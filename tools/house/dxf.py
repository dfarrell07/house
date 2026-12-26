"""`python3 -m tools.house dxf`: one level as a deterministic CAD drawing (ASCII DXF, release 12) on stdout.

Release 12 is the version most programs read and the only one that needs no handles, subclass markers or
OBJECTS section. Its header has no field for the unit, so a text under the drawing states it: 1 unit is 1 mm, full size. DXF has
y up and the plan y down the page, so every y is negated and the drawing looks like the plan, not its mirror image.

A wall is its drawn faces, a closed outline per solid stretch, not a centreline with a width: CAD snaps to and measures lines,
and many programs drop a polyline's width. An arc stays an arc (a polyline bulge factor), an opening is a real gap. What is drawn
is what the SVG plan draws, square wall ends and mitred bends included. What is new, and what is to be demolished, is each on one
layer of its own, so that one switch gives the house as it is or as it will be. The caller checks the spec first.
"""

import math
import re
from typing import NamedTuple

from . import furnishings, geometry, plan

# name, AutoCAD colour index (negative: the layer is off), line type
LAYERS = (("ROOMS", 8, "CONTINUOUS"), ("WALLS", 7, "CONTINUOUS"), ("DOORS", 30, "CONTINUOUS"), ("WINDOWS", 5, "CONTINUOUS"),
          ("PASSAGES", 9, "DASHED"), ("STAIRS", 4, "CONTINUOUS"), ("FURNITURE", 3, "CONTINUOUS"), ("TEXT", 7, "CONTINUOUS"),
          ("IDS", -6, "CONTINUOUS"))
# the layers of what has one of these statuses, written only when something has
STATUS_LAYERS = {"new": ("NEW", 94, "CONTINUOUS"), "demolish": ("DEMOLISH", 1, "DASHED")}
# the layer of each form and its lines across the gap, in half thicknesses off the centreline
OPENING_LAYERS = {"door": ("DOORS", (0,)), "window": ("WINDOWS", (-1, 0, 1)), "passage": ("PASSAGES", (-1, 1))}
DASH = 100  # mm
CAPITALS = 0.72  # the height of a capital, which is the size of a text here, over the font height, which it is in the plan
MAX_TEXT = 255  # characters of one text in release 12, escapes included
NOTE = f"1 unit = 1 mm. {plan.NOTE} Element ids: layer IDS (off and frozen)."
_SAME = 1e-7  # metres: points closer than this are one point


def _n(x, places=4):
    """A number as DXF text, never `-0.0` and never with an exponent."""
    text = f"{x:.{places}f}".rstrip("0")
    text += "0" if text.endswith(".") else ""
    return "0.0" if text == "-0.0" else text


def text_value(text):
    """Any text as one line of printable ASCII that a CAD program shows as it was written.

    White space (line ends too) becomes a space and other control characters go, so a name cannot start a group of its own. The
    backslash, the caret and a run of percent signs start codes in DXF text, so they are written as codes themselves."""
    out, size = [], 0
    for part in re.findall(r"%%+|.", re.sub(r"[\x00-\x1f\x7f-\x9f]", "", " ".join(str(text).split()))):
        if part == "^":
            part = "^ "
        elif len(part) > 1:
            part = "%%%" * len(part)
        elif part == "\\" or part > "~":  # the escape has four digits, so nothing beyond them can be written
            part = "?" if part > "\uffff" or "\ud800" <= part <= "\udfff" else f"\\U+{ord(part):04X}"
        size += len(part)
        if size > MAX_TEXT:
            break
        out.append(part)
    return "".join(out)


def _groups(*pairs):
    return "".join(f"{code:>3}\n{value}\n" for code, value in pairs)


def _polyline(layer, pts, closed=True):
    """A polyline through plan points in mm, `(x, y)` or `(x, y, sweep)`: the angle of the arc to the next point, as on the plan."""
    out = [_groups((0, "POLYLINE"), (8, layer), (66, 1), (10, "0.0"), (20, "0.0"), (30, "0.0"), (70, int(closed)))]
    for x, y, *sweep in pts:
        bulge = [(42, _n(-math.tan(sweep[0] / 4), 10))] if sweep and sweep[0] else []  # positive is counterclockwise with y up
        out.append(_groups((0, "VERTEX"), (8, layer), (10, _n(x)), (20, _n(-y)), (30, "0.0"), *bulge))
    return "".join(out) + _groups((0, "SEQEND"), (8, layer))


def _text(layer, text, x, y, height, angle=0.0, centred=True):
    """One line of text at a plan point in mm: centred on it, or starting there. Nothing when no character is left."""
    value, at = text_value(text), (_n(x), _n(-y))
    if not value:
        return ""
    fields = [(0, "TEXT"), (8, layer), (10, at[0]), (20, at[1]), (30, "0.0"), (40, _n(height)), (1, value), (50, _n(angle))]
    if centred:
        fields += [(72, 1), (11, at[0]), (21, at[1]), (31, "0.0"), (73, 2)]
    return _groups(*fields)


def _marked(drawn, status):
    """What is drawn of an element, moved to the layer of its status when that has one: all but its id, and dashed lines stay dashed."""
    if status not in STATUS_LAYERS:
        return drawn
    dashed = (re.sub(r"(?m)^(POLYLINE\n  8\nPASSAGES)$", r"\1\n  6\nDASHED", text) for text in drawn)
    return [re.sub(r"(?m)^  8\n(?!IDS$).*$", f"  8\n{STATUS_LAYERS[status][0]}", text) for text in dashed]


class _Piece(NamedTuple):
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
        return self.arc[4] if self.arc and self.arc[2] > _SAME else 0.0

    def faceless(self):
        """True for the inner side of an arc tighter than half the wall."""
        return self.arc is not None and self.arc[2] <= _SAME

    def line(self):
        """Its points as [x, y, sweep to the next point]; the inner side of an arc with no face there goes by its centre."""
        middle = [(*self.arc[:2], 0.0)] if self.faceless() else []
        return [(*self.a, self.sweep()), *middle, (*self.b, 0.0)]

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
    return _Piece(*ends, *((-math.sin(t) * turn, math.cos(t) * turn) for t in (first, last)), (cx, cy, radius, first, sweep))


def _pieces(wall):
    """A wall's path as pieces, a straight one of half the thickness (the plan's square cap) before and after it."""
    pts, half = geometry.points(wall["path"], 2, "polyline"), plan._length_mm(wall["thickness"]) / 2000
    out = []
    for a, b, s in zip(pts, pts[1:], geometry.wall_sagittas(wall, pts) or [0] * (len(pts) - 1), strict=False):
        ends = tuple(tuple(map(float, p)) for p in (a, b))
        if ends[0] == ends[1]:  # apart only in exact numbers
            continue
        segment = (*ends, geometry._circle(a, b, s) if s else None)
        out.append(_Piece(*ends, geometry._heading(segment, False), geometry._heading(segment, True), segment[2]))
    (ax, ay), (ux, uy), (bx, by), (vx, vy) = out[0].a, out[0].u, out[-1].b, out[-1].v
    return [_Piece((ax - ux * half, ay - uy * half), out[0].a, out[0].u, out[0].u), *out,
            _Piece(out[-1].b, (bx + vx * half, by + vy * half), out[-1].v, out[-1].v)], half


def _between(pieces, start, end):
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
        return tip if max(ahead, left) > -_SAME and min(ahead, left) > -half - _SAME else None
    if one.faceless() or two.faceless():
        return None
    if one.arc and two.arc:
        found = geometry._arc_arc_points(one.arc, two.arc)
    else:
        straight, curved = (two, one) if one.arc else (one, two)
        found = geometry._line_arc_points(straight.a, straight.b, curved.arc)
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
    if math.dist(one.v, two.u) < _SAME:
        return other.length()
    mitred = cross * side < 0 and (1 + dot) / 2 >= 1 / 16
    return min(abs(side * cross) / (1 + dot), other.length()) if mitred else 0.0


def _holds(earlier, before, after, later, side, corner):
    """True when both pieces at a bend reach over all of the inside corner that their faces share, so that nothing of the wall is lost
    where it is cut off. `corner` is where the faces cross and where each ends at the bend: that of the piece before, and after."""
    at, ending, starting = corner
    back = before.past[0] + _run_on(earlier, before, side, earlier)
    on = after.length() + after.past[1] + _run_on(after, later, side, later)
    return min(before.along(at), before.along(starting)) > -back - _SAME and max(after.along(at), after.along(ending)) < on + _SAME


def _face(pieces, side):
    """The line `side` metres beside the pieces, as [x, y, sweep to the next point]: mitred outside a bend (a bevel when the
    mitre is over 4 wall widths, as in the plan) and cut where the two faces cross inside it, when the wall runs that far both ways.
    Else the line goes by the vertex: it crosses itself, but nothing of the wall is outside it."""
    now, out = pieces[0].shifted(side), []
    for earlier, before, after, later in zip([None, *pieces], pieces, pieces[1:], [*pieces[2:], None], strict=False):
        following, corner = after.shifted(side), []
        (ux, uy), (vx, vy), vertex = before.v, after.u, before.b
        cross, dot = ux * vy - uy * vx, ux * vx + uy * vy
        if not (before.arc or after.arc) and math.dist(before.v, after.u) < _SAME:  # a straight run goes on
            now = following._replace(a=now.a)
            continue
        if side and math.dist(now.b, following.a) > _SAME:
            far = side / max(1 + dot, 1e-9)
            tip = vertex[0] - (uy + vy) * far, vertex[1] + (ux + vx) * far  # where the two faces, taken as straight, cross
            if cross * side < 0:
                if (1 + dot) / 2 >= 1 / 16:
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
    return out + now.line()


def _tidy(line, closed):
    """The line in mm without repeated points."""
    last = len(line) if closed else len(line) - 1
    return [(x * 1000, y * 1000, sweep) for i, (x, y, sweep) in enumerate(line)
            if i == last or math.dist((x, y), line[(i + 1) % len(line)][:2]) > _SAME]


def _outline(pieces, half):
    """A solid stretch of wall as one closed line: one face, the end, the other face back, the first end."""
    there, back = _face(pieces, half), _face(pieces, -half)
    return _tidy(there + [(x, y, -before[2]) for (x, y, _), before in zip(back[::-1], back[-2::-1] + [(0, 0, 0.0)], strict=True)], True)


def _spans(openings, pieces, half):
    """Where each opening runs along the pieces. An edge within the 1 mm that the checks allow past a bend or an end is put on it."""
    marks = [half]
    for piece in pieces[1:-1]:
        marks.append(marks[-1] + piece.length())

    def edge(at):
        near = min(marks, key=lambda m: abs(m - at))
        return near if abs(near - at) <= 0.001 else at

    found = [(half + plan._length_mm(o["offset"]) / 1000, plan._length_mm(o["width"]) / 1000) for _, o in openings]
    return [(edge(at), edge(at + width)) for at, width in found]


def _solids(pieces, spans):
    """The stretches of the wall between its openings; one with no length is left out, unless it is the post at a bend."""
    out, at = [], 0.0
    for low, high in [*sorted(spans), (sum(p.length() for p in pieces), 0.0)]:
        found = _between(pieces, at, low) if low > at - 1e-9 else []
        if low - at > 1e-6 or (found and math.dist(found[0].u, found[-1].v) > 1e-6):
            out.append(found)
        at = max(at, high)  # openings to be demolished may overlap
    return out


def _beside(pieces, at, side):
    """A point `side` metres beside the wall at `at` metres along it, in mm, and the angle of a text along it that reads upright."""
    piece = _between(pieces, at, at)[0]
    (x, y), (ux, uy) = piece.a, piece.u
    angle = math.remainder(round(-math.degrees(math.atan2(uy, ux)), 4), 180)
    return (x - uy * side) * 1000, (y + ux * side) * 1000, 90.0 if angle == -90 else angle


def _wall(eid, wall, openings, size, statuses=None):
    """A wall and its openings. One to be demolished in a wall that stays is its outline, dashed, over the wall, which is whole there."""
    pieces, half = _pieces(wall)
    status, spans = statuses or {}, _spans(openings, pieces, half)
    closes = [status.get(oid) == "demolish" != status.get(eid) for oid, _ in openings]
    solids = _solids(pieces, [span for span, closed in zip(spans, closes, strict=True) if not closed])
    out = [_polyline("WALLS", _outline(solid, half)) for solid in solids]
    beside = half + size / 1000
    x, y, angle = _beside(pieces, sum(p.length() for p in pieces) / 2, beside)
    out = _marked([*out, _text("IDS", eid, x, y, size, angle)], status.get(eid))
    for (oid, item), (low, high), closed in zip(openings, spans, closes, strict=True):
        layer, sides = OPENING_LAYERS[item["form"]]
        gap = [p for p in _between(pieces, low, high) if p.length() > 1e-6]
        drawn = [_polyline(layer, _outline(gap, half))] if closed and gap else []
        drawn += [_polyline(layer, _tidy(_face(gap, side * half), False), closed=False) for side in sides if gap and not (closed and side)]
        if swing := plan.door_swing(item, wall):  # the open leaf and, from its end, the quarter circle back to where it shuts
            hinge, shut, opened, _, turn = swing
            drawn.append(_polyline(layer, [hinge, (*opened, -turn * math.pi / 2), shut], closed=False))
        x, y, angle = _beside(pieces, (low + high) / 2, -beside)
        out += _marked([*drawn, _text("IDS", oid, x, y, size, angle)], status.get(oid))
    return out


def _stair(eid, item, up, font, gone=False):
    """Its outline, treads and arrow, with the word on one side of the arrow's first stretch and the id on the other. One to be
    demolished has neither arrow nor word, as in the plan."""
    outline, treads, way, head, (word, turn, flip, size) = plan.stair_lines(item, up, font)
    (ax, ay), long, width = way[0], math.dist(*way[:2]), plan._length_mm(item["width"])
    cos, sin = math.cos(math.radians(turn)), math.sin(math.radians(turn))
    small = min(font * 0.3, width / 5, long / (0.8 * len(eid)))
    out = [_polyline("STAIRS", outline), *(_polyline("STAIRS", line, closed=False) for line in (treads if gone else (*treads, way, head)))]
    for layer, text, along, down, height in (("TEXT", word, size * (1 + 0.35 * len(word)), -0.66 * size, size * CAPITALS),
                                             ("IDS", eid, long / 2, width / 4, small)):
        if gone and layer == "TEXT":
            continue
        x, y = ax + flip * along * cos - down * sin, ay + flip * along * sin + down * cos
        out.append(_text(layer, text, x, y, height, -turn))
    return out


def _furnishing(eid, item, view):
    """The footprint and what it is; a piece of unknown size is a point, since a size nobody has measured is not invented."""
    try:
        x, y = plan._mm([item["at"]], 1, "point")[0]
    except (KeyError, geometry.GeometryError):
        return []
    corners, label, up = furnishings.footprint(item, view.elements), str(item.get("name", item["form"])), False
    if corners is None:
        out, size = [_groups((0, "POINT"), (8, "FURNITURE"), (10, _n(x)), (20, _n(-y)), (30, "0.0"))], view.font * 0.3
        y += size
    else:
        out = [_polyline("FURNITURE", [(cx * 1000, cy * 1000) for cx, cy in corners])]
        size, up = plan.piece_label(label, item, furnishings.local_shape(item, view.elements), view.font)
        size = max(size * CAPITALS, 1.0)
    dx, dy, angle = (1, 0, 90.0) if up else (0, 1, 0.0)  # as in _room_name
    return [*out, _text("TEXT", label, x, y, size, angle), _text("IDS", eid, x + 1.2 * size * dx, y + 1.2 * size * dy, size / 2, angle)]


def _room_name(eid, room, outline, area, view):
    """The name of a room with its area on the line below and its id above, as large as the room can hold all three."""
    name = str(room.get("name", eid))
    x, y, size, up, spans = plan.room_label(name, outline, room, view, below=1.4)
    along, across = (span - min(view.font, span) / 2 for span in (spans[::-1] if up else spans))  # half the walls lie in the outline
    size, out = min(size * CAPITALS, across / 3), []
    dx, dy, angle = (1, 0, 90.0) if up else (0, 1, 0.0)  # what is below a name that reads up the page is to its right
    for layer, text, down, height in (("TEXT", name, 0, size), ("TEXT", area, 1.2 * size, 0.6 * size), ("IDS", eid, -size, 0.3 * size)):
        height = min(height, along * CAPITALS / plan._text_width(text))
        out.append(_text(layer, text, x + dx * down, y + dy * down, height, angle))
    return out


def _tables(layers):
    dashed = [(0, "LTYPE"), (2, "DASHED"), (70, 0), (3, "Dashed __ __ __"), (72, 65), (73, 2), (40, 2 * DASH), (49, DASH), (49, -DASH)]
    types = [(0, "LTYPE"), (2, "CONTINUOUS"), (70, 0), (3, "Solid line"), (72, 65), (73, 0), (40, 0), *dashed]
    entries = [g for name, colour, line in layers for g in ((0, "LAYER"), (2, name), (70, int(colour < 0)), (62, colour), (6, line))]
    # what is off is frozen too, since some programs print what is only off
    style = [(0, "STYLE"), (2, "STANDARD"), (70, 0), (40, 0), (41, 1), (50, 0), (71, 0), (42, 100), (3, "arial.ttf"), (4, "")]
    tables = (("LTYPE", 2, types), ("LAYER", len(layers), entries), ("STYLE", 1, style))
    return "".join(_groups((0, "TABLE"), (2, name), (70, count), *entries, (0, "ENDTAB")) for name, count, entries in tables)


def _hidden(item, view):
    """True when the name of a piece to be demolished would run over a piece that stays."""
    label, [(x, y)] = str(item.get("name", item["form"])), plan._mm([item["at"]], 1, "point")
    shape = furnishings.local_shape(item, view.elements)
    size, up = plan.piece_label(label, item, shape, view.font) if shape else (view.font * 0.6, False)
    left, top, right, bottom = plan._label_box(label, x, y if up else y + size / 2.4, size, up)
    others = (furnishings.footprint(d, view.elements) for e, d in view.pieces if view.status[e] != "demolish" and d["form"] != "rug")
    return any(left < c and a < right and top < d and b < bottom for a, b, c, d in (plan._box(o) for o in others if o))


def render(house_dir, house_name, kinds, level=None, state=None):
    view = plan.drawing(house_dir, house_name, kinds, level, state)
    (left, top, right, bottom), font = view.extent, view.font
    status = view.status

    def stays(e):
        return status[e] != "demolish"

    out = []
    for eid, room, pts in sorted(view.rooms, key=lambda r: stays(r[0])):
        area = geometry.net_area(geometry.points(room["outline"], 3, "polygon"), geometry.room_holes(room))
        drawn = [_polyline("ROOMS", ring) for ring in (pts, *plan._hole_rings(room))]
        drawn += _room_name(eid, room, pts, f"{float(area):.2f} m2", view)
        out += _marked(drawn, status[eid])
        if not stays(eid):  # the name of the room that takes its place keeps off this one, its area and its id
            name = str(room.get("name", eid))
            x, y, size, up, _ = plan.room_label(name, pts, room, view, below=1.4)
            a, b, c, d = plan._label_box(name, x, y, size, up)
            view.boxes.append((a - (c - a) / 2, b, c + (c - a) / 2, max(d, y + 1.4 * size)))
    for eid, item in view.flights:
        out += _marked(_stair(eid, item, item["level"] == view.level, font, not stays(eid)), status[eid])
    for eid, wall in view.walls.items():
        out += _wall(eid, wall, [(e, d) for e, d in view.openings if d["wall"] == eid], font * 0.3, status)
    for eid, item in view.pieces:
        drawn = _furnishing(eid, item, view)
        if drawn and not stays(eid) and _hidden(item, view):
            drawn = [text for text in drawn if "  8\nTEXT\n" not in text]
        out += _marked(drawn, status[eid])
    found = [s for s in STATUS_LAYERS if s in status.values()]
    legend = " ".join(f"Layer {STATUS_LAYERS[s][0]}: {'to be demolished' if s == 'demolish' else s}." for s in found)
    lines = [line for line in (view.title, NOTE, legend) if line]
    out += [_text("TEXT", line, left, bottom + k * font, font * 0.6, centred=False) for k, line in enumerate(lines, 2)]
    low = -bottom - (1 + len(lines)) * font
    header = _groups((9, "$ACADVER"), (1, "AC1009"), (9, "$EXTMIN"), (10, _n(left)), (20, _n(low)), (30, "0.0"),
                     (9, "$EXTMAX"), (10, _n(right)), (20, _n(-top)), (30, "0.0"))
    sections = (("HEADER", header), ("TABLES", _tables((*LAYERS, *(STATUS_LAYERS[s] for s in found)))), ("ENTITIES", "".join(out)))
    return "".join(_groups((0, "SECTION"), (2, name)) + body + _groups((0, "ENDSEC")) for name, body in sections) + _groups((0, "EOF"))
