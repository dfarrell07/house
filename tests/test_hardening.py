import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from tools.foundation import policy, scan  # noqa: E402
from tools.house import __main__ as cli  # noqa: E402
from tools.house import spec  # noqa: E402

SEALED_POLICY = tuple(policy.load(ROOT / "policy.toml")["spec"]["sealed_fields"])


class ValueShapes(unittest.TestCase):
    def kinds(self, text):
        return scan.scan_text(text)

    def test_secret_shapes_are_found(self):
        self.assertTrue(self.kinds("k: AGE-SECRET-KEY-1ABCDEF"))
        self.assertTrue(self.kinds("k: " + "Ab3/" * 12))
        self.assertTrue(self.kinds("h: " + "0123456789abcdef" * 2))
        self.assertTrue(self.kinds("ssn: 123-45-6789"))
        self.assertTrue(self.kinds("tel: (555) 123-4567"))
        self.assertTrue(self.kinds("tel: 555-123-4567"))
        self.assertTrue(self.kinds("iban: DE89 3704 0044 0532 0130 00"))
        self.assertTrue(self.kinds("iban: GB82WEST12345698765432"))

    def test_ordinary_text_is_quiet(self):
        for text in ("width: 3.2 m", "id: rm-living-room", "date: 2026-12-15", "note: see docs/some-long-file-name.md",
                     "ref: 0123456789abcdef", "sha: abc", "x: " + "word-" * 12):
            self.assertEqual(self.kinds(text), [], text)

    def test_scan_files_names_the_file_and_skips_other_suffixes(self):
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp)
        (tmp / "a.yml").write_text("ssn: 123-45-6789\n")
        (tmp / "b.bin").write_text("ssn: 123-45-6789\n")
        out = scan.scan_files(tmp, ["a.yml", "b.bin", "missing.yml"])
        self.assertEqual(len(out), 1)
        self.assertTrue(out[0].startswith("a.yml:"))

    def test_check_warns_without_failing(self):
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp)
        shutil.copy(ROOT / "policy.toml", tmp / "policy.toml")
        (tmp / "houses" / "x" / "spec").mkdir(parents=True)
        (tmp / "houses" / "x" / "spec" / "a.yml").write_text("n: 123-45-6789\n")
        warns = cli.warnings(tmp, ["houses/x/spec/a.yml", "docs/x.md"])
        self.assertEqual(len(warns), 1)
        self.assertTrue(warns[0].startswith("WARN houses/x/spec/a.yml"))
        self.assertEqual(cli.warnings(tmp, ["docs/x.md"]), [])

    def test_fixed_clean_text_has_no_findings(self):
        self.assertEqual(scan.scan_text("name: front door\ncount: 3\n"), [])

    def test_warnings_without_repo_table(self):
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp)
        (tmp / "policy.toml").write_text("[spec]\nsealed_fields = []\n")
        self.assertEqual(cli.warnings(tmp, ["docs/x.md"]), [])


class SealedWords(unittest.TestCase):
    def test_key_and_code_are_sealed_fields(self):
        self.assertIn("key", SEALED_POLICY)
        self.assertIn("code", SEALED_POLICY)

    def test_whole_part_only(self):
        sealed = {"key", "code"}
        for bad in ("key", "code", "Key", "access_code", "door-key", "key_box"):
            self.assertTrue(spec._is_sealed_key(bad, sealed), bad)
        for ok in ("keyboard", "monkey", "keystone", "barcode", "encode", "codec", "postcode", "turnkey", "codename"):
            self.assertFalse(spec._is_sealed_key(ok, sealed), ok)


class SizeCap(unittest.TestCase):
    def test_sealed_age_files_obey_the_cap(self):
        pol = policy.load(ROOT / "policy.toml")["files"]
        self.assertEqual(pol["max_mib"], 5)
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp)
        rel = "houses/x/sealed/human.age"
        (tmp / rel).parent.mkdir(parents=True)
        (tmp / rel).write_bytes(b"x" * (5 * 2**20 + 1))
        self.assertTrue(any("larger than 5 MiB" in v for v in policy.violations([rel], pol, tmp)))
        (tmp / rel).write_bytes(b"x" * (5 * 2**20))
        self.assertEqual(policy.violations([rel], pol, tmp), [])


class AgentSettings(unittest.TestCase):
    def setUp(self):
        self.deny = json.loads((ROOT / ".claude" / "settings.json").read_text())["permissions"]["deny"]

    def test_unlocked_and_the_approval_store_are_denied_for_every_file_tool(self):
        for tool in ("Read", "Edit", "Write"):
            for target in ("**/unlocked/**", "~/.config/house/**"):
                self.assertIn(f"{tool}({target})", self.deny)

    def test_no_duplicates(self):
        self.assertEqual(len(self.deny), len(set(self.deny)))


if __name__ == "__main__":
    unittest.main()
