"""`python3 -m tools.house <command>`: `check` is the gate that every hook, CI and `make check` runs; the others are in `--help`."""

import argparse
import gc
import re
import subprocess
import sys
from pathlib import Path

from tools.foundation import __main__ as foundation
from tools.foundation import policy, scan

from . import (
    decisions,
    dxf,
    export,
    frame,
    gltf,
    ifc,
    inventory,
    newhouse,
    output,
    plan,
    quantities,
    query,
    sheet,
    spec,
    states,
    storms,
    study_file,
    study_text,
    unmeasured,
    units,
    wind,
    words,
)

SHA256_LINE = re.compile(r"^[ \t]*(?:- )?sha256:[ \t]*(\x22?|\x27?)[0-9a-f]{64}\1[ \t]*\r?$", re.MULTILINE | re.ASCII)
# a number and one of these is a size or a part of a road, and a code after one of the others opens nothing
NO_HOUSE = r"(?!(?:mm|cm|m|in|ft|car|lane)\b)"
NO_LOCK = "".join(f"(?<!{word} )" for word in ("colour", "color", "ral", "paint", "part", "model", "order", "error", "zip"))
SEALED_SHAPES = (  # what a sealed fact looks like in a text, beside the secrets of scan.SHAPES
    ("a street address", re.compile(r"\b\d{1,5}[A-Za-z]? " + NO_HOUSE + r"(?:[NSEW]{1,2}\.? )?(?:(?:[A-Z][\w'-]* ){1,3}|\w+ )"
                                    r"(?:(?i:street|road|avenue|lane|drive|boulevard|highway)|St|Rd|Ave|Ln|Dr|Blvd|Hwy|Ct|Court|Way|Circle)\b")),
    ("coordinates", re.compile(r"(?<![\d.])\d{1,3}\.\d{4,}(?:°? ?[NSEW])?[,; ]+-?\d{1,3}\.\d{4,}(?![\d.])")),
    ("a door or alarm code", re.compile(  # four to eight digits, not a year
        NO_LOCK + r"\b(?:code|pin|passcode|combination)(?: is|:| =)? [\"'`#]?(?!(?:19|20)\d\d\b)\d{4,8}\b", re.I)),
)
SECURITY = re.compile(r"(?<!smoke-)\b(?:alarm|camera|cctv|keypad|lockbox|safe|valuables)s?\b")  # in an id
ROOT = Path(__file__).resolve().parents[2]
OUTPUTS = {  # command -> (what it writes, its own option beside --house and --state)
    "export": ("the plain spec as deterministic JSON on stdout", None),
    "plan": ("one level as an SVG floor plan on stdout", "--level"),
    "dxf": ("one level as a CAD drawing (DXF, mm) on stdout", "--level"),
    "frame": ("posts, beams and braces as nodes, members and joints, for a program that works out forces, as JSON on stdout", None),
    "gltf": ("a 3D model (.glb) in build/ or --out", "--out"),
    "ifc": ("a building model (IFC4) in build/ or --out", "--out"),
    "quantities": (f"one table as CSV on stdout: {', '.join(quantities.TABLES)}", "--table"),
    "unmeasured": ("what nobody has measured yet, by place", None),
    "state-diff": ("ids a future state adds, changes, removes and touches, and the figures it changes", None),
}
LOOKS = ("show", "refs", "list")  # these also read a spec that fails its checks, but no state of one
MODELS = {"gltf": (gltf, (".glb", b"glTF", "a glTF")), "ifc": (ifc, (".ifc", ifc.MAGIC, "an IFC"))}  # written to a file


def houses(base):
    return [p for p in sorted(base.iterdir()) if (p / "house.yml").is_file()] if base.is_dir() else []


def _kinds(root):
    return spec.load_kinds(root / "schemas" / "kinds.toml")


def _sealed_fields(pol):
    return set(pol.get("spec", {}).get("sealed_fields", []))


def screen(root, listed, paths):
    """The private words in the content and names of these files (tools/house/words.py)."""
    try:
        return words.screen_files(root, paths, listed)
    except words.WordsError as e:
        return [str(e)]


def _paths(root, git_root):
    """The files to check: what is tracked, and in a checkout also what `git add` would take under houses/, to say what is wrong with it
    before it is staged."""
    new = subprocess.run(["git", "-C", str(root), "ls-files", "-z", "--others", "--exclude-standard", "--", "houses"],
                         check=True, capture_output=True, text=True).stdout.split("\0")[:-1] if root == git_root else []
    return policy.tracked(git_root) + new


def check(root, only=None, git_root=None):
    """`root` holds the content to check; `git_root` (default: root) names the repository whose index lists the paths,
    so the hook can check the staged content exported to a temporary folder."""
    git_root = git_root or root
    listed = foundation.scan_words(git_root)
    pats = words.patterns(listed)
    return [words.mask(line, pats) for line in _problems(root, only, git_root, listed)]


def _problems(root, only, git_root, listed):
    pol, paths = policy.load(root / "policy.toml"), _paths(root, git_root)
    sealed = _sealed_fields(pol)
    problems = policy.violations(paths, pol["files"], root) + foundation.check_all(root)
    try:
        kinds = _kinds(root)
    except (OSError, ValueError) as e:  # tomllib.TOMLDecodeError is a ValueError
        return [*problems, f"schemas/kinds.toml: {e}"]
    unusable = spec.validate_kinds(kinds)
    unusable += [f"{w} is a sealed word, name it otherwise or make the kind sealed" for w in spec.sealed_word_fields(kinds, sealed)]
    if unusable:
        return problems + [f"schemas/kinds.toml: {p}" for p in unusable]
    bases = (root / "houses", root / "fixtures")
    for base in bases:
        problems += [f"{base.name}/{p.name}: needs a house.yml (exact name)" for p in sorted(base.glob("*"))
                     if p.is_dir() and not (p / "house.yml").is_file()]
    chosen = [h for base in bases for h in houses(base) if h.name == (only or h.name)]
    if only and not chosen:
        problems.append("check --house: no such house")
    chosen_policy, _ = decisions.load(pol)
    for h in chosen:
        choice = decisions.RECOMMENDED if h.parent.name == "fixtures" and h.name in decisions.FICTIONAL else chosen_policy
        found = spec.validate_house(h, kinds, sealed)
        # states apply to a valid as-built spec only, and studies to valid states
        problems += (found or states.validate_states(h, kinds, sealed, choice["media_hashes"])
                     or study_file.validate_studies(h, kinds, sealed))
        if h.parent.name == "fixtures" and (h / "inventory").is_dir() and not found:  # the one plain inventory there may be
            try:
                problems += inventory.problems(h, kinds, inventory.load(h))
            except inventory.InventoryError as e:
                problems.append(str(e))
    return problems + decisions.problems(root, git_root, pol, paths) + screen(root, listed, paths)


def warnings(root, paths):
    """Advisory warnings for the plain text under the units and fixtures folders (never a failure): a value of the shape of a secret or of a
    sealed fact, and an id that names a security device, such as `dev-alarm`."""
    pol = policy.load(Path(root) / "policy.toml")
    prefixes = (pol.get("repo", {}).get("units_dir", "houses") + "/", "fixtures/")
    found = []
    for p in sorted(p for p in paths if p.startswith(prefixes)):
        if not p.lower().endswith(scan.TEXT_SUFFIXES):
            continue
        try:
            text = (Path(root) / p).read_text(errors="replace")
        except OSError:
            continue
        text = SHA256_LINE.sub("", text)  # a media fingerprint is a hex run by design
        found += [f"{p}: looks like {kind}" for kind in scan.scan_text(text)]
        for number, line in enumerate(text.split("\n"), 1):
            found += [f"{p}:{number}: looks like {kind}" for kind, shape in SEALED_SHAPES if shape.search(line)]
        for node in decisions.mappings(spec.read(Path(root) / p, [])) if spec.is_yaml(p) else []:
            if isinstance(node.get("id"), str) and (said := SECURITY.search(node["id"])):
                found.append(f"{spec.at(p, node, 'id')}: this id says {said[0]!r}: everyone can read it")
    return [f"WARN {w}" for w in found]


def _text(house, kinds, args, root, sealed):
    """What a command makes of a house, or of a future state of it, as text; a model goes to a file, and the text is its name."""
    state = None if args.state == states.AS_BUILT else args.state
    view = states.derived_house(house, kinds, sealed, state)
    if args.cmd == "wind":
        if min(speeds := [float(units.to_si(speed, "speed")) for speed in args.speed]) <= 0:
            raise wind.WindError("a speed is above 0")
        return wind.render(query.plain_index(view, kinds), speeds, args.terrain, query.plain_index(house, kinds))
    if args.cmd in ("plan", "dxf"):
        name = str(query.meta(view).get("name", house.name))
        return (plan if args.cmd == "plan" else dxf).render(view, name, kinds, args.level, state)
    if args.cmd in MODELS:
        made, form = MODELS[args.cmd]
        # `_` is in no slug, so a house and state cannot share a default name with another pair
        path = Path(args.out) if args.out else root / "build" / f"{house.name}{'_' + state if state else ''}{form[0]}"
        output.write(root, path, made.render(view, kinds, state), *form)
        return f"{path}\n"
    if args.cmd == "quantities":
        return quantities.render(view, kinds, args.table)
    if args.cmd == "unmeasured":
        lines = unmeasured.render(view, kinds)
        if not lines:
            print("nothing is missing from what is written; what nobody wrote down, this cannot see", file=sys.stderr)
        return lines
    if args.cmd == "state-diff":
        return "".join(f"{line}\n" for line in states.diff(view, kinds))
    return (frame if args.cmd == "frame" else export).render(view, kinds, state)


def _refused(e):
    print(f"error: {e}", file=sys.stderr)
    return 1


def run_query(args, root=None):
    """A command about one house: prints its answer and returns the exit code."""
    if root is None:
        root = ROOT
    try:
        house, kinds, code = query.find_house(root, args.house), _kinds(root), 0
        if args.cmd not in ("new", "inv") and (args.cmd not in LOOKS or args.state):
            sealed = _sealed_fields(policy.load(root / "policy.toml"))
            problems = spec.validate_house(house, kinds, sealed)  # output from a spec that fails its checks would hide the problem: refuse
            if args.cmd == "study":
                problems = problems or states.validate_states(house, kinds, sealed)
            if problems:
                print("\n".join(problems), file=sys.stderr)
                return 1
            if args.cmd == "study":
                gc.disable()  # looking for what is no longer needed took a quarter of the time and found next to nothing
                text, refused = study_text.render(house, kinds, sealed, args.study, args.members, args.verify, args.json)
                sys.stdout.write(text)
                return _refused(refused) if refused else 0
            if args.cmd not in LOOKS:
                sys.stdout.write(_text(house, kinds, args, root, sealed))
                return 0
            house = states.derived_house(house, kinds, sealed, args.state)
            if args.state != states.AS_BUILT:
                print(f"the planned state {args.state}, not what is there today: for work now, leave out --state", file=sys.stderr)
        if args.cmd == "show":
            lines = [query.show(house, kinds, args.id)]
        elif args.cmd == "refs":
            lines = [f"{other}\t{where}" for other, where in query.refs(house, kinds, args.id)]
        elif args.cmd == "list":
            lines = query.listing(house, kinds, args.kind)
        elif args.cmd == "new":
            lines = [f"added {args.id} to {query.new(house, kinds, args.kind, args.id)}: fill in every TODO, then run make check"]
        else:
            lines, code = inventory.run(house, kinds, args)
    except (OSError, ValueError) as e:
        return _refused(e)
    print("\n".join(lines))
    return code


def run_check(args):
    root = Path(args.content_root).resolve() if args.content_root else ROOT
    listed = foundation.scan_words(ROOT)
    pats = words.patterns(listed)
    try:
        problems = _problems(root, args.house, ROOT, listed)
        diagnostics = warnings(root, _paths(root, ROOT)) + problems
    except (OSError, ValueError) as e:
        return _refused(words.mask(str(e), pats))
    for line in diagnostics:
        print(words.mask(line, pats), file=sys.stderr)
    print(f"check: {len(problems)} problem(s)")
    return 1 if problems else 0


def run_words(args):
    if args.action == "init":
        path, created = words.init(ROOT)
        print(f"{'created' if created else 'kept'} {path}: add one private word per line, then run make words-check")
        return 0
    listed = foundation.scan_words(ROOT)
    if not listed:
        print("words-check: the list is empty, so nothing is screened (make words-init, then add words)", file=sys.stderr)
        return 1
    problems = sorted(set(screen(ROOT, listed, policy.tracked(ROOT)) + words.screen_history(ROOT, listed)))
    for p in problems:
        print(p, file=sys.stderr)
    print(f"words-check: {len(listed)} word(s), {len(problems)} problem(s)")
    return 1 if problems else 0


def run_houses(args):
    print("\n".join(h.name for h in houses(ROOT / "houses")))
    return 0


def run_new_house(args):
    path = newhouse.create(ROOT, args.id, args.name)
    print(f"created {path.relative_to(ROOT)}: the owners add the sealed bundles (docs/keys-runbook.md); "
          f"name it HOUSE={args.id} (spec) or UNIT={args.id} (keys) from now on")
    if decisions.load(policy.load(ROOT / "policy.toml"))[0]["layout"] != "B":
        print("add nothing to its files yet: make check refuses that while the layout is not B (docs/owner-decisions.md 1); "
              "to try things out: docs/spec-format.md \"A first house\"")
    return 0


def run_sheet(args):
    house = query.find_house(ROOT, args.house)
    if args.cmd == "sheet":
        out = Path(args.out or ROOT / "build" / f"sheet-{house.name}.csv")
        if out.exists():
            raise ValueError(f"{out} is there already, maybe filled in: move it or give --out")
        out.parent.mkdir(parents=True, exist_ok=True)
        counts = {kind: getattr(args, kind) for kind in sheet.PREFIX.values()}
        blank = sheet.blank(house, counts, args.unit, args.level, _kinds(ROOT), _sealed_fields(policy.load(ROOT / "policy.toml")))
        out.write_text(blank, encoding="utf-8-sig")
        print(f"wrote {out}: AirDrop it to the phone and open it in Numbers (docs/measuring-sheet.md)")
        return 0
    pol = policy.load(ROOT / "policy.toml")
    layout = decisions.load(pol)[0]["layout"]
    if why := decisions.layout_problem(house.parent.name, pol.get("repo", {}).get("units_dir", "houses"), layout):
        raise ValueError(why)
    private = [shape for _, shape in SEALED_SHAPES]
    done = sheet.convert(house, Path(args.file).read_text(encoding="utf-8-sig"), _kinds(ROOT), _sealed_fields(pol), args.date,
                         args.level, private)
    print("\n".join(done))
    return 0


def run_codeowners(args):
    sys.stdout.write(decisions.codeowners(args.first, args.second))
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(prog="tools.house", epilog=f"{', '.join(OUTPUTS)} refuse a spec that fails its checks")
    ap.set_defaults(run=run_query)
    sub = ap.add_subparsers(dest="cmd", required=True)

    def command(name, help_, *positional, run=run_query):
        c = sub.add_parser(name, help=help_)
        c.set_defaults(run=run)
        for what in positional:
            c.add_argument(what)
        if run is run_query:
            c.add_argument("--house")
        return c

    c = command("check", "policy and spec validation", run=run_check)
    c.add_argument("--house")
    c.add_argument("--content-root", help="check this exported copy of the index (the pre-commit hook)")
    command("houses", "list the houses", run=run_houses)
    command("new-house", "the empty skeleton of a house (no data, no keys)", "id", run=run_new_house).add_argument("--name")
    command("show", "one element and what refers to it", "id").add_argument("--state")
    command("refs", "what refers to an element", "id").add_argument("--state")
    c = command("list", "elements, all or of one kind")
    c.add_argument("kind", nargs="?")
    c.add_argument("--state")
    command("new", "append a stub element that fails check until filled in", "kind", "id")
    for name, (what, option) in OUTPUTS.items():
        c = command(name, what)
        c.add_argument("--state", required=name == "state-diff")
        if option:
            c.add_argument(option, **({"required": True, "choices": quantities.TABLES} if option == "--table" else {}))
    c = command("study", "compare states of a house under the same loads, in words on stdout (never proof that a support is safe); "
                         "the exit status is 1 when a state gets no figures")
    c.add_argument("--study", required=True, help="the name of a file in studies/, without .yml")
    more = c.add_mutually_exclusive_group()
    more.add_argument("--json", action="store_true", help="the whole answer as JSON: every part and case, the numbers used, the method")
    more.add_argument("--members", action="store_true", help="how each part moves and bends under the best numbers, for a 3D viewer")
    c.add_argument("--verify", action="store_true", help="solve a part of the runs with OpenSees too, and refuse if the two differ")
    c = command("wind", "what a study makes of a wind on a house on posts: on the whole and on each part, to check it by")
    c.add_argument("--state")
    c.add_argument("--speed", required=True, nargs="+", metavar="SPEED",
                   help="a 3 s gust 10 m above open flat ground, such as '50 m/s' or '130 mph': one, or from the lowest to the "
                        "highest; not the 1-minute mean of a forecast")
    c.add_argument("--terrain", required=True, choices=wind.TERRAIN, help="what the wind comes over to the house")
    storms.add_parser(sub, storms.run)
    c = command("sheet", "a measuring sheet (CSV) for a phone, of the posts, beams and braces", run=run_sheet)
    c.add_argument("--out")
    c.add_argument("--unit", choices=("mm", "in"), default="mm")
    for kind in sheet.PREFIX.values():
        c.add_argument(f"--{kind}", type=int, default=0, help=f"rows for this many new {kind}")
    d = command("sheet-in", "write what a filled measuring sheet holds into the spec", "file", run=run_sheet)
    d.add_argument("--date", help="the day of the readings, today when left out")
    for p in (c, d):
        p.add_argument("--house")
        p.add_argument("--level")
    inventory.add_parser(sub)
    command("words", "the untracked private-word list: create it, or screen files and history", run=run_words).add_argument(
        "action", choices=("init", "check"))
    command("codeowners", "print the CODEOWNERS file for decision 2, option A", "first", "second", run=run_codeowners)
    args = ap.parse_args(argv)
    try:
        return args.run(args)
    except (OSError, ValueError) as e:
        return _refused(e)


if __name__ == "__main__":
    sys.exit(main())
