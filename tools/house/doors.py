"""How a door hangs: the jamb its hinge is on and the side of the wall it opens to (docs/spec-format.md "Doors").

`hinge` is the jamb nearer the start or the end of the wall's path; `swing` is the side of the wall, left or right of the path as
drawn on the page (the left of a positive bulge). Both or neither: without them nothing is drawn or derived."""


def check(eid, item, f, err):
    given = [k for k in ("hinge", "swing") if k in item]
    if given and item.get("form") in ("window", "passage"):
        err(f, item, given[0], f"{eid}.{given[0]}: only a door has a hinge and a swing, and this is a {item['form']}")
    elif len(given) == 1:
        err(f, item, given[0], f"{eid}: give `hinge` (the jamb it hangs on) and `swing` (the side it opens to) together, "
                               "or neither when one is unknown")
