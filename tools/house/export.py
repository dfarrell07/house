"""`python3 -m tools.house export`: the plain spec of one house as deterministic JSON, for other tools to read.

Only plain elements are exported (sealed kinds never live in plain files). Every quantity becomes
`{"text": "8 ft", "si": 2.4384, "unit": "m"}` so a reader needs no unit table; `si` is a float of the exact value. Derived values
(room area from its outline and volume under its ceilings, wall path length, a stair's rise and going, a roof's or a ceiling's pitch,
heights and area, a slab's area and volume, a beam's spans, a post's length, a brace's angle, how far a door opens, a pipe's slope,
circuit and panel load and utilisation) sit under
`derived`, never mixed into the elements, and are shown, not enforced: a circuit above 80 % or a door that hits a desk is information for
the owner, not an error. The text is stable (sorted keys, fixed indent, no timestamps), so two runs on the same spec are byte-identical
and a diff shows only real changes.
"""

import contextlib
import json
import math

from . import ceilings, doors, geometry, links, panels, phase, query, roofs, slabs, stairs, supports, units, water

SCHEMA_VERSION = 1
_SI_UNIT = {"length": "m", "area": "m2", "current": "A", "voltage": "V", "power": "W", "flow": "m3/s", "apparent_power": "VA",
            "pressure": "Pa", "volume": "m3", "temperature": "K", "angle": "deg", "mass": "kg"}
# The unit of a derived value, by its name: a name means the same on every kind that has it.
UNIT = {"area": "m2", "volume": "m3", "pitch": "deg", "angle": "deg", "opens": "deg", "load": "W", "capacity": "VA", "utilisation": "1",
        "slope": "1", **dict.fromkeys(("length", "rise", "going", "ridge", "lowest", "highest", "clear_span", "overhang", "free",
                                       "clear_height"), "m")}


def _number(x):
    """A float for a JSON number; a value beyond float range becomes null (the text still carries it)."""
    try:
        return None if x is None else float(x)
    except OverflowError:
        return None


def _value(v, fs):
    """One field value in export form: quantities expanded, everything else as written."""
    if fs.get("many"):
        return [_value(x, {**fs, "many": False}) for x in v]
    if "items" in fs:
        return element(v, fs["items"])
    return {"text": v, "si": _number(units.to_si(v, fs["dim"])), "unit": _SI_UNIT[fs["dim"]]} if "dim" in fs else v


def element(item, schema):
    fields = schema.get("fields", {})
    return {key: _value(v, fields.get(key, {})) for key, v in item.items()}


def _json_safe(node):
    """Plain dicts and lists; a float beyond range (valid in a free-form x- field) becomes null."""
    if isinstance(node, dict):
        return {k: _json_safe(v) for k, v in node.items()}
    if isinstance(node, list):
        return [_json_safe(v) for v in node]
    return None if isinstance(node, float) and not math.isfinite(node) else node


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


def _derived(eid, kind, item, elements):
    """The values that follow from the spec for one element, by name (their units are in `UNIT`): None where one has no number."""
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


def build(house_dir, kinds, state=None):
    """The export as a plain dict (`render` makes the text); `state` names the future state `house_dir` holds. The caller checks the
    spec first."""
    house = query.meta(house_dir)  # the loader `check` used, so a value reads the same in both
    index, elements, derived = query.plain_index(house_dir, kinds), {}, {}
    for eid, (kind, item, _) in index.items():
        elements.setdefault(kind, []).append(element(item, kinds[kind]))
        with contextlib.suppress(ArithmeticError):  # a size beyond float range has no sine
            if values := _derived(eid, kind, item, index):
                derived[eid] = {name: {"si": _number(value), "unit": UNIT[name]} for name, value in values.items()}
    return _json_safe({**({"state": state} if state else {}),  # a future is marked, so it is never read as as-built
                       "export_version": SCHEMA_VERSION,
                       "house": {k: house.get(k) for k in ("id", "uuid", "name")},
                       "elements": elements,
                       "derived": derived})


def render(house_dir, kinds, state=None):
    return json.dumps(build(house_dir, kinds, state), indent=2, sort_keys=True, ensure_ascii=True, allow_nan=False) + "\n"
