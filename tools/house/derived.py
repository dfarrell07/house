"""Checks that compare fields of different elements (a window must fit its wall, a room's area must match its outline).

They run after the per-field checks and only on values that already parsed: a field with its own problem is skipped, so one
mistake is reported once. Every check reads exact values (`geometry`, `units`); the tolerances are stated here, in one place.
"""

from fractions import Fraction

from . import geometry, units

AREA_TOLERANCE = Fraction(1, 100)  # a stated room area may differ from its outline by 1 % ...
AREA_SLACK_M2 = Fraction(5, 100)  # ... or 0.05 m2, whichever is larger (rounded tape-measure figures)
FIT_SLACK_M = Fraction(1, 1000)  # an opening may overhang a wall's path by 1 mm of rounding


def _num(x):
    """A short number for a message; a value beyond float range (hostile input) prints as `a huge value`."""
    try:
        return f"{float(x):.4g}"
    except OverflowError:
        return "a huge value"


def _length(item, key, least=None):
    """The length in metres, or None when it is missing, not a length or below `least` (its own check reports that)."""
    try:
        v = units.to_si(item[key], "length") if key in item else None
    except units.UnitError:
        return None
    return None if v is not None and least is not None and v < least else v


def _shape(item, key, least, what):
    try:
        return geometry.points(item[key], least, what) if key in item else None
    except geometry.GeometryError:
        return None


def run(elements, err):
    """Run every check; an arithmetic surprise on hostile input is a reported problem, never a traceback."""
    try:
        _run(elements, err)
    except (ArithmeticError, ValueError) as e:
        entry = next(iter(sorted(elements.items())))[1]
        err(entry[2], entry[1], None, f"cross-element checks stopped: {type(e).__name__}: {str(e)[:100]}")


_WALL_PATHS = {}  # id(wall item) -> (points, run length) or None; one wall is checked once, however many openings sit on it


def _wall_path(w):
    if id(w) not in _WALL_PATHS:
        path = _shape(w, "path", 2, "polyline")
        ok = path and not geometry.polyline_problem(path)
        _WALL_PATHS[id(w)] = (path, geometry.length(path)) if ok else None
    return _WALL_PATHS[id(w)]


def _run(elements, err):
    """`elements`: id -> (kind, item, file). `err(file, item, key, message)` records one problem."""
    _WALL_PATHS.clear()
    try:
        _checks(elements, err)
    finally:
        _WALL_PATHS.clear()


def _checks(elements, err):
    for eid, (kind, item, f) in sorted(elements.items()):
        if not isinstance(item, dict):
            continue
        if kind == "rooms":
            _room(eid, item, f, elements, err)
        elif kind == "walls":
            _wall(eid, item, f, elements, err)
        elif kind == "openings":
            _opening(eid, item, f, elements, err)
    _overlaps(elements, err)


def _level_of(elements, ref):
    entry = elements.get(ref) if isinstance(ref, str) else None
    return entry[1].get("level") if entry and entry[0] == "rooms" and isinstance(entry[1], dict) else None


def _room(eid, item, f, elements, err):
    outline = _shape(item, "outline", 3, "polygon")
    stated = None
    try:
        stated = units.to_si(item["area"], "area") if "area" in item else None
    except units.UnitError:
        pass
    if stated is not None and stated < Fraction(1, 100):
        stated = None  # below the schema minimum: that check reports it
    if outline and stated is not None and not geometry.polygon_problem(outline):
        real = geometry.area(outline)
        if abs(real - stated) > max(AREA_TOLERANCE * real, AREA_SLACK_M2):
            err(f, item, "area", f"{eid}.area is {_num(stated)} m2 but its outline encloses {_num(real)} m2 "
                                 "(drop `area` to derive it, or fix the outline)")


def _wall(eid, item, f, elements, err):
    for r in item.get("bounds", []) if isinstance(item.get("bounds"), list) else []:
        other = _level_of(elements, r)
        if other is not None and item.get("level") is not None and other != item["level"]:
            err(f, item, "bounds", f"{eid}.bounds: {r} is on level {other}, the wall is on {item['level']}")


def _opening(eid, item, f, elements, err):
    wall = elements.get(item.get("wall")) if isinstance(item.get("wall"), str) else None
    sill, head = _length(item, "sill", 0), _length(item, "head", Fraction(1, 1000))
    if sill is not None and head is not None and head <= sill:
        err(f, item, "head", f"{eid}.head must be above sill ({item['head']} is not above {item['sill']})")
    if not wall or wall[0] != "walls" or not isinstance(wall[1], dict):
        return
    w = wall[1]
    wh = _length(w, "height", Fraction(1, 1000))
    if head is not None and wh is not None and head > wh:
        err(f, item, "head", f"{eid}.head {item['head']} is above the height of {item['wall']} ({w['height']})")
    found = _wall_path(w)
    offset, width = _length(item, "offset", 0), _length(item, "width", Fraction(1, 1000))
    if found and offset is not None and width is not None:
        path, run_length = found
        if offset + width > Fraction(run_length) + FIT_SLACK_M:
            err(f, item, "offset", f"{eid}: offset + width ({item['offset']} + {item['width']}) runs past the end of "
                                   f"{item['wall']} ({run_length:.3f} m long; offsets count from its first point)")
        elif geometry.corner_between(path, offset, offset + width):
            err(f, item, "offset", f"{eid} runs across a bend of {item['wall']}: split the wall at the corner")


def _overlaps(elements, err):
    """Two openings on one wall may not share any stretch of it (touching edges are fine)."""
    spans = {}
    for eid, (kind, item, f) in elements.items():
        if kind == "openings" and isinstance(item, dict) and isinstance(item.get("wall"), str):
            offset, width = _length(item, "offset", 0), _length(item, "width", Fraction(1, 1000))
            if offset is not None and width is not None:
                spans.setdefault(item["wall"], []).append((offset, offset + width, eid, item, f))
    for wall, found in sorted(spans.items()):
        found.sort(key=lambda t: (t[0], t[2]))
        far_hi, far_id = None, None  # the opening so far that reaches furthest along the wall
        for lo, hi, eid, item, f in found:
            if far_hi is not None and lo < far_hi:
                err(f, item, "offset", f"{eid} overlaps {far_id} on {wall}")
            if far_hi is None or hi > far_hi:
                far_hi, far_id = hi, eid
