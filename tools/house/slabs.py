"""Slabs: the flat structure of a floor over an `outline` less its `holes` (docs/spec-format.md "Slabs"). The checks are those of a
room's outline and a wall's layers (checks.py)."""

from fractions import Fraction

from . import geometry, phase, stairs, units

NEAR_M = 1  # nobody stands on a tread this close under a slab


def heights(item):
    """(underside, upper face) in metres above the level's floor; no underside without a `thickness`, and neither for a footing whose
    `top` nobody measured."""
    if item.get("form") == "footing" and item.get("top") is None:
        return None, None
    top, thickness = units.size(item, "top") or Fraction(0), units.size(item, "thickness")
    return None if thickness is None else top - thickness, top


def unmeasured(item):
    """The fields without which the slab has no solid."""
    return [k for k in ("outline", "thickness", *(["top"] if item.get("form") == "footing" else [])) if k not in item]


def derived(item):
    """What is known of `area` (m2, less the holes) and `volume` (m3)."""
    if "outline" not in item:
        return {}
    area, thickness = geometry.net_area(geometry.room_rings(item)), units.size(item, "thickness")
    return {"area": area, **({} if thickness is None else {"volume": area * thickness})}


def _blocked(slab, stair, elements):
    """Whether a stair from below has a tread more than half under the slab and too near it to stand on: that needs a hole."""
    foot, floor = (elements[item["level"]][1] for item in (stair, slab))
    if foot["building"] != floor["building"]:  # each may be drawn in a frame of its own
        return False
    under, top = (units.size(floor, "elevation") - units.size(foot, "elevation") + at for at in heights(slab))
    rings = [[(float(x), float(y)) for x, y in ring] for ring in geometry.room_rings(slab)]
    return under > 0 and any(under - NEAR_M < high < top and geometry.shared_area([tread], rings) > geometry.area(tread) / 2
                             for tread, _, high in stairs.steps(stair, elements))


def lines(item, elements):
    """What `show` adds for a slab: its figures, and the stairs that lack a hole in it."""
    try:
        found = derived(item)
        figures = [", ".join([f"{found['area']:.1f} m2", *([f"{found['volume']:.2f} m3"] if "volume" in found else [])])] if found else []
        if "volume" not in found or item.get("form") == "footing":
            return figures
        return [*figures,
                *(f"no hole over {eid}, which has a tread less than {NEAR_M} m under the slab"
                  for eid, (kind, stair, *_) in sorted(elements.items()) if kind == "stairs"
                  and phase.meets(phase.status(item, elements), phase.status(stair, elements)) and _blocked(item, stair, elements))]
    except (LookupError, TypeError, ValueError, ArithmeticError):  # `check` reports it
        return []
