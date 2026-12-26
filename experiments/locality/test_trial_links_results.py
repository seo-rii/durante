"""Keep both native rounds separate from the two four-pass direct clients."""
from unittest import TestCase

from . import (default_model as model, trial_entry, trial_links_results as study, trial_saved_update as saved,
               trial_tested_pairs as clients)
from collect import Invalid


class IndependentComparison(TestCase):
    def test_all_eight_builds_use_one_estimate_at_a_time(self):
        report = study.score()
        self.assertFalse(report["trusted_verdict_eligible"])
        self.assertEqual((report["native_launches"], report["worker_receipts"]), (6144, 256))
        self.assertEqual(report["direct"]["clients"], clients.CLIENTS)
        self.assertEqual((report["direct"]["cpus"], report["direct"]["launches"]), ((1, 3), 1536))
        self.assertEqual(report["summary"]["cases"], 64)
        self.assertEqual(report["times_ns"].keys(), {s["name"] for s in clients.cases(clients.NEW)})
        for row in report["times_ns"].values():
            self.assertEqual(set(row), {"native", "repeat", "installed", "base", "plus"})
            for values in row.values():
                self.assertEqual(len(values), 4)
                self.assertTrue(all(type(v) is int and v > 0 for v in values))
        self.assertEqual(set(report["problems"]), {"unlinking", "solidtiles"})
        for problem in report["problems"].values():
            self.assertEqual(problem["cases"], 32)
        self.assertEqual(report["summary"]["methods"]["pairs"], 32)

        for phase, missed, wrong, passed in (("original", 4, 14, 473), ("repeat", 6, 17, 482),
                                             ("pooled", 4, 11, 472)):
            outcome = report["replay"]["results"][phase]
            for arm in ("installed", "base", "plus"):
                self.assertEqual(outcome["submissions"]["correct_out_of_four"][arm], [missed, 0, 0, 0, 57])
                if arm != "installed":
                    self.assertEqual(outcome["input_limits"]["correct_out_of_four"][arm],
                                     [wrong, 0, 0, 0, passed])
                counts = report["timeout_inputs"][phase]["clients"][arm]["runs"]
                expected = dict(missed=missed, confirmed=31, mixed_only=0, passing_only=0)
                self.assertEqual(counts, [expected] * 4)
        stable = report["replay"]["results"]["pooled"]["submissions"]["stable_errors"]
        self.assertEqual(stable["plus"]["by_problem"], {"unlinking": dict(missed_timeouts=4, false_timeouts=0)})

    def test_old_panels_and_invalid_cpu_are_rejected(self):
        panel = clients.PANELS[clients.NEW]
        for cpu in (True, 1.0, 2):
            with self.assertRaises(Invalid):
                clients.read(clients.NEW, cpu)
        for cpu in panel.cpus:
            with self.assertRaisesRegex(Invalid, "protocol"):
                trial_entry.checked(saved.read("reuse", cpu), cpu, clients.cases(clients.NEW),
                                    model.read_model(), panel)
