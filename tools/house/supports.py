"""Supports: posts, beams, what each part of the structure stands `on`, and braces with their `ties` (docs/spec-supports.md "Supports").

A link says what carries what and the geometry where: a beam rests where it crosses what it is on, seen from above. Only contradictions are
refused, and nothing here says whether a support is strong enough. `show` also reads a spec that fails its checks."""

import math

from . import geometry, phase, roofs, slabs, units, walls
from .links import reach, turned

CARRIED = ("beams", "posts", "slabs", "walls", "roofs")
LINKS = {**dict.fromkeys(CARRIED, "on"), "braces": "ties"}  # the field that names what an element rests on or, a brace, is fastened to
MOST = 200  # beams in a row
NEAR_M = 0.05  # a joist in a hanger ends at the face of its beam, and both are read off a tape
TIED_M = 0.15  # a rod ends at a clevis, a board stands off its post on a block, a knee brace ends between two girders
LOOSE_M = 0.3  # or this far apart while the width of one of the two is not known
OFF_M = 0.15 + geometry.NOISE_M  # an underside and the top it rests on may be this far apart: such a gap is a defect to see, not a mistake
GAP_M = 0.01  # a gap that `show` names
POINT_M = 0.001  # the width of what has none yet
SIZES = {"posts": ("at", "top", "width", "depth"), "beams": ("path", "top", "width", "height"),
         "braces": ("path", "heights", "width", "depth")}
ACROSS = {"posts": ("width", "depth"), "beams": ("width",), "braces": ("width",)}
WORDS = {"clear_span": "clear span", "overhang": "overhang"}
SAID = {"length": "{:.2f} m long", **{key: f"longest {words} {{:.2f}} m" for key, words in WORDS.items()},  # what `derived` gives
        "free": "{:.2f} m above the ground", "angle": "rises at {:.0f} deg", "clear_height": "{:.2f} m clear under its middle"}


def section(item):
    """A post or a brace cut across, about its middle; a side that nobody measured is POINT_M."""
    return geometry.section(units.metres(item, "width") or POINT_M, units.metres(item, "depth") or POINT_M, item.get("shape"))


def _on(eid, elements, key="on"):
    """What carries an element, or with `ties` what a brace is fastened to, as far as that is there."""
    kind, item, *_ = elements[eid]
    return [to for to in item.get(key) or [] if to in elements] if LINKS.get(kind) == key else []


def _floor(item, elements):
    """The elevation of its level."""
    return units.metres(elements[item["level"]][1], "elevation") if item.get("level") is not None else None


def top_of(eid, elements):
    """The elevation of the top of what carries, None while it is not known or not the same all over."""
    kind, item, *_ = elements[eid]
    if kind == "slabs":
        top = slabs.heights(item)[1]
    else:
        top = None if "up_to" in item else units.metres(item, "height" if kind == "walls" else "top")
    return None if None in (top, floor := _floor(item, elements)) else float(top) + floor


def _foot(eid, elements):
    """The elevation at which a post begins: its `base`, or the top of what it stands on."""
    item, floor = elements[eid][1], _floor(elements[eid][1], elements)
    if "on" not in item:
        return None if None in (base := units.metres(item, "base"), floor) else base + floor
    tops = [top_of(on, elements) for on in _on(eid, elements)]
    return None if None in (tops or [None]) else max(tops)


def _heights(eid, elements, over=()):
    """(underside, top) as elevations, None for one that is not known or, of a post, while its foot is over its top; of a roof or a brace
    those over the convex pieces `over`."""
    kind, item, *_ = elements[eid]
    if kind == "braces":
        ends, floor, half = _slant(item), _floor(item, elements), (units.metres(item, "depth") or 0.0) / 2
        if not ends or floor is None:
            return None, None
        (*a, low), (*b, high) = ends
        half_wide, boxes = (units.metres(item, "width") or POINT_M) / 2, _boxes(over)
        crossed = _crossed(a, b, half_wide, boxes, NEAR_M) or _crossed(a, b, half_wide, boxes, TIED_M)
        found = [low + (high - low) * at / math.dist(a, b) + floor for stretch in crossed for at in stretch]
        return (min(found) - half, max(found) + half) if found else (None, None)
    if kind == "roofs":
        floor, up = _floor(item, elements), units.metres(item, "thickness") or roofs.DEEP_M
        found = [geometry.height(plane, p) for ring, plane in roofs.underside(item) for one in over for p in geometry.common(ring, one)]
        return (min(found) + floor, max(found) + up + floor) if found and floor is not None else (None, None)
    top = top_of(eid, elements)
    if kind == "posts":
        foot = _foot(eid, elements)
        return (None, None) if None not in (foot, top) and foot > top else (foot, top)
    if kind == "walls":
        return _floor(item, elements), top
    deep = units.metres(item, "height" if kind == "beams" else "thickness")
    return None if None in (top, deep) else top - deep, top


def _members(item):
    """The centreline of a beam or a brace, and of each beam beside it, as pairs of points; none while it has no usable `path`."""
    if item.get("path") is None or len(item["path"]) != 2:
        return []
    a, b = ((float(x), float(y)) for x, y in geometry.points(item["path"], 2, "polyline"))
    long, step = math.dist(a, b), units.metres(item, "spacing") or 0.0
    if long < POINT_M:
        return []
    dx, dy = (b[1] - a[1]) / long * step, (a[0] - b[0]) / long * step  # to the left as drawn
    return [((a[0] + dx * k, a[1] + dy * k), (b[0] + dx * k, b[1] + dy * k)) for k in range(min(item.get("count") or 1, MOST))]


def _slant(item):
    """The middle of a brace at its two ends, as (x, y, height above the floor of its level); nothing while one is not known."""
    line, heights = _members(item), item.get("heights") or []
    return [(*p, float(units.to_si(up, "length"))) for p, up in zip(*line, heights, strict=True)] if line and len(heights) == 2 else []


def _lean(item):
    """How far the square ends of a brace reach past its `path`, as seen from above."""
    if not (ends := _slant(item)):
        return 0.0
    return (units.metres(item, "depth") or 0.0) / 2 * abs(ends[1][2] - ends[0][2]) / math.dist(*ends)


def axes(eid, elements):
    """The axis of a post, upward, of each beam of a row, or of a brace, as pairs of points (x, y, elevation); none while its place is not
    known. Of a pile whose `base` nobody knows it is the part above the ground."""
    kind, item, *_ = elements[eid]
    if kind == "posts":
        low, high = _foot(eid, elements), top_of(eid, elements)
        low = ground_of(item, elements) if low is None and item.get("form") == "pile" else low
        if None in (low, high, item.get("at")) or high - low < POINT_M:
            return []
        at = tuple(map(float, geometry.point(item["at"])))
        return [((*at, low), (*at, high))]
    if kind == "braces":
        ends, floor = _slant(item), _floor(item, elements)
        return [tuple((x, y, z + floor) for x, y, z in ends)] if ends and floor is not None else []
    low, high = _heights(eid, elements)
    if None in (low, high) or ("spacing" in item and "count" not in item):
        return []
    return [tuple((*p, (low + high) / 2) for p in line) for line in _members(item)]


def _strip(a, b, half, past=0.0):
    """The ground under a beam from a to b, `past` metres longer at both ends."""
    ux, uy = ((q - p) / math.dist(a, b) for p, q in zip(a, b, strict=True))
    ends = (a, -past, 1), (b, past, 1), (b, past, -1), (a, -past, -1)
    return [(x + ux * along + uy * half * side, y + uy * along - ux * half * side) for (x, y), along, side in ends]


def _ground(eid, elements):
    """What an element covers seen from above, as convex pieces. None of one whose place is not known, nor of a row that nobody has counted;
    one whose width is not known is a line or a point."""
    kind, item, *_ = elements[eid]
    if kind in ("beams", "braces"):
        half, past = (units.metres(item, "width") or POINT_M) / 2, _lean(item) if kind == "braces" else 0.0
        return [] if "spacing" in item and "count" not in item else [_strip(a, b, half, past) for a, b in _members(item)]
    if kind == "posts" and item.get("at") is not None:
        return [geometry.positive(geometry.placed(section(item), item))]
    if kind == "walls" and None not in (item.get("path"), thick := units.metres(item, "thickness"), item.get("bulges", [])):
        return [ring for ring, *_ in walls.blocks(item, thick / 2, 1.0)]
    if kind == "roofs" and (under := roofs.underside(item)):
        return [ring for ring, _ in under]
    if kind in ("slabs", "roofs") and item.get("outline") is not None:
        holes = item.get("holes", [])
        return [] if holes is None or geometry.too_many(holes) else geometry.convex(geometry.room_rings(item))
    return []


def covers(eid, elements):
    """The same for whoever lays a load on it, and its underside and top as elevations, None where they are not known."""
    rings = _ground(eid, elements)
    return rings, *_heights(eid, elements, rings)


def _wide(eid, elements):
    """Whether it is known how wide an element is seen from above."""
    kind, item, *_ = elements[eid]
    return None not in map(item.get, ACROSS.get(kind, ()))


def _boxes(rings):
    return [(ring, *(f(p[k] for p in ring) for f in (min, max) for k in (0, 1))) for ring in rings]


def _meeting(ring, boxes, past=0.0):
    """Those of the pieces in `boxes` that may come within `past` metres of a ring."""
    (_, left, low, right, high), = _boxes([ring])
    return [other for other, x0, y0, x1, y1 in boxes if x0 <= right + past and left <= x1 + past and y0 <= high + past and low <= y1 + past]


def blocks(eid, elements):
    """A post, or each beam of a row, as blocks (plan polygon, underside, top) in metres above the floor of its level; none while a size is
    missing."""
    kind, item, *_ = elements[eid]
    low, high = _heights(eid, elements)
    if None in (low, high, *map(item.get, SIZES[kind])):
        return []
    floor = _floor(item, elements)
    return [(ring, low - floor, high - floor) for ring in _ground(eid, elements)]


def faces(eid, elements):
    """A brace as flat faces that look outward, each a ring of (x, y, height above the floor of its level), its ends cut square; none while
    a size is missing."""
    item = elements[eid][1]
    if None in map(item.get, SIZES["braces"]):
        return []
    ends = _slant(item)
    (ax, ay, low), (bx, by, high) = ends
    flat, long = math.dist((ax, ay), (bx, by)), math.dist(*ends)
    dx, dy, cos, sin = (bx - ax) / flat, (by - ay) / flat, flat / long, (high - low) / long
    return geometry.shell(*([(x - dy * across - dx * sin * up, y + dx * across - dy * sin * up, z + cos * up)
                             for across, up in section(item)] for x, y, z in ends))


def _crossed(a, b, half, boxes, past):
    """The stretches [from, to] in metres along the line from a to b where a strip `half` wide to each side, and `past` metres wider all
    round, crosses the pieces in `boxes`."""
    strip, long = _strip(a, b, half + past, past), math.dist(a, b)
    rings = [geometry.common(piece, strip) for piece in _meeting(strip, boxes)]
    along = [[((x - a[0]) * (b[0] - a[0]) + (y - a[1]) * (b[1] - a[1])) / long for x, y in ring] for ring in rings if ring]
    return [[min(max(at, 0.0), long) for at in (min(ring), max(ring))] for ring in along]


def _apart(stretches):
    """The same stretches sorted, those that touch as one."""
    apart = []
    for low, high in sorted(stretches):
        if apart and low - apart[-1][1] < GAP_M:
            apart[-1][1] = max(apart[-1][1], high)
        else:
            apart.append([low, high])
    return apart


def _rests(eid, elements, on):
    """For each beam of an element the stretches [from, to] in metres along it where it crosses what it is `on`, sorted and apart. None
    while the place or the width of one of them is not known."""
    if not all(_wide(to, elements) and _ground(to, elements) for to in on):
        return None
    found = [[] for _ in _members(elements[eid][1])]
    for own, _, *stretch in (one for to in on for one in crossings(eid, to, elements)):
        found[own].append(stretch)
    return list(map(_apart, found))


def crossings(eid, to, elements):
    """Where the beams of an element, or a brace, cross what it is on or tied to, seen from above: (which of its beams, which beam of that,
    from, to), the stretch in metres along the first, both counted from 0. All of a slab or a wall is number 0."""
    item, rings, out = elements[eid][1], _ground(to, elements), []
    boxes, half = _boxes(rings), (units.metres(item, "width") or POINT_M) / 2
    number = {id(ring): n if elements[to][0] in SIZES else 0 for n, ring in enumerate(rings)}
    for own, (a, b) in enumerate(_members(item)):
        for past in (0.0, _reach(eid, to, elements)):
            found = {}
            for ring in _meeting(_strip(a, b, half + past, past), boxes):
                found.setdefault(number[id(ring)], []).extend(_crossed(a, b, half, _boxes([ring]), past))
            if any(found.values()):
                break
        out += [(own, other, *stretch) for other, stretches in sorted(found.items()) for stretch in _apart(stretches)]
    return out


def _reach(eid, on, elements):
    """How far apart an element and what carries it, or what a brace ties, may be on the plan."""
    return LOOSE_M if not (_wide(eid, elements) and _wide(on, elements)) else TIED_M if elements[eid][0] == "braces" else NEAR_M


def _close(one, two, past):
    """Whether two convex pieces are at most `past` metres apart on the plan."""
    return any(geometry.near([*a, a[0]], b, past) for a, b in ((one, two), (two, one)))


def _near(eid, to, elements, past):
    """Whether two elements are at most `past` metres apart on the plan; None while the place of one of them is not known."""
    own, other = _ground(eid, elements), _boxes(_ground(to, elements))
    return any(_close(one, two, past) for one in own for two in _meeting(one, other, past)) if own and other else None


def _one_building(eid, to, elements):
    """Whether both are in one building, as far as is known: each may be drawn in a frame of its own."""
    levels = [elements[e][1].get("level") for e in (eid, to)]
    return None not in levels and len({elements[level][1].get("building") for level in levels}) == 1


def may_meet(eid, to, elements):
    """Whether two elements of one building are near enough on the plan for a link, or the place of one of them is not known."""
    return _one_building(eid, to, elements) and _near(eid, to, elements, LOOSE_M) is not False


def met(eid, to, elements):
    """Which beams of a row, counted from 0, a post stands on or a brace comes near on the plan: of a post those under it, or, when none is,
    those as near as a link may be. All else is number 0."""
    (own,), rings = _ground(eid, elements), list(enumerate(_ground(to, elements)))
    under = [n for n, ring in rings if geometry.common(own, ring)] if elements[eid][0] == "posts" else []
    return under or [n for n, ring in rings if _close(own, ring, _reach(eid, to, elements))]


def _held(long, rests):
    """Whether a beam lies on two places, or on one that is as long as half of it: on less it needs something else to stay up."""
    return len(rests) > 1 or any(high - low >= long / 2 for low, high in rests)


def _clear(long, rests):
    """The clear stretches of a beam as (which figure it counts for, from, to)."""
    between = [("clear_span", one[1], two[0]) for one, two in zip(rests, rests[1:], strict=False)]
    return [("overhang", 0.0, rests[0][0]), *between, ("overhang", rests[-1][1], long)]


def _long(eid, elements):
    return math.dist(*_members(elements[eid][1])[0])


def ground_of(item, elements):
    """The elevation of the ground beside a post."""
    return None if None in (ground := units.metres(item, "ground"), floor := _floor(item, elements)) else ground + floor


def _stood_on(eid, middle, elements):
    """The elevation that the room under the middle of a brace, (x, y, elevation), is counted from: the highest of the ground beside the
    posts it ties, their feet and the slabs it ties. None while that is not known, or a higher slab lies or may lie under the middle."""
    *at, high = middle
    ties, (kind, item, *_) = _on(eid, elements, "ties"), elements[eid]
    posts = [to for to in ties if elements[to][0] == "posts"]
    grounds = [ground_of(elements[to][1], elements) for to in posts]
    if None in grounds:
        return None
    # a footing lies in the ground, so that alone it says nothing
    tops = [top_of(to, elements) for to in ties if elements[to][0] == "slabs" and (grounds or elements[to][1].get("form") != "footing")]
    found = [*grounds, *(top for top in (*tops, *(_foot(to, elements) for to in posts)) if top is not None and top < high)]
    building = elements[item["level"]][1].get("building")
    for to, (kind, slab, *_) in elements.items() if found else ():
        if kind != "slabs" or slab.get("form") == "footing" or elements[slab["level"]][1].get("building") != building:
            continue
        if phase.meets(phase.status(item, elements), phase.status(slab, elements)) and max(found) + GAP_M < top_of(to, elements) < high:
            if not (rings := _ground(to, elements)) or any(geometry.within(at, ring) for ring in rings):
                return None
    return max(found, default=None)


def derived(eid, elements):
    """What is known in metres of the `length` of a post, a beam or a brace, of how much of a post is `free` above the ground, and of the
    longest `clear_span` and `overhang` of a beam; these two only while all of a row is held up. Of a brace also its `angle` to the
    horizontal in degrees, and the `clear_height` under its middle."""
    kind, item, *_ = elements[eid]
    found = {}
    if kind == "beams" and _members(item):
        found["length"] = long = _long(eid, elements)
        rests = _rests(eid, elements, _on(eid, elements))
        if rests and all(_held(long, one) for one in rests):
            for key, low, high in (stretch for one in rests for stretch in _clear(long, one)):
                found[key] = max(found.get(key, 0.0), high - low)
    elif kind == "posts" and (top := top_of(eid, elements)) is not None:
        foot, ground = _foot(eid, elements), ground_of(item, elements)
        found = {} if foot is None else {"length": top - foot}
        if ground is not None:
            found["free"] = max(top - max(at for at in (foot, ground) if at is not None), 0.0)
    elif kind == "braces" and (ends := _slant(item)):
        (*a, low), (*b, high) = ends
        long, flat, rise = math.dist(*ends), math.dist(a, b), abs(high - low)
        found = {"length": long, "angle": math.degrees(math.atan2(rise, flat))}
        if None not in (deep := units.metres(item, "depth"), floor := _floor(item, elements)):
            *at, middle = ((p + q) / 2 for p, q in zip(*ends, strict=True))
            # straight down from the middle it ends at its underside, or when steep at its lower end
            under = middle + floor - long / 2 * min(deep / flat, long / max(rise, POINT_M))
            if (stood := _stood_on(eid, (*at, middle + floor), elements)) is not None:
                found["clear_height"] = max(under - stood, 0.0)
    return {k: round(v, 9) + 0.0 for k, v in found.items()}


def unmeasured(kind, item):
    """The fields without which nobody can say where a post, a beam or a brace is, how large, how many or what it is on or tied to."""
    rest = {"beams": ["on", *(["count"] if "spacing" in item else [])],
            "posts": ["base"] if item.get("form") == "pile" else [] if "base" in item else ["on"], "braces": ["ties"]}
    return [k for k in (*SIZES.get(kind, ()), *rest.get(kind, ())) if k not in item]


def gap(eid, on, elements, number=None):
    """How far an element is clear of what carries it, or a brace of what it ties, in metres: above its top, or negative below its
    underside. 0 while they touch or a height is not known. With a `number`, of that beam of a row alone."""
    over = [_ground(e, elements) if elements[eid][0] in ("roofs", "braces") else () for e in (on, eid)]
    over[0] = over[0] if number is None else over[0][number:number + 1]
    (low, high), (under, top) = _heights(eid, elements, over[0]), _heights(on, elements, over[1])
    if None not in (low, top) and low > top:
        return low - top
    return high - under if None not in (high, under) and high < under else 0.0


def _off(eid, on, elements):
    """The `gap` where it is too large for a link, else 0."""
    apart, kind = gap(eid, on, elements), elements[eid][0]
    # a wall may go down farther than the floor of its level, to its footing or past the foot of a brace
    deeper = elements[on][0] == "walls" if kind == "braces" else kind == "walls" and elements[on][1].get("form") == "footing"
    return 0.0 if abs(apart) <= OFF_M or deeper and (apart < 0) == (kind == "braces") else apart


def lies_on(eid, on, elements):
    """Whether a post or a beam begins at the top of what carries it or above, and not beside it; None while a height is not known."""
    low, top = _heights(eid, elements)[0], top_of(on, elements)
    return None if None in (low, top) else low > top - GAP_M


def may_hold(eid, part, elements):
    """Whether an element is where it can carry or tie a part of its building, on the plan and in height, and does not just lie on it."""
    if lies_on(eid, part, elements) or not _one_building(eid, part, elements):
        return False
    one, two = sorted((eid, part), key=lambda e: elements[e][0] not in ("braces", "roofs"))  # it is as high as where it meets the other
    return not _off(one, two, elements) and bool(_near(one, two, elements, _reach(one, two, elements)))


def _right_under(lower, upper, elements):
    """Whether a post or a beam ends at the underside of a beam of its building, and is under more than 1 cm of it on the plan."""
    item, (low, high), top = elements[upper][1], _heights(upper, elements), top_of(lower, elements)
    # one that reaches past the middle of a thin beam is beside it
    if None in (low, top) or not -NEAR_M <= top - low <= min(NEAR_M, (high - low) / 2) or not _one_building(lower, upper, elements):
        return False
    half, boxes = max((units.metres(item, "width") or 0.0) / 2, GAP_M + POINT_M), _boxes(_ground(lower, elements))
    return phase.meets(phase.status(item, elements), phase.status(elements[lower][1], elements)) and any(
        _crossed(a, b, half, boxes, -GAP_M) for a, b in _members(item))


def unlinked(eid, elements, below=False):
    """The beams right over a post or a beam, or the posts and beams right `below` a beam, where no `on` leads from the one to the other."""
    own, other = (("beams",), ("posts", "beams")) if below else (("posts", "beams"), ("beams",))
    near = [to for to, (kind, *_) in elements.items() if elements[eid][0] in own and kind in other and to != eid
            and _right_under(*((to, eid) if below else (eid, to)), elements)]
    down = {e: _on(e, elements) for e in elements} if near else {}
    return [to for to in near if to not in reach(down, eid) and eid not in reach(down, to)]  # what hangs from a beam is `on` it


def _forgotten(eid, elements):
    return [f"right under {to}, whose `on` does not name it: add it there if it carries that" for to in unlinked(eid, elements)]


def may_lie_on(eid, part, elements):
    """Whether a slab, a wall or a roof is over a part of its building and near enough in height to lie on it."""
    boxes = _boxes(_ground(part, elements)) if _one_building(eid, part, elements) else []
    over = any(geometry.common(one, two) for one in _ground(eid, elements) for two in _meeting(one, boxes))
    return over and not _off(eid, part, elements) and (elements[eid][0] == "roofs" or bool(lies_on(eid, part, elements)))


def _ends(eid, elements):
    """Whether the way down stops there for a reason: on the ground, in it, or at a brace, which nothing carries."""
    kind, item, *_ = elements[eid]
    return kind not in CARRIED or item.get("form") in {"slabs": ("ground", "footing"), "posts": ("pile",)}.get(kind, ())


def lines(eid, elements):
    """What `show` adds about the way down from an element, what it carries, the braces tied to it, and what is not measured."""
    kind, item, *_ = elements[eid]
    down = {e: _on(e, elements) for e in elements}
    up, known, out, count = turned(down), derived(eid, elements), [], len(_members(item)) if kind == "beams" else 1
    figures = ", ".join(words.format(known[k]) for k, words in SAID.items() if k in known)
    out += [f"{count} of them, each {figures}" if count > 1 else figures] if figures else []
    out += _loose(eid, elements) + _forgotten(eid, elements)
    out += [f"right over {', '.join(below)}, which its `on` does not name: add each that carries this"] if (
        below := unlinked(eid, elements, below=True)) else []
    out += [f"{abs(apart):.2f} m {'above' if apart > 0 else 'below'} {on}, which carries it" for on in down[eid]
            if abs(apart := gap(eid, on, elements)) > GAP_M]
    way = reach(down, eid)[1:]
    out += _through("rests on: ", down, eid)
    loose = [e for e in (eid, *way) if not down[e] and not _ends(e, elements)]
    if loose and (way or up.get(eid) or kind in SIZES):
        out.append(f"nothing says what carries {', '.join(loose)}")
    out += _through("carries: ", up, eid)
    out += [f"without it {_without(e, eid, elements)}" for e in up.get(eid, [])]
    tied = sorted(e for e in elements if eid in _on(e, elements, "ties"))
    out += [f"braces tied to it: {', '.join(tied)}"] if tied else []
    missing = unmeasured(kind, item)
    return out + ([f"not measured: {', '.join(missing)}"] if missing else [])


def _through(word, links, eid):
    """What is linked to an element for certain, and what the links lead to from there: which of several supports takes the load of
    something further up, or a part of it, they do not say."""
    near, found = links.get(eid, []), reach(links, eid)[1:]
    right, far = (", ".join(e for e in found if (e in near) == wanted) for wanted in (True, False))
    return [word + right + (f"; and through that maybe: {far}" if far else "")] if found else []


def unheld(eid, elements):
    """What leaves it open whether a post or a beam stands: too little under it, or nothing that carries it."""
    return _loose(eid, elements) + ([] if _on(eid, elements) or _ends(eid, elements) else [f"nothing says what carries {eid}"])


def doubts(eid, elements):
    """The same, a beam right over it that does not name it, and what nobody measured of a post, a beam or a brace."""
    kind, item, *_ = elements[eid]
    if kind not in SIZES:
        return []
    missing = unmeasured(kind, item)
    return unheld(eid, elements) + _forgotten(eid, elements) + ([f"not measured: {', '.join(missing)}"] if missing else [])


def _loose(eid, elements):
    on = _on(eid, elements)
    rests = _rests(eid, elements, on) or [] if elements[eid][0] == "beams" and on else []
    loose = sum(not _held(_long(eid, elements), one) for one in rests)
    return [f"{f'{loose} of {len(rests)} rest' if len(rests) > 1 else 'rests'} on fewer than two places of what it is on"] if loose else []


def _without(eid, gone, elements):
    """What becomes of an element without one of the things that carry it."""
    on = _on(eid, elements)
    left = [to for to in on if to != gone]
    if not left:
        return f"nothing carries {eid}"
    before, after = (_rests(eid, elements, some) if elements[eid][0] == "beams" else None for some in (on, left))
    if not before:
        return f"{eid} is left on {', '.join(left)}"
    long = _long(eid, elements)
    if fallen := sum(one != other and not _held(long, other) for one, other in zip(before, after, strict=True)):
        return f"{f'{fallen} of the {len(before)} {eid} rest' if len(before) > 1 else f'{eid} rests'} on fewer than two places"
    longer = {}
    for one, other in zip(before, after, strict=True):
        for key, low, high in {*_clear(long, other)} - {*_clear(long, one)} if other else ():
            longer[key] = max(longer.get(key, 0.0), high - low)
    said = [f"{'an' if key == 'overhang' else 'a'} {words} of {longer[key]:.2f} m there" for key, words in WORDS.items() if key in longer]
    return f"{eid} has {' and '.join(said)}" if said else f"{eid} rests on the others as before"


def _touches(eid, on, key, elements, err):
    """What carries an element, or is tied by a brace, is under it or beside it: near it on the plan, and at its height."""
    kind, item, f = elements[eid]
    if not _one_building(eid, on, elements):
        return
    if _near(eid, on, elements, _reach(eid, on, elements)) is False:
        err(f, item, key, f"{eid}.{key}: {on} is nowhere near it on the plan: correct where one of them is, or name what is there")
    elif apart := _off(eid, on, elements):
        where = "below" if apart > 0 else "above"
        err(f, item, key, f"{eid}.{key}: {on} is {abs(apart):.2f} m {where} it: correct a height, or name what is between them")


def _straight(eid, kind, item, f, err):
    if item.get("path") is not None and not _members(item):
        corner = f"goes round a corner: a {kind[:-1]} is straight, so write one for each piece"
        err(f, item, "path", f"{eid}.path {corner if len(item['path']) > 2 else 'is less than 1 mm long'}")


def _beam(eid, item, f, elements, err):
    if "count" in item and "spacing" not in item:
        err(f, item, "count", f"{eid}.count goes with a `spacing`: how far each beam is from the next")
    width, spacing = units.size(item, "width"), units.size(item, "spacing")
    if None not in (width, spacing) and spacing < width:
        err(f, item, "spacing", f"{eid}.spacing is less than its `width`: it counts from the middle of one beam to that of the next")
    on, many = _on(eid, elements), len(_members(item))
    if many > 1 and all(_one_building(eid, to, elements) for to in on):
        other_way = {**elements, eid: ("beams", {**item, "path": item["path"][::-1]}, f)}
        off, other = (sum(not one for one in _rests(eid, some, on) or []) for some in (elements, other_way))
        if off - other > many / 2:  # else what carries the row may be half written down, or its `spacing` rounded
            err(f, item, "path", f"{eid}: {off} of its {many} beams are over nothing that it is `on`, and turned round only {other}: "
                                 "reverse its `path`")


def _post(eid, item, f, elements, err):
    if "on" in item and "base" in item:
        err(f, item, "base", f"{eid} has both `on` and `base`: it begins at the top of what it stands on")
    elif None not in (foot := _foot(eid, elements), top := top_of(eid, elements)) and top - foot < POINT_M:
        err(f, item, "top", f"{eid}.top is not above {'what it stands on' if 'on' in item else 'its `base`'}")


def check(elements, err):
    """What a link names is where the element is, and the sizes of a post, a beam or a brace do not exclude each other. Links that
    loop back are reported by the caller."""
    for eid, (kind, item, f) in elements.items():
        key = LINKS.get(kind)
        for to in item.get(key) or []:
            if to != eid:
                _touches(eid, to, key, elements, err)
            elif key == "ties":  # an `on` that loops back is reported by the caller
                err(f, item, key, f"{eid}.{key} names itself: name what it is fastened to")
        if kind in ("beams", "braces"):
            _straight(eid, kind, item, f, err)
        if kind == "braces" and item.get("heights") is not None and len(item["heights"]) != 2:
            err(f, item, "heights", f"{eid}.heights needs two, one for each end of its `path`")
        if kind == "beams":
            _beam(eid, item, f, elements, err)
        if kind == "posts":
            _post(eid, item, f, elements, err)
