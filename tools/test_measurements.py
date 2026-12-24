"""CPU checks for arc positions, seam signs and screen placement."""

import unittest

import numpy as np

from Qianyi.render_core.measurements import place, polyline, seam_text


class MeasurementTests(unittest.TestCase):
    def test_arc_midpoint_not_sample_midpoint(self):
        length, mid, normal = polyline([(0, 0), (0, 0), (1, 0), (2, 0), (2, 8)])
        self.assertEqual(length, 10)
        np.testing.assert_allclose(mid, (2, 3))
        np.testing.assert_allclose(normal, (-1, 0))

    def test_empty_or_degenerate(self):
        for points in ([], [(0, 0)], [(3, 4)] * 3, [(1, 2), (np.inf, 0)]):
            self.assertIsNone(polyline(points))

    def test_reverse_and_zero(self):
        self.assertEqual(seam_text(-100, -95, 1), "A 100.0   B 95.0   Δ -5.0 mm   B/A 0.950")
        self.assertNotIn("B/A", seam_text(0, 4, 0))
        self.assertNotIn("-0.0", seam_text(100, 99.99999, 1))

    def test_collision_and_clip(self):
        occupied = [(95, 75, 105, 100)]
        for _ in range(3):
            self.assertIsNotNone(place((100, 80), (0, 1), (72, 16), (200, 160), occupied))
        for i, (l, b, r, t) in enumerate(occupied):
            self.assertTrue(l >= 0 and b >= 0 and r <= 200 and t <= 160)
            for a, c, x, y in occupied[:i]:
                self.assertTrue(l > x or b > y or r < a or t < c)
        self.assertIsNone(place((-1, 0), (0, 1), (40, 20), (200, 160), []))
        self.assertIsNone(place((20, 20), (0, 1), (500, 20), (200, 160), []))


if __name__ == "__main__":
    unittest.main()
