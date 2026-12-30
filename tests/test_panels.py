"""The breaker directory: which slot a breaker is in, what feeds a panel, what to turn off before work, and what is refused."""

import unittest

from support import KINDS, HouseCase

from tools.house import export, query


class PanelCase(HouseCase):
    """The example house: cir-07 in slot 1 of pnl-main, whose slots 2 and 4 feed pnl-office."""

    def circuits(self, *items):
        """More circuits, on pnl-main unless they say otherwise."""
        self.more("circuits", *(f"{i}, breaker: 15 A, voltage: 120 V" + ("" if "panel:" in i else ", panel: pnl-main") for i in items))

    def office(self, old, new):
        self.edit("systems.yml", old, new)

    def shown(self, eid):
        return query.show(self.house, KINDS, eid).split("referenced by: ")[1].splitlines()[1:]


class Checks(PanelCase):
    def test_a_slot_holds_one_breaker_or_the_two_of_a_tandem(self):
        for one, two, clash in (("7", "7", True), ("7a", "7b", False), ("7a", "7a", True), ("7a", "7", True), ("7", "7b", True),
                                ("7], status: demolish", "7], status: new", False), ("7], status: demolish", "7", True), ("7], status: new", "7", True),
                                ("7a], status: demolish", "7a], status: new", False)):
            with self.subTest(one=one, two=two):
                self.circuits(*(f"id: cir-{n}, slots: [{n}, {slot}" + "]" * ("]" not in slot) for n, slot in ((20, one), (21, two))))
                self.one("circuits-more.yml:4", "cir-21 and cir-20 are both in slot 7 of pnl-main") if clash else self.fine()

    def test_a_quad_holds_two_single_breakers_and_a_two_pole_one_between_them(self):
        quad = ("id: cir-20, slots: [7a]", "id: cir-21, slots: [7b, 9a], poles: 2", "id: cir-22, slots: [9b]")
        self.office("spaces: 20", "spaces: 7")
        self.circuits(*quad)
        self.fine()  # 3 and the 4 of the quad
        self.assertEqual(self.shown("pnl-main")[-4:], [f"{where}: 15 A, {eid}, nothing written about what it feeds" for where, eid in (
            ("slot 7a", "cir-20"), ("slots 7b, 9a", "cir-21"), ("slot 9b", "cir-22"))] + ["nothing written about slots 3, 5 to 6, 8"])
        self.circuits(*quad, "id: cir-23, slots: [9a]")
        self.assertIn("cir-23 and cir-21 are both in slot 9 of pnl-main: correct one, or name its halves, `9a` and `9b`", self.has("cir-23"))

    def test_a_breaker_that_meets_another_in_two_slots_is_reported_once(self):
        self.circuits("id: cir-20, slots: [7, 9]", "id: cir-21, slots: [7, 9]", "id: cir-22, slots: [7], panel: pnl-office")
        self.one("cir-21 and cir-20 are both in slot 7 of pnl-main")

    def test_a_breaker_takes_a_slot_for_each_pole(self):
        for fields, *words in (("slots: [7, 9], poles: 2",), ("slots: [7, 9]",), ("poles: 3",), ("slots: [7], poles: 4",),
                               ("slots: [7, 9], poles: 3", "cir-20.slots names 2 but its `poles` is 3: name one for each pole, or the only one printed"),
                               ("slots: [7, 7]", "cir-20.slots names a slot twice"), ("slots: [7, 7b]", "cir-20.slots names a slot twice")):
            with self.subTest(fields):
                self.circuits(f"id: cir-20, {fields}")
                self.one(*words) if words else self.fine()

    def test_slots_count_against_the_spaces(self):
        self.office("spaces: 20", "spaces: 4")
        self.circuits("id: cir-20, slots: [7, 9]")
        self.one("pnl-main has 4 spaces but its circuits take 5")
        self.circuits("id: cir-20, slots: [7], poles: 3")  # the only number printed on it
        self.one("pnl-main has 4 spaces but its circuits take 6")

    def test_only_a_spare_has_nothing_on_it(self):
        self.more("devices", "id: dev-saw, room: rm-office, circuit: cir-20")
        for traced in ("all", "some", "none"):  # nobody followed the wires, but the label says so
            self.circuits(f"id: cir-20, traced: {traced}")
            self.fine()
        self.circuits("id: cir-20", "id: cir-21, traced: spare")
        self.more("devices", "id: dev-saw, room: rm-office, circuit: cir-20, also_fed_by: [cir-21]")
        self.one("cir-21.traced is `spare`", "dev-saw is on it")
        self.more("devices", "id: dev-saw, room: rm-office, circuit: cir-20")
        self.circuits("id: cir-20, traced: spare")
        self.one("circuits-more.yml:3", "cir-20.traced is `spare`, so it feeds nothing, but dev-saw is on it")
        self.more("devices", "id: dev-saw, room: rm-office, circuit: cir-20, status: demolish")
        self.fine()  # it will be a spare
        self.office("slots: [2, 4]}", "slots: [2, 4], traced: spare}")
        self.one("cir-office.traced is `spare`", "pnl-office is on it")

    def test_a_neutral_is_shared_with_others(self):
        for others, *words in (("cir-07",), ("cir-07, cir-12",), ("cir-07, cir-20", "names itself")):
            with self.subTest(others):
                self.circuits(f"id: cir-20, shares_neutral: [{others}]")
                self.one("cir-20.shares_neutral", *words) if words else self.fine()

    def test_what_else_feeds_a_device_or_a_panel(self):
        self.more("panels", "id: pnl-deep, main: 30 A, voltage: 240 V, fed_from: pnl-office")
        self.circuits("id: cir-20, panel: pnl-deep")
        for others, *words in (("cir-07",), ("pnl-main",), ("eq-water-heater",), ("dev-printer, cir-07",), ("cir-office", "names cir-office, which `fed_from` names already"),
                               ("rm-office", "'rm-office' is not a cir-, dev-, eq- or pnl- id"),
                               *((e, f"{e} is itself fed by pnl-office: name the generator or battery behind it") for e in ("cir-12", "cir-20", "pnl-deep", "pnl-office"))):
            with self.subTest(others):
                with self.edited("systems.yml", "fed_from: cir-office", f"fed_from: cir-office, also_fed_by: [{others}]"):
                    self.one("systems.yml:19: pnl-office.also_fed_by", *words) if words else self.fine()
        self.office("circuit: cir-12}", "circuit: cir-12, also_fed_by: [cir-12]}")
        self.one("dev-printer.also_fed_by names cir-12, which `circuit` names already")
        self.office("also_fed_by: [cir-12]}", "also_fed_by: [cir-13, cir-07]}")
        self.fine()

    def test_a_panel_is_fed_by_a_panel_or_a_circuit(self):
        self.office("fed_from: cir-office", "fed_from: pnl-main")
        self.fine()
        self.office("room: rm-office, fed_from: pnl-main", "room: rm-office, fed_from: dev-printer")
        self.one("pnl-office.fed_from: 'dev-printer' is not a cir- or pnl- id")

    def test_a_circle_through_circuits_and_panels_is_reported_once(self):
        self.office("fed_from: cir-office", "fed_from: cir-13")
        self.one("cir-13.panel loops back through cir-13 -> pnl-office -> cir-13")
        self.assertTrue(self.shown("dev-printer"))
        self.office("fed_from: cir-13", "fed_from: cir-office")
        self.office("    main: 100 A\n", "    main: 100 A\n    fed_from: cir-12\n")
        self.one("loops back through cir-12 -> pnl-office -> cir-office -> pnl-main -> cir-12")
        export.build(self.house, KINDS)

    def test_a_malformed_field_is_reported_once_and_shown(self):
        self.more("devices", "id: dev-saw, room: rm-office, circuit: cir-20")
        for field in ("slots: 7", "slots: [0]", "slots: [201]", "slots: [1, true]", "slots: [[1]]", "slots: {a: 1}", "slots: [7c]", "slots: [0a]", "slots: ['7']", "poles: 9",
                      "traced: spares", "traced: [spare]", "status: gone, traced: spare", "shares_neutral: cir-07", "shares_neutral: [pnl-main]",
                      "shares_neutral: [cir-07, cir-99]", "shares_neutral: [[cir-07]]", "panel: [pnl-main]", "panel: cir-07", "level: [x]", "slot: [1]"):  # the last two are no fields
            with self.subTest(field):
                self.circuits(f"id: cir-20, {field}" + ("" if "slots" in field else ", slots: [1]" if "poles" in field else ""))
                found = self.problems()
                self.assertEqual([p for p in found if "cir-20" not in p or "stopped" in p], [])
                self.assertEqual(len(found), 1 + ("poles" in field), found)  # and slot 1 is taken
                for eid in ("cir-20", "dev-saw", "pnl-main", "dev-fridge"):  # whatever it was to say may be about any of them
                    self.assertEqual(self.shown(eid)[0], f"cir-20.{field.split(':')[0]} cannot be read: run `make check`")
        self.circuits("id: cir-20")
        for field in ("fed_from: 7", "fed_from: [cir-07]", "fed_from: cir-99", "fed_from: pnl-x, spaces: 1000000000000", "spaces: [3]", "name: [x]",
                      "also_fed_by: cir-07", "also_fed_by: [cir-99]", "also_fed_by: [rm-office]"):
            with self.subTest(field):
                self.more("panels", f"id: pnl-x, main: 40 A, voltage: 240 V, {field}")
                self.one("pnl-x")
                self.shown("pnl-x")


class Load(PanelCase):
    def loads(self, *ids):
        self.fine()
        derived = export.build(self.house, KINDS)["derived"]
        return [derived[e]["load"]["si"] for e in ids]

    def test_a_feeder_carries_its_panel_and_the_main_panel_all_of_it_once(self):
        self.more("devices", "id: dev-heater, room: rm-office, circuit: cir-13, load: 1 kW", "id: dev-saw, room: rm-office, circuit: cir-20, load: 2 kW")
        self.more("panels", "id: pnl-deep, main: 30 A, voltage: 240 V, fed_from: cir-14")
        self.office("slots: [4], traced: spare", "slots: [4]")
        self.circuits("id: cir-20, panel: pnl-deep")
        self.assertEqual(self.loads("cir-13", "cir-20", "cir-14", "pnl-office", "cir-office", "pnl-main"), [1000, 2000, 2000, 3000, 3000, 3700])

    def test_a_long_chain_of_panels(self):
        self.more("panels", *(f"id: pnl-{n}, main: 30 A, voltage: 240 V, fed_from: cir-{n}" for n in range(100, 1600)))
        self.circuits(*(f"id: cir-{n}, slots: [1a], panel: {f'pnl-{n - 1}' if n > 100 else 'pnl-office'}" for n in range(100, 1600)))
        self.office("panel: pnl-office, breaker: 15 A, voltage: 120 V, slots: [1]", "panel: pnl-office, breaker: 15 A, voltage: 120 V, slots: [1b]")
        self.fine()
        self.assertEqual(len(self.shown("cir-1599")), 1501)


class Show(PanelCase):
    def test_a_device_names_its_breaker_those_further_up_and_the_neutral(self):
        self.assertEqual(self.shown("dev-printer"), [
            "turn off at: cir-12 (slot 1 of pnl-office)", "  turn off cir-13 (slot 3 of pnl-office, not traced) too: it shares a neutral with cir-12",
            "or further up: cir-office (slots 2, 4 of pnl-main)"])
        self.assertEqual(self.shown("dev-fridge"), ["turn off at: cir-07 (slot 1 of pnl-main)"])

    def test_a_neutral_said_once_shows_on_all_that_share_it(self):
        self.circuits("id: cir-20, shares_neutral: [cir-07]", "id: cir-21, shares_neutral: [cir-20], status: demolish", "id: cir-22, shares_neutral: [cir-20], status: new")
        partners = {eid: [line.split()[2] for line in self.shown(eid) if "neutral" in line] for eid in ("cir-07", "cir-20", "cir-21", "cir-22")}
        self.assertEqual(partners, {"cir-07": ["cir-20", "cir-21", "cir-22"], "cir-20": ["cir-07", "cir-21", "cir-22"],
                                    "cir-21": ["cir-07", "cir-20"], "cir-22": ["cir-07", "cir-20"]})

    def test_what_nobody_wrote_down_is_not_guessed(self):
        self.more("devices", "id: dev-saw, room: rm-office", "id: dev-fan, room: rm-office, circuit: cir-20")
        self.more("circuits", "id: cir-20, breaker: 15 A, voltage: 120 V")
        self.assertEqual(self.shown("dev-saw"), ["turn off at: no breaker known"])
        self.assertEqual(self.shown("dev-fan"), ["turn off at: cir-20 (unknown slot of an unknown panel)"])

    def test_a_generator_is_not_to_be_turned_off_because_of_itself(self):
        self.more("devices", "id: dev-gen, room: rm-office")
        self.office("fed_from: cir-office", "fed_from: cir-office, also_fed_by: [dev-gen]")
        self.assertEqual(self.shown("dev-gen"), ["turn off at: no breaker known"])

    def test_a_breaker_further_up_that_nobody_wrote_down_is_named_unknown(self):
        for feeder, known in (("pnl-main", "pnl-main"), ("cir-ofice", "an unknown panel"), ("[cir-office]", "an unknown panel"), ("dev-printer", "an unknown panel")):
            with self.subTest(feeder), self.edited("systems.yml", "fed_from: cir-office", f"fed_from: {feeder}"):
                start = ["pnl-office.fed_from cannot be read: run `make check`"] if feeder != "pnl-main" else []
                self.assertEqual(self.shown("cir-14"), [*start, "turn off at: cir-14 (slot 4 of pnl-office)", f"or further up: an unknown breaker of {known}"])
                self.assertEqual(self.shown("pnl-office")[len(start)], f"turn off at: an unknown breaker of {known}")
        self.assertEqual(self.shown("pnl-main")[0], "turn off at: no breaker known further up; the main breaker of the panel itself leaves the wires that come in live")

    def test_a_device_on_two_breakers_names_both_from_every_side(self):
        self.circuits("id: cir-20, slots: [7]")
        self.more("devices", "id: dev-split, room: rm-kitchen, circuit: cir-12, also_fed_by: [cir-20], load: 1 kW")
        self.fine()
        neutral = "  turn off cir-13 (slot 3 of pnl-office, not traced) too: it shares a neutral with cir-12"
        other = "  turn off cir-20 (slot 7 of pnl-main) too: it also feeds dev-split"
        for eid in ("dev-split", "cir-12"):
            self.assertEqual(self.shown(eid), ["turn off at: cir-12 (slot 1 of pnl-office)", other, neutral, "or further up: cir-office (slots 2, 4 of pnl-main)", other])
        self.assertEqual(self.shown("cir-20"), ["turn off at: cir-20 (slot 7 of pnl-main)", "  turn off cir-12 (slot 1 of pnl-office) too: it also feeds dev-split", neutral])
        self.assertEqual(self.shown("pnl-office")[:2], ["turn off at: cir-office (slots 2, 4 of pnl-main)", other])
        self.assertIn("slot 7: 15 A, cir-20, feeds dev-split", self.shown("pnl-main"))
        self.more("devices", "id: dev-split, room: rm-kitchen, also_fed_by: [cir-20]")
        self.assertEqual(self.shown("dev-split"), ["turn off at: no breaker known", other])

    def test_a_panel_with_power_of_its_own_stays_live(self):
        self.more("devices", "id: dev-battery, name: Battery, room: rm-office, circuit: cir-14")
        self.office("slots: [4], traced: spare", "slots: [4]")
        self.office("fed_from: cir-office", "fed_from: cir-office, also_fed_by: [dev-battery]")
        self.fine()
        battery = "  turn off dev-battery (Battery) too: it also feeds pnl-office"
        for eid in ("cir-office", "pnl-office", "dev-battery", "cir-14"):  # the wires on both sides of these are live from the battery
            self.assertEqual(self.shown(eid)[1], battery, eid)
        self.assertEqual(self.shown("dev-printer")[-2:], ["or further up: cir-office (slots 2, 4 of pnl-main)", battery])
        self.office("    spaces: 20\n", "    spaces: 20\n    also_fed_by: [eq-water-heater]\n")
        self.assertEqual(self.shown("pnl-main")[1:3], ["  turn off eq-water-heater (Water heater) too: it also feeds pnl-main", battery])
        self.assertEqual(self.shown("dev-fridge"), ["turn off at: cir-07 (slot 1 of pnl-main)"])

    def test_a_panel_on_two_feeders_or_on_one_and_the_street(self):
        self.office("fed_from: cir-office", "fed_from: cir-office, also_fed_by: [cir-07]")
        self.assertEqual(self.shown("cir-07")[:2], ["turn off at: cir-07 (slot 1 of pnl-main)", "  turn off cir-office (slots 2, 4 of pnl-main) too: it also feeds pnl-office"])
        self.assertEqual(self.shown("cir-office")[1], "  turn off cir-07 (slot 1 of pnl-main) too: it also feeds pnl-office")
        self.office("fed_from: cir-office, ", "")
        self.assertEqual(self.shown("cir-07")[1:2], ["  what else feeds pnl-office is not known, so it may stay live"])

    def test_a_neutral_borrowed_from_another_panel_is_a_warning(self):
        self.circuits("id: cir-20, slots: [7], shares_neutral: [cir-12]")
        self.fine()
        self.assertEqual(self.shown("cir-20"), ["turn off at: cir-20 (slot 7 of pnl-main)",
                                                "  turn off cir-12 (slot 1 of pnl-office) too: it shares a neutral with cir-20, which is on another panel",
                                                "  turn off cir-13 (slot 3 of pnl-office, not traced) too: it shares a neutral with cir-20, which is on another panel"])
        self.assertEqual(self.shown("cir-14")[1:], ["or further up: cir-office (slots 2, 4 of pnl-main)",
                                                    "  turn off cir-20 (slot 7 of pnl-main) too: it shares a neutral with cir-12, which is on another panel"])

    def test_a_panel_lists_its_slots(self):
        self.assertEqual(self.shown("pnl-office"), [
            "turn off at: cir-office (slots 2, 4 of pnl-main)",
            "slot 1: 15 A, cir-12 (Office outlets), feeds dev-printer, partly traced, shares a neutral with cir-13",
            "slot 3: 15 A, cir-13 (Office lights), not traced, shares a neutral with cir-12",
            "slot 4: 15 A, cir-14, spare",
            "nothing written about slots 2, 5 to 8"])

    def test_the_directory_of_a_panel_with_all_sorts_on_it(self):
        self.circuits("id: cir-20, slots: [13b, 11b]", "id: cir-21, slots: [11a]", "id: cir-22, slots: [3], poles: 2, status: new", "id: cir-23, slots: [1], status: demolish")
        self.edit("systems.yml", "    slots: [1]\n", "")
        self.edit("systems.yml", "    spaces: 20\n", "")
        self.more("panels", "id: pnl-garage, main: 30 A, voltage: 240 V, fed_from: pnl-main")
        self.fine()
        self.assertEqual(self.shown("pnl-main")[1:], [
            "slot 1: 15 A, cir-23, demolish, nothing written about what it feeds",
            "slots 2, 4: 40 A, cir-office (Feeder to the office), feeds pnl-office",
            "slot 3: 15 A, 2 poles, cir-22, new, nothing written about what it feeds",
            "slot 11a: 15 A, cir-21, nothing written about what it feeds",
            "slots 11b, 13b: 15 A, cir-20, nothing written about what it feeds",
            "unknown slot: 20 A, cir-07, feeds dev-fridge, dev-pan-pump, all traced",
            "no breaker known: feeds pnl-garage",
            "nothing written about slots 5 to 10, 12, 13a"])


class Legs(PanelCase):
    """In a US panel 1 and 2, 5 and 6 are on one leg, 3 and 4 on the other."""

    def likely(self, eid="pnl-main"):
        self.fine()  # an odd panel, or a mistake that is there: no reason to refuse it
        return [line.split(" are likely on one leg")[0] for line in self.shown(eid) if "likely" in line]

    def pair(self, one, two, *more, volts="120 V"):
        self.more("circuits", *more, *(f"id: cir-{n}, panel: pnl-main, breaker: 15 A, voltage: {volts}, slots: [{slot}]{shares}"
                                       for n, slot, shares in ((20, one, ""), (21, two, ", shares_neutral: [cir-20]"))))

    def test_a_neutral_that_two_circuits_of_one_leg_share_is_named(self):
        for one, two, same in ((7, 9, False), (7, 11, True), (7, 8, True), (8, 9, False), ("7a", "7b", True), ("7b", "9a", False), (7, 15, True)):
            with self.subTest(one=one, two=two):
                self.pair(one, two)
                for eid, wanted in (("pnl-main", "cir-20 and cir-21"), ("cir-20", "cir-20 and cir-21"), ("cir-21", "cir-21 and cir-20"), ("cir-07", None)):
                    self.assertEqual(self.likely(eid), [f"{wanted} share a neutral and"] if same and wanted else [])
        self.pair(7, 11, volts="230 V")
        self.assertEqual(self.likely(), [])
        self.pair(7, 11)
        self.edit("systems.yml", "    main: 100 A\n    voltage: 240 V", "    main: 100 A\n    voltage: 208 V")  # two of three phases
        self.assertEqual(self.likely(), [])

    def test_a_breaker_of_240_v_on_one_leg_is_named(self):
        for slots, same in (("7, 9", False), ("7, 11", True), ("7a, 7b", True), ("7b, 9a", False), ("7, 8", True)):
            with self.subTest(slots):
                self.more("circuits", f"id: cir-20, panel: pnl-main, breaker: 30 A, voltage: 240 V, poles: 2, slots: [{slots}]")
                for eid in ("pnl-main", "cir-20"):
                    self.assertEqual(self.likely(eid), [f"slots {slots} of cir-20"] if same else [])

    def test_a_panel_numbered_down_each_side(self):
        """There 1 and 2 are on two legs, 1 and 3 on one, as two of its breakers of 240 V show."""
        self.edit("systems.yml", "slots: [2, 4]", "slots: [2, 3]")
        for one, two, same in ((7, 8, False), (7, 9, True), (7, 11, True)):
            self.pair(one, two, "id: cir-22, panel: pnl-main, breaker: 30 A, voltage: 240 V, poles: 2, slots: [13, 14]")
            self.assertEqual(bool(self.likely()), same)

    def test_one_breaker_of_240_v_does_not_tell_how_a_panel_is_numbered(self):
        for slots, what in (("7, 8", "on one leg, which gives no 240 V"), ("2, 3", "on opposite sides")):
            with self.subTest(slots), self.edited("systems.yml", "slots: [2, 4]", f"slots: [{slots}]"):
                self.pair(9, 11)
                self.fine()
                named = f"slots {slots} of cir-office are likely {what}, unless the panel is numbered down each side: check the numbers"
                for eid, wanted in (("pnl-main", [named]), ("cir-office", [named]), ("cir-21", [])):
                    self.assertEqual([line for line in self.shown(eid) if "likely" in line], wanted)

    def test_a_european_panel_has_no_two_legs(self):
        self.edit("systems.yml", "    voltage: 120 V\n    panel: pnl-main", "    voltage: 240 V\n    panel: pnl-main")
        self.more("circuits", "id: cir-20, panel: pnl-main, breaker: 30 A, voltage: 240 V, poles: 2, slots: [7, 11]")
        self.assertEqual(self.likely(), [])


if __name__ == "__main__":
    unittest.main()
