"""Separate original votes, repeat votes and new problem measurements."""
from unittest import TestCase
from unittest.mock import patch

from . import trial_compute_score as study
from .device_votes import AC, TLE
from collect import Invalid


class Recheck(TestCase):
    def test_preserve_order_of_the_four_predictions_and_original_decision(self):
        peaks = dict(installed=[1, 2, 3, 4], base=[2, 3, 4, 5], plus=[1, 3, 1, 3])
        reference = dict(program="p/gcc-a", ms=8, peaks_ns=peaks["installed"], original=TLE)
        actual = dict(program="p/gcc-a", limit_ms=8, peaks=peaks, native=TLE)
        self.assertEqual(study.align([reference], [actual]), [dict(reference, estimates=peaks)])
        for wrong in (dict(actual, native=AC), dict(actual, limit_ms=4), dict(actual, program="p/gcc-b"),
                      dict(actual, peaks=dict(peaks, installed=list(reversed(peaks["installed"])))),
                      dict(actual, peaks=dict(peaks, plus=[1] * 3)), dict(actual, peaks=dict(peaks, base=[True] * 4))):
            with self.subTest(wrong=wrong), self.assertRaises(Invalid):
                study.align([reference], [wrong])
        for rows, decisions in (([reference] * 2, [actual]), ([reference], [actual] * 2)):
            with self.assertRaises(Invalid):
                study.align(rows, decisions)


class Replay(TestCase):
    @classmethod
    def setUpClass(cls):
        with patch.object(study.history.candidate.trial_projection, "fit", side_effect=AssertionError("refit")), \
             patch.object(study.history.change, "adjusted", side_effect=AssertionError("changed prices")):
            cls.report = study.score()

    def test_cost_and_coverage(self):
        report = self.report
        self.assertFalse(report["trusted_verdict_eligible"])
        self.assertEqual(report["authority"], "diagnostic_only")
        self.assertEqual(report["requests"], study.worker.COMPUTE_SET.registration)
        self.assertEqual(report["checks"], dict(previous_cases=2434, cases=64, binaries=8, inputs=16))
        self.assertEqual(report["worker_receipts"], 4 * 2156)
        self.assertEqual(report["native_launches"], 6 * 8 * 2156)
        self.assertEqual(report["direct_cost"]["cases"], 2316)
        self.assertEqual(report["direct_cost"]["launches"], 8 * 1964 + 24 * 352)
        self.assertEqual(report["earlier"]["cases"], 2092)
        self.assertEqual(report["original"]["compute"]["cases"], 64)
        self.assertEqual({k: v["cases"] for k, v in report["new_problems"].items()}, dict(ballots=32, rectsum=32))
        for key, direct in report["direct"].items():
            costs = report["original"][key]["cost"]["metered_cpu_ns"]
            self.assertEqual(direct["clients"], study.study.CLIENTS)
            for arm in direct["clients"]:
                total = direct["cost"]["combined"]["total"][arm]["cpu_ns"]
                if key == "paired":
                    self.assertGreater(total, costs[arm])
                else:
                    self.assertEqual(total, costs[arm])

    def test_submission_gains_on_the_earlier_problems_do_not_transfer(self):
        old = self.report["earlier"]
        self.assertEqual(old["submissions"]["correct_out_of_four"], dict(
            installed=[94, 0, 0, 0, 2092], base=[76, 0, 0, 0, 2110], plus=[72, 0, 0, 0, 2114]))
        self.assertEqual(old["submissions"]["changes_to_plus"]["base"]["regressed"], [])
        changed = old["input_limits"]["changes_to_plus"]["base"]
        self.assertEqual((len(changed["corrected"]), len(changed["regressed"])), (10, 3))
        fresh = self.report["original"]["compute"]
        self.assertEqual(fresh["submissions"]["excluded"], 2)
        self.assertEqual(fresh["input_limits"]["excluded"], 8)
        for arm in study.comparison.CLIENTS:
            self.assertEqual(fresh["submissions"]["correct_out_of_four"][arm], [7, 0, 0, 0, 55])
            self.assertEqual(fresh["input_limits"]["correct_out_of_four"][arm], [22, 0, 0, 0, 482])
            errors = fresh["submissions"]["stable_errors"][arm]
            self.assertEqual((errors["missed_timeouts"], errors["false_timeouts"]), (6, 1))

    def test_repeated_deadlines_have_separate_denominators(self):
        selected = self.report["selected"]
        self.assertEqual((selected["inputs"], selected["native_launches"]), (1408, 53136))
        self.assertEqual(selected["pooled"]["matched"]["confirmed"], 69)
        severe = self.report["recheck"]
        self.assertEqual((severe["cases"], severe["native_launches"], len(severe["targets"])), (184, 2592, 11))
        self.assertEqual(len([r for r in severe["targets"] if r["same_input_timeouts"]]), 9)
        self.assertEqual(severe["outcomes"]["targeted"]["installed"]["pooled"]["missed_timeouts"], 9)
        for arm, misses in (("installed", 9), ("base", 5), ("plus", 4)):
            results = severe["outcomes"]["targeted"][arm]
            self.assertEqual(results["pooled"]["mixed"], 2)
            self.assertEqual(results["pooled"]["missed_timeouts"], misses)
            for counts in results.values():
                self.assertEqual(sum(counts.values()), 11)
