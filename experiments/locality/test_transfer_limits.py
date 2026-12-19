"""Exercise the native-only receipt boundary and one-observation verdict replay."""
from collections import Counter
from copy import deepcopy
from unittest import TestCase, mock

from experiments.locality import transfer_limits as study
from experiments.locality.contest import AC, TLE, WA


class Receipts(TestCase):
    def setUp(self):
        self.events = [f"[001] sched_process_exec: filename={path} pid=7"
                       for path in ("/opt/durante/server", "./Main")]
        accounting = dict(selected_source="wait_rusage", wait_target_ns=9, wait_user_ns=8,
                          wait_system_ns=3, rusage_baseline_ns=2)
        self.row = dict(cell=["input", "solver", 1, "wrong"], stdout="abc",
                        result=dict(status=WA, verdict_source="stdout", exit_code=0,
                                    cpu_time_ns=9, cpu_accounting=accounting))

    def test_wrong_oracle_still_requires_the_true_stdout(self):
        self.assertEqual(study.receipt(self.row, self.events, "abc", study.SHARED)["status"], WA)
        self.row["stdout"] = "bad"
        with self.assertRaisesRegex(ValueError, "output"):
            study.receipt(self.row, self.events, "abc", study.SHARED)

    def test_only_connectivity_allows_a_partial_timeout_output(self):
        self.row["result"].update(status=TLE, verdict_source="cpu_time_final")
        self.row["stdout"] = "ab"
        self.assertEqual(study.receipt(self.row, self.events, "abc", study.DC)["status"], TLE)
        for panel, output, cause in ((study.SHARED, "abc", "cpu_time"), (study.DC, "zzz", "cpu_time"),
                                     (study.DC, "abc", "wall_time")):
            self.row["result"]["verdict_source"] = cause
            with self.subTest(panel=panel, output=output, cause=cause), self.assertRaisesRegex(ValueError, "timeout"):
                study.receipt(self.row, self.events, output, panel)

    def test_reject_instrumented_or_inconsistent_native_reference(self):
        for change in (dict(cpu_time_ns=10), dict(work_measurement={}), dict(work_measurement_confirmation={})):
            row = deepcopy(self.row)
            row["result"].update(change)
            with self.subTest(change=change), self.assertRaises(ValueError):
                study.receipt(row, self.events, "abc", study.SHARED)
        for trace in (self.events[:1], [self.events[0], self.events[1].replace("Main", "drrun")],
                      [self.events[0], self.events[1].replace("[001]", "[002]")]):
            with self.subTest(trace=trace), self.assertRaisesRegex(ValueError, "measured"):
                study.receipt(self.row, trace, "abc", study.SHARED)


class Verdicts(TestCase):
    def test_one_estimate_for_every_deadline_including_equality_and_split_votes(self):
        def cell(limit, mode, votes):
            return dict(cell=mode, limit_ms=limit, mode=mode, oracle_sha256="bad" if mode == "wrong" else "good",
                        trials=[dict(status=s) for s in votes])

        row = dict(panel=study.DC, expected_sha256="good",
                   limits=[cell(1, "correct", [TLE] * 6), cell(2, "wrong", [TLE, WA] * 3),
                           cell(2, "off-limit", [AC] * 6)])
        with mock.patch.object(study.validation, "times", return_value={"ordinary": [2_000_000]}) as price:
            result = study.score([row], {})
            price.assert_called_once_with([row], {"ordinary": {}})
        self.assertEqual([c["predicted"] for c in result["cells"]], [TLE, WA, AC])
        self.assertEqual(result["all"]["split_cells"], 1)
        self.assertEqual(result["all"]["unanimous"]["correct"], 2)
        self.assertEqual(result["all"]["trials"]["missed_timeouts"], 3)
        self.assertEqual(result["correct_mode"]["cells"], 1)


class Archive(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = study.revision.read(study.ARCHIVE)

    def test_one_capture_per_binary_input_and_two_boot_receipts(self):
        self.assertEqual(study.model.fingerprint(self.data),
                         "43daa32565b5ad6c26e8ae0138e0da844dc297a578b29d8023615e8bda732687")
        rows = study.validate(self.data)
        self.assertEqual(Counter(r["panel"] for r in rows), {study.SHARED: 30, study.DC: 12})
        self.assertEqual(len({(r["binary_sha256"], r["input_sha256"]) for r in rows}), 42)
        self.assertEqual(len({r["binary_sha256"] for r in rows}), 22)
        self.assertEqual(len({r["input_sha256"] for r in rows}), 8)
        self.assertEqual(Counter(r["panel"] for r in rows for c in r["limits"]), {study.SHARED: 60, study.DC: 49})
        self.assertEqual(len({c["request_sha256"] for r in rows for c in r["limits"]}), 109)
        self.assertEqual(len({t["trial_sha256"] for r in rows for c in r["limits"] for t in c["trials"]}), 654)
        study.disjoint(rows)

    def test_changed_registration_capture_or_client_is_rejected(self):
        for field, key in (("reference", "limits"), ("observations", "instructions"),
                           ("observations", "activity"), ("reference", "binary_sha256")):
            data = deepcopy(self.data)
            data[field][0][key] = None
            with self.subTest(field=field, key=key), self.assertRaises(ValueError):
                study.validate(data)
        for key, val in (("clock", False), ("client_options", []), ("source_commit", study.model.SOURCE)):
            data = deepcopy(self.data)
            data["meta"][key] = val
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, "capture"):
                study.validate(data)

    def test_truncated_or_reordered_observations_fail_even_with_recomputed_digest(self):
        runs = self.data["observations"]
        for observations in (runs[:-1], runs[::-1]):
            data = dict(self.data, observations=observations, observations_sha256=study.model.fingerprint(observations))
            with self.assertRaises(ValueError):
                study.validate(data)
