"""The derived values: what follows from the spec for one element, for the export, the checks of a state and `show` (docs/outputs.md
"Derived values")."""

import math
import re

from . import ceilings, doors, geometry, links, panels, phase, roofs, slabs, stairs, supports, units, water

# The unit of a derived value, by its name: a name means the same on every kind that has it.
UNIT = {"area": "m2", "volume": "m3", "pitch": "deg", "angle": "deg", "opens": "deg", "load": "W", "capacity": "VA", "utilisation": "1",
        "slope": "1", **dict.fromkeys(("length", "rise", "going", "ridge", "lowest", "highest", "clear_span", "overhang", "free",
                                       "clear_height"), "m")}
US = re.compile(r"-?[0-9][0-9 ./ft]* +(?:in|ft|ft2)")  # a size in feet or inches, not a name that ends like one


def _beside(elements, own):
    """The electrical elements that are in the house together with one of status `own`: an old oven and the new one are not two loads."""
    return {e: v for e, v in elements.items() if v[0] in panels.FED and phase.meets(own, v[1].get("status"))}


def _carried(eid, item, amps, elements):
    """Connected load of all that a circuit or a panel feeds, directly or through others, against what a breaker of `amps` carries."""
    near = _beside(elements, item.get("status"))
    capacity = units.to_si(amps, "current") * units.to_si(item["voltage"], "voltage")
    fed = links.reach(links.turned(panels.toward_street(near)), eid)
    load = sum(units.size(near[e][1], "load", "power") or 0 for e in fed if near[e][0] == "devices")
    return {"load": load, "capacity": capacity, "utilisation": load / capacity if capacity else None}


def of(eid, elements):
    """The derived values of an element by name (their units are in `UNIT`): None where one has no number."""
    kind, item, *_ = elements[eid]
    if kind == "rooms" and "outline" in item:
        volume = ceilings.volume(eid, elements)
        return {"area": geometry.net_area(geometry.room_rings(item)), **({} if volume is None else {"volume": volume})}
    if kind == "walls" and "path" in item:
        return {"length": geometry.wall_length(item)}
    if kind == "openings":
        opens = doors.opens(item, elements)
        return {} if opens is None else {"opens": opens}
    if kind == "stairs":
        return stairs.derived(item, elements)
    if kind == "roofs":
        return roofs.derived(item)
    if kind == "ceilings":
        return ceilings.derived(item, elements[item["room"]][1])
    if kind == "slabs":
        return slabs.derived(item)
    if kind in supports.SIZES:
        return supports.derived(eid, elements)
    if kind == "pipes":
        slope = water.slope(item)
        return {} if slope is None else {"slope": slope}
    if kind == "circuits":
        return _carried(eid, item, item["breaker"], elements)
    if kind == "panels":
        return _carried(eid, item, item["main"], elements)
    return {}


def said(name, value):
    """A derived value as text with its unit."""
    if value is None:
        return "not worked out"
    unit = UNIT[name]
    digits = 4 if unit == "1" else 3
    return f"{round(value, digits) + 0.0:.{digits}f}".rstrip("0").rstrip(".") + ("" if unit == "1" else f" {unit}")  # never `-0`


def _us(name, value):
    """A length or an area in feet, for who measures so; of anything else nothing."""
    if UNIT[name] == "m":
        feet, tenths = divmod(round(abs(value) / 0.00254), 120)
        return f" ({'-' * (value < 0)}{f'{feet} ft ' * (feet > 0)}{tenths / 10:g} in)"
    return f" ({value / 0.3048**2:.1f} ft2)" if name == "area" else ""


def _in_feet(value):
    """Whether a size in an element is written in feet or inches."""
    if isinstance(value, (dict, list)):
        return any(map(_in_feet, value.values() if isinstance(value, dict) else value))
    return isinstance(value, str) and bool(US.fullmatch(value))


def lines(eid, elements):
    """What `show` says of them."""
    feet, found = _in_feet(elements[eid][1]), {name: float(value) for name, value in of(eid, elements).items()}
    out = [f"{name} {said(name, value)}" + (_us(name, value) if feet else "")
           + (f" ({12 * math.tan(math.radians(value)):.1f} in 12)" if name == "pitch" else "") for name, value in found.items()]
    return [f"derived: {', '.join(out)}"] if out else []
