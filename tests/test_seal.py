"""Sealed bundles against the real `age` CLI with plain (software) keys; YubiKey steps are interactive and not run here."""

import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools.foundation import seal  # noqa: E402

OWNERS = ["alpha", "beta"]


def keygen(path):
    out = subprocess.run(["age-keygen", "-o", str(path)], capture_output=True, text=True, check=True)
    return re.search(r"(age1[a-z0-9]+)", out.stderr + out.stdout).group(1)


@unittest.skipUnless(shutil.which("age") and shutil.which("age-keygen"), "age not installed")
class Bundles(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)
        self.house = self.tmp / "houses" / "x"
        (self.house / "sealed").mkdir(parents=True)
        self.env = mock.patch.dict(os.environ, {"HOUSE_CONFIG": str(self.tmp / "cfg")})
        self.env.start()
        self.addCleanup(self.env.stop)
        self.keys = {}
        for who, kind in (("alpha", "primary"), ("beta", "primary"), ("offline", "recovery")):
            self.keys[who] = (self.tmp / f"{who}.txt", keygen(self.tmp / f"{who}.txt"))
            seal.add_recipient(self.house, ["human"], who, kind, self.keys[who][1])
        # the agents-running guard is accident prevention; these tests are not run under it
        p = mock.patch.object(seal, "agents_running", return_value=[])
        p.start()
        self.addCleanup(p.stop)

    def human(self):
        return self.house / "unlocked" / "human"

    def make(self, text="secret one"):
        self.human().mkdir(parents=True)
        (self.human() / "codes.yml").write_text(text)
        seal.approve(self.house, "human", OWNERS)

    def test_round_trip_with_each_owner_and_recovery(self):
        self.make()
        self.assertTrue(seal.seal(self.house, "human", OWNERS))
        self.assertEqual(seal.check_bundle(self.house, "human", OWNERS), [])
        for who in ("alpha", "beta", "offline"):
            shutil.rmtree(self.house / "unlocked")
            seal.unlock(self.house, "human", self.keys[who][0], OWNERS)
            self.assertEqual((self.human() / "codes.yml").read_text(), "secret one")

    def test_unchanged_content_is_not_resealed(self):
        self.make()
        self.assertTrue(seal.seal(self.house, "human", OWNERS))
        before = (self.house / "sealed" / "human.age").read_bytes()
        self.assertFalse(seal.seal(self.house, "human", OWNERS))
        self.assertEqual((self.house / "sealed" / "human.age").read_bytes(), before)

    def test_lock_refuses_unsealed_changes(self):
        self.make()
        seal.seal(self.house, "human", OWNERS)
        (self.human() / "codes.yml").write_text("changed")
        with self.assertRaises(seal.SealError):
            seal.lock(self.house, "human")
        self.assertTrue(self.human().exists())
        self.assertTrue(seal.lock(self.house, "human", discard=True))
        self.assertFalse(self.human().exists())

    def test_lock_after_seal_removes_plain_copy(self):
        self.make()
        seal.seal(self.house, "human", OWNERS)
        self.assertTrue(seal.lock(self.house, "human"))
        self.assertFalse((self.house / "unlocked").joinpath(".human.sha256").exists())

    def test_unapproved_recipient_change_blocks_seal_and_unlock(self):
        self.make()
        seal.seal(self.house, "human", OWNERS)
        seal.lock(self.house, "human")
        extra = keygen(self.tmp / "evil.txt")
        seal.add_recipient(self.house, ["human"], "alpha", "spare", extra)
        with self.assertRaises(seal.SealError):
            seal.unlock(self.house, "human", self.keys["alpha"][0], OWNERS)
        # the stale ciphertext no longer matches the recipients: the gate says so
        self.assertTrue(any("sealed to the current recipients" in p for p in seal.check_bundle(self.house, "human", OWNERS)))

    def test_adding_a_key_rewraps_in_runbook_order(self):
        self.make()
        seal.seal(self.house, "human", OWNERS)
        seal.lock(self.house, "human")
        spare = self.tmp / "spare.txt"
        seal.add_recipient(self.house, ["human"], "beta", "spare", keygen(spare))
        self.assertTrue(any("sealed to the current recipients" in p for p in seal.check_bundle(self.house, "human", OWNERS)))
        seal.approve(self.house, "human", OWNERS)
        seal.unlock(self.house, "human", self.keys["alpha"][0], OWNERS)  # unlock comes before seal in the runbook
        self.assertTrue(seal.seal(self.house, "human", OWNERS))  # no force: the recipients changed
        seal.lock(self.house, "human")
        seal.unlock(self.house, "human", spare, OWNERS)
        self.assertEqual(seal.check_bundle(self.house, "human", OWNERS), [])

    def test_swapping_a_key_with_the_same_count_is_caught_and_rewrapped(self):
        self.make()
        seal.seal(self.house, "human", OWNERS)
        seal.lock(self.house, "human")
        rec = self.house / "sealed" / "human.recipients"
        newer = self.tmp / "ew2.txt"
        rec.write_text(rec.read_text().replace(self.keys["beta"][1], keygen(newer)))
        self.assertTrue(any("sealed to the current recipients" in p for p in seal.check_bundle(self.house, "human", OWNERS)))
        seal.approve(self.house, "human", OWNERS)
        seal.unlock(self.house, "human", self.keys["alpha"][0], OWNERS)
        self.assertTrue(seal.seal(self.house, "human", OWNERS))
        seal.lock(self.house, "human")
        self.assertEqual(seal.check_bundle(self.house, "human", OWNERS), [])
        seal.unlock(self.house, "human", newer, OWNERS)
        seal.lock(self.house, "human")
        with self.assertRaises(seal.SealError):
            seal.unlock(self.house, "human", self.keys["beta"][0], OWNERS)  # the retired key no longer opens it

    def test_removing_a_key_means_it_cannot_open_new_seal(self):
        self.make()
        seal.seal(self.house, "human", OWNERS)
        seal.lock(self.house, "human")
        rec = self.house / "sealed" / "human.recipients"
        lost = self.keys["beta"][1]
        rec.write_text(rec.read_text().replace(f"# beta primary\n{lost}\n", ""))
        seal.approve(self.house, "human", ["alpha"])
        seal.unlock(self.house, "human", self.keys["alpha"][0], ["alpha"])
        self.assertTrue(seal.seal(self.house, "human", ["alpha"]))
        seal.lock(self.house, "human")
        with self.assertRaises(seal.SealError):
            seal.unlock(self.house, "human", self.keys["beta"][0], ["alpha"])

    def test_lock_refuses_when_ciphertext_was_replaced_under_the_working_copy(self):
        self.make("v1")
        seal.seal(self.house, "human", OWNERS)
        old = (self.house / "sealed" / "human.age").read_bytes()
        (self.human() / "codes.yml").write_text("v2")
        seal.seal(self.house, "human", OWNERS)
        (self.house / "sealed" / "human.age").write_bytes(old)  # a checkout put the older ciphertext back
        with self.assertRaises(seal.SealError):
            seal.lock(self.house, "human")
        self.assertTrue(self.human().exists())

    def test_an_older_ciphertext_put_back_after_a_key_change_fails_the_gate(self):
        self.make()
        seal.seal(self.house, "human", OWNERS)
        old = (self.house / "sealed" / "human.age").read_bytes()
        seal.lock(self.house, "human")
        rec = self.house / "sealed" / "human.recipients"
        rec.write_text(rec.read_text().replace(self.keys["beta"][1], keygen(self.tmp / "ew2.txt")))
        seal.approve(self.house, "human", OWNERS)
        seal.unlock(self.house, "human", self.keys["alpha"][0], OWNERS)
        seal.seal(self.house, "human", OWNERS)
        seal.lock(self.house, "human")
        self.assertEqual(seal.check_bundle(self.house, "human", OWNERS), [])
        (self.house / "sealed" / "human.age").write_bytes(old)  # a bad merge puts the retired-key ciphertext back
        self.assertTrue(seal.check_bundle(self.house, "human", OWNERS))

    def test_seal_after_the_ciphertext_changed_refuses_instead_of_dropping_it(self):
        self.make("mine")
        seal.seal(self.house, "human", OWNERS)
        age_file = self.house / "sealed" / "human.age"
        other = self.tmp / "other"
        shutil.copytree(self.human(), other)
        (other / "theirs.yml").write_text("their new file")
        mine = age_file.read_bytes()
        seal.seal(self.house, "human", OWNERS)  # no change: nothing written
        # the other owner's commit arrives: a different valid ciphertext
        theirs = seal.age(["-R", str(self.house / "sealed" / "human.recipients")], seal.pack(seal.read_tree(other)))
        age_file.write_bytes(theirs)
        (self.human() / "codes.yml").write_text("mine, edited")
        with self.assertRaises(seal.SealError) as caught:
            seal.seal(self.house, "human", OWNERS)
        self.assertIn("changed since you unlocked", str(caught.exception))
        self.assertEqual(age_file.read_bytes(), theirs)  # untouched
        self.assertNotEqual(mine, theirs)
        self.assertTrue(seal.seal(self.house, "human", OWNERS, force=True))

    def test_seal_refuses_what_unlock_would_refuse(self):
        self.make()
        (self.human() / "big.bin").write_bytes(b"x" * (seal.MAX_FILE_MIB * 2**20 + 1))
        with self.assertRaises(seal.SealError):
            seal.seal(self.house, "human", OWNERS)
        (self.human() / "big.bin").unlink()
        (self.human() / ".DS_Store").write_bytes(b"x")
        self.assertTrue(seal.seal(self.house, "human", OWNERS))  # .DS_Store is skipped, so lock works
        self.assertTrue(seal.lock(self.house, "human"))

    def test_symlinked_unlocked_folder_is_refused(self):
        self.make()
        seal.seal(self.house, "human", OWNERS)
        seal.lock(self.house, "human")
        elsewhere = self.tmp / "elsewhere"
        elsewhere.mkdir()
        (self.house / "unlocked").rmdir() if (self.house / "unlocked").exists() else None
        (self.house / "unlocked").symlink_to(elsewhere)
        with self.assertRaises(seal.SealError):
            seal.unlock(self.house, "human", self.keys["alpha"][0], OWNERS)

    def test_unlock_refusals_and_modes(self):
        self.make()
        seal.seal(self.house, "human", OWNERS)
        with self.assertRaises(seal.SealError):
            seal.unlock(self.house, "human", self.keys["alpha"][0], OWNERS)  # already unlocked
        seal.lock(self.house, "human")
        with self.assertRaises(seal.SealError):
            seal.unlock(self.house, "human", self.tmp / "nope.txt", OWNERS)  # no identity file
        seal.unlock(self.house, "human", self.keys["alpha"][0], OWNERS)
        self.assertEqual((self.human() / "codes.yml").stat().st_mode & 0o777, 0o600)
        self.assertEqual(self.human().stat().st_mode & 0o777, 0o700)
        self.assertEqual((self.house / "unlocked").stat().st_mode & 0o777, 0o700)

    def test_verify_backup_catches_tampering_and_bad_lines(self):
        self.make()
        seal.seal(self.house, "human", OWNERS)
        dest = self.tmp.parent / ("bk2-" + self.tmp.name)
        self.addCleanup(shutil.rmtree, dest, ignore_errors=True)
        seal.backup(self.tmp, dest)
        target = next(dest.glob("houses/x/sealed/human.age"))
        target.write_bytes(b"tampered")
        with self.assertRaises(seal.SealError):
            seal.verify_backup(dest)
        (dest / "SHA256SUMS").write_text("0" * 64 + "  ../../etc/passwd\n")
        with self.assertRaises(seal.SealError):
            seal.verify_backup(dest)
        (dest / "SHA256SUMS").write_text("")
        with self.assertRaises(seal.SealError):
            seal.verify_backup(dest)

    def test_unlock_human_refused_while_agents_run(self):
        self.make()
        seal.seal(self.house, "human", OWNERS)
        seal.lock(self.house, "human")
        with mock.patch.object(seal, "agents_running", return_value=["claude"]):
            with self.assertRaises(seal.SealError):
                seal.unlock(self.house, "human", self.keys["alpha"][0], OWNERS)

    def test_backup_verifies_and_stays_outside_repo(self):
        self.make()
        seal.seal(self.house, "human", OWNERS)
        n = seal.backup(self.tmp, self.tmp.parent / ("bk-" + self.tmp.name))
        self.addCleanup(shutil.rmtree, self.tmp.parent / ("bk-" + self.tmp.name))
        self.assertEqual(n, 3)
        with self.assertRaises(seal.SealError):
            seal.backup(self.tmp, self.tmp / "inside")

    def test_agent_identity_opens_agent_bundle_only(self):
        pub = keygen(self.tmp / "agent.txt")
        seal.add_recipient(self.house, ["agent"], "agent", "agent", pub)
        plain = self.house / "unlocked" / "agent"
        plain.mkdir(parents=True)
        (plain / "n.yml").write_text("ok")
        seal.approve(self.house, "agent", OWNERS)
        seal.seal(self.house, "agent", OWNERS)
        seal.lock(self.house, "agent")
        seal.unlock(self.house, "agent", self.tmp / "agent.txt", OWNERS)
        self.assertEqual((plain / "n.yml").read_text(), "ok")
        self.make()
        seal.seal(self.house, "human", OWNERS)
        seal.lock(self.house, "human")
        with self.assertRaises(seal.SealError):
            seal.unlock(self.house, "human", self.tmp / "agent.txt", OWNERS)


class Pure(unittest.TestCase):
    """No age needed."""

    def test_agent_bundle_rules(self):
        agent = ("agent", "agent", "age1" + "q" * 30)
        owner = ("alpha", "primary", "age1" + "d" * 30)
        recovery = ("offline", "recovery", "age1" + "p" * 30)
        self.assertEqual(seal.check_recipients("agent", [agent, owner], OWNERS), [])
        self.assertTrue(seal.check_recipients("agent", [agent, recovery], OWNERS))
        self.assertTrue(seal.check_recipients("agent", [owner], OWNERS))
        self.assertTrue(seal.check_recipients("agent", [], OWNERS))
        human = [("alpha", "primary", "age1" + "a" * 30), ("agent", "agent", "age1" + "b" * 30)]
        self.assertTrue(any("agent key" in p for p in seal.check_recipients("human", human, OWNERS)))

    def test_human_needs_every_owner_and_one_recovery(self):
        e = [("alpha", "primary", "age1" + "a" * 30)]
        problems = seal.check_recipients("human", e, OWNERS)
        self.assertTrue(any("beta" in p for p in problems) and any("recovery" in p for p in problems))

    def test_recipients_parsing_rejects_junk(self):
        for text in ("age1" + "a" * 30 + "\n", "# alpha primary\nnot-a-key\n", "# alpha odd\n" + "age1" + "a" * 30 + "\n"):
            with self.assertRaises(seal.SealError):
                seal.parse_recipients(text)

    def test_unpack_refuses_unsafe_names_and_links(self):
        import io
        import tarfile
        for name in ("../x", "/etc/x", "a//b", "./a"):
            with self.assertRaises(seal.SealError):
                seal.unpack(seal.pack({name: b"x"}))
        buf = io.BytesIO()
        with tarfile.open(fileobj=buf, mode="w") as t:
            i = tarfile.TarInfo("l")
            i.type, i.linkname = tarfile.SYMTYPE, "/etc/passwd"
            t.addfile(i)
        with self.assertRaises(seal.SealError):
            seal.unpack(buf.getvalue())

    def test_pack_is_deterministic(self):
        self.assertEqual(seal.pack({"b": b"2", "a": b"1"}), seal.pack({"a": b"1", "b": b"2"}))


if __name__ == "__main__":
    unittest.main()
