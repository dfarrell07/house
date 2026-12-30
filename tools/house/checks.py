"""Checks that compare fields of different elements (a window must fit its wall, a room's area must match its outline).

They run after the per-field checks, on elements in which a field with a problem of its own is None (`spec.Check.element`), so one
mistake is reported once. What only one kind has to check is in its own module (doors, furnishings, stairs, roofs, supports, water).
"""

import math
import re
from collections import Counter, defaultdict
from fractions import Fraction
from itertools import chain, combinations, pairwise

from . import ceilings, doors, furnishings, geometry, links, phase, roofs, stairs, supports, units, walls, water
from .redact import shown_id, shown_name, shown_value

AREA_TOLERANCE = Fraction(1, 100)  # a stated room area may differ from its outline by 1 % ...
AREA_SLACK_M2 = Fraction(5, 100)  # ... or 0.05 m2, whichever is larger (rounded tape-measure figures)
BOUNDS_SLACK_M = Fraction(3, 4) + geometry.NOISE_M
# ^ between the face of a wall and a room it bounds: a service void, or a closet or bay left out of the room; and how far a ceiling may be
# drawn past its room: one by the outer face of a thick wall, the other by the inner, at a corner
# Two rooms may share 5 % of the smaller one, or AREA_SLACK_M2: more than a stated area may be off, because each outline rounds the
# shared wall on its own (an inch along a corridor) and cuts the corners of a curved one with its own points.
OVERLAP_TOLERANCE = Fraction(5, 100)
FAR_M = 3 + geometry.NOISE_M  # a roof this far outside a wall that rises to it is another roof, whatever overhang nobody measured
SUNK_M = 0.25  # a ceiling may come out this far below the floor: a pitch is read to a degree or two
LAYER_SLACK_M = Fraction(5, 1000)  # layers, each rounded by its maker, may add up to 5 mm more than the whole read off a tape

# The fields that name what an element hangs on: it can be there only as long as that is.
HANGS_ON = {"openings": ("wall",), "furnishings": ("on",), "circuits": ("panel",), "panels": ("fed_from",),
            "devices": ("circuit", "supply", "drain"), "equipment": ("supply", "drain"),
            "pipes": ("branch_of", "source", "into"), "valves": ("pipe",), **dict.fromkeys(supports.CARRIED, ("on",))}

OF = re.compile(r"^([a-z]+(?:-[a-z0-9]+)+)\.([a-z][a-z0-9_]*)$", re.ASCII)


def _num(x):
    """A short number for a message; a value beyond float range (hostile input) prints as `a huge value`."""
    try:
        return f"{float(x):.4g}"
    except OverflowError:
        return "a huge value"


def run(elements, err, kinds):
    """Run every check; an arithmetic surprise on hostile input is a reported problem, never a traceback."""
    try:
        _run(elements, err, kinds)
    except (ArithmeticError, ValueError) as e:
        _, item, f = elements[min(elements)]
        err(f, item, None, f"cross-element checks stopped: {type(e).__name__}")


def _run(elements, err, kinds):
    """`elements`: id -> (kind, item, file). `err(file, item, key, message)` records one problem."""
    of = defaultdict(dict)  # kind -> id -> (item, file)
    for eid, (kind, item, f) in sorted(elements.items()):
        of[kind][eid] = (item, f)
        _hangs(eid, item, f, HANGS_ON.get(kind, ()), elements, err)
    floors = {rid: _room(rid, item, f, err) for rid, (item, f) in of["rooms"].items()}
    paths = {wid: _wall(wid, item, f, elements, err) for wid, (item, f) in of["walls"].items()}
    for eid, (item, f) in of["openings"].items():
        _opening(eid, item, f, elements, paths, err)
        doors.check(eid, item, f, err)
    for eid, (item, f) in of["furnishings"].items():
        furnishings.check(eid, item, f, elements, err)
    for eid, (item, f) in of["stairs"].items():
        stairs.check(eid, item, f, elements, err)
    for eid, (item, f) in of["roofs"].items():
        roofs.check(eid, item, f, err)
        _floor(eid, item, f, err, "roof")
    for eid, (item, f) in of["slabs"].items():
        _layers(eid, item, f, err, "slab")
        _floor(eid, item, f, err, "slab")
    for eid, (item, f) in of["ceilings"].items():
        _ceiling(eid, item, f, elements, err)
    _openings_overlap(of["openings"], err)
    _walls_twice(of["walls"], paths, elements, err)
    floors = {rid: floor for rid, floor in floors.items() if floor and not _leaving(elements[rid][1])}
    for rid in _rooms_overlap(floors, elements, err):
        del floors[rid]
    _bounds(floors, paths, elements, err)
    _orders(of["levels"], err)
    _systems(of["systems"], err)
    _panels(of["panels"], of["circuits"], err)
    loops({**of["pipes"], **of["devices"], **of["equipment"]}, err, "branch_of", "into", "drain")
    water.check(elements, err)
    supports.check(elements, err)
    loops({eid: found for kind in supports.CARRIED for eid, found in of[kind].items()}, err, "on")
    _measurements(of["measurements"], elements, err, kinds)


def _leaving(item):
    """True for what is to be demolished: what replaces it may already be in the spec, in the same place."""
    return item.get("status") == "demolish"


def _hangs(eid, item, f, keys, elements, err):
    """What stays or is new may not hang on what goes, nor what goes on what is new (docs/spec-format.md "What goes and what comes")."""
    if "status" in item and item["status"] is None:
        return
    own = phase.status(item, elements)
    why = (f"new but {eid} is to be demolished: correct the status of one, or name what it is on until then" if own == "demolish" else
           f"to be demolished but {eid} is not: mark it `demolish` too, or name what stays or replaces it")
    for key in keys:
        named = item.get(key) or []
        for target in named if isinstance(named, list) else [named]:
            if not phase.meets(own, phase.status(elements[target][1], elements)):
                err(f, item, key, f"{eid}.{key}: {shown_id(target)} is {why}")


def _floor(eid, item, f, err, what):
    """The `[outline, *holes]` of a room, a slab or a roof, or None when it has none or a problem was found, reported here or before."""
    if "holes" in item and "outline" not in item:
        err(f, item, "holes", f"{eid}.holes: a {what} with holes needs an `outline`")
    if item.get("outline") is None or item.get("holes", []) is None:
        return None
    outline = geometry.points(item["outline"], 3, "polygon")
    holes = _holes(eid, item, outline, f, err) if "holes" in item else []
    return None if holes is None else [outline, *holes]


def _room(eid, item, f, err):
    """Report what is wrong within one room; returns its `[outline, *holes]`, or None when it has none or a problem was found."""
    floor = _floor(eid, item, f, err, "room")
    if floor is None:
        return None
    stated, real, holes = units.size(item, "area", "area"), geometry.net_area(floor), floor[1:]
    if stated is not None and abs(real - stated) > max(AREA_TOLERANCE * real, AREA_SLACK_M2):
        what = "its outline less its holes encloses" if holes else "its outline encloses"
        err(f, item, "area", f"{eid}.area is {_num(stated)} m2 but {what} {_num(real)} m2 "
                             f"(drop `area` to derive it, or fix the outline{' or its holes' if holes else ''})")
        return None
    return floor


def _holes(eid, item, outline, f, err):
    """The holes in an outline, or None after reporting the ones that are too many, outside or meeting each other."""
    if geometry.too_many(item["holes"]):
        err(f, item, "holes", f"{eid}.holes: at most {geometry.MAX_HOLES} holes and {geometry.MAX_POINTS} points in all")
        return None
    holes = geometry.room_holes(item)
    found = geometry.holes_problems(outline, holes)
    for i, why in found:
        err(f, item, "holes", f"{eid}.holes[{i}] {why}")
    return None if found else holes


def _ceiling(eid, item, f, elements, err):
    """A ceiling fits its form and hangs in its room: not past its outline, nor below the floor or above its `height` where no other ceiling
    is lower."""
    if item.get("room") is None:
        return
    room = elements[item["room"]][1]
    ceilings.check(eid, item, room, f, err)
    outline = ceilings.as_roof(item, room).get("outline")
    if "holes" in item and "outline" not in {*item, *room}:
        err(f, item, "holes", f"{eid}.holes: a ceiling with holes needs an `outline`, its own or that of its room")
    elif None not in (outline, item.get("holes")):
        _holes(eid, item, geometry.points(outline, 3, "polygon"), f, err)
    if _leaving(item):  # it may be left behind by the new outline or height of its room, as furniture may
        return
    if None not in (item.get("outline"), room.get("outline")):
        own, floor = (geometry.points(shape["outline"], 3, "polygon") for shape in (item, room))
        if geometry.strays(own, floor, BOUNDS_SLACK_M):
            err(f, item, "outline", f"{eid}.outline lies partly outside {item['room']}: correct one of them, or name the room it is in")
    ground = geometry.convex(geometry.room_rings(room)) if None not in (room.get("outline"), room.get("holes", [])) else []
    own, together = {high for _, high in ceilings.surface(item, room)}, ceilings.of(item["room"], elements, phase.status(item, elements))
    found = [geometry.height(high, p) for piece, high in ceilings.over(ground, room, together) if high in own for p in piece]
    stated, limit = {key: units.size(item, key) for key in ("height", "high") if item.get(key) is not None}, units.size(room, "height")
    if limit is not None and max(found if own and ground else stated.values(), default=0) > limit + furnishings.HEADROOM_SLACK_M:
        key = max(stated, key=stated.get)
        err(f, item, key, f"{eid}.{key} is above the `height` of {item['room']}, which is that of its highest point: correct one")
    if min(found, default=0) < -SUNK_M:
        err(f, item, "pitch", f"{eid}.pitch brings part of it below the floor: correct it, `height`, `high` or the outline")


def _rooms_overlap(floors, elements, err):
    """Two rooms of a level may not cover the same floor. Once a pair is reported neither is compared again: one of them is wrong.
    Returns the rooms reported."""
    levels, rings, areas, done = {}, {}, {}, set()
    for rid, floor in floors.items():
        level = elements[rid][1].get("level")
        if level is not None:
            rings[rid] = [[(float(x), float(y)) for x, y in ring] for ring in floor]  # exact sums over two 500-point outlines take 8 s
            areas[rid] = geometry.net_area(floor)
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


def _bounds(floors, paths, elements, err):
    """A wall may bound only rooms it comes near: its line passes within half its thickness and BOUNDS_SLACK_M of the outline, or runs
    inside it (a half-height or free-standing wall). The outline may follow the centreline or the finished face."""
    far = {}  # room id -> the walls that name it from afar
    for wid, found in paths.items():
        wall = elements[wid][1]
        thickness = units.size(wall, "thickness")
        if not found or thickness is None or _leaving(wall):
            continue
        path, sagittas, _ = found
        line, reach = geometry.flatten(path, sagittas), thickness / 2 + BOUNDS_SLACK_M
        for rid in wall.get("bounds") or []:
            if rid in floors and elements[rid][1].get("level") == wall.get("level") and not geometry.near(line, floors[rid][0], reach):
                far.setdefault(rid, []).append(wid)
    alone = {}  # wall id -> the rooms that no other wall is far from
    for rid, wids in sorted(far.items()):
        if len(wids) > 1:  # several walls and one room: the outline is the likely mistake
            _, item, f = elements[rid]
            err(f, item, "outline", f"{rid} is nowhere near {', '.join(wids[:8])}, which bound it: "
                                    "correct the outline, their `bounds` or their paths")
        else:
            alone.setdefault(wids[0], []).append(rid)
    for wid, rids in alone.items():
        _, item, f = elements[wid]
        err(f, item, "bounds", f"{wid} is nowhere near {', '.join(rids[:8])}, which it bounds: correct `bounds`, its path or the outline")


def _wall(eid, item, f, elements, err):
    """Report what is wrong within one wall; returns its (path, sagittas, length), or None when it has none or a problem was found."""
    _layers(eid, item, f, err, "wall")
    for rid in item.get("bounds") or []:
        level = elements[rid][1].get("level")
        if None not in (level, item.get("level")) and level != item["level"]:
            err(f, item, "bounds", f"{eid}.bounds: {shown_id(rid)} is on level {shown_id(level)}, the wall is on {shown_id(item['level'])}")
    if "bulges" in item and "path" not in item:
        err(f, item, "bulges", f"{eid}.bulges: a wall with bulges needs a `path`")
    if item.get("path") is None or item.get("bulges", []) is None:
        return None
    path = geometry.points(item["path"], 2, "polyline")
    try:
        sagittas = geometry.bulges(item, len(path) - 1)
        why = geometry.curve_problem(path, sagittas)
        if sagittas and not why and (clash := geometry.curve_clash(path, sagittas)):
            why = f"curves: {clash}"
    except geometry.GeometryError as e:
        why = f"is not usable: {e}"
    if why:
        err(f, item, "bulges", f"{eid}.bulges {why}")
        return None
    _up_to(eid, item, f, elements, geometry.flatten(path, sagittas), err)
    return path, sagittas, geometry.curved_length(path, sagittas)


def _walls_twice(found, paths, elements, err):
    """Two walls of one level, thickness and height on the same line, whichever end each starts from, are one wall entered twice. Only walls
    of one status are compared: a `new` one may be the old one raised."""
    alike = defaultdict(list)  # (level, status, thickness, height) -> [(id, the numbers of its path and bulges)]
    for wid, line in paths.items():
        item, f = found[wid]
        key = item.get("level"), phase.status(item, elements) or "existing", units.size(item, "thickness"), units.size(item, "height")
        if not line or None in key:
            continue
        path, bows = line[0], line[1] or [0] * (len(line[0]) - 1)
        ahead = [*map(float, chain(*path, bows))]
        back = [*map(float, chain(*path[::-1], (-bow for bow in bows[::-1])))]
        for other, numbers in alike[key]:
            if len(numbers) == len(ahead) and any(all(abs(a - b) <= geometry.FIT_SLACK_M for a, b in zip(numbers, way, strict=True))
                                                  for way in (ahead, back)):
                err(f, item, "path", f"{wid} is {other} again, so its materials would count twice: leave one out, or correct its `path`")
                break
        else:
            alike[key].append((wid, ahead))


def _up_to(eid, item, f, elements, line, err):
    """The roof that a wall rises to may be over it, and is not wholly below its height."""
    roof, thickness, height = walls.over(item, elements), units.size(item, "thickness"), units.size(item, "height")
    if None in (roof, thickness, height):
        return
    reach = thickness / 2 + FAR_M + (units.size(roof, "overhang") or 0)
    if roof.get("outline") is not None and not geometry.near(line, geometry.points(roof["outline"], 3, "polygon"), reach):
        err(f, item, "up_to", f"{eid}.up_to names a roof that is nowhere over it: correct it, the wall's path or the roof's outline")
        return
    highest = max(max(top[2:]) for top in walls.tops(item, -math.inf, walls.cover(item, elements)))
    if highest > -math.inf and highest + roofs.DEEP_M + geometry.NOISE_M < height:
        err(f, item, "up_to", f"{eid}.up_to names a roof that is wholly below its `height`: correct one of them, or leave it out")


def _layers(eid, item, f, err, what):
    """The layers may add up to less than the wall or slab (not all are known), never to more."""
    thickness, total = units.size(item, "thickness"), sum(units.size(row, "thickness") for row in item.get("layers") or [])
    if thickness is not None and total > thickness + LAYER_SLACK_M:
        err(f, item, "layers", f"{eid}.layers add up to {_num(total * 1000)} mm but the {what} is {item['thickness'][:60]} thick: "
                               "correct a layer or the thickness (studs and the insulation between them are one layer)")


def _opening(eid, item, f, elements, paths, err):
    sill, head = units.size(item, "sill"), units.size(item, "head")
    if None not in (sill, head) and head <= sill:
        err(f, item, "head", f"{eid}.head must be above sill ({item['head']} is not above {item['sill']})")
    if item.get("wall") is None:
        return
    wall = elements[item["wall"]][1]
    height = units.size(wall, "height")
    offset, width = units.size(item, "offset"), units.size(item, "width")
    if None not in (head, height) and head > height:
        if "up_to" not in wall:
            err(f, item, "head", f"{eid}.head {item['head']} is above the height of {item['wall']} ({wall['height']})")
        elif paths[item["wall"]] and None not in (offset, width) and head > (top := _top(item, wall, elements)) + roofs.SLACK_M:
            stays = phase.meets(phase.status(item, elements), phase.status(elements[wall["up_to"]][1], elements))
            err(f, item, "head", f"{eid}.head is above the top of {item['wall']}, which is {top:.2f} m there at its lowest"
                                 + ("" if stays else f" once {wall['up_to']} is demolished"))
    if paths[item["wall"]] and None not in (offset, width):
        path, sagittas, length = paths[item["wall"]]
        if offset + width > length + geometry.FIT_SLACK_M:
            err(f, item, "offset", f"{eid}: offset + width ({item['offset']} + {item['width']}) runs past the end of "
                                   f"{item['wall']} ({length:.3f} m long; offsets count from its first point)")
        elif geometry.corner_between(path, offset, offset + width, sagittas=sagittas):
            err(f, item, "offset", f"{eid} runs across a bend of {item['wall']}: split the wall at the corner")


def _top(opening, wall, elements):
    """How high a wall that rises to a roof is over an opening, at its lowest. Without end where nobody knows, as past the outline of a
    roof whose overhang is not measured. A roof to be demolished lifts nothing for an opening that stays."""
    wall = {**wall, "status": phase.status(opening, elements)}  # one to be demolished is under the roof there is until then
    if wall["up_to"] is not None and not _leaving(wall) and walls.over(wall, elements) is None:
        return float(units.size(wall, "height"))
    if not (cover := walls.cover(wall, elements)):
        return math.inf
    place = walls.span(opening, walls.line(wall)[0])
    top = min((min(top[2:]) for top in walls.tops(wall, -math.inf, cover, *place)), default=math.inf)
    unknown = top == -math.inf and "overhang" not in walls.over(wall, elements)
    return math.inf if unknown else max(top, float(units.size(wall, "height")))


def _openings_overlap(openings, err):
    """Two openings on one wall may not share any of it (touching edges are fine, and so is one above the other). One whose `sill` or
    `head` has a problem of its own is left out."""
    spans = defaultdict(list)
    for eid, (item, f) in openings.items():
        offset, width, head = (units.size(item, key) for key in ("offset", "width", "head"))
        sill = units.size(item, "sill") if "sill" in item else 0
        if None not in (offset, width, sill, head, item.get("wall")) and not _leaving(item):
            spans[item["wall"]].append((offset, eid, offset + width, sill, head, item, f))
    for wall, found in spans.items():
        before = []  # those that reach past the start of the next one
        for span in sorted(found, key=lambda span: span[:2]):
            low, eid, _, sill, head, item, f = span
            before = [one for one in before if one[2] > low]
            if over := [one for one in before if one[3] < head and sill < one[4]]:
                err(f, item, "offset", f"{eid} overlaps {max(over, key=lambda one: one[2])[1]} on {wall}")
            before.append(span)


def _orders(levels, err):
    """The `order` of the levels of a building counts them upward. Wings and half levels may share a number, so the lowest level of each
    number is compared with the lowest of the number before it: one wrong elevation or `order` is one problem."""
    lowest = {}  # (building, order) -> (elevation, level id)
    for lid, (item, _) in levels.items():
        key, elevation = (item.get("building"), item.get("order")), units.size(item, "elevation")
        if None not in (*key, elevation) and not _leaving(item):
            lowest[key] = min(lowest.get(key, (elevation, lid)), (elevation, lid))
    for ((building, _), (under, below)), ((other, _), (elevation, lid)) in pairwise(sorted(lowest.items())):
        if building == other and elevation < under:
            item, f = levels[lid]
            err(f, item, "order", f"{lid} has a higher `order` than {below} but a lower elevation ({item['elevation'][:60]}, "
                                  f"not {levels[below][0]['elevation'][:60]}): correct one of them")


def _systems(systems, err):
    """A system's `parent` is a system of the same domain, and parents never loop back."""
    for sid, (item, f) in systems.items():
        if item.get("parent") is not None:
            own, above = item.get("domain"), systems[item["parent"]][0].get("domain")
            if None not in (own, above) and own != above:
                err(f, item, "parent", f"{sid} is {own} but its parent {item['parent']} is {above}")
    loops(systems, err, "parent")


def _panels(panels, circuits, err):
    """`fed_from` never loops back, and the circuits of a panel take no more spaces than it has. A feeder breaker is not counted, nor
    a circuit to be demolished: what replaces it may already be written."""
    loops(panels, err, "fed_from")
    taken = Counter()
    for item, _ in circuits.values():
        if not _leaving(item):
            taken[item.get("panel")] += item.get("poles") or 1
    for pid, (item, f) in panels.items():
        spaces = item.get("spaces")
        if spaces is not None and spaces < taken[pid]:
            err(f, item, "spaces", f"{pid} has {spaces} spaces but its circuits take {taken[pid]} (a tandem slot counts as two)")


def loops(items, err, *keys):
    """Report each loop that the reference fields `keys`, each one id or a list, make among `items` (id -> (item, file)), on its smallest
    id."""
    named = {eid: {to: key for key in keys for on in [item.get(key)] for to in (on if isinstance(on, list) else [on]) if to in items}
             for eid, (item, _) in items.items()}
    for loop in links.circles(named):
        item, f = items[loop[0]]
        key = named[loop[0]][loop[1 % len(loop)]]
        shown = loop if len(loop) <= 8 else [*loop[:8], "..."]
        err(f, item, key, f"{loop[0]}.{key} loops back through " + " -> ".join([*shown, loop[0]]))


def _measurements(measurements, elements, err, kinds):
    """The newest readings of a field must agree with the adopted value, each within its own `tol`."""
    readings = defaultdict(list)  # (element id, field, dimension) -> [(date, value in SI, tolerance in SI, measurement id)]
    for mid, (item, f) in measurements.items():
        if found := _reading(mid, item, f, elements, err, kinds):
            of, *reading = found
            readings[of].append((*reading, mid))
    for (target, field, dim), found in readings.items():
        _, item, f = elements[target]
        hangs = field == "height" and "base" in item  # a maker's height includes the whole cord of a lamp
        said = item if field in item or hangs else furnishings.product(item, elements, field)
        adopted, newest = units.size(said, field, dim), max(on for on, *_ in found)
        for on, value, tol, mid in found:
            if on == newest and adopted is not None and abs(adopted - value) > tol:
                text = " ± ".join(measurements[mid][0][key][:40] for key in ("value", "tol"))
                by, change = ("", "update the element") if said is item else (
                    f" by its product {item['product']}", f"give the piece its own `{field}`, or another product when more than 1 cm off,")
                err(f, item, field, f"{target}.{field} is {said[field][:60]}{by} but the latest measurement {mid} reads "
                                    f"{text}: {change} or record why they differ in a newer measurement")


def _reading(mid, item, f, elements, err, kinds):
    """((element id, field, dimension), date, value, tolerance) of one measurement, or None after reporting what is wrong with it.

    `of` names `<element>.<field>`: a plain element and a declared single-valued quantity field; `value` and `tol` are quantities of
    that field's dimension."""
    if item.get("of") is None:
        return None
    m = OF.fullmatch(item["of"])
    if not m:
        return err(f, item, "of", f"{mid}.of must be <element id>.<field>, got {shown_value(item['of'])}")
    target, field = m.groups()
    if target not in elements:
        return err(f, item, "of", f"{mid}.of: no element {shown_id(target)}")
    kind = elements[target][0]
    fs = kinds[kind]["fields"].get(field, {})
    if "dim" not in fs or fs.get("many"):
        return err(f, item, "of", f"{mid}.of: {kind} has no single quantity field {shown_name(field)}")
    if None in (item.get("value"), item.get("tol")):
        return None
    try:
        value = units.to_si(item["value"], fs["dim"])
    except units.UnitError as e:
        return err(f, item, "value", f"{mid}: {e}")
    try:
        tol = units.delta_si(item["tol"], fs["dim"])
    except units.UnitError as e:
        return err(f, item, "tol", f"{mid}: {e}")
    if tol < 0:
        return err(f, item, "tol", f"{mid}.tol must not be negative")
    return ((target, field, fs["dim"]), item["on"], value, tol) if item.get("on") is not None else None
