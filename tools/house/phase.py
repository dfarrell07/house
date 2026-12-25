"""Which things are in the house at the same time, by `status` (docs/spec-format.md "What goes and what comes")."""


def status(item, get):
    """An element's `status`, else that of what it is part of: an opening of its wall, a wall, room or stair of its level, a level of
    its building. Furniture only stands in a room, so it takes nothing from it. None when nobody says. `get` finds an element by its id."""
    for part_of in ("wall", "level", "building"):
        if item and "status" not in item and part_of in item:
            item = get(item[part_of])
    return item.get("status") if item else None


def meets(own, other):
    """Whether a thing of status `own` has to do with one of status `other`. What stays or is new meets the house as it will stand, so
    nothing to be demolished; what is to be demolished meets the house until then, so nothing new."""
    return other != ("new" if own == "demolish" else "demolish")


def among(item, elements):
    """`status` by the elements as the checks hold them, id -> (kind, element, ...), whatever was written as the id."""
    return status(item, lambda eid: elements[eid][1] if isinstance(eid, str) and eid in elements else None)
