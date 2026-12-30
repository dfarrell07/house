"""`python3 -m tools.house unmeasured`: what nobody has measured yet, one line per element, to take along on a visit (docs/outputs.md
"Unmeasured").

It names the fields without which the drawings, models and tables leave an element out or have to stop short. What the checks require is
never among them, nor what may rightly be absent, as an overhang or layers, nor what no visit tells, as how deep a pile goes."""

from . import ceilings, checks, frame, furnishings, query, roofs, slabs

PAPER = ("material", "base")  # what a stamp on the wood or the pile driver's log says, not a tape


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
    **{kind: lambda item, elements, kind=kind: [k for k in frame.lacks(kind, item, elements) if k not in PAPER] for kind in frame.KIND},
}


def _place(eid, item, elements):
    """The level, the room or wall on it, and what that holds: what is measured together sorts together."""
    holder = item.get("room") or item.get("wall")
    return (elements[holder][1]["level"], holder, eid) if holder else (item["level"], eid)


def _with_readings(elements):
    """The elements with what a measurement says of a field that they lack. An estimate is not one: it has yet to be measured."""
    out = dict(elements)
    for _, reading in query.of(elements, "measurements"):
        if reading.get("method") != "estimate":
            eid, field = checks.OF.fullmatch(reading["of"]).groups()
            kind, item, f = out[eid]
            out[eid] = kind, {field: reading["value"], **item}, f
    return out


def render(house_dir, kinds):
    """`place<TAB>fields`, sorted by place; a field that only the element still lacks says `(measured)`. What is not there yet cannot be
    measured."""
    elements, new = query.plain_index(house_dir, kinds), query.changes(house_dir, kinds)[0]
    read, lines = _with_readings(elements), []
    for eid, (kind, item, _) in elements.items():
        if kind in FIELDS and eid not in new and (lacks := FIELDS[kind](item, elements)):
            still = FIELDS[kind](read[eid][1], read)
            lines.append((_place(eid, item, elements), ", ".join(k if k in still else f"{k} (measured)" for k in lacks)))
    return "".join(f"{'/'.join(place)}\t{fields}\n" for place, fields in sorted(lines))
