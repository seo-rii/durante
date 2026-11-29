from fractions import Fraction
import unittest

from replay import native_verdict, ratios, registered


class EditWidth(unittest.TestCase):
    def test_ratio_uses_all_native_cross_pairings(self):
        a = dict(native_us=[11, 14, 19], W=20, L=60, B=75)
        b = dict(native_us=[7, 8, 10], W=10, L=30, B=50)
        r = ratios(a, b)
        self.assertEqual((r["lower"], r["native"], r["upper"]), (Fraction(11,10), Fraction(7,4), Fraction(19,7)))
        self.assertEqual(r["B"], Fraction(3,2))

    def test_inclusive_deadline(self):
        r = dict(lower=Fraction(5,4),upper=Fraction(3,2))
        self.assertEqual(native_verdict(r, Fraction(3,2)), "AC")
        self.assertEqual(native_verdict(r, Fraction(5,4)), "mixed")
        self.assertEqual(native_verdict(r, Fraction(6,5)), "TLE")

    def test_matched_reproducer_has_original_binary(self):
        _, plan = registered(None)
        for group in plan["protocol"]["inputs"]:
            original, matched = (plan["cases"][group+"-"+k] for k in ("full16","s16a64"))
            self.assertEqual(original, matched)
