"""Blocks of a wall with slopes for an underside or a top."""

import math
import random
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from tools.house import geometry, walls  # noqa: E402


class Blocks(unittest.TestCase):
    """Convex ground between two heights, each a level or a slope."""

    def test_ground_is_filled_between_the_highest_and_the_lowest(self):
        square = [(0.0, 0.0), (4.0, 0.0), (4.0, 4.0), (0.0, 4.0)]
        roof, slab = [(1.0, 1.0, 0.0), (5.0, -1.0, 0.0)], (0.0, 0.0, 0.5)  # a ridge of 3 m along x = 2, over a ramp from 0 to 2 m
        found = geometry.filled(square, [slab, 0.5], roof)
        self.assertEqual(sum(geometry.convex_area(ground) for ground, _, _ in found), 14)  # none where the ramp is above the roof
        for ground, low, high in found:
            for p in ground:
                self.assertEqual((geometry.height(low, p), geometry.height(high, p)), (max(p[1] / 2, 0.5), min(1 + p[0], 5 - p[0])))
        self.assertEqual(geometry.filled(square, [3.0], roof), [])  # they only touch
        self.assertEqual(geometry.filled(square, [0.0], [2.4, 2.4]), [(square, 0.0, 2.4)])

    def test_blocks_of_any_slope_part_and_fill_what_they_filled(self):
        rng = random.Random(7)
        for _ in range(150):
            blocks = []
            for owner in range(rng.randint(2, 4)):
                turn, size, (x, y) = rng.uniform(0, 6), (rng.uniform(0.1, 1.5), rng.uniform(0.1, 1.5)), (rng.uniform(-1, 1), rng.uniform(-1, 1))
                ground = [(x + math.cos(turn) * a - math.sin(turn) * b, y + math.sin(turn) * a + math.cos(turn) * b)
                          for a, b in ((-size[0], -size[1]), (size[0], -size[1]), (size[0], size[1]), (-size[0], size[1]))]
                heights = [rng.choice((at, at + 0.2, (at, rng.uniform(-0.5, 0.5), rng.uniform(-0.5, 0.5)))) for at in (0.0, 1.0)]
                blocks += [(owner, *block) for block in geometry.filled(ground, heights[:1], heights[1:])]
            after = walls.apart(blocks)
            for _ in range(100):
                p, z = (rng.uniform(-2, 2), rng.uniform(-2, 2)), rng.uniform(-1, 2)
                before, now = (sorted(owner for owner, ground, low, high in some if geometry.within(p, ground)
                                      and geometry.height(low, p) < z < geometry.height(high, p)) for some in (blocks, after))
                self.assertEqual(len(now), min(len(before), 1), (blocks, p, z))
                self.assertLessEqual(set(now), set(before))


if __name__ == "__main__":
    unittest.main()
