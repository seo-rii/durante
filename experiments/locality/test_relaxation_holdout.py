"""Replay the registered DAGs and their raw receipts without running solvers."""
from collections import Counter
from statistics import median
from unittest import TestCase, mock

from experiments.locality import relaxation_holdout as study, revision, transfer
from experiments.locality.archive_panel import digest


RESULTS = "8b4c1d26cfb6d9dd0f37d093490314073a24cf112b384a095c2907ac90f8bf21"


class Registration(TestCase):
    def test_frozen_measurements(self):
        self.assertEqual(study.model.fingerprint(revision.read(study.ARCHIVE)),
                         "aeb7b7c7c0322a7a4588981c3fed99d2167df097af70985d67b74ea6f42bf276")

    @classmethod
    def setUpClass(cls):
        cls.rows = study.references()

    def test_disjoint_binaries_and_inputs(self):
        transfer.check_reference(study, self.rows)
        prior = study.order_holdout.prior_pairs()
        self.assertEqual(len(prior), 3139)
        self.assertEqual([(r["pattern"], r["solver"]) for r in self.rows],
                         [(p, s) for p in ("once", "many") for s in ("ref", "heap", "set")])
        for i, key, counts in ((0, "binary_sha256", [2, 2, 2]), (1, "input_sha256", [3, 3])):
            ids = Counter(r[key] for r in self.rows)
            self.assertEqual(sorted(ids.values()), counts)
            self.assertTrue(set(ids).isdisjoint(pair[i] for pair in prior))

    def test_raw_native_medians_match_both_published_boots_and_pool(self):
        # Consult the historical report only as a cross-check, outside the importer.
        published = study.model.decode_report(study.registered(study.ROOT + "results.json", RESULTS))
        for row in self.rows:
            self.assertEqual(set(row), {"case", "panel", "problem", "language", "pattern", "solver", "source_sha256",
                                        "binary_sha256", "generator_sha256", "input_sha256", "expected_sha256",
                                        "gce_samples_ns", "peer_samples_ns"})
            name = row["pattern"] + "-" + row["solver"]
            first, second = row["gce_samples_ns"], row["peer_samples_ns"]
            self.assertEqual((len(first), len(second)), (7, 7))
            self.assertTrue(all(type(t) is int and t > 0 and t % 1000 == 0 for t in first + second))
            for phase, batch in (("primary", first), ("repeat", second), ("pooled", first + second)):
                native = published[phase]["telemetry"][name]["cpu_us_median"]["native"]
                self.assertEqual(median(batch), 1000 * native)

    def test_original_sources_inputs_and_closed_form_answer(self):
        def build(args, source, flags, key):
            row = next(r for r in self.rows if r["binary_sha256"] == key)
            self.assertEqual(digest(source.read_bytes()), row["source_sha256"])
            self.assertEqual(flags, ["-std=c++20", *study.milan()["flags"]])
            return key.encode()

        with mock.patch.object(study.order_holdout, "build", side_effect=build) as compiler:
            packets = list(study.inputs(self.rows, None, with_oracle=True))
            self.assertEqual(compiler.call_count, 3)
            self.assertEqual(list(study.inputs(self.rows, None)), [p[:3] for p in packets])
        self.assertEqual(len(packets), 6)
        for row, elf, data, answer in packets:
            self.assertEqual(elf, row["binary_sha256"].encode())
            self.assertEqual(digest(data), row["input_sha256"])
            self.assertTrue(data.startswith(b"6169 147480\n"))
            self.assertEqual(len(data), 1_990_276)
            self.assertEqual(answer, b"86143 6169 510391812\n")
            self.assertEqual(digest(answer), row["expected_sha256"])

    def test_reject_changed_identity_or_receipts_before_build(self):
        for key in ("binary_sha256", "source_sha256", "generator_sha256", "input_sha256",
                    "expected_sha256", "gce_samples_ns", "peer_samples_ns"):
            rows = [dict(self.rows[0], **{key: None}), *self.rows[1:]]
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, "different relaxation holdout"):
                next(study.inputs(rows, None))

    def test_solver_and_input_rankings(self):
        estimates = [median(r["gce_samples_ns"]) for r in self.rows]
        result = study.comparisons(self.rows, estimates)
        self.assertEqual(result["solvers"], dict(pairs=6, primary_correct=6, repeat_correct=6,
                                                 stable=4, stable_correct=4, predicted_ties=0))
        self.assertEqual(result["inputs"], dict(stable=3, stable_correct=3, repeated=6, both_within_30pct=6))
        tied = study.comparisons(self.rows, [estimates[0]] * 6)
        self.assertEqual(tied["solvers"]["predicted_ties"], 6)
        self.assertEqual(tied["solvers"]["stable_correct"], 0)
        self.assertEqual(tied["inputs"]["stable_correct"], 0)


class NativeExec(TestCase):
    def setUp(self):
        arms = ["native", "branch", "flat", "outer"] + ["native"] * 6
        self.plan = dict(cases={"x": {"expected_sha256": "answer"}}, protocol=dict(rounds=arms))
        self.trials = [dict(index=i, pid=100 + i, case="x", arm=arm, exit_code=0, stdout_sha256="answer",
                            user_us=i, system_us=1) for i, arm in enumerate(arms)]
        self.trace = "".join(f"[001] sched_process_exec: filename=/var/tmp/durante-pr/bin/x pid={pid} old_pid={pid}\n"
                             for pid in range(100, 110))

    def test_ignore_every_instrumented_arm(self):
        self.assertEqual(study.samples(self.plan, "primary", self.trials, self.trace)["x"],
                         [1000, 5000, 6000, 7000, 8000, 9000, 10000])
        with self.assertRaisesRegex(ValueError, "schedule"):
            study.samples(self.plan, "repeat", self.trials, self.trace)

    def test_require_one_matching_cpu1_exec_per_receipt(self):
        for old, new in (("[001]", "[002]"), ("bin/x", "bin/drrun"), ("old_pid=100", "old_pid=200")):
            with self.subTest(old=old), self.assertRaisesRegex(ValueError, "native exec"):
                study.samples(self.plan, "primary", self.trials, self.trace.replace(old, new, 1))
        for trace in ("", self.trace * 2):
            with self.assertRaisesRegex(ValueError, "native exec"):
                study.samples(self.plan, "primary", self.trials, trace)
        self.trials[-1]["pid"] = self.trials[0]["pid"]
        with self.assertRaisesRegex(ValueError, "native exec"):
            study.samples(self.plan, "primary", self.trials, self.trace)
