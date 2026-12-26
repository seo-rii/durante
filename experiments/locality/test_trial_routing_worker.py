"""Keep the two native runs and the installed measurements on their own requests."""
from unittest import TestCase
from unittest.mock import patch

from . import trial_links_grid, trial_links_worker as worker, trial_ready, trial_routing_sum as study
from .device_votes import TLE
from collect import Invalid


class RoutingWorker(TestCase):
    def test_installed_deadlines_on_both_recordings(self):
        report = worker.score(registration=study)
        self.assertFalse(report["trusted_verdict_eligible"])
        self.assertEqual(report["authority"], "diagnostic_only")
        self.assertEqual(report["requests"], study.BATCH.registration)
        self.assertEqual(report["server"], trial_ready.SERVER)
        self.assertEqual(report["worker_cpus"], (0, 2))
        self.assertEqual((report["native_launches"], report["worker_receipts"], report["unique_streams"]),
                         (6144, 256, 6400))
        self.assertEqual(report["sources"], {k: {"wait_rusage": n} for k, n in
                                             (("native", 3072), ("repeat", 3072), ("metered", 256))})
        for phase, missed, correct, counts in (("original", 2, 60, [10, 0, 0, 1, 481]),
                                                ("repeat", 2, 59, [6, 1, 0, 0, 481]),
                                                ("pooled", 1, 59, [5, 0, 0, 0, 472])):
            outcome = report["results"][phase]
            self.assertEqual(outcome["submissions"]["correct_out_of_four"]["worker"],
                             [missed, 0, 0, 0, correct])
            self.assertEqual(outcome["submissions"]["stable_errors"]["worker"]["false_timeouts"], 0)
            self.assertEqual(outcome["input_limits"]["correct_out_of_four"]["worker"], counts)

        # A different 32 ms timeout is missed in each round. Pooling must
        # leave both unsettled instead of treating either as a pass.
        rows = {(row["program"], row["ms"]): row for row in report["rows"]}
        self.assertEqual(len(rows), 64)
        for compiler, expected in (("gcc", (TLE, None, None)), ("rust", (None, TLE, None))):
            row = rows[f"rerouting/{compiler}-fused", 32]
            self.assertEqual(tuple(row[p] for p in ("original", "repeat", "pooled")), expected)
            self.assertLess(max(row["peaks_ns"]["worker"]), 32_000_000)

    def test_reject_a_repeat_from_another_panel_or_the_original_grid(self):
        for cpu in (1, True, 2.0):
            with self.assertRaises(Invalid):
                worker.read_repeat(cpu, registration=study)
        prior = worker.read_repeat(0, registration=trial_links_grid)
        with patch.object(worker.trial_counters.revision, "read", return_value=prior), self.assertRaises(Invalid):
            worker.read_repeat(0, registration=study)

        def duplicate(cpu, *, registration):
            return trial_ready.read(registration.GROUPS[0], cpu)

        with patch.object(worker, "read_repeat", duplicate), self.assertRaisesRegex(Invalid, "reused"):
            worker.acquire(worker.model.read_model(), registration=study)
