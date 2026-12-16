"""`python3 -m tools.house export`: the plain spec of one house as deterministic JSON, for other tools to read.

Only plain elements are exported (sealed kinds never live in plain files). Every quantity becomes
`{"text": "8 ft", "si": 2.4384, "unit": "m"}` so a reader needs no unit table; `si` is a float of the exact value. Derived values
(room area from its outline, wall path length, circuit load and utilisation) sit under `derived`, never mixed into the elements, and
are shown, not enforced: a circuit above 80 % is information for the owner, not an error. The text is stable (sorted keys, fixed
indent, no timestamps), so two runs on the same spec are byte-identical and a diff shows only real changes.
"""

import json
from fractions import Fraction

import yaml

from . import geometry, query, units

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
            out[key] = query.plain(v)
        elif fs.get("many") and isinstance(v, list):
            out[key] = [_value(x, fs) for x in v]
        else:
            out[key] = _value(v, fs)
    return query.plain(out)


def _derive(idx):
    """Values computed from the spec; an element that does not parse is skipped (`check` reports it)."""
    derived = {}
    for eid, e in sorted(idx.items()):
        data = e["data"]
        try:
            if e["kind"] == "rooms" and "outline" in data:
                pts = geometry.points(data["outline"], 3, "polygon")
                if not geometry.polygon_problem(pts):
                    area = _number(geometry.area(pts))
                    derived[eid] = {"area": {"text": f"{area:.6g} m2", "si": area, "unit": "m2"}}
            elif e["kind"] == "walls" and "path" in data:
                pts = geometry.points(data["path"], 2, "polyline")
                if not geometry.polyline_problem(pts):
                    derived[eid] = {"length": {"text": f"{geometry.length(pts):.6g} m", "si": geometry.length(pts), "unit": "m"}}
        except (geometry.GeometryError, units.UnitError, ArithmeticError):
            continue
    for cid, c in sorted(idx.items()):
        if c["kind"] != "circuits":
            continue
        try:
            capacity = units.to_si(c["data"]["breaker"], "current") * units.to_si(c["data"]["voltage"], "voltage")
            load = sum((units.to_si(d["data"]["load"], "power") for d in idx.values()
                        if d["kind"] == "devices" and d["data"].get("circuit") == cid and "load" in d["data"]), Fraction(0))
        except (KeyError, units.UnitError, ArithmeticError):
            continue
        derived[cid] = {"load": {"si": _number(load), "unit": "W"}, "capacity": {"si": _number(capacity), "unit": "VA"},
                        "utilisation": _number(load / capacity) if capacity else None}
    return derived


def build(house_dir, kinds):
    """The export as a plain dict (`render` makes the text)."""
    house = yaml.safe_load((house_dir / "house.yml").read_text(encoding="utf-8"))
    idx = query.index(house_dir)
    elements = {}
    for _, e in sorted(idx.items()):
        if e["kind"] in kinds:
            elements.setdefault(e["kind"], []).append(element(e["data"], kinds[e["kind"]]))
    return {"export_version": SCHEMA_VERSION,
            "house": {k: house.get(k) for k in ("id", "uuid", "name")},
            "elements": elements,
            "derived": _derive(idx)}


def render(house_dir, kinds):
    return json.dumps(build(house_dir, kinds), indent=2, sort_keys=True, ensure_ascii=True, allow_nan=False) + "\n"
