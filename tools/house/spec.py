"""Load and validate a house spec: strict YAML, stable ids, unit-explicit quantities, resolvable references.

Rules (docs/foundation.md section 5): every element has a unique `id` of the form `<prefix>-<slug>` where the prefix
belongs to its kind; a field the kind declares as a quantity must be `<number> <unit>` of that dimension; a field the kind
declares as a reference must name an existing id of the right kind; keys that belong only in sealed data are refused at any
depth, in any plain file. A problem is always reported, never a traceback.
"""

import re
import tomllib
from pathlib import Path

import yaml

from . import units

ID = re.compile(r"^[a-z]+(?:-[a-z0-9]+)+$", re.ASCII)
SLUG = re.compile(r"^[a-z][a-z0-9-]*$", re.ASCII)
UUID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$", re.ASCII)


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


def _construct_mapping(loader, node, deep=False):
    seen = set()
    for key_node, _ in node.value:
        key = loader.construct_object(key_node, deep=True)
        if not isinstance(key, str):
            raise yaml.constructor.ConstructorError(None, None, f"keys must be text, got {key!r}", key_node.start_mark)
        if key in seen:
            raise yaml.constructor.ConstructorError(None, None, f"duplicate key {key!r}", key_node.start_mark)
        seen.add(key)
    return yaml.SafeLoader.construct_mapping(loader, node, deep)


def _compose_node(self, parent, index):
    if self.check_event(yaml.events.AliasEvent):
        raise yaml.composer.ComposerError(None, None, "aliases are not allowed", self.peek_event().start_mark)
    event = self.peek_event()
    if getattr(event, "tag", None):  # !!set, !!omap, !!int x ...: types the scan does not walk
        raise yaml.composer.ComposerError(None, None, f"explicit tag {event.tag} is not allowed", event.start_mark)
    return yaml.SafeLoader.compose_node(self, parent, index)


Loader.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, _construct_mapping)
Loader.compose_node = _compose_node


def load_yaml(path):
    with open(path, encoding="utf-8") as f:
        return yaml.load(f, Loader=Loader)  # noqa: S506 - Loader subclasses SafeLoader


def load_kinds(path):
    with open(path, "rb") as f:
        return tomllib.load(f)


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
                problems.append(f"{where}: key {k!r} must be ASCII letters, digits, _ or -")
            elif _is_sealed_key(str(k), sealed):
                problems.append(f"{where}: key {k!r} belongs in sealed data only")
            _sealed_keys(v, sealed, where, problems)
    elif isinstance(node, list):
        for v in node:
            _sealed_keys(v, sealed, where, problems)


def validate_house(house_dir, kinds, sealed_fields=()):
    """Return a sorted list of problems for one house directory (empty when it is valid)."""
    house_dir = Path(house_dir)
    sealed = {s.lower() for s in sealed_fields}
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
    docs = []
    for other in sorted(house_dir.rglob("*")):  # any other plain YAML in the house is scanned for sealed keys too
        rel = other.relative_to(house_dir).parts
        if (other.suffix.lower() in (".yml", ".yaml") and other.is_file() and rel[0] not in ("spec", "unlocked", "sealed")
                and other != meta_path):
            extra = _read(other, problems)
            _sealed_keys(extra, sealed, str(other), problems)
    files = sorted(f for f in (house_dir / "spec").rglob("*") if f.suffix.lower() in (".yml", ".yaml") and f.is_file())
    for f in files:
        doc = _read(f, problems)
        if doc is None:
            if not any(p.startswith(f"{f}:") for p in problems):
                problems.append(f"{f}: is empty")
            continue
        if not isinstance(doc, dict) or not _is_one(doc.get("schema_version")):
            problems.append(f"{f}: needs schema_version: 1")
            continue
        _sealed_keys(doc, sealed, str(f), problems)
        docs.append((f, doc))
        for kind, items in doc.items():
            if kind == "schema_version":
                continue
            if kind not in kinds:
                problems.append(f"{f}: unknown kind {kind!r}")
                continue
            if not isinstance(items, list):
                problems.append(f"{f}: {kind} must be a list")
                continue
            prefix = kinds[kind]["prefix"]
            for item in items:
                eid = item.get("id") if isinstance(item, dict) else None
                if not isinstance(eid, str) or not ID.fullmatch(eid) or eid.split("-")[0] != prefix:
                    problems.append(f"{f}: {kind} element needs an id starting {prefix}-, got {eid!r}")
                elif eid in elements:
                    problems.append(f"{f}: duplicate id {eid} (also in {elements[eid][1]})")
                else:
                    elements[eid] = (kind, f)

    for f, doc in docs:
        for kind, items in doc.items():
            if kind == "schema_version" or kind not in kinds or not isinstance(items, list):
                continue
            spec = kinds[kind]
            for item in items:
                if not isinstance(item, dict):
                    problems.append(f"{f}: {kind} element is not a mapping")
                    continue
                eid = item.get("id")
                for key, value in item.items():
                    if key in spec.get("fields", {}):
                        try:
                            units.parse(value, spec["fields"][key])
                        except units.UnitError as e:
                            problems.append(f"{f}: {eid}.{key}: {e}")
                    if key in spec.get("refs", {}):
                        want = spec["refs"][key]
                        if not isinstance(value, str):
                            problems.append(f"{f}: {eid}.{key}: must be one id, got {value!r}")
                        elif value not in elements:
                            problems.append(f"{f}: {eid}.{key}: no element {value!r}")
                        elif value.split("-")[0] != want:
                            problems.append(f"{f}: {eid}.{key}: {value!r} is not a {want}- id")
    return sorted(problems)
