"""The measuring sheet: filled in under an invented house, read back, and accepted by the commands that use it."""

import contextlib
import csv
import io
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest import mock

from support import ROOT, HouseCase

from tools.house import __main__ as cli
from tools.house import newhouse, query, sheet, spec, states, study_text, wind
from tools.house.__main__ import SEALED_SHAPES

KINDS = spec.load_kinds(ROOT / "schemas" / "kinds.toml")
PRIVATE = [shape for _, shape in SEALED_SHAPES]


STUDY = """schema_version: 1
name: As it stands
states: [as-built]
assumptions:
  - {name: stiffness, materials: [treated pine], low: 6 GPa, best: 8 GPa, high: 11 GPa, source: guess}
  - {name: bending_limit, materials: [treated pine], low: 8 MPa, best: 12 MPa, high: 16 MPa, source: guess}
  - {name: joint_stiffness, low: 1 kN/mm, best: 5 kN/mm, high: 10 kN/mm, source: guess}
  - {name: fixed_depth, low: 1 m, high: 2 m, source: guess}
loads:
  - {kind: down, on: slab-floor, low: 1 kPa, best: 2 kPa, high: 3 kPa, source: guess}
  - {kind: wind, low: 30 m/s, high: 40 m/s, terrain: open, toward: [0 deg, 90 deg], source: guess}
"""


WALLS = """schema_version: 1
rooms:
  - {id: rm-a, level: lv-1, name: Room, outline: [[0 m, 0 m], [3 m, 0 m], [3 m, 3 m], [0 m, 3 m]]}
slabs:
  - {id: slab-floor, level: lv-1, form: floor, thickness: 28 mm, on: [beam-01, beam-02],
     outline: [[0 m, 0 m], [3 m, 0 m], [3 m, 3 m], [0 m, 3 m]]}
walls:
  - {id: wall-s, level: lv-1, bounds: [rm-a], thickness: 140 mm, height: 2.4 m, path: [[0 m, 0 m], [3 m, 0 m]]}
  - {id: wall-e, level: lv-1, bounds: [rm-a], thickness: 140 mm, height: 2.4 m, path: [[3 m, 0 m], [3 m, 3 m]]}
  - {id: wall-n, level: lv-1, bounds: [rm-a], thickness: 140 mm, height: 2.4 m, path: [[3 m, 3 m], [0 m, 3 m]]}
  - {id: wall-w, level: lv-1, bounds: [rm-a], thickness: 140 mm, height: 2.4 m, path: [[0 m, 3 m], [0 m, 0 m]]}
"""


def fill(text, values, sep=","):
    """The sheet with these values typed in, by (id, field)."""
    rows = list(csv.reader(io.StringIO(text)))
    for row in rows:
        if tuple(row[:2]) in values:
            row[2] = values.pop(tuple(row[:2]))
    assert not values, f"no such rows: {values}"
    out = io.StringIO()
    csv.writer(out, delimiter=sep).writerows(rows)
    return out.getvalue()


def measured():
    out = {("level-line", "floor"): "3000"}
    for n, (x, y) in enumerate(((0, 0), (3000, 0), (0, 3000), (3000, 3000)), 1):
        i = f"post-{n:02d}"
        out |= {(i, "form"): "pile", (i, "at.x"): str(x), (i, "at.y"): str(y), (i, "shape"): "rect", (i, "width"): "250",
                (i, "depth"): "250", (i, "top"): "2705", (i, "ground"): "0"}
    for n, y in ((1, 0), (2, 3000)):
        i = f"beam-{n:02d}"
        out |= {(i, "from.x"): "0", (i, "from.y"): str(y), (i, "to.x"): "3000", (i, "to.y"): str(y), (i, "width"): "90",
                (i, "height"): "240", (i, "top"): "2945", (i, "on"): f"post-{2 * n - 1:02d} post-{2 * n:02d}"}
    out |= {("brace-01", "end1.post"): "post-01", ("brace-01", "end2.post"): "post-02", ("brace-01", "end1.from"): "125",
            ("brace-01", "end2.from"): "125", ("brace-01", "end1.height"): "300", ("brace-01", "end2.height"): "2500",
            ("brace-01", "width"): "45", ("brace-01", "depth"): "140", ("brace-01", "pulls_only"): "no"}
    for i in ("post-01", "post-02", "post-03", "post-04", "beam-01", "beam-02", "brace-01"):
        out[i, "material"] = "treated pine"
    return out


class NewHouse(HouseCase):
    def setUp(self):
        super().setUp()
        for name in ("policy.toml",):
            (self.tmp / name).write_text((ROOT / name).read_text())
        self.house = newhouse.create(self.tmp, "trial")
        self.blank = sheet.blank(self.house, {"posts": 4, "beams": 2, "braces": 1})

    def convert(self, text, date="2026-05-01"):
        return sheet.convert(self.house, text, KINDS, set(), date, private=PRIVATE)

    def files(self):
        return {p.name: p.read_text() for p in (self.house / "spec").iterdir()}

    def test_round_trip_that_the_wind_takes(self):
        self.convert(fill(self.blank, measured()))
        self.assertEqual(spec.validate_house(self.house, KINDS), [])
        elements = {i: found[3] for i, found in sheet._spec(self.house).items()}
        self.assertEqual(elements["post-02"]["at"], ["3000 mm", "0 mm"])
        self.assertEqual(elements["post-02"]["top"], "-295 mm")
        self.assertEqual(elements["brace-01"]["path"], [["125 mm", "0 mm"], ["2875 mm", "0 mm"]])
        # walls are not measured from under a house: the wind needs them beside the sheet's posts and braces
        (self.house / "spec" / "walls.yml").write_text(WALLS)
        index = query.plain_index(states.derived_house(self.house, KINDS, set(), None), KINDS)
        text = wind.render(index, [40.0], "open", index)
        self.assertIn("bld-main: ", text)
        self.assertIn("post-01", text)
        (self.house / "studies").mkdir()
        (self.house / "studies" / "as-is.yml").write_text(STUDY)
        text, refused = study_text.render(self.house, KINDS, set(), "as-is")
        self.assertFalse(refused, text)

    def test_the_same_sheet_twice_writes_nothing(self):
        filled = fill(self.blank, measured())
        self.convert(filled)
        before = self.files()
        self.assertIn("nothing written", self.convert(filled)[0])
        self.assertEqual(self.files(), before)

    def test_measured_again_keeps_the_old_value_and_reading(self):
        self.convert(fill(self.blank, measured()))
        again = sheet.blank(self.house, {})
        self.convert(fill(again, {("post-01", "width"): "10 in", ("post-02", "notes"): "soft at the foot"}), "2026-06-01")
        text = "".join(self.files().values())
        self.assertIn("width: 10 in", text)
        self.assertIn("# replaced: post-01.width was 250 mm", text)
        self.assertIn('value: 250 mm', text)
        self.assertIn('notes: "soft at the foot"', text)

    def test_an_old_sheet_read_again_on_a_later_day_writes_nothing(self):
        filled = fill(self.blank, measured())
        self.convert(filled)
        before = self.files()
        self.assertIn("nothing written", self.convert(filled, None)[0])
        self.assertEqual(self.files(), before)

    def test_another_post_on_a_brace_of_the_house_is_refused(self):
        self.convert(fill(self.blank, measured()))
        again = sheet.blank(self.house, {})
        with self.assertRaisesRegex(sheet.SheetError, "brace-01 is tied to"):
            self.convert(fill(again, {("brace-01", "end2.post"): "post-03"}))

    def test_the_two_posts_of_a_brace_swapped_are_refused(self):
        self.convert(fill(self.blank, measured()))
        again = sheet.blank(self.house, {})
        with self.assertRaisesRegex(sheet.SheetError, "brace-01 is tied to"):
            self.convert(fill(again, {("brace-01", "end1.post"): "post-02", ("brace-01", "end2.post"): "post-01"}))

    def test_the_latest_of_two_readings_of_a_day_may_be_typed_again_and_the_other_brings_the_value_back(self):
        self.convert(fill(self.blank, measured()))
        again = sheet.blank(self.house, {})
        for width in ("250", "252"):
            self.convert(fill(again, {("post-01", "width"): width}))
        before = self.files()
        self.assertIn("nothing written", self.convert(fill(again, {("post-01", "width"): "252"}), None)[0])
        self.assertEqual(self.files(), before)
        self.convert(fill(again, {("post-01", "width"): "250"}), None)
        self.assertNotIn("width: 252 mm", "".join(line for line in "".join(self.files().values()).splitlines() if "post-01," in line))

    def test_a_reading_not_recorded_again_is_named(self):
        self.convert(fill(self.blank, measured()))
        again = sheet.blank(self.house, {})
        made = self.convert(fill(again, {("post-01", "width"): "250", ("post-01", "depth"): "260"}), None)
        self.assertIn("not recorded again: post-01.width (give --date)", made)

    def test_values_that_were_all_read_before_are_named(self):
        self.convert(fill(self.blank, measured()))
        made = self.convert(fill(sheet.blank(self.house, {}), {("post-01", "width"): "250"}), None)
        self.assertIn("not recorded again: post-01.width (give --date)", made)

    def test_a_note_that_is_part_of_an_old_one_is_kept(self):
        self.convert(fill(self.blank, measured() | {("post-01", "notes"): "no rust seen"}))
        self.convert(fill(sheet.blank(self.house, {}), {("post-01", "notes"): "rust"}))
        self.assertIn('notes: "no rust seen; rust"', "".join(self.files().values()))

    def test_new_elements_are_named_and_a_tolerance_keeps_its_unit(self):
        self.assertIn("new: post-01", self.convert(fill(self.blank, measured())))
        row = next(r for r in csv.reader(io.StringIO(self.blank)) if r[:2] == ["post-01", "width"])
        self.assertEqual(row[4], "3 mm")

    def test_a_retired_id_is_not_offered_and_a_moved_column_is_refused(self):
        (self.house / "retired.yml").write_text("schema_version: 1\nretired:\n  - {id: post-01}\n")
        offered = sheet.blank(self.house, {"posts": 1}, kinds=KINDS)
        self.assertNotIn("post-01", offered)
        moved = "\n".join(line.replace(",value,", ",,value,") for line in self.blank.splitlines())
        with self.assertRaisesRegex(sheet.SheetError, "first row"):
            self.convert(moved)

    def test_semicolons_and_decimal_commas(self):
        values = measured()
        values["post-01", "width"] = "250,5"
        self.convert(fill(self.blank, values, ";"))
        self.assertIn("width: 250.5 mm", "".join(self.files().values()))

    def test_bad_input_names_the_row_and_writes_nothing(self):
        before = self.files()
        for change, why in (({("post-01", "width"): "wide"}, r"row \d+ \(post-01 width\): not a quantity"),
                            ({("post-01", "depth"): "-3"}, "above 0"),
                            ({("level-line", "floor"): ""}, "level-line floor"),
                            ({("post-01", "at.y"): ""}, "both x and y"),
                            ({("post-01", "notes"): "gate code 4471"}, "secret"),
                            ({("post-01", "shape"): "rect, base: 0 m"}, "rect or round"),
                            ({("beam-01", "on"): "post-09"}, "sheet row")):
            with self.subTest(change=change), self.assertRaisesRegex(sheet.SheetError, why):
                self.convert(fill(self.blank, measured() | change))
        self.assertEqual(self.files(), before)


class Example(HouseCase):
    def test_import_obeys_layout_for_real_houses_only(self):
        csv_path = self.tmp / "filled.csv"
        for layout in ("open", "C", "B"):
            root = self.checkout()
            self.set_layout(root, layout)
            trial = newhouse.create(root, "trial")
            before = {p: p.read_bytes() for p in (trial / "spec").iterdir()}
            for house, post in ((trial, "post-01"), (root / "fixtures/example", "post-deck-1")):
                with self.subTest(layout=layout, house=house.name), mock.patch.object(cli, "ROOT", root):
                    csv_path.write_text(fill(sheet.blank(house, {"posts": 1}), {(post, "width"): "250"}))
                    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()) as err:
                        code = cli.main(["sheet-in", str(csv_path), "--house", house.name])
                    if house == trial and layout != "B":
                        self.assertEqual({p: p.read_bytes() for p in (house / "spec").iterdir()}, before)
                        self.assertEqual(code, 1)
                        self.assertIn("nothing from a real house", err.getvalue())
                    else:
                        self.assertEqual(code, 0, err.getvalue())
                        self.assertEqual(sheet._spec(house)[post][3]["width"], "250 mm")

    def test_concurrent_imports_keep_both_readings(self):
        ready = threading.Barrier(2, timeout=1)
        validate = states.validate_states
        blank = sheet.blank(self.house, {})
        posts = ("post-deck-1", "post-deck-2")

        def together(*args):
            try:
                ready.wait()  # Without the lock both copies are ready before either is published.
            except threading.BrokenBarrierError:
                pass
            return validate(*args)

        def measure(post):
            sheet.convert(self.house, fill(blank, {(post, "width"): "95"}), KINDS, set(), "2026-05-01")

        with mock.patch.object(states, "validate_states", together), ThreadPoolExecutor(2) as pool:
            list(pool.map(measure, posts))
        items = sheet._spec(self.house)
        for post in posts:
            self.assertEqual(items[post][3]["width"], "95 mm")
            self.assertTrue(any(item.get("of") == f"{post}.width" and item["value"] == "95 mm"
                                for _, _, _, item in items.values()))


    def test_failed_publication_restores_every_file(self):
        def snapshot():
            return {p: p.read_bytes() for p in self.house.rglob("*") if p.is_file()}

        before = snapshot()
        text = fill(sheet.blank(self.house, {}), {("post-deck-1", "width"): "95"})
        replace = Path.replace

        def fail_reading(path, target):
            if target == self.house / "spec/measured-2026-05-01.yml":
                raise OSError("disk full")
            return replace(path, target)

        with mock.patch.object(Path, "replace", fail_reading), self.assertRaisesRegex(OSError, "disk full"):
            sheet.convert(self.house, text, KINDS, set(), "2026-05-01")
        self.assertEqual(snapshot(), before)

    def test_failed_restore_keeps_and_reports_the_previous_reading(self):
        text = fill(sheet.blank(self.house, {}), {("post-deck-1", "width"): "95"})
        replace = Path.replace
        attempts = []

        def disk_full(path, target):
            attempts.append((path, target))
            if len(attempts) == 1:
                return replace(path, target)
            raise OSError("disk full")

        with mock.patch.object(Path, "replace", disk_full), self.assertRaises(OSError) as error:
            sheet.convert(self.house, text, KINDS, set(), "2026-05-01")
        (_, first), (_, second), (backup, restored) = attempts
        self.assertNotEqual(first, second)
        self.assertEqual(restored, first)
        self.assertTrue(backup.is_file())
        self.assertEqual(backup.read_bytes(), (ROOT / "fixtures/example" / first.relative_to(self.house)).read_bytes())
        self.assertIn(str(backup), str(error.exception))
        self.assertIn(str(first), str(error.exception))

    def test_a_failed_lookup_of_a_backup_does_not_discard_the_previous_reading(self):
        text = fill(sheet.blank(self.house, {}), {("post-deck-1", "width"): "95"})
        replace = Path.replace
        exists = Path.exists
        attempts = []

        def disk_full(path, target):
            attempts.append(target)
            if len(attempts) == 2:
                raise OSError("disk full")
            return replace(path, target)

        def lookup_fails(path):
            return False if path.name == "old" else exists(path)

        before = {f: f.read_bytes() for f in (self.house / "spec").iterdir()}
        with mock.patch.object(Path, "replace", disk_full), mock.patch.object(Path, "exists", lookup_fails):
            with self.assertRaises(OSError):
                sheet.convert(self.house, text, KINDS, set(), "2026-05-01")
        self.assertEqual({f: f.read_bytes() for f in (self.house / "spec").iterdir()}, before)

    def test_re_measuring_updates_the_element_in_place(self):
        text = sheet.blank(self.house, {})
        sheet.convert(self.house, fill(text, {("post-deck-1", "width"): "95"}), KINDS, set(), "2026-05-01")
        self.assertEqual(sheet._spec(self.house)["post-deck-1"][3]["width"], "95 mm")
        self.assertEqual(spec.validate_house(self.house, KINDS), [])


if __name__ == "__main__":
    unittest.main()
