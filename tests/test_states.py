"""Future states: compare-and-swap change sets, derived specs under the same validator, diff, export and refusals."""

import io
import json
import shutil
import sys
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from test_schema import KINDS, HouseCase  # noqa: E402

from tools.house import __main__ as cli  # noqa: E402
from tools.house import export, spec, states  # noqa: E402

SEALED = {"address", "camera", "door_code", "code"}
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

    def test_diff_lists_added_changed_and_removed_ids(self):
        self.assertEqual(states.diff(self.house, KINDS, "kitchen-reno"), [
            "added\tcir-08\tcircuits", "added\tdev-dishwasher\tdevices", "added\teq-sink-kitchen-double\tequipment",
            "changed\top-i-passage\toffset, width", "changed\top-n-window\tsill, width", "changed\tsys-kitchen-power\tmembers",
            "removed\teq-sink-kitchen\tequipment",
            "touched\tdev-fridge\tsys-kitchen-power.members",
            "touched\tpipe-sink-cold\teq-sink-kitchen-double.supply, eq-sink-kitchen.supply",
            "touched\tpipe-sink-drain\tdev-dishwasher.drain, eq-sink-kitchen-double.drain, eq-sink-kitchen.drain",
            "touched\tpipe-sink-hot\tdev-dishwasher.supply, eq-sink-kitchen-double.supply, eq-sink-kitchen.supply",
            "touched\tpnl-main\tcir-08.panel",
            "touched\trm-kitchen\tdev-dishwasher.room, eq-sink-kitchen-double.room, eq-sink-kitchen.room",
            "touched\tsys-power\tsys-kitchen-power.parent", "touched\twall-i-01\top-i-passage.wall",
            "touched\twall-n-01\top-n-window.wall", "touched\tzn-kitchen-reno\tsys-kitchen-power.serves"])

    def touched(self, sid, ops, base="as-built"):
        """id -> through, of a state made of `ops` that passes its checks."""
        self.make(sid, ops, base)
        self.assertEqual(self.found(), [])
        return dict(line.split("\t")[1:] for line in states.diff(self.house, KINDS, sid) if line.startswith("touched\t"))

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
        self.assertEqual(got, {"rm-living": "wall-e-01.bounds"})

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

    def test_nothing_is_touched_without_a_change(self):
        self.assertEqual(states.diff(self.house, KINDS, "as-built"), [])

    def test_export_of_a_state_is_marked_and_derived(self):
        with states.derived_house(self.house, KINDS, SEALED, "kitchen-reno") as view:
            data = json.loads(export.render(view, KINDS, "kitchen-reno"))
        self.assertEqual(data["state"], "kitchen-reno")
        self.assertEqual(data["derived"]["cir-08"]["load"]["si"], 1200.0)
        self.assertEqual(data["derived"]["pnl-main"]["load"]["si"], 1900.0)
        self.assertNotIn("eq-sink-kitchen", [e["id"] for e in data["elements"]["equipment"]])
        self.assertNotIn("state", json.loads(export.render(self.house, KINDS)))

    def test_a_state_builds_on_another_state(self):
        self.make("later", "  - {op: set, id: cir-08, expect: {breaker: 20 A}, to: {breaker: 15 A}}\n", base="kitchen-reno")
        self.assertEqual(self.found(), [])
        self.assertEqual(states.apply(self.house, KINDS, "later")[0]["cir-08"][1]["breaker"], "15 A")

    def check(self, checks, sid="chk"):
        self.make(sid, "  - {op: set, id: cir-08, expect: {breaker: 20 A}, to: {breaker: 15 A}}\n", base="kitchen-reno")
        p = self.house / "states" / sid / "changes" / f"cs-{sid}.yml"
        p.write_text(p.read_text() + "checks:\n" + checks)

    def test_checks_hold_in_si_across_written_units(self):
        self.check("  - {id: cir-08, field: breaker, is: lt, value: 20 A}\n  - {id: cir-08, field: breaker, is: eq, value: 15 A}\n"
                   "  - {id: op-i-passage, field: width, is: ge, value: 1800 mm}\n")
        self.assertEqual(self.found(), [])

    def test_a_failing_check_names_the_element_and_field_not_the_values(self):
        self.check("  - {id: cir-08, field: breaker, is: gt, value: 15 A}\n")
        self.refused("cs-chk.yml:", "check 1: check failed", "cir-08", "breaker", " gt ")
        self.assertFalse(any("15 A" in p for p in self.found()))

    def test_a_check_sees_the_state_after_the_change_set_not_before(self):
        self.check("  - {id: cir-08, field: breaker, is: eq, value: 20 A}\n")
        self.refused("check failed")

    def test_malformed_checks_are_refused(self):
        for bad, word in (("  - {id: cir-08, field: breaker, is: near, value: 15 A}\n", "`is` must be one of"),
                          ("  - {id: cir-08, field: breaker, is: lt}\n", "takes exactly"),
                          ("  - {id: cir-99, field: breaker, is: lt, value: 15 A}\n", "no element"),
                          ("  - {id: cir-08, field: nothing, is: lt, value: 15 A}\n", "has no field"),
                          ("  - {id: cir-08, field: breaker, is: lt, value: 3 m}\n", "is a current"),
                          ("  - {id: cir-08, field: status, is: lt, value: 15 A}\n", "compares quantities"),
                          ("  - {id: cir-08, field: id, is: eq, value: cir-08}\n", "other than `id`")):
            with self.subTest(bad=bad):
                shutil.rmtree(self.house / "states" / "chk", ignore_errors=True)
                self.check(bad)
                self.refused(word)

    def test_a_check_may_compare_plain_text_for_equality(self):
        self.check("  - {id: cir-08, field: status, is: eq, value: new}\n")
        self.assertEqual(self.found(), [])

    def test_an_empty_checks_list_is_refused(self):
        self.check("  []\n")
        self.refused("checks must be a non-empty list")

    def state_checks(self, checks):
        self.make("dchk", "  - {op: set, id: cir-08, expect: {breaker: 20 A}, to: {breaker: 15 A}}\n", base="kitchen-reno")
        p = self.house / "states" / "dchk" / "state.yml"
        p.write_text(p.read_text() + "checks:\n" + checks)

    def test_state_checks_on_derived_values_hold(self):
        self.state_checks("  - {id: cir-08, derived: utilisation, is: le, value: 0.8}\n"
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
        self.assertIn("has no number", states._derived_check(
            {"id": "c", "derived": "utilisation", "is": "lt", "value": 1}, {"c": {"utilisation": {"si": None, "unit": "1"}}}))

    def test_malformed_derived_checks_are_refused(self):
        for bad, word in (("  - {id: cir-08, derived: nothing, is: lt, value: 1}\n", "no derived value"),
                          ("  - {id: cir-08, derived: utilisation, is: lt, value: 50 %}\n", "plain number"),
                          ("  - {id: cir-08, derived: load, is: lt, value: 3 m}\n", "does not fit"),
                          ("  - {id: cir-08, derived: load, is: lt}\n", "takes exactly"),
                          ("  - {id: cir-08, derived: utilisation, is: lt, value: true}\n", "plain number")):
            with self.subTest(bad=bad):
                shutil.rmtree(self.house / "states" / "dchk", ignore_errors=True)
                self.state_checks(bad)
                self.refused(word)

    def test_set_fails_on_a_mismatch_as_written(self):
        for wrong in ("1.3 m", "120 cm"):  # the same length written another way is a mismatch too
            self.change(LAYOUT, "width: 1.2 m, sill", f"width: {wrong}, sill")
            self.refused("cs-kitchen-layout.yml", "op-n-window", "'width'")
            self.change(LAYOUT, f"width: {wrong}, sill", "width: 1.2 m, sill")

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
        self.make("gone", "  - {op: remove, id: cir-07, expect: {breaker: 20 A, voltage: 120 V, panel: pnl-main}}\n")
        problems = self.refused("states/gone:", "dev-fridge.circuit")
        self.assertFalse([p for p in problems if "house-state." in p], "a temporary path reached a message")

    def test_removed_and_retired_ids_are_not_reused(self):
        add = "  - {op: add, kind: equipment, element: {id: eq-sink-kitchen, room: rm-kitchen}}\n"
        self.make("again", add, base="kitchen-reno")
        self.refused("cs-again.yml", "never reused")
        self.make("old", "  - {op: add, kind: devices, element: {id: dev-oven, room: rm-kitchen}}\n")
        self.refused("cs-old.yml", "never reused")

    def test_operation_errors(self):
        cases = {
            "unknown-id": ("{op: set, id: cir-99, expect: {notes: null}, to: {notes: x}}", "no element 'cir-99'"),
            "exists": ("{op: add, kind: circuits, element: {id: cir-07}}", "already exists"),
            "prefix": ("{op: add, kind: circuits, element: {id: dev-x}}", "needs an id starting cir-"),
            "kind": ("{op: add, kind: nothing, element: {id: cir-9}}", "unknown kind"),
            "opname": ("{op: move, id: cir-07}", "add, set or remove"),
            "key": ("{op: remove, id: cir-07, expect: {}, why: x}", "takes exactly"),
            "fields": ("{op: set, id: cir-07, expect: {breaker: 20 A}, to: {voltage: 1 V}}", "same fields"),
            "rename": ("{op: set, id: cir-07, expect: {id: cir-07}, to: {id: cir-9}}", "never `id`"),
        }
        for sid, (op, _) in cases.items():
            self.make(sid, f"  - {op}\n")
        problems = self.found()
        for sid, (_, words) in cases.items():
            self.assertTrue(any(f"cs-{sid}.yml" in p and words in p for p in problems), (sid, problems))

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

    def test_path_traversal_and_links_are_refused(self):
        for listed in ("[../../spec/structure]", "[cs-../x]", "[/etc/passwd]"):
            self.change("kitchen-reno/state.yml", "[cs-kitchen-layout, cs-kitchen-fittings]", listed)
            self.refused("changes must be a list of change-set ids")
            self.change("kitchen-reno/state.yml", listed, "[cs-kitchen-layout, cs-kitchen-fittings]")
        self.change("kitchen-reno/state.yml", "base: as-built", "base: ../..")
        self.refused("base must be")
        for sid in ("../spec", "a/b", "", "/etc"):
            with self.assertRaises(states.StateError, msg=sid):
                states.apply(self.house, KINDS, sid)
        self.change("kitchen-reno/state.yml", "base: ../..", "base: as-built")
        f = self.house / "states" / FITTINGS
        target = self.tmp / "outside.yml"
        shutil.move(f, target)
        f.symlink_to(target)
        self.refused("symlink")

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

    def test_awkward_scalars_survive_the_derived_spec(self):
        values = '{x-a: "no", x-b: "2026-01-01", x-c: "0 m", x-d: 0.0000001, x-e: "a: b", x-f: "12", x-g: true, x-h: -0.5}'
        self.make("odd", f"  - {{op: add, kind: circuits, element: {{id: cir-09, breaker: 1 A, voltage: 1 V, notes: \"1.5\", x-v: {values}}}}}\n")
        with states.derived_house(self.house, KINDS, SEALED, "odd") as view:
            written = next(c for c in spec.load_yaml(view / "spec" / "circuits.yml")["circuits"] if c["id"] == "cir-09")
        self.assertEqual(written["x-v"], {"x-a": "no", "x-b": "2026-01-01", "x-c": "0 m", "x-d": 1e-7, "x-e": "a: b",
                                          "x-f": "12", "x-g": True, "x-h": -0.5})
        self.assertEqual(written["notes"], "1.5")


class Commands(StateCase):
    def run_cli(self, cmd, **kw):
        root = self.tmp / "root"
        shutil.rmtree(root, ignore_errors=True)
        shutil.copytree(self.house, root / "fixtures" / "example", symlinks=True)
        shutil.copytree(ROOT / "schemas", root / "schemas")
        shutil.copy(ROOT / "policy.toml", root / "policy.toml")
        args = type("A", (), {"cmd": cmd, "house": "example", "level": None, "state": "kitchen-reno", **kw})()
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = cli.run_query(args, root=root)
        return code, out.getvalue(), err.getvalue()

    def test_export_plan_and_diff_take_a_state(self):
        for cmd, word in (("export", '"state": "kitchen-reno"'), ("plan", "future state kitchen-reno"), ("state-diff", "added\tcir-08")):
            code, out, err = self.run_cli(cmd)
            self.assertEqual((code, err), (0, ""), cmd)
            self.assertIn(word, out)
        self.assertEqual(self.run_cli("export", state="as-built")[1], self.run_cli("export", state=None)[1])

    def test_a_bad_state_prints_no_output(self):
        self.change(LAYOUT, "width: 1.2 m, sill", "width: 1.3 m, sill")
        for cmd in ("export", "plan", "state-diff"):
            code, out, err = self.run_cli(cmd)
            self.assertEqual((code, out), (1, ""), cmd)
            self.assertIn("op-n-window", err)
        self.assertEqual(self.run_cli("export", state="nope")[0], 1)
        self.assertEqual(self.run_cli("export", state="../x")[0], 1)

    def test_check_validates_every_state(self):
        self.change(LAYOUT, "width: 1.2 m, sill", "width: 1.3 m, sill")
        root = self.tmp / "root"
        shutil.copytree(self.house, root / "fixtures" / "example")
        shutil.copytree(ROOT / "schemas", root / "schemas")
        shutil.copy(ROOT / "policy.toml", root / "policy.toml")
        problems = cli.check(root, git_root=ROOT)
        self.assertTrue(any("op-n-window" in p for p in problems), problems)


if __name__ == "__main__":
    unittest.main()
