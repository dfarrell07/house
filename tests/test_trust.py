"""The signature guard over access-deciding files (tools/house/trust.py). Software keys stand in for hardware keys here."""

import contextlib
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
        git(self.root, "reset", "-q", "--hard", trust.sign(self.root, "main", "HEAD", key))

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
                     "extra.recipients", "docs/a.recipients", "new-file.py", "tools/house/CLAUDE.md", "docs/agents.md",
                     "houses/x/.claude/settings.json", "tests/a/.Claude/hooks/x.py"):
            with self.subTest(path=path):
                self.branch("b", {path: self.line("other")})
                ok, message = self.verdict()
                self.assertFalse(ok, path)
                self.assertIn(trust.shown(path), message)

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
        commit = trust.sign(self.root, "main", "b", self.owner)
        self.assertEqual((self.root / READERS).read_text(), "age1a\n")
        self.assertFalse((self.root / trust.SIGNATURE).exists())
        ok, message = self.verdict(commit)
        self.assertTrue(ok, message)

    def test_a_look_alike_approver_line_is_refused(self):
        self.commit({"trust/approvers": self.line("owner").replace(" ", "\u00a0", 1)})
        self.branch("b", {READERS: "age1b\n"})
        with self.assertRaises(trust.TrustError):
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
        printed = io.StringIO()
        with contextlib.redirect_stdout(printed), self.assertRaisesRegex(trust.TrustError, "could not sign"):
            trust.sign(self.root, "main", "HEAD", self.keys / "none")
        self.assertNotIn("\n::notice", printed.getvalue())

    def test_an_unlisted_key_and_a_self_added_key_are_refused(self):
        self.branch("b", {READERS: "age1b\n"})
        self.approve(self.other)
        self.assertFalse(self.verdict()[0])
        self.branch("c", {"trust/approvers": self.line("other"), READERS: "age1b\n"})
        self.approve(self.other)
        self.assertFalse(self.verdict()[0])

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

    def test_deleting_the_signature_alone_is_a_protected_change(self):
        self.branch("add", {READERS: "age1b\n"})
        self.approve(self.owner)
        self.merge("add")
        self.branch("drop", {trust.SIGNATURE: None})
        self.assertFalse(self.verdict()[0])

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
