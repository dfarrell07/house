"""The owner-decision switches (tools/house/decisions.py), tried on fictional houses with made-up handles."""

import tempfile
import unittest
from pathlib import Path
from unittest import mock

from tools.house import decisions, spec

REPO = Path(__file__).resolve().parents[1]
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


class Layout(Tree):
    def test_undecided_and_c_allow_only_the_identity(self):
        self.write(f"{UNIT}/house.yml", "id: h\n")
        self.write(f"{UNIT}/spec/empty.yml", "schema_version: 1\n")
        self.write(f"{UNIT}/sealed/human.sealed-to", f"{'0' * 64} {'1' * 64}\n")
        self.write(f"{UNIT}/retired.yml", "schema_version: 1\nretired: []\n")
        self.assertEqual(self.check(), [])
        self.write(f"{UNIT}/spec/rooms.yml", "schema_version: 1\nrooms:\n  - {id: rm-a, level: lv-1}\n")
        self.write(f"{UNIT}/notes.md", "a note\n")
        for chosen in ({}, {"layout": "C"}):
            found = self.check(**chosen)
            self.assertEqual([p.split(":")[0] for p in found], [f"{UNIT}/notes.md", f"{UNIT}/spec/rooms.yml"], chosen)
        self.assertEqual(self.check(layout="B"), [])

    def test_nothing_slips_past_as_identity(self):
        for name, text in ((f"{UNIT}/house.yml", "id: h\nnotes: four metres by three\n"),
                           (f"{UNIT}/spec/r.yml", "schema_version: 1\n# rooms: a kitchen\n"),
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
                           (f"{UNIT}/sealed/human.sealed-to", "a note\n"),
                           (f"{UNIT}/sealed/human.recipients", "# the safe is in the closet\n")):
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
        for name, text in ((f"{UNIT}/sealed/inventory.sealed-to", f"{'0' * 64} {'1' * 64}\n"),
                           (f"{UNIT}/sealed/inventory.recipients", "# alpha primary\n")):
            self.write(name, text)
        for bundles, refused in ((("human", "agent"), 2), (("human", "agent", "inventory"), 0)):
            with mock.patch.object(decisions.seal, "BUNDLES", bundles):
                self.assertEqual(len(self.check(layout="B")), refused, bundles)

    def test_another_house_under_fixtures_is_refused(self):
        self.write("fixtures/mine/house.yml", "id: mine\n")
        self.assertIn("only the fictional", self.check()[0])

    def test_malformed_input_is_a_problem_not_a_crash(self):
        self.assertIn("must be a table", decisions.problems(self.root, self.root, {"decisions": "x"}, set())[0])


class Media(Tree):
    def media(self, form, where=f"{UNIT}/spec/m.yml"):
        self.write(where, f"schema_version: 1\nmedia:\n  - {{id: med-a, form: {form}, sha256: '{'0' * 64}', taken: 2026-01-01}}\n")

    def test_each_choice(self):
        expected = {("open", "invoice"): 1, ("b", "invoice"): 1, ("a", "invoice"): 0, ("a", "manual"): 0, ("a", "photo"): 1,
                    ("a", "permit"): 1, ("c", "permit"): 0}
        for (choice, form), count in expected.items():
            with self.subTest(choice=choice, form=form):
                self.media(form)
                self.assertEqual(len(self.check(layout="B", media_hashes=choice)), count)

    def test_a_fingerprint_inside_a_change_set_counts(self):
        self.write(f"{UNIT}/states/s/changes/c.yml",
                   f"ops:\n  - add: media\n    element: {{id: med-b, form: photo, sha256: '{'0' * 64}'}}\n")
        self.assertEqual(len(self.check(layout="B", media_hashes="a")), 1)

    def test_the_fictional_house_runs_with_the_recommended_answer_whatever_stands_beside_it(self):
        for name in ("example", "another"):
            self.media("photo", f"fixtures/{name}/spec/m.yml")
            self.assertEqual([p for p in self.check(media_hashes="c") if "fingerprint" in p],
                             ["fixtures/example/spec/m.yml:3: this file fingerprint belongs in sealed data (policy.toml [decisions] "
                              "media_hashes = a; docs/owner-decisions.md 1b)"], name)


class Owners(Tree):
    def test_review_needs_both_owners_and_consent_guards_the_second(self):
        self.assertEqual(len(self.check(trust_review="A")), 1)
        self.write(decisions.CODEOWNERS, decisions.codeowners("@alpha-example", "@beta-example"))
        self.assertEqual(self.check(trust_review="A", consent="A"), [])
        found = self.check(trust_review="A", consent="B")
        self.assertEqual(len(found), 1)
        self.assertIn("consent", found[0])

    def test_one_owner_is_not_review(self):
        self.write(decisions.CODEOWNERS, "".join(f"{p} @alpha-example\n" for p in decisions.REVIEWED))
        self.assertEqual(len(self.check(trust_review="A")), 1)

    def test_bad_handles(self):
        for pair in (("alpha", "@b"), ("@a", "@A"), ("@a b", "@c")):
            with self.assertRaises(ValueError):
                decisions.codeowners(*pair)


class Switches(Tree):
    def test_unknown_names_and_values_are_problems(self):
        self.assertEqual(len(self.check(layout="A", colour="red")), 2)

    def test_the_repository_leaves_every_decision_open_or_valid(self):
        chosen, found = decisions.load(spec_policy())
        self.assertEqual(found, [])
        self.assertEqual(set(chosen), set(decisions.SWITCHES))


def spec_policy():
    import tomllib
    return tomllib.loads((REPO / "policy.toml").read_text())


class SealedKinds(unittest.TestCase):
    def test_security_devices_are_sealed_kinds(self):
        kinds = spec.load_kinds(REPO / "schemas" / "kinds.toml")
        for kind in ("cameras", "alarms", "safes", "locks"):
            self.assertTrue(kinds[kind].get("sealed"), kind)


if __name__ == "__main__":
    unittest.main()
