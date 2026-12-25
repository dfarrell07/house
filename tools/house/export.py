"""`python3 -m tools.house export`: the plain spec of one house as deterministic JSON, for other tools to read.

Only plain elements are exported (sealed kinds never live in plain files). Every quantity becomes
`{"text": "8 ft", "si": 2.4384, "unit": "m"}` so a reader needs no unit table; `si` is a float of the exact value. Derived values
(room area from its outline, wall path length, a stair's rise and going, a roof's pitch, ridge and area, how far a door opens, a
pipe's slope, circuit and panel load and utilisation) sit under `derived`, never mixed into the elements, and are shown, not enforced: a
circuit above 80 % or a door that hits a desk is information for the owner, not an error. The text is stable (sorted keys, fixed indent,
no timestamps), so two runs on the same spec are byte-identical and a diff shows only real changes.
"""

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
        return float(x)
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


def _fed(idx, pid):
    """The panel `pid` and every panel it feeds, directly or through another, of an `idx` from `_beside`."""
    found = [pid]
    for at in found:
        found += [e for e, p in idx.items() if p["kind"] == "panels" and p["data"].get("fed_from") == at and e not in found]
    return found


def _beside(idx, own):
    """The electrical elements that are in the house together with one of status `own`: an old oven and the new one are not two loads."""
    return {e: v for e, v in idx.items() if v["kind"] in ("panels", "circuits", "devices") and phase.meets(own, v["data"].get("status"))}


def _carried(idx, circuits, amps, volts):
    """Connected load of the devices of `idx` on `circuits`, against what a breaker of `amps` at `volts` carries."""
    capacity = units.to_si(amps, "current") * units.to_si(volts, "voltage")
    load = sum((units.to_si(d["data"]["load"], "power") for d in idx.values()
                if d["kind"] == "devices" and d["data"].get("circuit") in circuits and "load" in d["data"]), Fraction(0))
    return {"load": {"si": _number(load), "unit": "W"}, "capacity": {"si": _number(capacity), "unit": "VA"},
            "utilisation": {"si": _number(load / capacity) if capacity else None, "unit": "1"}}


def _derive(idx):
    """Values computed from the spec; an element that does not parse is skipped (`check` reports it)."""
    derived = {}
    elements = {e: (v["kind"], v["data"]) for e, v in idx.items()}
    for eid, e in sorted(idx.items()):
        data = e["data"]
        try:
            if e["kind"] == "rooms" and "outline" in data:
                pts = geometry.points(data["outline"], 3, "polygon")
                if not geometry.polygon_problem(pts):
                    holes = geometry.usable_holes(data, pts)  # None when `check` reports them
                    if holes is not None:
                        derived[eid] = {"area": {"si": _number(geometry.net_area(pts, holes)), "unit": "m2"}}
            elif e["kind"] == "walls" and "path" in data:
                pts = geometry.points(data["path"], 2, "polyline")
                sagittas = geometry.bulges(data, len(pts) - 1)
                if (not geometry.polyline_problem(pts) and not geometry.curve_problem(pts, sagittas)
                        and not geometry.curve_clash(pts, sagittas)):  # else `check` reports it
                    derived[eid] = {"length": {"si": _number(geometry.curved_length(pts, sagittas)), "unit": "m"}}
            elif e["kind"] == "openings" and (opens := doors.opens(data, elements)) is not None:
                derived[eid] = {"opens": {"si": opens, "unit": "deg"}}
            elif e["kind"] == "stairs":
                found = stairs.derived(data, elements)
                derived[eid] = {k: {"si": _number(v), "unit": "m"} for k, v in found.items()}
            elif e["kind"] == "roofs":
                unit = {"pitch": "deg", "ridge": "m", "area": "m2"}
                derived[eid] = {k: {"si": v, "unit": unit[k]} for k, v in roofs.derived(data).items()}
            elif e["kind"] == "pipes" and (slope := water.slope(data)) is not None:
                derived[eid] = {"slope": {"si": _number(slope), "unit": "1"}}
        except (KeyError, geometry.GeometryError, units.UnitError, ArithmeticError):
            continue
    for eid, e in sorted(idx.items()):
        data = e["data"]
        try:
            if e["kind"] == "circuits":
                derived[eid] = _carried(_beside(idx, data.get("status")), [eid], data["breaker"], data["voltage"])
            elif e["kind"] == "panels":
                beside = _beside(idx, data.get("status"))
                panels = _fed(beside, eid)
                circuits = [c for c, v in beside.items() if v["kind"] == "circuits" and v["data"].get("panel") in panels]
                derived[eid] = _carried(beside, circuits, data["main"], data["voltage"])
        except (KeyError, units.UnitError, ArithmeticError):
            continue
    return derived


def build(house_dir, kinds, state=None):
    """The export as a plain dict (`render` makes the text); `state` names the future state `house_dir` holds."""
    house = spec.load_yaml(house_dir / "house.yml")  # the loader `check` used, so a value reads the same in both
    idx = query.index(house_dir)
    elements = {}
    for _, e in sorted(idx.items()):
        if e["kind"] in kinds and not kinds[e["kind"]].get("sealed"):
            elements.setdefault(e["kind"], []).append(element(e["data"], kinds[e["kind"]]))
    return {**({"state": state} if state else {}),  # a future is marked, so it is never read as as-built
            "export_version": SCHEMA_VERSION,
            "house": _json_safe({k: house.get(k) for k in ("id", "uuid", "name")}),
            "elements": elements,
            "derived": _derive(idx)}


def render(house_dir, kinds, state=None):
    return json.dumps(build(house_dir, kinds, state), indent=2, sort_keys=True, ensure_ascii=True, allow_nan=False) + "\n"
