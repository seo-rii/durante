from fractions import Fraction
import unittest

import replay


class ReuseTests(unittest.TestCase):
    def test_fit_charges_both_kernels_and_rejects_underdetermined_fit(self):
        ref = dict(native_us=[10], instructions=100, rep_bytes=0, repeated_destinations=5)
        alt = dict(native_us=[20], instructions=150, rep_bytes=20, repeated_destinations=20)
        self.assertEqual(replay.fit(ref, alt), 3)
        self.assertIsNone(replay.fit(ref, dict(alt, repeated_destinations=10)))
        self.assertIsNone(replay.fit(ref, dict(alt, instructions=300)))

    def test_verdict_requires_all_pairs(self):
        self.assertEqual(replay.verdict([10, 12], [8, 15], Fraction(3,2)), "AC")
        self.assertEqual(replay.verdict([10, 12], [18, 20], Fraction(3,2)), "mixed")
        self.assertEqual(replay.verdict([10, 12], [19, 20], Fraction(3,2)), "TLE")
