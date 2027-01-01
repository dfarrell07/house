"""`python3 -m tools.house export`: the plain spec of one house as deterministic JSON, for other tools to read.

Only plain elements are exported. Fields declared with `dim` expand to objects such as `{"text": "8 ft", "si": 2.4384, "unit": "m"}`.
Coordinates and measurement values and tolerances retain their original text. Derived values (tools/house/figures.py) sit under
`derived`, never mixed into the elements, and are shown, not enforced: a circuit above 80 % or a door that hits a desk is information
for the owner, not an error. The text is stable (sorted keys, fixed indent, no timestamps), so two runs on the same spec are
byte-identical and a diff shows only real changes.
"""

import json
import math

from . import figures, query, units

SCHEMA_VERSION = 1


def _value(v, fs):
    """One field value in export form: fields with `dim` expanded, everything else as written."""
    if fs.get("many"):
        return [_value(x, {**fs, "many": False}) for x in v]
    if "items" in fs:
        return element(v, fs["items"])
    return {"text": v, "si": float(units.to_si(v, fs["dim"])), "unit": units.DIMENSIONS[fs["dim"]]} if "dim" in fs else v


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


def build(house_dir, kinds, state=None):
    """The export as a plain dict (`render` makes the text); `state` names the future state `house_dir` holds. The caller checks the
    spec first."""
    house = query.meta(house_dir)  # the loader `check` used, so a value reads the same in both
    found, elements, derived = query.shown(house_dir, kinds), {}, {}
    for eid, (kind, item, _) in found.after.items():
        elements.setdefault(kind, []).append(element(item, kinds[kind]))
        if values := figures.of(eid, found.after):
            derived[eid] = {name: {"si": None if value is None else float(value), "unit": figures.UNIT[name]}
                            for name, value in values.items()}
    marked = {status: [e for e in found.elements if found.status.get(e) == status] for status in ("new", "demolish")}
    return _json_safe({**({"state": state, **marked} if state else {}),  # a future is marked, so it is never read as as-built
                       "export_version": SCHEMA_VERSION,
                       "house": {k: house.get(k) for k in ("id", "uuid", "name")},
                       "elements": elements,
                       "derived": derived})


def render(house_dir, kinds, state=None):
    return json.dumps(build(house_dir, kinds, state), indent=2, sort_keys=True, ensure_ascii=True, allow_nan=False) + "\n"
