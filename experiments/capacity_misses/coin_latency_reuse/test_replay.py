from fractions import Fraction
import unittest

import replay


class LatencyReuseTests(unittest.TestCase):
    def test_price_charges_both_solvers(self):
        ref = dict(native_us=[10, 11, 9], L=40, R=3)
        alt = dict(native_us=[32, 30, 20], L=100, R=19)
        price = replay.fit(ref, alt, "L")
        self.assertEqual(price, Fraction(2))
        self.assertEqual(replay.score_ratio(ref, alt, "L", price), Fraction(3))

    def test_unavailable_price(self):
        ref = dict(native_us=[10], W=50, R=3)
        for w, r in [(100, 6), (100, 10), (110, 10)]:
            self.assertIsNone(replay.fit(ref, dict(native_us=[20], W=w, R=r), "W"))

    def test_inclusive_and_mixed_reference_limits(self):
        self.assertEqual(replay.native_verdict([9, 10], [5, 6], Fraction(2)), "AC")
        self.assertEqual(replay.native_verdict([11, 12], [4, 5], Fraction(2)), "TLE")
        self.assertEqual(replay.native_verdict([10, 11], [5, 6], Fraction(2)), "mixed")

    def test_oracle_for_held_out_bases(self):
        for base in [7, 13]:
            coins = [base**k for k in range(6)]
            dp = [0]
            for n in range(1, 220):
                dp.append(1 + min(dp[n-c] for c in coins if c <= n))
                self.assertEqual(int(replay.prepare["case_data"](n, base)[1]), dp[-1])


if __name__ == "__main__":
    unittest.main()
