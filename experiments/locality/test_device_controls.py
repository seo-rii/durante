"""Check both the timing protocol and the integer price contradiction."""
from unittest import TestCase

from . import device_controls as controls
from collect import Invalid


class Controls(TestCase):
    def test_proof_uses_largest_slow_and_smallest_fast_terms(self):
        def units(x, y):
            return {k: [x, y] if k == "instructions" else [1, 1] for k in controls.timing_certificate.KEYS}
        rows = {"a": units(1, 5), "b": units(10, 2), "c": units(4, 4), "d": units(10, 10)}
        proof = [("a", "b", 2), ("c", "d", 1)]
        self.assertEqual(set(controls.prove(rows, proof).values()), {0})
        rows["b"] = units(1, 10)
        with self.assertRaisesRegex(Invalid, "contradiction"):
            controls.prove(rows, proof)
        for w in ([], [("a", "a", 3)], [("a", "b", True)], [("a", "b", 0)]):
            with self.assertRaisesRegex(Invalid, "witness"):
                controls.prove(rows, w)

    def test_paired_rounds_use_order_not_sorted_durations_or_median(self):
        a = dict(references=list(range(1, 17)))
        b = dict(references=list(range(3, 17)) + [1, 2])
        self.assertEqual(controls.round_winner(a, b, 14), 1)
        self.assertEqual(controls.round_winner(b, a, 14), -1)
        self.assertEqual(controls.round_winner(a, b, 16), 0)
        b["references"][0] = 1
        self.assertEqual(controls.round_winner(a, b, 14), 0)

    def test_registered_native_directions_and_bound(self):
        score = controls.registered_score()
        self.assertEqual(score["launches"], 8192)
        for key, total, correct, hits in (("algorithms", 105, 99, 97), ("growth", 188, 188, 190),
                                           ("distribution", 74, 61, 115)):
            count = score["order_by_round"][key]["14"]
            self.assertEqual((count["agree"], count["durante"], len(count["failures"])),
                             (total, correct, total - correct))
            ratios = score["comparisons"][key]["all"]["durante"]
            self.assertEqual(ratios["worse_of_two"]["within"]["130"], hits)
        wrong = score["order_by_round"]["algorithms"]["14"]["failures"]
        self.assertTrue(all(a.startswith("median/") for a, b in wrong))
        prices = score["price_limit"]["upper_bound_by_term"]
        self.assertEqual(len(prices), 22)
        self.assertEqual(max(prices.values()), 0)
        self.assertEqual(prices["instructions"], -6163121)
        self.assertEqual(prices["pressure_x128"], -56929)
        # Large gaps on the host worker do not imply large gaps on every
        # launch boundary. The first example has a small direct difference.
        jumps, match = score["price_limit"]["contrasts"]
        for d in ("forward", "reverse"):
            self.assertLess(jumps[d]["direct"]["median_ratio"], 1.04)
            self.assertEqual(match[d]["direct"]["rounds_slower"], 16)
            for case in (jumps, match):
                self.assertGreater(case[d]["worker"]["median_ratio"], 1.25)
                self.assertLess(case[d]["worker"]["estimated_ratio"], 1)

        tighter = score["direct_price_limit"]
        self.assertEqual(len(tighter["contrasts"]), 4)
        self.assertEqual(tighter["upper_bound_by_term"]["instructions"], -39466)
        self.assertEqual(tighter["upper_bound_by_term"]["pressure_x128"], -3955811)
        self.assertEqual(max(tighter["upper_bound_by_term"].values()), 0)
        for entry in tighter["contrasts"]:
            self.assertEqual(entry["copies"], 1)
            for d in ("forward", "reverse"):
                self.assertGreater(entry[d]["worker"]["median_ratio"], 1)
                self.assertGreaterEqual(entry[d]["direct"]["median_ratio"], 1.2)
                self.assertGreaterEqual(entry[d]["direct"]["rounds_slower"], 14)
