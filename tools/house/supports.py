"""Supports: posts, beams and what each part of the structure stands `on` (docs/spec-format.md "Supports").

A link says what carries what and the geometry where: a beam rests where it crosses what it is on, seen from above. Only contradictions are
refused, and nothing here says whether a support is strong enough. `show` also reads a spec that fails its checks."""

import math

from . import furnishings, geometry, roofs, slabs, units, walls
from .links import reach, turned
from .redact import shown_id

CARRIERS = ("beams", "posts", "slabs", "walls")
CARRIED = (*CARRIERS, "roofs")
MOST = 200  # beams in a row
NEAR_M = 0.05  # a joist in a hanger ends at the face of its beam, and both are read off a tape
LOOSE_M = 0.3  # or this far apart while the width of one of the two is not known
OFF_M = 0.15 + geometry.NOISE_M  # an underside and the top it rests on may be this far apart: such a gap is a defect to see, not a mistake
GAP_M = 0.01  # a gap that `show` names
POINT_M = 0.001  # the width of what has none yet
SIZES = {"beams": ("path", "top", "width", "height"), "posts": ("at", "top", "width", "depth")}
ACROSS = {"beams": ("width",), "posts": ("width", "depth")}
WORDS = {"clear_span": "clear span", "overhang": "overhang"}


def _size(item, key):
    found = units.size(item, key)
    return None if found is None else float(found)


def _on(eid, elements):
    """What carries an element, as far as that is there and can."""
    kind, item, *_ = elements[eid]
    named = item.get("on") if kind in CARRIED else None
    return [to for to in named if isinstance(to, str) and elements.get(to, (None,))[0] in CARRIERS] if isinstance(named, list) else []


def _floor(item, elements):
    """The elevation of its level."""
    return _size(elements[item["level"]][1], "elevation") if item.get("level") is not None else None


def _top(eid, elements):
    """The elevation of the top of what carries, None while it is not known or not the same all over."""
    kind, item, *_ = elements[eid]
    if kind == "slabs":
        top = slabs.heights(item)[1]
    else:
        top = None if "up_to" in item else _size(item, "height" if kind == "walls" else "top")
    return None if None in (top, floor := _floor(item, elements)) else float(top) + floor


def _foot(eid, elements):
    """The elevation at which a post begins: its `base`, or the top of what it stands on."""
    item, floor = elements[eid][1], _floor(elements[eid][1], elements)
    if "on" not in item:
        return None if None in (base := _size(item, "base"), floor) else base + floor
    tops = [_top(on, elements) for on in _on(eid, elements)]
    return None if None in (tops or [None]) else max(tops)


def _heights(eid, elements, over=()):
    """(underside, top) as elevations, None for one that is not known; of a roof, those over the convex pieces of ground `over`."""
    kind, item, *_ = elements[eid]
    if kind == "roofs":
        floor, up = _floor(item, elements), _size(item, "thickness") or roofs.DEEP_M
        found = [geometry.height(plane, p) for ring, plane in roofs.underside(item) for one in over for p in geometry.common(ring, one)]
        return (min(found) + floor, max(found) + up + floor) if found and floor is not None else (None, None)
    top = _top(eid, elements)
    if kind == "posts":
        return _foot(eid, elements), top
    if kind == "walls":
        return _floor(item, elements), top
    deep = _size(item, "height" if kind == "beams" else "thickness")
    return None if None in (top, deep) else top - deep, top


def _members(item):
    """The centreline of a beam and of each one beside it, as pairs of points; none while it has no usable `path`."""
    if item.get("path") is None or len(item["path"]) != 2:
        return []
    a, b = ((float(x), float(y)) for x, y in geometry.points(item["path"], 2, "polyline"))
    long, step = math.dist(a, b), _size(item, "spacing") or 0.0
    if long < POINT_M:
        return []
    dx, dy = (b[1] - a[1]) / long * step, (a[0] - b[0]) / long * step  # to the left as drawn
    return [((a[0] + dx * k, a[1] + dy * k), (b[0] + dx * k, b[1] + dy * k)) for k in range(min(item.get("count") or 1, MOST))]


def _strip(a, b, half, past=0.0):
    """The ground under a beam from a to b, `past` metres longer at both ends."""
    ux, uy = ((q - p) / math.dist(a, b) for p, q in zip(a, b, strict=True))
    ends = (a, -past, 1), (b, past, 1), (b, past, -1), (a, -past, -1)
    return [(x + ux * along + uy * half * side, y + uy * along - ux * half * side) for (x, y), along, side in ends]


def _ground(eid, elements):
    """What an element covers seen from above, as convex pieces. None of one whose place is not known, nor of a row that nobody has counted;
    one whose width is not known is a line or a point."""
    kind, item, *_ = elements[eid]
    if kind == "beams":
        half = (_size(item, "width") or POINT_M) / 2
        return [] if "spacing" in item and "count" not in item else [_strip(a, b, half) for a, b in _members(item)]
    if kind == "posts" and item.get("at") is not None:
        known = {k: item[k] for k in ("at", "width", "depth", "shape", "rotation") if item.get(k) is not None}
        return [geometry.positive(furnishings.footprint({"width": f"{POINT_M} m", "depth": f"{POINT_M} m", **known}, elements))]
    if kind == "walls" and None not in (item.get("path"), thick := _size(item, "thickness"), item.get("bulges", [])):
        return [ring for ring, *_ in walls.blocks(item, thick / 2, 1.0)]
    if kind == "roofs" and (under := roofs.underside(item)):
        return [ring for ring, _ in under]
    if kind in ("slabs", "roofs") and item.get("outline") is not None:
        holes = item.get("holes", [])
        return [] if holes is None or geometry.too_many(holes) else geometry.convex(geometry.room_rings(item))
    return []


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


def _rests(eid, elements, on):
    """For each beam of an element the stretches [from, to] in metres along it where it crosses what it is `on`, sorted and apart. None
    while the place or the width of one of them is not known."""
    item, out = elements[eid][1], []
    grounds = [_boxes(_ground(to, elements)) if _wide(to, elements) else [] for to in on]
    if not all(grounds):
        return None
    for a, b in _members(item):
        long, half, found = math.dist(a, b), (_size(item, "width") or POINT_M) / 2, []

        def crossed(boxes, wider, a=a, b=b, long=long, half=half):
            strip = _strip(a, b, half + wider, wider)
            rings = [geometry.common(piece, strip) for piece in _meeting(strip, boxes)]
            along = [[((x - a[0]) * (b[0] - a[0]) + (y - a[1]) * (b[1] - a[1])) / long for x, y in ring] for ring in rings if ring]
            return [[min(max(at, 0.0), long) for at in (min(ring), max(ring))] for ring in along]

        for boxes in grounds:
            found += crossed(boxes, 0.0) or crossed(boxes, NEAR_M)
        apart = []
        for low, high in sorted(found):
            if apart and low - apart[-1][1] < GAP_M:
                apart[-1][1] = max(apart[-1][1], high)
            else:
                apart.append([low, high])
        out.append(apart)
    return out


def _held(long, rests):
    """Whether a beam lies on two places, or on one that is as long as half of it: on less it needs something else to stay up."""
    return len(rests) > 1 or any(high - low >= long / 2 for low, high in rests)


def _clear(long, rests):
    """The clear stretches of a beam as (which figure it counts for, from, to)."""
    between = [("clear_span", one[1], two[0]) for one, two in zip(rests, rests[1:], strict=False)]
    return [("overhang", 0.0, rests[0][0]), *between, ("overhang", rests[-1][1], long)]


def _long(eid, elements):
    return math.dist(*_members(elements[eid][1])[0])


def derived(eid, elements):
    """What is known in metres of the `length` of a post or a beam, of how much of a post is `free` above the ground, and of the longest
    `clear_span` and `overhang` of a beam; these two only while all of a row is held up."""
    kind, item, *_ = elements[eid]
    found = {}
    if kind == "beams" and _members(item):
        found["length"] = long = _long(eid, elements)
        rests = _rests(eid, elements, _on(eid, elements))
        if rests and all(_held(long, one) for one in rests):
            for key, low, high in (stretch for one in rests for stretch in _clear(long, one)):
                found[key] = max(found.get(key, 0.0), high - low)
    elif kind == "posts" and (top := _top(eid, elements)) is not None:
        foot, ground = _foot(eid, elements), _size(item, "ground")
        found = {} if foot is None else {"length": top - foot}
        if ground is not None:
            found["free"] = max(top - max(at for at in (foot, ground + _floor(item, elements)) if at is not None), 0.0)
    return {k: round(v, 9) + 0.0 for k, v in found.items()}


def unmeasured(kind, item):
    """The fields without which nobody can say where a post or a beam is, how large, how many or what it stands on."""
    rest = {"beams": ["on", *(["count"] if "spacing" in item else [])],
            "posts": ["base"] if item.get("form") == "pile" else [] if "base" in item else ["on"]}
    return [k for k in (*SIZES.get(kind, ()), *rest.get(kind, ())) if k not in item]


def _gap(eid, on, elements):
    """How far an element is clear of what carries it, in metres: above its top, or negative below its underside. 0 while they touch or a
    height is not known."""
    low, high = _heights(eid, elements, _ground(on, elements) if elements[eid][0] == "roofs" else ())
    under, top = _heights(on, elements)
    if None not in (low, top) and low > top:
        return low - top
    return high - under if None not in (high, under) and high < under else 0.0


def _ends(eid, elements):
    """Whether the way down stops there for a reason: on the ground, or in it."""
    kind, item, *_ = elements[eid]
    return item.get("form") in {"slabs": ("ground", "footing"), "posts": ("pile",)}.get(kind, ())


def lines(eid, elements):
    """What `show` adds about the way down from an element, what it carries, and what is not measured."""
    kind, item, *_ = elements[eid]
    if kind not in CARRIED:
        return []
    try:
        down = {e: _on(e, elements) for e in elements}
        up, known, out, count = turned(down), derived(eid, elements), [], len(_members(item)) if kind == "beams" else 1
        figures = [f"{f'{count} of them, each ' if count > 1 else ''}{known['length']:.2f} m long"] if "length" in known else []
        figures += [f"longest {words} {known[k]:.2f} m" for k, words in WORDS.items() if k in known]
        figures += [f"{known['free']:.2f} m above the ground"] if "free" in known else []
        out += [", ".join(figures)] if figures else []
        if kind == "beams" and down[eid] and (rests := _rests(eid, elements, down[eid])):
            out += _loose(count, sum(not _held(known["length"], one) for one in rests))
        out += [f"{abs(gap):.2f} m {'above' if gap > 0 else 'below'} {on}, which carries it" for on in down[eid]
                if abs(gap := _gap(eid, on, elements)) > GAP_M]
        way = reach(down, eid)[1:]
        out += [f"comes down through: {', '.join(way)}"] if way else []
        loose = [e for e in (eid, *way) if not down[e] and not _ends(e, elements)]
        if loose and (way or up.get(eid) or kind in SIZES):
            out.append(f"nothing says what carries {', '.join(loose)}")
        if up.get(eid):
            out.append(f"carries: {', '.join(reach(up, eid)[1:])}")
        out += [f"without it {_without(e, eid, elements)}" for e in up.get(eid, [])]
        missing = unmeasured(kind, item)
        return out + ([f"not measured: {', '.join(missing)}"] if missing else [])
    except (LookupError, TypeError, ValueError, ArithmeticError):  # `check` reports it
        return []


def doubts(eid, elements):
    """What leaves it open whether a post or a beam stands: too little under it, nothing that carries it, or a size nobody measured."""
    kind, item, *_ = elements[eid]
    if kind not in SIZES:
        return []
    on, missing = _on(eid, elements), unmeasured(kind, item)
    rests = _rests(eid, elements, on) if kind == "beams" and on else None
    out = _loose(len(rests), sum(not _held(_long(eid, elements), one) for one in rests)) if rests else []
    out += [] if on or _ends(eid, elements) else [f"nothing says what carries {eid}"]
    return out + ([f"not measured: {', '.join(missing)}"] if missing else [])


def _loose(count, loose):
    return [f"{f'{loose} of {count} rest' if count > 1 else 'rests'} on fewer than two places of what it is on"] if loose else []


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


def _touches(eid, on, elements, err):
    """What carries an element is under it or beside it: near it on the plan, and at its height."""
    kind, item, f = elements[eid]
    levels = [elements[e][1].get("level") for e in (eid, on)]
    if None in levels or len({elements[level][1].get("building") for level in levels}) > 1:  # each may be drawn in a frame of its own
        return
    past = NEAR_M if _wide(eid, elements) and _wide(on, elements) else LOOSE_M
    own, other = _ground(eid, elements), _boxes(_ground(on, elements))
    pairs = ((one, two) for one in own for two in _meeting(one, other, past))
    if own and other and not any(geometry.near([*a, a[0]], b, past) for pair in pairs for a, b in (pair, pair[::-1])):
        err(f, item, "on", f"{eid}.on: {on} is nowhere near it on the plan: correct where one of them is, or name what is there")
    elif abs(gap := _gap(eid, on, elements)) > OFF_M and not (kind == "walls" and gap > 0 and elements[on][1].get("form") == "footing"):
        where = "below" if gap > 0 else "above"
        err(f, item, "on", f"{eid}.on: {on} is {abs(gap):.2f} m {where} it: correct a height, or name what is between them")


def _beam(eid, item, f, err):
    if item.get("path") is not None and not _members(item):
        why = "goes round a corner: a beam is straight, so write one for each piece" if len(item["path"]) > 2 else "is less than 1 mm long"
        err(f, item, "path", f"{eid}.path {why}")
    if "count" in item and "spacing" not in item:
        err(f, item, "count", f"{eid}.count goes with a `spacing`: how far each beam is from the next")
    width, spacing = units.size(item, "width"), units.size(item, "spacing")
    if None not in (width, spacing) and spacing < width:
        err(f, item, "spacing", f"{eid}.spacing is less than its `width`: it counts from the middle of one beam to that of the next")


def _post(eid, item, f, elements, err):
    if "on" in item and "base" in item:
        err(f, item, "base", f"{eid} has both `on` and `base`: it begins at the top of what it stands on")
    elif None not in (foot := _foot(eid, elements), top := _top(eid, elements)) and top - foot < POINT_M:
        err(f, item, "top", f"{eid}.top is not above {'what it stands on' if 'on' in item else 'its `base`'}")


def check(elements, err):
    """What a link names can carry something and is where the element is, and the sizes of a post or a beam do not exclude each other. Links
    that loop back are reported by the caller."""
    for eid, (kind, item, f) in elements.items():
        carriers = _on(eid, elements)
        for to in (item.get("on") or []) if kind in CARRIED else []:
            if to in carriers:
                _touches(eid, to, elements, err)
            else:
                err(f, item, "on", f"{eid}.on: {shown_id(to)} carries nothing: name a beam, a post, a slab or a wall")
        if kind == "beams":
            _beam(eid, item, f, err)
        if kind == "posts":
            _post(eid, item, f, elements, err)
