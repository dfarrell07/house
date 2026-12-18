"""`make inv`: what is stored where (docs/spec-format.md "Inventory").

Containers and items are sealed kinds. They live in one file, `inventory.yml`: in an unlocked bundle for a real house
(`houses/<id>/unlocked/inventory/`), and in `fixtures/example/inventory/` for the fictional one, the only plain copy allowed.
`in` names a room or piece of furniture of the plain spec, or a container, so containment nests to any depth. A missing parent
makes a thing unplaced, never lost. A real house's inventory is refused while an agent runs, like the codes. `--state` looks
at the rooms and furniture of a planned state. This tool rewrites the file, so comments in it do not survive."""

import contextlib
import datetime
import fcntl
import os
import re
import secrets
from pathlib import Path

import yaml

from ..foundation import seal
from . import query, spec, states
from .redact import shown_id

FILE = "inventory.yml"
KINDS = ("containers", "items")
HOLDERS = ("rm-", "fur-", "box-")
ALPHABET = "abcdefghjkmnpqrstuvwxyz23456789"  # no 0/o, 1/i/l: an id is written on a box by hand
CHANGING = ("add", "mv", "count", "lend", "return", "rm")


class InventoryError(Exception):
    pass


def folder(house):
    """Where the inventory of a house lives. A real house has one only inside an unlocked bundle."""
    house = Path(house)
    fiction = house.name == "example" and house.parent.name == "fixtures"
    if fiction and not (house.is_symlink() or house.parent.is_symlink()):  # anything else is treated as a real house
        where = house / "inventory"
    else:
        where = house / "unlocked" / "inventory"
        if not where.is_dir():
            raise InventoryError(f"there is no unlocked inventory for {house.name}: a real house's inventory is only ever sealed "
                                 "(the inventory bundle comes with a newer template; docs/spec-format.md)")
        _refuse_agents()
    if where.is_symlink() or where.parent.is_symlink() or (where / FILE).is_symlink():
        raise InventoryError(f"{where}: must not be a symlink")
    return where


def _refuse_agents():
    """The rule of the human bundle: what a real house holds is not read or changed while an agent runs (accident
    prevention, not isolation)."""
    if os.environ.get("CLAUDECODE"):
        raise InventoryError("a real house's inventory stays closed under an agent session (CLAUDECODE is set)")
    try:
        running = seal.agents_running()
    except seal.SealError as e:
        raise InventoryError(str(e)) from None
    if running:
        raise InventoryError(f"a real house's inventory stays closed while agent programs run ({', '.join(running)})")


@contextlib.contextmanager
def _locked(where):
    """One writer at a time: a lock on the folder itself, so no lock file is left in the data."""
    where.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd = os.open(where, os.O_RDONLY)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield
    finally:
        os.close(fd)


def load(house):
    """{"containers": [...], "items": [...], "retired": [...]} as plain data."""
    path = folder(house) / FILE
    doc = {}
    if path.is_file():
        try:
            doc = spec.load_yaml(path)
        except (yaml.YAMLError, UnicodeDecodeError, ValueError, RecursionError) as e:
            raise InventoryError(f"{path}: not readable YAML ({type(e).__name__})") from None
        if not isinstance(doc, dict) or not spec._is_one(doc.get("schema_version")):
            raise InventoryError(f"{path}: needs schema_version: 1")
        if set(doc) - {"schema_version", "retired", *KINDS}:
            raise InventoryError(f"{path}: holds only schema_version, containers, items and retired")
    data = {k: query.plain(doc.get(k) or []) for k in (*KINDS, "retired")}
    if not all(isinstance(v, list) for v in data.values()):
        raise InventoryError(f"{path}: containers, items and retired are lists")
    return data


def save(house, data):
    where = folder(house)
    where.mkdir(mode=0o700, parents=True, exist_ok=True)
    text = yaml.safe_dump({"schema_version": 1, **{k: data[k] for k in (*KINDS, "retired") if data[k]}},
                          sort_keys=False, allow_unicode=True, width=120)
    temp = where / f".{FILE}.new"
    temp.unlink(missing_ok=True)
    with os.fdopen(os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="utf-8") as f:
        f.write("# Written by `make inv`: comments are not kept.\n" + text)
        f.flush()
        os.fsync(f.fileno())
    os.replace(temp, where / FILE)


def places(house, kinds=None, state=None):
    """The rooms and furniture of the plain spec, or of a planned state: id -> (name, parent id or None)."""
    if state and state != states.AS_BUILT:
        found = states.apply(house, kinds, state)[0].items()
    else:
        found = [(eid, (e["kind"], e["data"])) for eid, e in query.index(house).items()]
    out = {}
    for eid, (kind, d) in found:
        if kind == "rooms":
            out[eid] = (str(d.get("name", eid)), None)
        elif kind == "furnishings":
            out[eid] = (str(d.get("name") or d.get("form", eid)), d.get("room") if isinstance(d.get("room"), str) else None)
    return out


def _entries(data):
    """id -> element, for the elements that have a usable id."""
    return {e["id"]: e for kind in KINDS for e in data[kind] if isinstance(e, dict) and isinstance(e.get("id"), str)}


def _node(value):
    """Plain data as the validator reads it (mappings that know their lines; there are none to report here)."""
    if isinstance(value, dict):
        return spec.Map((k, _node(v)) for k, v in value.items())
    return [_node(v) for v in value] if isinstance(value, list) else value


def problems(house, kinds, data):
    """What is wrong with the inventory itself (an unplaced thing is not wrong: see `unplaced`)."""
    out = []
    check = spec._Check(kinds, set(), {}, out)
    where = Path(house).name + "/" + FILE
    seen = set()
    retired = set()
    prefixes = tuple(kinds[k]["prefix"] for k in KINDS)
    for i, r in enumerate(data["retired"]):
        if isinstance(r, str) and spec.ID.fullmatch(r) and r.split("-")[0] in prefixes:
            retired.add(r)
        else:
            out.append(f"{where}: retired element {i} must be the id of a removed container or item")
    for kind in KINDS:
        prefix = kinds[kind]["prefix"]
        for i, item in enumerate(data[kind]):
            eid = item.get("id") if isinstance(item, dict) else None
            if not isinstance(eid, str) or not spec.ID.fullmatch(eid) or eid.split("-")[0] != prefix:
                out.append(f"{where}: {kind} element {i} needs an id starting {prefix}-, got {shown_id(eid)}")
                continue
            if eid in seen:
                out.append(f"{where}: duplicate id {shown_id(eid)}")
            seen.add(eid)
            if eid in retired:
                out.append(f"{where}: id {shown_id(eid)} is retired and cannot be used again")
            check.item(where, _node(item), kinds[kind], eid, top=True)
            parent = item.get("in")
            if isinstance(parent, str) and not parent.startswith(HOLDERS):
                out.append(f"{where}: {eid}.in must name a room, a piece of furniture or a container")
            elif item.get("fixed") is True and isinstance(parent, str) and parent.startswith("box-"):
                out.append(f"{where}: {eid} is fixed (a shelf or drawer): it sits in a room or furniture, not in a box")
    boxes = {e: v for e, v in _entries(data).items() if e.startswith("box-")}
    done = set()
    for start in sorted(boxes):
        walk, at = [], start
        while at in boxes and at not in done and at not in walk:
            walk.append(at)
            at = boxes[at].get("in") if isinstance(boxes[at].get("in"), str) else None
        if at in walk:
            out.append(f"{where}: {min(walk[walk.index(at):])}.in loops back on itself")
        done.update(walk)
    return out


def chain(eid, entries, known):
    """(ids from `eid` up to the outermost holder found, True when that ends in a room)."""
    path, at = [eid], eid
    while True:
        if at in entries:
            up = entries[at].get("in")
        else:
            up = known.get(at, (None, None))[1]
        if not isinstance(up, str) or up in path or (up not in entries and up not in known):
            return path, at.startswith("rm-") and at in known
        path.append(up)
        at = up


def unplaced(data, known):
    entries = _entries(data)
    return sorted(e for e in entries if not chain(e, entries, known)[1])


def _clean(text):
    return "".join(c if c.isprintable() else "?" for c in str(text))


def label(eid, entries, known):
    if eid not in entries:
        return _clean(f"{eid}  {known[eid][0]}" if eid in known else f"{eid}  (not there)")
    e = entries[eid]
    text = f"{eid}  {e.get('name', '')}"
    if eid.startswith("it-"):
        text += f" x{e.get('count', 1)}"
    extra = [str(e[k]) for k in ("length", "ends") if k in e]
    extra += [f"{p.get('name')}={p.get('value')}" for p in e.get("props", []) if isinstance(p, dict)]
    if extra:
        text += " (" + ", ".join(extra) + ")"
    if isinstance(e.get("out"), dict):
        text += f" [lent to {e['out'].get('to', 'someone')} since {e['out'].get('since')}]"
    return _clean(text)


def _children(entries, known):
    out = {}
    for eid, e in entries.items():
        out.setdefault(e.get("in") if isinstance(e.get("in"), str) else None, []).append(eid)
    for eid, (_, parent) in known.items():
        if parent:
            out.setdefault(parent, []).append(eid)
    return out


def _in_use(entries, known):
    """Everything stored, and every holder above it: a place is worth listing when something is in it, at any depth."""
    used = set()
    for at in entries:
        while at not in used:
            used.add(at)
            up = entries[at].get("in") if at in entries else known[at][1]
            if not isinstance(up, str) or (up not in entries and up not in known):
                break
            at = up
    return used


def tree(root, entries, known, deep=True):
    """A stack rather than recursion: containment has no depth limit."""
    children, used = _children(entries, known), _in_use(entries, known)
    rooms = [e for e, (_, parent) in sorted(known.items()) if not parent and e in used]
    stack = [(root, 0)] if root else [(room, 0) for room in reversed(rooms)]
    out, seen = [], set()
    while stack:
        eid, depth = stack.pop()
        out.append("  " * depth + label(eid, entries, known))
        if eid in seen or (not deep and depth):
            continue
        seen.add(eid)
        below = sorted((c for c in children.get(eid, []) if c in used),
                       key=lambda c: label(c, entries, known).split("  ", 1)[1].lower())
        stack.extend((child, depth + 1) for child in reversed(below))
    return out


def find(data, known, words):
    entries = _entries(data)
    out = []
    for eid, e in sorted(entries.items()):
        parts = [eid, *(str(e[k]) for k in ("name", "notes", "ends", "length") if k in e)]
        parts += [str(t) for t in e.get("tags", [])]
        parts += [f"{p.get('name')} {p.get('value')}" for p in e.get("props", []) if isinstance(p, dict)]
        parts += [f"{k} {v}" for k, v in e.items() if k.startswith("x-")]
        text = " ".join(parts).lower()
        if all(w.lower() in text for w in words):
            out.append(label(eid, entries, known) + "   in " + where(eid, data, known))
    return out


def where(eid, data, known):
    entries = _entries(data)
    path, placed = chain(eid, entries, known)
    up = [_clean(entries[p].get("name", p) if p in entries else known[p][0]) for p in path[1:]]
    text = " < ".join(up)
    return text if placed else (text + " (unplaced)" if text else "nowhere (unplaced)")


def new_id(prefix, data):
    taken = set(_entries(data)) | set(data["retired"])
    while True:
        tail = "".join(secrets.choice(ALPHABET) for _ in range(4))
        eid = f"{prefix}-{tail}"
        if eid not in taken and any(c.isdigit() for c in tail):  # a digit keeps an id apart from words such as it-self
            return eid


def _get(entries, eid):
    if eid not in entries:
        raise InventoryError(f"no container or item {eid!r}")
    return entries[eid]


def _destination(dest, entries, known):
    if dest not in known and not (dest.startswith("box-") and dest in entries):
        raise InventoryError(f"{dest!r} is not a room, a piece of furniture or a container")
    return dest


COUNT = re.compile(r"^[+-]?[0-9]{1,6}$", re.ASCII)


def _text(what, value):
    if value is not None and (not value.strip() or not value.isprintable()):
        raise InventoryError(f"{what} must be printable text, not blank")


def change(data, known, args):
    """Apply one changing command to `data` in place; return the line to print."""
    entries = _entries(data)
    if args.action == "add":
        for what, value in (("the name", args.name), ("--ends", args.ends), *(("--tag", t) for t in args.tag or []),
                            *(("--prop", p) for p in args.prop or [])):
            _text(what, value)
        kind = "containers" if args.what == "box" else "items"
        entry = {"id": new_id("box" if args.what == "box" else "it", data), "name": args.name}
        if args.into:
            entry["in"] = _destination(args.into, entries, known)
        if args.fixed:
            entry["fixed"] = True
        for key, value in (("count", args.count), ("length", args.length), ("ends", args.ends), ("tags", args.tag)):
            if value is not None:
                entry[key] = value
        if args.prop:
            if not all("=" in p for p in args.prop):
                raise InventoryError("--prop is written name=value")
            entry["props"] = [dict(zip(("name", "value"), p.split("=", 1), strict=True)) for p in args.prop]
        data[kind].append(entry)
        return f"added {entry['id']}"
    if args.action == "mv":
        dest = None if args.unplaced else _destination(args.into, entries, known)
        ids = list(dict.fromkeys(args.ids))
        for eid in ids:
            entry = _get(entries, eid)
            if dest is None:
                entry.pop("in", None)
            else:
                entry["in"] = dest
        return f"moved {len(ids)}"
    entry = _get(entries, args.id)
    if args.action == "count":
        if not args.id.startswith("it-") or not COUNT.fullmatch(args.value):
            raise InventoryError("count takes an item id and a number such as 3, +2 or -1")
        total = int(args.value) if args.value[0] not in "+-" else entry.get("count", 1) + int(args.value)
        if total < 0:
            raise InventoryError(f"that would leave {total}")
        entry["count"] = total
        return f"{args.id}: {total}"
    if args.action == "lend":
        _text("--to", args.to)
        entry["out"] = {"to": args.to, "since": datetime.date.today().isoformat()}
        return f"lent {args.id}"
    if args.action == "return":
        if entry.pop("out", None) is None:
            raise InventoryError(f"{args.id} is not lent")
        return f"returned {args.id}"
    inside = [e for e in entries.values() if e.get("in") == args.id]
    for e in inside:  # removing a box never removes what was in it
        e.pop("in")
    for kind in KINDS:
        data[kind] = [e for e in data[kind] if e is not entry]
    data["retired"].append(args.id)
    return f"removed {args.id}" + (f"; {len(inside)} thing(s) in it are now unplaced" if inside else "")


def add_parser(sub):
    p = sub.add_parser("inv", help="what is stored where: find, ls, where, add, mv, count, lend, return, rm, check")
    p.add_argument("--house")
    p.add_argument("--state", help="look at the rooms and furniture of a planned state (ls, find, where, check)")
    a = p.add_subparsers(dest="action", required=True)
    a.add_parser("find", help="things whose name, tags or properties hold every word").add_argument("words", nargs="+")
    c = a.add_parser("ls", help="what is in a room, piece of furniture or container")
    c.add_argument("id", nargs="?")
    c.add_argument("--tree", action="store_true", help="all the way down")
    c.add_argument("--unplaced", action="store_true")
    a.add_parser("where", help="where one thing is").add_argument("id")
    c = a.add_parser("add")
    c.add_argument("what", choices=("item", "box"))
    c.add_argument("name")
    c.add_argument("--in", dest="into")
    c.add_argument("--count", type=int)
    c.add_argument("--length")
    c.add_argument("--ends")
    c.add_argument("--tag", action="append")
    c.add_argument("--prop", action="append")
    c.add_argument("--fixed", action="store_true", help="a shelf or drawer")
    c = a.add_parser("mv")
    c.add_argument("ids", nargs="+")
    group = c.add_mutually_exclusive_group(required=True)
    group.add_argument("--to", dest="into")
    group.add_argument("--unplaced", action="store_true")
    c = a.add_parser("count")
    c.add_argument("id")
    c.add_argument("value")
    c = a.add_parser("lend")
    c.add_argument("id")
    c.add_argument("--to", required=True)
    for name in ("return", "rm"):
        a.add_parser(name).add_argument("id")
    a.add_parser("check", help="validate the inventory against the plain spec")


def run(house, kinds, args):
    """The lines to print, and the exit code."""
    if args.action not in CHANGING:
        return _run(house, kinds, args)
    if args.state:
        raise InventoryError("a state is a plan: look with ls, find, where or check; change the inventory without --state")
    with _locked(folder(house)):
        return _run(house, kinds, args)


def _run(house, kinds, args):
    data = load(house)
    known = places(house, kinds, args.state)
    found = problems(house, kinds, data)
    if args.action == "check":
        loose = [f"unplaced: {label(e, _entries(data), known)}" for e in unplaced(data, known)] if not found else []
        return found + loose + [f"inventory: {len(found)} problem(s)"], 1 if found else 0
    if found:
        raise InventoryError("\n".join(found))
    entries = _entries(data)
    if args.action == "find":
        return find(data, known, args.words) or ["nothing found"], 0
    if args.action == "where":
        _get(entries, args.id)
        return [label(args.id, entries, known) + "   in " + where(args.id, data, known)], 0
    if args.action == "ls":
        if args.unplaced:
            return [label(e, entries, known) for e in unplaced(data, known)] or ["nothing is unplaced"], 0
        if args.id and args.id not in entries and args.id not in known:
            raise InventoryError(f"no room, furniture or container {args.id!r}")
        return tree(args.id, entries, known, deep=args.tree or not args.id) or ["nothing stored yet"], 0
    said = change(data, known, args)
    after = problems(house, kinds, data)
    if after:
        raise InventoryError("not saved:\n" + "\n".join(after))
    save(house, data)
    return [said], 0
