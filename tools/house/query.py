"""Read and scaffold commands: `show ID`, `refs ID`, `list [KIND]`, `new KIND ID`.

They read the plain spec of one house with the same loader the validator uses; they never write except `new`, which appends
a stub whose required fields hold `TODO`, so it fails `check` until every placeholder is filled in.
"""

import contextlib
import difflib
import fcntl
import os
import re
import shutil
import tempfile
from collections import Counter
from pathlib import Path
from typing import NamedTuple

import yaml

from . import checks, figures, panels, slabs, spec, supports, water


class QueryError(ValueError):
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


class View(NamedTuple):
    """A house that is in no folder, such as a future state. What reads a house takes its folder or one of these."""

    meta: dict  # what its house.yml says
    elements: dict  # as `index` gives them
    before: dict  # the as-built house, as `plain_index` gives it
    removed: frozenset = frozenset()  # the ids that its change sets and those of its base remove


def meta(house):
    """What the house.yml of a house says."""
    return house.meta if isinstance(house, View) else spec.load_yaml(house / "house.yml")


def index(house):
    """id -> (kind, element, file) for every element in the plain spec files of a house, as the checks hold them."""
    if isinstance(house, View):
        return dict(house.elements)
    found = {}
    for eid, element in _written(house):
        found.setdefault(eid, element)
    return found


def _written(house):
    """(id, (kind, element, file)) for each element as often as it is written."""
    for f in spec.yaml_files(Path(house) / "spec"):
        problems = []
        doc = spec.read(f, problems)
        if problems:
            raise QueryError(problems[0])
        if not isinstance(doc, dict):
            continue
        for kind, items in doc.items():
            for item in items if isinstance(items, list) else []:
                if isinstance(item, dict) and isinstance(item.get("id"), str):
                    yield item["id"], (kind, item, f)


def plain_index(house, kinds):
    """The `index` of what may leave the house in an export: declared kinds that are not sealed, sorted by id."""
    return {e: found for e, found in sorted(index(house).items()) if found[0] in kinds and not kinds[found[0]].get("sealed")}


class Shown:
    """All there is to show of a house: the `elements` that are there `after`, and of a future state also those that it removes, as they
    were `before`, in the house as built. All three are as `plain_index` gives them."""

    def __init__(self, before, after):
        self.before, self.after, self.elements = before, after, dict(sorted({**before, **after}.items()))
        # id -> "new" for what the state adds, "demolish" for what it removes; the rest is there and stays
        self.status = {e: "demolish" if e in before else "new" for e in self.elements if not (e in before and e in after)}

    def among(self, eid):
        """The elements that one is in the house with: what goes, with the house as built."""
        return self.after if eid in self.after else self.before


def shown(house, kinds):
    after = plain_index(house, kinds)
    return Shown(house.before if isinstance(house, View) else after, after)


def of(elements, kind, **where):
    """(id, element) for every element of a kind in an index, or those whose fields are as given."""
    return [(eid, item) for eid, (k, item, *_) in elements.items() if k == kind and all(item.get(f) == v for f, v in where.items())]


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


def references(kind, item, kinds):
    """(field path, referenced id) for everything an element points at. A measurement names its element inside `of` (<element id>.<field>),
    which is text, not a ref field."""
    found = list(_refs_in(item, kinds[kind]))
    if kind == "measurements" and (named := checks.OF.fullmatch(str(item.get("of")))):
        found.append(("of", named.group(1)))
    return found


def _known(eid, house, idx):
    """Refuse an id that no element has, and name those that may be meant: by a word in their id or name, else by a typing mistake."""
    if eid in idx:
        return
    if isinstance(house, View) and eid in house.before:
        raise QueryError(f"this state removes {eid}: without --state it is there")
    if isinstance(house, View) and eid in house.removed:
        raise QueryError(f"this state removes {eid}, which an earlier change set adds")
    word = eid.casefold()
    near = [e for e, (_, item, _) in sorted(idx.items()) if word in e or word in str(item.get("name", "")).casefold()]
    near = near or difflib.get_close_matches(word, idx, n=5)
    named = [f"{e} ({idx[e][1]['name']})" if idx[e][1].get("name") else e for e in near[:9]]
    raise QueryError(f"no element {eid!r}" + (f"; did you mean {', '.join(named)}{', ...' * (len(near) > 9)}?" if near else ""))


def refs(house_dir, kinds, eid):
    """Elements that point at `eid`: a sorted list of (element id, field path)."""
    idx = index(house_dir)
    _known(eid, house_dir, idx)
    return sorted((other, where) for other, (kind, item, _) in idx.items() if kind in kinds
                  for where, target in references(kind, item, kinds) if target == eid)


def show(house_dir, kinds, eid):
    idx = index(house_dir)
    _known(eid, house_dir, idx)
    kind, item, f = idx[eid]
    sound, refused = _sound(idx, kinds)
    new = ", new" * (isinstance(house_dir, View) and eid not in house_dir.before)
    out = [f"# {spec.at(f, item)} ({kind}{new})", yaml.safe_dump(plain(item), sort_keys=False).rstrip()]
    pointing = refs(house_dir, kinds, eid)
    out.append("referenced by: " + (", ".join(f"{o}.{w}" for o, w in pointing) if pointing else "nothing"))
    answers = {lines: {*about, *more} for lines, about, *more in ANSWERS if kind in about}
    unread = [f"{e}.{key}" for e, key in refused if idx[e][0] in set().union(*answers.values())]
    out += [f"{', '.join(unread)} cannot be read: run `make check`"] if unread else []  # it may be about this one
    ids = [] if isinstance(house_dir, View) else [other for other, _ in _written(house_dir)]  # a state has passed the checks
    if twice := sorted(other for other, count in Counter(ids).items() if count > 1):
        out.append(f"{', '.join(twice)} written more than once, and only the first is read here: run `make check`")
    if lost := sorted(f"{e} ({k})" for e, (k, _, _) in idx.items() if k not in kinds):
        out.append(f"left out, under a heading that is no kind: {', '.join(lost)}: run `make check`")
    for lines in answers:
        try:
            out += lines(eid, sound)
        except (LookupError, TypeError, ValueError, ArithmeticError):
            out += [] if unread else ["the figures cannot be worked out: run `make check`"]
    return "\n".join(out)


# (what `show` adds, the kinds it is about, more that it reads ...). Each gets the elements as the checks do, with None in the place of what
# they refuse.
ANSWERS = [
    (figures.lines, ("walls", "roofs", "slabs", "pipes")), (figures.lines, ("rooms", "ceilings")), (figures.lines, ("stairs",), "levels"),
    (figures.lines, ("openings",), "walls", "rooms", "furnishings", "products"), (figures.lines, ("circuits", "panels"), "devices"),
    (figures.lines, supports.SIZES, *supports.LINKS, "levels"), (panels.lines, panels.FED),
    (water.lines, ("pipes", "valves", "circuits", *water.FITTED)), (slabs.lines, ("slabs",), "stairs", "levels"),
    (supports.lines, supports.LINKS, "levels")]


def _sound(idx, kinds):
    """The elements with None in the place of every value of the wrong shape, and which those are, as (id, field)."""
    idx = {e: entry for e, entry in idx.items() if entry[0] in kinds}  # an id under an unknown heading is no element
    sound = {e: (k, spec.Check(at, kinds, (), idx, []).element(item, kinds[k], e), at) for e, (k, item, at) in idx.items()}
    refused = [(e, key) for e in sound for key in idx[e][1] if key[:2] != "x-" and sound[e][1].get(key) is None]
    for e, key in refused:  # the good ids of a list still answer: a breaker left out of an answer stays on
        k, item, at = idx[e]
        fs = kinds[k]["fields"].get(key, {})
        if "ref" in fs and fs.get("many") and isinstance(item[key], list):
            sound[e][1][key] = [x for x in dict.fromkeys(filter(lambda x: isinstance(x, str), item[key]))
                                if not _problems(spec.Check(at, kinds, (), idx, []), key, x, fs)] or None
    return sound, refused


def _problems(check, key, value, fs):
    check.value(0, key, value, fs)
    return check.problems


def listing(house_dir, kinds, kind=None):
    """One line per element: `id<TAB>kind<TAB>name`, for a kind (its name or prefix) or all."""
    if kind:
        match = [k for k, v in kinds.items() if kind in (k, v.get("prefix"))]
        if not match:
            raise QueryError(f"no kind {kind!r}; kinds: " + ", ".join(kinds))
        kind = match[0]
    return [f"{eid}\t{found}\t{item.get('name', '')}" for eid, (found, item, _) in sorted(index(house_dir).items())
            if kind in (None, found)]


def _holder(house_dir, kind):
    """The spec file that has a top-level `kind` key (even an empty one), else None."""
    for f in spec.yaml_files(Path(house_dir) / "spec"):
        doc = spec.read(f, [])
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


@contextlib.contextmanager
def locked(where):
    """One writer at a time: a lock on the folder itself, so no lock file is left in the data."""
    where.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd = os.open(where, os.O_RDONLY)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield
    finally:
        os.close(fd)


def new(house_dir, kinds, kind, eid):
    """Append a stub element of `kind` to the spec file that already holds that kind (else `spec/<kind>.yml`)."""
    if kind not in kinds:
        raise QueryError(f"no kind {kind!r}; kinds: " + ", ".join(kinds))
    schema = kinds[kind]
    if schema.get("sealed"):
        raise QueryError(f"kind {kind!r} is sealed: create it in a sealed bundle, not in plain spec")
    prefix = schema["prefix"]
    if not spec.is_id(eid, prefix):
        raise QueryError(f"a {kind} id looks like {prefix}-<slug> (lowercase letters, digits, hyphens), got {eid!r}")
    with locked(Path(house_dir)):
        return _append(house_dir, kinds, kind, eid, schema)


def _append(house_dir, kinds, kind, eid, schema):
    idx = index(house_dir)
    if eid in idx:
        raise QueryError(f"{eid} already exists in {idx[eid][2]}")
    if eid in spec.retired(house_dir, kinds):
        raise QueryError(f"{eid} is retired and cannot be used again")
    path = _holder(house_dir, kind) or Path(house_dir) / "spec" / f"{kind}.yml"
    _refuse_links(house_dir, path)
    raw = path.read_bytes().decode("utf-8") if path.exists() else ""
    old = yaml.load(raw, Loader=spec.Loader)  # noqa: S506 - Loader subclasses SafeLoader
    cr = "\r" if re.match(r".*\r\n", raw) else ""  # as the first line ends
    if raw and not raw.endswith("\n"):
        raw += f"{cr}\n"
    if old is None:  # a new file, or one that holds only comments
        raw, old = f"{raw}schema_version: 1{cr}\n", {"schema_version": 1}
    lines = raw[:-1].split("\n")  # not splitlines(): what else ends a line may stand in a text
    head = re.compile(rf"""(["']?){kind}\1\s*:\s*(\[\s*\])?\s*(#.*)?""")
    start = next((i for i, t in enumerate(lines) if head.fullmatch(t)), len(lines))
    if start == len(lines):
        lines.append(f"{kind}:{cr}")
    elif head.fullmatch(lines[start]).group(2):  # an empty `[]`
        lines[start] = re.sub(r"\s*\[\s*\]", "", lines[start], count=1)
    end = start + 1
    while end < len(lines) and (not lines[end].strip() or lines[end][0] in " -#"):
        end += 1
    if end < len(lines):  # a comment at the margin goes with the key that follows, unless it or one below it names a field of this kind
        after, field = end, re.compile(rf"#\s*(-\s+)?({'|'.join(['id', *schema['fields']])})\s*:")
        end = 1 + max(i for i in range(start, after) if lines[i].strip() and (lines[i][0] != "#" or field.match(lines[i])))
        # that one keeps the rest of its block, and a note right under the element stays if a blank line follows it
        end = next((i for i in range(end, after) if not lines[i].strip()), after if lines[end - 1][0] == "#" else end)
    while not lines[end - 1].strip():
        end -= 1
    indent = next((m.group(1) for t in lines[start + 1:end] if (m := re.match(r"(\s*)-\s", t))), "  ")  # as the other items have it
    stub = {"id": eid, **{key: ["TODO"] if schema["fields"][key].get("many") else "TODO" for key in schema.get("required", [])}}
    lines[end:end] = [f"{indent}{' ' if i else '-'} {k}: {'[TODO]' if v == ['TODO'] else v}{cr}" for i, (k, v) in enumerate(stub.items())]
    text = "\n".join(lines) + "\n"
    try:  # read it again before writing: a scaffold must never leave a file that does not load or in which anything else changed
        doc = yaml.load(text, Loader=spec.Loader)  # noqa: S506 - Loader subclasses SafeLoader
        ok = doc == {**old, kind: [*(old.get(kind) or []), stub]}
    except (yaml.YAMLError, TypeError, AttributeError, ValueError):
        ok = False
    if not ok:
        raise QueryError(f"cannot add {eid} to {path} safely; add it by hand (file left unchanged)")
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete_on_close=False) as temp:
        temp.write(text.encode("utf-8"))
        temp.close()
        staged = Path(temp.name)
        if path.exists():
            shutil.copymode(path, staged)
        staged.replace(path)
    return path
