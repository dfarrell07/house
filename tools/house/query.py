"""Read and scaffold commands for agents: `show ID`, `refs ID`, `list [KIND]`, `new KIND ID`.

They read the plain spec of one house with the same loader the validator uses; they never write except `new`, which appends
a stub whose required fields hold `TODO`, so it fails `check` until every placeholder is filled in.
"""

import re
from pathlib import Path

import yaml

from . import spec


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


def refs(house_dir, kinds, eid):
    """Elements that point at `eid`: a sorted list of (element id, field path)."""
    idx = index(house_dir)
    if eid not in idx:
        raise QueryError(f"no element {eid!r}")
    return sorted((other, where) for other, e in idx.items() if e["kind"] in kinds
                  for where, target in _refs_in(e["data"], kinds[e["kind"]]) if target == eid)


def show(house_dir, kinds, eid):
    idx = index(house_dir)
    if eid not in idx:
        raise QueryError(f"no element {eid!r}")
    e = idx[eid]
    out = [f"# {e['file']}:{e['line']} ({e['kind']})", yaml.safe_dump(plain(e["data"]), sort_keys=False).rstrip()]
    pointing = refs(house_dir, kinds, eid)
    out.append("referenced by: " + (", ".join(f"{o}.{w}" for o, w in pointing) if pointing else "nothing"))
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
    block = [f"  - id: {eid}"] + [f"    {key}: {_placeholder(schema['fields'][key])}" for key in schema.get("required", [])]
    holders = [e["file"] for e in idx.values() if e["kind"] == kind]
    path = holders[0] if holders else Path(house_dir) / "spec" / f"{kind}.yml"
    lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else ["schema_version: 1"]
    start = next((i for i, t in enumerate(lines) if re.fullmatch(rf"{kind}:\s*(#.*)?", t)), None)
    if start is None:
        lines += [f"{kind}:"] + block
    else:
        end = start + 1
        while end < len(lines) and (not lines[end].strip() or lines[end][0] in " -#"):
            end += 1
        while end > start + 1 and not lines[end - 1].strip():
            end -= 1
        lines[end:end] = block
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path
