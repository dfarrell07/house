"""The open owner decisions (docs/owner-decisions.md) as switches: policy.toml [decisions], one line each.

`open` means undecided. For layout, media_hashes and consent the check then applies the most careful option; trust_review and
email check nothing until an owner sets them. The fictional house under fixtures/ always runs with the
recommended answers, so what a decision turns on is tested before anyone takes it."""

import re
import subprocess
from pathlib import Path

from ..foundation import seal
from . import spec

SWITCHES = {
    "layout": ("open", "B", "C"),          # 1: what of a real house may be plain (A needs a looser policy: not a switch)
    "media_hashes": ("open", "a", "b", "c"),  # 1b: which file fingerprints must be sealed
    "trust_review": ("open", "A", "B"),     # 2: A requires a CODEOWNERS file with both owners
    "consent": ("open", "A", "B"),          # 3: only A lets a second account be named
    "email": ("open", "noreply", "any"),    # 4: noreply refuses commits under another address
    "furnishing_detail": ("open", "size", "full"),  # 6: only full lets plain furniture say what it is (open counts as size)
}
# furnishing_detail is "full" here so the fictional house exercises what the switch unlocks; a real house starts at size.
RECOMMENDED = {"layout": "B", "media_hashes": "a", "trust_review": "A", "consent": "B", "email": "noreply", "furnishing_detail": "full"}
DETAIL_KEYS = ("name", "notes", "finish", "product", "device")  # besides any x- key: what says what a piece is
FORMS = "desk|table|chair|seating|bed|shelving|cabinet|wardrobe|lamp|appliance|rug|other"  # mirrors kinds.toml (a test checks it)
PLAIN_FUR_ID = re.compile(rf"fur-({FORMS})(-[0-9]{{1,3}})?", re.ASCII)
PLAIN_REFERRER_ID = re.compile(r"(ms|med)-[0-9]{1,6}", re.ASCII)
PLAIN_UNDER_A = ("manual", "invoice")  # media forms whose fingerprint may be plain under media_hashes = "a"
# Decision 2's list: what CODEOWNERS must cover.
REVIEWED = (
    "*.recipients", "*.sealed-to", "/policy.toml", "/schemas/kinds.toml", "/tools/", "/trust/", "/.claude/", "/.github/",
    "/.githooks/", "/Makefile", "/requirements*", "/.gitattributes", "/.gitignore", "/foundation.mk", "/foundation.manifest",
    "/.foundation-managed", "/.copier-answers.yml", "/AGENTS.md", "/CLAUDE.md", "/SECURITY.md", "/docs/foundation.md",
    "/docs/security.md", "/docs/guard.md", "/docs/keys-runbook.md", "/docs/decisions.md", "/docs/owner-decisions.md",
    "/docs/trust.md", "/docs/owners-guide.md", "/docs/restore-drill.md",
)
CODEOWNERS = ".github/CODEOWNERS"
FICTIONAL = ("example",)  # the only house under fixtures/ that may run with the recommended answers
# every line that may be in a real house's plain files before the layout is B: no comments, no other keys
IDENTITY_LINES = re.compile(r"schema_version: 1|id: [a-z0-9][a-z0-9-]{0,30}|uuid: [0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}|"
                            r"name: [A-Za-z]+( [A-Za-z]+){0,2}")
EMPTY_LINES = re.compile(r"schema_version: 1|retired: \[\]")
SEALED_TO = re.compile(rb"[0-9a-f]{64} [0-9a-f]{64}\n")
RECIPIENT_LINE = re.compile(r"# [a-z]+ (primary|spare|recovery|agent)|age1[a-z0-9]{20,}")
AGE_HEADER = re.compile(rb"age-encryption\.org/v1\n(?:-> [\x21-\x7e ]{1,2048}\n(?:[A-Za-z0-9+/]{64}\n)*[A-Za-z0-9+/]{0,63}\n){1,20}"
                        rb"--- [A-Za-z0-9+/]{43}\n")


def load(pol):
    """(switches, problems) from the policy's [decisions] table."""
    chosen, problems = dict.fromkeys(SWITCHES, "open"), []
    table = pol.get("decisions", {})
    if not isinstance(table, dict):
        return chosen, ["policy.toml [decisions] must be a table"]
    for name, value in table.items():
        if name not in SWITCHES:
            problems.append(f"policy.toml [decisions]: unknown decision {name!r}")
        elif value not in SWITCHES[name]:
            problems.append(f"policy.toml [decisions] {name}: one of {', '.join(SWITCHES[name])}")
        else:
            chosen[name] = value
    return chosen, problems


def _only(path, allowed):
    """True when every non-blank line of the file is one of `allowed`: a comment carries a fact as well as a value does."""
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return False
    return all(allowed.fullmatch(line.rstrip()) for line in text.splitlines() if line.strip())


def _sealed_file_ok(path):
    try:
        data = path.read_bytes()
    except OSError:
        return False
    if path.name.endswith(".sealed-to"):
        return bool(SEALED_TO.fullmatch(data))
    if path.name.endswith(".recipients"):
        lines = data.decode("utf-8", errors="replace").splitlines()
        return all(RECIPIENT_LINE.fullmatch(line.strip()) for line in lines if line.strip())
    header = AGE_HEADER.match(data)
    if not header:
        return False
    body = data[header.end():]
    printable = sum(32 <= b < 127 or b in (9, 10, 13) for b in body)
    return len(body) >= 32 and printable < 0.7 * len(body)  # ciphertext is near 0.37


def sealed_problems(root, units, paths):
    """A sealed/ folder is skipped by the other checks, so only the files the sealing tool writes may sit there."""
    out = []
    # only the bundles the vendored engine has: it checks their keys, so a file of any other name would go unchecked
    sealed_file = re.compile(rf"({'|'.join(seal.BUNDLES)})\.(age|recipients|sealed-to)")
    for path in sorted(paths):
        parts = path.split("/")
        lower = [p.lower() for p in parts]
        if lower[0] not in (units.lower(), "fixtures") or "sealed" not in lower[1:-1]:
            continue
        if len(parts) == 4 and parts[2] == "sealed" and sealed_file.fullmatch(parts[3]) and _sealed_file_ok(Path(root) / path):
            continue
        out.append(f"{path}: not a file the sealing tool writes (plaintext?); only {', '.join(seal.BUNDLES)} bundles belong in sealed/")
    return out


def layout_problems(root, units, paths, layout):
    """Until the layout is decided as B, a real house holds only its identity: a plain commit can never be taken back."""
    if layout == "B":
        return []
    out = []
    for path in sorted(paths):
        parts = path.split("/")
        if parts[0].lower() != units.lower():
            continue
        rel = "/".join(parts[2:])
        if parts[0] == units and len(parts) > 2:
            if rel.startswith("sealed/"):  # sealed_problems reads these
                continue
            if rel == "house.yml" and _only(Path(root) / path, IDENTITY_LINES):
                continue
            is_spec = rel.startswith("spec/") and rel.endswith((".yml", ".yaml"))
            if (is_spec or rel == "retired.yml") and _only(Path(root) / path, EMPTY_LINES):
                continue
        why = "is undecided" if layout == "open" else "is C (everything sealed)"
        out.append(f"{path}: nothing from a real house goes into plain files while layout {why} "
                   "(policy.toml [decisions]; docs/owner-decisions.md 1)")
    return out


def _fingerprints(node):
    """Every mapping at any depth that holds a `sha256`, so elements added by a change set are covered too."""
    if isinstance(node, dict):
        if "sha256" in node:
            yield node
        for value in node.values():
            yield from _fingerprints(value)
    elif isinstance(node, list):
        for value in node:
            yield from _fingerprints(value)


def media_problems(root, unit, paths, choice):
    if choice == "c":
        return []
    allowed = PLAIN_UNDER_A if choice == "a" else ()  # open counts as b
    out = []
    for path in sorted(p for p in paths if p.startswith(f"{unit}/") and p.lower().endswith((".yml", ".yaml"))):
        if path[len(unit) + 1:].startswith(("sealed/", "unlocked/")):
            continue
        try:
            doc = spec.load_yaml(Path(root) / path)
        except Exception:  # noqa: BLE001,S112 - the validator reports an unreadable file
            continue
        for item in _fingerprints(doc):
            if item.get("form") not in allowed:
                out.append(f"{path}:{getattr(item, 'line', '?')}: this file fingerprint belongs in sealed data "
                           f"(policy.toml [decisions] media_hashes = {choice}; docs/owner-decisions.md 1b)")
    return out


def _mappings(node):
    if isinstance(node, dict):
        yield node
        for value in node.values():
            yield from _mappings(value)
    elif isinstance(node, list):
        for value in node:
            yield from _mappings(value)


def _says_more(keys):
    return any(isinstance(k, str) and (k in DETAIL_KEYS or k.startswith("x-")) for k in keys)


def _about_furniture(node):
    """A measurement or media record that points at a piece: its own words and id would describe the piece."""
    of = node.get("of")
    return any(isinstance(t, str) and t.startswith(("fur-", "pd-")) for t in (of if isinstance(of, list) else [of]))


def _detail(node, referrers):
    """Why one mapping of a plain file says more about furniture than form, size and place; None when it does not."""
    eid = node.get("id")
    eid = eid if isinstance(eid, str) else ""
    if "op" in node:  # a change-set `set` or `remove`
        changed = [k for part in (node.get("to"), node.get("expect")) if isinstance(part, dict) for k in part]
        if (eid.startswith("fur-") or eid in referrers) and _says_more(changed):
            return "a change names detail of a furnishing"
        return "a product names a maker and model" if eid.startswith("pd-") else None
    if eid.startswith("pd-"):
        return "a product names a maker and model"
    if eid and (_about_furniture(node) or eid in referrers):  # a change's `to` or `expect` has no id of its own
        if _says_more(node) or not PLAIN_REFERRER_ID.fullmatch(eid):
            return "a record about a furnishing takes no name, notes or x- key, and a numbered id (ms-1, med-1)"
        return None
    if not eid.startswith("fur-"):
        return None
    if _says_more(node):
        return "a furnishing has a name, notes, finish, product, device or x- key"
    form = node.get("form")
    plain = PLAIN_FUR_ID.fullmatch(eid)  # also for an entry of retired.yml, which has no form
    if not plain or (isinstance(form, str) and plain.group(1) != form):
        return "a furnishing id is fur-<form> or fur-<form>-<number>"
    return None


def detail_problems(root, unit, paths, choice):
    """What the switch reads: furniture records and whatever points at them. It does not read comments, the prose of a
    change set or other records' free text: the private-word screen and the owners are the guard there."""
    if choice == "full":
        return []
    docs = []
    for path in sorted(p for p in paths if p.startswith(f"{unit}/") and p.lower().endswith((".yml", ".yaml"))):
        if path[len(unit) + 1:].startswith(("sealed/", "unlocked/")):
            continue
        try:
            docs.append((path, spec.load_yaml(Path(root) / path)))
        except Exception:  # noqa: BLE001,S112 - the validator reports an unreadable file
            continue
    referrers = {n["id"] for _, doc in docs for n in _mappings(doc) if isinstance(n.get("id"), str)
                 and any(isinstance(p, dict) and _about_furniture(p) for p in (n, n.get("to"), n.get("expect")))
                 and not n["id"].startswith(("fur-", "pd-"))}
    out = []
    for path, doc in docs:
        for node in _mappings(doc):
            why = _detail(node, referrers)
            if why:
                out.append(f"{path}:{getattr(node, 'line', '?')}: {why}; plain files hold only form, size and place "
                           f"(policy.toml [decisions] furnishing_detail = {choice}; docs/owner-decisions.md 6)")
    return out


PLAIN_INVENTORY = "fixtures/example/inventory/inventory.yml"


def inventory_problems(root, units, paths):
    """Inventory is sealed data. The one plain copy is the fictional house's file: a file named as an inventory under a unit
    or a fixture, and a container or item in any other YAML file, are refused."""
    out = []
    bundle = re.compile(rf"{re.escape(units.lower())}/[^/]+/sealed/inventory\.(age|recipients|sealed-to)")
    for path in sorted(paths):
        low = path.lower()
        if path == PLAIN_INVENTORY:
            continue
        named = "inventory" in low.split("/")[1:-1] or low.rsplit("/", 1)[-1].startswith("inventory.")
        if named and low.startswith((units.lower() + "/", "fixtures/")) and not bundle.fullmatch(low):
            out.append(f"{path}: inventory is sealed data: only {PLAIN_INVENTORY} (fiction) may be plain")
            continue
        if not low.endswith((".yml", ".yaml")):
            continue
        try:
            doc = spec.load_yaml(Path(root) / path)
        except Exception:  # noqa: BLE001,S112 - the validator reports an unreadable file
            continue
        for node in _mappings(doc):
            eid = node.get("id")
            if isinstance(eid, str) and eid.startswith(("box-", "it-")):
                out.append(f"{path}:{getattr(node, 'line', '?')}: a container or item belongs in sealed data only")
    return out


def _owner_lines(text):
    return [line.split() for line in text.splitlines() if line.strip() and not line.lstrip().startswith("#")]


def codeowners_problems(root, chosen):
    path = Path(root) / CODEOWNERS
    try:
        lines = _owner_lines(path.read_text(encoding="utf-8")) if path.is_file() else []
    except UnicodeDecodeError:
        return [f"{CODEOWNERS}: not readable as UTF-8"]
    named = {owner for _, *owners in lines for owner in owners}
    out = []
    if chosen["consent"] != "A" and len(named) > 1:
        out.append(f"{CODEOWNERS}: names a second account, but consent is not recorded (policy.toml [decisions] consent)")
    if chosen["trust_review"] == "A":
        covered = {pattern for pattern, *owners in lines if len(set(owners)) >= 2}
        missing = [p for p in REVIEWED if p not in covered]
        if missing:
            out.append(f"{CODEOWNERS}: trust_review = A needs both owners on: {' '.join(missing)} (make codeowners)")
    return out


def codeowners(first, second):
    for handle in (first, second):
        if not handle.startswith("@") or len(handle) < 2 or any(c.isspace() for c in handle):
            raise ValueError("an owner is a GitHub handle such as @name")
    if first.lower() == second.lower():
        raise ValueError("name two different owners")
    return "# Both owners review what decides access (docs/owner-decisions.md 2).\n" + "".join(
        f"{p} {first} {second}\n" for p in REVIEWED)


def email_problems(git_root, choice):
    """CI has no user.email, so this speaks only on a computer that commits."""
    if choice != "noreply":
        return []
    done = subprocess.run(["git", "-C", str(git_root), "config", "user.email"], capture_output=True, text=True, check=False)
    email = done.stdout.strip().lower()
    if email and not email.endswith("@users.noreply.github.com"):
        return ["git user.email is not a GitHub noreply address (policy.toml [decisions] email; docs/owner-decisions.md 4)"]
    return []


def problems(root, git_root, pol, paths):
    """Everything the switches add to `make check`. `root` holds the content, `git_root` names the repository."""
    chosen, out = load(pol)
    units = pol.get("repo", {}).get("units_dir", "houses")
    out += layout_problems(root, units, paths, chosen["layout"]) + sealed_problems(root, units, paths)
    out += inventory_problems(root, units, paths)
    for base, choice in ((units, chosen), ("fixtures", RECOMMENDED)):
        folder = Path(root) / base
        for house in sorted(p for p in folder.glob("*") if p.is_dir()) if folder.is_dir() else []:
            if base == "fixtures" and house.name not in FICTIONAL:
                out.append(f"fixtures/{house.name}: only the fictional {', '.join(FICTIONAL)} belongs under fixtures/")
                choice = chosen
            out += media_problems(root, f"{base}/{house.name}", paths, choice["media_hashes"])
            out += detail_problems(root, f"{base}/{house.name}", paths, choice["furnishing_detail"])
    return out + codeowners_problems(root, chosen) + email_problems(git_root, chosen["email"])
