"""Future states (docs/spec-states.md "Future states"): change sets applied to the as-built spec, never stored.

`states/<state-id>/state.yml` names a base (`as-built` or another state) and its change sets in order;
`states/<state-id>/changes/<cs-id>.yml` holds `add`, `set` and `remove` operations by element id. `set` and `remove` record
what they expect to find and fail on a mismatch. The derived spec is held in memory only (`query.View`): the checks of a
spec file (`spec.check_elements`) and the readers of a house folder serve it. Sealed words in the files of a state are refused by
`spec.validate_house`, which scans every YAML file of a house. A problem never repeats a value from a file.
"""

import math
import operator
import re
from functools import partial
from pathlib import Path

from . import decisions, export, figures, query, spec, supports, units
from .redact import known_prefixes, shown_id, shown_name, shown_value

AS_BUILT = "as-built"
CHANGE_SET = re.compile(r"^cs(-[a-z0-9]+)+$", re.ASCII)
STATE_KEYS = {"schema_version", "name", "notes", "base", "changes", "checks"}
CHANGE_KEYS = {"schema_version", "intent", "rationale", "operations", "checks"}
CHANGE_REQUIRED = CHANGE_KEYS - {"checks"}
COMPARE = {"lt": operator.lt, "le": operator.le, "eq": operator.eq, "ge": operator.ge, "gt": operator.gt}
OP_KEYS = {"add": {"op", "kind", "element"}, "set": {"op", "id", "expect", "to"}, "remove": {"op", "id", "expect"}}
CONTAINERS = {"buildings", "levels"}  # everything stands in them, so `diff` never counts them as touched or touching
SHORT = 60  # characters of a value that `diff` repeats
LIST_INDEX = re.compile(r"\[[0-9]+\]")


class StateError(ValueError):
    def __init__(self, *problems):
        super().__init__("\n".join(problems))
        self.problems = list(problems)


def _document(path, keys, required):
    """A state or change-set file: a mapping with exactly the declared keys, the required ones present."""
    if path.is_symlink():
        raise StateError(f"{path}: must not be a symlink")
    if not path.is_file():
        raise StateError(f"{path}: is missing")
    problems = []
    doc = spec.document(path, problems)
    if doc is None:
        raise StateError(*problems)
    problems = [f"{path}: unknown key {shown_name(k)}" for k in doc if k not in keys]
    problems += [f"{path}: missing key {k!r}" for k in sorted(required) if k not in doc]
    if "checks" in doc and (not isinstance(doc["checks"], list) or not doc["checks"]):
        problems.append(f"{path}: checks must be a non-empty list when present")
    if problems:
        raise StateError(*problems)
    return doc


def _state(house_dir, sid):
    """(base, [(change-set path, document)]) of one state; `sid` is already a plain slug."""
    folder = house_dir / "states" / sid
    for p in (folder.parent, folder, folder / "changes"):
        if p.is_symlink():
            raise StateError(f"{p}: must not be a symlink")
    path = folder / "state.yml"
    doc = _document(path, STATE_KEYS, {"base", "changes"})
    base, listed = doc["base"], doc["changes"]
    named = isinstance(base, str) and spec.SLUG.fullmatch(base) and (house_dir / "states" / base / "state.yml").is_file()
    if base != AS_BUILT and not named:
        raise StateError(f"{path}: base must be `{AS_BUILT}` or another state, got {shown_value(base)}")
    if not isinstance(listed, list) or not all(isinstance(c, str) and CHANGE_SET.fullmatch(c) for c in listed):
        raise StateError(f"{path}: changes must be a list of change-set ids (cs-<slug>)")
    if len(set(listed)) != len(listed):
        raise StateError(f"{path}: changes lists a change set twice")
    wanted = {path} | {folder / "changes" / f"{c}.yml" for c in listed}
    for extra in sorted(folder.rglob("*")):
        if spec.is_yaml(extra.name) and extra not in wanted:
            raise StateError(f"{extra}: not used: a state holds state.yml and the changes/<cs-id>.yml files it lists")
    changes = []
    for c in listed:
        cs_path = folder / "changes" / f"{c}.yml"
        cs = _document(cs_path, CHANGE_KEYS, CHANGE_REQUIRED)
        for key in ("intent", "rationale"):
            if not isinstance(cs[key], str) or not cs[key].strip() or cs[key].strip() == "TODO":
                raise StateError(f"{cs_path}: {key} must be a sentence, got {shown_value(cs[key])}")
        if not isinstance(cs["operations"], list) or not cs["operations"]:
            raise StateError(f"{cs_path}: operations must be a non-empty list")
        changes.append((cs_path, cs))
    return base, changes


def _chain(house_dir, sid):
    """The change sets of a state and everything it is based on, oldest first."""
    if not spec.SLUG.fullmatch(sid):
        raise StateError(f"a state id is a plain slug (lowercase letters, digits, hyphens), got {sid!r}")
    if not (house_dir / "states" / sid / "state.yml").is_file():
        raise StateError(f"no state {sid!r}")
    seen, found, at = [], [], sid
    while at != AS_BUILT:
        if at in seen:
            raise StateError(f"{house_dir / 'states' / at}: base loops back: " + " -> ".join(seen[seen.index(at):] + [at]))
        seen.append(at)
        at, changes = _state(house_dir, at)
        found = changes + found
    return found


def _same(a, b):
    """Equal as written: `1`, `1.0`, `true` and `"1"` all differ, and `36 in` is not `914.4 mm`."""
    if isinstance(a, dict):
        return isinstance(b, dict) and a.keys() == b.keys() and all(_same(v, b[k]) for k, v in a.items())
    if isinstance(a, list):
        return isinstance(b, list) and len(a) == len(b) and all(map(_same, a, b))
    return type(a) is type(b) and a == b


def _differ(a, b):
    """The keys whose value is not the same in two mappings, or missing in one of them."""
    return sorted(k for k in a.keys() | b.keys() if k not in a or k not in b or not _same(a[k], b[k]))


def _operate(op, elements, gone, kinds):
    """Apply one operation to `elements` (id -> (kind, data)); return why it cannot be applied, else None."""
    if not isinstance(op, dict) or not isinstance(op.get("op"), str) or op["op"] not in OP_KEYS:
        return "needs `op`: add, set or remove"
    name = op["op"]
    if set(op) != OP_KEYS[name]:
        return f"a {name} operation takes exactly {', '.join(sorted(OP_KEYS[name]))}"
    if name == "add":
        kind, element = op["kind"], op["element"]
        if not isinstance(kind, str) or kind not in kinds:
            return f"unknown kind {shown_name(kind)}; kinds: {', '.join(kinds)}"
        if kinds[kind].get("sealed"):
            return f"kind {kind!r} is sealed: its elements belong in sealed bundles only"
        eid = element.get("id") if isinstance(element, dict) else None
        if not spec.is_id(eid, kinds[kind]["prefix"]):
            return f"the element needs an id starting {kinds[kind]['prefix']}-, got {shown_id(eid)}"
        if eid in elements:
            return f"{shown_id(eid)} already exists"
        if eid in gone:
            return f"{shown_id(eid)} was removed or retired: an id is never reused"
        elements[eid] = (kind, query.plain(element))
        return None
    eid = op["id"]
    if not isinstance(eid, str) or eid not in elements:
        if isinstance(eid, str) and eid.split("-")[0] in spec.prefixes(kinds, sealed=True):
            return "plain data cannot refer to a sealed kind"
        return f"no element {shown_id(eid)}"
    kind, data = elements[eid]
    expect = op["expect"]
    if name == "remove":
        if not isinstance(expect, dict):
            return "`expect` must be the element's fields, all of them, without `id`"
        if differ := _differ({k: v for k, v in data.items() if k != "id"}, expect):
            return f"{shown_id(eid)} is not what `expect` says (fields: {', '.join(map(shown_name, differ))})"
        del elements[eid]
        gone.add(eid)
        return None
    to = op["to"]
    if not isinstance(expect, dict) or not isinstance(to, dict) or not to or expect.keys() != to.keys() or "id" in to:
        return "`expect` and `to` must name the same fields (at least one, never `id`)"
    if differ := _differ({k: data.get(k) for k in expect}, expect):  # an absent field reads as null
        return f"{shown_id(eid)} is not what `expect` says (fields: {', '.join(map(shown_name, differ))})"
    new = {**data, **query.plain(to)}
    elements[eid] = (kind, {k: v for k, v in new.items() if v is not None or k not in to})  # `to: null` drops the field
    return None


def _check(check, key, sides):
    """Why one entry of `checks:` does not hold, else None. `key` says what it is about, a `field` or a value that is `derived`;
    `sides(id, name, how, value)` gives the two numbers to compare, or raises a ValueError that says why there are none."""
    keys = {"id", key, "is", "value"}
    if not isinstance(check, dict) or set(check) != keys:
        return f"a check takes exactly {', '.join(sorted(keys))}"
    eid, name, how = check["id"], check[key], check["is"]
    if not isinstance(how, str) or how not in COMPARE:
        return f"`is` must be one of {', '.join(COMPARE)}"
    label = f"{shown_id(eid)}.{shown_name(name)}"
    try:
        have, want = sides(eid, name, how, check["value"])
    except ValueError as e:
        return f"check: {label}: {e}"
    return None if COMPARE[how](have, want) else f"check failed: {label} is not {how} the value"


def _as_written(elements, kinds, eid, field, how, want):
    """The sides of a check after a change set: in SI, exact. What is no quantity is only the same as written, or not."""
    if not isinstance(eid, str) or eid not in elements:
        raise ValueError("no element of this id after this change set")
    if not isinstance(field, str) or field == "id":
        raise ValueError("`field` must name a field other than `id`")
    kind, item = elements[eid]
    have = item.get(field)
    if have is None:
        raise ValueError("the element has no field of this name")
    schema = kinds[kind]["fields"].get(field, {})
    if "dim" not in schema or schema.get("many"):
        if how != "eq":
            raise ValueError(f"`{how}` compares quantities only")
        return _same(have, want), True
    dim = schema["dim"]
    try:
        return units.to_si(have, dim), units.to_si(want, dim)
    except units.UnitError:
        raise ValueError(f"the field is a {dim}, both sides must have that dimension") from None


def _worked_out(derived, eid, name, _, want):
    """The sides of a check on the finished state. `derived` is the part of the export of that name: floats, so nearly equal is equal."""
    found = derived.get(eid, {}).get(name) if isinstance(eid, str) and isinstance(name, str) else None
    if found is None:
        raise ValueError("there is no derived value of this name")
    have, unit = found["si"], found["unit"]
    if have is None:
        raise ValueError("it has no number (a capacity of zero or an overflow)")
    if unit == "1" and type(want) not in (int, float):
        raise ValueError("it is a ratio: the value is a plain number")
    try:
        goal = float(want if unit == "1" else units.to_si(want, units.UNITS[unit][0]))
    except (units.UnitError, OverflowError):
        raise ValueError("the value does not fit: it is a quantity of the same dimension") from None
    return have, have if math.isclose(have, goal, rel_tol=1e-9, abs_tol=1e-12) else goal


def as_built(house_dir, kinds):
    """id -> (kind, data) of the plain spec (the caller has validated it)."""
    return _copy(query.plain_index(house_dir, kinds))


def _copy(index):
    return {e: (kind, query.plain(item)) for e, (kind, item, _) in index.items()}


def apply(house_dir, kinds, sid, before=None):
    """(elements of the state, ids that may not be used again)."""
    house_dir = Path(house_dir)
    known_prefixes(spec.prefixes(kinds, sealed=False))
    elements = as_built(house_dir, kinds) if before is None else _copy(before)
    gone = spec.retired(house_dir, kinds)
    for path, doc in _chain(house_dir, sid):
        for number, op in enumerate(doc["operations"], 1):
            if why := _operate(op, elements, gone, kinds):
                raise StateError(f"{spec.at(path, op if isinstance(op, dict) else doc, 'operations')}: operation {number}: {why}")
        for number, check in enumerate(doc.get("checks", []), 1):
            if why := _check(check, "field", partial(_as_written, elements, kinds)):
                raise StateError(f"{spec.at(path, check if isinstance(check, dict) else doc, 'checks')}: check {number}: {why}")
    return elements, gone


def derived_house(house_dir, kinds, sealed, sid):
    """The state `sid` of a house as a `query.View`, checked; the folder itself for no state or `as-built`."""
    house_dir = Path(house_dir)
    if sid in (None, AS_BUILT):
        return house_dir
    before = query.plain_index(house_dir, kinds)
    elements, gone = apply(house_dir, kinds, sid, before)
    label, problems = f"{house_dir}/states/{sid}", []  # what is wrong with the state as a whole is in no one file of it
    held = {eid: (kind, data, label) for eid, (kind, data) in sorted(elements.items())}
    spec.check_elements([(label, kind, place, data) for place, (kind, data, _) in enumerate(held.values())], gone, kinds,
                        {s.lower() for s in sealed}, problems)
    if problems:
        raise StateError(*sorted(problems))
    view = query.View(query.meta(house_dir), held, before, gone - spec.retired(house_dir, kinds))
    state = _document(house_dir / "states" / sid / "state.yml", STATE_KEYS, {"base", "changes"})
    if "checks" in state:
        sides = partial(_worked_out, export.build(view, kinds)["derived"])
        found = [(n, _check(check, "derived", sides)) for n, check in enumerate(state["checks"], 1)]
        if bad := [f"{label}: check {n}: {why}" for n, why in found if why]:
            raise StateError(*bad)
    return view


def validate_states(house_dir, kinds, sealed, media_hashes=None):
    """Problems of every state of a house (whose as-built spec is valid)."""
    base = Path(house_dir) / "states"
    if base.is_symlink():
        return [f"{base}: must not be a symlink"]
    problems = set()
    for entry in sorted(base.iterdir()) if base.is_dir() else []:
        if not entry.is_dir() or entry.is_symlink():
            if entry.is_symlink() or spec.is_yaml(entry.name):
                problems.add(f"{entry}: states/ holds one folder per state")
            continue
        if not spec.SLUG.fullmatch(entry.name) or entry.name == AS_BUILT:
            problems.add(f"{entry}: a state folder is a lowercase slug other than `{AS_BUILT}`")
            continue
        if not (entry / "state.yml").is_file():
            problems.add(f"{entry}: needs a state.yml")
            continue
        try:
            view = derived_house(house_dir, kinds, sealed, entry.name)
            if media_hashes is not None:
                media = ((f"{entry}: {eid}", item) for eid, (kind, item, _) in view.elements.items() if kind == "media")
                problems.update(decisions.media_problems(media, media_hashes))
        except StateError as e:
            problems.update(e.problems)
    return sorted(problems)


def _touched(before, after, moved, kinds):
    """Lines `touched<TAB>id<TAB>through` for the direct neighbours of the `moved` ids that did not change themselves: `op-1.wall`
    when a moved element refers to it (before or after the change), `circuit -> cir-1` when it refers to a moved one."""
    every, through = {**before, **after}, {}
    for eid, (kind, data, _) in [*before.items(), *after.items()]:
        for where, target in query.references(kind, data, kinds):
            climbs = kind == "stairs" and target in moved  # a stair does not only stand in its levels: it is as high as they are apart
            if (eid in moved) == (target in moved) or target not in every or (CONTAINERS & {kind, every[target][0]} and not climbs):
                continue
            field = LIST_INDEX.sub("", where)
            other, why = (target, f"{eid}.{field}") if eid in moved else (eid, f"{field} -> {target}")
            through.setdefault(other, set()).add(why)
    return [f"touched\t{e}\t{', '.join(sorted(why))}" for e, why in sorted(through.items())]


def _worked_out_anew(view, kinds):
    """Lines `derived<TAB>id<TAB>name before -> after` for each derived value of an element that stays, where the two read differently, then
    `open<TAB>id<TAB>what` for what is newly in doubt about a post, a beam or a brace."""
    built = query.View(view.meta, view.before, view.before)
    before, after = (export.build(house, kinds) for house in (built, view))
    ids = [{item["id"] for items in found["elements"].values() for item in items} for found in (before, after)]
    out = []
    for eid in sorted(set.intersection(*ids)):
        old, new = ({name: value["si"] for name, value in found["derived"].get(eid, {}).items()} for found in (before, after))
        said = [(name, figures.said(name, old.get(name)), figures.said(name, new.get(name))) for name in sorted({**old, **new})]
        if said := [f"{name} {one} -> {other}" for name, one, other in said if one != other]:
            out.append(f"derived\t{eid}\t{', '.join(said)}")
    old, new = view.before, view.elements
    for eid in sorted(new):
        known = supports.doubts(eid, old) if eid in old else []
        out += [f"open\t{eid}\t{doubt}" for doubt in supports.doubts(eid, new) if doubt not in known]
    return out


def _short(value):
    """A value in a few words, or None: an outline, layers and a long text are only named."""
    if isinstance(value, dict):
        return None
    if isinstance(value, bool):
        return str(value).lower()
    if isinstance(value, list):
        words = [_short(v) for v in value]
        text = None if None in words else f"[{', '.join(words)}]"
    else:
        text = "not given" if value is None else " ".join(str(value).split())
    return text if text is not None and len(text) <= SHORT else None


def _change(key, *values):
    """`field old -> new`, or only the field of what is long, or free text that may say anything."""
    old, new = (None if key == "notes" or key.startswith("x-") else _short(v) for v in values)
    return key if None in (old, new) else f"{key} {old} -> {new}"


def diff(view, kinds):
    """Changes, neighbours and derived values from the two snapshots of a checked state."""
    if not isinstance(view, query.View):
        return []
    before, after = view.before, view.elements
    out = [f"added\t{e}\t{after[e][0]}" for e in sorted(after.keys() - before.keys())]
    for e in sorted(after.keys() & before.keys()):
        old, new = before[e][1], after[e][1]
        if fields := _differ(old, new):
            out.append(f"changed\t{e}\t{', '.join(_change(key, old.get(key), new.get(key)) for key in fields)}")
    out += [f"removed\t{e}\t{before[e][0]}" for e in sorted(before.keys() - after.keys())]
    out += _touched(before, after, {line.split("\t")[1] for line in out}, kinds)
    return out + _worked_out_anew(view, kinds)
