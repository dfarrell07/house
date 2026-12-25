"""`python3 -m tools.house quantities --table T`: rooms, walls, openings or materials of one house as one CSV table, to plan and buy from.

Values are exact until the one rounding to three decimals (a millimetre, a litre) when a cell is written, in the unit its column
names. A cell is empty where the spec does not say. A wall's face is its centreline length times its height, less its openings.
"""

import csv
import io
import re
from fractions import Fraction

from . import geometry, query, units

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


def _of_kind(house_dir, kinds, kind):
    """(id, element) of a plain kind, sorted by id; a sealed kind, or one the schema lacks, never appears."""
    found = sorted(query.index(house_dir).items()) if kind in kinds and not kinds[kind].get("sealed") else []
    return [(i, e["data"]) for i, e in found if e["kind"] == kind]


def _rooms(house_dir, kinds):
    for rid, r in _of_kind(house_dir, kinds, "rooms"):
        area, perimeter, height = _size(r, "area", "area"), None, _size(r, "height")
        if "outline" in r:
            pts = geometry.points(r["outline"], 3, "polygon")
            area, perimeter = geometry.net_area(pts, geometry.room_holes(r)), _exact(geometry.length([*pts, pts[0]]))
        yield rid, r.get("name"), r["level"], r.get("status"), area, perimeter, height, _times(area, height)


def _openings(house_dir, kinds):
    for oid, o in _of_kind(house_dir, kinds, "openings"):
        width, sill = _size(o, "width"), _size(o, "sill") or Fraction(0)
        height = _size(o, "head") - sill
        yield oid, o.get("name"), o["wall"], o["form"], o.get("status"), width, height, width * height, sill


def _walls(house_dir, kinds):
    cut = {}
    for _, _, wall, _, _, _, _, area, _ in _openings(house_dir, kinds):
        cut[wall] = cut.get(wall, Fraction(0)) + area
    for wid, w in _of_kind(house_dir, kinds, "walls"):
        length, height, cuts = None, _size(w, "height"), cut.get(wid, Fraction(0))
        if "path" in w:
            pts = geometry.points(w["path"], 2, "polyline")
            length = _exact(geometry.curved_length(pts, geometry.bulges(w, len(pts) - 1)))
        gross = _times(length, height)
        net = None if gross is None else max(gross - cuts, Fraction(0))  # an opening may overhang its wall by a millimetre
        rooms = " ".join(w.get("bounds", []))
        yield wid, w.get("name"), w["level"], rooms, w.get("status"), length, height, _size(w, "thickness"), gross, cuts, net


def _materials(house_dir, kinds):
    net = {row[0]: row[-1] for row in _walls(house_dir, kinds)}
    found = {}  # (material, thickness, status of the wall) -> [area, ids counted, ids with no known area]
    for wid, w in _of_kind(house_dir, kinds, "walls"):
        for layer in w.get("layers", []):
            total = found.setdefault((layer["material"], _size(layer, "thickness"), w.get("status", "")), [None, {}, {}])
            if net[wid] is None:
                total[2][wid] = True
            else:
                total[0] = (total[0] or 0) + net[wid]
                total[1][wid] = True
    for (material, thickness, status), (area, counted, unknown) in sorted(found.items()):
        yield material, thickness * 1000, status, area, _times(area, thickness), " ".join(counted), " ".join(unknown)


TABLES = {
    "rooms": (_rooms, ("id", "name", "level", "status", "floor_area_m2", "perimeter_m", "height_m", "volume_m3")),
    "walls": (_walls, ("id", "name", "level", "rooms", "status", "length_m", "height_m", "thickness_m", "gross_area_m2",
                       "openings_area_m2", "net_area_m2")),
    "openings": (_openings, ("id", "name", "wall", "form", "status", "width_m", "height_m", "area_m2", "sill_m")),
    "materials": (_materials, ("material", "thickness_mm", "status", "net_area_m2", "volume_m3", "walls", "walls_without_area")),
}


def render(house_dir, kinds, table):
    rows, header = TABLES[table]
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(header)
    writer.writerows([_cell(v) for v in row] for row in rows(house_dir, kinds))
    return out.getvalue()
