"""The generators of cfd/, without OpenFOAM."""

import math
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from cfd import case, geometry, post, run

# a face at x = 0 whose area points along +x, into the building, as OpenFOAM writes it
FACE = """# vtk DataFile Version 2.0
x
ASCII
DATASET POLYDATA
POINTS 4 float
0 0 0  0 1 0  0 1 1  0 0 1
POLYGONS 1 5
4 0 1 2 3
CELL_DATA 1
FIELD attributes 1
p 1 1 float
50
"""


class Generators(unittest.TestCase):
    def test_the_house_stands_clear_of_the_ground_and_turns_with_the_wind(self):
        patches, _ = geometry.stilt(0)
        self.assertEqual(set(patches), {"walls", "roof", "floor", "posts", "neighbours"})
        self.assertAlmostEqual(geometry.bounds({"f": patches["floor"]})[0][2], 2.2)  # ground 2.5 m down, a floor of 0.3 m
        self.assertAlmostEqual(geometry.bounds(patches)[0][2], 0)
        turned, _ = geometry.stilt(90)
        (low, high), (a, b) = geometry.bounds({"f": patches["floor"]}), geometry.bounds({"f": turned["floor"]})
        self.assertAlmostEqual(b[0] - a[0], high[1] - low[1])

    def test_a_case_has_a_field_for_every_patch(self):
        files = case.files(geometry.cube(6), 6, 10, 0.01, "smoke")
        self.assertIn('"(cube)"', files["0/U"])
        self.assertIn("solid cube", files["constant/triSurface/body.stl"])
        self.assertIn("simpleFoam > log", files["Allrun"])

    def test_cp_and_force_of_a_face_read_from_vtk(self):
        faces = post.cells(post.vtk(FACE), 50)
        self.assertEqual(faces[0][3], 1)
        for got, want in zip(post.force(faces), (1, 0, 0), strict=True):
            self.assertAlmostEqual(got, want)
        self.assertIn("<polygon", post.svg(faces, 30))

    def test_metrics(self):
        found = post.metrics([1.0, -1.0, -0.05], [1.2, -0.4, 0.04])
        self.assertAlmostEqual(found["hit_rate"], 2 / 3)
        self.assertAlmostEqual(found["fac2"], 1 / 3)
        self.assertTrue(math.isclose(post.at([(0, 0), (1, 2)], 0.5), 1))

    def test_the_code_table_of_the_house(self):
        forces, q = run.table(0, (5, -3.5))
        self.assertGreater(q, 0)
        self.assertGreater(forces["walls"][1][0], 0)
        self.assertLessEqual({"walls", "roof", "floor", "posts"}, set(forces))

    def test_cases_are_written_without_an_engine(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        out = Path(tmp.name)
        with mock.patch.object(run, "OUT", out):
            self.assertEqual(run.house("smoke", "none", (45,)), 0)
            self.assertEqual(run.validate("smoke", "none", out / "no.csv"), 0)
        self.assertTrue((out / "house-smoke-045" / "Allrun").exists())
