"""The measuring sheet (docs/measuring-sheet.md): a CSV that a phone's spreadsheet fills in under the house, and the reading of it back.

One row is one thing to read off. A blank value is not measured: nothing is written for it, and nothing is ever guessed. The whole
sheet is applied to a copy of the house first, and only a result that passes the checks reaches the house.
"""

import csv
import datetime
import io
import json
import math
import shutil
import tempfile
from contextlib import ExitStack
from fractions import Fraction
from pathlib import Path

import yaml

from tools.foundation import scan

from . import query, spec, states, units

HEADER = ["id", "field", "value", "unit", "tol", "method", "how to read it"]
PREFIX = {"post": "posts", "beam": "beams", "brace": "braces"}
FLOOR = ("level-line", "floor")
SIZE_TOL, PLACE_TOL = "3", "25"  # mm, what docs/measuring-supports.md asks for
# field -> (what measures it, the tol in mm that the sheet starts with, how)
FIELDS = {
    "form": ("", "", "post = stands on something; pile = goes into the ground"),
    "at.x": ("", "", "middle of the post: tape to the RIGHT of your zero, on your sketch from above (minus = left)"),
    "at.y": ("", "", "middle of the post: tape DOWN the sketch from your zero (minus = up)"),
    "shape": ("", "", "rect or round"),
    "width": ("tape", SIZE_TOL, "thickness left-right on the sketch; rock the tape to the smallest reading. Brace: as seen from above; "
              "round: the diameter (once round / 3.14)"),
    "depth": ("tape", SIZE_TOL, "the other thickness; round: the diameter again. Brace: square to its length"),
    "height": ("tape", SIZE_TOL, "beam or joist, underside to top, as the tape reads it (not the size it is sold by)"),
    "floor": ("level", PLACE_TOL, "stretch ONE level line under the house: how far the house floor is above it (at a door or stair)"),
    "top": ("level", PLACE_TOL, "from the level line to the top of it: up is plus, below the line is minus"),
    "ground": ("level", PLACE_TOL, "from the level line to the ground beside it: below the line is minus"),
    "from.x": ("", "", "one end of the beam (first joist): right of zero"), "from.y": ("", "", "the same end: down from zero"),
    "to.x": ("", "", "the other end: right of zero"), "to.y": ("", "", "the other end: down from zero"),
    "on": ("", "", "what it rests on directly: ids with spaces between"),
    "spacing": ("tape", PLACE_TOL, "row of joists: middle of one to middle of the next; each next one is to the LEFT going from -> to"),
    "count": ("", "", "how many joists in the row, counted"),
    "end1.post": ("", "", "the post at one end of the brace (id)"), "end2.post": ("", "", "the post at the other end (id)"),
    "end1.from": ("", "", "middle of that end: how far from the middle of its post, toward the other post"),
    "end2.from": ("", "", "the same at the other end, toward the first post"),
    "end1.height": ("level", PLACE_TOL, "middle of that end, from the level line: below is minus"),
    "end2.height": ("level", PLACE_TOL, "middle of the other end, from the level line: below is minus"),
    "pulls_only": ("", "", "yes for a rod, cable or thin board that gives way when pushed; no if not"),
    "material": ("", "", "kind of wood or metal, only from a stamp, tag or paper, such as treated pine; else leave blank"),
    "notes": ("", "", "wood lost, lean, rust, straps, bolts. Nothing that says where the house is, no codes, no security items"),
}
PASSES = (  # in the order one walks: (title, kind, fields)
    ("WHERE THEY STAND", "posts", ("form", "at.x", "at.y")),
    ("HOW THICK", "posts", ("shape", "width", "depth")),
    ("HEIGHTS, from one level line", "posts", ("top", "ground")),
    ("BEAMS AND JOISTS", "beams", ("from.x", "from.y", "to.x", "to.y", "width", "height", "top", "on", "spacing", "count")),
    ("BRACES", "braces", ("end1.post", "end1.from", "end1.height", "end2.post", "end2.from", "end2.height", "shape", "width",
                          "depth", "pulls_only")),
    ("WHAT IT IS MADE OF", None, ("material",)),
    ("WHAT YOU SAW", None, ("notes",)),
)
NO_UNIT = {"form", "shape", "on", "count", "pulls_only", "notes", "end1.post", "end2.post", "material"}
SIGNED = {"at.x", "at.y", "from.x", "from.y", "to.x", "to.y", "floor", "top", "ground", "end1.height", "end2.height"}


class SheetError(ValueError):
    pass


def _spec(house):
    """id -> (file, kind, node, element) of every element in the spec files."""
    out = {}
    for f in spec.yaml_files(house / "spec"):
        text = f.read_text()
        root, data = yaml.compose(text, Loader=spec.Loader), yaml.load(text, Loader=spec.Loader)  # noqa: S506 - a SafeLoader
        for key, items in root.value if root else ():
            if key.value != "schema_version":
                out |= {item["id"]: (f, key.value, node, item) for node, item in zip(items.value, data[key.value], strict=True)}
    return out


def _level(found, wanted):
    levels = [i for i, (_, kind, *_) in found.items() if kind == "levels"]
    if wanted and wanted not in levels:
        raise SheetError(f"no level {wanted!r}; the house has: {', '.join(levels) or 'none'}")
    if not wanted and len(levels) > 1:
        raise SheetError(f"the house has several levels: give --level, one of {', '.join(levels)}")
    return wanted or (levels[0] if levels else None)


def _ends(item, found):
    """The posts that a brace of the house is tied to at its first and its second end, or None."""
    path = item.get("path") or []
    posts = [(i, found[i][3]["at"]) for i in item.get("ties", []) if i in found and found[i][1] == "posts" and "at" in found[i][3]]
    if len(path) != 2 or len(posts) != 2:
        return None
    ends = [[float(units.to_si(v, "length")) for v in p] for p in path]
    at = [[float(units.to_si(v, "length")) for v in p] for _, p in posts]
    swap = math.dist(ends[0], at[1]) < math.dist(ends[0], at[0])
    return [posts[swap][0], posts[not swap][0]]


def blank(house, counts, unit="mm", level=None, kinds=None, sealed=()):
    """The sheet as CSV text: the posts, beams and braces of the house by their ids, and `counts[kind]` new ones."""
    found = _spec(house)
    level = _level(found, level)
    rows = {kind: {i: item for i, (_, k, _, item) in found.items() if k == kind and item.get("level") == level} for kind in PREFIX.values()}
    used = set(found) | (spec.retired(house, kinds, sealed, []) if kinds else set())
    for prefix, kind in PREFIX.items():
        n = 1
        for _ in range(counts.get(kind, 0)):
            while f"{prefix}-{n:02d}" in used:
                n += 1
            rows[kind][f"{prefix}-{n:02d}"] = None
            n += 1
    out = io.StringIO()
    w = csv.writer(out, lineterminator="\r\n")
    w.writerow(HEADER)
    w.writerow([f"# Type only in `value`. Blank = not measured: never guess. Numbers are in the `unit` column ({unit}); you may type "
                "another, such as 6 ft 8 in. Rows beginning with # are skipped."])
    w.writerow(["# Look from outside first. Stay out if the house leans, a support is broken or rotted, or there is standing water "
                "or a loose wire. Tell someone before you go under."])
    zero = next((f"{i} is at x {p['at'][0]}, y {p['at'][1]}" for i, p in rows["posts"].items() if p and "at" in p), None)
    w.writerow([f"# Zero for x and y: {'as in the house: ' + zero if zero else 'the middle of your first post'}. "
                "Also measure both diagonals and opposite sides, and note them."])
    size, place = (f"{SIZE_TOL} mm", f"{PLACE_TOL} mm") if unit == "mm" else ("1/8 in", "1 in")
    tol = {"": "", SIZE_TOL: size, PLACE_TOL: place}

    def row(i, field):
        method, t, how = FIELDS[field]
        given = ""
        if field.endswith(".post") and rows["braces"][i]:
            given = (_ends(rows["braces"][i], found) or ["", ""])[field == "end2.post"]
        w.writerow([i, field, given, "" if field in NO_UNIT else unit, tol[t], method, how])

    for title, kind, fields in PASSES:
        w.writerow([f"# --- {title} ---"])
        if "top" in fields and kind == "posts":
            row(*FLOOR)
        for k in [kind] if kind else PREFIX.values():
            for i, item in rows[k].items():
                for field in fields:
                    if k == "braces" and item and field.startswith("end") and not field.endswith("height") and not _ends(item, found):
                        continue  # a knee brace and the like: its ends on the plan are not read off from two posts
                    if field.startswith(("from.", "to.")) and item and len(item.get("path", [1, 2])) != 2:
                        continue
                    row(i, field)
    return out.getvalue()


def read(text):
    """(id, field) -> (row number, value, unit, tol, method) of the rows that hold a value."""
    text = text.lstrip("\ufeff")
    head = next((n for n, line in enumerate(text.splitlines()) if line.lower().startswith(("id,field,", "id;field;"))), None)
    if head is None:
        raise SheetError("no row `id,field,value,...`: export the sheet from Numbers as CSV and keep its first row")
    sep = text.splitlines()[head][2]
    rows, out, seen = list(csv.reader(io.StringIO(text), delimiter=sep)), {}, set()
    if [c.strip().lower() for c in next(csv.reader([text.splitlines()[head]], delimiter=sep))[:6]] != HEADER[:6]:
        raise SheetError(f"the first row is not {','.join(HEADER[:6])}: add or move no column")
    for n, cells in enumerate(rows, 1):
        if n <= head + 1 or not cells or cells[0].strip().startswith("#"):
            continue
        i, field, value, unit, tol, method = (c.strip() for c in (cells + [""] * 6)[:6])
        if not value or field.endswith(".post") and not i:
            continue
        where = f"row {n} ({i} {field})"
        if (i, field) != FLOOR and (field not in FIELDS or field == "floor" or i.split("-")[0] not in PREFIX or not spec.is_id(i, *PREFIX)):
            raise SheetError(f"{where}: unknown id or field; ids are post-, beam- or brace- and a slug")
        if (i, field) in seen:
            raise SheetError(f"{where}: this id and field are on two rows: keep one")
        seen.add((i, field))
        if sep == ";" and field not in ("notes", "material"):
            value, tol = value.replace(",", "."), tol.replace(",", ".")
        if field not in ("notes", "material"):  # a phone capitalises words and turns a minus into a dash
            value = value.lower().replace("\u2212", "-").replace("\u2013", "-")
        elif field == "material":
            value = value.lower()
        out[i, field] = (n, value, unit, tol, method.lower())
    return out


def _quantity(where, value, unit, signed):
    text = value if any(c.isalpha() for c in value) else f"{value} {unit}"
    try:
        si = units.to_si(text, "length")
    except units.UnitError as e:
        raise SheetError(f"{where}: {e}") from None
    if si < 0 and not signed:
        raise SheetError(f"{where}: a size is above 0, got {text}")
    return text, si


def _mm(si):
    return f"{float(round(si * 1000, 1)):g} mm"


def convert(house, text, kinds, sealed, date=None, level=None, private=()):
    """Apply a filled sheet to the house and return what was done, one line each. Nothing is written unless all of it is good.
    `private` are patterns that no note may match."""
    with query.locked(Path(house)):
        return _convert(Path(house), text, kinds, sealed, date, level, private)


def _convert(house, text, kinds, sealed, date, level, private):
    dated, date = bool(date), date or datetime.date.today().isoformat()
    try:
        datetime.date.fromisoformat(date)
    except ValueError:
        raise SheetError(f"--date is a day such as 2026-05-01, got {date!r}") from None
    if problems := spec.validate_house(house, kinds, sealed):
        raise SheetError("the house fails its checks as it is: run make check and fix that first\n" + "\n".join(problems))
    cells, found = read(text), _spec(house)
    if not cells:
        return ["nothing is filled in: nothing written"]
    level = _level(found, level)
    new_level = level is None
    level = level or "lv-1"
    changes, readings, replaced, where_of = {}, [], [], {}  # id -> {key: YAML text}
    floor = None
    if FLOOR in cells:
        n, value, unit, *_ = cells[FLOOR]
        floor = _quantity(f"row {n} (level-line floor)", value, unit, True)[1]
    points = {}  # (id, key) -> {(index of the point, 0 = x): text}
    for (i, field), (n, value, unit, tol, method) in cells.items():
        if (i, field) == FLOOR:
            continue
        where, kind = f"row {n} ({i} {field})", PREFIX[i.split("-")[0]]
        item = found[i][3] if i in found else {}
        where_of.setdefault(i, []).append(n)
        change = changes.setdefault(i, {})
        if i in found and item.get("level") != level:
            raise SheetError(f"{where}: {i} is on level {item.get('level')}, not {level}: give --level")
        allowed = {f for _, k, fields in PASSES for f in fields if k in (kind, None)}
        if field not in allowed:
            raise SheetError(f"{where}: {kind} have no such field")
        if field in ("notes", "material"):
            if scan.scan_text(value) or any(p.search(value) for p in private):
                raise SheetError(f"{where}: this looks like an address, a place, a code or a secret: reword it (docs/foundation.md)")
            if field == "material":
                change[field] = json.dumps(value)
            elif f"; {value}; " not in f"; {item.get('notes', '')}; ":
                change["notes"] = json.dumps("; ".join(filter(None, [item.get("notes"), value])))
        elif field in ("form", "shape"):
            if value not in (words := ("post", "pile") if field == "form" else ("rect", "round")):
                raise SheetError(f"{where}: type {' or '.join(words)}")
            change[field] = value
        elif field == "pulls_only":
            if value not in ("yes", "no", "true", "false"):
                raise SheetError(f"{where}: type yes or no")
            change[field] = "true" if value in ("yes", "true") else "false"
        elif field == "count":
            if not (value.isascii() and value.isdigit()):
                raise SheetError(f"{where}: a whole number, got {value!r}")
            change[field] = value
        elif field == "on" or field.endswith(".post"):
            ids = value.replace(",", " ").split()
            if not all(spec.is_id(x, *PREFIX, "slab", "wall") for x in ids) or field != "on" and len(ids) != 1:
                raise SheetError(f"{where}: type the id, such as post-01{' (several with spaces between)' if field == 'on' else ''}")
            if field == "on":
                change[field] = f"[{', '.join(ids)}]"
            elif i in found and ids[0] not in ([ends[field == "end2.post"]] if (ends := _ends(item, found)) else item.get("ties", [])):
                raise SheetError(f"{where}: {i} is tied to {', '.join(item.get('ties', [])) or 'no post'}: change the brace by hand")
            elif i not in found:
                change["ties"] = f"[{', '.join(cells[i, f][1] for f in ('end1.post', 'end2.post') if (i, f) in cells)}]"
        elif field.endswith(".from"):
            points.setdefault((i, "ends"), {})[field] = _quantity(where, value, unit, False)
        else:
            written, si = _quantity(where, value, unit, field in SIGNED)
            if field in ("top", "ground") or field.endswith(".height"):
                if floor is None:
                    raise SheetError(f"{where}: fill in the row `level-line floor` too: heights count from the house floor")
                si -= floor
                written = _mm(si)
            if field.endswith(".height"):
                points.setdefault((i, "heights"), {})[int(field[3]) - 1] = written
            elif "." in field:
                name, axis = field.split(".")
                key, k = ("at", 0) if name == "at" else ("path", ("from", "to").index(name))
                points.setdefault((i, key), {})[k, "xy".index(axis)] = written
            else:
                change[field] = written
                try:
                    tol_text = _quantity(where, tol, unit, False)[0] if tol else None
                except SheetError:
                    raise SheetError(f"{where}: `tol` is how far off the reading may be, such as 3") from None
                if tol_text is None:
                    raise SheetError(f"{where}: fill in `tol`, how far off the reading may be")
                readings.append((i, field, written, tol_text, method))

    places = {i: element["at"] for i, (*_, element) in found.items() if "at" in element}  # and those of the sheet, as they come
    for (i, key), got in sorted(points.items(), key=lambda p: p[0][1] == "ends"):  # the places of posts first
        old = found[i][3].get("path" if key == "ends" else key) if i in found else None
        where = f"row {where_of[i][0]} ({i})"
        if key == "ends":
            posts = [cells.get((i, f"end{e}.post"), (0, ""))[1] for e in (1, 2)]
            at = [places.get(p) for p in posts]
            if len(got) != 2 or None in at:
                raise SheetError(f"{where}: a brace's place needs end1.post, end2.post, end1.from and end2.from, and both posts' x and y")
            a, b = ([float(units.to_si(v, "length")) for v in p] for p in at)
            if (long := math.dist(a, b)) == 0:
                raise SheetError(f"{where}: the two posts stand in one place")
            ends = []
            for e, (start, other) in enumerate(((a, b), (b, a)), 1):
                share = float(got[f"end{e}.from"][1]) / long
                ends.append([_mm(Fraction(s + (o - s) * share)) for s, o in zip(start, other, strict=True)])
            value, key = ends, "path"
        elif key == "heights":
            value = [got.get(k, old[k] if old else None) for k in (0, 1)]
        elif key == "at":
            value = [got.get((0, a), old[a] if old else None) for a in (0, 1)]
        else:
            value = [[got.get((k, a), old[k][a] if old else None) for a in (0, 1)] for k in (0, 1)]
        if None in (flat := [v for p in value for v in (p if isinstance(p, list) else [p])]) or not flat:
            raise SheetError(f"{where}: {key} is new here, so fill in all of its rows (both x and y, both ends)")
        if key == "at":
            places[i] = value
        changes[i][key] = _flow(value)

    edits, fresh = {}, {}
    for i, change in changes.items():
        if i not in found:
            if change:
                fresh.setdefault(PREFIX[i.split("-")[0]], []).append({"id": i, "level": level, **change})
            continue
        f, _, node, item = found[i]
        source = f.read_text()
        values = {k.value: v for k, v in node.value}
        for key, new in change.items():
            if key in values:
                if _same(item[key], yaml.load(new, Loader=spec.Loader)):  # noqa: S506 - a SafeLoader
                    continue
                start, end = values[key].start_mark.index, values[key].end_mark.index
                end = start + len(source[start:end].rstrip())
                if "#" in source[start:end] and key != "notes":
                    raise SheetError(f"row {where_of[i][0]} ({i}): `{key}` has a comment inside it: change it by hand")
                was = json.dumps(item[key]) if isinstance(item[key], str) and key in ("notes", "material") else _flow(item[key])
                replaced.append(f"{i}.{key} was {was}")
                edits.setdefault(f, []).append((start, end, new))
            elif node.flow_style:
                at = values["id"].end_mark.index
                edits.setdefault(f, []).append((at, at, f", {key}: {new}"))
            else:
                at = source.find("\n", values["id"].end_mark.index) % (len(source) + 1)
                edits.setdefault(f, []).append((at, at, f"\n{' ' * node.start_mark.column}{key}: {new}"))

    old = [item for _, kind, _, item in found.values() if kind == "measurements"]
    used = set(found) | spec.retired(house, kinds, sealed, []) if readings else set()
    n, again = 0, []
    for i, field, value, tol, method in readings:
        of = sorted((m for m in old if m["of"] == f"{i}.{field}"), key=lambda m: str(m["on"]))
        # a day that was typed records a confirming reading; without one, what the house holds read on the latest day is the same sheet
        if dated:
            seen = any(_same(m["value"], value) for m in of if str(m["on"]) == date)
        else:
            seen = i in found and field in found[i][3] and _same(found[i][3][field], value) and any(
                _same(m["value"], value) and _same(m.get("tol", tol), tol) and m.get("method", "") == method
                for m in of if m["on"] == of[-1]["on"])
        if seen:
            again += [] if dated else [f"{i}.{field}"]
            continue
        n += 1
        while (ms := f"ms-{date.replace('-', '')}-{n}") in used:
            n += 1
        fresh.setdefault("measurements", []).append(
            {"id": ms, "of": f"{i}.{field}", "value": value, "tol": tol, "on": date, **({"method": method} if method else {})})
    skipped = [f"not recorded again: {', '.join(again)} (give --date)"] if again else []
    if not edits and not fresh:
        return ["the house holds all of this already: nothing written", *skipped]
    if new_level:
        if "buildings" not in {kind for _, kind, *_ in found.values()}:
            fresh["buildings"] = [{"id": "bld-main", "name": "Main building"}]
        building = next((i for i, (_, kind, *_) in found.items() if kind == "buildings"), "bld-main")
        fresh["levels"] = [{"id": level, "building": building, "elevation": "0 m"}]

    with tempfile.TemporaryDirectory() as tmp:
        stage = Path(tmp) / house.name
        shutil.copytree(house, stage, ignore=shutil.ignore_patterns("sealed", "unlocked"))
        written = []
        for f, spans in edits.items():
            source = f.read_text()
            for start, end, new in _joined(spans):
                source = source[:start] + new + source[end:]
            (stage / f.relative_to(house)).write_text(source)
            written.append(f.relative_to(house))
        if fresh or replaced:
            k, name = 1, f"measured-{date}.yml"
            while (house / "spec" / name).exists():
                k += 1
                name = f"measured-{date}-{k}.yml"
            lines = ["schema_version: 1", *(f"# replaced: {r}".replace("\n", " ") for r in replaced)]
            for kind, items in fresh.items():
                lines.append(f"{kind}:")
                lines += ["  - {" + ", ".join(f"{k_}: {v}" for k_, v in item.items()) + "}" for item in items]
            (stage / "spec" / name).write_text("\n".join(lines) + "\n")
            written.append(Path("spec") / name)
        problems = spec.validate_house(stage, kinds, sealed) or states.validate_states(stage, kinds, sealed)
        if problems:
            rows = [f"{p.replace(str(stage) + '/', '')}" + "".join(
                f"  <- sheet row {', '.join(map(str, where_of[i]))}" for i in where_of if i in p) for p in problems]
            raise SheetError("nothing written; fix these rows and run again:\n" + "\n".join(rows))
        _publish(house, stage, written)
    made = [f"new: {item['id']}" for kind in PREFIX.values() for item in fresh.get(kind, [])]
    return [*made, *(f"replaced: {r}" for r in replaced), *skipped, *(f"wrote {rel}" for rel in written)]


def _publish(house, stage, written):
    """Prepare on each destination filesystem and keep any backups that rollback cannot restore."""
    recovery = {}

    def cleanup(folder):
        if folder not in recovery:
            shutil.rmtree(folder)

    def restore(old, target):
        try:
            old.replace(target)
        except OSError as error:
            recovery[old.parent] = f"restore {target} from {old} ({error})"

    try:
        with ExitStack() as scratch, ExitStack() as rollback:
            ready = []
            for rel in written:
                target = house / rel
                folder = Path(tempfile.mkdtemp(dir=target.parent))
                scratch.callback(cleanup, folder)
                new, old = folder / "new", folder / "old"
                shutil.copy(stage / rel, new)
                try:
                    old.hardlink_to(target)
                except FileNotFoundError:
                    old = None
                ready.append((new, target, old))
            for new, target, old in ready:
                new.replace(target)
                if old is None:
                    rollback.callback(target.unlink)
                else:
                    rollback.callback(restore, old, target)
            rollback.pop_all()
    except OSError as error:
        if recovery:
            raise OSError(f"{error}\n" + "\n".join(recovery.values())) from error
        raise


def _joined(edits):
    """Edits of one file from its end to its start, the insertions at one place made one, in their order."""
    at = {}
    for start, end, new in edits:
        at[start, end] = at.get((start, end), "") + new
    return [(start, end, new) for (start, end), new in sorted(at.items(), reverse=True)]


def _flow(value):
    return f"[{', '.join(map(_flow, value))}]" if isinstance(value, list) else str(value).lower() if isinstance(value, bool) else str(value)


def _same(a, b):
    """Two values of the spec that say the same, whatever the unit."""
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(map(_same, a, b))
    try:
        return abs(units.to_si(a, "length") - units.to_si(b, "length")) < Fraction(1, 10000)
    except units.UnitError:
        return a == b
