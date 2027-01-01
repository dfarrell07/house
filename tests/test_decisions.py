"""The owner-decision switches (tools/house/decisions.py), tried on fictional houses with made-up handles."""

import tempfile
import unittest
from pathlib import Path
from unittest import mock

from support import KINDS, ROOT, HouseCase, git

from tools.foundation import policy
from tools.house import __main__ as cli
from tools.house import decisions

UNIT = "houses/h"


class Tree(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.paths = set()

    def write(self, name, text):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        self.paths.add(name)

    def check(self, **chosen):
        return decisions.problems(self.root, self.root, {"decisions": chosen}, self.paths)

    def one(self, word, **chosen):
        """The only problem there is with these answers, which holds the word; none for None."""
        found = self.check(**chosen)
        self.assertEqual([word in p for p in found] if word else found, [True] if word else [], (word, chosen, found))


class Layout(Tree):
    def test_undecided_and_c_allow_only_the_identity(self):
        self.write(f"{UNIT}/house.yml", "id: h\n")
        self.write(f"{UNIT}/spec/empty.yml", "schema_version: 1\n")
        self.write(f"{UNIT}/sealed/human.sealed-to", f"{'0' * 64} {'1' * 64}\n")
        self.write(f"{UNIT}/retired.yml", "schema_version: 1\nretired: []\n")
        self.assertEqual(self.check(), [])
        self.write(f"{UNIT}/spec/rooms.yml", "schema_version: 1\nrooms:\n  - {id: rm-a, level: lv-1}\n")
        self.write(f"{UNIT}/notes.md", "a note\n")
        for chosen, why in (({}, "is undecided"), ({"layout": "C"}, "is C (everything sealed)")):
            self.assertEqual(self.check(**chosen), [f"{UNIT}/{name}: nothing from a real house goes into plain files while layout {why} "
                                                    "(policy.toml [decisions]; docs/owner-decisions.md 1)" for name in ("notes.md", "spec/rooms.yml")])
        self.one("notes.md: no check reads a file here", layout="B")

    def test_a_file_that_no_check_reads_is_refused_wherever_it_stands_among_the_houses(self):
        for name in ("notes.md", "a.toml", "spec/notes.md", "spec/plan.py", "rooms.yml", "inventory.yml", "inventory/a.yml", "Spec/a.yml", "sealed.yml",
                     "states/notes.yml", "states/s/notes.md", "states/s/changes/a.yaml", "states/s/changes/deep/a.yml", "studies/a.yaml",
                     "studies/deep/a.yml", "Makefile"):
            for path in (f"{UNIT}/{name}", f"fixtures/example/{name}"):
                with self.subTest(path=path):
                    self.paths = {path}
                    self.one(f"{path}: no check reads a file here", layout="B")
        for path in ("houses/notes.yml", "houses/readme.md", "fixtures/notes.YAML", "Houses/h/spec/r.yml"):
            self.paths = {path}
            self.one(f"{path}: no check reads a file here", layout="B")
        self.paths = {f"{base}/{name}" for base in (UNIT, "fixtures/example") for name in (
            "house.yml", "retired.yml", "spec/a.yml", "spec/A.YAML", "spec/deep/.yml", "states/s/state.yml", "states/s/changes/cs-a.yml", "studies/a.yml")}
        self.one(None, layout="B")

    def test_nothing_slips_past_as_identity(self):
        for name, text in ((f"{UNIT}/house.yml", "id: h\nnotes: four metres by three\n"),
                           (f"{UNIT}/spec/r.yml", "schema_version: 1\n# rooms: a kitchen\n"),
                           (f"{UNIT}/spec/notes.md", "schema_version: 1\n"), (f"{UNIT}/rooms.yml", "schema_version: 1\n"),
                           ("houses/layout.md", "a plan\n"), ("Houses/h/spec/r.yml", "schema_version: 1\n")):
            with self.subTest(path=name):
                self.paths.clear()
                self.write(name, text)
                self.assertEqual([p.split(":")[0] for p in self.check()], [name])

    def test_comments_and_plain_text_in_sealed_are_refused(self):
        header = "age-encryption.org/v1\n-> X25519 abc\n" + "A" * 43 + "\n--- " + "B" * 43 + "\n"
        for name, text in ((f"{UNIT}/house.yml", "id: h\n# the code is 4711\n"),
                           (f"{UNIT}/retired.yml", "schema_version: 1\n# a note\n"),
                           (f"{UNIT}/sealed/notes.age", "age-encryption.org/v1\nin the closet\n"),
                           (f"{UNIT}/sealed/human.age", "age-encryption.org/v1\nin the closet\n"),
                           (f"{UNIT}/sealed/human.age", header + "the combination is twelve thirty four fifty six"),
                           (f"{UNIT}/sealed/human.age", header + "der Schlüssel für die Haustür hängt über der Küchentür"),
                           (f"{UNIT}/sealed/human.age", header + "\t\r\n" * 11),
                           (f"{UNIT}/sealed/human.age", header + "\x00" * 31),
                           (f"{UNIT}/sealed/human.sealed-to", "a note\n"),
                           (f"{UNIT}/sealed/human.recipients", "# the safe is in the closet\n"),
                           (f"{UNIT}/sealed/human.recipients", "# alpha primary\n# the safe is in the closet\n")):
            with self.subTest(path=name, text=text):
                self.paths.clear()
                self.write(name, text)
                self.assertEqual([p.split(":")[0] for p in self.check()], [name])
        self.paths.clear()
        path = self.root / UNIT / "sealed" / "human.age"
        path.write_bytes(header.encode() + bytes(range(256)))
        self.paths.add(f"{UNIT}/sealed/human.age")
        self.assertEqual(self.check(layout="B"), [])

    def test_sealed_takes_the_bundles_the_vendored_engine_has_and_no_others(self):
        misplaced = [f"{UNIT}/Sealed/human.recipients", f"{UNIT}/sealed/human.age/human.recipients"]
        inventory = [f"{UNIT}/sealed/inventory.recipients", f"{UNIT}/sealed/inventory.sealed-to"]
        for name in (*misplaced, *inventory):
            self.write(name, f"{'0' * 64} {'1' * 64}\n" if name.endswith("to") else "# alpha primary\n")
        for bundles, refused in ((("human", "agent"), [*misplaced, *inventory]), (("human", "agent", "inventory"), misplaced)):
            with mock.patch.object(decisions.seal, "BUNDLES", bundles):
                self.assertEqual([p.split(": not a file")[0] for p in self.check(layout="B")], refused)

    def test_another_house_under_fixtures_is_refused(self):
        self.write("fixtures/mine/house.yml", "id: mine\n")
        self.assertIn("only the fictional", self.check()[0])

    def test_malformed_input_is_a_problem_not_a_crash(self):
        self.assertIn("must be a table", decisions.problems(self.root, self.root, {"decisions": "x"}, set())[0])


class StateMedia(HouseCase):
    def test_state_form_change_checks_inherited_fingerprint(self):
        root = self.checkout()
        git(root, "init", "-q")
        path = root / "fixtures/example/states/deck-post/changes/cs-deck-post.yml"
        original = path.read_text()
        for form in ("manual", "photo"):
            with self.subTest(form):
                path.write_text(original + "  - op: set\n    id: med-kitchen-wall\n    expect: {form: invoice}\n"
                                f"    to: {{form: {form}}}\n")
                git(root, "add", "fixtures")
                problems = cli.check(root)
                if form == "manual":
                    self.assertEqual(problems, [])
                else:
                    self.assertIn("fingerprint belongs in sealed data", str(problems))


class Media(Tree):
    def media(self, form, where=f"{UNIT}/spec/m.yml"):
        self.write(where, f"schema_version: 1\nmedia:\n  - {{id: med-a, form: {form}, sha256: '{'0' * 64}', taken: 2026-01-01}}\n")

    def test_each_choice(self):
        for choice, form, sealed in (("open", "invoice", True), ("b", "invoice", True), ("a", "invoice", False), ("a", "manual", False),
                                     ("a", "photo", True), ("a", "permit", True), ("c", "permit", False)):
            with self.subTest(choice=choice, form=form):
                self.media(form)
                self.one(f"m.yml:3: this file fingerprint belongs in sealed data (policy.toml [decisions] media_hashes = {choice};" if sealed else None,
                         layout="B", media_hashes=choice)

    def test_a_fingerprint_inside_a_change_set_counts_and_one_in_an_unlocked_bundle_does_not(self):
        self.media("photo", f"{UNIT}/unlocked/human/m.yml")
        self.one("no check reads a file here", layout="B", media_hashes="a")  # and git ignores that folder
        self.paths.clear()
        self.write(f"{UNIT}/states/s/changes/c.yml",
                   f"ops:\n  - add: media\n    element: {{id: med-b, form: photo, sha256: '{'0' * 64}'}}\n")
        self.one("changes/c.yml:3: this file fingerprint", layout="B", media_hashes="a")

    def test_the_fictional_house_runs_with_the_recommended_answer_whatever_stands_beside_it(self):
        for name in ("example", "another"):
            self.media("photo", f"fixtures/{name}/spec/m.yml")
            self.assertEqual([p for p in self.check(media_hashes="c") if "fingerprint" in p],
                             ["fixtures/example/spec/m.yml:3: this file fingerprint belongs in sealed data (policy.toml [decisions] "
                              "media_hashes = a; docs/owner-decisions.md 1b)"], name)


class Furniture(Tree):
    """What plain files may say about furniture until the switch furnishing_detail is full."""

    def says(self, text, why):
        self.write(f"{UNIT}/spec/a.yml", text)
        for choice in ("open", "size", "full"):
            with self.subTest(text=text, choice=choice):
                self.one(None if choice == "full" else why, layout="B", furnishing_detail=choice)

    def test_form_size_and_place_pass(self):
        self.says("furnishings:\n  - {id: fur-desk-2, room: rm-a, form: desk, at: [0 m, 0 m], width: 1 m}\n", None)
        self.says("measurements:\n  - {id: ms-7, of: fur-desk.width}\nretired:\n  - {id: fur-desk-2}\n", None)

    def test_what_says_more_is_refused(self):
        for more in ("name: x", "notes: x", "x-a: 1", "finish: oak", "product: pd-a", "device: eq-1"):
            self.says(f"furnishings:\n  - {{id: fur-desk, form: desk, {more}}}\n", "a furnishing has a name, notes, finish")
        for text in ("furnishings:\n  - {id: fur-gun-cabinet, form: cabinet}\n", "furnishings:\n  - {id: fur-desk, form: bed}\n",
                     "retired:\n  - {id: fur-gun-safe, on: '2026-12-01'}\n"):
            self.says(text, "a furnishing id is fur-<form>")
        self.says("products:\n  - {id: pd-a, maker: x, model: y}\n", "a product names a maker and model")

    def test_a_change_set_cannot_add_detail_either(self):
        change = "operations:\n  - {op: set, id: fur-desk, expect: {}, to: {%s}}\n"
        self.says(change % "name: x", "a change names detail of a furnishing")
        self.says(change % "rotation: 90 deg", None)
        self.says((change % "name: x").replace("fur-desk", "rm-a"), None)
        self.says("operations:\n  - {op: remove, id: pd-a, expect: {}}\n", "a product names a maker and model")
        self.says("operations:\n  - {op: add, kind: furnishings, element: {id: fur-desk, form: desk, name: x}}\n", "a furnishing has a name")

    def test_records_about_a_piece_say_nothing_either(self):
        for text in ("measurements:\n  - {id: ms-1, of: fur-desk.width, notes: x}\n", "measurements:\n  - {id: ms-gun-safe, of: fur-desk.width}\n",
                     "media:\n  - {id: med-1, of: [rm-a, fur-desk], name: x}\n",
                     "measurements:\n  - {id: ms-gun-safe, of: rm-a.width}\n"  # a change makes it one about a piece
                     "operations:\n  - {op: set, id: ms-gun-safe, expect: {of: rm-a.width}, to: {of: fur-desk.width}}\n"):
            self.says(text, "a record about a furnishing takes no name")
        self.says("media:\n  - {id: med-1, of: [fur-desk]}\noperations:\n  - {op: set, id: med-1, expect: {}, to: {name: x}}\n",
                  "a change names detail of a furnishing")
        self.says("operations:\n  - {op: set, id: ms-1, expect: {of: fur-desk.width}, to: {of: fur-desk.depth}}\n", None)

    def test_the_forms_the_switch_knows_are_the_schema_forms(self):
        self.assertEqual(decisions.FORMS.split("|"), KINDS["furnishings"]["fields"]["form"]["enum"])
        self.assertEqual(decisions.RECOMMENDED["furnishing_detail"], "full")


class Inventory(Tree):
    def test_a_copy_that_does_not_load_is_refused(self):
        item = "items:\n  - {id: it-1, name: x}\n"
        for text, why in ((item, "a container or item belongs in sealed data only"), (item + "items: []\n", "duplicate key"),
                          (item + "---\n" + item, "expected a single document"), ("a: [\n", "while parsing")):
            for name in ("docs/copy.yml", "copy.YAML", "houses/copy.yml", "fixtures/copy.yml", "Houses/h/copy.yml"):
                with self.subTest(name=name, text=text):
                    self.paths.clear()
                    self.write(name, text)
                    found = [p for p in self.check(layout="B") if "no check reads a file here" not in p]
                    self.assertEqual([why in p for p in found], [True], found)

    def test_a_file_the_validator_reads_or_one_that_is_gone_is_not_reported_here(self):
        self.write(f"{UNIT}/spec/a.yml", "a: 1\na: 2\n")
        self.paths.add("docs/gone.yml")
        self.one(None, layout="B")


class Owners(Tree):
    def test_review_needs_both_owners_and_consent_guards_the_second(self):
        needs = "trust_review = A needs both owners on: *.recipients *.sealed-to"
        self.one(needs, trust_review="A")
        one = "".join(f"{p} @alpha-example\n" for p in decisions.REVIEWED)
        self.write(decisions.CODEOWNERS, one + "# /docs/ @beta-example\n")  # a comment names nobody
        self.one(needs, trust_review="A")
        both = decisions.codeowners("@alpha-example", "@beta-example")
        self.write(decisions.CODEOWNERS, both)
        self.one(None, trust_review="A", consent="A")
        self.one("names a second account, but consent is not recorded", trust_review="A", consent="B")
        self.write(decisions.CODEOWNERS, both.replace("/tools/ @alpha-example @beta-example", "/tools/ @alpha-example @alpha-example"))
        self.one("needs both owners on: /tools/ (make codeowners)", trust_review="A", consent="A")

    def test_a_comment_or_a_later_line_does_not_make_up_for_an_owner(self):
        both = decisions.codeowners("@alpha-example", "@beta-example")
        for text, word in ((both.replace("/trust/ @alpha-example @beta-example", "/trust/ @alpha-example # not @beta-example"), "on: /trust/ (make"),
                           (both.replace("/trust/ @alpha-example @beta-example", "/trust/ @alpha-example @Alpha-example"), "on: /trust/ (make"),
                           (both + "/trust/ @alpha-example\n", "on: /trust/ (make"), (both + "* @alpha-example\n", "on: *.recipients *.sealed-to"),
                           (both + "/docs/ # nobody\n", "on: *.recipients *.sealed-to"), ("* @alpha-example\n" + both, None)):
            self.write(decisions.CODEOWNERS, text)
            self.one(word, trust_review="A", consent="A")

    def test_bad_handles(self):
        for first, second, why in (("alpha", "@b", "GitHub handle"), ("@", "@b", "GitHub handle"), ("@a b", "@c", "GitHub handle"), ("@a", "@A", "two different")):
            with self.assertRaisesRegex(ValueError, why):
                decisions.codeowners(first, second)

    def test_the_address_of_a_commit(self):
        git(self.root, "init", "-q")
        for email, word in (("a@example.invalid", "not a GitHub noreply address"), ("1+A@users.noreply.GitHub.com", None),
                            ("a@users.noreply.github.com.example.invalid", "not a GitHub noreply address")):
            git(self.root, "config", "user.email", email)
            self.one(word, email="noreply")
            self.one(None, email="any")


class Switches(Tree):
    def test_unknown_names_and_values_are_problems(self):
        self.assertEqual(self.check(layout="A", colour="red"),
                         ["policy.toml [decisions] layout: one of open, B, C", "policy.toml [decisions]: unknown decision 'colour'"])

    def test_the_repository_leaves_every_decision_open_or_valid(self):
        chosen, found = decisions.load(policy.load(ROOT / "policy.toml"))
        self.assertEqual((found, set(chosen)), ([], set(decisions.SWITCHES)))

    def test_security_devices_are_sealed_kinds(self):
        for kind in ("cameras", "alarms", "safes", "locks"):
            self.assertTrue(KINDS[kind].get("sealed"), kind)
