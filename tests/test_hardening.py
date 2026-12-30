import json
import shutil
import tempfile
import unittest
from pathlib import Path

from support import ROOT, HouseCase

from tools.foundation import policy, scan
from tools.house import __main__ as cli
from tools.house import spec

SEALED_POLICY = tuple(policy.load(ROOT / "policy.toml")["spec"]["sealed_fields"])


class ValueShapes(HouseCase):
    def test_secret_shapes_are_found(self):
        for text, kind in (("k: AGE-SECRET-KEY-1ABCDEF", "an age secret key"), ("k: " + "Ab3/" * 12, "a long base64 run"),
                           ("h: " + "0123456789abcdef" * 2, "a long hex run"), ("ssn: 123-45-6789", "a social-security-like number"),
                           ("tel: (555) 123-4567", "a phone-like number"), ("tel: 555-123-4567", "a phone-like number"),
                           ("iban: DE89 3704 0044 0532 0130 00", "an IBAN-like number"), ("iban: GB82WEST12345698765432", "an IBAN-like number")):
            self.assertEqual(scan.scan_text(text), [kind], text)

    def test_ordinary_text_is_quiet(self):
        for text in ("width: 3.2 m", "id: rm-living-room", "date: 2026-12-15", "note: see docs/some-long-file-name.md",
                     "ref: 0123456789abcdef", "sha: abc", "x: " + "word-" * 12):
            self.assertEqual(scan.scan_text(text), [], text)

    def test_check_warns_of_plain_text_under_the_houses_and_names_the_file(self):
        for text in ("[spec]\nsealed_fields = []\n", (ROOT / "policy.toml").read_text()):  # `houses` is also what a policy without [repo] means
            (self.tmp / "policy.toml").write_text(text)
            for name in ("houses/x/spec/a.yml", "houses/x/b.bin", "docs/x.md"):
                (self.tmp / name).parent.mkdir(parents=True, exist_ok=True)
                (self.tmp / name).write_text("n: 123-45-6789\n")
            self.assertEqual(cli.warnings(self.tmp, ["docs/x.md", "houses/x/b.bin", "houses/x/gone.yml", "houses/x/spec/a.yml"]),
                             ["WARN houses/x/spec/a.yml: looks like a social-security-like number"])


class SealedWords(unittest.TestCase):
    def test_a_short_word_counts_whole_and_a_long_one_also_glued(self):
        for key in ("key", "code", "Key", "access_code", "door-key", "key_box", "doorcode", "zipcode", "pincode", "passcode", "keycode", "latlon", "addr", "alarm",
                    "cctv", "keypad", "valuables", "x-zipcode", "home_addr", "x-safeCode", "x-gateKEY", "kEY", "x-code2", "x-lat1-old"):
            self.assertTrue(spec._is_sealed_key(key, SEALED_POLICY), key)
        for key in ("keyboard", "monkey", "keystone", "barcode", "encode", "codec", "postcode", "turnkey", "codename", "monkeyBars", "x-keyboard2"):
            self.assertFalse(spec._is_sealed_key(key, SEALED_POLICY), key)

    def test_a_word_counts_in_its_singular_and_its_plural(self):
        for key in ("coordinate", "x-coordinate", "site_coordinate", "coordinateX", "valuable", "valuableItems", "coord", "safes", "x-lats", "x-site-lats",
                    "keys", "door_pins", "gps", "addresses"):
            self.assertTrue(spec._is_sealed_key(key, SEALED_POLICY), key)
        for key in ("flats", "lens", "atlas", "glass", "gp", "addres", "coordinator", "lock", "locks"):
            self.assertFalse(spec._is_sealed_key(key, SEALED_POLICY), key)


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
