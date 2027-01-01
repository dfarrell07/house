"""Private-word screening (tools/house/words.py). Every word and name here is made up."""

import os
import tempfile
import unicodedata
import unittest
from pathlib import Path
from unittest import mock

from support import git

from tools.house import words

WORD = "Zyxwood Lane"  # a made-up street


class Repo(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        git(self.root, "init", "-q", "-b", "main")

    def commit(self, name, text, message="Test: change"):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text.encode())
        git(self.root, "add", "-A")
        git(self.root, "commit", "-q", "-m", message)


class Screening(Repo):
    def test_content_in_every_spelling_without_repeating_the_word(self):
        self.commit("a.md", "one\nwe live on zyxwood-lane\nZYXWOOD_LANE\nzyxwoodLane\n")
        found = words.screen_files(self.root, ["a.md"], [WORD])
        self.assertEqual(found, [f"a.md:{n}: a private word" for n in (2, 3, 4)])
        self.assertNotIn("zyxwood", "\n".join(found).lower())

    def test_a_phrase_is_found_as_an_address_or_a_link_writes_it(self):
        for word in (WORD, "Zyxwood, Lane", "zyxwood/lane"):
            for text in ("Zyxwood, Lane", "?q=12+Zyxwood+Lane", "/12%20Zyxwood%20Lane", "zyxwood / lane", "?q=Zyxwood%2C+Lane", "Zyxwood (Lane)",
                         "Zyxwood \u2013 Lane", "**Zyxwood** Lane", "Zyxwood&nbsp;Lane", "Zyxwood&#160;Lane", 'Zyxwood: "Lane"', "Zyxwood; Lane",
                         "Zyxwood\u00a0Lane", "Zyxwood\\nLane", "| Zyxwood | Lane |", "Zyx\u00adwood Lane", "// Zyxwood\n// Lane"):
                self.assertEqual(words.hits(text, words.patterns([word])), [1], (word, text))

    def test_a_name_is_found_with_and_without_its_accents(self):
        for one, other in (("Zyxw\u00f3d", "Zyxwod"), ("Zyx\u0142a", "Zyxla"), ("Zyxstra\u00dfe", "ZYXSTRASSE"), ("Z'Yxwood", "Z\u2019Yxwood")):
            for listed, text in ((one, other), (other, one)):
                self.assertEqual(words.hits(f"\nat {text}.", words.patterns([listed])), [2], (listed, text))
        self.assertEqual(words.mask("docs/\u00e9t\u00e9.md", words.patterns([WORD])), "docs/\u00e9t\u00e9.md")  # what holds no word is shown as it is

    def test_a_number_written_onto_a_word_does_not_hide_it_and_a_hash_does_not_hold_one(self):
        pats = words.patterns(["Abe", WORD])
        for text, there in (("rm-abe2", True), ("abe_12.yml", True), ("12abe", True), ("at 12zyxwood-lane4", True), ("ABE2026", True),
                            ("abe25519", False), ("sha256:abe4f00d", False), ("c4104abe", False), ("abel2", False), ("2label", False)):
            self.assertEqual(words.hits(text, pats), [1] if there else [], text)
        self.assertEqual(words.mask("docs/rm-abe2.md", pats), "docs/rm-***.md")

    def test_any_one_of_the_words_is_enough(self):
        self.commit("a.md", f"at {WORD}\nwith Quennell\n")
        self.assertEqual(words.screen_files(self.root, ["a.md"], [WORD, "Quennell"]), ["a.md:1: a private word", "a.md:2: a private word"])

    def test_a_longer_word_does_not_hit(self):
        self.commit("a.md", "the annual report\n")
        self.assertEqual(words.screen_files(self.root, ["a.md"], ["Ann"]), [])

    def test_a_phrase_that_wraps_over_a_line_is_found_where_it_starts(self):
        for number, text in ((2, "one\nat Zyxwood\nLane now\n"), (2, "\nZyxwood\r\n  Lane\n"), (1, "# at Zyxwood\n  # Lane\n"), (1, "> Zyxwood\n> Lane\n"),
                             (3, "a\x0cb\u2028c\n\nzyxwood-lane\n")):  # only a line feed ends a line, as in an editor
            self.commit("a.md", text)
            self.assertEqual(words.screen_files(self.root, ["a.md"], [WORD]), [f"a.md:{number}: a private word"], text)
            self.assertEqual(len(words.screen_history(self.root, [WORD])), 1, text)
            git(self.root, "update-ref", "-d", "HEAD")
        for text in ("- zyxwood\n- lane two\n", "Zyxwood\n\nLane\n", "Zyxwood\n---\nLane\n", "# Zyxwood\n#\n# Lane\n"):  # two things, not one phrase
            self.commit("a.md", text)
            self.assertEqual(words.screen_files(self.root, ["a.md"], [WORD]) + words.screen_history(self.root, [WORD]), [], text)
            git(self.root, "update-ref", "-d", "HEAD")
        self.commit("a.md", "clean\n", "Docs: a note\n\nWe were at Zyxwood\nLane.")
        self.assertEqual([p.split(": ", 1)[1] for p in words.screen_history(self.root, [WORD])], ["the author or message holds a private word"])

    def test_a_long_file_is_counted_through_once(self):
        counted = []

        class Text(str):
            def count(self, sub, start=0, end=None):
                counted.append((len(self) if end is None else end) - start)
                return str.count(self, sub, start, end)

        text, pats = Text("at Zyxwood Lane\n\n" * 50), words.patterns([WORD])
        self.assertEqual(words.hits(text, pats), list(range(1, 100, 2)))
        self.assertIn(sum(counted), range(1, len(text) + 1))

    def test_history_screens_a_deleted_non_utf8_filename_and_its_contents(self):
        name = os.fsdecode(b"zyxwood-lane-\xff.md")
        self.commit(name, WORD)
        (self.root / name).unlink()
        self.commit("later.md", WORD)
        found = words.screen_history(self.root, [WORD])
        self.assertEqual([p.split(": ", 1)[1] for p in found], [
            "***-\ufffd.md: the file name holds a private word", "***-\ufffd.md: a private word", "later.md: a private word"])

    def test_history_finds_a_phrase_across_commits(self):
        for text in ("Zyxwood\n", "Zyxwood\nLane\n", "clean\n"):
            self.commit("a.md", text)
        self.assertEqual(len(words.screen_history(self.root, [WORD])), 1)

    def test_words_that_only_history_puts_side_by_side_are_no_phrase(self):
        self.commit("a.md", "one\ntwo\n", "Lane work")
        self.commit("a.md", "zero\nZyxwood\none\nkept\ntwo\n")
        self.commit("a.md", "zero\nZyxwood\nother\nkept\nLane\n")
        self.commit("b.md", "1\n2\n3\n")
        self.commit("b.md", "Zyxwood\n2\nLane\n")
        self.assertEqual(words.screen_history(self.root, [WORD]), [])

    def test_a_file_name_is_reported_masked(self):
        self.commit("docs/zyxwood-lane.md", "nothing\n")
        found = words.screen_files(self.root, ["docs/zyxwood-lane.md"], [WORD])
        self.assertEqual(found, ["docs/***.md: the file name holds a private word"])

    def test_ciphertext_and_the_public_list_are_not_read(self):
        self.commit("policy.toml", f'[scan]\nwords = ["{WORD}"]\n')
        self.commit("x.age", WORD)
        self.assertEqual(words.screen_files(self.root, ["policy.toml", "x.age"], [WORD]), [])
        self.assertEqual(words.screen_history(self.root, [WORD]), [])

    def test_a_list_of_words_in_any_other_file_is_screened(self):
        self.commit("other.toml", f'[scan]\nwords = ["{WORD}"]\n')
        self.assertEqual(words.screen_files(self.root, ["other.toml"], [WORD]), ["other.toml:2: a private word"])

    def test_the_rest_of_the_policy_is_screened(self):
        self.commit("policy.toml", f'[scan]\nwords = [\n  "{WORD}",\n]\nowners = ["{WORD}"]\n')
        self.assertEqual(words.screen_files(self.root, ["policy.toml"], [WORD]), ["policy.toml:5: a private word"])
        self.assertEqual(len(words.screen_history(self.root, [WORD])), 1)

    def test_a_comment_inside_a_public_list_is_screened(self):
        self.commit("policy.toml", f'[scan]\nwords = [\n  "{WORD}",  # near {WORD}\n]\n')
        self.assertEqual(words.screen_files(self.root, ["policy.toml"], [WORD]), ["policy.toml:3: a private word"])

    def test_a_phrase_is_masked_whole(self):
        self.commit("zyxwood-lane.md", "x\n")
        found = words.screen_files(self.root, ["zyxwood-lane.md"], ["zyxwood", WORD])
        self.assertEqual(found, ["***.md: the file name holds a private word"])

    def test_history_covers_tags_and_ref_names(self):
        self.commit("a.md", "clean\n")
        git(self.root, "tag", "-a", "v1", "-m", f"at {WORD}")
        git(self.root, "branch", "zyxwood-lane")
        self.assertEqual(words.screen_history(self.root, [WORD]), [
            f"{ref}: the ref name or tag holds a private word" for ref in ("refs/heads/***", "refs/tags/v1")])

    def test_an_empty_list_screens_nothing(self):
        self.commit("a.md", WORD)
        for blank in ([], [" ", "-"]):
            self.assertEqual(words.screen_files(self.root, ["a.md"], blank), [])
            self.assertEqual(words.screen_history(self.root, blank), [])

    def test_where_a_link_points_is_screened_and_what_cannot_be_read_is_an_error(self):
        (self.root / "link").symlink_to("zyxwood-lane.md")
        self.assertEqual(words.screen_files(self.root, ["gone.md", "link"], [WORD]), ["link:1: a private word"])
        (self.root / "zyxwood-lane.md").touch()
        with mock.patch.object(Path, "read_bytes", side_effect=PermissionError(13, "Permission denied")):
            with self.assertRaisesRegex(words.WordsError, r"^cannot read \*\*\*\.md: Permission denied$"):
                words.screen_files(self.root, ["zyxwood-lane.md"], [WORD])

    def test_a_history_that_git_cannot_read_is_an_error(self):
        with tempfile.TemporaryDirectory() as empty, self.assertRaisesRegex(words.WordsError, "^git for-each-ref failed: "):
            words.screen_history(empty, [WORD])

    def test_history_finds_a_word_that_was_later_removed(self):
        self.commit("a.md", f"at {WORD}\n")
        self.commit("a.md", "clean\n")
        self.commit("zyxwood-lane.md", "clean\n", f"Docs: note about {WORD}")
        self.assertEqual([p.split(": ", 1)[1] for p in words.screen_history(self.root, [WORD])], [
            "a.md: a private word", "the author or message holds a private word", "***.md: the file name holds a private word"])

    def test_history_reads_the_rest_of_a_line_after_any_other_line_character(self):
        for char in "\r\x0b\x0c\x1c\x85\u2028\u2029":
            self.commit("a.md", f"one{char}at {WORD}\n")
            self.assertEqual([p.split(": ", 1)[1] for p in words.screen_history(self.root, [WORD])], ["a.md: a private word"], ascii(char))
            git(self.root, "update-ref", "-d", "HEAD")

    def test_history_is_read_the_same_when_git_is_set_to_color(self):
        self.commit("a.md", f"at {WORD}\n")
        for key in ("color.ui", "color.diff"):
            git(self.root, "config", key, "always")
            self.assertEqual(len(words.screen_history(self.root, [WORD])), 1, key)
            git(self.root, "config", "--unset", key)

    def test_an_accent_is_found_however_it_is_stored(self):
        for listed, stored in (("NFC", "NFD"), ("NFD", "NFC")):
            listed, stored = (unicodedata.normalize(form, "Zyxw\u00f3d") for form in (listed, stored))
            self.commit(f"{stored}.md", f"at {stored}\n", f"Docs: {stored}")
            self.assertEqual(words.screen_files(self.root, [f"{stored}.md"], [listed]), ["***.md: the file name holds a private word", "***.md:1: a private word"])
            self.assertEqual([p.split(": ", 1)[1] for p in words.screen_history(self.root, [listed])], [
                "the author or message holds a private word", "***.md: the file name holds a private word", "***.md: a private word"])
            self.assertEqual(words.screen_files(self.root, [f"{stored}.md"], [WORD]), [])  # an accent alone is no finding
            git(self.root, "update-ref", "-d", "HEAD")
            git(self.root, "rm", "-q", "-r", "-f", ".")

    def test_history_covers_other_branches(self):
        self.commit("a.md", "clean\n")
        git(self.root, "switch", "-q", "-c", "side")
        self.commit("s.md", WORD)
        git(self.root, "switch", "-q", "main")
        self.assertEqual(len(words.screen_history(self.root, [WORD])), 1)


class List(Repo):
    def test_init_makes_an_empty_private_file_once(self):
        path, created = words.init(self.root)
        self.assertTrue(created)
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        self.assertEqual([x for x in path.read_text().splitlines() if not x.startswith("#")], [])
        path.write_text("kept\n")
        self.assertEqual(words.init(self.root), (path, False))
        self.assertEqual(path.read_text(), "kept\n")

    def test_a_linked_worktree_uses_the_list_of_its_repository(self):
        self.commit("a.md", "clean\n")
        git(self.root, "worktree", "add", "-q", "side")
        self.assertTrue(words.list_path(self.root / "side").samefile(words.init(self.root)[0]))
