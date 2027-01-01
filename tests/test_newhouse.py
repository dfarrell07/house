"""`new-house`: an empty skeleton that passes validation, and refusals that keep a bad label out."""

import io
import shutil
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

from support import KINDS, HouseCase, git

from tools.foundation import policy
from tools.house import __main__ as cli
from tools.house import newhouse, query, spec

LEVEL = "schema_version: 1\nbuildings:\n  - {id: bld-a, name: A}\nlevels:\n  - {id: lv-1, building: bld-a, elevation: 0 m, order: 1}\n"


class NewHouse(HouseCase):
    def setUp(self):
        super().setUp()
        self.root = self.checkout()
        (self.root / "houses").mkdir()

    def test_checkout_starts_undecided_for_every_repository_layout(self):
        source = self.root.rename(self.tmp / "source")
        with mock.patch("support.ROOT", source):
            for layout in ("open", "B", "C"):
                with self.subTest(layout=layout):
                    self.set_layout(source, layout)
                    self.assertEqual(policy.load(self.checkout() / "policy.toml")["decisions"]["layout"], "open")

    def test_skeleton_passes_validation_and_has_no_sealed_folder(self):
        house = newhouse.create(self.root, "second")
        self.assertEqual(spec.validate_house(house, KINDS), [])
        self.assertEqual(sorted(p.name for p in house.iterdir()), ["house.yml", "retired.yml", "spec"])
        self.assertIn("name: 'Second house'", (house / "house.yml").read_text())
        self.assertEqual(query.find_house(self.root, "second"), house)

    def test_each_house_gets_its_own_uuid(self):
        a = (newhouse.create(self.root, "one") / "house.yml").read_text()
        b = (newhouse.create(self.root, "two") / "house.yml").read_text()
        self.assertNotEqual([ln for ln in a.splitlines() if ln.startswith("uuid:")], [ln for ln in b.splitlines() if ln.startswith("uuid:")])

    def test_name_is_taken_as_plain_words(self):
        house = newhouse.create(self.root, "lake", "The lake house")
        self.assertEqual(spec.validate_house(house, KINDS), [])
        self.assertIn("name: 'The lake house'", (house / "house.yml").read_text())
        for bad in ("a: b", "x # y", "{z}", "'q'", "line\nbreak", "100%", "end\n", "two  spaces", " lead", "", "\u00e9t\u00e9",
                    "House 2", "By-the-sea", "One two three four"):
            with self.assertRaisesRegex(newhouse.NewHouseError, "one to three words of plain letters", msg=bad):
                newhouse.create(self.root, "bad", bad)
        with self.assertRaisesRegex(newhouse.NewHouseError, "looks like a secret value"):
            newhouse.create(self.root, "bad", "abcdef" * 6)
        self.assertFalse((self.root / "houses" / "bad").exists())

    def test_bad_ids_and_existing_houses_are_refused(self):
        newhouse.create(self.root, "second")
        for bad in ("", "Second", "a/b", "../x", "1st", "a b", None, "a" * 32):
            with self.assertRaisesRegex(newhouse.NewHouseError, "lowercase slug", msg=bad):
                newhouse.create(self.root, bad)
        for taken in ("second", "example"):
            with self.assertRaisesRegex(newhouse.NewHouseError, "already exists"):
                newhouse.create(self.root, taken)

    def test_an_id_that_yaml_reads_as_no_text_and_a_placeholder_name_are_refused(self):
        for house_id, name in (("null", None), ("true", None), ("false", "Lake house"), ("lake", "TODO")):
            with self.assertRaisesRegex(newhouse.NewHouseError, "no text to `make check`", msg=house_id):
                newhouse.create(self.root, house_id, name)
        self.assertEqual(list((self.root / "houses").iterdir()), [])
        for house_id in ("no", "todo", "nulls"):
            self.assertEqual(spec.validate_house(newhouse.create(self.root, house_id), KINDS), [])

    def test_names_that_yaml_would_retype_stay_text(self):
        for word in ("null", "true", "no"):
            house = newhouse.create(self.root, "n" + word, word)
            self.assertEqual(spec.load_yaml(house / "house.yml")["name"], word)

    def test_ids_the_file_policy_refuses_are_refused(self):
        for bad in ("private", "unlocked", "originals", "build", "sealed"):
            with self.assertRaisesRegex(newhouse.NewHouseError, "the file policy refuses", msg=bad):
                newhouse.create(self.root, bad)
            self.assertFalse((self.root / "houses" / bad).exists())

    def test_a_failed_write_leaves_nothing_behind(self):
        with mock.patch.object(Path, "write_text", side_effect=OSError("disk")):
            with self.assertRaises(OSError):
                newhouse.create(self.root, "second")
        self.assertEqual(list((self.root / "houses").iterdir()), [])
        newhouse.create(self.root, "second")

    def test_the_command_line_and_the_whole_check(self):
        with mock.patch.object(cli, "ROOT", self.root):
            for args, code, word in ((["second"], 0, "created houses/second: "), (["second"], 1, "already exists"), (["Bad"], 1, "lowercase slug")):
                with redirect_stdout(io.StringIO()) as out, redirect_stderr(io.StringIO()) as err:
                    self.assertEqual(cli.main(["new-house", *args]), code)
                self.assertIn(word, (err if code else out).getvalue())
        for house_id in ("h2", "the-old-lake-house", "a" * 31):  # the name comes from the id
            newhouse.create(self.root, house_id)
        git(self.root, "init", "-q")
        for layout in ("open", "B", "C"):  # the stub is what a real house may hold before the owners decide
            self.set_layout(self.root, layout)
            git(self.root, "add", "-A", "-f")
            self.assertEqual(cli.check(self.root), [], layout)

    def test_the_first_real_data_is_refused_before_it_is_staged_and_the_command_says_so(self):
        git(self.root, "init", "-q")
        with mock.patch.object(cli, "ROOT", self.root), redirect_stdout(io.StringIO()) as out:
            cli.main(["new-house", "second"])
        self.assertRegex(out.getvalue(), 'add nothing to its files yet.*"A first house"')
        git(self.root, "add", "-A")
        (self.root / ".gitignore").write_text("*.swp\n")
        spec_dir = self.root / "houses" / "second" / "spec"
        (spec_dir / "x.exe").write_text("")
        (spec_dir / "notes.md").write_text("Elm Street, 252 555 0123\n")
        (self.root / ".git" / "info" / "scan-words").write_text("elm street\n")
        found = cli.check(self.root)
        for name, why in (("x.exe", "not allowed by policy.toml"), ("notes.md", "private word")):
            self.assertTrue(any(name in p and why in p for p in found), found)
        with mock.patch.object(cli, "ROOT", self.root), redirect_stderr(io.StringIO()) as err, redirect_stdout(io.StringIO()):
            self.assertEqual(cli.main(["check"]), 1)
        self.assertRegex(err.getvalue(), "WARN houses/second/spec/notes.md: looks like")
        (spec_dir / "x.exe").unlink()
        (spec_dir / "notes.md").unlink()
        for name in ("levels.yml", "levels.yml.swp"):
            (self.root / "houses" / "second" / "spec" / name).write_text(LEVEL)
        found = cli.check(self.root)
        self.assertEqual([p.split(": nothing from a real house")[0] for p in found], ["houses/second/spec/levels.yml"])
        with mock.patch.object(policy, "tracked", return_value=[]):  # the hook checks what is staged and nothing else
            self.assertEqual(cli.check(self.root, git_root=shutil.copytree(self.root, self.tmp / "staged")), [])
        self.set_layout(self.root, "B")
        self.assertEqual(cli.check(self.root), [])
        with mock.patch.object(cli, "ROOT", self.root), redirect_stdout(io.StringIO()) as out:
            cli.main(["new-house", "third"])
        self.assertNotIn("add nothing", out.getvalue())
