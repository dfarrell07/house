"""`python3 -m tools.house unmeasured`: what nobody has measured yet, one line per element, to take along on a visit (docs/outputs.md
"Unmeasured").

It names the fields without which the drawings, models and tables leave an element out or have to stop short. What the checks require is
never among them, nor what may rightly be absent, as an overhang or layers."""

from . import ceilings, furnishings, phase, query, roofs, slabs


def _without(*fields):
    return lambda item, _: [k for k in fields if k not in item]


OPENING = {"door": _without("hinge", "swing"), "window": _without("sill"), "passage": _without()}
FIELDS = {  # kind -> the fields that an element lacks
    "rooms": _without("outline", "height"),
    "walls": _without("path"),
    "openings": lambda item, elements: OPENING[item["form"]](item, elements),
    "roofs": lambda item, _: roofs.unmeasured(item),
    "slabs": lambda item, _: slabs.unmeasured(item),
    "ceilings": lambda item, elements: [k for k in ceilings.unmeasured(item, elements[item["room"]][1]) if k != "outline"],  # the room's
    "furnishings": furnishings.unmeasured,
}


def _place(eid, item, elements):
    """The level, the room or wall on it, and what that holds: what is measured together sorts together."""
    holder = item.get("room") or item.get("wall")
    return (elements[holder][1]["level"], holder, eid) if holder else (item["level"], eid)


def render(house_dir, kinds):
    """`place<TAB>fields`, sorted by place. What is not there yet cannot be measured."""
    elements = query.plain_index(house_dir, kinds)
    found = sorted((_place(eid, item, elements), lacks) for eid, (kind, item, _) in elements.items()
                   if kind in FIELDS and phase.status(item, elements) != "new" and (lacks := FIELDS[kind](item, elements)))
    return "".join(f"{'/'.join(place)}\t{', '.join(lacks)}\n" for place, lacks in found)
