"""Checks that compare fields of different elements (a window must fit its wall, a room's area must match its outline).

They run after the per-field checks and only on values that already parsed: a field with its own problem is skipped, so one
mistake is reported once. Every check reads exact values (`geometry`, `units`); the tolerances are stated here, in one place.
"""

from . import geometry, units

AREA_TOLERANCE = 0.01  # a stated room area may differ from its outline by 1 % ...
AREA_SLACK_M2 = 0.05  # ... or 0.05 m2, whichever is larger (rounded tape-measure figures)
FIT_SLACK_M = 0.001  # an opening may overhang a wall's path by 1 mm of rounding


def _length(item, key):
    try:
        return units.to_si(item[key], "length") if key in item else None
    except units.UnitError:
        return None


def _shape(item, key, least, what):
    try:
        return geometry.points(item[key], least, what) if key in item else None
    except geometry.GeometryError:
        return None


def run(elements, err):
    """`elements`: id -> (kind, item, file). `err(file, item, key, message)` records one problem."""
    for eid, (kind, item, f) in sorted(elements.items()):
        if not isinstance(item, dict):
            continue
        if kind == "rooms":
            _room(eid, item, f, elements, err)
        elif kind == "walls":
            _wall(eid, item, f, elements, err)
        elif kind == "openings":
            _opening(eid, item, f, elements, err)


def _level_of(elements, ref):
    entry = elements.get(ref) if isinstance(ref, str) else None
    return entry[1].get("level") if entry and isinstance(entry[1], dict) else None


def _room(eid, item, f, elements, err):
    outline = _shape(item, "outline", 3, "polygon")
    stated = None
    try:
        stated = units.to_si(item["area"], "area") if "area" in item else None
    except units.UnitError:
        pass
    if outline and stated is not None and not geometry.polygon_problem(outline):
        real = geometry.area(outline)
        if abs(real - stated) > max(AREA_TOLERANCE * real, units.to_si(f"{AREA_SLACK_M2} m2", "area")):
            err(f, item, "area", f"{eid}.area is {float(stated):.3g} m2 but its outline encloses {float(real):.3g} m2 "
                                 "(drop `area` to derive it, or fix the outline)")


def _wall(eid, item, f, elements, err):
    for r in item.get("bounds", []) if isinstance(item.get("bounds"), list) else []:
        other = _level_of(elements, r)
        if other is not None and item.get("level") is not None and other != item["level"]:
            err(f, item, "bounds", f"{eid}.bounds: {r} is on level {other}, the wall is on {item['level']}")


def _opening(eid, item, f, elements, err):
    wall = elements.get(item.get("wall")) if isinstance(item.get("wall"), str) else None
    sill, head = _length(item, "sill"), _length(item, "head")
    if sill is not None and head is not None and head <= sill:
        err(f, item, "head", f"{eid}.head must be above sill ({item['head']} is not above {item['sill']})")
    if not wall or not isinstance(wall[1], dict):
        return
    w = wall[1]
    wh = _length(w, "height")
    if head is not None and wh is not None and head > wh:
        err(f, item, "head", f"{eid}.head {item['head']} is above the height of {item['wall']} ({w['height']})")
    path = _shape(w, "path", 2, "polyline")
    offset, width = _length(item, "offset"), _length(item, "width")
    if path and not geometry.polyline_problem(path) and offset is not None and width is not None:
        run_length = geometry.length(path)
        if float(offset + width) > run_length + FIT_SLACK_M:
            err(f, item, "offset", f"{eid}: offset + width ({item['offset']} + {item['width']}) runs past the end of "
                                   f"{item['wall']} ({run_length:.3f} m long)")
