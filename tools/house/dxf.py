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

from . import drawing, geometry, units, walls
from .drawing import mm

# name, AutoCAD colour index (negative: the layer is off), line type
LAYERS = (("ROOMS", 8, "CONTINUOUS"), ("WALLS", 7, "CONTINUOUS"), ("DOORS", 30, "CONTINUOUS"), ("WINDOWS", 5, "CONTINUOUS"),
          ("PASSAGES", 9, "DASHED"), ("STAIRS", 4, "CONTINUOUS"), ("FURNITURE", 3, "CONTINUOUS"), ("TEXT", 7, "CONTINUOUS"),
          ("IDS", -6, "CONTINUOUS"))
# the layers of what has one of these marks, written only when something has
MARK_LAYERS = {"new": ("NEW", 94, "CONTINUOUS"), "demolish": ("DEMOLISH", 1, "DASHED")}
# the layer of each form and its lines across the gap, in half thicknesses off the centreline
OPENING_LAYERS = {"door": ("DOORS", (0,)), "window": ("WINDOWS", (-1, 0, 1)), "passage": ("PASSAGES", (-1, 1))}
DASH = 100  # mm
CAPITALS = 0.72  # the height of a capital, which is the size of a text here, over the font height, which it is in the plan
MAX_TEXT = 255  # characters of one text in release 12, escapes included
NOTE = f"1 unit = 1 mm. {drawing.NOTE} Element ids: layer IDS (off and frozen)."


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


# An entity is the list of its groups: what it is, its layer, then the rest.


def _polyline(layer, line, closed=True):
    """A polyline through plan points in mm, `(x, y)` or `(x, y, sweep)`: the angle of the arc to the next point, as on the plan."""
    out = [(0, "POLYLINE"), (8, layer), (66, 1), (10, "0.0"), (20, "0.0"), (30, "0.0"), (70, int(closed))]
    for x, y, *sweep in line:
        bulge = [(42, _n(-math.tan(sweep[0] / 4), 10))] if sweep and sweep[0] else []  # positive is counterclockwise with y up
        out += [(0, "VERTEX"), (8, layer), (10, _n(x)), (20, _n(-y)), (30, "0.0"), *bulge]
    return [*out, (0, "SEQEND"), (8, layer)]


def _text(layer, text, x, y, height, angle=0.0, centred=True):
    """One line of text at a plan point in mm: centred on it, or starting there."""
    at = _n(x), _n(-y)
    fields = [(0, "TEXT"), (8, layer), (10, at[0]), (20, at[1]), (30, "0.0"), (40, _n(height)), (1, text_value(text)), (50, _n(angle))]
    return fields + ([(72, 1), (11, at[0]), (21, at[1]), (31, "0.0"), (73, 2)] if centred else [])


def _marked(drawn, mark):
    """What is drawn of an element, moved to the layer of its mark when that has one: all but its id, and dashed lines stay dashed."""
    if mark not in MARK_LAYERS:
        return drawn
    layer, out = (8, MARK_LAYERS[mark][0]), []
    for what, own, *rest in drawn:
        if own != (8, "IDS"):
            dashed = [(6, "DASHED")] if own == (8, "PASSAGES") else []
            own, rest = layer, [*dashed, *(layer if group == own else group for group in rest)]
        out.append([what, own, *rest])
    return out


def _beside(pieces, at, side):
    """A point `side` metres beside the wall at `at` metres along it, in mm, and the angle of a text along it that reads upright."""
    piece = walls.between(pieces, at, at)[0]
    (x, y), (ux, uy) = piece.a, piece.u
    angle = math.remainder(round(-math.degrees(math.atan2(uy, ux)), 4), 180)
    return (x - uy * side) * 1000, (y + ux * side) * 1000, 90.0 if angle == -90 else angle


def _wall(eid, view):
    """A wall and its openings. One to be demolished in a wall that stays is its outline, dashed, over the wall, which is whole there."""
    size, out = view.font * 0.3, []
    openings = [(oid, item, view.stays(eid) and not view.stays(oid)) for oid, item in view.openings if item["wall"] == eid]
    if eid in view.lines:
        pieces, half = view.lines[eid]
        solids = walls.solids(pieces, [walls.span(item, pieces) for _, item, closed in openings if not closed])
        beside = half + size / 1000
        x, y, angle = _beside(pieces, sum(p.length() for p in pieces) / 2, beside)
        out = _marked([*(_polyline("WALLS", mm(walls.outline(solid, half))) for solid in solids), _text("IDS", eid, x, y, size, angle)],
                      view.marks[eid])
    for oid, item, closed in openings:
        layer, sides = OPENING_LAYERS[item["form"]]
        pieces, half = view.around[oid]  # of one that goes, its wall as it was
        (low, high), gap = walls.span(item, pieces), walls.gap(item, pieces)
        drawn = [_polyline(layer, mm(walls.outline(gap, half)))] if closed else []
        drawn += [_polyline(layer, mm(walls.face(gap, side * half)), closed=False) for side in sides if not (closed and side)]
        if door := drawing.door(item, view.around[oid]):  # the open leaf and, from its end, the quarter circle back to where it shuts
            hinge, shut, opened, _, turn = door
            drawn.append(_polyline(layer, [hinge, (*opened, -turn * math.pi / 2), shut], closed=False))
        x, y, angle = _beside(pieces, (low + high) / 2, -half - size / 1000)
        out += _marked([*drawn, _text("IDS", oid, x, y, size, angle)], view.marks[oid])
    return out


def _stair(eid, item, view):
    """Its outline, treads and arrow, with the word on one side of the arrow's first stretch and the id on the other. One to be
    demolished has neither arrow nor word, as in the plan."""
    outline, treads, way, head, (word, turn, flip, size) = drawing.stair(item, item["level"] == view.level, view.font)
    (ax, ay), long, width = way[0], math.dist(*way[:2]), float(units.size(item, "width")) * 1000
    cos, sin = math.cos(math.radians(turn)), math.sin(math.radians(turn))

    def beside(layer, text, along, down, height):
        x, y = ax + flip * along * cos - down * sin, ay + flip * along * sin + down * cos
        return _text(layer, text, x, y, height, -turn)

    out = [_polyline("STAIRS", outline), *(_polyline("STAIRS", line, closed=False) for line in treads)]
    if view.stays(eid):
        out += [*(_polyline("STAIRS", line, closed=False) for line in (way, head)),
                beside("TEXT", word, size * (1 + 0.35 * len(word)), -0.66 * size, size * CAPITALS)]
    return [*out, beside("IDS", eid, long / 2, width / 4, min(view.font * 0.3, width / 5, long / (0.8 * len(eid))))]


def _furnishing(eid, item, view):
    """The footprint and what it is; a piece of unknown size is a point, since a size nobody has measured is not invented."""
    [(x, y)], corners = mm([geometry.point(item["at"])]), view.footprints[eid]
    label, size, up = drawing.piece_label(item, view.shown.among(eid), view.font)
    if corners is None:
        out, size = [[(0, "POINT"), (8, "FURNITURE"), (10, _n(x)), (20, _n(-y)), (30, "0.0")]], view.font * 0.3
        y += size
    else:
        out, size = [_polyline("FURNITURE", mm(corners))], max(size * CAPITALS, 1.0)
    dx, dy, angle = (1, 0, 90.0) if up else (0, 1, 0.0)  # as in _room_name
    if view.stays(eid) or not drawing.hidden(eid, view):
        out.append(_text("TEXT", label, x, y, size, angle))
    return [*out, _text("IDS", eid, x + 1.2 * size * dx, y + 1.2 * size * dy, size / 2, angle)]


def _room_name(eid, area, view):
    """The name of a room with its area on the line below and its id above, as large as the room can hold all three."""
    x, y, size, up, spans, _ = drawing.room_label(eid, view, below=1.4)
    along, across = (span - min(view.font, span) / 2 for span in (spans[::-1] if up else spans))  # half the walls lie in the outline
    size, out, name = min(size * CAPITALS, across / 3), [], drawing.name(eid, view)
    dx, dy, angle = (1, 0, 90.0) if up else (0, 1, 0.0)  # what is below a name that reads up the page is to its right
    for layer, text, down, height in (("TEXT", name, 0, size), ("TEXT", area, 1.2 * size, 0.6 * size), ("IDS", eid, -size, 0.3 * size)):
        height = min(height, along * CAPITALS / drawing.text_width(text))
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


def render(house_dir, house_name, kinds, level=None, state=None):
    view = drawing.view(house_dir, house_name, kinds, level, state)
    (left, top, right, bottom), font, marks, out = view.extent, view.font, view.marks, []
    for eid in sorted(view.rooms, key=view.stays):
        room = view.elements[eid][1]
        drawn = [_polyline("ROOMS", ring) for ring in view.rooms[eid]]
        out += _marked([*drawn, *_room_name(eid, drawing.area(room), view)], marks[eid])
        if not view.stays(eid):  # the name of the room that takes its place keeps off this one, its area and its id
            x, y, size, up, *_ = drawing.room_label(eid, view, below=1.4)
            a, b, c, d = drawing.label_box(drawing.name(eid, view), x, y, size, up)
            view.boxes.append((a - (c - a) / 2, b, c + (c - a) / 2, max(d, y + 1.4 * size)))
    for eid, item in view.flights:
        out += _marked(_stair(eid, item, view), marks[eid])
    for eid in sorted(view.lines.keys() | {item["wall"] for _, item in view.openings}):
        out += _wall(eid, view)
    for eid, item in view.pieces:
        out += _marked(_furnishing(eid, item, view), marks[eid])
    found = [s for s in MARK_LAYERS if s in marks.values()]
    legend = " ".join(f"Layer {MARK_LAYERS[s][0]}: {'to be removed' if s == 'demolish' else 'new or changed'}." for s in found)
    lines = [line for line in (view.title, NOTE, legend) if line]
    out += [_text("TEXT", line, left, bottom + k * font, font * 0.6, centred=False) for k, line in enumerate(lines, 2)]
    low = -bottom - (1 + len(lines)) * font
    header = _groups((9, "$ACADVER"), (1, "AC1009"), (9, "$EXTMIN"), (10, _n(left)), (20, _n(low)), (30, "0.0"),
                     (9, "$EXTMAX"), (10, _n(right)), (20, _n(-top)), (30, "0.0"))
    drawn = "".join(_groups(*entity) for entity in out if (1, "") not in entity)  # of a name, no character may be left
    sections = (("HEADER", header), ("TABLES", _tables((*LAYERS, *(MARK_LAYERS[s] for s in found)))), ("ENTITIES", drawn))
    return "".join(_groups((0, "SECTION"), (2, name)) + body + _groups((0, "ENDSEC")) for name, body in sections) + _groups((0, "EOF"))
