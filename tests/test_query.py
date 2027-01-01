"""The agent commands: show, refs, list and new (a stub that fails validation until it is filled in)."""

import resource
import shutil
import signal
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest import mock

from support import KINDS, ROOT, HouseCase

from tools.house import export, figures, query, spec


class Query(HouseCase):
    def test_show_names_what_it_cannot_read_and_says_the_rest(self):
        """A valve or a post with a mistake is not left out of an answer without a word."""
        for name, old, new, eid, line in (
                ("systems.yml", "    pipe: pipe-sink-cold\n", "    pipe: pipe-sink-colt\n", "eq-sink-kitchen", "vlv-sink-cold.pipe"),
                ("slabs.yml", "    at: [8 m, 7.77 m]\n    width: 90 mm\n", "    at: [8 m, 7.77 m]\n    width: 90\n", "beam-deck", "post-deck-2.width")):
            with self.subTest(line), self.edited(name, old, new):
                text = query.show(self.house, KINDS, eid).split("referenced by: ")[1].splitlines()[1:]
                self.assertEqual(text[0], f"{line} cannot be read: run `make check`")
                self.assertGreater(len(text), 2)

    def test_show_keeps_the_good_ids_beside_a_mistyped_one_and_names_an_id_written_twice(self):
        with self.edited("systems.yml", "    circuit: cir-07\n", "    circuit: cir-07\n    also_fed_by: [cir-12, cir-99]\n"):
            text = query.show(self.house, KINDS, "dev-fridge")
            self.assertIn("also_fed_by cannot be read", text)
            self.assertRegex(text.split("cannot be read")[1], "cir-12")
        self.more("circutis", "id: cir-55, panel: pnl-office")
        for bad in ("cir-12, cir-55, cir-99", "cir-12, cir-55"):
            with self.edited("systems.yml", "shares_neutral: [cir-12]", f"shares_neutral: [{bad}]"):
                text = query.show(self.house, KINDS, "dev-printer")
                self.assertIn("turn off at: cir-12", text)
                self.assertIn("left out, under a heading that is no kind: cir-55 (circutis)", text)
        self.more("devices", "id: dev-fridge, room: rm-kitchen, circuit: cir-12")
        self.assertIn("dev-fridge written more than once", query.show(self.house, KINDS, "dev-fridge"))

    def test_show_prints_the_element_and_what_points_at_it(self):
        out = query.show(self.house, KINDS, "cir-07")
        self.assertIn("systems.yml:3 (circuits)", out)
        self.assertIn("breaker: 20 A", out)
        self.assertIn("referenced by: dev-fridge.circuit", out)
        self.assertIn("referenced by: sys-kitchen-power.members[0]", query.show(self.house, KINDS, "dev-fridge"))
        self.assertIn("referenced by: nothing", query.show(self.house, KINDS, "sys-kitchen-power"))

    def test_show_gives_the_derived_values_of_the_export_and_no_other(self):
        for eid, values in export.build(self.house, KINDS)["derived"].items():
            line = query.show(self.house, KINDS, eid).split("referenced by: ")[1].splitlines()[1]
            self.assertEqual([part.split()[0] for part in line.removeprefix("derived: ").split(", ")], list(values), eid)
        self.assertNotIn("derived", query.show(self.house, KINDS, "dev-fridge"))

    def test_show_adds_feet_for_who_writes_feet(self):
        def derived(eid):
            return next(line for line in query.show(self.house, KINDS, eid).splitlines() if line.startswith("derived: "))

        self.assertEqual(derived("rm-kitchen"), "derived: area 12 m2 (129.2 ft2)")
        self.assertEqual(derived("wall-n-01"), "derived: length 4 m")
        self.edit("structure.yml", "  - id: wall-n-01\n", "  - id: wall-n-01\n    layers: [{material: drywall, thickness: 1/2 in}]\n")
        self.assertEqual(derived("wall-n-01"), "derived: length 4 m (13 ft 1.5 in)")
        self.assertEqual([figures._us("ridge", inches * 0.0254) for inches in (7.25, 11.97, 12, -30)],
                         [" (7.2 in)", " (1 ft 0 in)", " (1 ft 0 in)", " (-2 ft 6 in)"])

    def test_refs_cover_lists_and_single_fields(self):
        got = query.refs(self.house, KINDS, "rm-kitchen")
        self.assertEqual(got, [("dev-fridge", "room"), ("dev-pan-pump", "room"), ("eq-sink-kitchen", "room"), ("eq-water-heater", "room"),
                               ("med-kitchen-wall", "of[1]"),
                               ("vlv-main", "room"), ("vlv-sink-cold", "room"), ("vlv-sink-hot", "room"), ("wall-i-01", "bounds[0]"),
                               ("wall-i-03", "bounds[0]"), ("wall-n-01", "bounds[0]"), ("wall-w-02", "bounds[0]"), ("zn-kitchen-reno", "rooms[0]")])

    def test_refs_and_show_find_the_measurements_of_an_element(self):
        self.assertIn(("ms-wall-n-01-thickness", "of"), query.refs(self.house, KINDS, "wall-n-01"))
        self.assertIn("ms-wall-n-01-thickness.of", query.show(self.house, KINDS, "wall-n-01"))

    def test_refs_reach_nested_items(self):
        kinds = {**KINDS, "walls": {**KINDS["walls"], "fields": {
            **KINDS["walls"]["fields"], "finish": {"items": {"fields": {"room": {"ref": "rm"}}}}}}}
        p = self.house / "spec" / "structure.yml"
        p.write_text(p.read_text().replace("    height: 2.4 m", "    height: 2.4 m\n    finish: {room: rm-kitchen}"))
        self.assertIn(("wall-n-01", "finish.room"), query.refs(self.house, kinds, "rm-kitchen"))

    def test_unknown_element_and_kind_are_reported(self):
        for ask, name, why in ((query.show, "rm-none", "no element 'rm-none'"), (query.refs, "rm-none", "no element 'rm-none'"),
                               (query.listing, "nokind", "no kind 'nokind'; kinds: buildings, ")):
            with self.assertRaisesRegex(query.QueryError, why):
                ask(self.house, KINDS, name)

    def test_an_id_that_is_none_names_those_that_may_be_meant(self):
        self.edit("systems.yml", "  - id: dev-fridge\n", "  - id: dev-fridge\n    name: The Cold One\n")
        for asked, meant in (("Fridge", "dev-fridge (The Cold One)"), ("cold one", "dev-fridge (The Cold One)"),
                             ("dev-fidge", "dev-fridge (The Cold One), dev-printer"), ("living", "rm-living (Living room)")):
            for ask in (query.show, query.refs):
                with self.assertRaises(query.QueryError) as refused:
                    ask(self.house, KINDS, asked)
                self.assertEqual(str(refused.exception), f"no element {asked!r}; did you mean {meant}?")
        with self.assertRaisesRegex(query.QueryError, r"beam-deck \(Deck beam\), (.*, ){8}\.\.\.\?$"):
            query.show(self.house, KINDS, "a")
        with self.assertRaisesRegex(query.QueryError, "^no element 'zzzz'$"):
            query.show(self.house, KINDS, "zzzz")

    def test_list_by_kind_name_or_prefix(self):
        rooms = ["rm-bedroom\trooms\tBedroom", "rm-kitchen\trooms\tKitchen", "rm-living\trooms\tLiving room", "rm-office\trooms\tOffice"]
        self.assertEqual(query.listing(self.house, KINDS, "rooms"), rooms)
        self.assertEqual(query.listing(self.house, KINDS, "rm"), rooms)
        self.assertGreater(len(query.listing(self.house, KINDS)), 5)

    def test_find_house_by_name_or_only_one(self):
        self.assertEqual(query.find_house(ROOT, "example"), ROOT / "fixtures" / "example")
        for name, why in (("nope", "no house 'nope'"), ("../fixtures/example", "must be a plain house id")):
            with self.assertRaisesRegex(query.QueryError, why):
                query.find_house(ROOT, name)
        for number, name in enumerate(("one", "two")):
            (self.tmp / "houses" / name).mkdir(parents=True)
            (self.tmp / "houses" / name / "house.yml").write_text("")
            if number:
                with self.assertRaisesRegex(query.QueryError, r"name the house with --house \(one, two\)"):
                    query.find_house(self.tmp)
            else:
                self.assertEqual(query.find_house(self.tmp).name, "one")

    def test_a_file_that_does_not_load_is_named(self):
        (self.house / "spec" / "a.yml").write_text("rooms: [\n")
        with self.assertRaisesRegex(query.QueryError, "a.yml"):
            query.show(self.house, KINDS, "rm-kitchen")

    def test_new_stub_fails_validation_until_filled_in(self):
        path = query.new(self.house, KINDS, "rooms", "rm-den")
        self.assertEqual(path.name, "structure.yml")
        problems = self.problems()
        self.assertTrue(any("rm-den.level" in p and "TODO" in p for p in problems), problems)
        text = path.read_text()
        path.write_text(text.replace("level: TODO", "level: lv-1"))
        self.fine()
        self.assertEqual(text.count("\nrooms:\n"), 1)
        self.assertLess(text.index("rm-den"), text.index("walls:"))

    def test_new_list_and_nested_required_fields_get_list_placeholders(self):
        query.new(self.house, KINDS, "zones", "zn-attic")
        problems = self.problems()
        self.assertTrue(any("zn-attic.rooms[0]" in p and "TODO" in p for p in problems), problems)
        self.assertTrue(any("zn-attic.purpose" in p for p in problems), problems)

    def test_new_goes_to_the_file_that_holds_the_kind_whatever_its_suffix(self):
        (self.house / "spec" / "structure.yml").rename(self.house / "spec" / "rest.yaml")
        self.assertEqual(query.new(self.house, KINDS, "rooms", "rm-den").name, "rest.yaml")

    def test_new_kind_without_a_file_creates_one(self):
        (self.house / "spec" / "systems.yml").write_text("schema_version: 1\n")
        path = query.new(self.house, KINDS, "circuits", "cir-08")
        self.assertEqual(path.name, "circuits.yml")
        self.assertTrue(any("cir-08.breaker" in p for p in self.problems()))

    def test_new_starts_a_file_that_holds_only_comments(self):
        f = self.house / "spec" / "circuits.yml"
        (self.house / "spec" / "systems.yml").write_text("schema_version: 1\n")
        for text in ("# the panel in the hall", "# the panel in the hall\n\n", "---\n", ""):
            with self.subTest(text=text):
                f.write_text(text)
                self.assertEqual(query.new(self.house, KINDS, "circuits", "cir-08"), f)
                self.assertTrue(f.read_text().startswith(text))
                self.assertEqual(spec.load_yaml(f)["schema_version"], 1)
                self.assertTrue(any("cir-08.breaker" in p for p in self.problems()))

    def scaffold_into(self, text, kind="rooms", eid="rm-den"):
        f = self.house / "spec" / "structure.yml"
        f.write_text(text)
        query.new(self.house, KINDS, kind, eid)
        doc = spec.load_yaml(f)
        self.assertIn(eid, [e["id"] for e in doc[kind]])
        return f.read_text(), doc

    def test_new_copies_the_indent_of_existing_items(self):
        text, doc = self.scaffold_into("schema_version: 1\nrooms:\n- id: rm-a\n  level: lv-1\nwalls: []\n")
        self.assertIn("\n- id: rm-den\n  level: TODO\n", text)
        self.assertEqual(len(doc["rooms"]), 2)

    def test_new_leaves_a_comment_with_the_kind_that_follows(self):
        before, after = "schema_version: 1\nrooms:\n  - id: rm-a\n  # upstairs\n", "\n# outside\n\n# and in\nwalls: []\n"
        self.assertEqual(self.scaffold_into(before + after)[0], before + "  - id: rm-den\n    level: TODO\n" + after)

    def test_new_leaves_a_comment_with_the_element_it_ends(self):
        head = "schema_version: 1\nrooms:\n  - id: rm-a\n"
        for ours, after in (("#    height: 8 ft\n", "\n# outside\nwalls: []\n"), ("# height: 8 ft\n# to the beam\n", "walls: []\n"),
                            ("#height: 8 ft\n", "walls: []\n"), ("# to the beam\n", "\nwalls: []\n"), ("", "# outside\n#  and in\nwalls: []\n"),
                            ("\n# not yet built\n\n# - id: rm-b\n", "walls: []\n"), ("\n#   height: 8 ft\n", "\n# outside: brick\nwalls: []\n"),
                            ("#    height: 8 ft\n", ""), ("\n# the attic is still to come\n", "")):
            with self.subTest(ours=ours, after=after):
                self.assertEqual(self.scaffold_into(head + ours + after)[0], head + ours + "  - id: rm-den\n    level: TODO\n" + after)

    def test_new_handles_quoted_and_spaced_kind_keys_and_flow_lists(self):
        for head in ('"rooms":', "'rooms':", "rooms :", "rooms: []", "rooms: [ ]  # none yet"):
            text, doc = self.scaffold_into(f"schema_version: 1\n{head}\nwalls: []\n")
            self.assertEqual(text.count("rooms"), 1, head)
            self.assertEqual(doc, {"schema_version": 1, "rooms": [{"id": "rm-den", "level": "TODO"}], "walls": []}, head)

    def test_new_leaves_every_other_line_as_it_is(self):
        before = "schema_version: 1\nlevels:\n    - id: lv-1\nrooms:  # by floor\n  - id: rm-a\n\n# upstairs\n  - id: rm-b\n    level: lv-1\n"
        after = "\n\nwalls: []\n"
        self.assertEqual(self.scaffold_into(before + after)[0], before + "  - id: rm-den\n    level: TODO\n" + after)

    def test_concurrent_additions_both_survive(self):
        ready = threading.Barrier(2, timeout=1)
        replace = Path.replace

        def together(path, target):
            try:
                ready.wait()  # without the lock both writers have read the same file
            except threading.BrokenBarrierError:
                pass
            return replace(path, target)

        ids = ("rm-den", "rm-tower")
        with mock.patch.object(Path, "replace", together), ThreadPoolExecutor(2) as pool:
            list(pool.map(lambda eid: query.new(self.house, KINDS, "rooms", eid), ids))
        self.assertTrue(set(ids) <= query.index(self.house).keys())

    def test_new_preserves_spec_on_write_failure(self):
        path = self.house / "spec" / "structure.yml"
        path.chmod(0o640)
        before = path.read_bytes()
        limits = resource.getrlimit(resource.RLIMIT_FSIZE)
        handler = signal.signal(signal.SIGXFSZ, signal.SIG_IGN)
        try:
            resource.setrlimit(resource.RLIMIT_FSIZE, (256, limits[1]))
            with self.assertRaises(OSError):
                query.new(self.house, KINDS, "rooms", "rm-den")
        finally:
            resource.setrlimit(resource.RLIMIT_FSIZE, limits)
            signal.signal(signal.SIGXFSZ, handler)
        self.assertEqual(path.read_bytes(), before)
        query.new(self.house, KINDS, "rooms", "rm-den")
        self.assertEqual(path.stat().st_mode & 0o777, 0o640)

    def test_new_adds_its_own_lines_and_changes_no_other_byte(self):
        f, stub = self.house / "spec" / "structure.yml", "  - id: rm-den\n    level: TODO\n"
        for before, after in (('schema_version: 1\nrooms:\n  - id: rm-a\n    name: "a\u2028b\u0085c"\n', "walls: []\n"),
                              ("schema_version: 1\nrooms:\n  - id: rm-a\r\n    name: A\n", "\n\nwalls: []\r\n"),
                              ("schema_version: 1\nwalls:\n  - id: wall-a\n    notes: |+\n      x\n\n\nrooms:\n", "")):
            with self.subTest(before=before):
                f.write_bytes((before + after).encode())
                query.new(self.house, KINDS, "rooms", "rm-den")
                self.assertEqual(f.read_bytes().decode(), before + stub + after)
        for text, wanted in (("schema_version: 1\nrooms: [ ]  # by floor\nwalls: []\n", "schema_version: 1\nrooms:  # by floor\n" + stub + "walls: []\n"),
                             ("schema_version: 1\r\nrooms: []", ("schema_version: 1\nrooms:\n" + stub).replace("\n", "\r\n"))):
            f.write_bytes(text.encode())
            query.new(self.house, KINDS, "rooms", "rm-den")
            self.assertEqual(f.read_bytes().decode(), wanted)

    def test_new_refuses_when_another_element_would_change(self):
        f = self.house / "spec" / "structure.yml"
        for text in ("rooms:\n  - id: rm-a\n    notes: |+\n      x\n\n\nwalls: []\n", 'rooms:\n  - id: rm-a\n    notes: "x\n\n    y\nz"\n',
                     "rooms:\n  - id: rm-a\n    notes: |\n      x"):
            with self.subTest(text=text):
                f.write_text("schema_version: 1\n" + text)
                with self.assertRaisesRegex(query.QueryError, "add it by hand"):
                    query.new(self.house, KINDS, "rooms", "rm-den")
                self.assertEqual(f.read_text(), "schema_version: 1\n" + text)

    def test_new_refuses_and_leaves_the_file_alone_when_the_result_would_not_load(self):
        f = self.house / "spec" / "structure.yml"
        for text in ("schema_version: 1\nrooms: [{id: rm-a}]\n", "schema_version: 1\nrooms: x\n"):
            f.write_text(text)
            with self.assertRaisesRegex(query.QueryError, "add it by hand"):
                query.new(self.house, KINDS, "rooms", "rm-den")
            self.assertEqual(f.read_text(), text)

    def test_new_refuses_to_write_through_symlinks(self):
        outside = self.tmp / "outside"
        outside.mkdir()
        target = outside / "structure.yml"
        target.write_text("schema_version: 1\nrooms: []\n")
        f = self.house / "spec" / "structure.yml"
        f.unlink()
        f.symlink_to(target)
        with self.assertRaisesRegex(query.QueryError, "symlink"):
            query.new(self.house, KINDS, "rooms", "rm-den")
        self.assertEqual(target.read_text(), "schema_version: 1\nrooms: []\n")
        f.unlink()
        shutil.rmtree(self.house / "spec")
        (self.house / "spec").symlink_to(outside)
        with self.assertRaisesRegex(query.QueryError, "symlink"):
            query.new(self.house, KINDS, "rooms", "rm-den")
        self.assertEqual(target.read_text(), "schema_version: 1\nrooms: []\n")

    def test_new_does_not_write_outside_the_house(self):
        with self.assertRaisesRegex(query.QueryError, "is outside the house"):
            query._refuse_links(self.house, self.house / "spec" / ".." / ".." / "rooms.yml")

    def test_new_keeps_crlf_line_endings(self):
        f = self.house / "spec" / "structure.yml"
        f.write_bytes(f.read_bytes().replace(b"\n", b"\r\n"))
        query.new(self.house, KINDS, "rooms", "rm-den")
        data = f.read_bytes()
        self.assertEqual(data.count(b"\n"), data.count(b"\r\n"))
        self.assertIn(b"rm-den", data)

    def test_new_refuses_bad_ids_duplicates_retired_and_sealed_kinds(self):
        before = (self.house / "spec" / "structure.yml").read_text()
        for kind, eid, why in (*(("rooms", eid, "a rooms id looks like rm-<slug>") for eid in ("wall-x", "Rm-X", "rm", "rm-", "rm-a_b", "rm-a\n")),
                               ("rooms", "rm-kitchen", "already exists in"), ("devices", "dev-oven", "is retired"), ("cameras", "cam-x", "is sealed"),
                               ("nokind", "no-x", "no kind 'nokind'")):
            with self.assertRaisesRegex(query.QueryError, why, msg=eid):
                query.new(self.house, KINDS, kind, eid)
            self.assertEqual((self.house / "spec" / "structure.yml").read_text(), before)
