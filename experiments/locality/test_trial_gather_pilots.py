"""Check that both wait policies identify the same late inputs without using a mixed peak."""
from unittest import TestCase

from . import (trial_counters, trial_gather_pilots as study, trial_links_results,
               trial_routing_sum, trial_tested_pairs as previous)
from collect import Invalid


class LookupPilots(TestCase):
    def test_only_two_new_confirmed_peaks(self):
        report = study.score()
        self.assertTrue(report["development_only"])
        self.assertFalse(report["trusted_verdict_eligible"])
        self.assertEqual(set(report["studies"]), {"page", "line"})
        for name, result in report["studies"].items():
            self.assertEqual(result["direct"]["clients"],
                             dict(base=previous.CLIENTS["plus"], plus=study.CANDIDATES[name]))
            self.assertEqual(result["direct"]["launches"], 1536)
            timings = result["summary"]["timings"]
            self.assertLess(timings["plus"]["p95"], timings["base"]["p95"])
            for phase, missed in (("original", 4), ("repeat", 6), ("pooled", 4)):
                outcomes = result["replay"]["results"][phase]
                for arm, gains in (("base", 0), ("plus", 2)):
                    self.assertEqual(outcomes["submissions"]["correct_out_of_four"][arm],
                                     [missed - gains, 0, 0, 0, 57 + gains])
                    counts = result["timeout_inputs"][phase]["clients"][arm]["runs"]
                    expected = dict(missed=missed - gains, confirmed=31 + gains, mixed_only=0, passing_only=0)
                    self.assertEqual(counts, [expected] * 4)
                errors = outcomes["input_limits"]["stable_errors"]
                self.assertEqual(errors["base"]["false_timeouts"], errors["plus"]["false_timeouts"])
            pooled = result["replay"]["results"]["pooled"]["input_limits"]
            self.assertEqual(pooled["correct_out_of_four"]["plus"], [9, 0, 0, 0, 474])
            self.assertEqual(pooled["stable_errors"]["plus"]["false_timeouts"], 1)

    def test_matching_counts_cannot_substitute_another_registration(self):
        with self.assertRaisesRegex(Invalid, "different worker study"):
            trial_links_results.collect(registration=trial_routing_sum)
        data = trial_counters.pinned("gather-pilots.json.gz", study.PIN)
        with self.assertRaisesRegex(Invalid, "missing lookup"):
            study.comparison("line", data["page"][:1])
        with self.assertRaises(Invalid):
            trial_links_results.collect(source=study.comparison("line", data["page"]))
