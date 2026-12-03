from fractions import Fraction
import unittest

import fit
import hybrid


class CalibrationTest(unittest.TestCase):
    def test_both_axes_and_intersection(self):
        for rows, expected in (
            ([(1, 0, 1), (1, 0, 2)], (Fraction(1, 3), Fraction(4, 3), 0)),
            ([(3, 1, 4), (9, 2, 8), (2, 3, 12)], (0, 0, 4)),
            ([(4, 0, 8), (1, 4, 8), (3, 2, 9)], (0, 2, Fraction(3, 2))),
        ):
            with self.subTest(rows=rows):
                self.assertEqual(fit.fit(iter(rows)), expected)

    def test_overlapped_terms_and_zero_byte_axis(self):
        self.assertEqual(fit.overlapped([(4, 1, 8), (1, 4, 12), (3, 2, 6)]), (0, 2, 3))
        self.assertEqual(fit.overlapped([(1, 0, 1), (1, 0, 2)]), (Fraction(1, 3), Fraction(4, 3), 0))

    def test_invalid_feature_or_reference(self):
        for rows in ([], [(0, 1, 1)], [(1, -1, 1)], [(-1, 0, -1)], [(1, 0, 0)]):
            with self.subTest(rows=rows), self.assertRaises(ValueError):
                fit.fit(rows)

    def test_single_hybrid_weight_and_integer_inputs(self):
        self.assertEqual(hybrid.work_share(250_000_000), Fraction(1, 2))
        # This is the midpoint between startup and the halfway blend.
        row = (150_000_000, 250_000_000, 175_000_000)
        radius, weight = hybrid.fit(iter([row]))
        self.assertEqual((radius, weight), (0, Fraction(1, 2)))
        self.assertEqual(hybrid.price(*row[:2], weight), row[2])
        self.assertIsInstance(weight, Fraction)
        self.assertEqual(hybrid.fit([(100, 100, 100)]), (0, 0))


if __name__ == "__main__":
    unittest.main()
