"""Load and validate a house spec: strict YAML, stable ids, unit-explicit quantities, resolvable references.

Rules (docs/foundation.md section 5): every element has a unique `id` of the form `<prefix>-<slug>` where the prefix
belongs to its kind; a field the kind declares as a quantity must be `<number> <unit>` of that dimension; a field the kind
declares as a reference must name an existing id of the right kind; keys that belong only in sealed data are refused at any
depth, in any plain file. A problem is always reported, never a traceback.
"""

import datetime
import difflib
import re
import tomllib
from pathlib import Path

import yaml

from . import checks, geometry, units
from .redact import known_prefixes, shown_id, shown_name, shown_value

ID = re.compile(r"^[a-z]+(?:-[a-z0-9]+)+$", re.ASCII)
SLUG = re.compile(r"^[a-z][a-z0-9-]*$", re.ASCII)
UUID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$", re.ASCII)


def is_id(v, *prefixes):
    """Whether `v` is an element id that starts with one of these kind prefixes."""
    return isinstance(v, str) and bool(ID.fullmatch(v)) and v.split("-")[0] in prefixes


class Loader(yaml.SafeLoader):
    """YAML 1.2-style scalars: only true/false are booleans, decimal integers and floats, no dates, no base-60, no merge
    keys, no aliases, no duplicate keys, only text keys. Everything else stays a string (quantities are strings)."""


Loader.yaml_implicit_resolvers = {
    ch: [(tag, rx) for tag, rx in res if tag == "tag:yaml.org,2002:null"]
    for ch, res in yaml.SafeLoader.yaml_implicit_resolvers.items()
}
Loader.add_implicit_resolver("tag:yaml.org,2002:bool", re.compile(r"^(?:true|false)$"), list("tf"))
Loader.add_implicit_resolver("tag:yaml.org,2002:int", re.compile(r"^-?(?:0|[1-9][0-9]*)$"), list("-0123456789"))
Loader.add_implicit_resolver("tag:yaml.org,2002:float", re.compile(r"^-?(?:0|[1-9][0-9]*)\.[0-9]+$"), list("-0123456789"))


class Map(dict):
    """A mapping that remembers its source line and the line of each key (for error messages)."""

    line = None
    lines = {}


def _loc(path, line):
    return f"{path}:{line}" if line else f"{path}"


class _At:
    def __init__(self, line):
        self.line = line


def _construct_mapping(loader, node, deep=False):
    seen = set()
    lines = {}
    for key_node, _ in node.value:
        key = loader.construct_object(key_node, deep=True)
        if not isinstance(key, str):
            raise yaml.constructor.ConstructorError(None, None, f"keys must be text, got {shown_value(key)}", key_node.start_mark)
        if key in seen:
            raise yaml.constructor.ConstructorError(None, None, f"duplicate key {shown_name(key)}", key_node.start_mark)
        seen.add(key)
        lines[key] = key_node.start_mark.line + 1
    result = Map(yaml.SafeLoader.construct_mapping(loader, node, deep))
    result.line, result.lines = node.start_mark.line + 1, lines
    return result


def _compose_node(self, parent, index):
    if self.check_event(yaml.events.AliasEvent):
        raise yaml.composer.ComposerError(None, None, "aliases are not allowed", self.peek_event().start_mark)
    event = self.peek_event()
    if getattr(event, "tag", None):  # !!set, !!omap, !!int x ...: types the scan does not walk
        raise yaml.composer.ComposerError(None, None, f"explicit tag {shown_name(event.tag)} is not allowed", event.start_mark)
    return yaml.SafeLoader.compose_node(self, parent, index)


Loader.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, _construct_mapping)
Loader.compose_node = _compose_node


def load_yaml(path):
    with open(path, encoding="utf-8") as f:
        return yaml.load(f, Loader=Loader)  # noqa: S506 - Loader subclasses SafeLoader


def is_yaml(name):
    return name.lower().endswith((".yml", ".yaml"))


def yaml_files(folder):
    """Every YAML file under a folder at any depth, one that is called only `.yml` included."""
    return sorted(p for p in folder.rglob("*") if is_yaml(p.name) and p.is_file())


KIND_NAME = re.compile(r"^[a-z][a-z_]*$", re.ASCII)
ANY = "*"  # a reference field may name `*`: any element of a plain kind
PREFIX = re.compile(r"^[a-z]+$", re.ASCII)
FIELD_NAME = re.compile(r"^[a-z][a-z0-9_]*$", re.ASCII)  # no hyphen: `x-...` keys stay a separate, free-form space
TYPES = {"text", "int", "bool", "date", "sha256", "point2", "polyline2", "polygon2"}
FIELD_KEYS = {"type", "dim", "ref", "min", "max", "enum", "items", "many"}
KIND_KEYS = {"prefix", "required", "fields", "sealed"}


def load_kinds(path):
    """Read kinds.toml: each table is a kind; `[common.fields]` are added to every kind (a kind may not redefine one)."""
    with open(path, "rb") as f:
        raw = tomllib.load(f)
    if raw.pop("kinds_version", None) != 1:
        raise ValueError(f"{path}: kinds_version must be 1")
    common_table = raw.pop("common", {})
    if set(common_table) - {"fields"}:
        raise ValueError(f"{path}: [common] takes only `fields`, not {', '.join(sorted(set(common_table) - {'fields'}))}")
    common = common_table.get("fields", {})
    for name, kind in raw.items():
        if isinstance(kind, dict):
            clash = sorted(set(common) & set(kind.get("fields", {})))
            if clash:
                raise ValueError(f"{path}: kind {name!r} redefines common field(s) {', '.join(clash)}")
            kind["fields"] = {**common, **kind.get("fields", {})}
    return raw


def _schema_problems(schema, where, prefixes, problems, nested=False):
    """Check one `fields`/`required` pair (a kind or a nested item schema)."""
    if nested and set(schema) - {"fields", "required"}:
        problems.append(f"{where}: items takes only fields and required, not {', '.join(sorted(set(schema) - {'fields', 'required'}))}")
    fields = schema.get("fields", {})
    if not isinstance(fields, dict):
        problems.append(f"{where}: fields must be a table")
        return
    req = schema.get("required", [])
    if not isinstance(req, list) or any(r not in fields for r in req):
        problems.append(f"{where}: required must list declared fields")
    for name, fs in fields.items():
        w = f"{where}.{name}"
        if not FIELD_NAME.fullmatch(name) or name == "id":
            problems.append(f"{w}: field names are lowercase words (letters, digits, _), and `id` is implicit")
            continue
        if not isinstance(fs, dict) or set(fs) - FIELD_KEYS:
            problems.append(f"{w}: a field is a table with only {', '.join(sorted(FIELD_KEYS))}")
            continue
        if "many" in fs and not isinstance(fs["many"], bool):
            problems.append(f"{w}: many must be true or false")
        shapes = [k for k in ("dim", "ref", "enum", "items", "type") if k in fs]
        if len(shapes) != 1:
            problems.append(f"{w}: needs exactly one of type, dim, ref, enum, items")
            continue
        shape = shapes[0]
        if shape == "type" and fs["type"] not in TYPES:
            problems.append(f"{w}: type must be one of {', '.join(sorted(TYPES))}")
        elif shape == "dim":
            if fs["dim"] not in units.DIMENSIONS:
                problems.append(f"{w}: unknown dimension {fs['dim']!r}")
            for bound in ("min", "max"):
                if bound in fs:
                    try:
                        units.parse(fs[bound], fs["dim"])
                    except units.UnitError as e:
                        problems.append(f"{w}: {bound}: {e}")
        elif shape == "ref" and fs["ref"] != ANY and fs["ref"] not in prefixes:
            problems.append(f"{w}: ref {fs['ref']!r} is not a kind prefix")
        elif shape == "enum" and (not isinstance(fs["enum"], list) or not fs["enum"]
                                  or not all(isinstance(v, str) for v in fs["enum"])):
            problems.append(f"{w}: enum must be a non-empty list of text")
        elif shape == "items":
            if not isinstance(fs["items"], dict):
                problems.append(f"{w}: items must be a table")
            else:
                _schema_problems(fs["items"], w, prefixes, problems, nested=True)
        if shape in ("dim", "type") and "min" in fs and "max" in fs and not any(p.startswith(f"{w}:") for p in problems):
            try:
                low, high = ((units.to_si(fs[b], fs["dim"]) for b in ("min", "max")) if shape == "dim"
                             else (fs["min"], fs["max"]))
                if low > high:
                    problems.append(f"{w}: min is above max")
            except (units.UnitError, TypeError):
                pass  # already reported
        if ("min" in fs or "max" in fs) and shape not in ("dim", "type"):
            problems.append(f"{w}: min and max apply to dim and int fields only")
        if shape == "type" and fs["type"] == "int":
            for bound in ("min", "max"):
                if bound in fs and type(fs[bound]) is not int:
                    problems.append(f"{w}: {bound} must be an integer")
        elif shape == "type" and ("min" in fs or "max" in fs):
            problems.append(f"{w}: min and max apply to dim and int fields only")


def validate_kinds(kinds):
    """Problems in the kinds table itself: unique lowercase prefixes, refs naming real prefixes, typed fields."""
    problems = []
    seen = {}
    for name, kind in kinds.items():
        if not isinstance(kind, dict) or not KIND_NAME.fullmatch(name):
            problems.append(f"kind {name!r}: must be a table with a lowercase name")
            continue
        if set(kind) - KIND_KEYS:
            problems.append(f"kind {name}: unknown key(s) {', '.join(sorted(set(kind) - KIND_KEYS))}")
        prefix = kind.get("prefix")
        if not isinstance(prefix, str) or not PREFIX.fullmatch(prefix):
            problems.append(f"kind {name}: prefix must be lowercase letters")
        elif prefix in seen:
            problems.append(f"kind {name}: prefix {prefix!r} already used by {seen[prefix]}")
        else:
            seen[prefix] = name
        if "sealed" in kind and not isinstance(kind["sealed"], bool):
            problems.append(f"kind {name}: sealed must be true or false")
    for name, kind in kinds.items():
        if isinstance(kind, dict):
            _schema_problems(kind, f"kind {name}", seen, problems)
    return sorted(problems)


def sealed_word_fields(kinds, sealed):
    """Declared field names of plain kinds that are made of a sealed word (they belong in a sealed kind)."""
    found = []

    def walk(schema, where):
        for name, fs in schema.get("fields", {}).items():
            if _is_sealed_key(name, sealed):
                found.append(f"{where}.{name}")
            if isinstance(fs, dict) and isinstance(fs.get("items"), dict):
                walk(fs["items"], f"{where}.{name}")

    for name, kind in kinds.items():
        if isinstance(kind, dict) and not kind.get("sealed"):
            walk(kind, f"kind {name}")
    return found


def _read(path, problems):
    try:
        return load_yaml(path)
    except (OSError, UnicodeDecodeError, TypeError, ValueError, KeyError, RecursionError, yaml.YAMLError) as e:
        problems.append(f"{path}: {str(e).splitlines()[0][:200] if str(e) else type(e).__name__}")
        return None


def _is_one(v):
    return type(v) is int and v == 1


KEY = re.compile(r"^[a-z_][a-z0-9_-]*$", re.ASCII)


def _is_sealed_key(key, sealed):
    """A key is sealed-only when it is, or is made of, a sealed word: `address`, `street_address`, `homeaddress`. Short
    words (lat, lon, safe) match as a whole `_`/`-` part only."""
    low = key.lower()
    parts = re.split(r"[_-]", low)
    squashed = re.sub(r"[_-]", "", low)  # door-code, doorcode and door_code are one key
    return any(s in parts or (len(s) >= 5 and re.sub(r"[_-]", "", s) in squashed) for s in sealed)


def _sealed_keys(node, sealed, where, problems):
    """Every key at any depth. Keys are plain ASCII words (`[a-z_][a-z0-9_-]*` after lower-casing): look-alike Unicode and
    padding are refused, so they cannot slip a sealed word past the match."""
    if isinstance(node, dict):
        for k, v in node.items():
            if not KEY.fullmatch(str(k).lower()):
                problems.append(f"{where}: key {shown_name(k)} must be ASCII letters, digits, _ or -")
            elif _is_sealed_key(str(k), sealed):
                problems.append(f"{where}: key {shown_name(str(k).lower())} belongs in sealed data only")
            _sealed_keys(v, sealed, where, problems)
    elif isinstance(node, list):
        for v in node:
            _sealed_keys(v, sealed, where, problems)


def _is_todo(v):
    return isinstance(v, str) and v.strip() == "TODO"


class _Check:
    """One pass over the parsed files of a house: every key must be declared, every value of the declared shape."""

    def __init__(self, kinds, sealed, elements, problems):
        self.kinds, self.sealed, self.elements, self.problems = kinds, sealed, elements, problems
        self.sealed_prefixes = {k["prefix"] for k in kinds.values() if k.get("sealed")}

    def err(self, f, node, msg):
        self.problems.append(f"{_loc(f, getattr(node, 'line', None))}: {msg}")

    def scan(self, f, node):
        _sealed_keys(node, self.sealed, str(f), self.problems)

    def item(self, f, item, schema, label, top=False):
        fields = schema.get("fields", {})
        for key, value in item.items():
            if top and key == "id":
                continue
            if key in fields:
                n = len(self.problems)
                self.field(f, _At(item.lines.get(key)), value, fields[key], f"{label}.{key}")
                if len(self.problems) > n and isinstance(value, (dict, list)):
                    self.scan(f, value)
            elif isinstance(key, str) and key.startswith("x-"):
                self.scan(f, {key: value})
            else:
                near = difflib.get_close_matches(str(key), list(fields), n=1)
                hint = f"; did you mean {near[0]!r}?" if near else ""
                self.err(f, _At(item.lines.get(key)), f"{label}: unknown field {shown_name(key)}{hint}")
                self.scan(f, {key: value})
        for key in schema.get("required", []):
            if key not in item:
                self.err(f, item, f"{label}: missing required field {key!r}")
            elif fields[key].get("many") and item[key] == []:
                self.err(f, _At(item.lines.get(key)), f"{label}.{key}: must not be empty")

    def field(self, f, item, v, fs, where):
        if not fs.get("many"):
            return self.one(f, item, v, fs, where)
        if not isinstance(v, list):
            return self.err(f, item, f"{where}: must be a list, got {shown_value(v)}")
        for i, x in enumerate(v):
            self.one(f, item, x, fs, f"{where}[{i}]")
            if "ref" in fs and isinstance(x, str) and x in v[:i]:
                self.err(f, item, f"{where}[{i}]: duplicate reference {shown_id(x)}")

    def one(self, f, item, v, fs, where):
        if _is_todo(v):
            self.err(f, item, f"{where}: placeholder TODO is not filled in")
        elif "ref" in fs:
            self.ref(f, item, v, fs["ref"], where)
        elif "dim" in fs:
            self.quantity(f, item, v, fs, where)
        elif "enum" in fs:
            if v not in fs["enum"]:
                self.err(f, item, f"{where}: {shown_value(v)} is not one of {', '.join(fs['enum'])}")
        elif "items" in fs:
            if not isinstance(v, dict):
                self.err(f, item, f"{where}: must be a mapping, got {shown_value(v)}")
            else:
                self.item(f, v, fs["items"], where)
        elif fs.get("type") == "date":
            if not isinstance(v, str) or not DATE.fullmatch(v) or not _real_date(v):
                self.err(f, item, f"{where}: must be a calendar date written YYYY-MM-DD, got {shown_value(v)}")
        elif fs.get("type") == "sha256":
            if not isinstance(v, str) or not SHA256.fullmatch(v):
                self.err(f, item, f"{where}: must be 64 lowercase hex digits (a SHA-256), got {shown_value(v)}")
        elif fs.get("type") in GEOMETRY:
            self.shape(f, item, v, fs["type"], where)
        elif fs.get("type") == "bool":
            if type(v) is not bool:
                self.err(f, item, f"{where}: must be true or false, got {shown_value(v)}")
        elif fs.get("type") == "int":
            if type(v) is not int:
                self.err(f, item, f"{where}: must be a whole number, got {shown_value(v)}")
            else:
                for bound, ok in (("min", lambda: v >= fs["min"]), ("max", lambda: v <= fs["max"])):
                    if bound in fs and not ok():
                        self.err(f, item, f"{where}: the value is outside {bound} {fs[bound]}")
        elif not isinstance(v, str):
            self.err(f, item, f"{where}: must be text, got {shown_value(v)}")

    def shape(self, f, item, v, kind, where):
        """A point, an open path or a closed outline in the level's local frame (tools/house/geometry.py)."""
        try:
            pts = [geometry.point(v)] if kind == "point2" else geometry.points(v, 2 if kind == "polyline2" else 3, kind[:-1])
        except geometry.GeometryError as e:
            return self.err(f, item, f"{where}: {e}")
        why = {"point2": lambda: None, "polyline2": lambda: geometry.polyline_problem(pts),
               "polygon2": lambda: geometry.polygon_problem(pts)}[kind]()
        if why:
            self.err(f, item, f"{where}: the {kind[:-1]} {why}")

    def quantity(self, f, item, v, fs, where):
        try:
            si = units.to_si(v, fs["dim"])
        except units.UnitError as e:
            self.err(f, item, f"{where}: {e}")
            return
        if "min" not in fs and si < 0:  # in SI, so -5 degC (268 K) passes and -500 degC does not
            self.err(f, item, f"{where}: the value is negative (declare min to allow it)")
        for bound, below in (("min", True), ("max", False)):
            if bound in fs:
                limit = units.to_si(fs[bound], fs["dim"])
                if (si < limit) if below else (si > limit):
                    self.err(f, item, f"{where}: the value is outside {bound} {fs[bound]}")

    def ref(self, f, item, v, want, where):
        if not isinstance(v, str):
            self.err(f, item, f"{where}: must be one id, got {shown_value(v)}")
        elif v not in self.elements:
            sealed = v.split("-")[0] in self.sealed_prefixes
            self.err(f, item, f"{where}: " + ("plain data cannot refer to a sealed kind" if sealed else f"no element {shown_id(v)}"))
        elif want != ANY and v.split("-")[0] != want:
            self.err(f, item, f"{where}: {shown_id(v)} is not a {want}- id")


DATE = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$", re.ASCII)
SHA256 = re.compile(r"^[0-9a-f]{64}$", re.ASCII)


def _real_date(text):
    try:
        datetime.date.fromisoformat(text)
    except ValueError:
        return False
    return True


GEOMETRY = {"point2", "polyline2", "polygon2"}
RETIRED = "retired.yml"


def _retired(path, kinds, sealed, problems):
    """Ids that were removed and may never come back (`retired.yml`); a missing file means none. Returns the id set."""
    if not path.is_file():
        return set()
    doc = _read(path, problems)
    if doc is None:
        return set()
    _sealed_keys(doc, sealed, str(path), problems)
    if not isinstance(doc, dict) or not _is_one(doc.get("schema_version")) or set(doc) - {"schema_version", "retired"}:
        problems.append(f"{path}: needs schema_version: 1 and a `retired` list only")
        return set()
    prefixes = {k["prefix"] for k in kinds.values() if not k.get("sealed")}  # this file is public
    found = set()
    entries = doc.get("retired", [])
    if not isinstance(entries, list):
        problems.append(f"{path}: retired must be a list")
        return found
    for entry in entries:
        rid = entry.get("id") if isinstance(entry, dict) else None
        if not is_id(rid, *prefixes):
            problems.append(f"{path}: every entry needs an `id` with a known kind prefix, got {shown_id(rid)}")
        elif rid in found:
            problems.append(f"{path}: {shown_id(rid)} is listed twice")
        elif set(entry) - {"id", "on", "by"} or any(not isinstance(v, str) for v in entry.values()):
            problems.append(f"{path}: {shown_id(rid)}: only text `on` (date) and `by` besides `id`")
        else:
            found.add(rid)
    return found


def validate_house(house_dir, kinds, sealed_fields=()):
    """Return a sorted list of problems for one house directory (empty when it is valid)."""
    house_dir = Path(house_dir)
    sealed = {s.lower() for s in sealed_fields}
    known_prefixes(k["prefix"] for k in kinds.values() if not k.get("sealed"))  # a sealed id is never repeated in plain output
    problems = []
    meta_path = house_dir / "house.yml"
    meta = _read(meta_path, problems)
    if meta is None and problems:
        return problems
    if not isinstance(meta, dict):
        return [f"{meta_path}: must be a mapping"]
    _sealed_keys(meta, sealed, str(meta_path), problems)
    mid = meta.get("id")
    if not isinstance(mid, str) or not SLUG.fullmatch(mid):
        problems.append(f"{meta_path}: needs a lowercase slug id")
    elif mid != house_dir.name:
        problems.append(f"{meta_path}: id {mid!r} must equal the directory name {house_dir.name!r}")
    if not isinstance(meta.get("uuid"), str) or not UUID.fullmatch(meta["uuid"]):
        problems.append(f"{meta_path}: needs a fixed `uuid` (IFC identity derives from it)")
    if not _is_one(meta.get("schema_version")):
        problems.append(f"{meta_path}: schema_version must be 1")

    elements = {}  # id -> (kind, file)
    data = {}  # id -> (kind, item, file)
    docs = []
    for other in yaml_files(house_dir):  # any other plain YAML in the house is scanned for sealed keys too
        if (other.relative_to(house_dir).parts[0] not in ("spec", "unlocked", "sealed")
                and other not in (meta_path, house_dir / RETIRED)):
            _sealed_keys(_read(other, problems), sealed, str(other), problems)
    for f in yaml_files(house_dir / "spec"):
        doc = _read(f, problems)
        if doc is None:
            if not any(p.startswith(f"{f}:") for p in problems):
                problems.append(f"{f}: is empty")
            continue
        if not isinstance(doc, dict) or not _is_one(doc.get("schema_version")):
            problems.append(f"{f}: needs schema_version: 1")
            continue
        docs.append((f, doc))
        for kind, items in doc.items():
            if kind == "schema_version":
                continue
            if kind not in kinds:
                problems.append(f"{_loc(f, doc.lines.get(kind))}: unknown kind {shown_name(kind)}")
                _sealed_keys({kind: items}, sealed, str(f), problems)
                continue
            if not isinstance(items, list):
                problems.append(f"{_loc(f, doc.lines.get(kind))}: {kind} must be a list")
                continue
            if kinds[kind].get("sealed"):
                problems.append(f"{_loc(f, doc.lines.get(kind))}: kind {shown_name(kind)} is sealed: "
                                "its elements belong in sealed bundles only")
                continue
            prefix = kinds[kind]["prefix"]
            for item in items:
                eid = item.get("id") if isinstance(item, dict) else None
                if not is_id(eid, prefix):
                    problems.append(f"{_loc(f, getattr(item, 'line', None))}: {kind} element needs an id starting "
                                    f"{prefix}-, got {shown_id(eid)}")
                elif eid in elements:
                    problems.append(f"{_loc(f, item.line)}: duplicate id {shown_id(eid)} (also in {elements[eid][1]})")
                else:
                    elements[eid] = (kind, f)
                    data[eid] = (kind, item, f)

    retired = _retired(house_dir / RETIRED, kinds, sealed, problems)
    for eid in sorted(retired):
        if eid in elements:
            problems.append(f"{elements[eid][1]}: id {shown_id(eid)} is retired in {RETIRED} and cannot be used again")
    check = _Check(kinds, sealed, elements, problems)
    for f, doc in docs:
        for kind, items in doc.items():
            if kind == "schema_version" or kind not in kinds or not isinstance(items, list) or kinds[kind].get("sealed"):
                continue
            for i, item in enumerate(items):
                if not isinstance(item, dict):
                    problems.append(f"{_loc(f, getattr(items, 'line', None))}: {kind} element {i} is not a mapping")
                    continue
                label = item["id"] if is_id(item.get("id"), kinds[kind]["prefix"]) else f"{kind}[{i}]"
                check.item(f, item, kinds[kind], label, top=True)
    checks.run(data, lambda f, item, key, msg: problems.append(f"{_loc(f, item.lines.get(key) or item.line)}: {msg}"), kinds)
    return sorted(problems)
