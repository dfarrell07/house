"""`python3 -m tools.house quantities --table T`: rooms, walls, openings, materials or roofs of one house as one CSV
table, to plan and buy from.

Values are exact until the one rounding to three decimals (a millimetre, a litre) when a cell is written, in the unit its column
names. A cell is empty where the spec does not say. A wall's face is its centreline length times its height, less its openings: those the
house will have or, for a wall to be demolished, those it has until then.
"""

import csv
import io
import re
from fractions import Fraction

from . import geometry, phase, query, roofs, units

FORMULA = re.compile(r"[\s\x00]*[=+\-@\uff1d\uff0b\uff0d\uff20]|[\t\r\n]")  # text a spreadsheet may run, = + - @ also in full width


def _cell(v):
    if v is None:
        return ""
    if isinstance(v, Fraction):
        return f"{v:.3f}"
    return re.sub(r"[\r\n]+", " ", "'" + v if FORMULA.match(v) else v)  # one line per row, whatever the text


def _size(item, key, dim="length"):
    return units.to_si(item[key], dim) if key in item else None


def _times(a, b):
    return None if a is None or b is None else a * b


def _exact(metres):
    """A path length without its float noise, so 1.1 m x 2.5 m rounds as written on every machine."""
    return Fraction(f"{metres:.9f}")


def _of_kind(found, kinds, kind):
    """(id, element, status in force) of a plain kind, sorted by id; a sealed kind, or one the schema lacks, never appears."""
    plain = sorted(found.items()) if kind in kinds and not kinds[kind].get("sealed") else []
    return [(i, e["data"], query.status(e["data"], found)) for i, e in plain if e["kind"] == kind]


def _rooms(found, kinds):
    for rid, r, status in _of_kind(found, kinds, "rooms"):
        area, perimeter, height = _size(r, "area", "area"), None, _size(r, "height")
        if "outline" in r:
            pts = geometry.points(r["outline"], 3, "polygon")
            area, perimeter = geometry.net_area(pts, geometry.room_holes(r)), _exact(geometry.length([*pts, pts[0]]))
        yield rid, r.get("name"), r["level"], status, area, perimeter, height, _times(area, height)


def _openings(found, kinds):
    for oid, o, status in _of_kind(found, kinds, "openings"):
        width, sill = _size(o, "width"), _size(o, "sill") or Fraction(0)
        height = _size(o, "head") - sill
        yield oid, o.get("name"), o["wall"], o["form"], status, width, height, width * height, sill


def _walls(found, kinds):
    openings = {}
    for _, _, wall, _, status, _, _, area, _ in _openings(found, kinds):
        openings.setdefault(wall, []).append((status, area))
    for wid, w, status in _of_kind(found, kinds, "walls"):
        length, height = None, _size(w, "height")
        cuts = sum((area for other, area in openings.get(wid, []) if phase.meets(status, other)), Fraction(0))
        if "path" in w:
            pts = geometry.points(w["path"], 2, "polyline")
            length = _exact(geometry.curved_length(pts, geometry.bulges(w, len(pts) - 1)))
        gross = _times(length, height)
        net = None if gross is None else max(gross - cuts, Fraction(0))  # an opening may overhang its wall by a millimetre
        rooms = " ".join(w.get("bounds", []))
        yield wid, w.get("name"), w["level"], rooms, status, length, height, _size(w, "thickness"), gross, cuts, net


def _materials(found, kinds):
    net = {row[0]: row[-1] for row in _walls(found, kinds)}
    totals = {}  # (material, thickness, status of the wall) -> [area, ids counted, ids with no known area]
    for wid, w, status in _of_kind(found, kinds, "walls"):
        for layer in w.get("layers", []):
            total = totals.setdefault((layer["material"], _size(layer, "thickness"), status or ""), [None, {}, {}])
            if net[wid] is None:
                total[2][wid] = True
            else:
                total[0] = (total[0] or 0) + net[wid]
                total[1][wid] = True
    for (material, thickness, status), (area, counted, unknown) in sorted(totals.items()):
        yield material, thickness * 1000, status, area, _times(area, thickness), " ".join(counted), " ".join(unknown)


def _roofs(found, kinds):
    for rid, r, status in _of_kind(found, kinds, "roofs"):
        pitch, ridge, area = (_exact(v) if v is not None else None for v in map(roofs.derived(r).get, ("pitch", "ridge", "area")))
        eaves, over, thick = _size(r, "eaves"), _size(r, "overhang"), _size(r, "thickness")
        if eaves is None and (worked_out := roofs.eaves(r)) is not None:
            eaves = _exact(worked_out)
        yield rid, r.get("name"), r["level"], r["form"], status, pitch, eaves, ridge, over, thick, area


TABLES = {
    "rooms": (_rooms, ("id", "name", "level", "status", "floor_area_m2", "perimeter_m", "height_m", "volume_m3")),
    "walls": (_walls, ("id", "name", "level", "rooms", "status", "length_m", "height_m", "thickness_m", "gross_area_m2",
                       "openings_area_m2", "net_area_m2")),
    "openings": (_openings, ("id", "name", "wall", "form", "status", "width_m", "height_m", "area_m2", "sill_m")),
    "materials": (_materials, ("material", "thickness_mm", "status", "net_area_m2", "volume_m3", "walls", "walls_without_area")),
    "roofs": (_roofs, ("id", "name", "level", "form", "status", "pitch_deg", "eaves_m", "ridge_m", "overhang_m", "thickness_m", "area_m2")),
}


def render(house_dir, kinds, table):
    rows, header = TABLES[table]
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(header)
    writer.writerows([_cell(v) for v in row] for row in rows(query.index(house_dir), kinds))
    return out.getvalue()
