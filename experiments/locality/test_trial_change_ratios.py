"""Check ratio and ranking denominators for the change pressure experiment."""
from unittest import TestCase

from . import trial_change_ratios as ratios
from collect import Invalid


class ChangeRatios(TestCase):
    def test_pool_native_times_but_score_the_worse_first_prediction(self):
        a, b = "p/gcc-one/8/wide", "p/gcc-two/8/wide"
        native = {a: [4, 4, 8, 8], b: [5, 5, 16, 16]}
        # Target 42/24. First predictions are 7/4 and 8/4.
        public = {a: [4, 500, 4, 500], b: [7, 1, 8, 1]}
        tied = {a: [4, 4, 4, 4], b: [8, 8, 4, 8]}
        result = ratios.summarize({a, b}, native, dict(public=public, adjusted=tied))
        self.assertEqual((result["pairs"], result["clear"]), (1, 1))
        good, bad = result["clients"]["public"], result["clients"]["adjusted"]
        self.assertEqual(good["factors"]["worst"], 8 / 7)
        self.assertEqual((good["correct"], good["errors"]), (1, []))
        self.assertEqual(bad["factors"]["worst"], 7 / 4)
        self.assertEqual((bad["correct"], bad["errors"]), (0, [dict(faster=a, slower=b)]))

    def test_group_by_problem_compiler_and_complete_sample_path(self):
        native, predictions = {}, {}
        for prefix, sample, left, right in (
                ("p/gcc", "8/x", [5] * 4, [4] * 4),
                ("p/rust", "8/x", [4] * 4, [5] * 4),
                ("p/gcc", "8/y", [4, 4, 9, 9], [9, 9, 4, 4]),
                ("q/gcc", "8/x", [4, 4, 4, 4], [9, 9, 5, 4])):
            a, b = (f"{prefix}-{method}/{sample}" for method in ("one", "two-step"))
            native[a], native[b] = left, right
            predictions[a], predictions[b] = [4] * 4, [5] * 4
        names = set(native)
        native["unrelated"] = predictions["unrelated"] = None
        result = ratios.summarize(names, native, {"client": predictions})
        self.assertEqual((result["pairs"], result["clear"]), (4, 2))
        group = result["clients"]["client"]
        self.assertEqual(group["factors"]["n"], 4)
        self.assertEqual(group["correct"], 1)
        self.assertEqual(group["errors"], [dict(faster="p/gcc-two-step/8/x", slower="p/gcc-one/8/x")])

    def test_inclusive_boundaries_above_float_precision(self):
        a, b = "p/gcc-a/k", "p/gcc-b/k"
        unit = 2**60
        native = {a: [4 * unit] * 4, b: [5 * unit] * 4}
        first = {a: [8 * unit] * 4, b: [13 * unit] * 4}
        over = {a: first[a], b: [13 * unit + 1] * 4}
        result = ratios.summarize({a, b}, native, dict(first=first, over=over))
        self.assertEqual(result["clear"], 1)
        for arm, count in (("first", 1), ("over", 0)):
            self.assertEqual(result["clients"][arm]["factors"]["within"]["130"], count)
        native[b][3] -= 1
        self.assertEqual(ratios.summarize({a, b}, native, {"first": first})["clear"], 0)

    def test_reject_incomplete_pairs_and_readings(self):
        a, b = "p/gcc-a/k", "p/gcc-b/k"
        for names in (set(), {a}, {a, b, "p/gcc-c/k"}, [a, a], {a, "p/gcc/k"},
                      {a, "p/gcc-b/"}, {a, "p/-b/k"}, {a, "p/rust-b/k"}, {a, "p/gcc-b/l"}):
            data = dict.fromkeys(names, [1] * 4)
            with self.subTest(names=names), self.assertRaises(Invalid):
                ratios.summarize(names, data, {"client": data})
        good = {a: [1] * 4, b: [2] * 4}
        with self.assertRaises(Invalid):
            ratios.summarize({a, b}, good, {})
        invalid = [None, [1] * 3, [1] * 5, [1, 0, 1, 1], [1, True, 1, 1], [1, 1, 1, 2.0]]
        for bad in [{a: good[a]}] + [{a: good[a], b: row} for row in invalid]:
            with self.subTest(bad=bad):
                with self.assertRaises(Invalid):
                    ratios.summarize({a, b}, bad, {"client": good})
                with self.assertRaises(Invalid):
                    ratios.summarize({a, b}, good, {"client": bad})
