"""Evidence and measurements: media fingerprints, dated and hashed fields, measurements checked against adopted values."""

import copy
import shutil
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from test_schema import KINDS, HouseCase  # noqa: E402

from tools.house import __main__ as cli  # noqa: E402
from tools.house import spec, units  # noqa: E402


class Media(HouseCase):
    def test_fixture_is_valid(self):
        self.assertEqual(self.problems(), [])

    def test_bad_hash_refused(self):
        good = "sha256: " + "0" * 64
        for bad in ("abc", "G" * 64, "A" * 64, "0" * 63, "0" * 65, "'" + "0" * 64 + " '"):
            self.edit("structure.yml", good, f"sha256: {bad}")
            self.has("med-kitchen-wall.sha256", "64 lowercase hex")
            self.edit("structure.yml", f"sha256: {bad}", good)

    def test_bad_dates_refused(self):
        for bad in ("2026-13-01", "2026-02-30", "01/12/2026", "2026-1-1", "20261201", "yesterday", "'2026-12-01T10:00'"):
            self.edit("structure.yml", "taken: 2026-12-01", f"taken: {bad}")
            self.has("med-kitchen-wall.taken", "YYYY-MM-DD")
            self.edit("structure.yml", f"taken: {bad}", "taken: 2026-12-01")

    def test_of_must_name_existing_plain_elements(self):
        self.edit("structure.yml", "of: [wall-n-01, rm-kitchen]", "of: [wall-n-01, wall-zzz]")
        self.has("med-kitchen-wall.of[1]", "no element 'wall-zzz'")

    def test_of_may_not_point_at_a_sealed_kind(self):
        self.edit("structure.yml", "of: [wall-n-01, rm-kitchen]", "of: [cam-front]")
        self.has("med-kitchen-wall.of[0]", "sealed")

    def test_unknown_form_and_missing_fields(self):
        self.edit("structure.yml", "form: invoice", "form: video")
        self.has("med-kitchen-wall.form", "is not one of")
        self.edit("structure.yml", "    taken: 2026-12-01\n    of:", "    of:")
        self.has("med-kitchen-wall", "missing required field 'taken'")

    def test_a_path_or_exif_field_is_not_declared(self):
        self.edit("structure.yml", "    form: invoice\n", "    form: invoice\n    path: IMG_001.jpg\n")
        self.has("med-kitchen-wall", "unknown field 'path'")

    def test_any_ref_is_valid_only_where_declared(self):
        kinds = copy.deepcopy(KINDS)
        kinds["media"]["fields"]["of"]["ref"] = "zzz"
        self.assertTrue(any("not a kind prefix" in p for p in spec.validate_kinds(kinds)))


class Measurements(HouseCase):
    def test_adopted_value_within_tolerance_passes(self):
        self.assertEqual(self.problems(), [])  # 140 mm adopted, 141 mm +- 2 mm measured

    def test_adopted_value_outside_tolerance_refused(self):
        self.edit("structure.yml", "value: 141 mm", "value: 150 mm")
        msg = self.has("wall-n-01.thickness", "latest measurement ms-wall-n-01-thickness")
        self.assertIn("structure.yml", msg)

    def add_reading(self, mid, value, on):
        self.edit("structure.yml", "measurements:\n",
                  f"measurements:\n  - {{id: {mid}, of: wall-n-01.thickness, value: {value}, tol: 2 mm, on: {on}}}\n")

    def test_only_the_newest_measurement_decides(self):
        # ids sorting before and after the fixture's ms-wall-n-01-thickness (2026-12-01): the date decides, not the order read
        for mid in ("ms-a-newer", "ms-z-newer"):
            with self.subTest(mid=mid):
                self.setUp()
                self.edit("structure.yml", "value: 141 mm", "value: 150 mm")
                self.add_reading(mid, "139 mm", "2026-12-05")
                self.assertEqual(self.problems(), [])
                self.edit("structure.yml", "value: 139 mm", "value: 100 mm")
                self.has("wall-n-01.thickness", mid)

    def test_an_older_reading_does_not_decide_whatever_its_id(self):
        for mid in ("ms-a-older", "ms-z-older"):
            with self.subTest(mid=mid):
                self.setUp()
                self.add_reading(mid, "100 mm", "2026-11-01")
                self.assertEqual(self.problems(), [])

    def test_two_readings_on_the_newest_day_must_both_agree(self):
        for mid in ("ms-a-same-day", "ms-z-same-day"):
            with self.subTest(mid=mid):
                self.setUp()
                self.add_reading(mid, "100 mm", "2026-12-01")
                self.has("wall-n-01.thickness", mid)

    def test_tolerance_may_be_in_other_units_of_the_same_dimension(self):
        self.edit("structure.yml", "tol: 2 mm", "tol: 0.1 in")
        self.assertEqual(self.problems(), [])
        self.edit("structure.yml", "tol: 0.1 in", "tol: 0.01 in")  # 0.254 mm: 140 is 1 mm off
        self.has("wall-n-01.thickness", "latest measurement")

    def test_exactly_on_the_tolerance_passes(self):
        self.edit("structure.yml", "value: 141 mm", "value: 142 mm")
        self.assertEqual(self.problems(), [])

    def test_negative_tolerance_and_wrong_dimension_refused(self):
        self.edit("structure.yml", "tol: 2 mm", "tol: -2 mm")
        self.has("ms-wall-n-01-thickness.tol", "negative")
        self.edit("structure.yml", "tol: -2 mm", "tol: 2 A")
        self.has("ms-wall-n-01-thickness", "expected length")
        self.edit("structure.yml", "value: 141 mm", "value: '141'")
        self.has("ms-wall-n-01-thickness", "not a quantity")
        self.edit("structure.yml", "value: '141'", "value: 141")
        self.has("ms-wall-n-01-thickness.value", "must be text")
        self.assertEqual(len([p for p in self.problems() if "ms-wall-n-01-thickness" in p]), 1)

    def test_of_must_name_an_element_and_a_single_quantity_field(self):
        for bad, word in (("wall-zzz.thickness", "no element"), ("wall-n-01.colour", "no single quantity field"),
                          ("wall-n-01.bounds", "no single quantity field"), ("wall-n-01.name", "no single quantity field"),
                          ("wall-n-01", "<element id>.<field>"), ("wall-n-01.thickness.x", "<element id>.<field>"),
                          ("Wall-N-01.thickness", "<element id>.<field>")):
            self.edit("structure.yml", "of: wall-n-01.thickness", f"of: {bad}")
            self.has("ms-wall-n-01-thickness.of", word)
            self.edit("structure.yml", f"of: {bad}", "of: wall-n-01.thickness")

    def test_measurement_of_a_field_the_element_leaves_out_is_fine(self):
        self.edit("structure.yml", "of: wall-n-01.thickness", "of: rm-kitchen.height")
        self.edit("structure.yml", "value: 141 mm", "value: 2.4 m")
        self.edit("structure.yml", "    height: 8 ft\n", "")
        self.assertEqual(self.problems(), [])

    def test_temperature_tolerance_is_a_difference(self):
        self.assertEqual(units.delta_si("0.5 degC", "temperature"), units.to_si("0.5 K", "temperature"))
        self.assertEqual(units.delta_si("9 degF", "temperature"), 5)

    def test_evidence_must_be_media(self):
        self.edit("structure.yml", "evidence: [med-kitchen-wall]", "evidence: [rm-kitchen]")
        self.has("ms-wall-n-01-thickness.evidence[0]", "not a med- id")

    def test_by_is_a_role_from_the_list_not_a_name(self):
        self.edit("structure.yml", "by: owner", "by: Alex Example")
        self.assertNotIn("Alex", self.has("ms-wall-n-01-thickness.by", "owner"))
        self.edit("structure.yml", "by: Alex Example", "by: surveyor")
        self.assertEqual(self.problems(), [])


class Hostile(HouseCase):
    """Odd or huge values give reported problems, never a traceback or a hang."""

    def test_hostile_measurement_values_are_reported_not_raised(self):
        huge = "9" * 5000
        for old, new in [
            ("value: 141 mm", f"value: {huge} mm"),
            ("value: 141 mm", f"value: 0.{'1' * 3000} mm"),
            ("tol: 2 mm", f"tol: {huge} mm"),
            ("tol: 2 mm", "tol: -1 mm"),
            ("of: wall-n-01.thickness", "of: " + "a-b" * 5000),
            ("of: wall-n-01.thickness", "of: [1, 2]"),
            ("of: wall-n-01.thickness", "of: {a: 1}"),
            ("value: 141 mm", "value: [141]"),
            ("on: 2026-12-01", "on: 99999-12-01"),
            ("on: 2026-12-01", "on: 2026-02-30"),
        ]:
            with self.subTest(new=new[:40]):
                self.edit("structure.yml", old, new)
                try:
                    self.problems()  # must not raise
                finally:
                    self.edit("structure.yml", new, old)

    def test_a_flow_disagreement_is_reported_with_the_written_units(self):
        self.edit("structure.yml", "of: wall-n-01.thickness", "of: eq-sink-kitchen.flow")
        self.edit("structure.yml", "value: 141 mm", "value: 20 L/min")
        self.edit("structure.yml", "tol: 2 mm", "tol: 1 L/min")
        self.has("eq-sink-kitchen.flow", "20 L/min ± 1 L/min")

    def test_a_bad_date_does_not_hide_an_older_reading(self):
        self.edit("structure.yml", "value: 141 mm", "value: 150 mm")
        self.edit("structure.yml", "    evidence: [med-kitchen-wall]\n",
                  "    evidence: [med-kitchen-wall]\n  - id: ms-z\n    of: wall-n-01.thickness\n    value: 140 mm\n"
                  "    tol: 1 mm\n    on: 2026-02-30\n    by: owner\n")
        self.has("ms-z.on")
        self.has("wall-n-01.thickness", "ms-wall-n-01-thickness")

    def test_a_bad_tolerance_is_reported_on_its_own_line(self):
        self.edit("structure.yml", "tol: 2 mm", "tol: 2 A")
        self.assertRegex(self.has("expected length"), r"structure\.yml:\d+")
        line = next(i for i, t in enumerate((self.house / "spec" / "structure.yml").read_text().splitlines(), 1) if "tol: 2 A" in t)
        self.has(f"structure.yml:{line}", "expected length")

    def test_huge_difference_message_does_not_overflow(self):
        self.edit("structure.yml", "value: 141 mm", f"value: 1{'0' * 300} m")
        self.edit("structure.yml", "tol: 2 mm", "tol: 1 mm")
        self.assertIsInstance(self.problems(), list)


class FingerprintsAreNotWarnings(HouseCase):
    def test_a_media_hash_gives_no_value_shape_warning_but_a_loose_hex_run_does(self):
        root = self.tmp / "root"
        shutil.copytree(self.house, root / "fixtures" / "example")
        shutil.copy(ROOT / "policy.toml", root / "policy.toml")
        rel = "fixtures/example/spec/structure.yml"
        self.assertEqual(cli.warnings(root, [rel]), [])
        path = root / rel
        path.write_text(path.read_text() + "# " + "ab" * 20 + "\n")
        self.assertTrue(any("hex run" in w for w in cli.warnings(root, [rel])))
        path.write_text(path.read_text().replace("sha256: " + "0" * 64, "x-note: " + "ab" * 20))
        self.assertTrue(any("hex run" in w for w in cli.warnings(root, [rel])))


if __name__ == "__main__":
    unittest.main()
