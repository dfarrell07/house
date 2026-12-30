"""Evidence and measurements: media fingerprints, dated and hashed fields, measurements checked against adopted values."""

import unittest

from support import HouseCase

from tools.house import __main__ as cli

HUGE = "9" * 5000
THICKNESS = "of: wall-n-01.thickness"


class Media(HouseCase):
    def test_the_hash_and_the_date_have_one_form(self):
        for good, bads, why in (
                ("sha256: " + "0" * 64, ("abc", "G" * 64, "A" * 64, "0" * 63, "0" * 65, "'" + "0" * 64 + " '"), "64 lowercase hex"),
                ("taken: 2026-12-01", ("2026-13-01", "2026-02-30", "01/12/2026", "2026-1-1", "20261201", "'20261201'", "'2026-W49-2'",
                                       "'2026-12-01T10:00'", "[]"), "YYYY-MM-DD")):
            field = good.split(": ")[0]
            for bad in bads:
                with self.subTest(bad=bad), self.edited("structure.yml", good, f"{field}: {bad}"):
                    self.one(f"med-kitchen-wall.{field}", why)

    def test_it_names_plain_elements_only(self):
        self.edit("structure.yml", "of: [wall-n-01, rm-kitchen]", "of: [wall-zzz, cam-front]")
        self.has("med-kitchen-wall.of[0]", "no element 'wall-zzz'")
        self.has("med-kitchen-wall.of[1]", "plain data cannot refer to a sealed kind")

    def test_the_place_of_the_file_is_not_a_field(self):
        self.edit("structure.yml", "    form: invoice\n", "    form: invoice\n    path: IMG_001.jpg\n")
        self.one("med-kitchen-wall: unknown field 'path'")


class Measurements(HouseCase):
    def reading(self, mid, value, on):
        """The edit that adds a reading."""
        return "structure.yml", "measurements:\n", f"measurements:\n  - {{id: {mid}, {THICKNESS}, value: {value}, tol: 2 mm, on: {on}}}\n"

    def test_the_adopted_value_lies_within_the_tolerance(self):
        for old, new, good in (("value: 141 mm", "value: 142 mm", True), ("value: 141 mm", "value: 142.1 mm", False),
                               ("value: 141 mm", "value: 138 mm", True), ("value: 141 mm", "value: 137.9 mm", False),
                               ("tol: 2 mm", "tol: 0.1 in", True), ("tol: 2 mm", "tol: 0.01 in", False), ("tol: 2 mm", "tol: 0 mm", False)):
            with self.subTest(new=new), self.edited("structure.yml", old, new):
                if good:
                    self.fine()
                else:
                    self.one("structure.yml", "wall-n-01.thickness is 140 mm but the latest measurement ms-wall-n-01-thickness reads")

    def test_the_readings_of_the_newest_day_decide_whatever_their_ids(self):
        for mid in ("ms-a", "ms-z"):  # read before and after the ms-wall-n-01-thickness of the example, which is of 2026-12-01
            for value, on, good in (("100 mm", "2026-11-01", True), ("100 mm", "2026-12-01", False), ("100 mm", "2026-12-05", False),
                                    ("139 mm", "2026-12-05", True)):
                with self.subTest(mid=mid, on=on), self.edited(*self.reading(mid, value, on)):
                    if good:
                        self.fine()
                    else:
                        self.one("wall-n-01.thickness", mid)
        self.edit("structure.yml", "value: 141 mm", "value: 150 mm")  # the old reading disagrees, a newer one does not
        self.edit(*self.reading("ms-a", "139 mm", "2026-12-05"))
        self.fine()

    def test_a_reading_off_a_photo_or_a_scan(self):
        for method in ("photo", "scan"):
            with self.subTest(method), self.edited("structure.yml", "method: caliper", f"method: {method}"):
                self.fine()

    def test_a_bad_date_does_not_hide_an_older_reading(self):
        self.edit("structure.yml", "value: 141 mm", "value: 150 mm")
        self.edit(*self.reading("ms-z", "140 mm", "2026-02-30"))
        self.has("ms-z.on", "YYYY-MM-DD")
        self.has("wall-n-01.thickness", "ms-wall-n-01-thickness")

    def test_a_value_and_a_tolerance_of_the_wrong_shape_are_reported_once(self):
        for old, new, *words in (("tol: 2 mm", "tol: -2 mm", "ms-wall-n-01-thickness.tol must not be negative"),
                                 ("tol: 2 mm", "tol: 2 A", "ms-wall-n-01-thickness", "expected length"),
                                 ("tol: 2 mm", f"tol: {HUGE} mm", "not a quantity"),
                                 ("value: 141 mm", "value: '141'", "ms-wall-n-01-thickness", "not a quantity"),
                                 ("value: 141 mm", "value: 141", "ms-wall-n-01-thickness.value", "must be text"),
                                 ("value: 141 mm", "value: [141]", "ms-wall-n-01-thickness.value", "must be text"),
                                 ("value: 141 mm", f"value: {HUGE} mm", "not a quantity"),
                                 ("value: 141 mm", f"value: 0.{'1' * 3000} mm", "wall-n-01.thickness is 140 mm but"),
                                 ("value: 141 mm", f"value: 1{'0' * 400} m", "wall-n-01.thickness is 140 mm but"),
                                 ("on: 2026-12-01", "on: 99999-12-01", "ms-wall-n-01-thickness.on", "YYYY-MM-DD")):
            with self.subTest(new=new[:40]), self.edited("structure.yml", old, new):
                self.assertRegex(self.one(*words), r"structure\.yml:\d+: ")
        with self.edited("structure.yml", "tol: 2 mm", "tol: 2 A"):
            line = next(i for i, t in enumerate((self.house / "spec" / "structure.yml").read_text().splitlines(), 1) if "tol: 2 A" in t)
            self.one(f"structure.yml:{line}: ")

    def test_it_names_one_quantity_of_an_element(self):
        for bad, *words in (("wall-zzz.thickness", "no element 'wall-zzz'"), ("wall-n-01.colour", "walls has no single quantity field 'colour'"),
                            ("wall-n-01.bounds", "no single quantity field"), ("wall-n-01.name", "no single quantity field"),
                            ("wall-n-01.bulges", "no single quantity field"),
                            *((of, "must be <element id>.<field>") for of in ("wall-n-01", "wall-n-01.thickness.x", "Wall-N-01.thickness", "a-b" * 5000))):
            with self.subTest(of=bad[:30]), self.edited("structure.yml", THICKNESS, f"of: {bad}"):
                self.one("ms-wall-n-01-thickness.of", *words)
        for bad in ("[1, 2]", "{a: 1}"):
            with self.subTest(of=bad), self.edited("structure.yml", THICKNESS, f"of: {bad}"):
                self.has("ms-wall-n-01-thickness.of", "must be text")

    def test_a_field_that_the_element_leaves_out_is_not_compared(self):
        self.edit("structure.yml", THICKNESS, "of: rm-kitchen.height")
        self.edit("structure.yml", "value: 141 mm", "value: 9 m")
        self.has("rm-kitchen.height is 8 ft but")
        self.edit("structure.yml", "    height: 8 ft\n", "")
        self.fine()

    def test_a_disagreement_is_reported_in_the_units_as_written(self):
        self.edit("structure.yml", THICKNESS, "of: eq-sink-kitchen.flow")
        self.edit("structure.yml", "value: 141 mm", "value: 20 L/min")
        self.edit("structure.yml", "tol: 2 mm", "tol: 1 L/min")
        self.one("systems.yml", "eq-sink-kitchen.flow is 8 L/min", "20 L/min ± 1 L/min")

    def test_evidence_is_media_and_by_is_a_role(self):
        self.edit("structure.yml", "evidence: [med-kitchen-wall]", "evidence: [rm-kitchen]")
        self.has("ms-wall-n-01-thickness.evidence[0]", "not a med- id")
        self.edit("structure.yml", "by: owner", "by: Alex Example")
        self.assertNotIn("Alex", self.has("ms-wall-n-01-thickness.by", "is not one of owner, "))


class FingerprintsAreNotWarnings(HouseCase):
    def test_a_media_hash_gives_no_value_shape_warning_but_a_loose_hex_run_does(self):
        root = self.checkout()
        rel = "fixtures/example/spec/structure.yml"
        self.assertEqual(cli.warnings(root, [rel]), [])
        path = root / rel
        good = path.read_text()
        for text in (good + "# " + "ab" * 20 + "\n", good.replace("sha256: " + "0" * 64, "x-note: " + "ab" * 20)):
            path.write_text(text)
            self.assertTrue(any("hex run" in w for w in cli.warnings(root, [rel])), text[-60:])


if __name__ == "__main__":
    unittest.main()
