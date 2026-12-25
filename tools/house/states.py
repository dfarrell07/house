"""Future states (docs/spec-format.md "Future states"): change sets applied to the as-built spec, never stored.

`states/<state-id>/state.yml` names a base (`as-built` or another state) and its change sets in order;
`states/<state-id>/changes/<cs-id>.yml` holds `add`, `set` and `remove` operations by element id. `set` and `remove` record
what they expect to find and fail on a mismatch. The derived spec is written to a temporary folder only, so the same
validator (`spec.validate_house`) and the same readers serve it. Sealed words are refused by that validator, which scans
every YAML file of a house. A problem never repeats a value from a file.
"""

import contextlib
import json
import math
import re
import tempfile
from decimal import Decimal
from pathlib import Path

import yaml

from . import export, query, spec, units
from .redact import known_prefixes, shown_id, shown_name, shown_value

AS_BUILT = "as-built"
CHANGE_SET = re.compile(r"^cs(-[a-z0-9]+)+$", re.ASCII)
STATE_KEYS = {"schema_version", "name", "notes", "base", "changes", "checks"}
DERIVED_CHECK_KEYS = {"id", "derived", "is", "value"}
CHANGE_KEYS = {"schema_version", "intent", "rationale", "operations", "checks"}
CHANGE_REQUIRED = CHANGE_KEYS - {"checks"}
CHECK_KEYS = {"id", "field", "is", "value"}
COMPARE = {"lt": lambda a, b: a < b, "le": lambda a, b: a <= b, "eq": lambda a, b: a == b,
           "ge": lambda a, b: a >= b, "gt": lambda a, b: a > b}
OP_KEYS = {"add": {"op", "kind", "element"}, "set": {"op", "id", "expect", "to"}, "remove": {"op", "id", "expect"}}
YAML_SUFFIXES = (".yml", ".yaml")
CONTAINERS = {"buildings", "levels"}  # everything stands in them, so `diff` never counts them as touched or touching
LIST_INDEX = re.compile(r"\[[0-9]+\]")


class StateError(Exception):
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
    doc = spec._read(path, problems)
    if problems:
        raise StateError(*problems)
    if not isinstance(doc, dict) or not spec._is_one(doc.get("schema_version")):
        raise StateError(f"{path}: needs schema_version: 1")
    problems = [f"{path}: unknown key {shown_name(k)}" for k in doc if k not in keys]
    problems += [f"{path}: missing key {k!r}" for k in sorted(required) if k not in doc]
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
    if "checks" in doc and (not isinstance(doc["checks"], list) or not doc["checks"]):
        raise StateError(f"{path}: checks must be a non-empty list when present")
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
        if extra.suffix.lower() in YAML_SUFFIXES and extra not in wanted:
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
        if "checks" in cs and (not isinstance(cs["checks"], list) or not cs["checks"]):
            raise StateError(f"{cs_path}: checks must be a non-empty list when present")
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


def _operate(op, elements, gone, kinds):
    """Apply one operation to `elements` (id -> (kind, data)); return why it cannot be applied, else None."""
    if not isinstance(op, dict) or not isinstance(op.get("op"), str) or op["op"] not in OP_KEYS:
        return "needs `op`: add, set or remove"
    name = op["op"]
    if set(op) != OP_KEYS[name]:
        return f"a {name} operation takes exactly {', '.join(sorted(OP_KEYS[name]))}"
    sealed = {k["prefix"] for k in kinds.values() if k.get("sealed")}
    if name == "add":
        kind, element = op["kind"], op["element"]
        if not isinstance(kind, str) or kind not in kinds:
            return f"unknown kind {shown_name(kind)}"
        if kinds[kind].get("sealed"):
            return f"kind {kind!r} is sealed: its elements belong in sealed bundles only"
        eid = element.get("id") if isinstance(element, dict) else None
        if not isinstance(eid, str) or not spec.ID.fullmatch(eid) or eid.split("-")[0] != kinds[kind]["prefix"]:
            return f"the element needs an id starting {kinds[kind]['prefix']}-, got {shown_id(eid)}"
        if eid in elements:
            return f"{shown_id(eid)} already exists"
        if eid in gone:
            return f"{shown_id(eid)} was removed or retired: an id is never reused"
        elements[eid] = (kind, query.plain(element))
        return None
    eid = op["id"]
    if not isinstance(eid, str) or eid not in elements:
        if isinstance(eid, str) and eid.split("-")[0] in sealed:
            return "plain data cannot refer to a sealed kind"
        return f"no element {shown_id(eid)}"
    kind, data = elements[eid]
    expect = op["expect"]
    if name == "remove":
        current = {k: v for k, v in data.items() if k != "id"}
        if not isinstance(expect, dict):
            return "`expect` must be the element's fields, all of them, without `id`"
        fields = current.keys() | expect.keys()
        differ = sorted(k for k in fields if k not in current or k not in expect or not _same(current[k], expect[k]))
        if differ:
            return f"{shown_id(eid)} is not what `expect` says (fields: {', '.join(map(shown_name, differ))})"
        del elements[eid]
        gone.add(eid)
        return None
    to = op["to"]
    if not isinstance(expect, dict) or not isinstance(to, dict) or not to or expect.keys() != to.keys() or "id" in to:
        return "`expect` and `to` must name the same fields (at least one, never `id`)"
    differ = sorted(k for k in expect if not _same(data.get(k), expect[k]))  # an absent field reads as null
    if differ:
        return f"{shown_id(eid)} is not what `expect` says (fields: {', '.join(map(shown_name, differ))})"
    new = {**data, **query.plain(to)}
    elements[eid] = (kind, {k: v for k, v in new.items() if v is not None or k not in to})  # `to: null` drops the field
    return None


def _check(check, elements):
    """Why a `checks:` entry does not hold after a change set, else None. Quantities compare in SI; other values compare as written."""
    if not isinstance(check, dict) or set(check) != CHECK_KEYS:
        return f"a check takes exactly {', '.join(sorted(CHECK_KEYS))}"
    eid, field, how, want = check["id"], check["field"], check["is"], check["value"]
    if not isinstance(how, str) or how not in COMPARE:
        return f"`is` must be one of {', '.join(COMPARE)}"
    if not isinstance(field, str) or field == "id":
        return "`field` must name a field other than `id`"
    entry = elements.get(eid) if isinstance(eid, str) else None
    if entry is None:
        return f"check: no element {shown_id(eid)} after this change set"
    have = entry[1].get(field)
    if have is None:
        return f"check: {shown_id(eid)} has no field {shown_name(field)}"
    try:
        a, b = units.parse(have), units.parse(want)
        if a[2] != b[2]:
            return f"check: {shown_id(eid)}.{shown_name(field)} is a {a[2]}, the value is a {b[2]}"
        a, b = units.to_si(have), units.to_si(want)
    except units.UnitError:
        if how != "eq":
            return f"check: `{how}` compares quantities, and {shown_id(eid)}.{shown_name(field)} or the value is not one"
        a, b = None, None
        if not _same(have, want):
            return f"check failed: {shown_id(eid)}.{shown_name(field)} is {shown_value(have)}, expected {shown_value(want)}"
    if a is not None and not COMPARE[how](a, b):
        return (f"check failed: {shown_id(eid)}.{shown_name(field)} is {shown_value(have)}, "
                f"expected it {how} {shown_value(want)}")
    return None


def _derived_check(check, derived):
    """Why a state-level check on a derived value does not hold, else None. `derived` is the export's `derived` mapping."""
    if not isinstance(check, dict) or set(check) != DERIVED_CHECK_KEYS:
        return f"a check takes exactly {', '.join(sorted(DERIVED_CHECK_KEYS))}"
    eid, name, how, want = check["id"], check["derived"], check["is"], check["value"]
    if not isinstance(how, str) or how not in COMPARE:
        return f"`is` must be one of {', '.join(COMPARE)}"
    entry = derived.get(eid) if isinstance(eid, str) else None
    if not isinstance(name, str) or entry is None or name not in entry:
        return f"check: {shown_id(eid)} has no derived value {shown_name(name)}"
    shape = entry[name]
    if not isinstance(shape, dict) or isinstance(shape.get("si"), bool) or not isinstance(shape.get("si"), int | float) \
            or not isinstance(shape.get("unit"), str):
        return f"check: {shown_id(eid)}.{shown_name(name)} has no number (a capacity of zero or an overflow)"
    have, unit = float(shape["si"]), shape["unit"]
    try:
        if unit == "1":  # a ratio is written as a plain number
            if isinstance(want, bool) or not isinstance(want, int | float) or not math.isfinite(want):
                return f"check: {shown_id(eid)}.{shown_name(name)} is a ratio: the value is a plain number"
            goal = float(want)
        else:
            goal = float(units.to_si(want, units.UNITS[unit][0]))
    except (units.UnitError, KeyError, OverflowError):
        return (f"check: the value does not fit {shown_id(eid)}.{shown_name(name)} "
                "(a quantity of the same dimension, or a plain number for a ratio)")
    near = math.isclose(have, goal, rel_tol=1e-9, abs_tol=1e-12)
    holds = {"eq": near, "lt": have < goal and not near, "gt": have > goal and not near,
             "le": have < goal or near, "ge": have > goal or near}[how]
    return None if holds else f"check failed: {shown_id(eid)}.{shown_name(name)} is not {how} the value"


def as_built(house_dir, kinds):
    """id -> (kind, data) of the plain spec (the caller has validated it)."""
    return {e: (v["kind"], query.plain(v["data"])) for e, v in query.index(house_dir).items()
            if v["kind"] in kinds and not kinds[v["kind"]].get("sealed")}


def apply(house_dir, kinds, sid):
    """(elements of the state, ids that may not be used again)."""
    house_dir = Path(house_dir)
    known_prefixes(k["prefix"] for k in kinds.values() if not k.get("sealed"))
    elements = as_built(house_dir, kinds)
    gone = spec._retired(house_dir / spec.RETIRED, kinds, set(), [])
    for path, doc in _chain(house_dir, sid):
        for number, op in enumerate(doc["operations"], 1):
            why = _operate(op, elements, gone, kinds)
            if why:
                raise StateError(f"{path}:{getattr(op, 'line', doc.lines.get('operations'))}: operation {number}: {why}")
        for number, check in enumerate(doc.get("checks", []), 1):
            why = _check(check, elements)
            if why:
                raise StateError(f"{path}:{getattr(check, 'line', doc.lines.get('checks'))}: check {number}: {why}")
    return elements, gone


class _Dumper(yaml.SafeDumper):
    """Writes what `spec.Loader` reads back unchanged: no aliases, and floats without an exponent."""

    def ignore_aliases(self, data):
        return True


def _float(dumper, x):
    text = format(Decimal(repr(x)), "f") if math.isfinite(x) else ("-" if x < 0 else "") + "1" + "0" * 400
    return dumper.represent_scalar("tag:yaml.org,2002:float", text if "." in text else text + ".0")


_Dumper.add_representer(float, _float)


def _write(path, doc):
    path.write_text(yaml.dump(doc, Dumper=_Dumper, sort_keys=False, allow_unicode=True), encoding="utf-8")


@contextlib.contextmanager
def derived_house(house_dir, kinds, sealed, sid):
    """A house folder holding the state `sid`, validated; the real folder for no state or `as-built`."""
    house_dir = Path(house_dir)
    if sid in (None, AS_BUILT):
        yield house_dir
        return
    elements, gone = apply(house_dir, kinds, sid)
    with tempfile.TemporaryDirectory(prefix="house-state.") as tmp:
        folder = Path(tmp) / house_dir.name
        (folder / "spec").mkdir(parents=True)
        (folder / "house.yml").write_bytes((house_dir / "house.yml").read_bytes())
        _write(folder / spec.RETIRED, {"schema_version": 1, "retired": [{"id": e} for e in sorted(gone)]})
        for kind in sorted({k for k, _ in elements.values()}):
            _write(folder / "spec" / f"{kind}.yml", {"schema_version": 1, kind: [d for _, (k, d) in sorted(elements.items()) if k == kind]})
        problems = spec.validate_house(folder, kinds, sealed)
        if problems:  # the temporary file and line mean nothing to a reader: name the state instead
            where = re.compile("^" + re.escape(str(folder)) + r"[^:]*(:[0-9]+)?: ")
            label = f"{house_dir}/states/{sid}: "
            raise StateError(*sorted(label + where.sub("", p).replace(str(folder), str(house_dir)) for p in problems))
        wanted = _document(house_dir / "states" / sid / "state.yml", STATE_KEYS, {"base", "changes"}).get("checks")
        if wanted:
            derived = json.loads(export.render(folder, kinds, sid))["derived"]
            bad = [f"{house_dir}/states/{sid}: check {n}: {why}" for n, c in enumerate(wanted, 1) if (why := _derived_check(c, derived))]
            if bad:
                raise StateError(*bad)
        yield folder


def validate_states(house_dir, kinds, sealed):
    """Problems of every state of a house (whose as-built spec is valid)."""
    base = Path(house_dir) / "states"
    if base.is_symlink():
        return [f"{base}: must not be a symlink"]
    problems = set()
    for entry in sorted(base.iterdir()) if base.is_dir() else []:
        if not entry.is_dir() or entry.is_symlink():
            if entry.is_symlink() or entry.suffix.lower() in YAML_SUFFIXES:
                problems.add(f"{entry}: states/ holds one folder per state")
            continue
        if not spec.SLUG.fullmatch(entry.name) or entry.name == AS_BUILT:
            problems.add(f"{entry}: a state folder is a lowercase slug other than `{AS_BUILT}`")
            continue
        if not (entry / "state.yml").is_file():
            problems.add(f"{entry}: needs a state.yml")
            continue
        try:
            with derived_house(house_dir, kinds, sealed, entry.name):
                pass
        except StateError as e:
            problems.update(e.problems)
    return sorted(problems)


def _touched(before, after, moved, kinds):
    """Lines `touched<TAB>id<TAB>through` for the direct neighbours of the `moved` ids that did not change themselves: `op-1.wall`
    when a moved element refers to it (before or after the change), `circuit -> cir-1` when it refers to a moved one."""
    every, through = {**before, **after}, {}
    for eid, (kind, data) in [*before.items(), *after.items()]:
        for where, target in query.references({"kind": kind, "data": data}, kinds):
            climbs = kind == "stairs" and target in moved  # a stair does not only stand in its levels: it is as high as they are apart
            if (eid in moved) == (target in moved) or target not in every or (CONTAINERS & {kind, every[target][0]} and not climbs):
                continue
            field = LIST_INDEX.sub("", where)
            other, why = (target, f"{eid}.{field}") if eid in moved else (eid, f"{field} -> {target}")
            through.setdefault(other, set()).add(why)
    return [f"touched\t{e}\t{', '.join(sorted(why))}" for e, why in sorted(through.items())]


def diff(house_dir, kinds, sid):
    """Lines `added|changed|removed<TAB>id<TAB>kind or changed fields`, comparing the state with as-built, then `_touched`."""
    before = {} if sid in (None, AS_BUILT) else as_built(house_dir, kinds)
    after = {} if sid in (None, AS_BUILT) else apply(house_dir, kinds, sid)[0]
    out = [f"added\t{e}\t{after[e][0]}" for e in sorted(after.keys() - before.keys())]
    for e in sorted(after.keys() & before.keys()):
        old, new = before[e][1], after[e][1]
        fields = sorted(k for k in old.keys() | new.keys() if k not in old or k not in new or not _same(old[k], new[k]))
        if fields:
            out.append(f"changed\t{e}\t{', '.join(fields)}")
    out += [f"removed\t{e}\t{before[e][0]}" for e in sorted(before.keys() - after.keys())]
    return out + _touched(before, after, {line.split("\t")[1] for line in out}, kinds)
