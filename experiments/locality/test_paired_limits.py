"""Check the native side of the paired shadow study without running any binary."""
from unittest import TestCase, mock

from experiments.locality import paired_limits as study


def trial(ns, reason, *, peak=12_000_000):
    ms = (ns + 999_999) // 1_000_000
    status = "Accepted" if reason == "stdout" else "Time Limit Exceeded"
    account = dict(selected_source="wait_rusage", process_clock_peak_ns=peak, wait_target_ns=ns,
                   wait_user_ns=ns - 1000, wait_system_ns=3000, rusage_baseline_ns=2000)
    shadow = dict(authority="diagnostic_only", primary_status=status, primary_cpu_time_ms=ms,
                  response=dict(cpu_time_ns=999_999_999, status="Runtime Error"))
    result = dict(status=status, verdict_source=reason, cpu_time_ms=ms, cpu_time_ns=ns,
                  cpu_accounting=account, work_measurement_shadow=shadow)
    if status == "Accepted":
        result["exit_code"] = 0
    return dict(limit_ms=13, receipt=result, stdout="42\n" if status == "Accepted" else "")


class NativeReceipts(TestCase):
    def test_only_primary_cpu_and_stdout_decide_completion(self):
        self.assertEqual(study.native(trial(13_000_000, "stdout"), "42\n"), 13_000_000)
        with self.assertRaises(ValueError):
            study.native(trial(13_000_000, "stdout"), "42")
        for reason, peak in (("cpu_time", 13_000_001), ("cpu_time_final", 13_000_000)):
            # A killed native arm may have no output or exit status. Its
            # censored CPU time never becomes an ample reference.
            row = trial(13_001_000, reason, peak=peak)
            self.assertEqual(study.native(row, "42\n"), 13_001_000)
            with self.assertRaises(ValueError):
                study.native(dict(row, limit_ms=study.AMPLE), "42\n")

    def test_clock_and_limit_must_explain_the_native_outcome(self):
        for row in (trial(13_001_000, "stdout"), trial(13_000_000, "cpu_time_final"),
                    trial(13_001_000, "wall_time"), trial(13_001_000, "cpu_time"),
                    trial(13_001_000, "cpu_time_final", peak=13_000_001)):
            with self.subTest(row=row), self.assertRaises(ValueError):
                study.native(row, "42\n")
        for key, bad in (("exit_code", 1), ("stdout_truncated", True), ("cpu_time_ms", 12),
                         ("raw_cpu_time_ns", 13_000_000), ("cpu_time_sampling", {})):
            row = trial(13_000_000, "stdout")
            row["receipt"][key] = bad
            with self.subTest(key=key), self.assertRaises(ValueError):
                study.native(row, "42\n")
        row = trial(13_000_000, "stdout")
        row["receipt"]["work_measurement_shadow"]["primary_cpu_time_ms"] = 12
        with self.assertRaises(ValueError):
            study.native(row, "42\n")

    def test_changed_registration_is_rejected_before_build(self):
        with mock.patch.object(study, "git", return_value=b"{}"), self.assertRaises(ValueError):
            study.references("unused")
        with mock.patch.object(study.subprocess, "run") as build:
            with self.assertRaises(ValueError):
                next(study.inputs([], None))
            build.assert_not_called()


class Comparisons(TestCase):
    def test_one_vote_per_distinct_limit_across_both_boots(self):
        def cell(ms, *outcomes):
            return dict(limit_ms=ms, trials=[dict(boot=boot, timeout=timeout)
                                             for boot, timeout in zip(study.orders.BOOTS, outcomes)
                                             for _ in range(3)])

        rows = [dict(peer_samples_ns=[20_000_000] * 5, limits=[]),
                dict(peer_samples_ns=[20_000_000] * 3,
                     limits=[cell(13, True, True), cell(19, True, False), cell(20, False)]),
                dict(peer_samples_ns=[20_000_000] * 3, limits=[cell(13, False), cell(22, True)])]
        result = study.comparisons(rows, [20_000_000, 13_000_000, 22_000_001])
        self.assertEqual(result["trials"], dict(n=21, native_timeouts=12, false_pass=9, false_timeout=3))
        self.assertEqual(result["distinct_cpu_limits"],
                         dict(n=4, native_timeouts=2, false_pass=1, false_timeout=1, correct=2, split=1))
        self.assertEqual(result["repeat"]["n"], 3)
        with self.assertRaises(ValueError):
            study.comparisons(rows, [13_000_000])
