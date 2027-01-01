"""Load and validate a house spec: strict YAML, stable ids, unit-explicit quantities, resolvable references.

Rules (docs/foundation.md section 5): every element has a unique `id` of the form `<prefix>-<slug>` where the prefix
belongs to its kind; a field the kind declares as a quantity must be `<number> <unit>` of that dimension; a field the kind
declares as a reference must name an existing id of the right kind; keys that belong only in sealed data are refused at any
depth, in any plain file. A problem is always reported, never a traceback.
"""

import copy
import datetime
import difflib
import functools
import re
import tomllib
from pathlib import Path

import yaml

from . import checks, geometry, units
from .redact import ID, known_prefixes, shown_id, shown_name, shown_value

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


def at(path, node, key=None):
    """Where a message points: the line of `key`, else of the mapping. What was not read from a file (a change not saved yet) has none."""
    line = getattr(node, "lines", {}).get(key) or getattr(node, "line", None)
    return f"{path}:{line}" if line else f"{path}"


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


CUT = re.compile(r" #\S")  # after a value: `name: Bedroom #2`


def _compose_node(self, parent, index):
    if self.check_event(yaml.events.AliasEvent):
        raise yaml.composer.ComposerError(None, None, "aliases are not allowed", self.peek_event().start_mark)
    event = self.peek_event()
    if getattr(event, "tag", None):  # !!set, !!omap, !!int x ...: types the scan does not walk
        raise yaml.composer.ComposerError(None, None, "an explicit tag is not allowed", event.start_mark)
    if isinstance(event, yaml.ScalarEvent) and event.implicit[0] and CUT.match(event.end_mark.buffer, event.end_mark.pointer):
        raise yaml.composer.ComposerError(
            None, None, "what follows # is cut off: put the text in quotes, or a space after the # of a comment", event.end_mark)
    return yaml.SafeLoader.compose_node(self, parent, index)


Loader.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, _construct_mapping)
Loader.compose_node = _compose_node


@functools.lru_cache(maxsize=256)
def _node(text):
    """The parsed text of a file. This is most of the work of reading one, and a command reads the same files several times."""
    loader = Loader(text)
    try:
        return loader.get_single_node()
    finally:
        loader.dispose()


def load_yaml(path):
    """What a file holds, new at every call: the caller may change it."""
    node = _node(Path(path).read_text(encoding="utf-8"))
    return None if node is None else Loader("").construct_document(node)


def is_yaml(name):
    return name.lower().endswith((".yml", ".yaml"))


def yaml_files(folder):
    """Every YAML file under a folder at any depth, one that is called only `.yml` included."""
    return sorted(p for p in folder.rglob("*") if is_yaml(p.name) and p.is_file())


KIND_NAME = re.compile(r"^[a-z][a-z_]*$", re.ASCII)
ANY = "*"  # a reference field may name `*`: any element of a plain kind
PREFIX = re.compile(r"^[a-z]+$", re.ASCII)
FIELD_NAME = re.compile(r"^[a-z][a-z0-9_]*$", re.ASCII)  # no hyphen: `x-...` keys stay a separate, free-form space
DATE = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$", re.ASCII)
SHA256 = re.compile(r"^[0-9a-f]{64}$", re.ASCII)


def _is_date(v):
    try:
        return isinstance(v, str) and bool(DATE.fullmatch(v)) and bool(datetime.date.fromisoformat(v))
    except ValueError:
        return False


HALF_SLOT = re.compile(r"([1-9][0-9]?|1[0-9]{2}|200)[ab]")

SCALARS = {  # type -> (whether a value is one, how a message calls it)
    "text": (lambda v: isinstance(v, str), "text"),
    "int": (lambda v: type(v) is int, "a whole number"),
    "bool": (lambda v: type(v) is bool, "true or false"),
    "date": (_is_date, "a calendar date written YYYY-MM-DD"),
    "sha256": (lambda v: isinstance(v, str) and bool(SHA256.fullmatch(v)), "64 lowercase hex digits (a SHA-256)"),
    "slot": (lambda v: type(v) is int and 0 < v <= 200 or isinstance(v, str) and HALF_SLOT.fullmatch(v),
             "a breaker slot from 1 to 200, or half of one such as 7a"),
}
TYPES = {*SCALARS, "point2", "polyline2", "polygon2"}
SHAPES = {"type", "dim", "ref", "enum", "items"}
FIELD_KEYS = SHAPES | {"min", "max", "many"}
KIND_KEYS = {"prefix", "required", "fields", "sealed"}


def _stray(table, known):
    return ", ".join(sorted(set(table) - known))


def load_kinds(path):
    """Read kinds.toml: each table is a kind; `[common.fields]` are added to every kind (a kind may not redefine one)."""
    with open(path, "rb") as f:
        raw = tomllib.load(f)
    if raw.pop("kinds_version", None) != 1:
        raise ValueError(f"{path}: kinds_version must be 1")
    common_table = raw.pop("common", {})
    if not isinstance(common_table, dict):
        raise ValueError(f"{path}: common must be a table")
    if stray := _stray(common_table, {"fields"}):
        raise ValueError(f"{path}: [common] takes only `fields`, not {stray}")
    common = common_table.get("fields", {})
    if not isinstance(common, dict):
        raise ValueError(f"{path}: common fields must be a table")
    for name, kind in raw.items():
        if isinstance(kind, dict):
            fields = kind.get("fields", {})
            if not isinstance(fields, dict):
                raise ValueError(f"{path}: kind {name}: fields must be a table")
            clash = sorted(common.keys() & fields.keys())
            if clash:
                raise ValueError(f"{path}: kind {name!r} redefines common field(s) {', '.join(clash)}")
            kind["fields"] = {**common, **fields}
    return raw


def _bounds_problem(fs):
    """What is wrong with the `min` and `max` of a field, else None."""
    bounds = []
    for bound in (b for b in ("min", "max") if b in fs):
        if "dim" in fs:
            try:
                bounds.append(units.to_si(fs[bound], fs["dim"]))
            except units.UnitError as e:
                return f"{bound}: {e}"
        elif fs.get("type") != "int":
            return "min and max apply to dim and int fields only"
        elif type(fs[bound]) is not int:
            return f"{bound} must be an integer"
        else:
            bounds.append(fs[bound])
    return "min is above max" if bounds != sorted(bounds) else None


def _wanted(ref):
    """The prefixes that a reference may have."""
    return ref if isinstance(ref, list) else [ref]


def _field_problem(fs, prefixes):
    """What is wrong with the table of one field, else None (the fields of nested `items` aside)."""
    if not isinstance(fs, dict) or set(fs) - FIELD_KEYS:
        return f"a field is a table with only {', '.join(sorted(FIELD_KEYS))}"
    if type(fs.get("many", False)) is not bool:
        return "many must be true or false"
    if len(SHAPES & set(fs)) != 1:
        return f"needs exactly one of {', '.join(sorted(SHAPES))}"
    if "type" in fs and (not isinstance(fs["type"], str) or fs["type"] not in TYPES):
        return f"type must be one of {', '.join(sorted(TYPES))}"
    if "dim" in fs and (not isinstance(fs["dim"], str) or fs["dim"] not in units.DIMENSIONS):
        return f"unknown dimension {fs['dim']!r}"
    if "ref" in fs and (not (wanted := _wanted(fs["ref"])) or fs["ref"] != ANY and not {*map(str, wanted)} <= {*prefixes}):
        return f"ref {fs['ref']!r} is not a kind prefix, nor a list of them"
    if "enum" in fs and not (isinstance(fs["enum"], list) and fs["enum"] and all(isinstance(v, str) for v in fs["enum"])):
        return "enum must be a non-empty list of text"
    if "items" in fs and not isinstance(fs["items"], dict):
        return "items must be a table"
    if "items" in fs and (stray := _stray(fs["items"], {"fields", "required"})):
        return f"items takes only fields and required, not {stray}"
    return _bounds_problem(fs)


def _schema_problems(schema, where, prefixes):
    """Problems in the `fields` and `required` of a kind or of nested items."""
    fields, required, problems = schema.get("fields", {}), schema.get("required", []), []
    if not isinstance(fields, dict):
        return [f"{where}: fields must be a table"]
    if not isinstance(required, list) or any(not isinstance(r, str) or r not in fields for r in required):
        problems.append(f"{where}: required must list declared fields")
    for name, fs in fields.items():
        if not FIELD_NAME.fullmatch(name) or name == "id":
            why = "field names are lowercase words (letters, digits, _), and `id` is implicit"
        else:
            why = _field_problem(fs, prefixes)
        if why:
            problems.append(f"{where}.{name}: {why}")
        elif "items" in fs:
            problems += _schema_problems(fs["items"], f"{where}.{name}", prefixes)
    return problems


def validate_kinds(kinds):
    """Problems in the kinds table itself: unique lowercase prefixes, refs naming real prefixes, typed fields."""
    problems = []
    seen = {}
    for name, kind in kinds.items():
        if not isinstance(kind, dict) or not KIND_NAME.fullmatch(name):
            problems.append(f"kind {name!r}: must be a table with a lowercase name")
            continue
        if stray := _stray(kind, KIND_KEYS):
            problems.append(f"kind {name}: unknown key(s) {stray}")
        prefix = kind.get("prefix")
        if not isinstance(prefix, str) or not PREFIX.fullmatch(prefix):
            problems.append(f"kind {name}: prefix must be lowercase letters")
        elif prefix in seen:
            problems.append(f"kind {name}: prefix {prefix!r} already used by {seen[prefix]}")
        else:
            seen[prefix] = name
        if type(kind.get("sealed", False)) is not bool:
            problems.append(f"kind {name}: sealed must be true or false")
    for name, kind in kinds.items():
        if isinstance(kind, dict):
            problems += _schema_problems(kind, f"kind {name}", seen)
    return sorted(problems)


def sealed_word_fields(kinds, sealed):
    """Declared field names of plain kinds that are made of a sealed word (they belong in a sealed kind)."""
    found = []

    def walk(schema, where):
        fields = schema.get("fields", {})
        if not isinstance(fields, dict):
            return  # reported by validate_kinds
        for name, fs in fields.items():
            if is_sealed_key(name, sealed):
                found.append(f"{where}.{name}")
            if isinstance(fs, dict) and isinstance(fs.get("items"), dict):
                walk(fs["items"], f"{where}.{name}")

    for name, kind in kinds.items():
        if isinstance(kind, dict) and not kind.get("sealed"):
            walk(kind, f"kind {name}")
    return found


def _mistake(path, e):
    """(line or None, reason) of what stopped a YAML file from loading."""
    if isinstance(e, yaml.MarkedYAMLError):
        line, start = e.problem_mark.line + 1, e.context_mark.line + 1 if e.context_mark else None
        context = e.context and e.context + (f" (line {start})" if start not in (None, line) else "")
        # the library repeats the name of an anchor or a tag handle, which may be anything a person typed
        return line, re.sub(r"(anchor|handle) '[^']*'", r"\1", ", ".join(filter(None, (context, e.problem))))
    line = None
    if isinstance(e, UnicodeDecodeError):
        line = e.object.count(b"\n", 0, e.start) + 1
    elif isinstance(e, yaml.reader.ReaderError):
        line = Path(path).read_text(encoding="utf-8").count("\n", 0, e.position) + 1
    return line, str(e).splitlines()[0][:200] if str(e) else type(e).__name__


def read(path, problems):
    """What a YAML file holds, or None after reporting why it cannot be read, and where."""
    try:
        return load_yaml(path)
    except (OSError, UnicodeDecodeError, TypeError, ValueError, KeyError, RecursionError, yaml.YAMLError) as e:
        line, why = _mistake(path, e)
        problems.append(f"{path}{f':{line}' if line else ''}: {why}")
        return None


def document(path, problems, sealed=()):
    """The mapping a file of ours holds, or None after reporting why it is not one of `schema_version: 1`, with every `sealed` key in it."""
    before = len(problems)
    doc = read(path, problems)
    if len(problems) > before:
        return None
    _sealed_keys(doc, sealed, str(path), problems)
    if isinstance(doc, dict) and type(doc.get("schema_version")) is int and doc["schema_version"] == 1:
        return doc
    problems.append(f"{path}: {'is empty' if doc is None else 'needs schema_version: 1'}")
    return None


KEY = re.compile(r"^[a-z_][a-z0-9_-]*$", re.ASCII)


def _singular(word):
    """`word` without a plural s: lat for lats. Not gps or address, whose s is their own."""
    return re.sub(r"(?<=..[^s])s$", "", word)


def is_sealed_key(key, sealed):
    """A key is sealed-only when it is, or is made of, a sealed word: `address`, `street_address`, `homeaddress`. Short
    words (lat, lon, safe) match as a whole part only, one that `_`, `-`, a digit or a capital ends. A word counts in its singular and its
    plural, whichever is listed."""
    return _sealed_key(key, frozenset(sealed))


@functools.lru_cache(maxsize=4096)
def _sealed_key(key, sealed):
    """A house has a few dozen keys, and each stands on every element."""
    parts = [*re.split(r"[_-]", key), *re.findall(r"[A-Z]?[a-z]+|[A-Z]+", key)]  # safeCode and code2 hold the word too
    parts = {_singular(part.lower()) for part in parts}
    squashed = re.sub(r"[_-]", "", key.lower())  # door-code, doorcode and door_code are one key
    for word in sealed:
        one = _singular(word)
        inside = one if len(one) > 5 else word  # coord alone is sealed as coords is, but a coordinator is a person
        if one in parts or (len(word) >= 5 and re.sub(r"[_-]", "", inside) in squashed):
            return True
    return False


def _comma(value):
    """A hint for a key that came without a value: the end of a text, as `on the left` is in {name: Drain, on the left}."""
    return "" if value is not None else "; a text with a comma needs quotes inside { }"


def _sealed_keys(node, sealed, where, problems):
    """Every key at any depth. Keys are plain ASCII words (`[a-z_][a-z0-9_-]*` after lower-casing): look-alike Unicode and
    padding are refused, so they cannot slip a sealed word past the match."""
    if isinstance(node, dict):
        for k, v in node.items():
            if not KEY.fullmatch(k.lower()):
                problems.append(f"{at(where, node, k)}: a key must be ASCII letters, digits, _ or -, not {shown_value(k)}{_comma(v)}")
            elif is_sealed_key(k, sealed):
                problems.append(f"{at(where, node, k)}: key {shown_name(k.lower())} belongs in sealed data only")
            _sealed_keys(v, sealed, where, problems)
    elif isinstance(node, list):
        for v in node:
            _sealed_keys(v, sealed, where, problems)


def prefixes(kinds, sealed):
    """The id prefixes of the sealed kinds, or of the plain ones."""
    return {k["prefix"] for k in kinds.values() if k.get("sealed", False) == sealed}


ELSEWHERE = {"maker": "products", "model": "products", "manual": "media", "product": "furnishings", "circuit": "devices",
             "warranty_until": "devices"}  # docs/spec-panels.md "An appliance"


class Check:
    """The elements of one file: every key must be declared, every value of the declared shape. `elements` holds the ids there are, `gone`
    those that were removed, and `missing` gathers the problems that say an id is not among the first."""

    def __init__(self, path, kinds, sealed, elements, problems, gone=()):
        self.path, self.kinds, self.sealed, self.elements, self.problems = path, kinds, sealed, elements, problems
        self.missing, self.gone = [], gone

    def element(self, item, schema, label):
        """Check one element; returns it with None in the place of every value that has a problem, and without what is no field."""
        _sealed_keys(item, self.sealed, str(self.path), self.problems)
        return self.item(item, schema, label, {"id"})

    def item(self, item, schema, label, implicit=()):
        fields, sound = schema.get("fields", {}), copy.copy(item)
        for key, value in item.items():
            if key in fields:
                before = len(self.problems)
                self.field(at(self.path, item, key), f"{label}.{key}", value, fields[key])
                if len(self.problems) > before:
                    sound[key] = None
            elif key not in implicit and not key.startswith("x-"):
                near = difflib.get_close_matches(key, list(fields), n=1)
                hint = f"; did you mean {near[0]!r}?" if near else _comma(value)
                if key in ELSEWHERE and not near:
                    hint = f"; it goes in {ELSEWHERE[key]}, see docs/spec-panels.md \"An appliance\""
                if key == "status":
                    hint = ": leave it out; what comes and what goes is said by a future state (docs/spec-states.md)"
                if KEY.fullmatch(key.lower()):  # else reported as no key at all
                    self.err(at(self.path, item, key), label, f"unknown field {shown_name(key)}{hint}")
                del sound[key]
        for key in schema.get("required", []):
            if key not in item:
                self.err(at(self.path, item), label, f"missing required field {key!r}")
            elif fields[key].get("many") and item[key] == []:
                self.err(at(self.path, item, key), f"{label}.{key}", "must not be empty")
        return sound

    def err(self, line, label, why):
        self.problems.append(f"{line}: {label}: {why}")

    def field(self, line, label, v, fs):
        if not fs.get("many"):
            self.value(line, label, v, fs)
        elif not isinstance(v, list):
            self.err(line, label, f"must be a list, got {shown_value(v)}")
        else:
            for i, x in enumerate(v):
                self.value(line, f"{label}[{i}]", x, fs)
                if "ref" in fs and isinstance(x, str) and x in v[:i]:
                    self.err(line, f"{label}[{i}]", f"duplicate reference {shown_id(x)}")

    def value(self, line, label, v, fs):
        if isinstance(v, str) and v.strip() == "TODO":
            self.err(line, label, "placeholder TODO is not filled in")
        elif "ref" in fs:
            self.ref(line, label, v, fs["ref"])
        elif "dim" in fs:
            self.quantity(line, label, v, fs)
        elif "enum" in fs:
            if v not in fs["enum"]:
                self.err(line, label, f"{shown_value(v)} is not one of {', '.join(fs['enum'])}")
        elif "items" in fs:
            if isinstance(v, dict):
                self.item(v, fs["items"], label)
            else:
                self.err(line, label, f"must be a mapping, got {shown_value(v)}")
        elif fs["type"] in SCALARS:
            fits, what = SCALARS[fs["type"]]
            if not fits(v):
                self.err(line, label, f"must be {what}, got {shown_value(v)}")
            elif fs["type"] == "int":
                self.bounds(line, label, v, fs)
        else:
            self.shape(line, label, v, fs["type"][:-1])

    def ref(self, line, label, v, want):
        if not isinstance(v, str):
            self.err(line, label, f"must be one id, got {shown_value(v)}")
        elif v not in self.elements:
            if v.split("-")[0] in prefixes(self.kinds, sealed=True):
                self.err(line, label, "plain data cannot refer to a sealed kind")
            else:
                self.err(line, label, f"no element {shown_id(v)}"
                         + (f", which was removed: remove {label.partition('.')[0]} too, or change it" if v in self.gone else ""))
                self.missing.append(self.problems[-1])
        elif want != ANY and v.split("-")[0] not in _wanted(want):
            named = " or ".join(", ".join(f"{prefix}-" for prefix in _wanted(want)).rsplit(", ", 1))
            self.err(line, label, f"{shown_id(v)} is not a {named} id")

    def quantity(self, line, label, v, fs):
        try:
            si = units.to_si(v, fs["dim"])
        except units.UnitError as e:
            self.err(line, label, str(e))
            return
        if "min" not in fs and si < 0:
            self.err(line, label, "the value is negative (declare min to allow it)")
        self.bounds(line, label, si, fs)

    def bounds(self, line, label, v, fs):
        """`v` is in SI already, a bound is written with its unit."""
        for bound in ("min", "max"):
            if bound in fs:
                limit = units.to_si(fs[bound], fs["dim"]) if "dim" in fs else fs[bound]
                if v < limit if bound == "min" else v > limit:
                    self.err(line, label, f"the value is outside {bound} {fs[bound]}")

    def shape(self, line, label, v, what):
        """A point, an open path or a closed outline in the level's local frame (tools/house/geometry.py)."""
        why = None
        try:
            if what == "point":
                geometry.point(v)
            elif what == "polyline":
                why = geometry.polyline_problem(geometry.points(v, 2, what))
            else:
                why = geometry.polygon_problem(geometry.points(v, 3, what))
        except geometry.GeometryError as e:
            self.err(line, label, str(e))
        if why:
            self.err(line, label, f"the {what} {why}")


RETIRED = "retired.yml"
RETIRED_FIELDS = {"fields": {"on": {"type": "date"}, "by": {"type": "text"}}}  # besides `id`
HOUSE_FIELDS = {"fields": {"name": {"type": "text"}}}  # besides `id` and `uuid`


def retired(house_dir, kinds, sealed=(), problems=None):
    """The ids that were removed and may never come back (`retired.yml`); a missing file means none."""
    path, problems, found = Path(house_dir) / RETIRED, [] if problems is None else problems, set()
    doc = document(path, problems, sealed) if path.is_file() else None
    if doc is None:
        return found
    if set(doc) - {"schema_version", "retired"}:
        problems.append(f"{path}: needs schema_version: 1 and a `retired` list only")
        return found
    entries = doc.get("retired", [])
    if not isinstance(entries, list):
        problems.append(f"{path}: retired must be a list")
        return found
    plain = prefixes(kinds, sealed=False)  # this file is public
    for entry in entries:
        rid = entry.get("id") if isinstance(entry, dict) else None
        if not is_id(rid, *plain):
            problems.append(f"{path}: every entry needs an `id` with a known kind prefix, got {shown_id(rid)}")
        elif rid in found:
            problems.append(f"{path}: {shown_id(rid)} is listed twice")
        else:
            Check(path, kinds, sealed, {}, problems).item(entry, RETIRED_FIELDS, rid, {"id"})
            found.add(rid)
    return found


def _identity(house_dir, kinds, sealed, problems):
    """Check house.yml, which says what the house is called here."""
    path = house_dir / "house.yml"
    meta = document(path, problems, sealed)
    if meta is None:
        return
    if not isinstance(meta.get("id"), str) or not SLUG.fullmatch(meta["id"]):
        problems.append(f"{path}: needs a lowercase slug id")
    elif meta["id"] != house_dir.name:
        problems.append(f"{path}: id {meta['id']!r} must equal the directory name {house_dir.name!r}")
    if not isinstance(meta.get("uuid"), str) or not UUID.fullmatch(meta["uuid"]):
        problems.append(f"{path}: needs a fixed `uuid` (IFC identity derives from it)")
    Check(path, kinds, sealed, {}, problems).item(meta, HOUSE_FIELDS, "house", {"schema_version", "id", "uuid"})
    if isinstance(meta.get("name"), str) and not meta["name"].strip():
        problems.append(f"{at(path, meta, 'name')}: house.name must not be empty: leave it out")


def _elements(docs, kinds, sealed, problems):
    """(file, kind, place in its list, element) of all that the spec files hold; whatever is no element of a plain kind is reported."""
    for f, doc in docs:
        for kind, items in (doc or {}).items():
            if kind == "schema_version":
                continue
            if kind not in kinds:
                problems.append(f"{at(f, doc, kind)}: unknown kind {shown_name(kind)}; kinds: {', '.join(kinds)}")
                _sealed_keys({kind: items}, sealed, str(f), problems)
            elif kinds[kind].get("sealed"):
                problems.append(f"{at(f, doc, kind)}: kind {shown_name(kind)} is sealed: its elements belong in sealed bundles only")
            elif not isinstance(items, list):
                problems.append(f"{at(f, doc, kind)}: {kind} must be a list")
            else:
                for i, item in enumerate(items):
                    if isinstance(item, dict):
                        yield f, kind, i, item
                    else:
                        problems.append(f"{at(f, doc, kind)}: {kind} element {i} is not a mapping")


def validate_house(house_dir, kinds, sealed_fields=()):
    """Return a sorted list of problems for one house directory (empty when it is valid)."""
    house_dir, sealed, problems = Path(house_dir), {s.lower() for s in sealed_fields}, []
    known_prefixes(prefixes(kinds, sealed=False))  # a sealed id is never repeated in plain output
    _identity(house_dir, kinds, sealed, problems)
    for other in yaml_files(house_dir):  # any other plain YAML in the house is scanned for sealed keys too
        if (other.relative_to(house_dir).parts[0] not in ("spec", "unlocked", "sealed")
                and other not in (house_dir / "house.yml", house_dir / RETIRED)):
            _sealed_keys(read(other, problems), sealed, str(other), problems)
    docs = [(f, document(f, problems)) for f in yaml_files(house_dir / "spec")]
    rows, gone = list(_elements(docs, kinds, sealed, problems)), retired(house_dir, kinds, sealed, problems)
    check_elements(rows, gone, kinds, sealed, problems, unread=any(doc is None for _, doc in docs))
    return sorted({*problems})  # the keys of an element are looked at twice


def check_elements(rows, gone, kinds, sealed, problems, unread=False):
    """Report what is wrong with elements, wherever they are from: `rows` of (where it is, kind, place in its list, element), and the
    ids `gone` that may not be used again. With `unread`, an id that is missing may be in a file that could not be read."""
    missing, elements = [], {}
    for f, kind, _, item in rows:
        eid, prefix = item.get("id"), kinds[kind]["prefix"]
        if not is_id(eid, prefix):
            problems.append(f"{at(f, item)}: {kind} element needs an id starting {prefix}-, got {shown_id(eid)}")
        elif eid in elements:
            problems.append(f"{at(f, item)}: duplicate id {shown_id(eid)} (also in {elements[eid][2]})")
        else:
            elements[eid] = (kind, item, f)
    for eid in gone & elements.keys():
        problems.append(f"{elements[eid][2]}: id {shown_id(eid)} is retired in {RETIRED} and cannot be used again")
    for f, kind, i, item in rows:
        eid = item.get("id") if is_id(item.get("id"), kinds[kind]["prefix"]) else None
        checked = Check(f, kinds, sealed, elements, problems, gone)
        sound = checked.element(item, kinds[kind], eid or f"{kind}[{i}]")
        missing += checked.missing
        if eid and elements[eid][1] is item:
            elements[eid] = (kind, sound, f)
    if unread:
        problems[:] = [p for p in problems if p not in missing]
    checks.run(elements, lambda f, item, key, msg: problems.append(f"{at(f, item, key)}: {msg}"), kinds, gone)
