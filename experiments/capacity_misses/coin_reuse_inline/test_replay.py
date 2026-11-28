from fractions import Fraction
import unittest

import replay


class CostTests(unittest.TestCase):
    def test_median_and_pairing(self):
        self.assertEqual(replay.cost([20,50,10],[90,40,80],[25,29,10]),(Fraction(5,16),Fraction(5,4)))

    def test_requires_registered_repeats(self):
        with self.assertRaises(ValueError):
            replay.cost([10,20],[30,40,50],[40,50,60])
