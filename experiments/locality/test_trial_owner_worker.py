"""Authenticate all runs of the last event and shortest span schedules."""
from contextlib import redirect_stderr
from io import StringIO
from unittest import TestCase
from unittest.mock import patch

from . import (trial_links_worker as worker, trial_owner_span as study, trial_ready, trial_routing_sum)
from collect import Invalid


class OwnerWorker(TestCase):
    def test_installed_and_repeated_recordings(self):
        report = worker.score(registration=study)
        self.assertFalse(report["trusted_verdict_eligible"])
        self.assertEqual(report["authority"], "diagnostic_only")
        self.assertEqual(report["requests"], study.BATCH.registration)
        self.assertEqual(report["server"], trial_ready.SERVER)
        self.assertEqual(report["worker_cpus"], (0, 2))
        self.assertEqual((report["native_launches"], report["worker_receipts"], report["unique_streams"]),
                         (6144, 256, 6400))
        self.assertEqual(report["sources"], {k: {"wait_rusage": n} for k, n in
                                             (("native", 3072), ("metered", 256), ("repeat", 3072))})
        self.assertEqual(len(report["rows"]), 64)
        self.assertEqual({row["ms"] for row in report["rows"]}, set(study.BATCH.deadlines))
        # The two held-out 256 ms timeouts remain in the votes, so
        # the affected submissions are mixed rather than passing.
        self.assertEqual(report["control_change"]["censored"], 2)
        self.assertEqual({row["program"] for row in report["rows"] if row["ms"] == 256 and row["pooled"] is None},
                         {"lastowner/gcc-direct", "lastowner/gcc-staged"})
        for phase, inputs, submissions in (("original", (17, 0, 480), (3, 0, 59)),
                                           ("repeat", (20, 1, 476), (3, 0, 54)),
                                           ("pooled", (17, 0, 468), (3, 0, 53))):
            outcome = report["results"][phase]
            for unit, total, expected in (("submissions", 64, submissions), ("input_limits", 512, inputs)):
                counts = outcome[unit]["correct_out_of_four"]["worker"]
                errors = outcome[unit]["stable_errors"]["worker"]
                self.assertEqual((errors["missed_timeouts"], errors["false_timeouts"], counts[-1]), expected)
                self.assertEqual(sum(counts) + outcome[unit]["excluded"], total)

    def test_reject_reused_native_votes_and_crossed_schedules(self):
        for cpu in (False, 1, 2.0):
            with self.assertRaises(Invalid):
                worker.read_repeat(cpu, registration=study)
        other = worker.read_repeat(2, registration=trial_routing_sum)
        with patch.object(worker.trial_counters.revision, "read", return_value=other), self.assertRaises(Invalid):
            worker.read_repeat(2, registration=study)
        for requested, recorded in zip(study.GROUPS, trial_routing_sum.GROUPS, strict=True):
            with self.assertRaisesRegex(ValueError, "wrong accepted result|different (fixed|metered) requests"):
                trial_ready.checked(trial_ready.read(recorded, 0), requested, 0, set())

        def duplicate(cpu, *, registration):
            return trial_ready.read(registration.GROUPS[0], cpu)

        with patch.object(worker, "read_repeat", duplicate), self.assertRaisesRegex(Invalid, "reused"):
            worker.acquire(worker.model.read_model(), registration=study)

    def test_one_registration_per_invocation(self):
        with patch("sys.argv", ["worker", "--owner-span", "--routing-sum"]), redirect_stderr(StringIO()), \
             self.assertRaises(SystemExit) as error:
            worker.main()
        self.assertEqual(error.exception.code, 2)
