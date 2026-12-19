"""Cases from the worker's native/metered/native reference protocol."""
from copy import deepcopy
import gzip
from unittest import TestCase
from unittest.mock import patch

from experiments.locality import default_model as model, triplets


class Triplets(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.archive = model.decode_report(gzip.decompress(triplets.ARCHIVE.read_bytes()))
        cls.data = cls.archive["cpp-reference-v1"]
        cls.frozen = model.read_model()

    def test_registered_reference_runs(self):
        self.assertEqual(model.fingerprint(self.archive), "8330c7c087fa3f0e3d1ee603d2d0672a8755b02cc6464b299bd86ec9872ef151")
        results = triplets.archived()
        self.assertEqual(set(results), set(triplets.REGISTRATIONS))
        # Counts on this local host. They describe these archives only.
        counts = {"cpp-reference-v1": (10, 15, 15, 9, 4), "runtime-reference-v1": (0, 12, 1, 0, 0),
                  "rust-long-reference-v1": (11, 15, 15, 3, 3)}
        for name, panel in results.items():
            self.assertEqual(panel["model_sha256"], model.FROZEN_SHA256)
            self.assertFalse(panel["trusted_verdict_eligible"])
            self.assertEqual((panel["n"], panel["repetitions"]), (15, 3))
            self.assertEqual(tuple(panel[k] for k in ("native_gates", "work_gates", "stable_estimates",
                                                       "within_20pct", "numeric_gates")), counts[name])
            # Each estimated time uses just the middle execution of
            # its triplet. The first and last runs supply CPU labels.
            self.assertEqual(panel, triplets.score(dict(self.archive[name],
                                                       samples=self.archive[name]["samples"][::-1])))
            index = {(r["workload"], r["scale"]): r for r in panel["cases"]}
            for row in self.archive[name]["samples"]:
                item = index[row["workload_id"], row["scale"]]
                prediction = model.predict(row["metered"]["work_measurement"], self.frozen)
                self.assertEqual(item["estimated_ns"][row["repetition"] - 1], prediction["estimated_cpu_ns"])

    def test_spread_handles_zero_median_and_an_even_rounded_median(self):
        for values, expected in (([0, 0, 0], True), ([0, 0, 1], False),
                                 ([999, 999, 1000, 1000], True), ([999, 1000, 1001], False),
                                 ([10**15, 10**15, 10**15 + 10**12], True),
                                 ([10**15, 10**15, 10**15 + 10**12 + 1], False)):
            self.assertEqual(triplets.stable(values), expected)

    def test_error_uses_worst_repetition_and_deadline_gap_requires_all(self):
        samples = deepcopy(self.data["samples"][:3])
        for sample in samples:
            for phase in ("native_before", "native_after"):
                # The midpoint 20,999,999.5 rounds up to 21 ms.
                ns = 21_000_000 - int(phase == "native_before")
                account = dict(selected_source="process_clock", process_clock_peak_ns=ns, wait_target_ns=0,
                               wait_user_ns=21_000_000, wait_system_ns=0, rusage_baseline_ns=0)
                sample[phase].update(cpu_time_ns=ns, cpu_time_ms=21, cpu_accounting=account, process_cpu_time_ms=21)
        for guesses, ok, missed, early in (
            ([16_800_000, 16_800_000, 16_800_000], True, True, False),
            ([16_799_999, 21_000_000, 21_000_000], False, False, False),
            ([21_000_000, 25_200_000, 25_200_000], True, False, False),
            ([21_000_001, 25_200_000, 25_200_001], False, False, True),
        ):
            predictions = [dict(estimated_cpu_ns=ns) for ns in guesses]
            with self.subTest(guesses=guesses), patch.object(model, "predict", side_effect=predictions):
                result = triplets.evaluate(samples, self.data, self.frozen)
                self.assertEqual(result["native_median_ns"], 21_000_000)
                self.assertEqual(result["within_20pct"], ok)
                self.assertEqual((result["missed"], result["early"]), (missed, early))

    def test_reject_unregistered_or_incomplete_data(self):
        data = self.data
        first, *rest = data["samples"]
        for changes in (dict(smoke=True), dict(complete=False), dict(repetitions=True),
                        dict(failures=["incomplete"]), dict(cpuid_profile="x86-64-v2"),
                        dict(source_language="C17"), dict(dispatch_profile="deterministic"),
                        dict(metered_limits=dict(data["metered_limits"], cpu_time_ms=9999)),
                        dict(metered_limits=dict(data["metered_limits"], wall_time_ms=29_999)),
                        dict(samples=rest), dict(samples=[rest[0], *rest])):
            with self.subTest(fields=list(changes)), self.assertRaises(ValueError):
                triplets.score(dict(data, **changes))
        for key in (*triplets.IDENTITY, "binary_sha256", "repetition"):
            with self.subTest(field=key), self.assertRaises(ValueError):
                triplets.score(dict(data, samples=[dict(first, **{key: "0" * 64}), *rest]))
        # A consistent change across all repetitions must also fail.
        with self.assertRaises(ValueError):
            triplets.score(dict(data, samples=[dict(r, input_sha256="0" * 64) for r in data["samples"]]))

    def test_reject_ambiguous_or_unusable_phases(self):
        samples = self.data["samples"][:3]
        for phase in triplets.PHASES:
            for change in (dict(status="Wrong Answer"), dict(exit_code=1), dict(score=0),
                           dict(cpu_time_ms=1_000_000), dict(cpu_accounting=None), dict(time_ms=-1),
                           dict(memory_kb=-1), dict(process_cpu_time_ms=-1), dict(stderr_truncated=True),
                           dict(work_measurement_observation={}), dict(cpu_time_normalization={})):
                rows = deepcopy(samples)
                rows[-1][phase].update(change)
                with self.subTest(phase=phase, field=list(change)), self.assertRaises(ValueError):
                    triplets.evaluate(rows, self.data, self.frozen)
        for field, value in (("raw_limits", {}), ("output_matches", False), ("nominal_limits", {}),
                             ("time_estimate", {}), ("clock", {})):
            rows = deepcopy(samples)
            rows[0]["metered"]["work_measurement_execution"][field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                triplets.evaluate(rows, self.data, self.frozen)
