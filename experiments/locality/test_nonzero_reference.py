"""Verify the two-boot 96 ms exit boundary without a worker or a toolchain."""
from collections import Counter
from unittest import TestCase

from experiments.locality import nonzero_reference as study


class NonzeroReference(TestCase):
    def test_six_distinct_pairs_with_two_boot_votes_in_order(self):
        rows = study.references()
        self.assertEqual([row["case"] for row in rows],
                         [f"nonzero/{pattern}/{solver}_nonzero" for pattern in ("linear", "permuted", "holdout")
                          for solver in ("pointer", "block_jumps")])
        self.assertEqual(len({r["binary_sha256"] for r in rows}), 2)
        self.assertEqual(len({(r["input_sha256"], r["expected_sha256"]) for r in rows}), 3)
        self.assertEqual(len({(r["binary_sha256"], r["input_sha256"]) for r in rows}), 6)
        self.assertEqual(len({r["request_sha256"] for r in rows}), 6)
        self.assertEqual(len({t["native_sha256"] for r in rows for t in r["trials"]}), 36)
        votes = Counter()
        for row in rows:
            self.assertEqual((row["language"], row["limit_ms"]), ("CPP20", 96))
            self.assertEqual([(t["boot"], t["rep"]) for t in row["trials"]],
                             [(b, i) for b in ("primary", "repeat") for i in range(3)])
            for trial in row["trials"]:
                votes[trial["status"]] += 1
                self.assertLess(trial["process_clock_peak_ns"], trial["cpu_ns"])
                if trial["status"] == "Runtime Error":
                    self.assertLessEqual(trial["cpu_ns"], 96_000_000)
                    self.assertEqual((trial["verdict_source"], trial["exit_code"]), ("exit_code", 1))
                    self.assertEqual(trial["stdout_sha256"], row["expected_sha256"])
                else:
                    self.assertGreater(trial["process_clock_peak_ns"], 96_000_000)
                    self.assertEqual((trial["verdict_source"], trial["exit_code"]), ("cpu_time", None))
        self.assertEqual(votes, {"Runtime Error": 25, "Time Limit Exceeded": 11})

    def test_five_timeouts_are_not_a_unanimous_decision(self):
        rows = study.references()
        self.assertEqual([r["unanimous"] for r in rows], [study.RE, study.RE, study.TLE, study.RE, None, study.RE])
        mixed = rows[4]
        self.assertEqual(mixed["case"], "nonzero/holdout/pointer_nonzero")
        self.assertEqual([t["status"] for t in mixed["trials"]], [study.TLE] * 3 + [study.RE] + [study.TLE] * 2)
        self.assertEqual(mixed["trials"][3]["cpu_ns"], 95_464_000)

    def test_reject_forged_or_reordered_reference(self):
        rows = study.references()
        for changed in (rows[::-1], rows[:-1], rows + rows[:1], tuple(rows)):
            with self.assertRaises(ValueError):
                study.checked(changed)
        for field in ("input_sha256", "binary_sha256", "request_sha256", "expected_sha256", "unanimous"):
            with self.subTest(field=field), self.assertRaises(ValueError):
                study.checked([rows[0] | {field: None}] + rows[1:])
        rows[4]["trials"][3] = rows[4]["trials"][4]
        with self.assertRaises(ValueError):
            study.checked(rows)

    def sample(self, ns, peak):
        return dict(cpu_time_ns=ns, cpu_time_ms=(ns + 999_999) // 1_000_000,
                    cpu_accounting=dict(selected_source="wait_rusage", process_clock_peak_ns=peak,
                                        wait_user_ns=ns, wait_system_ns=0, rusage_baseline_ns=0, wait_target_ns=ns))

    def test_nonzero_requires_exact_output_and_no_budget_overrun(self):
        row = dict(self.sample(96_000_000, 95_000_000), status=study.RE, verdict_source="exit_code",
                   exit_code=1, stdout="ok\n")
        self.assertEqual(study.receipt(row, "ok\n", "ok\n")["status"], study.RE)
        for change in (dict(status="Accepted"), dict(exit_code=0), dict(exit_code=True), dict(exit_code=2),
                       dict(verdict_source="durante_judge"), dict(work_measurement_confirmation={}),
                       dict(stdout="ok"), dict(stdout_truncated=True), self.sample(96_000_001, 95_000_000)):
            with self.subTest(change=change), self.assertRaises(ValueError):
                study.receipt(row | change, "ok\n", "ok\n")
        with self.assertRaises(ValueError):
            study.receipt(row, "ok\n", "other")

    def test_timeout_requires_native_stop_and_oracle_prefix(self):
        row = dict(self.sample(96_000_002, 96_000_001), status=study.TLE, verdict_source="cpu_time")
        self.assertEqual(study.receipt(row, "o", "ok\n")["status"], study.TLE)
        for change in (dict(verdict_source="cpu_time_final"), dict(exit_code=1), dict(work_measurement={}),
                       self.sample(96_000_002, 96_000_000)):
            with self.subTest(change=change), self.assertRaises(ValueError):
                study.receipt(row | change, "o", "ok\n")
        with self.assertRaises(ValueError):
            study.receipt(row, "x", "ok\n")
