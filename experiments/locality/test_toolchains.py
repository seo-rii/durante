"""Replay the registered local worker responses. No guest binaries required."""
from collections import Counter
from unittest import TestCase

from experiments.locality import default_model as model, long_worker as worker, revision, toolchains


class Toolchains(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = revision.read(toolchains.ARCHIVE)
        cls.rows = cls.data["rows"]
        cls.cases = {r["case"]: r for r in worker.cases(toolchains=True)}

    def test_balanced_positions_and_identical_inputs(self):
        self.assertEqual(model.fingerprint(self.data),
                         "b73e744b0376cfe9561462cbf8b538121dc823e458d5b5d275e785650a33ee39")
        self.assertEqual(len(self.rows), 256)
        self.assertEqual(len(self.cases), 32)
        for lang in worker.TOOLCHAINS:
            selected = [r for r in self.cases.values() if r["language"] == lang]
            self.assertEqual([(r["stdin"], r["expected_stdout"]) for r in selected],
                             [(r["stdin"], r["expected_stdout"]) for r in worker.cases()
                              if r["language"] == "CPP20"][:8])
            self.assertEqual(Counter(i // 32 for i, row in enumerate(self.rows)
                                     if row["arm"] == "metered" and self.cases[row["case"]]["language"] == lang),
                             Counter(range(8)))

    def test_unavailable_attempts_are_not_predictions_or_speedups(self):
        rows = toolchains.validate(self.data)
        self.assertEqual(len(rows), 32)
        for row in rows:
            self.assertEqual(len(row["samples"]), 7)
            if row["language"] == "GO":
                self.assertEqual(row["failure"], "thread_synchronization")
                self.assertNotIn("estimated_ns", row)
            else:
                self.assertGreater(row["estimated_ns"], 0)
                self.assertNotIn("failure", row)
        result = toolchains.score(self.data)
        self.assertTrue(result["local_only"])
        self.assertEqual(result["model_sha256"], model.FROZEN_SHA256)
        self.assertEqual(result["all"]["timing"]["n"], 24)
        self.assertEqual(result["languages"]["GO"],
                         dict(attempts=8, scored=0, unavailable=dict(thread_synchronization=8)))
        self.assertEqual(result["all"]["metered_over_native"],
                         toolchains.summarize([r for r in rows if "failure" not in r])["metered_over_native"])

    def test_refuse_reordered_missing_or_repeated_runs(self):
        for bad in ([self.rows[1], self.rows[0], *self.rows[2:]], self.rows[:-1], self.rows + self.rows[:1]):
            with self.assertRaises(ValueError):
                toolchains.validate(dict(self.data, rows=bad))

    def reject(self, row, **change):
        trial = dict(row, result=dict(row["result"], **change))
        with self.assertRaises(ValueError):
            toolchains.validate(dict(self.data, rows=[trial if r is row else r for r in self.rows]))

    def test_both_success_and_failure_need_the_same_engine(self):
        for language in worker.TOOLCHAINS:
            row = next(r for r in self.rows if r["arm"] == "metered" and self.cases[r["case"]]["language"] == language)
            raw = row["result"]["work_measurement"]
            self.reject(row, lang="CPP20")
            self.reject(row, stdout="wrong")
            self.reject(row, work_measurement=dict(raw, family="cpp" if raw["family"] == "native" else "native"))
            self.reject(row, work_measurement=dict(raw, installation=dict(raw["installation"], client_sha256="f"*64)))

    def test_unrelated_failures_and_partial_counts_rejected(self):
        row = next(r for r in self.rows if r["arm"] == "metered" and r["result"]["status"] == "Runtime Error")
        raw = row["result"]["work_measurement"]
        stderr = row["result"]["stderr"]
        for change in (dict(exit_code=40.0), dict(stderr="another error"), dict(exit_code=1),
                       dict(stderr=None), dict(stderr_truncated=True), dict(stderr="other\n" + stderr),
                       dict(stderr=stderr + "other\n"), dict(stderr=stderr.rstrip()),
                       dict(status=worker.TLE), dict(verdict_source="cpu_time")):
            with self.subTest(change=change):
                self.reject(row, **change)
        for change in (dict(complete=True), dict(reason="other"), dict(instructions=1), dict(rep_bytes=0),
                       dict(scope="other"), dict(metric="other"), dict(signals_observed=1),
                       dict(signals_observed=False), dict(unsupported_rep_entries=0), dict(Instructions=1),
                       dict(cpuid_profile="fixed"), dict(latency_bound={}), dict(memory_operand_bytes={}),
                       dict(images=False), dict(activity={})):
            with self.subTest(change=change):
                self.reject(row, work_measurement=dict(raw, **change))
        with self.assertRaises(ValueError):
            model.predict(row["result"], model.read_model())
