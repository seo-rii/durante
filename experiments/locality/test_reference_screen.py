"""Synthetic boundaries for the single-prediction reference diagnostic."""
from unittest import TestCase

from experiments.locality.reference_screen import screen


def row(*samples):
    return dict(gce_samples_ns=samples)


class ReferenceScreen(TestCase):
    def test_half_nanosecond_rounds_up_before_both_exact_products(self):
        # Median 21,999,999.5 ns, range exactly 10% of the rounded median.
        sample = row(22_000_000, 20_000_000, 22_200_000, 21_999_999)
        for estimate, expected in ((17_599_999, 0), (17_600_000, 1), (26_400_000, 1), (26_400_001, 0)):
            with self.subTest(estimate=estimate):
                result = screen([sample], [estimate])
                self.assertEqual(result["native_gates"], 1)
                self.assertEqual(result["within_20pct"], expected)
                self.assertEqual(result["native_gates_and_within_20pct"], expected)

    def test_separate_counts_for_each_native_gate_and_both_together(self):
        rows = [row(20_000_000, 21_000_000, 22_100_000), row(30_000_000),
                row(19_999_999, 20_000_000, 20_000_000), row(20_000_000, 21_000_000, 22_100_001),
                row(10_000_000, 21_000_000, 22_000_000)]
        result = screen(rows, [19_000_000, 36_000_001, 18_000_000, 23_000_001, 21_000_000])
        self.assertEqual(result["n"], 5)
        self.assertEqual(result["within_20pct"], 4)
        self.assertEqual(result["all_at_least_20ms"], 3)
        self.assertEqual(result["spread_within_10pct"], 3)
        self.assertEqual(result["native_gates"], 2)
        self.assertEqual(result["native_gates_and_within_20pct"], 1)
        self.assertEqual(result["deadline_disagreement"], dict(n=4, false_pass=2, false_timeout=2))
        self.assertEqual(result["native_gate_deadline_disagreement"], dict(n=2, false_pass=1, false_timeout=1))

    def test_every_reading_must_disagree_at_a_common_whole_ms_limit(self):
        sample = row(40_000_001, 41_000_000, 42_000_000)
        for ns, missed, early in ((40_000_000, 1, 0), (40_000_001, 0, 0), (41_000_000, 0, 0),
                                  (42_000_000, 0, 0), (42_000_001, 0, 1)):
            with self.subTest(ns=ns):
                self.assertEqual(screen([sample], [ns])["deadline_disagreement"],
                                 dict(n=missed + early, false_pass=missed, false_timeout=early))

    def test_interval_clipping_includes_one_and_six_hundred_thousand_ms(self):
        cap = 600_000_000_000
        for native, predicted, expected in ((1_000_000, 0, 0), (1_000_001, 0, 1),
                                            (cap, cap + 1, 1), (cap + 1, cap + 1_000_001, 0),
                                            (cap + 1, cap, 1), (cap + 1_000_001, cap + 1, 0)):
            with self.subTest(native=native, predicted=predicted):
                result = screen([row(native)], [predicted])
                self.assertEqual(result["deadline_disagreement"]["n"], expected)

    def test_require_one_unsigned_integer_prediction_per_row(self):
        for estimates in ([], [1, 2], [-1], [1.0], [True]):
            with self.subTest(estimates=estimates), self.assertRaises(ValueError):
                screen([row(1)], estimates)
