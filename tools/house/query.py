"""Read and scaffold commands for agents: `show ID`, `refs ID`, `list [KIND]`, `new KIND ID`.

They read the plain spec of one house with the same loader the validator uses; they never write except `new`, which appends
a stub whose required fields hold `TODO`, so it fails `check` until every placeholder is filled in.
"""

import re
from pathlib import Path

import yaml

from . import derived, spec, water


class QueryError(Exception):
    pass


def plain(node):
    """Strip the line-number mapping subclass, so the YAML dumper accepts it."""
    if isinstance(node, dict):
        return {k: plain(v) for k, v in node.items()}
    if isinstance(node, list):
        return [plain(v) for v in node]
    return node


def find_house(root, name=None):
    """The house directory called `name` (under houses/ or fixtures/); with no name, the only house."""
    root = Path(root)
    if name:
        if not spec.SLUG.fullmatch(name):
            raise QueryError(f"--house must be a plain house id, got {name!r}")
        for base in ("houses", "fixtures"):
            if (root / base / name / "house.yml").is_file():
                return root / base / name
        raise QueryError(f"no house {name!r}")
    found = sorted(p.parent for p in (root / "houses").glob("*/house.yml"))
    if len(found) != 1:
        raise QueryError("name the house with --house (" + ", ".join(p.name for p in found) + ")")
    return found[0]


def index(house_dir):
    """id -> {kind, file, line, data} for every element in the plain spec files of a house."""
    found = {}
    for f in sorted(p for p in (Path(house_dir) / "spec").rglob("*") if p.suffix.lower() in (".yml", ".yaml") and p.is_file()):
        problems = []
        doc = spec._read(f, problems)
        if problems:
            raise QueryError(problems[0])
        if not isinstance(doc, dict):
            continue
        for kind, items in doc.items():
            for item in items if isinstance(items, list) else []:
                if isinstance(item, dict) and isinstance(item.get("id"), str):
                    found.setdefault(item["id"], {"kind": kind, "file": f, "line": item.line, "data": item})
    return found


def status(item, found):
    """An element's `status`, else that of what it is part of: an opening of its wall, a wall, room or stair of its level, a level of its
    building. Furniture only stands in a room, so nothing is taken from the room. None when nobody says."""
    while item and "status" not in item:
        holder = next((item[k] for k in ("wall", "level", "building") if k in item), None)
        item = found[holder]["data"] if holder in found else None
    return item["status"] if item else None


def _refs_in(item, schema, path=""):
    """(field path, referenced id) for every reference field of an element, nested items and lists included."""
    for key, fs in schema.get("fields", {}).items():
        if key not in item:
            continue
        values = item[key] if fs.get("many") and isinstance(item[key], list) else [item[key]]
        for i, v in enumerate(values):
            where = f"{path}{key}" + (f"[{i}]" if fs.get("many") else "")
            if "ref" in fs and isinstance(v, str):
                yield where, v
            elif "items" in fs and isinstance(v, dict):
                yield from _refs_in(v, fs["items"], where + ".")


def _measured(e):
    """A measurement names its element inside `of` (<element id>.<field>), which is text, not a ref field."""
    m = derived.OF.match(e["data"].get("of", "")) if e["kind"] == "measurements" and isinstance(e["data"].get("of"), str) else None
    return [("of", m.group(1))] if m else []


def references(e, kinds):
    """(field path, referenced id) for everything the element `e` ({kind, data}) points at, a measurement's `of` included."""
    return [*_refs_in(e["data"], kinds[e["kind"]]), *_measured(e)]


def refs(house_dir, kinds, eid):
    """Elements that point at `eid`: a sorted list of (element id, field path)."""
    idx = index(house_dir)
    if eid not in idx:
        raise QueryError(f"no element {eid!r}")
    return sorted((other, where) for other, e in idx.items() if e["kind"] in kinds
                  for where, target in references(e, kinds) if target == eid)


def show(house_dir, kinds, eid):
    idx = index(house_dir)
    if eid not in idx:
        raise QueryError(f"no element {eid!r}")
    e = idx[eid]
    out = [f"# {e['file']}:{e['line']} ({e['kind']})", yaml.safe_dump(plain(e["data"]), sort_keys=False).rstrip()]
    pointing = refs(house_dir, kinds, eid)
    out.append("referenced by: " + (", ".join(f"{o}.{w}" for o, w in pointing) if pointing else "nothing"))
    out += water.lines({i: (v["kind"], v["data"]) for i, v in idx.items()}, eid)
    return "\n".join(out)


def listing(house_dir, kinds, kind=None):
    """One line per element: `id<TAB>kind<TAB>name`, for a kind (its name or prefix) or all."""
    if kind:
        match = [k for k, v in kinds.items() if kind in (k, v.get("prefix"))]
        if not match:
            raise QueryError(f"no kind {kind!r}; kinds: " + ", ".join(kinds))
        kind = match[0]
    return [f"{eid}\t{e['kind']}\t{e['data'].get('name', '')}" for eid, e in sorted(index(house_dir).items())
            if kind in (None, e["kind"])]


def _placeholder(fs):
    return "[TODO]" if fs.get("many") else "TODO"


def _holder(house_dir, kind):
    """The spec file that has a top-level `kind` key (even an empty one), else None."""
    for f in sorted(p for p in (Path(house_dir) / "spec").rglob("*") if p.suffix.lower() in (".yml", ".yaml") and p.is_file()):
        doc = spec._read(f, [])
        if isinstance(doc, dict) and kind in doc:
            return f
    return None


def _refuse_links(house_dir, path):
    """Never write through a symlink: the file, any folder between it and the house, or a target outside the house."""
    house = Path(house_dir)
    for p in (path, *path.parents):
        if p == house:
            break
        if p.is_symlink():
            raise QueryError(f"{p} is a symlink; refusing to write through it")
    if not path.resolve().is_relative_to(house.resolve()):
        raise QueryError(f"{path} is outside the house; refusing to write")


def new(house_dir, kinds, kind, eid):
    """Append a stub element of `kind` to the spec file that already holds that kind (else `spec/<kind>.yml`)."""
    if kind not in kinds:
        raise QueryError(f"no kind {kind!r}; kinds: " + ", ".join(kinds))
    schema = kinds[kind]
    if schema.get("sealed"):
        raise QueryError(f"kind {kind!r} is sealed: create it in a sealed bundle, not in plain spec")
    prefix = schema["prefix"]
    if not spec.ID.fullmatch(eid) or eid.split("-")[0] != prefix:
        raise QueryError(f"a {kind} id looks like {prefix}-<slug> (lowercase letters, digits, hyphens), got {eid!r}")
    idx = index(house_dir)
    if eid in idx:
        raise QueryError(f"{eid} already exists in {idx[eid]['file']}")
    problems = []
    retired = spec._retired(Path(house_dir) / spec.RETIRED, kinds, set(), problems)
    if eid in retired:
        raise QueryError(f"{eid} is retired and cannot be used again")
    path = _holder(house_dir, kind) or Path(house_dir) / "spec" / f"{kind}.yml"
    _refuse_links(house_dir, path)
    raw = path.read_bytes().decode("utf-8") if path.exists() else "schema_version: 1\n"
    eol = "\r\n" if "\r\n" in raw else "\n"
    lines = raw.splitlines()
    head = re.compile(rf"""(["']?){kind}\1\s*:\s*(\[\s*\])?\s*(#.*)?""")
    start = next((i for i, t in enumerate(lines) if head.fullmatch(t)), None)
    end = None if start is None else start + 1
    indent = "  "
    if start is not None:
        lines[start] = f"{kind}:" if head.fullmatch(lines[start]).group(2) else lines[start]
        while end < len(lines) and (not lines[end].strip() or lines[end][0] in " -#"):
            end += 1
        while end > start + 1 and not lines[end - 1].strip():
            end -= 1
        first = next((re.match(r"(\s*)-\s", t) for t in lines[start + 1:end] if re.match(r"\s*-\s", t)), None)
        indent = first.group(1) if first else indent
    block = [f"{indent}- id: {eid}"] + [f"{indent}  {key}: {_placeholder(schema['fields'][key])}"
                                        for key in schema.get("required", [])]
    if start is None:
        lines += [f"{kind}:"] + block
    else:
        lines[end:end] = block
    text = eol.join(lines) + eol
    try:  # re-parse before writing: a scaffold must never leave a file that does not load
        doc = yaml.load(text, Loader=spec.Loader)  # noqa: S506 - Loader subclasses SafeLoader
        ok = any(isinstance(e, dict) and e.get("id") == eid for e in doc[kind])
    except (yaml.YAMLError, TypeError, KeyError, ValueError):
        ok = False
    if not ok:
        raise QueryError(f"cannot add {eid} to {path} safely; add it by hand (file left unchanged)")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode("utf-8"))
    return path
