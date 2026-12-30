"""Inventory (tools/house/inventory.py): containment, the commands and the guards against a plain copy."""

import argparse
import datetime
import json
import os
import shutil
import threading
import unittest
from unittest import mock

from support import KINDS, HouseCase

from tools.house import decisions, inventory, spec


class InventoryCase(HouseCase):
    def setUp(self):
        super().setUp()
        # the copy made by HouseCase must sit under a folder called fixtures, as the plain inventory is allowed only there
        home = self.tmp / "fixtures" / "example"
        home.parent.mkdir(exist_ok=True)
        shutil.move(str(self.house), str(home))
        self.house = home
        parser = argparse.ArgumentParser()
        inventory.add_parser(parser.add_subparsers())
        self.parser = parser

    def inv(self, *argv):
        lines, code = inventory.run(self.house, KINDS, self.parser.parse_args(["inv", *argv]))
        return "\n".join(lines), code

    def out(self, *argv):
        return self.inv(*argv)[0]

    def refused(self, *argv):
        before = (self.house / "inventory" / "inventory.yml").read_text()
        with self.assertRaises(inventory.InventoryError) as caught:
            self.inv(*argv)
        self.assertEqual((self.house / "inventory" / "inventory.yml").read_text(), before)
        return str(caught.exception)

    def added(self, *argv):
        return self.out("add", *argv).split()[1]


class Reading(InventoryCase):
    def test_the_fictional_inventory_is_valid(self):
        text, code = self.inv("check")
        self.assertEqual(code, 0, text)
        self.assertIn("unplaced: it-w4n7", text)

    def test_the_tree_nests_from_the_room_down(self):
        lines = self.out("ls").splitlines()
        self.assertEqual([(len(line) - len(line.lstrip())) // 2 for line in lines], [0, 1, 2, 3, 4, 4, 3])
        self.assertTrue(lines[0].startswith("rm-office"))
        self.assertNotIn("fur-desk", "\n".join(lines))  # nothing is stored there

    def test_a_piece_whose_room_nobody_wrote_yet_still_shows_what_is_in_it(self):
        self.edit("structure.yml", "  - id: fur-shelving\n    room: rm-office\n", "  - id: fur-shelving\n")
        self.assertTrue(self.out("ls").startswith("fur-shelving"))

    def test_ls_one_holder_lists_its_contents_and_tree_goes_down(self):
        self.assertNotIn("it-h3m9", self.out("ls", "box-s2h4"))
        self.assertIn("box-k7q3", self.out("ls", "box-s2h4"))
        self.assertIn("it-h3m9", self.out("ls", "box-s2h4", "--tree"))

    def test_find_needs_every_word_and_says_where(self):
        found = self.out("find", "usb", "100")
        self.assertIn("it-u5c2", found)
        self.assertNotIn("it-h3m9", found)
        self.assertIn("in Electronics cabling < Middle shelf < Storage shelves < Office", found)
        self.assertEqual(self.out("find", "hdmi", "usb"), "nothing found")

    def test_a_loan_and_an_unplaced_thing_are_shown(self):
        self.assertIn("[lent to a neighbour since 2026-12-01]", self.out("where", "it-d8p6"))
        self.assertIn("nowhere (unplaced)", self.out("where", "it-w4n7"))
        self.out("mv", "box-s2h4", "--unplaced")
        self.assertEqual(self.out("where", "box-k7q3"), "box-k7q3  Electronics cabling   in Middle shelf (unplaced)")

    def test_an_inventory_with_nothing_in_it_says_so(self):
        (self.house / "inventory" / "inventory.yml").write_text("schema_version: 1\n")
        self.assertEqual((self.out("ls"), self.out("ls", "--unplaced")), ("nothing stored yet", "nothing is unplaced"))


class Changing(InventoryCase):
    def test_add_places_a_thing_under_a_new_short_id(self):
        eid = self.added("item", "Patch cable", "--in", "box-k7q3", "--count", "4", "--length", "3 m", "--tag", "network",
                         "--prop", "category=6a")
        self.assertRegex(eid, r"^it-[a-z2-9]{4}$")
        self.assertRegex(eid[3:], r"[0-9]")
        self.assertIn("Patch cable x4 (3 m, category=6a)", self.out("ls", "box-k7q3"))
        self.out("add", "item", "adapter", "--in", "box-k7q3", "--prop", "note=a=b")
        self.assertEqual(inventory.load(self.house)["items"][-1]["props"], [{"name": "note", "value": "a=b"}])
        self.assertEqual([line.split("  ")[-1] for line in self.out("ls", "box-k7q3").splitlines()],
                         ["Electronics cabling", "adapter x1 (note=a=b)", "HDMI cable x3 (2 m, HDMI / HDMI)",
                          "Patch cable x4 (3 m, category=6a)", "USB-C cable x2 (1 m, USB-C / USB-C, power=100 W)"])

    def test_a_new_id_is_free_and_has_a_digit(self):
        data = {"containers": [], "items": [{"id": "it-a2b3"}], "retired": ["it-a2b4"]}
        with mock.patch.object(inventory.secrets, "choice", side_effect="a2b3" "a2b4" "self" "a2b5"):
            self.assertEqual(inventory.new_id("it", data), "it-a2b5")

    def test_only_the_owner_may_read_what_is_saved(self):
        where = self.house / "inventory"
        shutil.rmtree(where)
        self.added("item", "Patch cable")
        self.assertEqual([p.stat().st_mode & 0o777 for p in (where, where / "inventory.yml")], [0o700, 0o600])

    def test_move_count_lend_and_return(self):
        self.out("mv", "it-w4n7", "--to", "box-k7q3")
        self.assertIn("in Electronics cabling", self.out("where", "it-w4n7"))
        self.out("mv", "it-w4n7", "--unplaced")
        self.assertIn("unplaced", self.out("where", "it-w4n7"))
        self.assertEqual(self.out("count", "it-h3m9", "-1"), "it-h3m9: 2")
        self.assertEqual(self.out("count", "it-h3m9", "+5"), "it-h3m9: 7")
        self.assertEqual(self.out("count", "it-h3m9", "0"), "it-h3m9: 0")
        self.assertEqual(self.out("count", "it-w4n7", "+1"), "it-w4n7: 2")  # one thing until somebody counts
        self.out("lend", "it-h3m9", "--to", "a friend")
        self.assertIn(f"[lent to a friend since {datetime.date.today()}]", self.out("where", "it-h3m9"))
        self.out("return", "it-h3m9")
        self.assertNotIn("lent", self.out("where", "it-h3m9"))

    def test_removing_a_box_keeps_what_was_in_it_and_retires_the_id(self):
        self.assertIn("2 thing(s) in it are now unplaced", self.out("rm", "box-k7q3"))
        self.assertIn("it-h3m9", self.out("ls", "--unplaced"))
        self.assertEqual(inventory.load(self.house)["retired"], ["box-k7q3"])
        self.assertEqual(self.inv("check")[1], 0)
        self.assertEqual(self.out("rm", "it-h3m9"), "removed it-h3m9")

    def test_removed_furniture_leaves_things_unplaced_not_lost(self):
        self.edit("structure.yml", "  - id: fur-shelving\n", "  - id: fur-shelving-2\n")
        self.assertEqual(self.inv("check")[1], 0)
        self.assertIn("it-h3m9", self.out("ls", "--unplaced"))

    def test_refused_changes_leave_the_file_alone(self):
        self.assertIn("loops back", self.refused("mv", "box-s2h4", "--to", "box-k7q3"))
        self.assertIn("is fixed", self.refused("add", "box", "Drawer", "--fixed", "--in", "box-k7q3"))
        self.assertIn("not a room", self.refused("mv", "it-w4n7", "--to", "it-h3m9"))
        for nowhere in ("rm-none", "box-none"):
            self.assertIn("not a room", self.refused("mv", "it-w4n7", "--to", nowhere))
        self.assertIn("would leave -1", self.refused("count", "it-u5c2", "-3"))
        for argv in (("box-k7q3", "2"), ("it-u5c2", "+n"), ("it-u5c2", "+"), ("it-u5c2", "1.5"), ("it-u5c2", "1000000")):
            self.assertIn("count takes an item id and a number such as 3, +2 or -1", self.refused("count", *argv))
        self.assertIn("no container or item", self.refused("rm", "it-none"))
        self.assertIn("no room, furniture or container 'box-none'", self.refused("ls", "box-none"))
        self.assertIn("outside min", self.refused("add", "item", "x", "--count", "-1"))
        self.assertIn("name=value", self.refused("add", "item", "x", "--prop", "power"))
        self.assertIn("length: not a quantity", self.refused("add", "item", "x", "--length", "2"))

    def test_the_saved_file_reads_back_the_same(self):
        before = inventory.load(self.house)
        inventory.save(self.house, before)
        self.assertEqual(inventory.load(self.house), before)

    def test_a_value_that_would_read_as_another_after_saving_is_not_saved(self):
        path = self.house / "inventory" / "inventory.yml"
        good = path.read_text()
        for odd in ("x-gap: 0.00001", 'notes: "a\\Nb"'):  # which the writer would put as 1.0e-05, a text to us, and with a space
            with self.subTest(odd=odd):
                path.write_text(good.replace("  name: HDMI cable\n", f"  name: HDMI cable\n  {odd}\n"))
                self.assertIn("not saved: a number or a text of it-h3m9 would read as another", self.refused("count", "it-u5c2", "5"))

    def test_a_hand_edit_that_breaks_the_schema_is_reported(self):
        path = self.house / "inventory" / "inventory.yml"
        good = path.read_text()
        for old, new, *words in (("count: 3", "count: three", "it-h3m9.count"), ("fixed: true", "fixed: maybe", "box-s2h4.fixed"),
                                 ("id: it-h3m9", "id: box-h3m9", "items element 0 needs an id starting it-"),
                                 ("id: it-h3m9", "id: it-u5c2", "duplicate id it-u5c2"), ("in: fur-shelving", "in: wall-n-01", "box-s2h4.in", "a container"),
                                 ("items:\n", "retired: [it-h3m9]\nitems:\n", "id it-h3m9 is retired and cannot be used again"),
                                 ("items:\n", "retired: [it-a2b3, {id: it-a2b4}]\nitems:\n", "retired element 1 must be")):
            with self.subTest(new=new):
                path.write_text(good.replace(old, new, 1))
                text, code = self.inv("check")
                self.assertEqual((code, text.count("\n")), (1, 1), text)  # one problem and the count
                for word in words:
                    self.assertIn(word, text)
                self.assertIn(words[0], self.refused("add", "item", "y"))
        for old, new, why in (("schema_version: 1\n", "", "needs schema_version: 1"), ("schema_version: 1", "schema_version: 2", "needs schema_version: 1"),
                              ("items:\n", "boxes: []\nitems:\n", "holds only"), ("items:\n", "retired: {a: b}\nitems:\n", "are lists")):
            with self.subTest(new=new):
                path.write_text(good.replace(old, new, 1))
                self.assertIn(why, self.refused("ls"))

    def test_control_characters_never_reach_the_terminal(self):
        for argv in (("add", "item", "bad\x1b[2Jname"), ("add", "item", "a\x85b"), ("add", "item", " "),
                     ("add", "item", "x", "--tag", "a\nb"), ("add", "item", "x", "--prop", "a=\x1b"), ("lend", "it-h3m9", "--to", "")):
            self.assertIn("printable", self.refused(*argv))
        path = self.house / "inventory" / "inventory.yml"
        path.write_text(path.read_text().replace("id: it-h3m9\n", "id: it-h3m9\n  notes: n\n  x-colour: \"red\\e[2J\"\n"))
        found = self.out("find", "x-colour", "red")
        self.assertIn("it-h3m9", found)
        self.assertNotIn("\x1b", found)

    def test_small_mistakes_are_said_not_done(self):
        self.assertIn("is not lent", self.refused("return", "it-h3m9"))
        self.assertEqual(self.out("mv", "it-w4n7", "it-w4n7", "--to", "box-k7q3"), "moved 1")

    def test_writers_at_the_same_time_lose_nothing(self):
        failed = []

        def add(number):
            try:
                self.inv("add", "item", f"race {number}")
            except Exception as e:  # noqa: BLE001 - reported by the assertion below
                failed.append(e)

        threads = [threading.Thread(target=add, args=(n,)) for n in range(12)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual(failed, [])
        self.assertEqual(sum(str(e.get("name", "")).startswith("race ") for e in inventory.load(self.house)["items"]), 12)

    def test_containment_has_no_depth_limit(self):
        data = inventory.load(self.house)
        parent = "box-k7q3"
        for number in range(1100):
            data["containers"].append({"id": f"box-z{number}", "name": "b", "in": parent})
            parent = f"box-z{number}"
        inventory.save(self.house, data)
        self.assertIn("box-z1099", self.out("ls"))

    def test_a_planned_state_shows_what_would_lose_its_place(self):
        folder = self.house / "states" / "no-shelving"
        (folder / "changes").mkdir(parents=True)
        (folder / "state.yml").write_text("schema_version: 1\nbase: as-built\nchanges: [cs-clear]\n")
        shelving = inventory.query.plain(inventory.query.index(self.house)["fur-shelving"][1])
        expect = {k: v for k, v in shelving.items() if k != "id"}
        operations = [{"op": "remove", "id": "fur-shelving", "expect": expect}]
        lamp = inventory.query.plain(inventory.query.index(self.house).get("fur-lamp", (None, {}))[1])
        self.assertTrue(lamp)
        (folder / "changes" / "cs-clear.yml").write_text(
            "schema_version: 1\nintent: Try the office without shelves.\nrationale: To see what moves.\noperations: "
            + json.dumps(operations) + "\n")
        self.assertNotIn("it-h3m9", self.out("ls", "--unplaced"))
        self.assertIn("it-h3m9", self.out("--state", "no-shelving", "ls", "--unplaced"))
        self.assertIn("(unplaced)", self.out("--state", "no-shelving", "where", "it-h3m9"))
        self.assertIn("a state is a plan", self.refused("--state", "no-shelving", "add", "item", "x"))


class Guards(InventoryCase):
    def test_a_real_house_has_no_plain_inventory(self):
        real = self.tmp / "houses" / "first"
        real.mkdir(parents=True)
        with self.assertRaisesRegex(inventory.InventoryError, "only ever sealed"):
            inventory.folder(real)

    def test_nothing_is_read_or_written_through_a_link(self):
        real = self.tmp / "houses" / "first"
        (real / "unlocked" / "inventory").mkdir(parents=True)
        (real / "unlocked" / "inventory" / "inventory.yml").write_text("schema_version: 1\n")
        with mock.patch.dict(os.environ, clear=True), mock.patch.object(inventory.seal, "agents_running", return_value=[]):
            for house, names in ((self.house, ("inventory/inventory.yml", "inventory")),
                                 (real, ("unlocked/inventory/inventory.yml", "unlocked/inventory", "unlocked"))):
                inventory.load(house)
                for name in names:
                    path, aside = house / name, self.tmp / "aside"
                    path.rename(aside)
                    path.symlink_to(aside)
                    with self.subTest(house=house.name, name=name), self.assertRaisesRegex(inventory.InventoryError, "must not be a symlink"):
                        inventory.load(house)
                    path.unlink()
                    aside.rename(path)

    def test_a_linked_or_renamed_folder_does_not_pass_as_fiction(self):
        real = self.tmp / "houses" / "first"
        (real / "unlocked" / "inventory").mkdir(parents=True)
        other = self.tmp / "other" / "fixtures"
        other.parent.mkdir()
        other.symlink_to(real)
        with mock.patch.dict(os.environ, {"CLAUDECODE": "1"}):
            for house in (other / "unlocked", self.tmp / "fixtures" / "unlocked"):
                (real / "unlocked" / "unlocked" / "inventory").mkdir(parents=True, exist_ok=True)
                house.mkdir(parents=True, exist_ok=True)
                (house / "unlocked" / "inventory").mkdir(parents=True, exist_ok=True)
                with self.assertRaisesRegex(inventory.InventoryError, "agent session"):
                    inventory.load(house)

    def test_a_real_house_is_closed_to_agent_sessions(self):
        real = self.tmp / "houses" / "first"
        (real / "unlocked" / "inventory").mkdir(parents=True)
        with mock.patch.dict(os.environ, {"CLAUDECODE": "1"}):
            with self.assertRaisesRegex(inventory.InventoryError, "agent session"):
                inventory.load(real)
        with mock.patch.dict(os.environ, clear=True):
            with mock.patch.object(inventory.seal, "agents_running", return_value=["codex"]):
                with self.assertRaisesRegex(inventory.InventoryError, "agent programs"):
                    inventory.load(real)
            with mock.patch.object(inventory.seal, "agents_running", side_effect=inventory.seal.SealError("no process list")):
                with self.assertRaisesRegex(inventory.InventoryError, "no process list"):
                    inventory.load(real)
            with mock.patch.object(inventory.seal, "agents_running", return_value=[]):
                self.assertEqual(inventory.load(real), {"containers": [], "items": [], "retired": []})

    def test_plain_copies_outside_the_fictional_folder_are_refused(self):
        def check(path, text="schema_version: 1\n"):
            target = self.tmp / path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(text)
            return decisions.inventory_problems(self.tmp, "houses", [path])

        self.assertEqual(check("fixtures/example/inventory/inventory.yml", "items:\n  - {id: it-a2bc}\n"), [])
        self.assertEqual(check("houses/first/sealed/inventory.age", "not yaml"), [])
        for path in ("docs/boxes.yml", "storage.yml", "fixtures/example/inventory/real.yml"):
            self.assertEqual(len(check(path, "items:\n  - {id: it-a2bc}\n")), 1, path)
        for path in ("houses/first/inventory/a.yml", "houses/first/inventory.yml", "houses/first/inventory/list.md",
                     "fixtures/other/inventory/inventory.yml"):
            self.assertEqual(len(check(path)), 1, path)
        for path in ("houses/first/notes.yml", "fixtures/example/spec/extra.yml"):
            self.assertEqual(len(check(path, "stuff:\n  - {id: box-a2bc}\n")), 1, path)

    def test_plain_spec_cannot_hold_or_name_a_container(self):
        self.edit("structure.yml", "zones:\n", "items:\n  - {id: it-a2bc, name: x}\nzones:\n")
        self.has("is sealed")

    def test_the_command_reports_errors_without_a_traceback(self):
        code, out, err = self.command("inv", action="where", id="it-none")
        self.assertEqual((code, out), (1, ""))
        self.assertIn("no container or item", err)

    def test_inventory_kinds_stay_sealed(self):
        for kind in inventory.KINDS:
            self.assertTrue(KINDS[kind]["sealed"], kind)
        self.assertEqual(spec.validate_kinds(KINDS), [])


if __name__ == "__main__":
    unittest.main()
