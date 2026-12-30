"""The signature guard over access-deciding files (tools/house/trust.py). Software keys stand in for hardware keys here."""

import base64
import contextlib
import hashlib
import io
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from support import git

from tools.foundation import guard
from tools.house import decisions, trust

READERS = "houses/x/sealed/human.recipients"
HARD = b"sk-ssh-ed25519@openssh.com"


def packed(*parts):
    return b"".join(len(p).to_bytes(4, "big") + p for p in parts)


class HardwareKey:
    """A simulated FIDO key: ed25519 in plain Python (RFC 8032, slow, only for tests), signing with whatever flags it is told."""
    P, ORDER = 2**255 - 19, 2**252 + 27742317777372353535851937790883648493
    D = -121665 * pow(121666, -1, P) % P
    BASE = (15112221349535400772501151409588531511454012693041857206046113283949847762202,
            46316835694926478169428394003475163141307993866256225615783033603165251855960)

    def __init__(self):
        seed = hashlib.sha512(b"made up").digest()
        self.secret, self.prefix = int.from_bytes(seed[:32], "little") & (1 << 254) - 8 | 1 << 254, seed[32:]
        self.public = self.times(self.secret)
        self.blob = packed(HARD, self.public, b"ssh:")
        self.line = f"owner {HARD.decode()} {base64.b64encode(self.blob).decode()}\n"

    def times(self, k):
        def add(a, b):
            t = self.D * a[0] * b[0] * a[1] * b[1]
            return ((a[0] * b[1] + b[0] * a[1]) * pow(1 + t, -1, self.P) % self.P, (a[1] * b[1] + a[0] * b[0]) * pow(1 - t, -1, self.P) % self.P)
        out, point = (0, 1), self.BASE
        for bit in reversed(bin(k)[2:]):
            out, point = add(out, point) if bit == "1" else out, add(point, point)
        return (out[1] | (out[0] & 1) << 255).to_bytes(32, "little")

    def sign(self, data, flags, tail=b""):
        """The file `ssh-keygen -Y sign` writes for `data`."""
        def number(*parts):
            return int.from_bytes(hashlib.sha512(b"".join(parts)).digest(), "little") % self.ORDER
        head = packed(trust.NAMESPACE.encode(), b"", b"sha512")
        state, digest = bytes([flags, 0, 0, 0, 7]), hashlib.sha256(b"SSHSIG" + head + packed(hashlib.sha512(data).digest())).digest()
        message = hashlib.sha256(b"ssh:").digest() + state + digest
        r = number(self.prefix, message)
        point = self.times(r)
        raw = point + ((r + number(point, self.public, message) * self.secret) % self.ORDER).to_bytes(32, "little")
        whole = b"SSHSIG\0\0\0\1" + packed(self.blob) + head + packed(packed(HARD, raw) + state + tail)
        return b"-----BEGIN SSH SIGNATURE-----\n" + base64.encodebytes(whole) + b"-----END SSH SIGNATURE-----\n"


class Repo(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root, self.keys = Path(tmp.name, "repo"), Path(tmp.name, "keys")
        self.root.mkdir()
        self.keys.mkdir()
        git(self.root, "init", "-q", "-b", "main")
        self.owner, self.other = self.key("owner"), self.key("other")
        self.commit({READERS: "age1a\n", "README.md": "hi\n", "trust/approvers": self.line("owner")})

    def key(self, name):
        path = self.keys / name
        subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", name, "-f", str(path)], check=True)
        return path

    def line(self, name):
        kind, key = (self.keys / f"{name}.pub").read_text().split()[:2]
        return f"{name} {kind} {key}\n"

    def commit(self, files):
        for name, text in files.items():
            path = self.root / name
            if text is None:
                path.unlink()
                continue
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)
        git(self.root, "add", "-A")
        git(self.root, "commit", "-q", "-m", "c")

    def branch(self, name, files):
        git(self.root, "switch", "-q", "-C", name, "main")
        self.commit(files)

    def approve(self, key):
        git(self.root, "config", "user.name", "t")
        git(self.root, "config", "user.email", "t@example.invalid")
        git(self.root, "reset", "-q", "--hard", trust.sign(self.root, "main", "HEAD", key, allow_software=True))

    def signed_by_hand(self, key):
        """Commit a signature that `sign` itself would refuse to make."""
        data = trust.manifest(*trust.changes(self.root, "main", "HEAD")[1:])
        done = subprocess.run(["ssh-keygen", "-Y", "sign", "-f", str(key), "-n", trust.NAMESPACE], input=data, check=True, capture_output=True)
        self.commit({trust.SIGNATURE: done.stdout.decode()})

    def merge(self, name):
        git(self.root, "switch", "-q", "main")
        git(self.root, "merge", "-q", "--ff-only", name)

    def verdict(self, head="HEAD", base="main"):
        return trust.check(self.root, base, head, allow_software=True)


class Guard(Repo):
    def test_an_ordinary_change_needs_nothing(self):
        free = ("README.md", "houses/x/sealed/human.sealed-to", "tools/house/plan.py", "schemas/kinds.toml",
                "docs/decisions.md")
        self.branch("b", dict.fromkeys(free, "x\n"))
        self.assertTrue(self.verdict()[0])

    def test_every_protected_file_needs_a_signature(self):
        for path in (READERS, "policy.toml", ".github/workflows/x.yml", "tools/house/trust.py", "tools/foundation/seal.py",
                     ".claude/settings.json", "foundation.mk", "trust/approvers", "Makefile", "makefile", "GNUmakefile", ".gitattributes",
                     ".copier-answers.yml", "AGENTS.md", "tools/__init__.py", "tools/house/x.RECIPIENTS", "tools/house/.gitattributes", "docs/.gitattributes",
                     "requirements-dev.txt", "ruff.toml", "sitecustomize.py", "docs/Trust.md",
                     "tools/house/Trust.py", "tools/house/tru\u017ft.py", "docs/foundation.md",
                     "extra.recipients", "docs/a.recipients", "new-file.py", "tools/house/CLAUDE.md", "tests/CLAUDE.local.md", "docs/AGENTS.override.md", "tests/GEMINI.md", "docs/.codex/x.toml", "docs/agents.md",
                     "houses/x/.claude/settings.json", "tests/a/.Claude/hooks/x.py"):
            self.assertTrue(trust.protected(path), path)
        self.branch("b", {"foundation.mk": "x\n", "docs/Trust.md": "x\n", "docs/x.md": "x\n"})
        self.assertEqual(self.verdict(), (False, "protected files change (docs/Trust.md, foundation.mk): an owner must sign (make approve-trust)"))

    def test_the_reviewed_list_is_protected(self):
        # option A of decision 2 would ask for a second owner's review of more than what needs a signature
        unsigned = {"*.sealed-to", "/schemas/kinds.toml", "/docs/decisions.md"}
        for pattern in set(decisions.REVIEWED) - unsigned:
            name = pattern.lstrip("/").replace("*", "x")
            self.assertTrue(trust.protected(name + "x" if name.endswith(("/", "requirements")) else name), pattern)

    def test_what_the_guard_keeps_from_agents_is_protected(self):
        for own in guard.SELF_PROTECTED:
            self.assertTrue(trust.protected("/".join(own)), own)
            self.assertTrue(trust.protected("/".join((*own, "x"))), own)

    def test_a_change_with_two_merge_bases_is_not_judged(self):
        self.branch("b", {"docs/b.md": "x\n"})
        git(self.root, "branch", "b1")
        git(self.root, "switch", "-q", "main")
        self.commit({"docs/m.md": "x\n"})
        git(self.root, "branch", "m1")
        for branch, other in (("main", "b1"), ("b", "m1")):  # each takes the other's side
            git(self.root, "switch", "-q", branch)
            git(self.root, "merge", "-q", "--no-ff", "--no-edit", other)
        with self.assertRaisesRegex(trust.TrustError, "more than one merge base"):
            self.verdict(head="b")

    def test_signing_from_a_checkout_of_the_change_is_refused(self):
        self.commit({trust.SELF: Path(trust.__file__).read_text()})
        self.branch("b", {"Makefile": "x:\n"})
        with contextlib.redirect_stderr(io.StringIO()) as err:
            self.assertEqual(trust.main(["sign", "--base", "main", "--head", "b", "--key", str(self.owner)], self.root), 1)
        self.assertIn("switch to it first", err.getvalue())

    def test_it_runs_only_alone(self):
        for flags, refused in (([], True), (["-I"], False)):
            done = subprocess.run([sys.executable, *flags, trust.__file__, "--help"], capture_output=True, text=True, check=False)
            self.assertEqual("python3 -I" in done.stderr, refused)

    def test_links_and_submodules_are_protected_anywhere(self):
        self.assertTrue(trust.protected("docs/x", "120000"))
        self.assertTrue(trust.protected("houses/x/sealed", "160000"))
        git(self.root, "switch", "-q", "-C", "b", "main")
        (self.root / "docs").mkdir()
        (self.root / "docs" / "link").symlink_to("../trust")
        self.commit({})
        self.assertFalse(self.verdict()[0])

    def test_signing_leaves_the_checkout_alone(self):
        self.branch("b", {READERS: "age1b\n"})
        git(self.root, "config", "user.name", "t")
        git(self.root, "config", "user.email", "t@example.invalid")
        git(self.root, "switch", "-q", "main")
        commit = trust.sign(self.root, "main", "b", self.owner, allow_software=True)
        self.assertEqual((self.root / READERS).read_text(), "age1a\n")
        self.assertFalse((self.root / trust.SIGNATURE).exists())
        ok, message = self.verdict(commit)
        self.assertTrue(ok, message)

    def test_signing_names_what_is_missing_before_the_touch(self):
        def refusal(head, key="none"):
            said = io.StringIO()
            with contextlib.redirect_stderr(said), contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(trust.main(["sign", "--base", "main", "--head", head, "--key", key], self.root), 1)
            return said.getvalue()
        self.commit({"trust/approvers": HardwareKey().line})
        self.branch("b", {READERS: "age1b\n"})
        git(self.root, "switch", "-q", "main")
        self.assertIn("HEAD=origin/<branch> KEY=", refusal(""))
        self.assertIn("HEAD=origin/<branch> KEY=", refusal("b", ""))
        for name in ("user.name", "user.email"):
            git(self.root, "config", "user.name", "t")
            git(self.root, "config", "user.email", "t@example.invalid")
            git(self.root, "config", name, "")
            self.assertIn("git config --global user.name", refusal("b"))
        (self.root / "new\nfile.toml").write_text("x\n")
        self.assertIn(r"protected files: new\nfile.toml; sign", refusal("b"))

    def test_a_look_alike_approver_line_is_refused(self):
        self.commit({"trust/approvers": self.line("owner").replace(" ", "\u00a0", 1)})
        self.branch("b", {READERS: "age1b\n"})
        with self.assertRaises(trust.TrustError):
            self.verdict()

    def test_an_approver_line_that_would_block_every_change_is_refused_first(self):
        self.commit({"trust/approvers": "# none yet\n"})
        self.branch("b", {"trust/approvers": self.line("owner").replace("owner", "Owner.One")})
        with self.assertRaisesRegex(trust.TrustError, "this change's trust/approvers.*name of a-z, 0-9, _ and -"):
            self.verdict()
        kind, key = HardwareKey().line.split()[1:]
        for line in (f"owner {kind} {key[:40]}\n", f"owner {kind} {self.line('owner').split()[2]}\n", f"owner {kind} {key[:-4]}AAAA\n"):
            self.branch("cut", {"trust/approvers": line})
            with self.assertRaisesRegex(trust.TrustError, "this change's trust/approvers"):
                self.verdict()
        self.merge("b")
        self.branch("repair", {"trust/approvers": self.line("owner")})
        with self.assertRaisesRegex(trust.TrustError, "the base branch's trust/approvers"):
            self.verdict()

    def test_an_approved_change_passes_and_a_later_edit_voids_it(self):
        self.branch("b", {READERS: "age1a\nage1b\n"})
        self.approve(self.owner)
        ok, message = self.verdict()
        self.assertTrue(ok, message)
        self.commit({READERS: "age1a\nage1c\n"})
        self.assertFalse(self.verdict()[0])

    def test_a_file_name_cannot_fake_a_line(self):
        self.branch("b", {"x\n::notice::approved by owner\x1b[2K\udcff": "x\n"})
        ok, message = self.verdict()
        self.assertFalse(ok)
        self.assertIn(r"(x\n::notice::approved by owner\x1b[2K\ufffd)", message)
        git(self.root, "config", "user.name", "t")
        git(self.root, "config", "user.email", "t@example.invalid")
        printed = io.StringIO()
        with contextlib.redirect_stdout(printed), self.assertRaisesRegex(trust.TrustError, "could not sign"):
            trust.sign(self.root, "main", "HEAD", self.keys / "none", allow_software=True)
        self.assertNotIn("\n::notice", printed.getvalue())

    def test_a_hardware_key_must_be_touched(self):
        key = HardwareKey()
        self.commit({"trust/approvers": key.line})
        self.branch("b", {READERS: "age1b\n"})
        data = trust.manifest(*trust.changes(self.root, "main", "b")[1:])
        for flags, touched in ((1, True), (5, True), (0, False), (4, False)):
            with self.subTest(flags=flags):
                self.commit({trust.SIGNATURE: key.sign(data, flags).decode()})
                if touched:
                    self.assertEqual(trust.check(self.root, "main", "HEAD"), (True, f"approved by owner: {READERS}"))
                else:
                    with self.assertRaisesRegex(trust.TrustError, "touch"):
                        trust.check(self.root, "main", "HEAD")

    def test_a_signature_that_cannot_be_read_shows_no_touch(self):
        good = HardwareKey().sign(b"x", 1)
        self.assertTrue(trust.touched(good))
        whole = base64.b64decode(b"".join(good.split(b"\n")[1:-2]))
        begin, end = good.split(b"\n")[0] + b"\n", b"\n-----END SSH SIGNATURE-----\n"
        for bad in [b"", good + good, b" " + good, HardwareKey().sign(b"x", 1, tail=b"\1"), begin + b"!!!!" + end, begin + b"AAA" + end,
                    *(begin + base64.b64encode(blob) + end for blob in (whole + b"\1", b"X" + whole, whole.replace(b"sk-", b"xx-"),
                                                                       *(whole[:n] for n in range(len(whole)))))]:
            self.assertFalse(trust.touched(bad), bad)

    def test_an_unlisted_key_and_a_self_added_key_are_refused(self):
        for files in ({READERS: "age1b\n"}, {"trust/approvers": self.line("other"), READERS: "age1b\n"}):
            self.branch("b", files)
            self.signed_by_hand(self.other)
            self.assertIn("not a current signature", self.verdict()[1])

    def test_signing_says_when_the_check_would_refuse(self):
        self.branch("b", {"trust/approvers": self.line("other"), READERS: "age1b\n"})
        with self.assertRaisesRegex(trust.TrustError, "not listed in trust/approvers of main"):
            self.approve(self.other)
        git(self.root, "switch", "-q", "main")
        self.commit({"trust/approvers": "# none yet\n"})
        self.branch("b", {READERS: "age1b\n"})
        with self.assertRaisesRegex(trust.TrustError, "no approver"):  # before the touch: no key is asked for
            self.approve(self.keys / "none")

    def test_an_old_approval_cannot_be_replayed(self):
        self.branch("add", {READERS: "age1a\nage1b\n"})
        self.approve(self.owner)
        old = (self.root / trust.SIGNATURE).read_text()
        self.merge("add")
        self.branch("remove", {READERS: "age1a\n"})
        self.approve(self.owner)
        self.merge("remove")
        self.branch("again", {READERS: "age1a\nage1b\n", trust.SIGNATURE: old})
        self.assertFalse(self.verdict()[0])

    def test_a_signature_alone_says_how_to_go_on(self):
        self.branch("first", {READERS: "age1b\n"})
        self.approve(self.owner)
        self.commit({READERS: "age1a\n"})
        for act in (self.verdict, lambda: self.approve(self.owner)):
            with self.assertRaisesRegex(trust.TrustError, "git rm trust/approval.sig"):
                act()
        git(self.root, "rm", "-q", trust.SIGNATURE)
        self.commit({})
        self.assertTrue(self.verdict()[0])
        self.branch("add", {READERS: "age1b\n"})
        self.approve(self.owner)
        self.merge("add")
        self.branch("drop", {trust.SIGNATURE: None})
        for act in (self.verdict, lambda: self.approve(self.owner)):
            with self.assertRaisesRegex(trust.TrustError, "git checkout origin/main -- trust/approval.sig"):
                act()

    def test_the_second_of_two_signed_changes_skips_its_signature_and_signs_again(self):
        self.branch("one", {READERS: "age1b\n"})
        self.approve(self.owner)
        self.branch("two", {"policy.toml": "x = 1\n"})
        self.approve(self.owner)
        self.merge("one")
        git(self.root, "switch", "-q", "two")
        with self.assertRaises(subprocess.CalledProcessError):
            git(self.root, "rebase", "main")
        git(self.root, "rebase", "--skip")
        self.assertFalse(self.verdict()[0])
        self.approve(self.owner)
        self.assertTrue(self.verdict()[0])

    def test_a_branch_behind_a_protected_change_must_rebase(self):
        self.branch("late", {READERS: "age1late\n"})
        git(self.root, "switch", "-q", "main")
        self.commit({"policy.toml": "x = 1\n"})
        with self.assertRaisesRegex(trust.TrustError, "rebase"):
            self.verdict("late")

    def test_no_approver_on_the_base_refuses(self):
        self.commit({"trust/approvers": "# none yet\n"})
        self.branch("b", {READERS: "age1b\n"})
        ok, message = self.verdict()
        self.assertFalse(ok)
        self.assertIn("no approver", message)

    def test_a_software_key_does_not_count_outside_tests(self):
        self.branch("b", {READERS: "age1b\n"})
        with self.assertRaisesRegex(trust.TrustError, "hardware"):
            trust.check(self.root, "main", "HEAD")


if __name__ == "__main__":
    unittest.main()
