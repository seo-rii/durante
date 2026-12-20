"""Bound whole submissions with completed readings, then check the separate worker votes."""
from itertools import product
from unittest import TestCase
from unittest.mock import patch

from . import trial_windows as study
from .device_votes import AC, TLE
from .reference_screen import MS, MAX_TIME_MS
from collect import Invalid


def cell(a, b=None, first=AC):
    return {"cpu0": [first, a, a], "cpu2": [first, b or a, b or a]}


def panel(*rows, grid=(2, 4, 8)):
    samples, votes = {}, {}
    for build in ("rust-y", "rust-x", "gcc-y", "gcc-x"):
        for i, (native, prediction) in enumerate(rows):
            name = f"p/{build}/{i}"
            samples[name] = dict(native=native, installed=prediction, base=native, plus=prediction)
            for ms in grid:
                votes[name, ms] = cell(AC)
    return samples, votes


class Windows(TestCase):
    def test_whole_ms_ties_clip_both_directions_at_the_legal_range(self):
        cap = MAX_TIME_MS * MS
        for native, estimate, expected in (
                (MS + 1, MS, (True, 1, 1)), (MS, MS + 1, (False, 1, 1)),
                (MS + 1, 2 * MS, (None, None, None)), (MS, MS, (None, None, None)),
                (cap + 1, cap, (True, MAX_TIME_MS, MAX_TIME_MS)),
                (cap, 2**63, (False, MAX_TIME_MS, MAX_TIME_MS)),
                (cap + 1, 2**63, (None, None, None))):
            with self.subTest(native=native, estimate=estimate):
                data = panel(([native] * 4, [estimate] * 4), grid=(MAX_TIME_MS,))
                row = study.windows(*data, "installed")["p/gcc-x"]
                self.assertEqual((row["missed"], row["first_ms"], row["last_ms"]), expected)

    def test_native_timeout_needs_one_input_but_predictions_keep_their_pass_index(self):
        first, second = [MS, 4 * MS] * 2, [4 * MS, MS] * 2
        # Every native column has a large value, but each input sometimes passes.
        data = panel((first, [MS] * 4), (second, [MS] * 4))
        row = study.windows(*data, "installed")["p/gcc-x"]
        self.assertIsNone(row["missed"])
        self.assertEqual((row["native_low_ns"], row["native_high_ns"]), (MS, 4 * MS))
        data = panel(([MS] * 4, first), ([MS] * 4, second))
        row = study.windows(*data, "installed")["p/gcc-x"]
        self.assertEqual(row["peaks_ns"], [4 * MS] * 4)
        self.assertEqual((row["missed"], row["first_ms"], row["last_ms"]), (False, 1, 3))
        self.assertEqual(row["overlap_ms"], [2])
        self.assertEqual(row["new_limits"], 2)
        self.assertEqual(row["observed_ms"], [2])
        self.assertFalse(row["additional"])

    def test_observed_uses_actual_later_votes_independently_of_interval_overlap(self):
        samples, votes = panel(*[([4 * MS] * 4, [2 * MS] * 4)] * 2)
        votes["p/gcc-x/0", 2] = cell(TLE, AC, first=TLE)
        votes["p/gcc-x/1", 2] = cell(AC, first=TLE)
        first = study.windows(samples, votes, "plus")["p/gcc-x"]
        self.assertEqual(first["overlap_ms"], [2])
        self.assertFalse(first["observed"])
        self.assertTrue(first["additional"])
        votes["p/gcc-x/1", 2] = cell(TLE)
        votes["p/gcc-x/0", 4] = cell(TLE)
        second = study.windows(samples, votes, "plus")["p/gcc-x"]
        self.assertEqual(second["observed_ms"], [2, 4])
        self.assertTrue(second["observed"])
        self.assertFalse(second["additional"])
        samples["p/gcc-x/0"]["plus"] = [2 * MS, 4 * MS + 1] * 2
        mixed = study.windows(samples, votes, "plus")["p/gcc-x"]
        self.assertFalse(mixed["observed"])
        self.assertIsNone(mixed["missed"])

    def test_count_unmeasured_limits_once_per_program_and_take_earliest_maximum(self):
        samples, votes = panel(([9 * MS] * 4, [2 * MS] * 4), grid=(2, 3, 6, 16))
        rows = study.windows(samples, votes, "installed")
        self.assertEqual(list(rows), sorted(rows))
        self.assertEqual(rows, study.windows(dict(reversed(samples.items())), dict(reversed(votes.items())), "plus"))
        summary = study.summary(rows)
        self.assertEqual(summary["new_limits"], 4 * 4)
        self.assertEqual(summary["off_grid_stress"], dict(first_ms=4, programs=4))
        other = study.summary(study.windows(samples, votes, "base"))
        self.assertEqual(other["off_grid_stress"], dict(first_ms=None, programs=0))

    def test_reversed_ns_order_and_reversed_verdict_are_distinct(self):
        samples, votes = panel(([2 * MS] * 4, [MS] * 4))
        for lang in ("gcc", "rust"):
            samples[f"p/{lang}-y/0"] = dict.fromkeys(samples["p/gcc-y/0"], [4 * MS] * 4)
            samples[f"p/{lang}-y/0"]["installed"] = [2 * MS] * 4
        samples["p/gcc-x/0"]["installed"] = [3 * MS] * 4
        samples["p/rust-x/0"]["installed"] = [2 * MS + 1, 2 * MS] * 2
        ranks = study.pairs(study.windows(samples, votes, "installed"))
        self.assertEqual([ranks[k] for k in ("total", "separable", "reversed", "ordered")], [6, 4, 2, 0])
        for pair in ranks["reversed_pairs"]:
            self.assertEqual((pair["fast"], pair["both_wrong_ms"]), ("p/gcc-x", [2, 2]))
        samples["p/gcc-x/0"]["installed"] = [MS + 1] * 4
        samples["p/gcc-y/0"]["installed"] = [MS] * 4
        ranks = study.pairs(study.windows(samples, votes, "installed"))
        self.assertTrue(all(r["both_wrong_ms"] is None for r in ranks["reversed_pairs"]))

    def test_intervals_match_direct_decisions_including_no_unanimous_native_answer(self):
        for left, right in product(([MS, 3 * MS] * 2, [MS + 1] * 4, [4 * MS] * 4), repeat=2):
            for x, y in product(([1, 2 * MS] * 2, [2 * MS, 1] * 2, [3 * MS] * 4), repeat=2):
                data = panel((left, x), (right, y))
                r = study.windows(*data, "installed")["p/gcc-x"]
                for ms in range(1, 6):
                    timeout = any(all(ns > ms * MS for ns in row) for row in (left, right))
                    passed = all(ns <= ms * MS for row in (left, right) for ns in row)
                    over = [max(a, b) > ms * MS for a, b in zip(x, y, strict=True)]
                    bad = (timeout and not any(over)) or (passed and all(over))
                    self.assertEqual(bad, r["missed"] is not None and r["first_ms"] <= ms <= r["last_ms"])
                    if bad:
                        self.assertEqual(r["missed"], timeout)

    def test_missing_or_malformed_sources_are_rejected(self):
        samples, votes = panel(([MS] * 4, [MS] * 4), ([MS] * 4, [MS] * 4))
        first = "p/gcc-x/0"
        for bad in ([], [0] * 4, [True] * 4, [1.0] * 4, [2**64] * 4, [7] * 3, [7] * 5):
            with self.subTest(bad=bad), self.assertRaises(Invalid):
                study.windows({**samples, first: dict(samples[first], native=bad)}, votes, "installed")
        for key in ((first, -1), (first, False), (first, MAX_TIME_MS + 1), ("a/b/c", 1), first):
            with self.subTest(bad=key), self.assertRaises(Invalid):
                study.windows(samples, {**votes, key: cell(AC)}, "installed")
        for bad in (cell("other"), {"cpu0": [AC] * 3}, dict(cell(AC), cpu2=[AC] * 2)):
            with self.subTest(bad=bad), self.assertRaises(Invalid):
                study.windows(samples, {**votes, (first, 4): bad}, "installed")
        with self.assertRaises(Invalid):
            study.windows(samples, votes, "native")
        with self.assertRaisesRegex(Invalid, "deadline grid"):
            study.windows(samples, {k: v for k, v in votes.items() if k != (first, 4)}, "installed")
        for missing in (first, "p/gcc-x/"):
            with self.assertRaisesRegex(Invalid, "incomplete"):
                study.windows({k: v for k, v in samples.items() if not k.startswith(missing)},
                              {k: v for k, v in votes.items() if not k[0].startswith(missing)}, "installed")


class MatchedArchive(TestCase):
    def test_all_three_clients_on_the_same_native_readings_and_actual_votes(self):
        samples, votes = study.load()
        self.assertEqual(list(samples), sorted(samples))
        self.assertEqual(list(votes), sorted(votes))
        self.assertEqual((len(samples), len(votes)), (1804, 14432))
        with patch.object(study, "load", return_value=(samples, votes)):
            report = study.score()
        self.assertEqual(report["authority"], "diagnostic_only")
        self.assertFalse(report["trusted_verdict_eligible"])
        self.assertEqual(report["problems"], 61)
        for arm, observed, additional, missed, problems, limits, inversions in (
                ("installed", 57, 110, 74, 48, 2325, 17), ("base", 57, 110, 73, 49, 2314, 15),
                ("plus", 55, 111, 74, 50, 2266, 15)):
            result = report["results"][arm]
            summary, pairs = result["summary"], result["pairs"]
            self.assertEqual(summary["programs"], 244)
            self.assertEqual(summary["observed_decisions"], observed)
            self.assertEqual(summary["off_grid_stress"], dict(first_ms=17, programs=18))
            self.assertEqual((summary["additional"], summary["additional_missed"]), (additional, missed))
            self.assertEqual((summary["additional_problems"], summary["new_limits"]), (problems, limits))
            self.assertEqual((pairs["total"], pairs["separable"], pairs["off_grid_only"]), (366, 253, 74))
            self.assertEqual(pairs["reversed"], inversions)
            row = result["windows"]["ledger/gcc-direct"]
            self.assertEqual((row["missed"], row["first_ms"], row["last_ms"]), (False, 606, 796))
            self.assertTrue(row["additional"])
            self.assertEqual(row["observed_ms"], [])
            self.assertEqual(row["overlap_ms"], [])
