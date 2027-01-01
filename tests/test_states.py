"""Future states: compare-and-swap change sets, derived specs under the same validator, diff, export and refusals."""

import json
import shutil
from functools import partial
from unittest import mock

from support import KINDS, ROOT, SEALED, HouseCase

from tools.house import __main__ as cli
from tools.house import export, query, spec, states

LAYOUT, FITTINGS = "kitchen-reno/changes/cs-kitchen-layout.yml", "kitchen-reno/changes/cs-kitchen-fittings.yml"
MARK = "Hunter2Secret 7731"
HEAD = "schema_version: 1\nintent: i\nrationale: r\noperations:\n"


class StateCase(HouseCase):
    def found(self):
        self.assertEqual(spec.validate_house(self.house, KINDS, SEALED), [])
        return states.validate_states(self.house, KINDS, SEALED)

    def refused(self, *words):
        problems = self.found()
        self.assertTrue(any(all(w in p for w in words) for p in problems), problems)
        return problems

    def change(self, name, old, new):
        p = self.house / "states" / name
        text = p.read_text()
        self.assertIn(old, text)
        p.write_text(text.replace(old, new, 1))

    def make(self, sid, ops, base="as-built"):
        folder = self.house / "states" / sid
        (folder / "changes").mkdir(parents=True)
        (folder / "state.yml").write_text(f"schema_version: 1\nbase: {base}\nchanges: [cs-{sid}]\n")
        (folder / "changes" / f"cs-{sid}.yml").write_text(HEAD + ops)


class States(StateCase):
    def test_the_fixture_state_is_valid_and_leaves_as_built_alone(self):
        before = {p: p.read_bytes() for p in self.house.rglob("*.yml")}
        self.assertEqual(self.found(), [])
        self.assertEqual(before, {p: p.read_bytes() for p in self.house.rglob("*.yml")})

    def test_state_diff_applies_changes_once(self):
        with mock.patch.object(states, "apply", wraps=states.apply) as apply:
            code, _, err = self.command("state-diff", state="deck-post")
        self.assertEqual(code, 0, err)
        self.assertEqual(apply.call_count, 1)

    def diff(self, sid):
        return states.diff(states.derived_house(self.house, KINDS, SEALED, sid), KINDS)

    def test_diff_lists_added_changed_and_removed_ids(self):
        self.assertEqual(self.diff("kitchen-reno"), [
            "added\tcir-08\tcircuits", "added\tdev-dishwasher\tdevices", "added\teq-sink-kitchen-double\tequipment",
            "changed\top-i-passage\toffset 1.2 m -> 0.6 m, width 1 m -> 1.8 m",
            "changed\top-n-window\tsill 0.9 m -> 1.05 m, width 1.2 m -> 1.8 m",
            "changed\tsys-kitchen-power\tmembers [dev-fridge] -> [dev-fridge, dev-dishwasher]",
            "removed\teq-sink-kitchen\tequipment",
            "touched\tdev-fridge\tsys-kitchen-power.members",
            "touched\tpipe-sink-cold\teq-sink-kitchen-double.supply, eq-sink-kitchen.supply",
            "touched\tpipe-sink-drain\tdev-dishwasher.drain, eq-sink-kitchen-double.drain, eq-sink-kitchen.drain",
            "touched\tpipe-sink-hot\tdev-dishwasher.supply, eq-sink-kitchen-double.supply, eq-sink-kitchen.supply",
            "touched\tpnl-main\tcir-08.panel",
            "touched\trm-kitchen\tdev-dishwasher.room, eq-sink-kitchen-double.room, eq-sink-kitchen.room",
            "touched\tsys-power\tsys-kitchen-power.parent", "touched\twall-i-01\top-i-passage.wall",
            "touched\twall-n-01\top-n-window.wall", "touched\tzn-kitchen-reno\tsys-kitchen-power.serves",
            "derived\tpnl-main\tload 700 W -> 1900 W, utilisation 0.0292 -> 0.0792"])

    def test_diff_gives_a_short_value_and_names_the_rest(self):
        layers, long = [{"material": "drywall", "thickness": "1/2 in"}], "a" * 61
        for key, old, new, said in (("name", None, "Back\tdoor", "name not given -> Back door"), ("pulls_only", False, True, "pulls_only false -> true"),
                                    ("risers", 14, 15, "risers 14 -> 15"), ("at", ["1 m", "2 m"], ["1 m", "3 m"], "at [1 m, 2 m] -> [1 m, 3 m]"),
                                    ("name", "x", long, "name"), ("name", "x", long[1:], f"name x -> {long[1:]}"), ("layers", None, layers, "layers"),
                                    ("notes", "x", "y", "notes"), ("x-supplier", "x", "y", "x-supplier")):
            with self.subTest(key=key, new=new):
                self.assertEqual(states._change(key, old, new), said)

    def figures(self, sid):
        return [line.split("\t", 1)[1] for line in self.diff(sid) if line.startswith(("derived\t", "open\t"))]

    def test_diff_gives_the_derived_values_that_change(self):
        self.assertEqual(self.figures("kitchen-reno"), ["pnl-main\tload 700 W -> 1900 W, utilisation 0.0292 -> 0.0792"])
        self.assertEqual(self.figures("deck-post"), ["beam-deck\tclear_span 2.01 m -> 0.96 m"])
        self.make("unknown", "  - {op: set, id: post-deck-1, expect: {width: 90 mm}, to: {width: null}}\n")
        self.assertEqual(self.figures("unknown"), [
            "beam-deck\tclear_span 2.01 m -> not worked out, overhang 0.355 m -> not worked out", "post-deck-1\tnot measured: width"])
        self.make("fewer", "  - {op: set, id: beam-deck, expect: {on: [post-deck-1, post-deck-2]}, to: {on: [post-deck-2]}}\n"
                  "  - {op: add, kind: beams, element: {id: beam-mid, level: lv-1, path: [[5.5 m, 6.4 m], [8.4 m, 6.4 m]], width: 90 mm,"
                  " height: 195 mm, top: -193 mm}}\n")
        self.assertEqual(self.figures("fewer"), [
            "beam-deck\tclear_span 2.01 m -> not worked out, overhang 0.355 m -> not worked out",
            "beam-deck\trests on fewer than two places of what it is on", "beam-mid\tnothing says what carries beam-mid",
            "beam-mid\tright under beam-deck-joists, whose `on` does not name it: add it there if it carries that", "beam-mid\tnot measured: on",
            "post-deck-1\tright under beam-deck, whose `on` does not name it: add it there if it carries that"])
        self.make("slope", "  - {op: set, id: pipe-sink-drain, expect: {fall: 50 mm}, to: {fall: 49 mm}}\n")
        self.assertEqual(self.figures("slope"), ["pipe-sink-drain\tslope 0.025 -> 0.0245"])
        self.make("notes", "  - {op: set, id: post-deck-1, expect: {notes: null}, to: {notes: x}}\n")
        self.assertEqual(self.figures("notes"), [])
        self.assertEqual(self.diff("as-built"), [])

    def test_the_words_in_the_docs(self):
        text = (ROOT / "docs" / "spec-supports.md").read_text()
        shown = self.command("state-diff", state="deck-post")[1]
        self.assertIn(f"$ make state-diff STATE=deck-post HOUSE=example\n{shown}```", text)

    def touched(self, sid, ops, base="as-built"):
        """id -> through, of a state made of `ops` that passes its checks."""
        self.make(sid, ops, base)
        self.assertEqual(self.found(), [])
        return dict(line.split("\t")[1:] for line in self.diff(sid) if line.startswith("touched\t"))

    def test_a_changed_wall_touches_its_rooms_openings_and_records_only(self):
        self.assertEqual(self.touched("wall", "  - {op: set, id: wall-n-01, expect: {height: 2.4 m}, to: {height: 2.5 m}}\n"), {
            "med-kitchen-wall": "of -> wall-n-01", "ms-wall-n-01-thickness": "of -> wall-n-01", "op-n-window": "wall -> wall-n-01",
            "rm-kitchen": "wall-n-01.bounds"})

    def test_an_added_device_touches_its_circuit(self):
        op = "  - {op: add, kind: devices, element: {id: dev-kettle, room: rm-office, circuit: cir-07}}\n"
        self.assertEqual(self.touched("kettle", op), {"cir-07": "dev-kettle.circuit", "rm-office": "dev-kettle.room"})

    def test_a_moved_reference_touches_the_old_and_the_new_target(self):
        op = "  - {op: set, id: fur-lamp, expect: {room: rm-office, on: fur-desk}, to: {room: rm-living, on: null}}\n"
        got = self.touched("lamp", op.replace("room: rm-office", "room: rm-office, at: [-2.1 m, 0.3 m]")
                           .replace("room: rm-living", "room: rm-living, at: [6 m, 3 m]"))
        self.assertEqual(got, {"fur-desk": "fur-lamp.on", "rm-living": "fur-lamp.room", "rm-office": "fur-lamp.room"})

    def test_two_elements_that_both_changed_are_not_touched(self):
        got = self.touched("both", "  - {op: set, id: wall-e-01, expect: {thickness: 140 mm}, to: {thickness: 150 mm}}\n"
                                   "  - {op: set, id: op-e-window, expect: {width: 1.6 m}, to: {width: 1.5 m}}\n")
        self.assertEqual(got, {"rm-living": "wall-e-01.bounds", "roof-main": "wall-e-01.up_to"})

    def test_levels_and_buildings_neither_touch_nor_are_touched(self):
        self.assertEqual(self.touched("floor", "  - {op: set, id: lv-1, expect: {elevation: 0 m}, to: {elevation: 0.1 m}}\n"
                                               "  - {op: set, id: bld-main, expect: {notes: null}, to: {notes: x}}\n"), {})
        op = "  - {op: add, kind: rooms, element: {id: rm-attic, level: lv-1}}\n  - {op: add, kind: media, element: {id: med-plan, " \
             "form: drawing, sha256: \"" + "0" * 64 + "\", taken: 2026-12-01, of: [bld-main, lv-1, rm-office]}}\n"
        self.assertEqual(self.touched("attic", op), {"rm-office": "med-plan.of"})

    def test_a_stair_is_touched_by_the_level_it_climbs_to(self):
        self.edit("structure.yml", "rooms:\n", "  - {id: lv-2, building: bld-main, elevation: 2.8 m}\nstairs:\n  - {id: st-up, level: lv-1, to: lv-2, "
                                               "path: [[5 m, 2 m], [8 m, 2 m]], width: 0.8 m, risers: 16}\nrooms:\n")
        op = "  - {op: set, id: lv-2, expect: {elevation: 2.8 m}, to: {elevation: 3.2 m}}\n"
        self.assertEqual(self.touched("higher", op), {"st-up": "to -> lv-2"})
        self.assertEqual(self.touched("wider", "  - {op: set, id: st-up, expect: {width: 0.8 m}, to: {width: 0.9 m}}\n"), {})

    def test_nothing_is_touched_without_a_change(self):
        self.assertEqual(self.diff("as-built"), [])

    def test_export_of_a_state_is_marked_and_derived(self):
        view = states.derived_house(self.house, KINDS, SEALED, "kitchen-reno")
        data = json.loads(export.render(view, KINDS, "kitchen-reno"))
        self.assertEqual((data["state"], data["new"], data["demolish"]),
                         ("kitchen-reno", ["cir-08", "dev-dishwasher", "eq-sink-kitchen-double"], ["eq-sink-kitchen"]))
        self.assertEqual(data["derived"]["cir-08"]["load"]["si"], 1200.0)
        self.assertEqual(data["derived"]["pnl-main"]["load"]["si"], 1900.0)
        self.assertNotIn("eq-sink-kitchen", [e["id"] for e in data["elements"]["equipment"]])
        self.assertNotIn("state", json.loads(export.render(self.house, KINDS)))

    def test_a_state_builds_on_another_state(self):
        self.make("later", "  - {op: set, id: cir-08, expect: {breaker: 20 A}, to: {breaker: 15 A}}\n", base="kitchen-reno")
        self.assertEqual(self.found(), [])
        self.assertEqual(states.apply(self.house, KINDS, "later")[0]["cir-08"][1]["breaker"], "15 A")

    def test_what_is_new_and_what_goes_is_held_against_the_house_as_built_not_the_base(self):
        washer = "{name: Dishwasher, room: rm-kitchen, circuit: cir-08, load: 1200 W, supply: [pipe-sink-hot], drain: pipe-sink-drain}"
        self.make("no-washer", f"  - {{op: remove, id: dev-dishwasher, expect: {washer}}}\n"
                               "  - {op: set, id: sys-kitchen-power, expect: {members: [dev-fridge, dev-dishwasher]}, to: {members: [dev-fridge]}}\n",
                  base="kitchen-reno")
        found = query.shown(states.derived_house(self.house, KINDS, SEALED, "no-washer"), KINDS)
        self.assertEqual(found.status, {"cir-08": "new", "eq-sink-kitchen-double": "new", "eq-sink-kitchen": "demolish"})  # the base added it
        self.assertEqual(query.shown(self.house, KINDS).status, {})

    def test_who_asks_for_what_the_base_added_and_the_state_removes_is_told_so(self):
        wall = "level: lv-1, thickness: 100 mm, height: 2.4 m, path: [[10 m, 0 m], [12 m, 0 m]]"
        self.make("one", f"  - {{op: add, kind: walls, element: {{id: wall-x, {wall}}}}}\n")
        self.make("two", f"  - {{op: remove, id: wall-x, expect: {{{wall}}}}}\n", base="one")
        self.assertEqual(self.found(), [])
        self.assertIn("(walls, new)", query.show(states.derived_house(self.house, KINDS, SEALED, "one"), KINDS, "wall-x"))
        for ask in (query.show, query.refs):
            for eid, told in (("wall-x", "this state removes wall-x, which an earlier change set adds"), ("wall-y", "no element 'wall-y'"),
                              ("dev-oven", "no element 'dev-oven'")):  # that one is retired
                with self.assertRaises(query.QueryError) as refused:
                    ask(states.derived_house(self.house, KINDS, SEALED, "two"), KINDS, eid)
                self.assertTrue(str(refused.exception).startswith(told), refused.exception)

    def check(self, checks, sid="chk"):
        self.make(sid, "  - {op: set, id: cir-08, expect: {breaker: 20 A}, to: {breaker: 15 A}}\n", base="kitchen-reno")
        p = self.house / "states" / sid / "changes" / f"cs-{sid}.yml"
        p.write_text(p.read_text() + "checks:\n" + checks)

    def test_text_that_looks_like_a_size_stays_text(self):
        self.edit("structure.yml", "name: Kitchen\n", "name: 1 m\n")
        for how, value, why in (("eq", "100 cm", "check failed"), ("gt", "2 cm", "compares quantities")):
            with self.subTest(how):
                self.check(f"  - {{id: rm-kitchen, field: name, is: {how}, value: {value}}}\n")
                problems = self.found()
                shutil.rmtree(self.house / "states" / "chk")
                self.assertIn(why, str(problems))

    def test_checks_hold_in_si_across_written_units(self):
        self.check("  - {id: cir-08, field: breaker, is: lt, value: 20 A}\n  - {id: cir-08, field: breaker, is: eq, value: 15 A}\n"
                   "  - {id: op-i-passage, field: width, is: ge, value: 1800 mm}\n")
        self.assertEqual(self.found(), [])

    def test_a_failing_check_names_the_element_and_field_not_the_values(self):
        self.check("  - {id: cir-08, field: breaker, is: gt, value: 15 A}\n")
        self.refused("cs-chk.yml:", "check 1: check failed", "cir-08", "breaker", " gt ")
        self.assertFalse(any("15 A" in p for p in self.found()))

    def test_each_comparison_above_at_and_below_the_value(self):
        elements, derived = {"cir-1": ("circuits", {"breaker": "15 A"})}, {"cir-1": {"load": {"si": 15.0, "unit": "W"}}}
        for how, holds in (("lt", [0, 0, 1]), ("le", [0, 1, 1]), ("eq", [0, 1, 0]), ("ge", [1, 1, 0]), ("gt", [1, 0, 0])):
            for key, name, sides, unit in (("field", "breaker", partial(states._as_written, elements, KINDS), "A"),
                                           ("derived", "load", partial(states._worked_out, derived), "W")):
                found = [states._check({"id": "cir-1", key: name, "is": how, "value": f"{n} {unit}"}, key, sides) for n in (14, 15, 16)]
                self.assertEqual([why is None for why in found], [bool(h) for h in holds], (how, key, found))

    def test_a_check_sees_the_state_after_the_change_set_not_before(self):
        self.check("  - {id: cir-08, field: breaker, is: eq, value: 20 A}\n")
        self.refused("check failed")

    def test_malformed_checks_are_refused(self):
        for bad, word in (("  - {id: cir-08, field: breaker, is: near, value: 15 A}\n", "`is` must be one of"),
                          ("  - {id: cir-08, field: breaker, is: [lt], value: 15 A}\n", "`is` must be one of"),
                          ("  - {id: cir-08, field: breaker, is: lt}\n", "takes exactly"), ("  - 7\n", "takes exactly"),
                          ("  - {id: [cir-08], field: breaker, is: lt, value: 15 A}\n", "no element"),
                          ("  - {id: cir-99, field: breaker, is: lt, value: 15 A}\n", "no element"),
                          ("  - {id: cir-08, field: nothing, is: lt, value: 15 A}\n", "has no field"),
                          ("  - {id: cir-08, field: breaker, is: lt, value: 3 m}\n", "is a current"),
                          ("  - {id: cir-08, field: panel, is: lt, value: 15 A}\n", "compares quantities"),
                          ("  - {id: cir-08, field: id, is: eq, value: cir-08}\n", "other than `id`")):
            with self.subTest(bad=bad):
                shutil.rmtree(self.house / "states" / "chk", ignore_errors=True)
                self.check(bad)
                self.refused(word)

    def test_a_check_may_compare_plain_text_for_equality(self):
        self.check("  - {id: cir-08, field: panel, is: eq, value: pnl-main}\n")
        self.assertEqual(self.found(), [])

    def test_an_empty_checks_list_is_refused(self):
        for checks in ("[]", "none"):
            self.check(f"  {checks}\n")
            self.refused("checks must be a non-empty list")
            shutil.rmtree(self.house / "states" / "chk")

    def state_checks(self, checks):
        self.make("dchk", "  - {op: set, id: cir-08, expect: {breaker: 20 A}, to: {breaker: 15 A}}\n", base="kitchen-reno")
        p = self.house / "states" / "dchk" / "state.yml"
        p.write_text(p.read_text() + "checks:\n" + checks)

    def test_state_checks_on_derived_values_hold(self):
        self.state_checks("  - {id: cir-08, derived: utilisation, is: le, value: 0.8}\n"
                          "  - {id: cir-08, derived: utilisation, is: eq, value: 0.6666666667}\n"
                          "  - {id: cir-08, derived: load, is: eq, value: 1.2 kW}\n"
                          "  - {id: rm-kitchen, derived: area, is: ge, value: 12 m2}\n"
                          "  - {id: rm-kitchen, derived: area, is: gt, value: 11 m2}\n")
        self.assertEqual(self.found(), [])

    def test_a_state_may_ask_that_a_door_opens_fully(self):
        wanted = "checks:\n  - {id: op-office-door, derived: opens, is: ge, value: 90 deg}\n"
        for sid, at in (("clear", "[-0.77 m, 1 m]"), ("tight", "[-0.77 m, 2.4 m]")):
            self.make(sid, "  - op: add\n    kind: furnishings\n    element: {id: fur-side-table, room: rm-office, form: table, "
                           f"at: {at}, width: 0.4 m, depth: 0.4 m}}\n")
            p = self.house / "states" / sid / "state.yml"
            p.write_text(p.read_text() + wanted)
        self.assertEqual([p.split("states/")[1] for p in self.found()],
                         ["tight: check 1: check failed: 'op-office-door'.'opens' is not ge the value"])

    def test_a_failing_derived_check_names_ids_not_values(self):
        self.state_checks("  - {id: cir-08, derived: utilisation, is: lt, value: 0.5}\n")
        problems = self.refused("states/dchk:", "check 1: check failed", "cir-08", "utilisation")
        self.assertFalse(any("0.5" in p for p in problems))

    def test_a_derived_value_without_a_number_fails_instead_of_crashing(self):
        with self.assertRaisesRegex(ValueError, "has no number"):
            states._worked_out({"c": {"utilisation": {"si": None, "unit": "1"}}}, "c", "utilisation", "lt", 1)

    def test_malformed_derived_checks_are_refused(self):
        for bad, word in (("  - {id: cir-08, derived: nothing, is: lt, value: 1}\n", "no derived value"),
                          ("  - {id: cir-08, derived: utilisation, is: lt, value: 50 %}\n", "plain number"),
                          ("  - {id: cir-08, derived: load, is: lt, value: 3 m}\n", "does not fit"),
                          ("  - {id: cir-99, derived: load, is: lt, value: 1 W}\n", "no derived value"),
                          ("  - {id: [cir-08], derived: load, is: lt, value: 1 W}\n", "no derived value"),
                          ("  - {id: cir-08, derived: [load], is: lt, value: 1 W}\n", "no derived value"),
                          (f"  - {{id: cir-08, derived: load, is: lt, value: 1{'0' * 400} W}}\n", "does not fit"),
                          ("  - {id: cir-08, derived: load, is: lt}\n", "takes exactly"),
                          ("  - {id: cir-08, derived: utilisation, is: lt, value: true}\n", "plain number")):
            with self.subTest(bad=bad):
                shutil.rmtree(self.house / "states" / "dchk", ignore_errors=True)
                self.state_checks(bad)
                self.refused(word)

    def test_set_fails_on_a_mismatch_as_written(self):
        self.more("slabs", "id: slab-t, level: lv-1, layers: [{material: drywall, thickness: 12.5 mm}], x-n: {a: [1, 2]}")
        for wrong in ("1.3 m", "120 cm"):  # the same length written another way is a mismatch too
            self.change(LAYOUT, "width: 1.2 m, sill", f"width: {wrong}, sill")
            self.refused("cs-kitchen-layout.yml", "op-n-window", "'width'")
            self.change(LAYOUT, f"width: {wrong}, sill", "width: 1.2 m, sill")
        parts = (("layers", "[{material: drywall, thickness: 0.0125 m}]"), ("layers", "[{material: drywall}]"),
                 *(("x-n", f"{{a: {a}}}") for a in ("[1.0, 2]", "[true, 2]", "[1, 2, 2]", "1")))
        for n, (field, was) in enumerate(parts):
            self.make(f"in-{n}", f"  - {{op: set, id: slab-t, expect: {{{field}: {was}}}, to: {{{field}: null}}}}\n")
        found = self.found()
        for n, (field, was) in enumerate(parts):
            self.assertTrue(any(f"cs-in-{n}.yml" in p and f"'slab-t' is not what `expect` says (fields: '{field}')" in p for p in found), (was, found))

    def test_remove_expects_the_whole_element(self):
        self.change(FITTINGS, "drain: pipe-sink-drain, flow: 8 L/min}", "drain: pipe-sink-drain}")
        self.refused("eq-sink-kitchen", "'flow'")

    def test_set_may_add_and_drop_a_field(self):
        self.make("notes", "  - {op: set, id: cir-07, expect: {notes: null}, to: {notes: hi}}\n"
                           "  - {op: set, id: cir-07, expect: {notes: hi}, to: {notes: null}}\n")
        self.assertNotIn("notes", states.apply(self.house, KINDS, "notes")[0]["cir-07"][1])

    def test_the_derived_spec_passes_the_same_validator(self):
        self.change(FITTINGS, "load: 1200 W", "load: 1200 A")
        self.refused("states/kitchen-reno:", "dev-dishwasher.load")
        self.change(FITTINGS, "load: 1200 A", "load: 1200 W")
        self.make("gone", "  - {op: remove, id: cir-07, expect: {breaker: 20 A, voltage: 120 V, panel: pnl-main, slots: [1], traced: all}}\n")
        self.refused("states/gone:", "dev-fridge.circuit", "no element 'cir-07', which was removed: remove dev-fridge too, or change it")

    def test_removed_and_retired_ids_are_not_reused(self):
        add = "  - {op: add, kind: equipment, element: {id: eq-sink-kitchen, room: rm-kitchen}}\n"
        self.make("again", add, base="kitchen-reno")
        self.refused("cs-again.yml", "never reused")
        self.make("old", "  - {op: add, kind: devices, element: {id: dev-oven, room: rm-kitchen}}\n")
        self.refused("cs-old.yml", "never reused")

    def test_operation_errors(self):
        cases = {
            "text": ("remove", "needs `op`"),
            "unknown-id": ("{op: set, id: cir-99, expect: {notes: null}, to: {notes: x}}", "no element 'cir-99'"),
            "listed-id": ("{op: remove, id: [cir-07], expect: {}}", "no element"),
            "exists": ("{op: add, kind: circuits, element: {id: cir-07}}", "already exists"),
            "prefix": ("{op: add, kind: circuits, element: {id: dev-x}}", "needs an id starting cir-"),
            "bare": ("{op: add, kind: circuits, element: cir-9}", "needs an id starting cir-"),
            "kind": ("{op: add, kind: nothing, element: {id: cir-9}}", "unknown kind 'nothing'; kinds: buildings, "),
            "listed-kind": ("{op: add, kind: [circuits], element: {id: cir-9}}", "unknown kind"),
            "opname": ("{op: move, id: cir-07}", "add, set or remove"),
            "listed-op": ("{op: [remove], id: cir-07, expect: {}}", "add, set or remove"),
            "key": ("{op: remove, id: cir-07, expect: {}, why: x}", "takes exactly"),
            "whole": ("{op: remove, id: cir-07, expect: all}", "must be the element's fields"),
            "fields": ("{op: set, id: cir-07, expect: {breaker: 20 A}, to: {voltage: 1 V}}", "same fields"),
            "from": ("{op: set, id: cir-07, expect: 20 A, to: {breaker: 15 A}}", "same fields"),
            "onto": ("{op: set, id: cir-07, expect: {breaker: 20 A}, to: 15 A}", "same fields"),
            "nothing": ("{op: set, id: cir-07, expect: {}, to: {}}", "at least one"),
            "rename": ("{op: set, id: cir-07, expect: {id: cir-07}, to: {id: cir-9}}", "never `id`"),
        }
        for sid, (op, _) in cases.items():
            self.make(sid, f"  - {op}\n")
        problems = self.found()
        for sid, (op, words) in cases.items():  # at the line of the operation, else of `operations:`
            where = f"cs-{sid}.yml:{5 if op.startswith('{') else 4}: operation 1: "
            self.assertTrue(any(where in p and words in p for p in problems), (sid, problems))

    def test_sealed_words_and_sealed_kinds_are_refused(self):
        self.make("cam", "  - {op: add, kind: cameras, element: {id: cam-1, room: rm-kitchen}}\n")
        self.refused("cs-cam.yml", "sealed")
        self.make("ref", "  - {op: set, id: sys-power, expect: {members: [cir-07]}, to: {members: [cir-07, cam-1]}}\n")
        self.refused("states/ref:", "sealed kind")
        self.make("target", "  - {op: remove, id: cam-1, expect: {}}\n")
        self.refused("cs-target.yml", "sealed kind")
        self.change(LAYOUT, "schema_version: 1\n", "schema_version: 1\ndoor_code: 1\n")
        problems = spec.validate_house(self.house, KINDS, SEALED)  # the plain-YAML scan covers state files
        self.assertTrue(any("cs-kitchen-layout.yml" in p and "sealed data only" in p for p in problems), problems)

    def test_base_cycles_and_unknown_bases(self):
        self.change("kitchen-reno/state.yml", "base: as-built", "base: other")
        self.make("other", "  - {op: set, id: cir-07, expect: {notes: null}, to: {notes: x}}\n", base="kitchen-reno")
        self.refused("base loops back", "other")
        self.change("kitchen-reno/state.yml", "base: other", "base: kitchen-reno")
        self.refused("base loops back: kitchen-reno -> kitchen-reno")
        self.change("kitchen-reno/state.yml", "base: kitchen-reno", "base: nowhere")
        self.refused("base must be")

    def test_unknown_keys_missing_files_and_unused_files(self):
        self.change("kitchen-reno/state.yml", "name:", "colour: red\nname:")
        self.refused("state.yml", "unknown key 'colour'")
        self.change("kitchen-reno/state.yml", "colour: red\n", "")
        self.change(LAYOUT, "intent:", "x-intent:")
        self.refused("unknown key 'x-intent'")
        self.change(LAYOUT, "x-intent:", "intent:")
        (self.house / "states" / "kitchen-reno" / "changes" / "cs-stray.yml").write_text(HEAD)
        self.refused("cs-stray.yml", "not used")
        (self.house / "states" / "kitchen-reno" / "changes" / "cs-stray.yml").unlink()
        (self.house / "states" / "kitchen-reno" / "changes" / "cs-kitchen-layout.yml").unlink()
        self.refused("cs-kitchen-layout.yml", "is missing")

    def test_a_change_set_says_what_it_is_for_and_does_something(self):
        for old, new, why in (("intent: i", "intent: ' '", "intent must be a sentence, got a text of 1 characters"), ("rationale: r", "rationale: TODO", "rationale must be a sentence"),
                              ("intent: i", "intent: 7", "intent must be a sentence, got a number"), ("operations:\n", "operations: []\n", "operations must be a non-empty list"),
                              ("operations:\n", "operations: none\n", "operations must be a non-empty list"),
                              ("schema_version: 1", "schema_version: 2", "needs schema_version: 1")):
            with self.subTest(new=new):
                self.make("odd", "")
                path = self.house / "states" / "odd" / "changes" / "cs-odd.yml"
                path.write_text((HEAD if "operations" in old else HEAD + "  - {op: remove, id: fur-lamp, expect: {}}\n").replace(old, new))
                self.refused(f"cs-odd.yml: {why}")
                shutil.rmtree(self.house / "states" / "odd")
        self.change("kitchen-reno/state.yml", "[cs-kitchen-layout, ", "[cs-kitchen-layout, cs-kitchen-layout, ")
        self.refused("state.yml: changes lists a change set twice")

    def test_the_folder_of_states_holds_one_folder_per_state(self):
        folder = self.house / "states"
        (folder / "README.md").write_text("notes\n")
        self.assertEqual(self.found(), [])
        (folder / "notes.yml").write_text("schema_version: 1\n")
        for name in ("Bad_Name", "as-built", "empty"):
            (folder / name).mkdir()
        (folder / "linked").symlink_to(folder / "kitchen-reno")
        self.assertEqual([p.split("states/", 1)[1] for p in self.found()], [
            "Bad_Name: a state folder is a lowercase slug other than `as-built`", "as-built: a state folder is a lowercase slug other than `as-built`",
            "empty: needs a state.yml", "linked: states/ holds one folder per state", "notes.yml: states/ holds one folder per state"])

    def test_path_traversal_and_links_are_refused(self):
        for listed in ("[../../spec/structure]", "[cs-../x]", "[/etc/passwd]", "[cs-kitchen-layout, 7]", "7"):
            self.change("kitchen-reno/state.yml", "[cs-kitchen-layout, cs-kitchen-fittings]", listed)
            self.refused("changes must be a list of change-set ids")
            self.change("kitchen-reno/state.yml", listed, "[cs-kitchen-layout, cs-kitchen-fittings]")
        for base in ("[as-built]", "../states/kitchen-reno"):
            self.change("kitchen-reno/state.yml", "base: as-built", f"base: {base}")
            self.refused("base must be")
            self.change("kitchen-reno/state.yml", f"base: {base}", "base: as-built")
        for sid, why in (("../spec", "plain slug"), ("a/b", "plain slug"), ("", "plain slug"), ("/etc", "plain slug"), ("nope", "no state 'nope'")):
            with self.assertRaisesRegex(states.StateError, why, msg=sid):
                states.apply(self.house, KINDS, sid)
        for name in (FITTINGS, "kitchen-reno/changes", ""):  # and what holds an earlier one stays a link
            path = self.house / "states" / name
            target = self.tmp / f"outside-{path.name}"
            shutil.move(path, target)
            path.symlink_to(target)
            self.assertEqual([p.split(self.house.name)[1] for p in self.found()], [f"/states/{name}".rstrip("/") + ": must not be a symlink"])

    def test_messages_never_repeat_a_value(self):
        cases = (("kitchen-reno/state.yml", "base: as-built", f"base: '{MARK}'"),
                 ("kitchen-reno/state.yml", "cs-kitchen-fittings]", f"'{MARK}']"),
                 (LAYOUT, "width: 1.2 m, sill", f"width: '{MARK}', sill"),
                 (LAYOUT, "id: op-i-passage", f"id: '{MARK}'"),
                 (LAYOUT, "op: set", f"op: '{MARK}'"),
                 (FITTINGS, "kind: equipment", f"kind: '{MARK}'"),
                 (FITTINGS, "id: eq-sink-kitchen-double", f"id: '{MARK}'"),
                 (FITTINGS, "flow: 8 L/min}", f"flow: '{MARK}'}}"),
                 (FITTINGS, "load: 1200 W", f"load: '{MARK}'"))
        for name, old, new in cases:
            p = self.house / "states" / name
            text = p.read_text()
            self.change(name, old, new)
            problems = self.found()
            self.assertTrue(problems, new)
            self.assertEqual([x for x in problems if "Hunter" in x or "7731" in x], [], new)
            p.write_text(text)

    def test_a_state_is_held_in_memory(self):
        before = sorted(self.tmp.rglob("*"))
        with mock.patch("tempfile.mkdtemp", side_effect=AssertionError), mock.patch("tempfile.mkstemp", side_effect=AssertionError):
            view = states.derived_house(self.house, KINDS, SEALED, "kitchen-reno")
        self.assertEqual((view.meta["id"], view.elements["cir-08"][2]), ("example", f"{self.house}/states/kitchen-reno"))
        self.assertEqual(sorted(self.tmp.rglob("*")), before)


class Commands(StateCase):

    def test_check_validates_every_state(self):
        self.change(LAYOUT, "width: 1.2 m, sill", "width: 1.3 m, sill")
        problems = cli.check(self.checkout(), git_root=ROOT)
        self.assertTrue(any("op-n-window" in p for p in problems), problems)
