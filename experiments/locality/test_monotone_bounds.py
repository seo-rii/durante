"""Check monotone recalibration bounds independently of any measured workload."""
from fractions import Fraction
from itertools import combinations_with_replacement, product
from unittest import TestCase

from experiments.locality.monotone_bounds import sole_winners, timing


class MonotoneBounds(TestCase):
    def test_sole_winners_match_an_exhaustive_monotone_clock(self):
        # Directly assign times 1..4 to costs 1..3. Unlike the solver this
        # never reasons about the inverse mapping from limits to costs.
        clocks = list(combinations_with_replacement(range(1, 5), 3))
        for limits in ((1, 2, 3), (3, 1, 3)):
            for costs in product((1, 2, 3), repeat=6):
                pairs = list(zip(costs[::2], costs[1::2], limits, strict=True))
                expected = max(sum(t[a-1] <= limit < t[b-1] for a, b, limit in pairs) for t in clocks)
                self.assertEqual(sole_winners(pairs), expected)

    def test_sole_winner_cutoffs_must_be_ordered(self):
        self.assertEqual(sole_winners([(100, 101, 1), (1, 2, 2)]), 1)
        self.assertEqual(sole_winners([(1, 2, 1), (100, 101, 2)]), 2)
        self.assertEqual(sole_winners([(1, 1, 1)]), 0)
        self.assertEqual(sole_winners([]), 0)
        for item in [(0, 1, 2), (1, True, 1), (1, 2, 0)]:
            with self.assertRaises(ValueError):
                sole_winners([item])

    def test_every_small_assignment_including_ties_and_disjoint_boot_intervals(self):
        # At these native times any integer above 7 is a miss for every row.
        # Capping at 8 preserves ordering, so this enumeration is exhaustive.
        native = ((1, 1), (2, 3), (3, 5), (5, 4), (6, 6))
        for estimates in ((3, 1, 2), (3, 1, 3), (2, 2, 2)):
            distinct = sorted(set(estimates))
            possible = [tuple(values[distinct.index(ns)] for ns in estimates)
                        for values in combinations_with_replacement(range(9), len(distinct))]
            for times in product(native, repeat=3):
                rows = [(str(i), ns, a, b) for i, (ns, (a, b)) in enumerate(zip(estimates, times))]
                bound = timing(rows)
                self.assertEqual(bound["distinct_estimates"], len(distinct))
                for pct in (10, 20, 30):
                    def count(values):
                        return sum(all(100 * abs(y - x) <= pct * x for x in pair)
                                   for y, pair in zip(values, times))

                    result = bound[str(pct)]
                    self.assertEqual(result["frozen"], count(estimates))
                    self.assertEqual(result["maximum"], max(map(count, possible)), (rows, pct))
                    self.assertEqual(result["constrained_maximum"], result["maximum"])

    def test_equal_estimates_need_one_answer_and_report_a_witness(self):
        rows = [("late", 21, 200, 200), ("early", 21, 100, 100), ("never", 15, 1, 1000)]
        result = timing(iter(rows))
        self.assertEqual(result, timing(reversed(rows)))
        self.assertEqual((result["n"], result["distinct_estimates"], result["decisions"]), (3, 2, 0))
        self.assertEqual(result["30"], dict(
            frozen=0, maximum=1, constrained_maximum=1, no_common_estimate=1,
            witness=dict(first_case="late", first_estimate_ns=21, required_min_ns=140,
                         second_case="early", second_estimate_ns=21, required_max_ns=130)))

    def test_inverted_order_with_mandatory_decisions(self):
        # Each hit interval starts and ends on a 100,000 ns grid. Add
        # the first allowed timeout value and enumerate all three outputs.
        ms = 1_000_000
        rows = [("a", ms, 3 * ms, 3 * ms), ("b", 2 * ms, ms, ms), ("c", 3 * ms, 2 * ms, 2 * ms)]
        decisions = [(2 * ms, 1, True), (2 * ms, 2, False)]
        result = timing(rows, decisions)
        levels = sorted([*range(0, 4 * ms, ms // 10), ms + 1])
        for pct in (10, 20, 30):
            expected = max(sum(100 * abs(u - row[2]) <= pct * row[2] for u, row in zip(values, rows))
                           for values in combinations_with_replacement(levels, 3) if ms < values[1] <= 2 * ms)
            self.assertEqual(result[str(pct)]["constrained_maximum"], expected)
            witness = result[str(pct)]["witness"]
            self.assertEqual((witness["first_case"], witness["second_case"]), ("a", "b"))

    def test_closed_integer_intersection_and_exact_half_nanosecond_medians(self):
        # At 20% both rows can use exactly 120. Raising a high median by
        # half a nanosecond eliminates all common integer answers.
        for low, high in ((100, 150), (Fraction(150), 100)):
            result = timing([("ok", 120, low, high)])["20"]
            self.assertEqual((result["maximum"], result["frozen"], result["witness"]), (1, 1, None))
        result = timing([("gap", 120, 100, Fraction(301, 2))])["20"]
        self.assertEqual((result["maximum"], result["no_common_estimate"]), (0, 1))
        large = 10**23
        self.assertEqual(timing([("big", 12 * large, 10 * large, 15 * large + 1)])["20"]["maximum"], 0)

    def test_timeout_is_strict_and_a_finish_can_be_exactly_at_the_limit(self):
        rows = [("a", 1_000_000, 1_250_000, 1_250_000), ("b", 1_000_000, 1_250_001, 1_250_001)]
        result = timing(rows, [(1_000_000, 1, False)])
        self.assertEqual((result["20"]["maximum"], result["20"]["constrained_maximum"]), (2, 1))
        rows = [("c", 1_000_001, 833_334, 833_334), ("d", 1_000_001, 833_335, 833_335)]
        result = timing(rows, [(1_000_001, 1, True)] * 3)
        self.assertEqual((result["20"]["maximum"], result["20"]["constrained_maximum"]), (2, 1))
        self.assertEqual(result["decisions"], 3)

    def test_limits_constrain_neighbors_even_when_there_is_no_timing_row_at_the_limit(self):
        rows = [("a", 300, 500_000, 500_000), ("b", 400, 3_000_000, 3_000_000)]
        constraints = [(100, 1, True), (500, 2, False)]
        result = timing(rows, iter(constraints))["30"]
        self.assertEqual((result["maximum"], result["constrained_maximum"]), (2, 0))
        self.assertIsNone(result["witness"])
        for score in (100, 500):
            with self.assertRaisesRegex(ValueError, "incompatible"):
                timing(rows, [(100, 2, True), (score, 2, False)])

    def test_empty_sample_duplicate_ids_and_ambiguous_numbers(self):
        self.assertEqual(timing([])["30"]["maximum"], 0)
        row = ("a", 2, 2, 3)
        for sample in ([row, row], [("", 2, 2, 3)], [("b", True, 2, 3)], [("c", 1, 0, 1)],
                       [("d", 2, 1.5, 3)], [("e", 1, Fraction(4, 3), 1)]):
            with self.assertRaises(ValueError):
                timing(sample)
        for decision in ((1, 1, 1), (False, 2, True), (1, 2.0, False), (1, 0, False)):
            with self.assertRaises(ValueError):
                timing([row], [decision])
