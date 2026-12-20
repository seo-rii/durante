"""Check the lower bounds against independent choices on small observations."""
from itertools import product
from unittest import TestCase
from unittest.mock import patch

from . import trial_report_limits as study
from .device_votes import AC, TLE
from collect import Invalid


class ReportLimits(TestCase):
    def test_minority_counts_each_observation_once_and_preserves_first_runs(self):
        shared = '{"count":2}'
        readings = {"a": [shared] * 4, "b": [shared] * 4, "c": ['{"count":4}'] + [shared] * 3}
        outcomes = {("a", 4): AC, ("b", 4): TLE, ("c", 4): AC, ("c", 8): None}
        result = study.compare(readings, outcomes)
        all_runs = result["all_runs"]
        self.assertEqual((all_runs["observations"], all_runs["values"], all_runs["deadline_errors"]), (12, 2, 4))
        self.assertEqual(all_runs["conflicts"], [dict(ms=4, value=study.model.fingerprint({"count": 2}),
                                                     passed={"a": 4, "c": 3}, timed_out={"b": 4}, errors=4)])
        self.assertEqual(result["first"]["cpu0"]["conflicts"][0]["passed"], {"a": 1})
        self.assertEqual(result["first"]["cpu2"]["conflicts"][0]["passed"], {"a": 1, "c": 1})
        self.assertEqual(result["constant_inputs"]["observations"], 2)
        self.assertEqual(result["constant_inputs"]["time_errors"], 1)

    def test_a_pass_at_a_tighter_limit_can_conflict_with_a_later_timeout(self):
        rows = [("p", 2, AC, 3), ("q", 4, TLE, 3), ("r", 4, AC, 9), ("s", 2, TLE, 9)]
        report = study.count(rows)
        self.assertEqual(report["deadline_errors"], 0)
        self.assertEqual(report["time_errors"], 1)
        self.assertEqual(report["conflicts"], [])

    def test_ties_and_cross_limit_constraints_match_exhaustive_one_time_predictions(self):
        limits = (2, 2, 4, 8, 8, 16)
        for answers in product((AC, TLE), repeat=len(limits)):
            rows = [(str(i), ms, v, 99) for i, (ms, v) in enumerate(zip(limits, answers, strict=True))]
            best = min(sum((t > ms) != (v == TLE) for _, ms, v, _ in rows) for t in range(1, 18))
            self.assertEqual(study.count(rows)["time_errors"], best)

    def test_missing_runs_or_unmatched_inputs_are_rejected(self):
        for readings in ({"p": [1, 2, 3]}, {"p": [1] * 4, "q": [2] * 4}, {}):
            with self.assertRaises(Invalid):
                study.compare(readings, {("p", 2): AC})
        for v, ms in ((None, 2), (AC, True), (TLE, 0)):
            with self.assertRaises(Invalid):
                study.count([("p", ms, v, 1)])

    def test_receipts_must_follow_the_checked_request_order(self):
        with patch.object(study.worker, "read", return_value={"rows": [{"request_sha256": "wrong"}]}), \
             self.assertRaisesRegex(Invalid, "order"):
            study.full_reports({0: [{"packet": "first"}]})


class InstalledReplay(TestCase):
    def test_all_original_limits_without_fitting_or_direct_reports(self):
        with patch.object(study.candidate.trial_projection, "fit", side_effect=AssertionError("refit")), \
             patch.object(study.candidate, "collect", side_effect=AssertionError("direct client")):
            report = study.score()
        self.assertIs(report["trusted_verdict_eligible"], False)
        self.assertEqual(report["authority"], "diagnostic_only")
        self.assertEqual((report["problems"], report["cases"], report["worker_receipts"]), (75, 2220, 8880))
        self.assertEqual((report["input_limits"], report["excluded"]), (17760, 513))
        for results in report["results"].values():
            self.assertEqual(results["all_runs"]["observations"], 4 * 17247)
            for first in results["first"].values():
                self.assertEqual(first["observations"], 17247)
            self.assertGreaterEqual(results["all_runs"]["deadline_errors"], 10)
            self.assertGreaterEqual(results["constant_inputs"]["deadline_errors"], 1)
        full = report["results"]["report"]
        self.assertEqual(full["all_runs"]["values"], 5877)
        self.assertEqual(len(full["all_runs"]["conflicts"]), 7)
        self.assertEqual((full["all_runs"]["deadline_errors"], full["all_runs"]["time_errors"]), (13, 13))
        self.assertEqual(full["constant_inputs"]["deadline_errors"], 1)
        self.assertEqual([s["deadline_errors"] for s in full["first"].values()], [2, 2])
        example = [r for r in full["constant_inputs"]["conflicts"]
                   if r["ms"] == 16 and "keyslots/gcc-split/32768/dense" in r["passed"]]
        self.assertEqual(len(example), 1)
        self.assertIn("keyslots/gcc-split/32768/spread", example[0]["timed_out"])
        for name, expected in (("worker", 13), ("raw", 14)):
            self.assertEqual(report["results"][name]["all_runs"]["deadline_errors"], expected)
            for field in ("deadline_errors", "time_errors"):
                self.assertGreaterEqual(report["results"][name]["all_runs"][field], full["all_runs"][field])
