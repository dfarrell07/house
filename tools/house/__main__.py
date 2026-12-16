"""`python3 -m tools.house check|houses`: the gate every hook, CI and `make check` runs."""

import argparse
import sys
from pathlib import Path

from tools.foundation import __main__ as foundation
from tools.foundation import policy, scan

from . import spec

ROOT = Path(__file__).resolve().parents[2]


def houses(root):
    base = Path(root) / "houses"
    return sorted(p for p in base.iterdir() if (p / "house.yml").is_file()) if base.is_dir() else []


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
        problems += spec.validate_house(h, kinds, sealed)
    return problems + foundation.check_all(root)


def warnings(root, paths):
    """Advisory value-shape warnings for the committed plain text under the units and fixtures folders (never a failure)."""
    pol = policy.load(Path(root) / "policy.toml")
    prefixes = (pol.get("repo", {}).get("units_dir", "houses") + "/", "fixtures/")
    found = scan.scan_files(root, [p for p in paths if p.startswith(prefixes)])
    return [f"WARN {w}" for w in found]


def main(argv=None):
    ap = argparse.ArgumentParser(prog="tools.house")
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check", help="policy and spec validation")
    c.add_argument("--house")
    c.add_argument("--content-root", help="check this exported copy of the index (the pre-commit hook)")
    sub.add_parser("houses", help="list the houses")
    args = ap.parse_args(argv)
    if args.cmd == "houses":
        print("\n".join(h.name for h in houses(ROOT)))
        return 0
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
