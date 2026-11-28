from fractions import Fraction
import unittest

import replay


class CalibrationTests(unittest.TestCase):
    def fit(self, rows):
        return replay.fit([tuple(map(Fraction,r)) for r in rows])

    def test_positive_exact_fit(self):
        self.assertEqual(self.fit([[-7,1,2],[-5,3,1]]), ((Fraction(3,5),Fraction(16,5)),0))

    def test_optimum_on_boundary(self):
        self.assertEqual(self.fit([[2,1,0],[-3,0,1]]), ((0,3),4))

    def test_collinear_tie_uses_smallest_byte_price(self):
        self.assertEqual(self.fit([[-2,1,1],[-4,2,2]]), ((0,2),0))
        self.assertEqual(self.fit([[1,0,0],[0,0,0]]), ((0,0),1))
