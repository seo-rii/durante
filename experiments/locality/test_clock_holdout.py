"""Check the frozen Milan receipts and input identities without running any ELF."""
from collections import Counter
from copy import deepcopy
from io import BytesIO
from statistics import median
import tarfile
from types import SimpleNamespace
from unittest import TestCase, mock

from experiments.locality import clock_holdout as study, revision, transfer
from experiments.locality.archive_panel import digest


RESULTS = "b2d619695d7570e4f31a144aedbaccecc27bc591c1a76dd81ea51de30f6e8911"


def read(name, sha):
    return study.model.decode_report(study.registered(study.ROOT + name, sha))


class NativeClock(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = study.references()
        cls.reg = read("registration.json", study.REGISTRATION)
        cls.host = read("evidence/primary/cloud.json", study.CLOUD["primary"])
        data = study.registered(study.ROOT + "evidence/primary/guest.tar.gz", cls.host["raw"]["local_sha256"])
        with tarfile.open(fileobj=BytesIO(data), mode="r:gz") as archive:
            cls.trials = list(map(study.model.decode_report, archive.extractfile("output/trials.jsonl")))

    def test_frozen_measurements(self):
        data = revision.read(study.ARCHIVE)
        self.assertEqual(study.model.fingerprint(data),
                         "d98671f4dcb684b6294084d431e9f591d2e77d85a63e88809150140e8ac7d8de")
        self.assertEqual(data["reference"], self.rows)
        self.assertEqual(len(transfer.validated_rows(study, data)), len(self.rows))

    def test_new_inputs_for_known_executables(self):
        transfer.check_reference(study, self.rows)
        prior = study.capacity_holdout.prior_pairs()
        self.assertEqual(len(prior), 3156)
        bins = Counter(r["binary_sha256"] for r in self.rows)
        inputs = Counter(r["input_sha256"] for r in self.rows)
        self.assertEqual(sorted(bins.values()), [2] * 4 + [4] * 3)
        self.assertEqual(sorted(inputs.values()), [2] * 4 + [3] * 4)
        self.assertTrue(bins.keys() <= {b for b, _ in prior})
        self.assertTrue(inputs.keys().isdisjoint(s for _, s in prior))
        self.assertTrue(all(r["binary_sha256"] == c["executable_sha256"] and r["expected_sha256"] == c["stdout_sha256"]
                            for r, c in zip(self.rows, self.reg["cases"], strict=True)))

    def test_both_raw_medians_match_the_original_report(self):
        # Read the historical report only here, never to supply the labels.
        report = read("results.json", RESULTS)["boots"]["repeat"]
        cells = {(c["case"], c["solver"]): c for c in report["cells"]}
        self.assertEqual(len(cells), 20)
        for row in self.rows:
            a, b = row["gce_samples_ns"], row["peer_samples_ns"]
            self.assertEqual((len(a), len(b)), (7, 7))
            self.assertTrue(all(type(x) is int and x > 0 and x % 1000 == 0 for x in a + b))
            c = cells[row["pattern"], row["solver"]]
            self.assertEqual(median(a), c["reference_ns"])
            self.assertEqual(median(b), c["methods"]["native"]["median_ns"])

    def test_only_solution_wait4_cpu_counts(self):
        def adjusted(r):
            if r["arm"] == "solution":
                return r
            return dict(r, user_us=1, system_us=0, cpu_ns=1000)

        self.assertEqual(Counter(r["arm"] for r in self.trials), dict(anchor=9, before=140, after=140, solution=140))
        restored = study.samples(self.reg, "primary", map(adjusted, self.trials))
        for r in self.rows:
            self.assertEqual(restored[r["pattern"], r["solver"]], r["gce_samples_ns"])
        with self.assertRaises(ValueError):
            study.samples(self.reg, "repeat", self.trials)
        with self.assertRaises(ValueError):
            study.samples(self.reg, "primary", self.trials[:-1])

    def test_reject_different_schedule_receipts_and_clock(self):
        trial = self.trials[10]
        for field, value in (("mode", "latency"), ("rep", True), ("arm", "anchor"), ("features", {}),
                             ("graph", "reference"), ("solver", "frontier"), ("pid", self.trials[9]["pid"]),
                             ("start_ns", self.trials[9]["end_ns"] - 1), ("stdout_sha256", "other"),
                             ("cpu_ns", trial["end_ns"] - trial["start_ns"]), ("user_us", trial["user_us"] + 1),
                             ("system_us", False)):
            changed = self.trials.copy()
            changed[10] = dict(trial, **{field: value})
            with self.subTest(field=field), self.assertRaises(ValueError):
                study.samples(self.reg, "primary", changed)
        reg = deepcopy(self.reg)
        reg["orders"]["primary"][10][1] = "frontier"
        with self.assertRaisesRegex(ValueError, "schedule"):
            study.samples(reg, "primary", self.trials)

    def test_reject_other_machine_or_boot(self):
        for key, field, value in (("platform", "cpu_platform", "Intel Cascade Lake"),
                                  ("platform", "threads_per_core", 2), ("guest_exit", "returncode", 1),
                                  ("registration", "payload_sha256", "other"), ("raw", "boot_sha256", "other")):
            host = deepcopy(self.host)
            host[key][field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                study.journal(self.reg, "primary", host)

    def test_inputs_answers_and_build_variants(self):
        def build(args, source, flags, key):
            expected = ["-std=c++20", "-O2", "-static", "-s"]
            row = next(r for r in self.rows if r["binary_sha256"] == key)
            variant = row["variant"]
            if variant:
                expected.append("-march=x86-64-v2")
            expected.append("-Wl,--build-id=none")
            if variant:
                expected.append(f"-DSOLUTION={variant}")
            self.assertEqual(flags, expected)
            self.assertEqual(source.read_bytes(), row["source_sha256"].encode())
            return key.encode()

        # External C++ sources and compilers are only needed for recapture.
        fixtures = list(study.workloads(None))
        args = SimpleNamespace(sources="pinned")
        with mock.patch.object(study, "workloads", return_value=fixtures), \
                mock.patch.object(study, "source", side_effect=lambda repo, name, sha: sha.encode()), \
                mock.patch.object(study.order_holdout, "build", side_effect=build) as compiler:
            packets = list(study.inputs(self.rows, args, with_oracle=True))
            self.assertEqual(compiler.call_count, 7)
            self.assertEqual(list(study.inputs(self.rows, args)), [p[:3] for p in packets])
        self.assertEqual(len(packets), 20)
        for r, elf, data, answer in packets:
            self.assertEqual(elf, r["binary_sha256"].encode())
            self.assertEqual(digest(data), r["input_sha256"])
            self.assertEqual(digest(answer), r["expected_sha256"])
        for key in ("binary_sha256", "input_sha256", "expected_sha256", "source_sha256",
                    "variant", "gce_samples_ns", "peer_samples_ns"):
            rows = [dict(self.rows[0], **{key: None}), *self.rows[1:]]
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, "different native clock holdout"):
                next(study.inputs(rows, args))

    def test_solver_and_input_rankings(self):
        primary = [median(r["gce_samples_ns"]) for r in self.rows]
        result = study.comparisons(self.rows, primary)
        self.assertEqual(result["solvers"], dict(pairs=16, primary_correct=16, repeat_correct=16,
                                                 stable=16, stable_correct=16, predicted_ties=0))
        self.assertEqual(result["inputs"], dict(stable=21, stable_correct=21, repeated=20, both_within_30pct=20))
        tied = study.comparisons(self.rows, [1] * len(self.rows))
        self.assertEqual(tied["solvers"]["predicted_ties"], 16)
        self.assertEqual(tied["solvers"]["stable_correct"], 0)
        self.assertEqual(tied["inputs"]["stable_correct"], 0)
