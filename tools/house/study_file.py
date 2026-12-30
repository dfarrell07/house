"""The file of a study, `studies/<slug>.yml` (docs/spec-studies.md): what it may hold, what is wrong with one, and what its rows say.

It names the states, the assumptions and the loads, each number from low to high with its source."""

from pathlib import Path

from . import flood, spec, states, units, wind
from .redact import shown_id, shown_name

ASSUMED = {  # name -> the dimension and the ends of what makes sense
    "stiffness": {"dim": "pressure", "min": "10 MPa", "max": "1000 GPa"},
    "bending_limit": {"dim": "pressure", "min": "0.1 MPa", "max": "10 GPa"},
    "joint_stiffness": {"dim": "stiffness", "min": "1 kN/m", "max": "1000 kN/mm"},
    "fixed_depth": {"dim": "length", "min": "1 cm", "max": "30 m"},
    "density": {"dim": "density", "min": "1 kg/m3", "max": "30000 kg/m3"},
    "scour": {"dim": "length", "min": "0 m", "max": "10 m"},
}
BY = {"stiffness": ["materials"], "bending_limit": ["materials"], "density": ["materials", "of"]}  # what else an assumption names, by one
FORCE, PRESSURE = {"dim": "force", "min": "0 kN", "max": "100000 kN"}, {"dim": "pressure", "min": "0 kPa", "max": "1000 kPa"}
SPEED, DEPTH = {"dim": "speed", "min": "1 m/s", "max": "150 m/s"}, {"dim": "length", "min": "1 cm", "max": "9 m"}
OWN = {"wind": "terrain", "water": "waves"}  # what else such a load needs, and no other has
SOLID = ("slabs", "walls", "roofs")
TEXT, RANGE = {"type": "text"}, dict.fromkeys(("low", "high", "best", "source"), {"type": "text"})
SCHEMA = {"required": ["states", "assumptions", "loads"], "fields": {
    "name": TEXT, "notes": TEXT, "states": {"type": "text", "many": True},
    "assumptions": {"many": True, "items": {"required": ["name", "low", "high", "source"], "fields": {
        "name": {"enum": list(ASSUMED)}, "materials": {"type": "text", "many": True}, "of": {"ref": "*", "many": True}, **RANGE}}},
    "loads": {"many": True, "items": {"required": ["kind"], "fields": {
        "name": TEXT, "kind": {"enum": ["down", "up", "push", "weight", "wind", "water"]}, "terrain": {"enum": list(wind.TERRAIN)},
        "waves": {"enum": list(flood.WAVES)},
        "on": {"ref": "*"}, "case": {"type": "text", "many": True}, "toward": {"dim": "angle", "max": "360 deg", "many": True}, **RANGE}}},
    "stiff_floors": {"many": True, "items": {"required": ["on", "source"], "fields": {"on": {"ref": "slab"}, "source": TEXT}}}}}
MOST = {"states": 10, "assumptions": 20, "loads": 20, "stiff_floors": 20, "toward": 36, "case": 20}


class StudyError(ValueError):
    pass


def find(house_dir, sid):
    if not spec.SLUG.fullmatch(sid):
        raise StudyError(f"a study is a plain slug (lowercase letters, digits, hyphens), got {sid!r}")
    path = Path(house_dir) / "studies" / f"{sid}.yml"
    if path.is_symlink() or path.parent.is_symlink():
        raise StudyError(f"{path}: must not be a symlink")
    if not path.is_file():
        raise StudyError(f"no study {sid!r}")
    return path


def dimension(row):
    """What an entry of `assumptions` or `loads` is measured in: a load down or up is a force in all, or one on each square metre of a
    floor."""
    if "kind" not in row:
        return ASSUMED[row["name"]]
    if row["kind"] in OWN:
        return SPEED if row["kind"] == "wind" else DEPTH
    try:
        pressed = units.parse(row["low"])[2] == "pressure"
    except units.UnitError:
        pressed = False
    return PRESSURE if pressed and row["kind"] != "push" else FORCE


def _range(check, row, label):
    """The numbers of a sound entry: each a quantity of its dimension, `best` between the other two."""
    known, start = [], len(check.problems)
    for key in ("low", "best", "high"):
        if key in row:
            check.quantity(spec.at(check.path, row, key), f"{label}.{key}", row[key], dimension(row))
            known.append(row[key])
    if len(check.problems) == start and (found := list(map(units.to_si, known))) != sorted(found):
        check.err(spec.at(check.path, row), label, "goes from `low` over `best` to `high`")


def problems(path, kinds, sealed, present):
    """What is wrong with the file of a study. `present` gives the elements of a state by its id, or None where there is no such state."""
    found = []
    doc = spec.document(path, found, sealed)
    if doc is None:
        return found
    chosen = [s for s in doc["states"] if isinstance(s, str)] if isinstance(doc.get("states"), list) else []
    views = {s: present(s) for s in chosen[:MOST["states"]]}
    known = {eid: item for view in views.values() for eid, item in (view or {}).items()}
    check = spec.Check(path, kinds, sealed, known, found)
    for row in _rows(doc, "loads"):
        if isinstance(row.get("case"), str):
            row["case"] = case_names(row)
    check.item(doc, SCHEMA, "study", {"schema_version"})
    for n, row in enumerate(_rows(doc, "loads")):
        if row.get("kind") != "weight":
            own = OWN.get(row.get("kind"), "on")
            for key in sorted({own, "low", "high", "source"} - row.keys()):
                check.err(spec.at(path, row), f"study.loads[{n}]", f"missing required field {key!r}")
            for key in sorted(({"on", *OWN.values()} - {own}) & row.keys()):
                check.err(spec.at(path, row, key), f"study.loads[{n}]", f"{key!r} does not go with this kind of load")
        elif any(key != "kind" and not key.startswith("x-") for key in row):
            check.err(spec.at(path, row), f"study.loads[{n}]", "a weight has nothing else: its numbers are the `density`")
    for where, node in [("study", doc), *((f"loads[{n}]", row) for n, row in enumerate(_rows(doc, "loads")))]:
        found += [f"{spec.at(path, node, key)}: {where}.{key}: more than {most}" for key, most in MOST.items()
                  if isinstance(node.get(key), list) and len(node[key]) > most]
    if found:
        return found
    where = f"{spec.at(path, doc, 'states')}: study.states:"
    found += [f"{where} there is no state {shown_name(s)}" for s, view in views.items() if view is None]
    found += [f"{where} {shown_name(s)} is there twice" for s in sorted({s for s in chosen if chosen.count(s) > 1})]
    for key in ("assumptions", "loads"):
        for n, row in enumerate(doc[key]):
            _entry(check, row, f"{key}[{n}]")
    for n, row in enumerate([*doc["assumptions"], *doc["loads"], *doc.get("stiff_floors", [])]):
        if not row.get("source", "none").strip():
            check.err(spec.at(path, row, "source"), f"entry {n + 1}", "`source` says where the numbers come from; \"guess\" will do")
    laid = [row for row in [*doc["loads"], *doc.get("stiff_floors", [])] if "on" in row]
    if not laid:
        check.err(spec.at(path, doc, "loads"), "study.loads",
                  "a weight, a wind or water is that of the parts that another load or a stiff floor is on and of all that is linked to "
                  "these: name one")
    for row in laid:
        if gone := [s for s, view in views.items() if view is not None and row["on"] not in view]:
            check.err(spec.at(path, row, "on"), "study", f"{shown_id(row['on'])} is not there in {', '.join(map(shown_name, gone))}")
    seen = set()
    for label, row in labels(doc):
        if label in seen:
            check.err(spec.at(path, row), "study", f"{row['name']} is given twice for the same thing" if "kind" not in row else
                      "there is another such load on the same element: give each a `name` of its own")
        seen.add(label)
    for name, rows in together(doc).items() if not found else ():
        for kind in OWN:  # a wind that names no way goes all of them
            ways = [way for row in rows if row["kind"] == kind for way in directions(row) or [None]]
            if len(ways) > len({*ways}) or None in ways and len(ways) > 1:
                check.err(spec.at(path, doc, "loads"), "study.loads", f"two loads of the kind {kind} go the same way "
                          f"{f'in the case {shown_name(name)}' if name else 'without a `case`'}, where they would add up: give each a "
                          "`case` of its own, or other ways")
    return found


def _rows(doc, key):
    return [row for row in doc[key] if isinstance(row, dict)] if isinstance(doc.get(key), list) else []


def _entry(check, row, label):
    """What the schema cannot say of one assumption or load."""
    where = spec.at(check.path, row)
    _range(check, row, label)
    given, able = [key for key in ("materials", "of") if key in row], BY.get(row.get("name"), [])
    if "kind" not in row and (len(given) != bool(able) or not {*given} <= {*able}):
        check.err(where, label, "`materials` goes with stiffness, bending_limit and density, and lists each `material` as the spec has it; "
                                "a density may have `of` instead")
    if not all(row[key] for key in given):
        check.err(where, label, f"`{given[0]}` is empty")
    if [eid for eid in row.get("of", []) if check.elements[eid][0] not in SOLID]:
        check.err(where, label, "is `of` slabs, walls and roofs; all else has a `material`")
    if "kind" in row:
        goes = row["kind"] in ("push", "water")
        if row["kind"] != "wind" and goes != (bool(row.get("toward")) if goes else "toward" in row):  # even an empty list is none
            check.err(where, label, f"{'water' if row['kind'] == 'water' else 'a push'} goes `toward` some directions, 0 deg to the right "
                                    "on the plan and 90 deg down it; a load down or up does not")
        elif len(directions(row)) < len(row.get("toward", [])):
            check.err(where, label, "goes `toward` one direction twice: a thousandth of a degree is no difference")
        if "case" in row and not all(name.strip() for name in row["case"] or [""]):
            check.err(where, label, "`case` is empty: name one or more, or leave it out for a load that acts in every one")
        if row.get("name", "").startswith((*ASSUMED, *wind.RANGES, flood.RANGE)):
            check.err(where, label, "has the `name` of an assumption: give it one of its own")
        if "on" in row and check.elements[row["on"]][0] not in (("slabs",) if dimension(row) is PRESSURE else SOLID):
            check.err(where, label, "is `on` a slab, a wall or a roof; one for each area, such as 2 kPa, on a slab")


def validate_studies(house_dir, kinds, sealed):
    """Problems of every study of a house (whose spec and states are valid)."""
    base, built = Path(house_dir) / "studies", {}
    if base.is_symlink():
        return [f"{base}: must not be a symlink"]

    def present(sid):
        if sid not in built:
            try:
                built[sid] = states.as_built(house_dir, kinds) if sid == states.AS_BUILT else states.apply(house_dir, kinds, sid)[0]
            except states.StateError:
                built[sid] = None
        return built[sid]

    out = []
    for path in sorted(base.iterdir()) if base.is_dir() else []:
        if path.suffix == ".yml" and spec.SLUG.fullmatch(path.stem) and path.is_file() and not path.is_symlink():
            out += problems(path, kinds, sealed, present)
        elif path.is_symlink() or path.is_dir() or spec.is_yaml(path.name):
            out.append(f"{path}: studies/ holds one <slug>.yml for each study")
    return sorted(out)


def labels(doc):
    """(label, row) of every range of a study; one for each material or element of an assumption by these."""
    out = []
    for row in doc["assumptions"]:
        out += [(f"{row['name']} of {m}", row) for m in row.get("materials", row.get("of", []))] or [(row["name"], row)]
    return out + [(row.get("name") or (f"{row['kind']} on {row['on']}" if "on" in row else row["kind"]), row)
                  for row in doc["loads"] if row["kind"] != "weight"]


def levels(row):
    """The low, the high and the best number of a range in SI; without a best one the middle."""
    low, high = (float(units.to_si(row[k])) for k in ("low", "high"))
    return {"low": low, "best": float(units.to_si(row["best"])) if "best" in row else (low + high) / 2, "high": high}


def directions(row):
    return sorted({round(float(units.to_si(way)) % 360, 3) % 360 for way in row.get("toward", [])})


def case_names(row):
    """The names in the `case` of a load: one or a list."""
    return [row["case"]] if isinstance(row.get("case"), str) else row.get("case", [])


def acts(row, case):
    return "case" not in row or case in case_names(row)


def together(doc):
    """name of a `case`, None for what is there without one of these -> the loads that act in it."""
    names = dict.fromkeys([None, *(name for row in doc["loads"] for name in case_names(row))])
    return {name: rows for name in names if (rows := [row for row in doc["loads"] if acts(row, name)])}


def cases(doc):
    """What is solved -> (the name of its `case`, the direction of the pushes, wind and water in it, None for the other loads alone)."""
    out = {}
    for name, rows in together(doc).items():
        still = [kind for kind in ("weight", "down", "up") if any(row["kind"] == kind for row in rows)]
        for way in [*([None] if still else []), *sorted({way for row in rows for way in directions(row)})]:
            text = " and ".join([*still, *(f"{kind} toward {way:g} deg" for kind in ("push", "wind", "water")
                                           if any(row["kind"] == kind and way in directions(row) for row in rows))])
            out[f"{name}: {text}" if name else text] = name, way
    return out
