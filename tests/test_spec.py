"""Units, how the files of a house are read (strict YAML, ids, references, sealed words), what may be tracked, and the whole check."""

import io
import shutil
import subprocess
import unittest
from fractions import Fraction
from unittest import mock

from support import ROOT, HouseCase

from tools.foundation import policy
from tools.house import __main__ as cli
from tools.house import query, spec, units

INCH = Fraction(254, 10000)


class Units(unittest.TestCase):
    def test_a_size_is_exact_in_si(self):
        for text, dim, si in (
                ("36 in", "length", 36 * INCH), ("1/2 in", "length", INCH / 2), ("3 1/2 in", "length", INCH * Fraction(7, 2)),
                ("-1/4 in", "length", -INCH / 4), ("12 ft 3 in", "length", 147 * INCH), ("12 ft 3 1/2 in", "length", INCH * Fraction(295, 2)),
                ("-1 ft 6 in", "length", -18 * INCH), ("0 ft 1/2 in", "length", INCH / 2), ("5 ft 11.5 in", "length", INCH * Fraction(143, 2)), ("1.5 m", "length", Fraction(3, 2))):
            self.assertEqual(units.to_si(text, dim), si, text)

    def test_each_unit_is_the_size_its_definition_says(self):
        si, pound = units.to_si, Fraction("0.45359237")
        defined = {
            "length": {"m": 1, "cm": si("10 mm"), "mm": si("1 m") / 1000, "in": si("25.4 mm"), "ft": si("12 in")},
            "area": {"m2": 1, "ft2": si("1 ft") ** 2},
            "volume": {"m3": 1, "L": Fraction(1, 1000), "gal": 231 * si("1 in") ** 3},
            "flow": {"L/min": si("1 L") / 60, "gpm": si("1 gal") / 60},
            "pressure": {"Pa": 1, "kPa": 1000, "MPa": 10**6, "GPa": 10**9, "bar": 100000, "psi": si("1 lbf") / si("1 in") ** 2,
                         "psf": si("1 lbf") / si("1 ft") ** 2},
            "force": {"N": 1, "kN": 1000, "lbf": pound * Fraction("9.80665")},
            "stiffness": {"kN/m": 1000, "kN/mm": 10**6, "lbf/in": si("1 lbf") / si("1 in")},
            "density": {"kg/m3": 1, "lb/ft3": pound / si("1 ft") ** 3},
            "speed": {"m/s": 1, "km/h": Fraction(1000, 3600), "mph": 5280 * si("1 ft") / 3600},
            "current": {"A": 1}, "voltage": {"V": 1}, "power": {"W": 1, "kW": 1000}, "apparent_power": {"VA": 1, "kVA": 1000}, "angle": {"deg": 1}}
        self.assertEqual({dim: {unit: si(f"1 {unit}") for unit, (its, _) in units.UNITS.items() if its == dim} for dim in units.DIMENSIONS}, defined)
        written = {its for its in units.DIMENSIONS.values() if its in units.UNITS}
        self.assertEqual(({si(f"1 {its}") for its in written}, set(units.DIMENSIONS.values()) - written), ({1}, {"m3/s", "N/m"}))

    def test_anything_else_is_refused(self):
        for bad in ("0.91", "3 furlongs", 5, "m 3", "1/0 in", "1/ in", "3 1 in", ".5 m", "2.4m", "1e-3 m", "- 3 m",
                    "1/2/3 in", "9" * 5000 + " m", "1/" + "9" * 5000 + " m", "1." + "9" * 5000 + " m"):
            with self.assertRaises(units.UnitError, msg=repr(bad)[:40]):
                units.parse(bad)
        for bad in ("12'3\"", "12ft", "12 ft 3in", "12 ft 3", "12.5 ft 3 in", "12 ft -3 in", "1 m 20 cm", '85"', "2,4 m", "85in"):  # the message says what to write, and not what was written
            with self.assertRaisesRegex(units.UnitError, f"^not a quantity: a text of {len(bad)} characters; write a number, a space and a unit"):
                units.parse(bad)
        for bad, why in (("3 7/2 in", "is below 1"), ("3 2/2 in", "is below 1"), ("12 ft 12 in", "fewer than 12"), ("12 ft 3 cm", "come inches"),
                         ("12 ft 3 ft", "come inches")):
            with self.assertRaisesRegex(units.UnitError, why, msg=bad):
                units.parse(bad)
        self.assertEqual(units.to_si("0." + "9" * 20 + " m"), 1 - Fraction(1, 10**20))
        with self.assertRaisesRegex(units.UnitError, "^too many digits: a text of 25 characters, and a size has at most 24$"):
            units.parse("0." + "9" * 21 + " m")
        with self.assertRaisesRegex(units.UnitError, "the value is a current, expected length"):
            units.parse("20 A", "length")

    def test_size_reads_a_field_of_an_element(self):
        item = {"width": "36 in", "area": "2 m2", "depth": "wide"}
        self.assertEqual((units.size(item, "width"), units.size(item, "area", "area"), units.size(item, "height")), (Fraction(9144, 10000), 2, None))
        for key in ("area", "depth"):
            with self.assertRaises(units.UnitError):
                units.size(item, key)

    def test_a_size_is_worked_out_once_and_a_mistake_is_told_every_time(self):
        with mock.patch.object(units, "parse", wraps=units.parse) as parsed:
            self.assertEqual([units.to_si("12345 mm", "length") for _ in range(3)], [Fraction(2469, 200)] * 3)
            self.assertEqual(parsed.call_count, 1)
            for bad in ("12345 mm", ["1 m"], 5, None):
                for _ in range(2):
                    with self.assertRaises(units.UnitError):
                        units.to_si(bad, "area")
        self.assertIs(spec.is_sealed_key("door_code", {"code"}), True)
        self.assertIs(spec.is_sealed_key("door_code", {"lat"}), False)  # another list of words is another answer


class Files(HouseCase):
    def put(self, name, text):
        (self.house / "spec" / name).write_text(text)

    def test_the_example_is_valid(self):
        self.fine()

    def test_only_true_and_false_are_booleans_and_dates_and_times_stay_text(self):
        self.put("x.yml", "a: no\nb: true\nc: 2026-12-15\nd: 1:30\ne: 007\nf: 7\ng: 1.5\nh: null\n")
        self.assertEqual(spec.load_yaml(self.house / "spec" / "x.yml"),
                         {"a": "no", "b": True, "c": "2026-12-15", "d": "1:30", "e": "007", "f": 7, "g": 1.5, "h": None})

    def test_a_file_read_again_is_new_and_as_it_stands_then(self):
        self.put("x.yml", "a: {b: [1]}\n")
        first = spec.load_yaml(self.house / "spec" / "x.yml")
        first["a"]["b"].append(2)
        again = spec.load_yaml(self.house / "spec" / "x.yml")
        self.assertEqual((again, again["a"].line), ({"a": {"b": [1]}}, 1))
        self.put("x.yml", "\na: {b: [3]}\n")
        again = spec.load_yaml(self.house / "spec" / "x.yml")
        self.assertEqual((again, again["a"].line), ({"a": {"b": [3]}}, 2))

    def test_what_is_not_strict_yaml_is_reported_with_its_line(self):
        for text, why in (("? [1]\n: 2\n", ":1: keys must be text"), ("a: 1\na: 2\n", ":2: duplicate key 'a'"),
                          ("rooms:\n  - &a {id: rm-b}\n  - *a\n", ":3: aliases are not allowed"), ("a: 1\nn: !!set {address: null}\n", ":2: an explicit tag"),
                          ("n: !!int abc\n", ":1: an explicit tag"), ("a: !<main-street> x\n", ":1: an explicit tag is not allowed"), ("a:\n\tb: 1\n", r":2: while scanning for the next token, found character '\t'"),
                          ("a: 1\nb\nc: 1\n", ":3: while scanning a simple key (line 2), could not find expected ':'"),
                          ("a: 1\nb: \"x\nc: 1\n", ":4: while scanning a quoted scalar (line 2), found unexpected end of stream"),
                          ("a: 1\n---\na: 1\n", ":2: expected a single document in the stream (line 1), but found another"),
                          ("a: 1\nb: \a\n", ":2: unacceptable character"),
                          ("", ": is empty"), ("- 1\n", ": needs schema_version: 1"),
                          ("schema_version: true\n", ": needs schema_version: 1"), ("schema_version: 1\nn: " + "[" * 2000 + "]" * 2000, "recursion")):
            with self.subTest(text=text[:30]):
                self.put("x.yml", text)
                self.one("spec/x.yml" + why if why.startswith(":") else why)
        (self.house / "spec" / "x.yml").write_bytes(b"a: 1\n\xff\xfe")
        self.one("x.yml:2: ", "codec can't decode")

    def test_a_file_that_cannot_be_read_hides_no_other_mistake_and_makes_none_up(self):
        self.edit("systems.yml", "circuit: cir-07", "circuit: cir-99")
        for old, new, why in (("zones:\n", "zones:\n\t- x\n", "found character"), ("schema_version: 1", "schema_version: 2", "needs schema_version: 1")):
            with self.subTest(new=new), self.edited("structure.yml", old, new):
                self.one("structure.yml:", why)  # and not that each room, wall and circuit in it is missing
                with self.edited("systems.yml", "circuit: cir-99", "circuit: 7"):
                    self.assertEqual(len(self.problems()), 2)
        self.one("dev-fridge.circuit", "no element 'cir-99'")
        self.edit("systems.yml", "circuit: cir-99", "circuit: cir-07")
        self.put("new.yml", "")
        self.edit("structure.yml", "offset: 1 m\n    width: 1.2 m", "offset: 30 m\n    width: 1.2 m")
        self.has("new.yml", "is empty")
        self.has("op-n-window")

    def test_every_yaml_file_is_read_whatever_the_case_of_its_suffix_and_no_other(self):
        self.put("notes.txt", "rooms: not a spec")
        self.fine()
        for name in ("x.yaml", "X.YML", "deep/x.yml"):
            (self.house / "spec" / name).parent.mkdir(exist_ok=True)
            self.put(name, "schema_version: 1\nrooms:\n  - {id: rm-q, level: lv-9}\n")
            self.has(name, "'lv-9'")

    def test_an_id_has_the_prefix_of_its_kind_and_is_used_once(self):
        for bad in ("rm-wall", "wall", "wall-", "Wall-n", "wall-n o", '"wall-n\\n"', "7", "null"):
            with self.subTest(id=bad), self.edited("structure.yml", "  - id: wall-n-01\n", f"  - id: {bad}\n"):
                self.has("structure.yml:", "walls element needs an id starting wall-")
        self.edit("structure.yml", "  - id: wall-n-01\n", "  - id: wall-x\n    level: lv-1\n  - id: wall-x\n")
        self.has("duplicate id 'wall-x' (also in ")

    def test_a_reference_names_an_element_of_the_right_kind(self):
        self.edit("systems.yml", "circuit: cir-07", "circuit: cir-99")
        self.has("dev-fridge.circuit", "no element 'cir-99'")
        self.edit("systems.yml", "room: rm-kitchen\n    load", "room: cir-07\n    load")
        self.has("dev-fridge.room", "'cir-07' is not a rm- id")

    def test_a_kind_is_known_and_holds_a_list(self):
        self.put("x.yml", "schema_version: 1\nroomz: []\nrooms: 7\nwalls: [7]\n")
        self.has("x.yml:2: unknown kind 'roomz'; kinds: buildings, ")
        self.has("x.yml:3: rooms must be a list")
        self.has("x.yml", "walls element 0 is not a mapping")

    def test_house_yml_names_the_house(self):
        path = self.house / "house.yml"
        good = path.read_text()
        for old, new, why in (("id: example", "id: other", "must equal the directory name 'example'"), ("id: example", "id: 7", "needs a lowercase slug id"),
                              ("uuid: d", "uuid: x", "needs a fixed `uuid`"), ("uuid: ", "x-uuid: ", "needs a fixed `uuid`"),
                              ("schema_version: 1", "schema_version: 2", "needs schema_version: 1"),
                              ("name: Example cottage", "name: [Example, cottage]", "house.name: must be text"),
                              ("name: Example cottage", "name: ' '", "house.name must not be empty"), ("name:", "nmae:", "did you mean 'name'?"),
                              ("name: Example cottage", "name: TODO", "house.name: placeholder TODO")):
            with self.subTest(new=new):
                self.assertIn(old, good)
                path.write_text(good.replace(old, new))
                self.one("house.yml:", why)
        for old, new in (("name:", "x-label: 7\nname:"), ("name: Example cottage\n", "")):
            path.write_text(good.replace(old, new))
            self.fine()
        path.write_text(good.replace("schema_version: 1", "schema_version: 2\nstreet_address: x"))
        self.assertIn("'street_address' belongs in sealed data only", "\n".join(self.problems()))
        path.write_text(good.replace("name:", "latitude: 1\nname:"))
        self.has("house.yml", "'latitude' belongs in sealed data only")
        path.write_text("[]\n")
        self.one("house.yml: needs schema_version: 1")

    def test_a_house_is_named_by_a_plain_id(self):
        for bad in ("../example", "fixtures/example", "/tmp", "a\\b", ".."):
            with self.assertRaisesRegex(query.QueryError, "must be a plain house id", msg=bad):
                query.find_house(ROOT, bad)


class SealedWords(HouseCase):
    def test_a_file_called_only_by_its_extension_is_read(self):
        (self.house / "spec" / ".yml").write_text("schema_version: 1\nrooms:\n  - {id: rm-h, level: lv-1, address: x}\n")
        (self.house / ".yaml").write_text("door_code: 1\n")
        self.has("spec/.yml", "sealed data only")
        self.has("example/.yaml", "sealed data only")

    def test_a_key_made_of_a_sealed_word_is_refused_at_any_depth(self):
        for key in ("address", "street_address", "homeaddress", "Address", "x-address", "zip", "x-zip", "my_zip", "housealarm", "door-code", "doorcode", "true-north", "truenorth",
                    "lats", "x-site-lats"):
            for value in (f"{key}: x", f"notes: {{{key}: x}}", f"x-tags: [{{{key}: 1}}]"):
                with self.subTest(value=value), self.edited("structure.yml", "    elevation: 0 m\n", f"    elevation: 0 m\n    {value}\n"):
                    self.has("structure.yml", repr(key.lower()), "belongs in sealed data only")

    def test_a_short_word_counts_only_as_a_whole_part(self):
        self.edit("structure.yml", "    elevation: 0 m\n", "    elevation: 0 m\n    x-flat: 1\n    x-zipper: 1\n")
        self.fine()

    def test_a_key_that_only_looks_like_ascii_is_refused(self):
        self.edit("structure.yml", "    elevation: 0 m\n", "    elevation: 0 m\n    ａddress: x\n")
        self.has("must be ASCII letters, digits, _ or -")

    def test_a_text_cut_at_its_comma_is_one_mistake_with_a_line_and_a_hint(self):
        for name, words in (("Drain, on the left", "a key must be ASCII letters, digits, _ or -, not a text of 11 characters"),
                            ("Drain, left", "slab-c: unknown field 'left'")):
            self.more("slabs", f"id: slab-c, level: lv-1, name: {name}")
            self.one(f"slabs-more.yml:3: {words}; a text with a comma needs quotes inside {{ }}")
        self.more("slabs", "id: slab-c, level: lv-1, name: 'Drain, on the left'")
        self.fine()

    def test_a_text_cut_at_its_number_sign_is_refused(self):
        for bad in ("Kitchen #2", "Kitchen #B", "colour #ff0000"):
            with self.subTest(bad=bad), self.edited("structure.yml", "name: Kitchen\n", f"name: {bad}\n"):
                self.one("structure.yml:", "what follows # is cut off: put the text in quotes, or a space after the # of a comment")
        for good in ("'Kitchen #2'", "'Kitchen' #2", "Kitchen#2", "Kitchen # 2nd of two", "Kitchen  #2 of two", "|\n      Kitchen #2"):
            with self.subTest(good=good), self.edited("structure.yml", "name: Kitchen\n", f"name: {good}\n"):
                self.fine()

    def test_every_plain_yaml_file_of_the_house_is_scanned(self):
        (self.house / "notes.yml").write_text("owner:\n  - door_code: 1\n")
        self.one("notes.yml", "'door_code'")


class Policy(unittest.TestCase):
    FILES = {"allow": ["*.md", "*.yml", "*.age", "*.py"], "deny": ["**/private/**", "**/build/**", "**/originals/**"], "max_mib": 1}

    def test_a_path_is_allowed_and_not_denied_at_any_depth_or_case(self):
        denied = ["private/a.yml", "x/private/a.yml", "houses/x/private/a/b.yml", "a/build/x/y.py", "Originals/2024/x.md"]
        found = policy.violations(["a.md", "houses/x/spec/a.yml", "d/data.age", "photo.jpg", *denied], self.FILES)
        self.assertEqual({p.split(":")[0]: "denied" in p for p in found}, {"photo.jpg": False, **dict.fromkeys(denied, True)})


class WholeCheck(HouseCase):
    """`make check` of a checkout that holds the fictional house."""

    def setUp(self):
        super().setUp()
        shutil.rmtree(self.house / "states")  # they take the longest
        shutil.rmtree(self.house / "studies")  # of those states
        self.root = self.checkout()
        subprocess.run(["git", "init", "-q", str(self.root)], check=True)

    def checked(self, only=None):
        subprocess.run(["git", "-C", str(self.root), "add", "-A", "-f"], check=True)
        return cli.check(self.root, only)

    def test_the_repository_and_the_fictional_house_pass(self):
        self.assertEqual(cli.check(ROOT), [])
        self.assertEqual(self.checked(), [])

    def test_check_masks_private_paths_in_all_diagnostics(self):
        (self.root / ".git/info/scan-words").write_text("Zyxwood Lane\n")
        path = self.root / "fixtures/example/spec/zyxwood-lane.yml"
        path.write_text("schema_version: 1\nrooms:\n  - {id: rm-test, level: lv-none}\n")
        self.assertNotIn("zyxwood", str(self.checked()).lower())
        with mock.patch.object(cli, "ROOT", self.root), mock.patch("sys.stderr", new_callable=io.StringIO) as err, \
                mock.patch.object(cli, "warnings", return_value=[f"{path}: warning"]):
            self.assertEqual(cli.run_check(mock.Mock(content_root=None, house=None)), 1)
        output = err.getvalue()
        self.assertIn("rm-test.level", output)
        self.assertIn("file name holds a private word", output)
        self.assertIn("warning", output)
        self.assertNotIn("zyxwood", output.lower())

    def test_check_masks_private_paths_in_exceptions(self):
        (self.root / ".git/info/scan-words").write_text("Zyxwood Lane\n")
        for stage in ("_problems", "warnings"):
            with self.subTest(stage), mock.patch.object(cli, "ROOT", self.root), mock.patch("sys.stderr", new_callable=io.StringIO) as err, \
                    mock.patch.object(cli, stage, side_effect=PermissionError("denied: fixtures/zyxwood-lane/states")):
                self.assertEqual(cli.main(["check"]), 1)
                self.assertIn("denied: fixtures/***/states", err.getvalue())
                self.assertNotIn("zyxwood", err.getvalue().lower())

    def test_missing_fixture_identity_cannot_skip_validation(self):
        fixture = self.root / "fixtures/example"
        (fixture / "spec/extra.yml").write_text("schema_version: 1\nfoo: TYPO\n")
        (fixture / "house.yml").unlink()
        self.assertIn("fixtures/example: needs a house.yml (exact name)", self.checked())

    def test_malformed_schema_tables_are_reported(self):
        kind = '[a]\nprefix = "a"\n'
        for body, why in (("common = []", "common must be a table"), ("[common]\nfields = []", "fields must be a table"),
                          (kind + "fields = []", "fields must be a table"),
                          (kind + 'required = [["name"]]', "required must list declared fields"),
                          (kind + 'required = [{name = "text"}]', "required must list declared fields"),
                          (kind + '[a.fields]\nr = {type = ["text"]}', "a.r: type must be"),
                          (kind + '[a.fields]\nr = {dim = ["length"]}', "a.r: unknown dimension"),
                          (kind + '[a.fields]\nr = {items = {fields = []}}', "a.r: fields must be a table")):
            with self.subTest(body):
                (self.root / "schemas/kinds.toml").write_text("kinds_version = 1\n" + body)
                self.assertTrue(any("schemas/kinds.toml:" in p and why in p for p in self.checked()))

    def test_every_part_of_it_has_its_say(self):
        structure = (self.root / "fixtures/example/spec/structure.yml").read_text()
        for name, text, why in (
                ("photo.jpg", "x", "photo.jpg: "),
                ("houses/first/notes.yml", "schema_version: 1\n", "houses/first: needs a house.yml"),
                ("houses/notes.yml", "alarm_code: 1\n", "houses/notes.yml: nothing from a real house goes into plain files"),
                ("fixtures/notes.YAML", "alarm_code: 1\n", "fixtures/notes.YAML: no check reads a file here"),
                ("houses/first/spec/a.yml", "schema_version: 1\nrooms: []\n", "nothing from a real house goes into plain files"),
                ("houses/first/house.yml", "schema_version: 1\nid: other\n", "must equal the directory name 'first'"),
                ("notes.md", "AGE-SECRET-" + "KEY-1" + "Q" * 58, "notes.md: holds an age secret key"),
                (".git/info/scan-words", "timber frame\n", "spec/structure.yml:64: a private word"),
                ("fixtures/example/spec/structure.yml", structure.replace("order: 1", "order: one"), "lv-1.order"),
                ("fixtures/example/states/x/state.yml", "schema_version: 1\n", "states/x/state.yml: missing key 'base'"),
                ("fixtures/example/inventory/inventory.yml", "schema_version: 1\nitems:\n- id: it-a2b3\n", "it-a2b3: missing required field 'name'"),
                ("schemas/kinds.toml", "kinds_version = 2\n", "schemas/kinds.toml: "), ("schemas/kinds.toml", "kinds_version = 1\n[a]\n", "prefix must be"),
                ("schemas/kinds.toml", 'kinds_version = 1\n[a]\nprefix = "a"\nfields = {door_code = {type = "text"}}\n', "a.door_code is a sealed word")):
            path = self.root / name
            before = path.read_text() if path.exists() else None
            with self.subTest(name=name, why=why):
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(text)
                found = self.checked()
                self.assertTrue(any(why in p for p in found), found)
            path.unlink() if before is None else path.write_text(before)
            shutil.rmtree(self.root / "houses", ignore_errors=True)

    def test_one_house_may_be_checked_alone(self):
        path, second = self.root / "fixtures/example/house.yml", self.root / "houses/second/house.yml"
        good = path.read_text()
        second.parent.mkdir(parents=True)
        second.write_text(good.replace("id: example", "id: second"))
        path.write_text(good.replace("id: example", "id: other"))
        wrong = [f"{path}: id 'other' must equal the directory name 'example'"]
        for only, found in ((None, wrong), ("", wrong), ("example", wrong), ("second", []), ("third", ["check --house: no such house"])):
            with self.subTest(only=only):
                self.assertEqual([p for p in self.checked(only) if "layout is undecided" not in p], found)
