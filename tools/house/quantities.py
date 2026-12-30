"""`python3 -m tools.house quantities --table T`: one of `TABLES` of one house as CSV, to plan and buy from.

Values are exact until the one rounding to three decimals (a millimetre, a litre) when a cell is written, in the unit its column
names. A cell is empty where the spec does not say. A wall's face is its centreline length times its height, or up to its roof, less its
openings. Of a future state, `status` is `new` for what it adds, and what it removes is there as it was, with `demolish`.
"""

import csv
import io
import math
import re
from fractions import Fraction
from functools import partial

from . import ceilings, geometry, query, roofs, slabs, supports, units, walls

FORMULA = re.compile(r"[\s\x00]*[=+\-@\uff1d\uff0b\uff0d\uff20]|[\t\r\n]")  # text a spreadsheet may run, = + - @ also in full width


def _cell(v):
    if v is None:
        return ""
    if isinstance(v, Fraction):
        return f"{v:.3f}"
    return re.sub(r"[\r\n]+", " ", "'" + v if FORMULA.match(v) else v)  # one line per row, whatever the text


def _times(a, b):
    return None if a is None or b is None else a * b


def _exact(metres):
    """A path length without its float noise, so 1.1 m x 2.5 m rounds as written on every machine."""
    return Fraction(f"{metres:.9f}")


def _of_kind(found, kind):
    """(id, element) of a kind, sorted by id."""
    return [(e, item) for e, (k, item, _) in found.items() if k == kind]


def _under(rid, area, height, found):
    """The volume of a room up to its ceilings, or up to its height where it has none."""
    if not ceilings.of(rid, found):
        return _times(area, height)
    volume = ceilings.volume(rid, found)
    return None if volume is None else _exact(volume)


def _rooms(found):
    for rid, r in _of_kind(found, "rooms"):
        area, perimeter, height = units.size(r, "area", "area"), None, units.size(r, "height")
        if "outline" in r:
            (first, *rest), *_ = rings = geometry.room_rings(r)
            area, perimeter = geometry.net_area(rings), _exact(geometry.length([first, *rest, first]))
        yield rid, r.get("name"), r["level"], area, perimeter, height, _under(rid, area, height, found)


def _openings(found):
    for oid, o in _of_kind(found, "openings"):
        width, sill = units.size(o, "width"), units.size(o, "sill") or Fraction(0)
        height = units.size(o, "head") - sill
        yield oid, o.get("name"), o["wall"], o["form"], width, height, width * height, sill


def _walls(found):
    openings = {}
    for row in _rows("openings", found):
        openings.setdefault(row["wall"], []).append(row["area_m2"])
    for wid, w in _of_kind(found, "walls"):
        length, height = None, units.size(w, "height")
        cuts = sum(openings.get(wid, []), Fraction(0))
        if "path" in w:
            length = _exact(geometry.wall_length(w))
        gross = _times(length, height)
        if cover := walls.cover(w, found):
            gross = _exact(sum((e - s) * (low + up) / 2 for s, e, low, up in walls.tops(w, float(height), cover)))
        elif walls.over(w, found):  # it rises to a roof that is not measured yet
            gross = None
        net = None if gross is None else max(gross - cuts, Fraction(0))  # an opening may overhang its wall by a millimetre
        rooms = " ".join(w.get("bounds", []))
        yield wid, w.get("name"), w["level"], rooms, length, height, units.size(w, "thickness"), gross, cuts, net


def areas(found):
    """id -> the area of a wall less its openings, of a slab less its holes or of a roof along its slope, None where it is not known."""
    column = {"walls": "net_area_m2", "slabs": "area_m2", "roofs": "area_m2"}
    return {row["id"]: row[column[table]] for table in column for row in _rows(table, found)}


def _materials(found, ids):
    """Of the walls and slabs `ids`, which are counted apart for each status."""
    net = areas(found)
    totals = {}  # (material, thickness) -> [area, ids counted, ids with no known area]
    for wid, w in _of_kind(found, "slabs") + _of_kind(found, "walls"):
        for layer in w.get("layers", []) if wid in ids else []:
            total = totals.setdefault((layer["material"], units.size(layer, "thickness")), [None, {}, {}])
            if net[wid] is None:
                total[2][wid] = True
            else:
                total[0] = (total[0] or 0) + net[wid]
                total[1][wid] = True
    for (material, thickness), (area, counted, unknown) in totals.items():
        yield material, thickness * 1000, area, _times(area, thickness), " ".join(counted), " ".join(unknown)


def _roofs(found):
    for rid, r in _of_kind(found, "roofs"):
        pitch, ridge, area = (_exact(v) if v is not None else None for v in map(roofs.derived(r).get, ("pitch", "ridge", "area")))
        eaves, over, thick = units.size(r, "eaves"), units.size(r, "overhang"), units.size(r, "thickness")
        if eaves is None and (worked_out := roofs.eaves(r)) is not None:
            eaves = _exact(worked_out)
        yield rid, r.get("name"), r["level"], r["form"], pitch, eaves, ridge, over, thick, area


def _slabs(found):
    for sid, s in _of_kind(found, "slabs"):
        area, volume = map(slabs.derived(s).get, ("area", "volume"))
        yield sid, s.get("name"), s["level"], s.get("form"), slabs.heights(s)[1], units.size(s, "thickness"), area, volume


def _ceilings(found):
    for cid, c in _of_kind(found, "ceilings"):
        known = ceilings.derived(c, found[c["room"]][1])
        pitch, lowest, highest, area = (_exact(known[k]) if k in known else None for k in ("pitch", "lowest", "highest", "area"))
        yield cid, c.get("name"), c["room"], c["form"], pitch, lowest, highest, units.size(c, "thickness"), area


def _pieces(found, kind, names):
    """Posts or braces with their derived figures `names`, the `length` first."""
    for pid, p in _of_kind(found, kind):
        width, depth, known = units.size(p, "width"), units.size(p, "depth"), supports.derived(pid, found)
        figures = [_exact(known[k]) if k in known else None for k in names]
        section = _times(_times(width, depth), _exact(math.pi / 4) if p.get("shape") == "round" else 1)
        on = " ".join(p.get(supports.LINKS[kind], []))
        yield pid, p.get("name"), p["level"], on, p.get("material"), width, depth, *figures, _times(section, figures[0])


def _beams(found):
    for bid, b in _of_kind(found, "beams"):
        width, height, known = units.size(b, "width"), units.size(b, "height"), supports.derived(bid, found)
        count = None if "spacing" in b and "count" not in b else b.get("count", 1)  # a row nobody counted is not one beam
        length, span, over = (_exact(known[k]) if k in known else None for k in ("length", "clear_span", "overhang"))
        total = None if count is None else _times(length, count)
        yield (bid, b.get("name"), b["level"], " ".join(b.get("on", [])), b.get("material"), count and str(count), width, height, length,
               span, over, total, _times(_times(width, height), total))


TABLES = {
    "rooms": (_rooms, ("id", "name", "level", "status", "floor_area_m2", "perimeter_m", "height_m", "volume_m3")),
    "walls": (_walls, ("id", "name", "level", "rooms", "status", "length_m", "height_m", "thickness_m", "gross_area_m2",
                       "openings_area_m2", "net_area_m2")),
    "openings": (_openings, ("id", "name", "wall", "form", "status", "width_m", "height_m", "area_m2", "sill_m")),
    "materials": (_materials, ("material", "thickness_mm", "status", "net_area_m2", "volume_m3", "elements", "elements_without_area")),
    "roofs": (_roofs, ("id", "name", "level", "form", "status", "pitch_deg", "eaves_m", "ridge_m", "overhang_m", "thickness_m", "area_m2")),
    "slabs": (_slabs, ("id", "name", "level", "form", "status", "top_m", "thickness_m", "area_m2", "volume_m3")),
    "ceilings": (_ceilings, ("id", "name", "room", "form", "status", "pitch_deg", "lowest_m", "highest_m", "thickness_m", "area_m2")),
    "posts": (partial(_pieces, kind="posts", names=("length", "free")), (
        "id", "name", "level", "on", "status", "material", "width_m", "depth_m", "length_m", "free_m", "volume_m3")),
    "beams": (_beams, ("id", "name", "level", "on", "status", "material", "count", "width_m", "height_m", "length_m", "clear_span_m",
                       "overhang_m", "total_length_m", "volume_m3")),
    "braces": (partial(_pieces, kind="braces", names=("length", "angle", "clear_height")), (
        "id", "name", "level", "ties", "status", "material", "width_m", "depth_m", "length_m", "angle_deg", "clear_height_m", "volume_m3")),
}


def _rows(table, found, *ids):
    """The rows of a table, column -> value, but for the `status`."""
    rows, header = TABLES[table]
    return [dict(zip((column for column in header if column != "status"), row, strict=True)) for row in rows(found, *ids)]


def render(house_dir, kinds, table):
    header, shown, found = TABLES[table][1], query.shown(house_dir, kinds), []
    for status, elements in ("", shown.after), ("new", shown.after), ("demolish", shown.before):
        ids = {e for e in shown.elements if shown.status.get(e, "") == status}
        some = _rows(table, elements, ids) if table == "materials" else [row for row in _rows(table, elements) if row["id"] in ids]
        found += [{**row, "status": status} for row in some]
    out = io.StringIO()
    writer = csv.DictWriter(out, header, lineterminator="\n")
    writer.writeheader()
    writer.writerows({column: _cell(v) for column, v in row.items()}
                     for row in sorted(found, key=lambda row: [row[column] for column in header[:header.index("status") + 1]]))
    return out.getvalue()
