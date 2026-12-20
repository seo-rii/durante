"""Check the layout comparisons and one limit where the worker cannot tell two cases apart."""
from unittest import TestCase
from unittest.mock import patch

from . import trial_slot_layout as study
from .device_votes import AC, TLE
from collect import Invalid


class SlotLayout(TestCase):
    def test_worker_report_cannot_distinguish_a_confirmed_deadline_split(self):
        with patch.object(study.candidate.entry, "historical_groups", side_effect=AssertionError):
            report = study.score()
        self.assertFalse(report["trusted_verdict_eligible"])
        self.assertEqual(report["authority"], "diagnostic_only")
        self.assertEqual((report["native_launches"], report["worker_receipts"], report["direct_launches"]),
                         (1920, 160, 960))
        self.assertEqual((report["pairs"], report["clear"], report["splits"]), (20, 10, 8))
        self.assertEqual(report["error_floor"], dict(readings=10, unanimous=1))
        self.assertEqual(report["counts"]["installed"], dict(order=6, threshold=3, split_correct=1))
        for arm in report["clients"]:
            self.assertEqual(report["summary"]["input_limits"]["correct_out_of_four"][arm], [43, 0, 0, 0, 267])
            self.assertEqual(report["summary"]["submissions"]["correct_out_of_four"][arm], [7, 0, 0, 0, 24])

        witness, = (r for r in report["layouts"] if r["one_report"] and r["splits"])
        self.assertEqual((witness["build"], witness["active"]), ("gcc-split", 32768))
        self.assertEqual(witness["splits"], [dict(ms=16, timeout="spread",
                                                  correct_out_of_four=dict.fromkeys(report["clients"], 0))])
        self.assertIsNone(witness["slower"])  # Only one CPU clears the 1.25 threshold.
        for kind in ("dense", "spread"):
            self.assertEqual(witness["clients"]["installed"][kind + "_ns"], [5_994_954] * 4)
        # Compare whole objects independently of the digests in the scorer.
        packets = {r["packet"] for r in study.worker.packets("keyslots")
                   if r["case"].startswith("keyslots/gcc-split/32768/")}
        observations = [r["result"]["work_measurement"] for cpu in (0, 2)
                        for r in study.worker.read("keyslots", cpu)["rows"] if r["request_sha256"] in packets]
        self.assertEqual(len(packets), 2)
        self.assertEqual(observations, [observations[0]] * 8)

    def test_identical_reports_are_matched_once_across_both_layouts(self):
        self.assertEqual(study.overlap("aaaa", "aaaa"), dict(shared_reports=4, one_report=True))
        self.assertEqual(study.overlap("aabb", "bbaa"), dict(shared_reports=4, one_report=False))
        self.assertEqual(study.overlap("aaab", "baac"), dict(shared_reports=3, one_report=False))
        self.assertEqual(study.overlap("aaab", "cccc"), dict(shared_reports=0, one_report=False))
        with self.assertRaisesRegex(Invalid, "digest"):
            study.overlap("aaaa", "aaa")

    def test_native_uses_both_repeats_but_predictions_use_only_the_first_on_each_cpu(self):
        dense, spread = [4] * 4, [1, 9, 21, 1]
        clocks = {
            "clear": ([4, 100, 2, 100], [5, 1, 6, 1]),
            "close": ([8, 1, 2, 1], [9, 100, 8, 100]),
            "tie": ([4] * 4, [5, 8, 4, 8]),
        }
        self.assertEqual(study.compare(dense, spread, clocks), dict(
            ratio=2, native_ratios=[1.25, 2.75], slower="spread", clients={
                "clear": dict(ratios=[1.25, 3], order=True, threshold=True, error=1.6),
                "close": dict(ratios=[1.125, 4], order=True, threshold=False, error=2),
                "tie": dict(ratios=[1.25, 1], order=False, threshold=False, error=2),
            }))

    def test_dense_slower_requires_both_first_predictions_to_agree(self):
        clocks = {
            "clear": ([5, 1, 10, 1], [4, 10, 4, 10]),
            "split": ([5, 1, 1, 1], [4, 1, 2, 1]),
        }
        result = study.compare([5] * 4, [4] * 4, clocks)
        self.assertEqual(result["slower"], "dense")
        self.assertEqual(result["ratio"], 0.8)
        self.assertEqual(result["clients"]["clear"], dict(ratios=[0.8, 0.4], order=True, threshold=True, error=2))
        self.assertEqual(result["clients"]["split"], dict(ratios=[0.8, 2], order=False, threshold=False, error=2.5))

    def test_pooled_ratio_cannot_override_disagreeing_cpus(self):
        clocks = {"one": ([1] * 4, [2] * 4)}
        result = study.compare([4] * 4, [2, 2, 14, 14], clocks)
        self.assertEqual(result, dict(ratio=2, native_ratios=[.5, 3.5], slower=None, clients={
            "one": dict(ratios=[2, 2], order=None, threshold=None, error=1)}))

    def test_one_nanosecond_at_the_threshold_even_when_floats_round_together(self):
        unit = 1 << 54
        base, exact = [4 * unit] * 4, [5 * unit] * 4
        below = [5 * unit, 5 * unit, 5 * unit - 1, 5 * unit]
        for side, near, boundary in (("spread", (base, below), (base, exact)),
                                     ("dense", (below, base), (exact, base))):
            clocks = {"near": near, "exact": boundary}
            self.assertIsNone(study.compare(*near, clocks)["slower"])
            result = study.compare(*boundary, clocks)
            self.assertEqual(result["slower"], side)
            self.assertIs(result["clients"]["exact"]["threshold"], True)
            self.assertIs(result["clients"]["near"]["order"], True)
            self.assertIs(result["clients"]["near"]["threshold"], False)

    def test_invalid_native_and_predicted_readings(self):
        good = [1] * 4
        for bad in ([1] * 3, [1] * 5, [1, 1, 1, 0], [-1, 1, 1, 1], [1, True, 1, 1], [1, 1, 1.0, 1]):
            for pair in ((bad, good), (good, bad)):
                with self.subTest(native=pair), self.assertRaises(Invalid):
                    study.compare(*pair, {"one": (good, good)})
                with self.subTest(predictions=pair), self.assertRaises(Invalid):
                    study.compare(good, good, {"one": pair})

    def test_require_named_clients_with_two_layouts_each(self):
        good = [1] * 4
        for clocks in ({}, {0: (good, good)}, {"one": (good,)}, {"one": (good, good, good)}):
            with self.subTest(clocks=clocks), self.assertRaises(Invalid):
                study.compare(good, good, clocks)

    def test_split_keeps_both_mappings_aligned_and_equality_passes(self):
        passed = dict(cpu0=[TLE, AC, AC], cpu2=[TLE, AC, AC])
        failed = dict(cpu0=[AC, TLE, TLE], cpu2=[AC, TLE, TLE])
        mixed = dict(cpu0=[AC, AC, AC], cpu2=[AC, AC, TLE])
        outcomes = ((failed, failed), (mixed, failed), (passed, failed), (passed, passed))
        deadlines = [1, 2, 4, 8]
        votes = {(name, ms): result for ms, pair in zip(deadlines, outcomes, strict=True)
                 for name, result in zip(("a", "b"), pair, strict=True)}
        limit = 4_000_000
        readings = {
            "aligned": dict(a=[limit, limit, limit + 1, limit], b=[limit + 1] * 3 + [limit]),
            "opposite": dict(a=[limit, limit] + [limit + 1] * 2, b=[limit, limit] + [limit + 1] * 2),
        }
        for a, b, target in (("a", "b", "spread"), ("b", "a", "dense")):
            self.assertEqual(study.splits(a, b, votes, readings, deadlines),
                             [dict(ms=4, timeout=target, correct_out_of_four=dict(aligned=2, opposite=0))])
