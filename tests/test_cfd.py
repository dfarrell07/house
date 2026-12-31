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

    def test_the_middle_line_of_an_uneven_mesh_has_every_face_that_reaches_it(self):
        # up the windward face of a cube of 2: as snapped, no two faces have their middles equally far from the line
        faces = [([(-1, y0, z), (-1, y1, z), (-1, y1, z + 1), (-1, y0, z + 1)], (-1, (y0 + y1) / 2, z + 0.5), (-1, 0, 0), cp)
                 for z, y0, y1, cp in ((0, -0.4, 0.6, 0.2), (1, -0.55, 0.45, 0.8), (1, 0.45, 1.45, 9))]
        self.assertEqual(post.centreline(faces, 2), [(0.25, 0.2), (0.75, 0.8)])

    def test_metrics(self):
        found = post.metrics([1.0, -1.0, -0.05], [1.2, -0.4, 0.04])
        self.assertAlmostEqual(found["hit_rate"], 2 / 3)
        self.assertAlmostEqual(found["fac2"], 1 / 3)
        self.assertTrue(math.isclose(post.at([(0, 0), (1, 2)], 0.5), 1))

    def test_the_code_table_of_the_house(self):
        forces, q, high = run.table(0)
        self.assertGreater(q, 0)
        self.assertGreater(high, 4)
        self.assertGreater(forces["walls"][1][0], 0)
        self.assertLessEqual({"walls", "roof", "floor", "posts"}, set(forces))

    def test_a_diagonal_wind_takes_both_ways_beside_it(self):
        walls, across = run.table(45)[0]["walls"][0], (run.table(0)[0]["walls"][0], run.table(90)[0]["walls"][0])
        self.assertNotAlmostEqual(walls[1], 0, 1)  # not only along the wind
        self.assertAlmostEqual(math.hypot(*walls[:2]), 0.75 * math.hypot(*(w[0] for w in across)), 3)

    def test_all_three_meshes_are_written_without_an_engine(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        with mock.patch.object(run, "OUT", Path(tmp.name)):
            self.assertEqual(run.validate("full", "none", Path(tmp.name) / "no.csv"), 0)
        self.assertEqual(sorted(p.name for p in Path(tmp.name).iterdir()), ["cube-coarse", "cube-full", "cube-medium"])

    def test_cases_are_written_without_an_engine(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        out = Path(tmp.name)
        with mock.patch.object(run, "OUT", out):
            self.assertEqual(run.house("smoke", "none", (45,)), 0)
            self.assertEqual(run.validate("smoke", "none", out / "no.csv"), 0)
        self.assertTrue((out / "house-smoke-045" / "Allrun").exists())
