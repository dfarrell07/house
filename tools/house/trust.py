"""A change that can affect who reads the sealed data needs an owner's signature, not only green checks.

The signature is `ssh-keygen -Y sign` with a key listed in `trust/approvers` of the BASE branch (so a change cannot approve
itself), over the protected files before and after. CI runs the default branch's copy of this file (.github/workflows/trust.yml)
and only reads the change as git objects. The owner signs from a checkout of the default branch, never of the change. It stops
mistakes and an agent acting alone; docs/trust.md lists what it does not stop.

  python3 -I tools/house/trust.py check  [--base origin/main] [--head HEAD]
  python3 -I tools/house/trust.py sign   --head origin/<branch> --key ~/.ssh/id_ed25519_sk   (owner: needs a touch)

Standard library only, and run alone: it imports nothing from this repository."""

import sys

if __name__ == "__main__" and not sys.flags.isolated:
    sys.exit("trust: run it with python3 -I, or a file beside it could stand in for a module it imports")

import argparse
import base64
import hashlib
import os
import re
import subprocess
import tempfile
from pathlib import Path

APPROVERS = "trust/approvers"
SIGNATURE = "trust/approval.sig"
NAMESPACE = "house-trust"
SELF = "tools/house/trust.py"
HARDWARE = ("sk-ssh-ed25519@openssh.com", "sk-ecdsa-sha2-nistp256@openssh.com")
# Everything is protected except these, so a new file is protected until it is listed here: the sealing code, the guard, hooks, CI,
# pins, the policy, and the Makefile, which picks the Python that foundation.mk runs. Recipients, .gitattributes (it can change this
# file at checkout), what agents take orders and settings from (CLAUDE.md, AGENTS.md, .claude), symlinks, submodules and names
# beyond ASCII (look-alikes) are never free.
FREE_DIRS = ("docs/", "fixtures/", "houses/", "schemas/", "tests/", "tools/house/")
FREE_FILES = ("readme.md",)
AGENTS = {"claude.md", "claude.local.md", ".claude", ".mcp.json", "agents.md", "agents.override.md", ".codex", "gemini.md", ".gemini"}
# this check, and the documents an owner follows when changing keys or signing: rewriting one is as good as changing what it
# describes
NEVER_FREE = (SELF, "docs/trust.md", "docs/security.md", "docs/keys-runbook.md", "docs/guard.md", "docs/foundation.md",
              "docs/owners-guide.md", "docs/owner-decisions.md", "docs/restore-drill.md")


class TrustError(Exception):
    pass


def git(root, *args):
    done = subprocess.run(["git", "-C", str(root), *args], capture_output=True, timeout=60, check=False)
    if done.returncode:
        raise TrustError(f"git {args[0]} failed: {done.stderr.decode(errors='replace').strip()[:200]}")
    return done.stdout


def visible(data, keep="\n\t"):
    """Plain printable ASCII, so nothing in a diff can move the cursor, recolor or hide a line."""
    text = data.decode("utf-8", errors="replace")
    return "".join(c if c in keep or " " <= c <= "~" else c.encode("unicode_escape").decode() for c in text)


def shown(path):
    """A file name on one line: a line break in it would start a line of the log, which CI may read as a command."""
    return visible(path.encode(errors="surrogateescape"), keep="")


def protected(path, mode="100644"):
    name = path.lower()
    if mode in ("120000", "160000") or not path.isascii() or name in NEVER_FREE:
        return True
    if name.endswith((".recipients", ".gitattributes")):
        return True
    if AGENTS.intersection(name.split("/")):
        return True
    return not (name.startswith(FREE_DIRS) or name in FREE_FILES)


def listing(root, rev):
    """{path: "mode blob"} of the protected files of a commit, the signature included."""
    out = {}
    for entry in git(root, "ls-tree", "-r", "-z", "--full-tree", rev).split(b"\0"):
        if entry:
            meta, path = entry.split(b"\t", 1)
            path = path.decode("utf-8", errors="surrogateescape")
            mode, _, blob = meta.decode().split()
            if protected(path, mode):
                out[path] = f"{mode} {blob}"
    return out


def manifest(before, after):
    """What is signed. The old signature is part of "before", so an approval can never be replayed once another followed it."""
    def lines(files):
        return "".join(f"{files[p]} {p!r}\n" for p in sorted(files))
    digest = hashlib.sha256(lines(before).encode()).hexdigest()
    head = {p: v for p, v in after.items() if p != SIGNATURE}
    return f"house trust approval v1\nbefore {digest}\nafter\n{lines(head)}".encode()


def changes(root, base, head):
    """(changed protected paths, base listing, head listing). A change that does not contain the base's protected files is
    refused: it has to be brought up to date before it can be judged."""
    forks = git(root, "merge-base", "--all", base, head).decode().split()
    if len(forks) != 1:
        raise TrustError("the branch and the base have more than one merge base: rebase, then approve again")
    forked, after = listing(root, forks[0]), listing(root, head)
    changed = sorted(p for p in set(forked) | set(after) if forked.get(p) != after.get(p))
    before = listing(root, base)
    if changed and forked != before:
        raise TrustError("the base branch changed protected files since this branch started: rebase, then approve again")
    if changed == [SIGNATURE]:  # left over when the change that it approved was dropped
        undo = f"restore main's: git checkout origin/main -- {SIGNATURE}" if SIGNATURE in before else f"remove it: git rm {SIGNATURE}"
        raise TrustError(f"only {SIGNATURE} changes, so there is nothing to approve; {undo}, then commit")
    return changed, before, after


def fields(data, count):
    """The first `count` length-prefixed fields of an SSH blob, and what follows them. ValueError when it is cut off."""
    out = []
    for _ in range(count):
        end = 4 + int.from_bytes(data[:4], "big")
        if len(data) < max(end, 4):
            raise ValueError("cut off")
        out.append(data[4:end])
        data = data[end:]
    return out, data


def usable(kind, text):
    """Whether the base64 text is a whole public key of this kind."""
    try:
        parts, rest = fields(base64.b64decode(text, validate=True), {HARDWARE[0]: 3, HARDWARE[1]: 4}.get(kind, 2))
    except ValueError:
        return False
    sizes = {HARDWARE[0]: [32], HARDWARE[1]: [8, 65]}.get(kind, [32])
    return not rest and parts[0] == kind.encode() and [len(p) for p in parts[1:1 + len(sizes)]] == sizes


def approvers(root, base, head, allow_software=False):
    """The allowed_signers lines of the base branch. Only hardware key types count, and the line is read as strictly as
    ssh-keygen reads it: no options, no patterns, no look-alike spaces. The head's lines are read first: once merged, one that
    cannot be read would block every later change, its own repair too."""
    kinds = HARDWARE + (("ssh-ed25519",) if allow_software else ())
    for whose, rev in (("this change's", head), ("the base branch's", base)):
        out = []
        text = git(root, "show", f"{rev}:{APPROVERS}") if APPROVERS in listing(root, rev) else b""
        for raw in text.split(b"\n"):
            if not raw.strip() or raw.startswith(b"#"):
                continue
            line = raw.decode("ascii", errors="replace")
            parts = line.split(" ")
            if not (line.isprintable() and line.isascii() and len(parts) >= 3 and re.fullmatch(r"[a-z0-9_-]+", parts[0])
                    and parts[1] in kinds and usable(parts[1], parts[2])):
                raise TrustError(f"{whose} {APPROVERS}: each line is `name sk-... key` (a name of a-z, 0-9, _ and -, a hardware key), "
                                 "single spaces, plain ASCII")
            out.append(" ".join(parts[:3]))
    return out


def touched(signature):
    """Whether a hardware key's signature says that the key was touched. ssh-keygen accepts one that says it was not, and has no
    option to refuse it. The answer is signed too, so it counts once ssh-keygen has verified the signature."""
    armor = re.fullmatch(rb"-----BEGIN SSH SIGNATURE-----\n([A-Za-z0-9+/=\n]+)\n-----END SSH SIGNATURE-----\n?", signature)
    try:
        blob = base64.b64decode(armor[1].replace(b"\n", b""), validate=True) if armor else b""
        (*_, inner), rest = fields(blob[10:], 5)  # after "SSHSIG" and a version: key, namespace, reserved, hash, signature
        (kind, _), state = fields(inner, 2)  # then a byte of flags, whose lowest bit is the touch, and a counter of 4
    except ValueError:
        return False
    return (blob[:10] == b"SSHSIG\0\0\0\1" and not rest and kind.decode("ascii", errors="replace") in HARDWARE
            and len(state) == 5 and bool(state[0] & 1))


def verify(signed, signature, allowed):
    with tempfile.TemporaryDirectory() as tmp:
        sig, signers = Path(tmp, "sig"), Path(tmp, "signers")
        sig.write_bytes(signature)
        signers.write_text("".join(f"{line}\n" for line in allowed))
        for name in {line.split()[0] for line in allowed}:
            done = subprocess.run(["ssh-keygen", "-Y", "verify", "-f", str(signers), "-I", name, "-n", NAMESPACE, "-s", str(sig)],
                                  input=signed, capture_output=True, timeout=60, check=False)
            if done.returncode == 0:
                if any(line.split()[1] in HARDWARE for line in allowed) and not touched(signature):
                    raise TrustError(f"{SIGNATURE} does not show a touch of the key: sign again, with a key that asks for one")
                return name
    return None


def check(root, base, head, allow_software=False):
    """(ok, message)."""
    changed, before, after = changes(root, base, head)
    if not changed:
        return True, "no protected file changes"
    named = ", ".join(shown(p) for p in changed if p != SIGNATURE)
    allowed = approvers(root, base, head, allow_software)
    if not allowed:
        return False, f"protected files change ({named}) and the base branch lists no approver: an owner merges this by hand"
    if SIGNATURE not in after:
        return False, f"protected files change ({named}): an owner must sign (make approve-trust)"
    name = verify(manifest(before, after), git(root, "show", f"{head}:{SIGNATURE}"), allowed)
    if name is None:
        return False, f"protected files change ({named}): {SIGNATURE} is not a current signature of a listed approver"
    return True, f"approved by {name}: {named}"


def sign(root, base, head, key, allow_software=False):
    """Sign `head` without checking it out, and add the signature as one commit on top of it. Returns that commit."""
    head = git(root, "rev-parse", "--verify", f"{head}^{{commit}}").decode().strip()
    changed, before, after = changes(root, base, head)
    wanted = [p for p in changed if p != SIGNATURE]
    if not wanted:
        raise TrustError("no protected file changes to approve")
    allowed = approvers(root, base, head, allow_software)
    if not allowed:
        raise TrustError(f"{APPROVERS} of {base} lists no approver, so no signature counts yet: an owner merges this by hand")
    name, email = (git(root, "config", "--default", "", "--get", f"user.{k}").decode().strip() for k in ("name", "email"))
    if not (name and email):
        raise TrustError("git does not know who you are: set git config --global user.name and user.email first")
    print(f"You are approving these changes of {head[:12]} against {base}:")
    for path in wanted:
        print(f"  {shown(path)}: {before.get(path, 'new')} -> {after.get(path, 'removed')}")
    print(visible(git(root, "-c", "core.attributesFile=/dev/null", "diff", "--no-ext-diff", "--no-textconv", "--no-renames",
                      "--no-color", "--text", base, head, "--", *[f":(literal){p}" for p in wanted])))
    print("Read them, then touch the key.", flush=True)
    with tempfile.TemporaryDirectory() as tmp:
        data = Path(tmp, "manifest")
        data.write_bytes(manifest(before, after))
        done = subprocess.run(["ssh-keygen", "-Y", "sign", "-f", str(Path(key).expanduser()), "-n", NAMESPACE, str(data)],
                              check=False)
        if done.returncode:
            raise TrustError("ssh-keygen could not sign")
        if verify(data.read_bytes(), Path(tmp, "manifest.sig").read_bytes(), allowed) is None:
            raise TrustError(f"this key is not listed in {APPROVERS} of {base}, so the check would refuse: sign with one that is")
        # a private index: the working tree stays as it is, and no hook or file of the signed branch is run
        env = {**os.environ, "GIT_INDEX_FILE": str(Path(tmp, "index"))}

        def plumb(*args, text=None):
            done = subprocess.run(["git", "-C", str(root), *args], capture_output=True, env=env, input=text, timeout=60,
                                  check=False)
            if done.returncode:
                raise TrustError(f"git {args[0]} failed: {done.stderr.decode(errors='replace').strip()[:200]}")
            return done.stdout.decode().strip()

        plumb("read-tree", head)
        blob = plumb("hash-object", "-w", "--no-filters", str(Path(tmp, "manifest.sig")))
        plumb("update-index", "--add", "--cacheinfo", f"100644,{blob},{SIGNATURE}")
        message = f"Ci: owner approval of access changes\n\nSigned-off-by: {name} <{email}>\n"
        return plumb("-c", "commit.gpgsign=false", "commit-tree", plumb("write-tree"), "-p", head, "-F", "-",
                     text=message.encode())


def main(argv=None, root=None):
    ap = argparse.ArgumentParser(prog="trust.py")
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check")
    c.add_argument("--base", default="origin/main")
    c.add_argument("--head", default="HEAD")
    s = sub.add_parser("sign")
    s.add_argument("--base", default="origin/main")
    s.add_argument("--head", required=True)
    s.add_argument("--key", required=True)
    args = ap.parse_args(argv)
    root = root or Path(__file__).resolve().parents[2]
    try:
        if args.cmd == "sign":
            if not (args.head and args.key):
                raise TrustError("name the branch and your key: make approve-trust HEAD=origin/<branch> KEY=~/.ssh/<key>")
            here = Path(__file__).read_bytes()
            if SELF in listing(root, args.base) and git(root, "show", f"{args.base}:{SELF}") != here:
                raise TrustError(f"this is not {args.base}'s signing tool: switch to an up-to-date {args.base} first")
            dirty = git(root, "status", "--porcelain", "-z", "--no-renames", "--untracked-files=all").split(b"\0")
            paths = [entry[3:].decode("utf-8", errors="surrogateescape") for entry in dirty if entry]
            if named := ", ".join(shown(p) for p in paths if protected(p)):
                raise TrustError(f"this checkout has uncommitted changes to protected files: {named}; sign from a clean one")
            if listing(root, "HEAD") != listing(root, args.base):
                raise TrustError(f"the protected files of this checkout are not those of {args.base}: switch to it first")
            if not re.fullmatch(r"[A-Za-z0-9._/-]+", args.head):
                raise TrustError("that branch name has unusual characters; sign its commit id instead")
            commit = sign(root, args.base, args.head, args.key)
            branch = args.head.removeprefix("origin/") if args.head.startswith("origin/") else "<branch>"
            print(f"signed. Send it: git push origin {commit}:refs/heads/{branch}")
            return 0
        ok, message = check(root, args.base, args.head)
    except (TrustError, OSError, subprocess.SubprocessError) as e:
        ok, message = False, str(e)
    print(f"trust: {message}", file=sys.stdout if ok else sys.stderr)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
