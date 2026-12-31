"""The file of a study: what `make check` says of it."""

import subprocess
from unittest import mock

from support import KINDS, SEALED
from test_studies import StudyCase

from tools.house import studies, study_file


class File(StudyCase):
    def test_the_example_passes(self):
        self.assertEqual(self.told(), [])

    def test_what_is_wrong_is_said_at_its_line(self):
        limit = "low: 8 MPa, best: 12 MPa, high: 16 MPa, source: guess"
        gust, flood = "kind: wind, low: 40 m/s, high: 40 m/s, terrain: sea, source: guess", "kind: water, low: 1 m, high: 1 m, waves: none, source: guess"
        for old, new, words in (
                ("states: [as-built, deck-post]", "states: [as-built, deck-pots]", "there is no state 'deck-pots'"),
                ("states: [as-built, deck-post]", "states: [as-built, as-built]", "'as-built' is there twice"),
                ("states: [as-built, deck-post]", "states: []", "must not be empty"),
                ("states: [as-built, deck-post]", "states: as-built", "must be a list"),
                ("states: [as-built, deck-post]", f"states: [{', '.join(f's{n}' for n in range(11))}]", "more than 10"),
                ("states: [as-built, deck-post]", "states: [as-built, [deck-post]]", "must be text"),
                ("name: stiffness", "name: strength", "is not one of stiffness, bending_limit, joint_stiffness, fixed_depth"),
                (limit, "low: 8 MPa, high: 16 MPa", "missing required field 'source'"),
                (limit, "low: 8 MPa, high: 16 MPa, source: ''", "where the numbers come from"),
                (limit, "low: 8 MPa, high: 16 MPa, source: TODO", "TODO"),
                (limit, "low: 8 MPa, source: guess", "missing required field 'high'"),
                (limit, "low: 18 MPa, high: 16 MPa, source: guess", "goes from `low` over `best` to `high`"),
                (limit, "low: 8 MPa, best: 17 MPa, high: 16 MPa, source: guess", "goes from `low` over `best` to `high`"),
                (limit, "low: 8 m, high: 16 MPa, source: guess", "the value is a length, expected pressure"),
                (limit, "low: 8, high: 16 MPa, source: guess", "must be text"),
                (limit, "low: -8 MPa, high: 16 MPa, source: guess", "outside min"),
                (limit, "low: 8 MPa, high: 16000 GPa, source: guess", "outside max"),
                (limit, f"low: 8 MPa, high: {'9' * 20} GPa, source: guess", "outside max"),
                ("name: joint_stiffness, low", "name: joint_stiffness, materials: [treated pine], low", "`materials` goes with stiffness, bending_limit and density"),
                ("name: bending_limit, materials: [treated pine]", "name: bending_limit", "`materials` goes with"),
                ("name: bending_limit, materials: [treated pine]", "name: stiffness, materials: [oak, treated pine]", "stiffness is given twice"),
                ("kind: down", "kind: lift", "is not one of down, up, push"),
                ("kind: down,", "kind: up, toward: [0 deg],", "a load down or up does not"),
                ("kind: down,", "kind: down, toward: [],", "a load down or up does not"),
                ("kind: down,", "kind: up, toward: [],", "a load down or up does not"),
                ("kind: down,", "kind: down, case: [],", "`case` is empty"),
                ("kind: down,", "kind: down, case: [storm, ''],", "`case` is empty"),
                ("kind: down,", "kind: down, case: 3,", "study.loads[0].case: must be a list, got a number"),
                ("name: bending_limit, materials: [treated pine]", "name: density, materials: [treated pine], of: [slab-deck]", "`materials` goes with"),
                ("name: bending_limit, materials: [treated pine]", "name: bending_limit, of: [slab-deck]", "`materials` goes with"),
                ("name: bending_limit, materials: [treated pine], low: 8 MPa, best: 12 MPa, high: 16 MPa", "name: density, of: [], low: 1 kg/m3, high: 2 kg/m3",
                 "`of` is empty"),
                ("name: bending_limit, materials: [treated pine], low: 8 MPa, best: 12 MPa, high: 16 MPa",
                 "name: density, of: [beam-deck], low: 1 kg/m3, high: 2 kg/m3", "is `of` slabs, walls and roofs"),
                ("loads:\n", "loads:\n  - {kind: weight, case: storm}\n", "a weight has nothing else"),
                (self.text[self.text.index("loads:\n"):], "loads:\n  - {kind: weight}\n", "or a stiff floor is on"),
                ("kind: down, on: slab-deck,", "kind: down,", "missing required field 'on'"),
                ("kind: down, on: slab-deck", "kind: down, on: slab-dock", "no element 'slab-dock'"),
                ("kind: down, on: slab-deck", "kind: down, on: slab-footing-3", "'slab-footing-3' is not there in 'as-built'"),
                ("kind: down, on: slab-deck", "kind: down, on: rm-living", "is `on` a slab, a wall or a roof"),
                ("kind: down, on: slab-deck", "kind: down, on: roof-main", "one for each area"),
                ("kind: down,", "kind: push, toward: [90 deg],", "expected force"),
                ("loads:\n", "loads:\n  - {kind: down, on: slab-deck, low: 1 kPa, high: 1 kPa, source: guess}\n",
                 ":12: study: there is another such load on the same element: give each a `name`"),
                ("kind: down,", "name: stiffness of treated pine, kind: down,", "has the `name` of an assumption"),
                ("loads:\n", f"loads:\n  - {{name: one, {gust}}}\n  - {{name: two, toward: [0 deg], {gust}}}\n",
                 "two loads of the kind wind go the same way without a `case`, where they would add up"),
                ("loads:\n", f"loads:\n  - {{name: one, case: storm, toward: [0 deg], {flood}}}\n  - {{name: two, toward: [90 deg, 0 deg], {flood}}}\n",
                 "two loads of the kind water go the same way in the case 'storm'"),
                ("kind: down,", "kind: down, toward: [0 deg],", "a push goes `toward`"),
                ("toward: [0 deg, 90 deg, 180 deg, 270 deg], ", "", "a push goes `toward`"),
                ("[0 deg, 90 deg, 180 deg, 270 deg]", "[north]", "not a quantity"),
                ("[0 deg, 90 deg, 180 deg, 270 deg]", f"[{', '.join(['0 deg'] * 37)}]", "more than 36"),
                ("[0 deg, 90 deg, 180 deg, 270 deg]", "[120.0001 deg, 120.0002 deg]", "goes `toward` one direction twice"),
                ("[0 deg, 90 deg, 180 deg, 270 deg]", "[0 deg, 360 deg]", "goes `toward` one direction twice"),
                ("low: 1 kN, high: 3 kN", "low: 1 kPa, high: 3 kPa", "the value is a pressure, expected force"),
                ("stiff_floors:\n  - {on: slab-deck", "stiff_floors:\n  - {on: beam-deck", "is not a slab- id"),
                ("name: Third deck post", "address: somewhere", "belongs in sealed data only"),
                ("name: Third deck post", "true_north: 3 deg", "belongs in sealed data only"),
                ("name: Third deck post", "wind: strong", "unknown field 'wind'"),
                ("schema_version: 1", "schema_version: 2", "needs schema_version: 1"),
                ("loads:\n", "loads: 3\nx-loads:\n", "must be a list"),
                ("loads:\n", "loads: [3]\nx-loads:\n", "must be a mapping")):
            with self.subTest(new[:80]):
                self.study((old, new))
                found = self.told()
                self.assertTrue(any(words in p for p in found), found)
                self.assertTrue(all(str(self.file) in p for p in found))
                with self.assertRaises(study_file.StudyError):
                    studies.build(self.house, KINDS, SEALED, "deck-post")

    def test_a_folder_holds_only_studies(self):
        for name in ("Upper.yml", "other.yaml", "nested/a.yml"):
            with self.subTest(name):
                path = self.house / "studies" / name
                path.parent.mkdir(exist_ok=True)
                path.write_text(self.text)
                self.assertTrue(any("holds one <slug>.yml" in p for p in self.told()))
                path.unlink()
                if "/" in name:
                    path.parent.rmdir()
        link = self.house / "studies" / "link.yml"
        link.symlink_to(self.file)
        self.assertTrue(any("holds one <slug>.yml" in p for p in self.told()))
        with self.assertRaisesRegex(study_file.StudyError, "symlink"):
            studies.build(self.house, KINDS, SEALED, "link")
        for name in ("../x", "nothing", "", "A"):
            with self.assertRaises(study_file.StudyError):
                studies.build(self.house, KINDS, SEALED, name)

    def test_check_reads_the_studies(self):
        self.study(("name: Third deck post", "wind: strong"))
        from tools.house import __main__ as cli
        root = self.checkout()
        subprocess.run(["git", "init", "-q", str(root)], check=True)
        with mock.patch.object(cli.policy, "tracked", return_value=[]), mock.patch.object(cli.foundation, "check_all", return_value=[]):
            self.assertTrue(any("unknown field 'wind'" in p for p in cli.check(root)))
