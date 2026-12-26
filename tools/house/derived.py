"""Checks that compare fields of different elements (a window must fit its wall, a room's area must match its outline).

They run after the per-field checks and only on values that already parsed: a field with its own problem is skipped, so one
mistake is reported once. Every check reads exact values (`geometry`, `units`); the tolerances are stated here, in one place.
"""

import datetime
import re
from fractions import Fraction
from itertools import combinations, pairwise

from . import doors, furnishings, geometry, phase, roofs, stairs, units, water
from .redact import shown_id, shown_name, shown_value

AREA_TOLERANCE = Fraction(1, 100)  # a stated room area may differ from its outline by 1 % ...
AREA_SLACK_M2 = Fraction(5, 100)  # ... or 0.05 m2, whichever is larger (rounded tape-measure figures)
DOMAINS = {"electrical", "plumbing", "hvac", "data"}  # mirrors the `domain` enum of kinds.toml (a test checks it)
FIT_SLACK_M = Fraction(1, 1000)  # an opening may overhang a wall's path by 1 mm of rounding
BOUNDS_SLACK_M = Fraction(3, 4)  # between the face of a wall and a room it bounds: a service void, or a closet or bay left out of the room
# Two rooms may share 5 % of the smaller one, or AREA_SLACK_M2: more than a stated area may be off, because each outline rounds the
# shared wall on its own (an inch along a corridor) and cuts the corners of a curved one with its own points.
OVERLAP_TOLERANCE = Fraction(5, 100)
LAYER_SLACK_M = Fraction(5, 1000)  # layers, each rounded by its maker, may add up to 5 mm more than the wall read off a tape

OF = re.compile(r"^([a-z]+(?:-[a-z0-9]+)+)\.([a-z][a-z0-9_]*)$", re.ASCII)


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


def run(elements, err, kinds):
    """Run every check; an arithmetic surprise on hostile input is a reported problem, never a traceback."""
    try:
        _run(elements, err, kinds)
    except (ArithmeticError, ValueError) as e:
        entry = next(iter(sorted(elements.items())))[1]
        err(entry[2], entry[1], None, f"cross-element checks stopped: {type(e).__name__}")


_WALL_PATHS = {}  # id(wall item) -> (points, run length) or None; one wall is checked once, however many openings sit on it


def _wall_path(w):
    if id(w) not in _WALL_PATHS:
        path = _shape(w, "path", 2, "polyline")
        sagittas = _bulges(w, path)
        ok = path and sagittas != "bad" and not geometry.polyline_problem(path)
        ok = ok and (sagittas is None or not geometry.curve_clash(path, sagittas))
        _WALL_PATHS[id(w)] = (path, geometry.curved_length(path, sagittas), sagittas) if ok else None
    return _WALL_PATHS[id(w)]


def _bulges(w, path):
    """The sagittas of a wall's arcs (None when it has none), or "bad" when they do not fit its path; `_wall` says why."""
    if not path or "bulges" not in w:
        return None
    try:
        sagittas = geometry.bulges(w, len(path) - 1)
    except geometry.GeometryError:
        return "bad"
    return "bad" if geometry.curve_problem(path, sagittas) else sagittas


def _run(elements, err, kinds):
    """`elements`: id -> (kind, item, file). `err(file, item, key, message)` records one problem."""
    _WALL_PATHS.clear()
    try:
        _checks(elements, err, kinds)
    finally:
        _WALL_PATHS.clear()


def _checks(elements, err, kinds):
    latest = {}  # (element id, field) -> (date, [(measurement id, value in SI, tolerance in SI)])
    floors = {}  # room id -> [outline, *holes], only of rooms that stay and have no problem of their own
    for eid, (kind, item, f) in sorted(elements.items()):
        if not isinstance(item, dict):
            continue
        if kind == "rooms":
            floor = _room(eid, item, f, elements, err)
            if floor and not _leaving(item):
                floors[eid] = floor
        elif kind == "walls":
            _wall(eid, item, f, elements, err)
        elif kind == "openings":
            _opening(eid, item, f, elements, err)
            doors.check(eid, item, f, err)
        elif kind == "furnishings":
            furnishings.check(eid, item, f, elements, err)
        elif kind == "stairs":
            stairs.check(eid, item, f, elements, err)
        elif kind == "roofs":
            roofs.check(eid, item, f, err)
        elif kind == "measurements":
            _measurement(eid, item, f, elements, err, kinds, latest)
    _overlaps(elements, err)
    for rid in _rooms_overlap(floors, elements, err):
        del floors[rid]
    _bounds(floors, elements, err)
    _orders(elements, err)
    _systems(elements, err)
    _panels(elements, err)
    _loops({e: (item, f) for e, (kind, item, f) in elements.items() if kind == "pipes" and isinstance(item, dict)}, "branch_of", err)
    water.check(elements, err)
    for (target, field), (_, readings) in sorted(latest.items()):
        kind, item, f = elements[target]
        try:
            adopted = units.to_si(item[field], kinds[kind]["fields"][field]["dim"]) if field in item else None
        except units.UnitError:
            continue
        for mid, value, tol, text in readings:
            if adopted is not None and abs(adopted - value) > tol:
                err(f, item, field, f"{target}.{field} is {str(item[field])[:60]} but the latest measurement {mid} reads "
                                    f"{text}: update the element or record why they differ in a newer measurement")


def _level_of(elements, ref):
    entry = elements.get(ref) if isinstance(ref, str) else None
    return entry[1].get("level") if entry and entry[0] == "rooms" and isinstance(entry[1], dict) else None


def _leaving(item):
    """True for what is to be demolished: what replaces it may already be in the spec, in the same place."""
    return item.get("status") == "demolish"


def _room(eid, item, f, elements, err):
    """Report what is wrong within one room; returns its `[outline, *holes]`, or None when it has none or a problem was found."""
    outline = _shape(item, "outline", 3, "polygon")
    stated = None
    try:
        stated = units.to_si(item["area"], "area") if "area" in item else None
    except units.UnitError:
        pass
    if stated is not None and stated < Fraction(1, 100):
        stated = None  # below the schema minimum: that check reports it
    sound = bool(outline) and not geometry.polygon_problem(outline)
    holes = []
    if "holes" in item and "outline" not in item:
        err(f, item, "holes", f"{eid}.holes: a room with holes needs an `outline`")
    elif sound and "holes" in item:
        holes = holes_checked(eid, item, outline, f, err)
    if sound and stated is not None and holes is not None:
        real = geometry.net_area(outline, holes)
        if abs(real - stated) > max(AREA_TOLERANCE * real, AREA_SLACK_M2):
            what = "its outline less its holes encloses" if holes else "its outline encloses"
            err(f, item, "area", f"{eid}.area is {_num(stated)} m2 but {what} {_num(real)} m2 "
                                 f"(drop `area` to derive it, or fix the outline{' or its holes' if holes else ''})")
            return None
    return [outline, *holes] if sound and holes is not None else None


def _rooms_overlap(floors, elements, err):
    """Two rooms of a level may not cover the same floor. Once a pair is reported neither is compared again: one of them is wrong.
    Returns the rooms reported."""
    levels, rings, areas, done = {}, {}, {}, set()
    for rid, floor in floors.items():
        level = elements[rid][1].get("level")
        if isinstance(level, str):
            rings[rid] = [[(float(x), float(y)) for x, y in ring] for ring in floor]  # exact sums over two 500-point outlines take 8 s
            areas[rid] = geometry.net_area(floor[0], floor[1:])
            xs, ys = zip(*rings[rid][0], strict=True)
            levels.setdefault(level, []).append((rid, min(xs), max(xs), min(ys), max(ys)))
    for _, boxes in sorted(levels.items()):
        for (first, left, right, low, high), (second, left2, right2, low2, high2) in combinations(boxes, 2):
            if first in done or second in done or left >= right2 or left2 >= right or low >= high2 or low2 >= high:
                continue
            shared = geometry.shared_area(rings[first], rings[second])
            if shared > max(OVERLAP_TOLERANCE * min(areas[first], areas[second]), AREA_SLACK_M2) + 1e-6:
                _, item, f = elements[second]
                err(f, item, "outline", f"{second} and {first} overlap by {_num(shared)} m2: correct an outline, cut the "
                                        "smaller out of the larger (a hole only if it touches no edge), or give it its own level")
                done |= {first, second}
    return done


def _bounds(floors, elements, err):
    """A wall may bound only rooms it comes near: its line passes within half its thickness and BOUNDS_SLACK_M of the outline, or runs
    inside it (a half-height or free-standing wall). The outline may follow the centreline or the finished face."""
    far = {}  # room id -> the walls that name it from afar
    for wid, (kind, item, _) in sorted(elements.items()):
        if kind != "walls" or not isinstance(item, dict) or not isinstance(item.get("bounds"), list) or _leaving(item):
            continue
        thickness, found = _length(item, "thickness", Fraction(1, 1000)), _wall_path(item)
        if thickness is None or not found:
            continue
        line, reach = geometry.flatten(found[0], found[2]), thickness / 2 + BOUNDS_SLACK_M
        for r in {r for r in item["bounds"] if isinstance(r, str)}:
            if (r in floors and _level_of(elements, r) == item.get("level")
                    and not geometry.near(line, floors[r][0], reach)):
                far.setdefault(r, set()).add(wid)
    walls = {}
    for rid, wids in sorted(far.items()):
        if len(wids) > 1:  # several walls and one room: the outline is the likely mistake
            _, item, f = elements[rid]
            err(f, item, "outline", f"{rid} is nowhere near {', '.join(sorted(wids)[:8])}, which bound it: "
                                    "correct the outline, their `bounds` or their paths")
        else:
            walls.setdefault(*wids, []).append(rid)
    for wid, rids in sorted(walls.items()):
        _, item, f = elements[wid]
        err(f, item, "bounds", f"{wid} is nowhere near {', '.join(rids[:8])}, which it bounds: correct `bounds`, its path or the outline")


def holes_checked(eid, item, outline, f, err):
    """The room's holes when all are fine, else None after reporting the ones that are too many, outside or meeting each other."""
    raw = item["holes"]
    if not isinstance(raw, list):
        return None  # the field check reports it
    if geometry.too_many(raw):
        err(f, item, "holes", f"{eid}.holes: at most {geometry.MAX_HOLES} holes and {geometry.MAX_POINTS} points in all")
        return None
    holes = geometry.room_holes(item)
    if len(holes) != len(raw):
        return None  # a malformed hole is reported by the field check; the rest would be guesses
    found = geometry.holes_problems(outline, holes)
    for i, why in found:
        err(f, item, "holes", f"{eid}.holes[{i}] {why}")
    return None if found else holes


def _layers(eid, item, f, err):
    """The layers may add up to less than the wall (not all are known), never to more; one bad layer leaves the sum unknown."""
    rows, thickness = item.get("layers"), _length(item, "thickness", Fraction(1, 1000))
    if thickness is None or not isinstance(rows, list):
        return
    each = [_length(row, "thickness", Fraction(1, 10000)) if isinstance(row, dict) else None for row in rows]
    if None not in each and sum(each) > thickness + LAYER_SLACK_M:
        err(f, item, "layers", f"{eid}.layers add up to {_num(sum(each) * 1000)} mm but the wall is {item['thickness'][:60]} thick: "
                               "correct a layer or the thickness (studs and the insulation between them are one layer)")


def _wall(eid, item, f, elements, err):
    _layers(eid, item, f, err)
    path = _shape(item, "path", 2, "polyline")
    if "bulges" in item and "path" not in item:
        err(f, item, "bulges", f"{eid}.bulges: a wall with bulges needs a `path`")
    elif path and "bulges" in item and not geometry.polyline_problem(path):
        try:
            sagittas = geometry.bulges(item, len(path) - 1)
            why = geometry.curve_problem(path, sagittas)
            if not why:
                why = geometry.curve_clash(path, sagittas)
                why = f"curves: {why}" if why else None
        except geometry.GeometryError as e:
            why = f"is not usable: {e}"
        if why:
            err(f, item, "bulges", f"{eid}.bulges {why}")
    for r in item.get("bounds", []) if isinstance(item.get("bounds"), list) else []:
        other = _level_of(elements, r)
        if other is not None and item.get("level") is not None and other != item["level"]:
            err(f, item, "bounds", f"{eid}.bounds: {shown_id(r)} is on level {shown_id(other)}, the wall is on {shown_id(item['level'])}")


def _opening(eid, item, f, elements, err):
    wall = elements.get(item.get("wall")) if isinstance(item.get("wall"), str) else None
    sill, head = _length(item, "sill", 0), _length(item, "head", Fraction(1, 1000))
    if sill is not None and head is not None and head <= sill:
        err(f, item, "head", f"{eid}.head must be above sill ({item['head']} is not above {item['sill']})")
    if not wall or wall[0] != "walls" or not isinstance(wall[1], dict):
        return
    w = wall[1]
    if phase.status(w, elements) == "demolish" and item.get("status") in ("existing", "new"):  # left out, it goes with its wall
        err(f, item, "status", f"{eid}.status is {item['status']} but {item['wall']} is to be demolished: "
                               "mark the opening `demolish` too, or put it on a wall that stays")
    wh = _length(w, "height", Fraction(1, 1000))
    if head is not None and wh is not None and head > wh:
        err(f, item, "head", f"{eid}.head {item['head']} is above the height of {item['wall']} ({w['height']})")
    found = _wall_path(w)
    offset, width = _length(item, "offset", 0), _length(item, "width", Fraction(1, 1000))
    if found and offset is not None and width is not None:
        path, run_length, sagittas = found
        if offset + width > Fraction(run_length) + FIT_SLACK_M:
            err(f, item, "offset", f"{eid}: offset + width ({item['offset']} + {item['width']}) runs past the end of "
                                   f"{item['wall']} ({run_length:.3f} m long; offsets count from its first point)")
        elif geometry.corner_between(path, offset, offset + width, sagittas=sagittas):
            err(f, item, "offset", f"{eid} runs across a bend of {item['wall']}: split the wall at the corner")


def _overlaps(elements, err):
    """Two openings on one wall may not share any stretch of it (touching edges are fine)."""
    spans = {}
    for eid, (kind, item, f) in elements.items():
        if kind == "openings" and isinstance(item, dict) and isinstance(item.get("wall"), str) and not _leaving(item):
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


def _orders(elements, err):
    """The `order` of the levels of a building counts them upward. Wings and half levels may share a number, so the lowest level of each
    number is compared with the lowest of the number before it: one wrong elevation or `order` is one problem."""
    lowest = {}  # (building, order) -> (elevation, level id)
    for lid, (kind, item, _) in elements.items():
        if kind != "levels" or not isinstance(item, dict) or type(item.get("order")) is not int or _leaving(item):
            continue
        elevation, building = _length(item, "elevation", -100), item.get("building")
        if elevation is not None and elevation <= 1000 and isinstance(building, str):
            key = (building, item["order"])
            lowest[key] = min(lowest.get(key, (elevation, lid)), (elevation, lid))
    for ((building, _), (under, below)), ((other, _), (elevation, lid)) in pairwise(sorted(lowest.items())):
        if building == other and elevation < under:
            _, item, f = elements[lid]
            err(f, item, "order", f"{lid} has a higher `order` than {below} but a lower elevation ({item['elevation'][:60]}, "
                                  f"not {elements[below][1]['elevation'][:60]}): correct one of them")


def _systems(elements, err):
    """A system's `parent` is a system of the same domain, and parents never loop back."""
    systems = {e: (item, f) for e, (kind, item, f) in elements.items() if kind == "systems" and isinstance(item, dict)}
    for sid, (item, f) in sorted(systems.items()):
        parent = item.get("parent")
        domains = (item.get("domain"), systems[parent][0].get("domain")) if isinstance(parent, str) and parent in systems else None
        known = domains and all(isinstance(d, str) and d in DOMAINS for d in domains)  # a bad domain is the schema's to report
        if known and domains[0] != domains[1]:
            err(f, item, "parent", f"{sid} is {item.get('domain')} but its parent {parent} is {systems[parent][0].get('domain')}")
    _loops(systems, "parent", err)


def _panels(elements, err):
    """`fed_from` never loops back, and the circuits of a panel take no more spaces than it has. A feeder breaker is not counted, nor
    a circuit to be demolished: what replaces it may already be written."""
    panels = {e: (item, f) for e, (kind, item, f) in elements.items() if kind == "panels" and isinstance(item, dict)}
    _loops(panels, "fed_from", err)
    taken = {}
    for kind, item, _ in elements.values():
        if kind == "circuits" and isinstance(item, dict) and isinstance(item.get("panel"), str) and item.get("status") != "demolish":
            poles = item.get("poles")
            taken[item["panel"]] = taken.get(item["panel"], 0) + (poles if type(poles) is int and 1 <= poles <= 4 else 1)
    for pid, (item, f) in sorted(panels.items()):
        spaces = item.get("spaces")
        if type(spaces) is int and 1 <= spaces < taken.get(pid, 0):
            err(f, item, "spaces", f"{pid} has {spaces} spaces but its circuits take {taken[pid]} (a tandem slot counts as two)")


def _loops(items, key, err):
    """Report each loop that the reference field `key` makes among `items` (id -> (item, file)), once."""
    done = set()
    for start in sorted(items):
        walk, seen, at = [], set(), start
        while at in items and at not in done and at not in seen:
            walk.append(at)
            seen.add(at)
            at = items[at][0].get(key)
            at = at if isinstance(at, str) else None
        if at in walk:
            loop = walk[walk.index(at):]
            first = min(loop)  # report once, on the smallest id of the loop
            i = loop.index(first)
            loop = loop[i:] + loop[:i]  # start the path at the id it is reported on
            shown = loop if len(loop) <= 8 else loop[:8] + ["..."]
            err(items[first][1], items[first][0], key, f"{first}.{key} loops back through " + " -> ".join(shown + [first]))
        done.update(walk)


def _real_date(text):
    try:
        return bool(re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", text, re.ASCII)) and bool(datetime.date.fromisoformat(text))
    except ValueError:
        return False


def _measurement(mid, item, f, elements, err, kinds, latest):
    """`of` names `<element>.<field>`: a plain element and a declared single-valued quantity field; `value` and `tol` are
    quantities of that field's dimension. The newest reading of a field must agree with the adopted value within `tol`."""
    of = item.get("of")
    m = OF.fullmatch(of) if isinstance(of, str) else None
    if not m:
        err(f, item, "of", f"{mid}.of must be <element id>.<field>, got {shown_value(of)}")
        return
    target, field = m.groups()
    if target not in elements:
        err(f, item, "of", f"{mid}.of: no element {shown_id(target)}")
        return
    kind = elements[target][0]
    fs = kinds.get(kind, {}).get("fields", {}).get(field)
    if not fs or "dim" not in fs or fs.get("many"):
        err(f, item, "of", f"{mid}.of: {kind} has no single quantity field {shown_name(field)}")
        return
    if not all(isinstance(item.get(k), str) for k in ("value", "tol")):
        return  # missing or not text: the field checks already say so
    try:
        value = units.to_si(item["value"], fs["dim"])
    except units.UnitError as e:
        err(f, item, "value", f"{mid}: {e}")
        return
    try:
        tol = units.delta_si(item["tol"], fs["dim"])
    except units.UnitError as e:
        err(f, item, "tol", f"{mid}: {e}")
        return
    if tol is not None and tol < 0:
        err(f, item, "tol", f"{mid}.tol must not be negative")
        return
    on = item.get("on")
    if value is None or tol is None or not isinstance(on, str) or not _real_date(on):
        return  # a bad date is reported by its own check and must not hide an older reading
    key = (target, field)
    reading = (mid, value, tol, f"{item['value'][:40]} ± {item['tol'][:40]}")
    if key not in latest or on > latest[key][0]:
        latest[key] = (on, [reading])
    elif on == latest[key][0]:
        latest[key][1].append(reading)
