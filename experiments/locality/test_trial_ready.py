"""Keep the target-ready build separate from the original 75-problem comparison."""
from contextlib import redirect_stderr
from io import StringIO
from unittest import TestCase
from unittest.mock import patch

from . import trial_ready as study, trial_v15r1 as original
from collect import Invalid


class ReadyWorker(TestCase):
    def test_only_complete_schedules_for_one_build_are_allowed(self):
        new = study.trial_links_grid.GROUPS
        for ready, pair in ((False, new), (True, (original.REUSE[0], new[1])),
                            (True, (new[0], original.REUSE[1])), (True, new[::-1]),
                            (True, new[:1]), (1, original.REUSE)):
            with self.subTest(pair=pair, ready=ready), self.assertRaisesRegex(Invalid, "unregistered build"):
                study.recording({}, set(), ready=ready, pair=pair)

    def test_same_schedules_have_independent_outcomes(self):
        report = study.score()
        self.assertEqual(report["authority"], "diagnostic_only")
        self.assertFalse(report["trusted_verdict_eligible"])
        self.assertEqual(report["unique_streams"], 6656)
        self.assertNotEqual(original.SERVER, study.SERVER)
        for name, server, inputs, submissions in (
                ("original", original.SERVER, (22, 474), (5, 59)),
                ("ready", study.SERVER, (20, 462), (4, 56))):
            build = report["builds"][name]
            self.assertEqual(build["server"], server)
            self.assertEqual(build["sources"], {"native": {"wait_rusage": 3072},
                                                "metered": {"wait_rusage": 256}})
            self.assertEqual((build["native_launches"], build["worker_receipts"]), (3072, 256))
            for key, expected in (("input_limits", inputs), ("submissions", submissions)):
                outcome = build["summary"][key]
                errors = outcome["stable_errors"]["worker"]
                self.assertEqual((errors["missed_timeouts"], errors["false_timeouts"]), (expected[0], 0))
                self.assertEqual(outcome["correct_out_of_four"]["worker"], [expected[0], 0, 0, 0, expected[1]])
        self.assertEqual(report["original_to_ready"], {
            "input_limits": {"pass": {"pass": 346, "timeout": 0, "mixed": 11},
                             "timeout": {"pass": 0, "timeout": 134, "mixed": 5},
                             "mixed": {"pass": 2, "timeout": 0, "mixed": 14}},
            "submissions": {"pass": {"pass": 34, "timeout": 0, "mixed": 3},
                            "timeout": {"pass": 0, "timeout": 26, "mixed": 1},
                            "mixed": {"pass": 0, "timeout": 0, "mixed": 0}},
            "submissions_with_changed_prediction": 0,
        })

    def test_build_identity_and_archive_are_independently_pinned(self):
        for group in original.REUSE:
            ready, old = study.read(group, 0), original.read(group, 0)
            with self.assertRaisesRegex(Invalid, "server"):
                original.checked(ready, group, 0, set())
            with self.assertRaisesRegex(Invalid, "server"):
                study.checked(old, group, 0, set())
            with self.assertRaisesRegex(Invalid, "CPU"):
                study.checked(ready, group, 2, set())
            # The new server digest alone cannot authenticate an older recording.
            old["meta"] = ready["meta"]
            with patch.object(study.revision, "read", return_value=old), self.assertRaisesRegex(Invalid, "archive"):
                study.read(group, 0)
        for group, cpu in (("original", 0), ("reuse", False), ("reuse-native", 2.0)):
            with self.assertRaises(Invalid):
                study.read(group, cpu)

    def test_duplicate_streams_and_changes_to_either_order_are_rejected(self):
        data = study.read("reuse", 0)
        old = original.read("reuse-native", 2)
        seen = set()
        original.checked(old, "reuse-native", 2, seen)
        row = data["rows"][0]
        row["sse_sha256"] = old["rows"][0]["trials"][0]["receipt"]["sse_sha256"]
        with self.assertRaisesRegex(Invalid, "reused"):
            study.checked(data, "reuse", 0, seen)
        for group in original.REUSE:
            data = study.read(group, 2)
            rows = data["rows"]
            rows[-1], rows[-2] = rows[-2], rows[-1]
            with self.assertRaisesRegex(Invalid, "order"):
                study.checked(data, group, 2, set())

    def test_capture_is_opt_in_and_needs_a_group_for_both_builds(self):
        for module in (study, original):
            for args in (["--pack", "fake"], ["--check", "fake", "--cpu", "0"],
                         ["--reports", "--group", "reuse"], ["--group", "reuse", "--prepare", "new", "--cpu", "2"]):
                with patch("sys.argv", ["capture", *args]), redirect_stderr(StringIO()), self.assertRaises(SystemExit):
                    module.main()
        with patch("sys.argv", ["capture", "--unseen"]), redirect_stderr(StringIO()), self.assertRaises(SystemExit):
            study.main()
