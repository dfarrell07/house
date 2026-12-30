"""The docs say what is so: their links lead somewhere, the make targets they name exist, and the examples in docs/spec-*.md pass the
checks beside the example house."""

import os
import re
import shutil
import subprocess
import unittest

import yaml
from support import KINDS, ROOT, SEALED, HouseCase

from tools.foundation import policy
from tools.house import figures, query, spec, states, study_file, unmeasured

DOCS = {ROOT / name: (ROOT / name).read_text() for name in policy.tracked(ROOT) if re.fullmatch(r"(docs/)?[^/]+\.md", name)}
SPEC = {page.name: text for page, text in DOCS.items() if page.name.startswith("spec-")}
TEXT = "\n".join(SPEC.values())
YAML = re.findall(r"(?ms)^```ya?ml\n(.*?)^```$", TEXT)
OTHER = {"buildings", "retired", "changes", "operations", "checks", "assumptions", "loads"}  # what a block holds that is no example of a kind; each has a test below
UPSTAIRS = """\
schema_version: 1
levels:
  - {id: lv-2, building: bld-main, elevation: 2.7 m, order: 2}
rooms:
  - {id: rm-attic, level: lv-2, height: 4 m, outline: [[0 m, 0 m], [6 m, 0 m], [6 m, 4 m], [0 m, 4 m]]}
"""  # what the examples need and the example house has not


def blocks(key):
    """The YAML blocks that hold this key, as written."""
    return [text for text in YAML if key in yaml.safe_load(text)]


def commands(text):
    """What the code of a page, in blocks and in lines, tells one to `make`; `make a|b` is two."""
    code = "\n".join(m[1] or m[2] for m in re.finditer(r"(?ms)^```\w*\n(.*?)^```$|`([^`]+)`", text))
    return {name for names in re.findall(r"(?m)(?:^|[ $])make (?:-s )?([a-z-]+(?:\|\s*[a-z-]+)*)", code) for name in re.split(r"\|\s*", names)}


def anchors(text):
    """The names that GitHub gives the headings of a page."""
    return {re.sub(r"[^\w -]", "", heading.lower()).replace(" ", "-") for heading in re.findall(r"(?m)^#+ (.+)$", text)}


class Pages(unittest.TestCase):
    def test_a_link_leads_to_a_file_and_a_heading_of_it(self):
        for page, text in DOCS.items():
            for link in re.findall(r"\]\((?!https?:)([^)\s]+)\)", text):
                name, _, anchor = link.partition("#")
                target = (page.parent / name).resolve() if name else page
                self.assertTrue(target.exists(), f"{page.name}: {link}")
                self.assertTrue(not anchor or anchor in anchors(DOCS[target]), f"{page.name}: {link}")

    def test_the_code_names_a_heading_of_a_page(self):
        for path in (*(ROOT / "tools" / "house").glob("*.py"), ROOT / "schemas" / "kinds.toml"):
            for page, heading in re.findall(r'docs/([\w-]+\.md)(?:,? "?([A-Z][^")]+)[")])?', path.read_text()):
                self.assertIn(heading, ("", *re.findall(r"(?m)^#+ (.+)$", DOCS[ROOT / "docs" / page])), path.name)

    def test_what_a_first_edit_needs_stays_short(self):
        for page, most in (("spec-format.md", 4000), ("outputs.md", 5000)):
            self.assertLess(len(DOCS[ROOT / "docs" / page].split()), most, f"{page}: give a big part a page of its own")

    def test_a_make_target_exists(self):
        rules = {name for path in ("Makefile", "foundation.mk") for name in re.findall(r"(?m)^([a-z-]+):", (ROOT / path).read_text())}
        for page, text in DOCS.items():
            if page.name != "decisions.md":  # a log: it names what there was
                self.assertEqual(commands(text) - rules, set(), page.name)

    def test_make_passes_on_what_it_is_given(self):
        for given, passed in ((["show", "ID=office lights", "STATE=plan"], 'show --state plan "office lights"'), (["refs", "ID=a"], 'refs "a"'),
                              (["list", "KIND=rooms", "STATE=plan"], 'list --state plan "rooms"'),
                              (["unmeasured", "STATE=plan"], "unmeasured --state plan"), (["study", "STUDY=a", "ARGS=--json"], 'study --study "a" --json'),
                              (["wind", "LOW=45 m/s", "HIGH=60 m/s", "TERRAIN=sea"], 'wind --speed "45 m/s" "60 m/s" --terrain "sea"')):
            env = {key: value for key, value in os.environ.items() if key not in ("MAKEFLAGS", "HOUSE")}
            told = subprocess.run(["make", "-n", *given], cwd=ROOT, env=env, capture_output=True, text=True, check=True).stdout
            self.assertIn(f"-m tools.house {passed}", re.sub(" +", " ", told))

    def test_every_derived_value_in_the_docs_has_a_unit_and_no_other(self):
        table = re.search(r"(?ms)^\| Of a \| Derived \|\n(.*?)\n\n", DOCS[ROOT / "docs" / "outputs.md"])[1]
        named = {name for row in table.splitlines()[1:] for name in re.findall(r"`(\w+)`", row.split("|")[2].split("(")[0])}
        self.assertEqual(named - {"thickness"}, set(figures.UNIT))  # a field that a slab's volume waits for


class Examples(HouseCase):
    def drop(self, ids):
        """Take elements out of the example house."""
        for path in (self.house / "spec").iterdir():
            doc = query.plain(spec.load_yaml(path))
            for kind in doc.keys() & KINDS.keys():
                doc[kind] = [item for item in doc[kind] if item["id"] not in ids]
            path.write_text(yaml.safe_dump(doc))

    def test_an_example_of_a_kind_passes_the_checks(self):
        for text in YAML:
            doc = yaml.safe_load(text)
            if doc.keys() & OTHER:
                continue
            with self.subTest(text.splitlines()[0]):
                self.setUp()
                self.drop({item["id"] for items in doc.values() for item in items})
                (self.house / "spec" / "upstairs.yml").write_text(UPSTAIRS)
                (self.house / "spec" / "docs.yml").write_text("schema_version: 1\n" + text)
                self.fine()

    def test_the_first_house_is_whole(self):
        for path in self.house.iterdir():
            path.unlink() if path.name == "retired.yml" else shutil.rmtree(path) if path.is_dir() else None
        (self.house / "spec").mkdir()
        (self.house / "spec" / "house.yml").write_text(blocks("buildings")[0])
        self.fine()
        self.assertEqual(unmeasured.render(self.house, KINDS), "")
        self.assertLessEqual({"rm-kitchen", "wall-n", "op-window", "op-door", "fur-table"}, set(self.drawn()[1]))

    def test_the_example_of_a_state_holds(self):
        state = self.house / "states" / "kitchen-reno"
        (change,), (own, derived) = blocks("operations"), blocks("checks")
        (state / "changes" / "cs-kitchen-layout.yml").write_text(change + own)
        (state / "state.yml").write_text(blocks("changes")[0] + derived)
        self.assertEqual(states.validate_states(self.house, KINDS, SEALED), [])

    def test_the_example_of_a_study_is_that_of_the_example_house(self):
        (shown, weighed), path = blocks("assumptions"), self.house / "studies" / "deck-post.yml"
        self.assertEqual(yaml.safe_load(shown), yaml.safe_load(path.read_text()))
        for more in (weighed.removeprefix("assumptions:\n"), *(text + shown[shown.index("stiff_floors:"):] for text in blocks("loads")[-2:])):
            path.write_text(shown[:shown.index("loads:")] + more)
            self.assertEqual(study_file.validate_studies(self.house, KINDS, SEALED), [])

    def test_a_retired_id_is_written_as_shown(self):
        (self.house / "retired.yml").write_text(blocks("retired")[0])
        self.fine()

    def test_what_show_prints_is_what_it_prints(self):
        shown = re.findall(r"(?ms)^\$ make show ID=(\S+) HOUSE=example\n(.*?)^```$", TEXT)
        shown += re.findall(r"`make show ID=(\S+) HOUSE=example` ends with\s+`(.*?)`", TEXT)
        self.assertGreaterEqual(len(shown), 2)
        for eid, text in shown:
            self.assertTrue(query.show(self.house, KINDS, eid).endswith(text.strip()), eid)
