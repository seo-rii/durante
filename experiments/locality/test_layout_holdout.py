"""Check the two original LCS shapes and their native labels without executing any ELF."""
from collections import Counter
from statistics import median
from unittest import TestCase, mock

from experiments.locality import layout_holdout as study, revision, transfer
from experiments.locality.archive_panel import digest


RESULTS = "3534245a451a478452bbbf4a3ac8b0dbfe76c35b90d1092bcb7f4e757c9357ef"


class LayoutHoldout(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = study.references()

    def test_frozen_measurements(self):
        data = revision.read(study.ARCHIVE)
        self.assertEqual(study.model.fingerprint(data),
                         "b3017eeff638c99c55b5337f4e4ff1f4cc16182d58a4a25d201a90815db2e23a")
        self.assertEqual(data["reference"], self.rows)
        self.assertEqual(len(transfer.validated_rows(study, data)), len(self.rows))

    def test_three_new_binaries_on_two_new_inputs(self):
        transfer.check_reference(study, self.rows)
        self.assertEqual([(r["pattern"], r["solver"]) for r in self.rows],
                         [(p, s) for p in ("wide", "tall") for s in ("roll", "row", "column")])
        prior = study.capacity_holdout.prior_pairs()
        self.assertEqual(len(prior), 3156)
        milan = study.relaxation_holdout.milan()["cases"].values()
        for i, key, original, counts in ((0, "binary_sha256", "elf_sha256", [2, 2, 2]),
                                         (1, "input_sha256", "stdin_sha256", [3, 3])):
            ids = Counter(r[key] for r in self.rows)
            self.assertEqual(sorted(ids.values()), counts)
            self.assertTrue(set(ids).isdisjoint(pair[i] for pair in prior))
            self.assertTrue(set(ids).isdisjoint(case[original] for case in milan))

    def test_native_receipts_match_each_published_boot(self):
        # Keep the historical score, counters and instrumented timings out of the importer.
        report = study.model.decode_report(study.registered(study.ROOT + "results.json", RESULTS))
        for row in self.rows:
            self.assertEqual(set(row), {"case", "panel", "language", "problem", "pattern", "solver", "source_sha256",
                                        "generator_sha256", "binary_sha256", "input_sha256", "expected_sha256",
                                        "gce_samples_ns", "peer_samples_ns"})
            name = row["pattern"] + "-" + row["solver"]
            for phase, key in (("primary", "gce_samples_ns"), ("repeat", "peer_samples_ns")):
                samples = row[key]
                self.assertEqual(len(samples), 7)
                self.assertTrue(all(type(t) is int and t > 0 and t % 1000 == 0 for t in samples))
                native = report["telemetry"][phase][name]["cpu_us"]["native"]
                self.assertEqual(median(samples), native * 1000)

    def test_source_flags_transposition_and_independent_lcs_length(self):
        def build(args, source, flags, key):
            row = next(r for r in self.rows if r["binary_sha256"] == key)
            self.assertEqual(digest(source.read_bytes()), row["source_sha256"])
            self.assertEqual(flags, [*study.orders.FLAGS, "-DSOLVER_" + row["solver"].upper()])
            return key.encode()

        with mock.patch.object(study.order_holdout, "build", side_effect=build) as compiler:
            packets = list(study.inputs(self.rows, None, with_oracle=True))
            self.assertEqual(compiler.call_count, 3)
            self.assertEqual(list(study.inputs(self.rows, None)), [p[:3] for p in packets])
        self.assertEqual(len(packets), 6)
        a, b = packets[0][2].splitlines()
        self.assertEqual((len(a), len(b)), (1152, 2304))
        # Cross-check the bit-parallel generator with the textbook prefix recurrence.
        lengths = [0] * (len(b) + 1)
        for x in a:
            diagonal = 0
            for j, y in enumerate(b, 1):
                old = lengths[j]
                lengths[j] = diagonal + 1 if x == y else max(old, lengths[j - 1])
                diagonal = old
        self.assertEqual(lengths[-1], 805)
        for row, elf, data, answer in packets:
            self.assertEqual(elf, row["binary_sha256"].encode())
            self.assertEqual(data.splitlines(), [a, b] if row["pattern"] == "wide" else [b, a])
            self.assertEqual(digest(data), row["input_sha256"])
            self.assertEqual(answer, b"805\n")
            self.assertEqual(digest(answer), row["expected_sha256"])

    def test_short_native_times_and_stable_orders(self):
        estimates = [median(r["gce_samples_ns"]) for r in self.rows]
        report = study.comparisons(self.rows, estimates)
        self.assertEqual(report["native_median_range_ns"], [4_121_000, 8_410_000])
        self.assertIn("startup", report["limitation"])
        self.assertEqual(report["solvers"], dict(pairs=6, primary_correct=6, repeat_correct=6,
                                                 stable=6, stable_correct=6, predicted_ties=0))
        self.assertEqual(report["inputs"], dict(stable=1, stable_correct=1, repeated=6, both_within_30pct=6))
        ties = study.comparisons(self.rows, [5_000_000] * 6)
        self.assertEqual(ties["solvers"]["predicted_ties"], 6)
        self.assertEqual(ties["solvers"]["stable_correct"], 0)
        self.assertEqual(ties["inputs"]["stable_correct"], 0)

    def test_reject_mismatched_boot_and_registration(self):
        reg = study.model.decode_report(study.registered(study.ROOT + "registration.json", study.REGISTRATION))
        cloud = study.model.decode_report(study.registered(study.ROOT + "evidence/cloud.json", study.CLOUD))
        plan = study.model.decode_report(study.registered(study.ROOT + "frozen.json", reg["payload"]["plan.json"]))
        for key in ("registration_commit", "boot_sha256", "raw_sha256"):
            with self.subTest(key=key), self.assertRaises(ValueError):
                study.journal("primary", dict(cloud["primary"], **{key: ""}), reg, plan)

    def test_reject_changed_shape_solver_or_measurements_before_build(self):
        for key in ("pattern", "solver", "source_sha256", "generator_sha256", "binary_sha256", "input_sha256",
                    "expected_sha256", "gce_samples_ns", "peer_samples_ns"):
            rows = [dict(self.rows[0], **{key: None}), *self.rows[1:]]
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, "different layout holdout"):
                next(study.inputs(rows, None))
