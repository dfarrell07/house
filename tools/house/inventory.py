"""`make inv`: what is stored where (docs/spec-inventory.md "Inventory").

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
from . import checks, query, spec, states
from .redact import shown_id

FILE = "inventory.yml"
KINDS = ("containers", "items")
HOLDERS = ("rm-", "fur-", "box-")
ALPHABET = "abcdefghjkmnpqrstuvwxyz23456789"  # no 0/o, 1/i/l: an id is written on a box by hand
CHANGING = ("add", "mv", "count", "lend", "return", "rm")


class InventoryError(ValueError):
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
                                 "(the inventory bundle comes with a newer template; docs/spec-inventory.md)")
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
    found = []
    doc = spec.document(path, found) if path.is_file() else {}
    if found:
        raise InventoryError(found[0])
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
    again = yaml.load(text, Loader=spec.Loader)  # noqa: S506 - Loader subclasses SafeLoader
    if odd := [e["id"] for kind in KINDS for e, read in zip(data[kind], again.get(kind, []), strict=True) if e != read]:
        raise InventoryError(f"not saved: a number or a text of {', '.join(odd)} would read as another one: correct it by hand")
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
        found = states.apply(house, kinds, state)[0]
    else:
        found = query.index(house)
    rooms = {eid: (str(d.get("name", eid)), None) for eid, (kind, d, *_) in found.items() if kind == "rooms"}
    furniture = {}
    for eid, (kind, d, *_) in found.items():
        if kind == "furnishings":  # `make inv` does not check the plain spec, so a room may be anything
            room = d.get("room") if isinstance(d.get("room"), str) and d["room"] in rooms else None
            furniture[eid] = (str(d.get("name") or d.get("form", eid)), room)
    return {**rooms, **furniture}


def _entries(data):
    """id -> element. This and all below read an inventory that has no `problems`."""
    return {e["id"]: e for kind in KINDS for e in data[kind]}


def problems(house, kinds, data):
    """What is wrong with the inventory itself (an unplaced thing is not wrong: see `unplaced`)."""
    out = []
    where = Path(house).name + "/" + FILE
    check = spec.Check(where, kinds, set(), {}, out)
    seen, retired, boxes = set(), set(), {}
    prefixes = tuple(kinds[k]["prefix"] for k in KINDS)
    for i, r in enumerate(data["retired"]):
        if spec.is_id(r, *prefixes):
            retired.add(r)
        else:
            out.append(f"{where}: retired element {i} must be the id of a removed container or item")
    for kind in KINDS:
        prefix = kinds[kind]["prefix"]
        for i, item in enumerate(data[kind]):
            eid = item.get("id") if isinstance(item, dict) else None
            if not spec.is_id(eid, prefix):
                out.append(f"{where}: {kind} element {i} needs an id starting {prefix}-, got {shown_id(eid)}")
                continue
            if eid in seen:
                out.append(f"{where}: duplicate id {shown_id(eid)}")
            seen.add(eid)
            if eid in retired:
                out.append(f"{where}: id {shown_id(eid)} is retired and cannot be used again")
            sound = check.element(item, kinds[kind], eid)
            parent = sound.get("in")
            if kind == "containers":
                boxes[eid] = (kind, sound, where)
            if parent is not None and not parent.startswith(HOLDERS):
                out.append(f"{where}: {eid}.in must name a room, a piece of furniture or a container")
            elif kind == "containers" and sound.get("fixed") and parent is not None and parent.startswith("box-"):
                out.append(f"{where}: {eid} is fixed (a shelf or drawer): it sits in a room or furniture, not in a box")
    checks.loops(boxes, {"containers": "in"}, lambda f, item, key, why: out.append(f"{f}: {why}"))
    return out


def _holder(eid, entries, known):
    """The id of what `eid` is in, or None when nobody says or that is not there any more."""
    up = entries[eid].get("in") if eid in entries else known[eid][1]
    return up if up in entries or up in known else None


def chain(eid, entries, known):
    """(ids from `eid` up to the outermost holder found, True when that is a room)."""
    path = [eid]
    while up := _holder(path[-1], entries, known):
        path.append(up)
    return path, path[-1].startswith("rm-")


def unplaced(entries, known):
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
    extra += [f"{p['name']}={p['value']}" for p in e.get("props", [])]
    if extra:
        text += " (" + ", ".join(extra) + ")"
    if "out" in e:
        text += f" [lent to {e['out'].get('to', 'someone')} since {e['out']['since']}]"
    return _clean(text)


def tree(root, entries, known, deep=True):
    """Lines for a place and what is in it, or for every place that nothing holds: a room. A piece of furniture counts when something is
    stored in it, at any depth. A stack rather than recursion: containment has no depth limit."""
    used, children = set(), {}
    for at in entries:
        while at and at not in used:
            used.add(at)
            up = _holder(at, entries, known)
            children.setdefault(up, []).append(at)
            at = up
    stack = [(e, 0) for e in ([root] if root else sorted((e for e in used if e in known and not _holder(e, entries, known)), reverse=True))]
    out = []
    while stack:
        eid, depth = stack.pop()
        out.append("  " * depth + label(eid, entries, known))
        if deep or not depth:
            below = sorted(children.get(eid, []), key=lambda c: label(c, entries, known).split("  ", 1)[1].lower())
            stack.extend((child, depth + 1) for child in reversed(below))
    return out


def find(entries, known, words):
    out = []
    for eid, e in sorted(entries.items()):
        parts = [eid, *(str(e[k]) for k in ("name", "notes", "ends", "length") if k in e)]
        parts += [str(t) for t in e.get("tags", [])]
        parts += [f"{p['name']} {p['value']}" for p in e.get("props", [])]
        parts += [f"{k} {v}" for k, v in e.items() if k.startswith("x-")]
        text = " ".join(parts).lower()
        if all(w.lower() in text for w in words):
            out.append(label(eid, entries, known) + "   in " + where(eid, entries, known))
    return out


def where(eid, entries, known):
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
    data, known = load(house), places(house, kinds, args.state)
    if found := problems(house, kinds, data):
        if args.action == "check":
            return [*found, f"inventory: {len(found)} problem(s)"], 1
        raise InventoryError("\n".join(found))
    entries = _entries(data)
    if args.action == "check":
        return [f"unplaced: {label(e, entries, known)}" for e in unplaced(entries, known)] + ["inventory: 0 problem(s)"], 0
    if args.action == "find":
        return find(entries, known, args.words) or ["nothing found"], 0
    if args.action == "where":
        _get(entries, args.id)
        return [label(args.id, entries, known) + "   in " + where(args.id, entries, known)], 0
    if args.action == "ls":
        if args.unplaced:
            return [label(e, entries, known) for e in unplaced(entries, known)] or ["nothing is unplaced"], 0
        if args.id and args.id not in entries and args.id not in known:
            raise InventoryError(f"no room, furniture or container {args.id!r}")
        return tree(args.id, entries, known, deep=args.tree or not args.id) or ["nothing stored yet"], 0
    said = change(data, known, args)
    if found := problems(house, kinds, data):
        raise InventoryError("not saved:\n" + "\n".join(found))
    save(house, data)
    return [said], 0
