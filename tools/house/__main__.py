"""`python3 -m tools.house check|houses`: the gate every hook, CI and `make check` runs."""

import argparse
import re
import sys
from pathlib import Path

from tools.foundation import __main__ as foundation
from tools.foundation import policy, scan

from . import decisions, dxf, export, gltf, ifc, inventory, newhouse, plan, quantities, query, spec, states, words

SHA256_LINE = re.compile(r"^[ \t]*(?:- )?sha256:[ \t]*(\x22?|\x27?)[0-9a-f]{64}\1[ \t]*\r?$", re.MULTILINE | re.ASCII)
ROOT = Path(__file__).resolve().parents[2]


def houses(root):
    base = Path(root) / "houses"
    return sorted(p for p in base.iterdir() if (p / "house.yml").is_file()) if base.is_dir() else []


def screen(root, git_root):
    """The private words in the content and names of tracked files (tools/house/words.py)."""
    try:
        return words.screen_files(root, policy.tracked(git_root), foundation.scan_words(git_root))
    except words.WordsError as e:
        return [str(e)]


def run_words(action, root=ROOT):
    try:
        if action == "init":
            path, created = words.init(root)
            print(f"{'created' if created else 'kept'} {path}: add one private word per line, then run make words-check")
            return 0
        listed = foundation.scan_words(root)
        if not listed:
            print("words-check: the list is empty, so nothing is screened (make words-init, then add words)", file=sys.stderr)
            return 1
        problems = sorted(set(screen(root, root) + words.screen_history(root, listed)))
    except (words.WordsError, OSError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    for p in problems:
        print(p, file=sys.stderr)
    print(f"words-check: {len(listed)} word(s), {len(problems)} problem(s)")
    return 1 if problems else 0


def check(root, only=None, git_root=None):
    """`root` holds the content to check; `git_root` (default: root) names the repository whose index lists the paths,
    so the hook can check the staged content exported to a temporary folder."""
    pol = policy.load(root / "policy.toml")
    problems = policy.violations(policy.tracked(git_root or root), pol["files"], root)
    sealed = set(pol.get("spec", {}).get("sealed_fields", []))
    try:
        kinds = spec.load_kinds(root / "schemas" / "kinds.toml")
    except (OSError, ValueError) as e:  # tomllib.TOMLDecodeError is a ValueError
        return problems + [f"schemas/kinds.toml: {e}"] + foundation.check_all(root)
    kind_problems = [f"schemas/kinds.toml: {p}" for p in spec.validate_kinds(kinds)]
    kind_problems += [f"schemas/kinds.toml: {w} is a sealed word, name it otherwise or make the kind sealed"
                      for w in spec.sealed_word_fields(kinds, sealed)]
    if kind_problems:
        return problems + kind_problems + foundation.check_all(root)
    base = root / "houses"
    problems += [f"houses/{p.name}: needs a house.yml (exact name)" for p in sorted(base.iterdir())
                 if p.is_dir() and not (p / "house.yml").is_file()] if base.is_dir() else []
    targets = houses(root) + sorted(p for p in (root / "fixtures").glob("*") if (p / "house.yml").is_file())
    for h in targets:
        if only and h.name != only:
            continue
        found = spec.validate_house(h, kinds, sealed)
        problems += found or states.validate_states(h, kinds, sealed)  # states apply to a valid as-built spec only
        if h.parent.name == "fixtures" and (h / "inventory").is_dir() and not found:  # the one plain inventory there may be
            try:
                problems += inventory.problems(h, kinds, inventory.load(h))
            except inventory.InventoryError as e:
                problems.append(str(e))
    problems += decisions.problems(root, git_root or root, pol, policy.tracked(git_root or root))
    return problems + screen(root, git_root or root) + foundation.check_all(root)


def warnings(root, paths):
    """Advisory value-shape warnings for the committed plain text under the units and fixtures folders (never a failure)."""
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
    return [f"WARN {w}" for w in found]


def run_query(args, root=ROOT):
    try:
        house = query.find_house(root, args.house)
        kinds = spec.load_kinds(root / "schemas" / "kinds.toml")
        if args.cmd == "show":
            print(query.show(house, kinds, args.id))
        elif args.cmd == "refs":
            print("\n".join(f"{o}\t{w}" for o, w in query.refs(house, kinds, args.id)))
        elif args.cmd == "list":
            print("\n".join(query.listing(house, kinds, args.kind)))
        elif args.cmd in ("export", "plan", "dxf", "gltf", "ifc", "quantities", "state-diff"):
            sealed = set(policy.load(root / "policy.toml").get("spec", {}).get("sealed_fields", []))
            problems = spec.validate_house(house, kinds, sealed)
            if problems:  # output from a spec that fails its checks would hide the problem: refuse
                print("\n".join(problems), file=sys.stderr)
                return 1
            state = getattr(args, "state", None)
            state = None if state == states.AS_BUILT else state
            with states.derived_house(house, kinds, sealed, state) as view:
                if args.cmd == "export":
                    sys.stdout.write(export.render(view, kinds, state))
                elif args.cmd in ("plan", "dxf"):
                    name = str(spec.load_yaml(view / "house.yml").get("name", house.name))
                    draw = plan if args.cmd == "plan" else dxf
                    sys.stdout.write(draw.render(view, name, kinds, args.level, state))
                elif args.cmd == "quantities":
                    sys.stdout.write(quantities.render(view, kinds, args.table))
                elif args.cmd in ("gltf", "ifc"):
                    model = (gltf if args.cmd == "gltf" else ifc).render(view, kinds, state)
                    form = (".glb", b"glTF", "a glTF") if args.cmd == "gltf" else (".ifc", ifc.MAGIC, "an IFC")
                    # `_` is in no slug, so a house and state cannot share a default name with another pair
                    path = Path(args.out) if args.out else root / "build" / f"{house.name}{'_' + state if state else ''}{form[0]}"
                    gltf.write(root, path, model, *form)
                    print(path)
                else:
                    sys.stdout.write("".join(f"{line}\n" for line in states.diff(house, kinds, state)))
        else:
            path = query.new(house, kinds, args.kind, args.id)
            print(f"added {args.id} to {path}: fill in every TODO, then run make check")
    except states.StateError as e:
        print("\n".join(e.problems), file=sys.stderr)
        return 1
    except (query.QueryError, OSError, ValueError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    return 0


def run_inventory(args, root=ROOT):
    try:
        house = query.find_house(root, args.house)
        lines, code = inventory.run(house, spec.load_kinds(root / "schemas" / "kinds.toml"), args)
    except (inventory.InventoryError, query.QueryError, states.StateError, OSError, ValueError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    print("\n".join(lines))
    return code


def main(argv=None):
    ap = argparse.ArgumentParser(prog="tools.house")
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check", help="policy and spec validation")
    c.add_argument("--house")
    c.add_argument("--content-root", help="check this exported copy of the index (the pre-commit hook)")
    sub.add_parser("houses", help="list the houses")
    n = sub.add_parser("new-house", help="the empty skeleton of a house (no data, no keys)")
    n.add_argument("id")
    n.add_argument("--name")
    for name, help_ in (("show", "one element and what refers to it"), ("refs", "what refers to an element"),
                        ("list", "elements, all or of one kind"), ("new", "append a stub element that fails check until filled in")):
        q = sub.add_parser(name, help=help_)
        q.add_argument("--house")
        if name == "new":
            q.add_argument("kind")
            q.add_argument("id")
        elif name == "list":
            q.add_argument("kind", nargs="?")
        else:
            q.add_argument("id")
    for name, help_ in (("export", "the plain spec as deterministic JSON on stdout"), ("plan", "one level as an SVG floor plan on stdout"),
                        ("dxf", "one level as a CAD drawing (DXF, mm) on stdout"), ("gltf", "a 3D model (.glb) in build/ or --out"),
                        ("ifc", "a building model (IFC4) in build/ or --out"),
                        ("quantities", "rooms, walls, openings, materials or roofs as CSV on stdout"),
                        ("state-diff", "ids a future state adds, changes, removes and touches")):
        o = sub.add_parser(name, help=help_ + " (refuses a spec that fails its checks)")
        o.add_argument("--house")
        o.add_argument("--state", required=name == "state-diff")
        if name in ("plan", "dxf"):
            o.add_argument("--level")
        elif name in ("gltf", "ifc"):
            o.add_argument("--out")
        elif name == "quantities":
            o.add_argument("--table", required=True, choices=quantities.TABLES)
    w = sub.add_parser("words", help="the untracked private-word list: create it, or screen files and history")
    w.add_argument("action", choices=("init", "check"))
    inventory.add_parser(sub)
    c = sub.add_parser("codeowners", help="print the CODEOWNERS file for decision 2, option A")
    c.add_argument("first")
    c.add_argument("second")
    args = ap.parse_args(argv)
    if args.cmd == "codeowners":
        try:
            sys.stdout.write(decisions.codeowners(args.first, args.second))
        except ValueError as e:
            print(f"error: {e}", file=sys.stderr)
            return 1
        return 0
    if args.cmd == "words":
        return run_words(args.action)
    if args.cmd == "houses":
        print("\n".join(h.name for h in houses(ROOT)))
        return 0
    if args.cmd == "new-house":
        try:
            path = newhouse.create(ROOT, args.id, args.name)
        except (newhouse.NewHouseError, OSError) as e:
            print(f"error: {e}", file=sys.stderr)
            return 1
        print(f"created {path.relative_to(ROOT)}: the owners add the sealed bundles (docs/keys-runbook.md); "
              f"name it HOUSE={args.id} (spec) or UNIT={args.id} (keys) from now on")
        return 0
    if args.cmd == "inv":
        return run_inventory(args)
    if args.cmd in ("show", "refs", "list", "new", "export", "plan", "dxf", "gltf", "ifc", "quantities", "state-diff"):
        return run_query(args)
    problems = check(Path(args.content_root).resolve(), args.house, ROOT) if args.content_root else check(ROOT, args.house)
    scan_root = Path(args.content_root).resolve() if args.content_root else ROOT
    for w in warnings(scan_root, policy.tracked(ROOT)):
        print(w, file=sys.stderr)
    for p in problems:
        print(p, file=sys.stderr)
    print(f"check: {len(problems)} problem(s)")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
