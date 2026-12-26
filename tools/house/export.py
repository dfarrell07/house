"""`python3 -m tools.house export`: the plain spec of one house as deterministic JSON, for other tools to read.

Only plain elements are exported (sealed kinds never live in plain files). Every quantity becomes
`{"text": "8 ft", "si": 2.4384, "unit": "m"}` so a reader needs no unit table; `si` is a float of the exact value. Derived values
(room area from its outline, wall path length, a stair's rise and going, a roof's pitch, ridge and area, how far a door opens, a
pipe's slope, circuit and panel load and utilisation) sit under `derived`, never mixed into the elements, and are shown, not enforced: a
circuit above 80 % or a door that hits a desk is information for the owner, not an error. The text is stable (sorted keys, fixed indent,
no timestamps), so two runs on the same spec are byte-identical and a diff shows only real changes.
"""

import contextlib
import json
import math
from fractions import Fraction

from . import doors, geometry, phase, query, roofs, spec, stairs, units, water

SCHEMA_VERSION = 1
_SI_UNIT = {"length": "m", "area": "m2", "current": "A", "voltage": "V", "power": "W", "flow": "m3/s", "apparent_power": "VA",
            "pressure": "Pa", "volume": "m3", "temperature": "K", "angle": "deg", "mass": "kg"}


def _number(x):
    """A float for a JSON number; a value beyond float range becomes null (the text still carries it)."""
    try:
        return None if x is None else float(x)
    except OverflowError:
        return None


def quantity(text, dim):
    return {"text": text, "si": _number(units.to_si(text, dim)), "unit": _SI_UNIT[dim]}


def _value(v, fs):
    """One field value in export form: quantities expanded, everything else as written."""
    if "dim" in fs and isinstance(v, str):
        try:
            return quantity(v, fs["dim"])
        except units.UnitError:
            return v
    return v


def element(data, schema):
    out = {}
    for key, v in data.items():
        fs = schema.get("fields", {}).get(key)
        if fs is None or key == "id":
            out[key] = query.plain(v)
        elif "items" in fs and isinstance(v, (dict, list)):
            rows = v if isinstance(v, list) else [v]
            out[key] = [element(r, fs["items"]) if isinstance(r, dict) else r for r in rows]
            if isinstance(v, dict):
                out[key] = out[key][0]
        elif fs.get("many") and isinstance(v, list):
            out[key] = [_value(x, fs) for x in v]
        else:
            out[key] = _value(v, fs)
    return _json_safe(out)


def _json_safe(node):
    """Plain dicts and lists; a float beyond range (valid in a free-form x- field) becomes null, a date its text."""
    if isinstance(node, dict):
        return {str(k): _json_safe(v) for k, v in node.items()}
    if isinstance(node, list):
        return [_json_safe(v) for v in node]
    if isinstance(node, float) and not math.isfinite(node):
        return None
    if isinstance(node, (str, int, float, bool)) or node is None:
        return node
    return str(node)


def _fed(near, pid):
    """The panel `pid` and every panel it feeds, directly or through another, of what `_beside` found."""
    found = [pid]
    for at in found:
        found += [e for e, (kind, p, _) in near.items() if kind == "panels" and p.get("fed_from") == at and e not in found]
    return found


def _beside(elements, own):
    """The electrical elements that are in the house together with one of status `own`: an old oven and the new one are not two loads."""
    return {e: v for e, v in elements.items() if v[0] in ("panels", "circuits", "devices") and phase.meets(own, v[1].get("status"))}


def _carried(near, circuits, amps, volts):
    """Connected load of the devices on `circuits`, against what a breaker of `amps` at `volts` carries."""
    capacity = units.to_si(amps, "current") * units.to_si(volts, "voltage")
    load = sum((units.to_si(d["load"], "power") for kind, d, _ in near.values()
                if kind == "devices" and d.get("circuit") in circuits and "load" in d), Fraction(0))
    return {"load": (load, "W"), "capacity": (capacity, "VA"), "utilisation": (load / capacity if capacity else None, "1")}


def _derived(eid, kind, item, elements):
    """The values that follow from the spec for one element: name -> (value, unit), a value of None where it has none."""
    if kind == "rooms" and "outline" in item:
        return {"area": (geometry.net_area(geometry.points(item["outline"], 3, "polygon"), geometry.room_holes(item)), "m2")}
    if kind == "walls" and "path" in item:
        path = geometry.points(item["path"], 2, "polyline")
        return {"length": (geometry.curved_length(path, geometry.bulges(item, len(path) - 1)), "m")}
    if kind == "openings":
        opens = doors.opens(item, elements)
        return {} if opens is None else {"opens": (opens, "deg")}
    if kind == "stairs":
        return {name: (value, "m") for name, value in stairs.derived(item, elements).items()}
    if kind == "roofs":
        return {name: (value, {"pitch": "deg", "area": "m2"}.get(name, "m")) for name, value in roofs.derived(item).items()}
    if kind == "pipes":
        slope = water.slope(item)
        return {} if slope is None else {"slope": (slope, "1")}
    if kind == "circuits":
        return _carried(_beside(elements, item.get("status")), [eid], item["breaker"], item["voltage"])
    if kind == "panels":
        near = _beside(elements, item.get("status"))
        panels = _fed(near, eid)
        circuits = [e for e, (k, c, _) in near.items() if k == "circuits" and c.get("panel") in panels]
        return _carried(near, circuits, item["main"], item["voltage"])
    return {}


def build(house_dir, kinds, state=None):
    """The export as a plain dict (`render` makes the text); `state` names the future state `house_dir` holds. The caller checks the
    spec first."""
    house = spec.load_yaml(house_dir / "house.yml")  # the loader `check` used, so a value reads the same in both
    index, elements, derived = query.plain_index(house_dir, kinds), {}, {}
    for eid, (kind, item, _) in index.items():
        elements.setdefault(kind, []).append(element(item, kinds[kind]))
        with contextlib.suppress(ArithmeticError):  # a size beyond float range has no sine
            if values := _derived(eid, kind, item, index):
                derived[eid] = {name: {"si": _number(value), "unit": unit} for name, (value, unit) in values.items()}
    return {**({"state": state} if state else {}),  # a future is marked, so it is never read as as-built
            "export_version": SCHEMA_VERSION,
            "house": _json_safe({k: house.get(k) for k in ("id", "uuid", "name")}),
            "elements": elements,
            "derived": derived}


def render(house_dir, kinds, state=None):
    return json.dumps(build(house_dir, kinds, state), indent=2, sort_keys=True, ensure_ascii=True, allow_nan=False) + "\n"
