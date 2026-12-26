"""Test the lookup on new inputs without pooling development and independent votes."""
from unittest import TestCase
from unittest.mock import patch

from . import (trial_gather_pairs as clients, trial_links_grid, trial_links_results as results,
               trial_ready, trial_routing_sum)
from .device_votes import TLE
from collect import Invalid


class GatherResults(TestCase):
    def check_group(self, registration):
        report = results.score(source=clients, registration=registration)
        self.assertIs(report["development_only"], registration is trial_links_grid)
        self.assertFalse(report["trusted_verdict_eligible"])
        self.assertEqual(report["server"], trial_ready.SERVER)
        self.assertEqual((report["native_launches"], report["worker_receipts"]), (6144, 256))
        self.assertEqual(report["direct"]["clients"], clients.CLIENTS)
        self.assertEqual(report["direct"]["registration"], registration.DIRECT)
        self.assertEqual(report["direct"]["launches"], 1536)
        self.assertEqual(report["times_ns"].keys(), {s["name"] for s in registration.cases()})
        for row in report["times_ns"].values():
            self.assertEqual(set(row), {"native", "repeat", "installed", "base", "plus"})
            self.assertTrue(all(len(t) == 4 and min(t) > 0 for t in row.values()))
        return report

    def test_both_development_corrections_identify_late_inputs(self):
        report = self.check_group(trial_links_grid)
        changes = [dict(case="unlinking/gcc-" + method, ms=16, native=TLE) for method in ("columns", "records")]
        for phase, wrong, inputs in (("original", 2, 11), ("repeat", 4, 15), ("pooled", 2, 9)):
            verdicts = report["replay"]["results"][phase]
            submissions = verdicts["submissions"]
            self.assertEqual(submissions["changes_to_plus"]["base"], dict(corrected=changes, regressed=[]))
            self.assertEqual(submissions["correct_out_of_four"]["plus"], [wrong, 0, 0, 0, 59])
            self.assertEqual(verdicts["input_limits"]["correct_out_of_four"]["plus"][0], inputs)
            self.assertEqual(report["timeout_inputs"][phase]["clients"]["plus"]["runs"],
                             [dict(missed=wrong, confirmed=33, mixed_only=0, passing_only=0)] * 4)

    def test_new_inputs_have_identical_direct_verdicts_and_four_mixed_limits(self):
        report = self.check_group(trial_routing_sum)
        for phase, missed, correct, inputs in (("original", 1, 61, 8), ("repeat", 1, 60, 5), ("pooled", 0, 60, 3)):
            verdicts = report["replay"]["results"][phase]
            for unit in verdicts.values():
                self.assertEqual(unit["changes_to_plus"]["base"], dict(corrected=[], regressed=[]))
                self.assertEqual(unit["correct_out_of_four"]["base"], unit["correct_out_of_four"]["plus"])
            self.assertEqual(verdicts["submissions"]["correct_out_of_four"]["plus"], [missed, 0, 0, 0, correct])
            self.assertEqual(verdicts["input_limits"]["correct_out_of_four"]["plus"][0], inputs)
            self.assertEqual(report["timeout_inputs"][phase]["clients"]["plus"]["runs"],
                             [dict(missed=missed, confirmed=36, mixed_only=0, passing_only=0)] * 4)
        pooled = report["replay"]["results"]["pooled"]
        self.assertEqual(pooled["submissions"]["excluded"], 4)
        self.assertEqual(pooled["input_limits"]["excluded"], 35)
        self.assertEqual(pooled["submissions"]["changes_to_plus"]["installed"], dict(
            corrected=[dict(case="rerouting/gcc-fused", ms=16, native=TLE)], regressed=[]))
        errors = pooled["input_limits"]["stable_errors"]["plus"]
        self.assertEqual((errors["missed_timeouts"], errors["false_timeouts"]), (2, 1))

    def test_reject_another_panel_even_with_the_same_clients_and_case_count(self):
        data = clients.read("links-grid", 1)
        with patch.object(clients.trial_feedback.trial_counters.revision, "read", return_value=data), \
             self.assertRaisesRegex(Invalid, "different counter archive"):
            clients.read("routing-sum", 1)
        for cpu in (True, 1.0, 2):
            with self.assertRaises(Invalid):
                clients.read("routing-sum", cpu)
