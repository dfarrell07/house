"""Ceilings: what hangs over a room, flat or sloped, and the volume under it (docs/spec-format.md "Ceilings").

A ceiling is the underside of a roof (`roofs`) over all of its room, or over an `outline` of its own: `height` is what a roof calls its
`eaves` and `high` its `ridge`. Where two ceilings of a room lie over each other, as a soffit under the whole, the lower one counts."""

import math

from . import geometry, phase, roofs, units

KNOWN = 0.9  # of a floor with a known height over it gives its volume: an outline may follow the walls or, like the room's, their middle
WORDS = {"height": "eaves", "high": "ridge"}  # a ceiling's field and the roof's


def as_roof(item, room):
    """The ceiling as the element that `roofs` reads."""
    roof = {WORDS.get(k, k): item[k] for k in ("form", "outline", "low_side", "height", "high", "pitch", "thickness") if k in item}
    return {"outline": room["outline"], **roof} if "outline" in room else roof


def _rings(item, room):
    """Its outline and its holes: those of the room when it says neither."""
    outline = as_roof(item, room)["outline"]
    return [geometry.points(outline, 3, "polygon"), *geometry.room_holes(item if item.keys() & {"outline", "holes"} else room)]


def surface(item, room):
    """The underside as (convex ground, its height there: see `geometry.height`); none while it is not known or does not fit."""
    planes = list(dict.fromkeys(plane for _, plane in roofs.underside(as_roof(item, room))))
    return [found for ground in geometry.convex(_rings(item, room)) for found in geometry.lowest(ground, planes)] if planes else []


def blocks(item, room, thin):
    """The ceiling as blocks (convex ground, underside, top), `thin` metres thick when nobody has measured that."""
    thickness = float(units.size(item, "thickness") or thin)
    return [(ground, low, geometry.lifted(low, thickness * math.hypot(1.0, *(low[1:] if isinstance(low, tuple) else ()))))
            for ground, low in surface(item, room)]


def unmeasured(item, room):
    """The fields without which it has no solid (only a face, for want of a `thickness` alone)."""
    ours = {roof: own for own, roof in WORDS.items()}
    return [ours.get(k, k) for k in roofs.unmeasured(as_roof(item, room))]


def derived(item, room):
    """What is known of `pitch` (deg), `lowest` and `highest` (the underside, metres above the floor) and `area` (m2 along the slopes)."""
    found = roofs.derived(as_roof(item, room))
    if not found:
        return {}
    rings, heights = _rings(item, room), [geometry.height(plane, p) for ground, plane in surface(item, room) for p in ground]
    out = {"pitch": found["pitch"], "area": found["area"] * float(geometry.net_area(rings) / geometry.area(rings[0]))}
    return {k: round(v, 9) + 0.0 for k, v in (out | ({"lowest": min(heights), "highest": max(heights)} if heights else {})).items()}


def of(rid, elements, own):
    """The ceilings of a room that are in the house together with something of status `own`."""
    return [item for kind, item, *_ in elements.values()
            if kind == "ceilings" and item.get("room") == rid and phase.meets(own, phase.status(item, elements))]


def over(ground, room, items):
    """Convex pieces of the floor of a room cut to (convex ground, the height of the lowest of these ceilings there, None for none)."""
    found = [(piece, None) for piece in ground]
    for ring, plane in (part for item in items for part in surface(item, room)):
        cut = []
        for piece, high in found:
            both = geometry.common(piece, ring)
            cut += [(left, high) for left in geometry.outside(piece, ring)] if both else [(piece, high)]
            cut += geometry.lowest(both, [plane] if high is None else [plane, high]) if both else []
        found = cut
    return found


def heights(ground, rid, elements, own):
    """`over` for the ceilings that something of status `own` meets, where there is none with the height of the room, without end when
    nobody knows it."""
    room = elements[rid][1]
    top = math.inf if room.get("height") is None else float(units.size(room, "height"))
    return [(piece, top if high is None else high) for piece, high in over(ground, room, of(rid, elements, own))]


def measured(room, items):
    """Whether it is known how high a room is all over under these ceilings of it: it has an outline, and each of them is measured."""
    return "outline" in room and all(surface(item, room) for item in items)


def volume(rid, elements):
    """The volume of a room under its ceilings in m3, None while it has none or their heights are not known."""
    room = elements[rid][1]
    own = phase.status(room, elements)
    items = of(rid, elements, own)
    if not items or not measured(room, items):
        return None
    rings = geometry.room_rings(room)
    known = [part for part in heights(geometry.convex(rings), rid, elements, own) if part[1] != math.inf]
    whole, area = float(geometry.net_area(rings)), sum(geometry.convex_area(piece) for piece, _ in known)
    filled = sum(geometry.volume(ground, top) for piece, high in known for ground, _, top in geometry.filled(piece, [0.0], [high]))
    return round(filled / area * whole, 9) if area >= KNOWN * whole else None


def check(eid, item, room, f, err):
    """What does not fit within one ceiling, in its own words."""
    def ours(_, __, key, message):
        where = " (it has none of its own, so it is over all of its room)" if key == "outline" and "outline" not in item else ""
        why = message.removeprefix(f"{eid}.{key} ")
        for own, roof in (*WORDS.items(), ("ceiling", "roof")):
            key, why = own if key == roof else key, why.replace(roof, own)
        err(f, item, key, f"{eid}.{key} {why}{where}")
    roofs.check(eid, as_roof(item, room), f, ours)
