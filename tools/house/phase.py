"""Which things are in the house at the same time, by `status` (docs/spec-format.md "What goes and what comes")."""


def status(item, elements):
    """An element's `status`, else that of what it is part of: an opening of its wall, a ceiling of its room, a wall, room, stair, roof,
    slab, post, beam or brace of its level, a level of its building. Furniture only stands in a room, so it takes nothing from it. None when
    nobody says. `elements` is an index, id -> (kind, element, ...)."""
    if item and "status" not in item and elements.get(item.get("id"), (None,))[0] == "ceilings":
        item = elements.get(item.get("room"), (None, None))[1]
    for part_of in ("wall", "level", "building"):
        if item and "status" not in item and part_of in item:
            item = elements[item[part_of]][1] if item[part_of] in elements else None
    return item.get("status") if item else None


def meets(own, other):
    """Whether a thing of status `own` has to do with one of status `other`. What stays or is new meets the house as it will stand, so
    nothing to be demolished; what is to be demolished meets the house until then, so nothing new."""
    return other != ("new" if own == "demolish" else "demolish")


def together(one, other):
    """Whether things of these two statuses are ever in the house at the same time."""
    return meets(one, other) or meets(other, one)
