"""Check the Milan capacity registration and its native-only replay."""
import subprocess
from collections import Counter
from statistics import median
from unittest import TestCase, mock

from experiments.locality import capacity_holdout as study, revision, transfer
from experiments.locality.archive_panel import digest


RESULTS = "7b9804fbdb3dfe74f96a568e45137406d3bcfc6f5cfdfc1d388ccdb231232917"


class Registration(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = study.references()

    def test_frozen_measurements(self):
        data = revision.read(study.ARCHIVE)
        self.assertEqual(study.model.fingerprint(data),
                         "c47fe6b4009d9c362437cdb2b763cd65069cca312c112d50388aa30d15cd93bc")
        self.assertEqual(data["reference"], self.rows)
        self.assertEqual(len(transfer.validated_rows(study, data)), len(self.rows))

    def test_new_inputs_and_six_new_solvers(self):
        transfer.check_reference(study, self.rows)
        previous = study.prior_pairs()
        inputs = {s for _, s in previous}
        binaries = {b for b, _ in previous}
        self.assertEqual(len(previous), 3156)
        self.assertEqual(Counter(r["problem"] for r in self.rows), dict(bfs_grid=3, dijkstra=3, fenwick=3))
        self.assertEqual(Counter(r["original_role"] for r in self.rows), dict(calibration=3, heldout=6))
        self.assertEqual(len({r["binary_sha256"] for r in self.rows}), 9)
        self.assertEqual(len({r["input_sha256"] for r in self.rows}), 3)
        for row in self.rows:
            self.assertEqual(row["language"], "CPP20")
            self.assertEqual(row["original_role"] == "calibration", row["solver"] == "intended")
            self.assertEqual(row["binary_sha256"] in binaries, row["problem"] == "dijkstra")
            self.assertNotIn(row["input_sha256"], inputs)

    def test_native_ranges_on_both_boots_match_the_published_results(self):
        results = study.model.decode_report(study.registered(study.ROOT + "results.json", RESULTS))
        for row in self.rows:
            name = row["case"].removeprefix("capacity_milan/")
            for phase, key in (("primary", "gce_samples_ns"), ("repeat", "peer_samples_ns")):
                times = row[key]
                self.assertEqual(len(times), 7)
                self.assertTrue(all(type(t) is int and t > 0 and t % 1000 == 0 for t in times))
                summary = results[phase]["cases"][name]
                self.assertEqual((min(times), median(times), max(times)),
                                 tuple(1000 * summary[k] for k in ("min_us", "median_us", "max_us")))

    def test_solver_comparisons_require_separation_on_both_boots(self):
        estimates = [median(r["gce_samples_ns"]) for r in self.rows]
        result = study.comparisons(self.rows, estimates)
        self.assertEqual(result["solvers"], dict(pairs=9, primary_correct=9, repeat_correct=9,
                                                 stable=8, stable_correct=8, predicted_ties=0))
        self.assertEqual(result["inputs"], dict(stable=0, stable_correct=0, repeated=9, both_within_30pct=9))
        tied = study.comparisons(self.rows, [estimates[0]] * 9)
        self.assertEqual((tied["solvers"]["predicted_ties"], tied["solvers"]["stable_correct"]), (9, 0))

    def test_registered_generator_is_in_branch_history(self):
        root = study.model.HERE.parents[1]
        subprocess.run(["git", "-C", root, "merge-base", "--is-ancestor", study.SOURCE_COMMIT, "HEAD"], check=True)
        generator = study.git(root, study.GENERATOR, study.SOURCE_COMMIT)
        self.assertEqual({r["generator_sha256"] for r in self.rows}, {digest(generator)})

    def test_packet_order_and_pinned_sources_with_small_inputs(self):
        # Keep the original C++ source checks, substituting a tiny generator
        # and compiler to avoid rebuilding nine static ELFs on every replay.
        fixture = (b"def generate(p, size):\n    assert size == 'full'\n    return p.encode()\n"
                   b"def reference(p, data):\n    return str(len(data))\n")
        rows = [dict(row, generator_sha256=digest(fixture), input_sha256=digest(row["problem"].encode()),
                     expected_sha256=digest(str(len(row["problem"])).encode())) for row in self.rows]
        original = study.git

        def lookup(root, path, commit):
            self.assertEqual(commit, study.SOURCE_COMMIT)
            return fixture if path == study.GENERATOR else original(root, path, commit)

        def build(args, source, flags, binary):
            row = next(r for r in rows if r["binary_sha256"] == binary)
            self.assertEqual(digest(source.read_bytes()), row["source_sha256"])
            self.assertEqual(flags, ["-std=c++20", *study.relaxation_holdout.milan()["flags"]])
            return binary.encode()

        self.enterContext(mock.patch.object(study, "REFERENCE", study.model.fingerprint(rows)))
        self.enterContext(mock.patch.object(study, "git", side_effect=lookup))
        self.enterContext(mock.patch.object(study.order_holdout, "build", side_effect=build))
        packets = list(study.inputs(rows, None, with_oracle=True))
        self.assertEqual(packets, [(r, r["binary_sha256"].encode(), r["problem"].encode(),
                                    str(len(r["problem"])).encode()) for r in rows])
        self.assertEqual(list(study.inputs(rows, None)), [packet[:3] for packet in packets])

    def test_reject_changed_receipts_or_generator_before_compiling(self):
        with mock.patch.object(study.order_holdout, "build") as build:
            for key in ("binary_sha256", "source_sha256", "input_sha256", "expected_sha256", "generator_sha256",
                        "gce_samples_ns", "peer_samples_ns", "original_role"):
                rows = [dict(self.rows[0], **{key: None}), *self.rows[1:]]
                with self.subTest(key=key), self.assertRaisesRegex(ValueError, "different capacity holdout"):
                    next(study.inputs(rows, None))
            with mock.patch.object(study, "git", return_value=b"unregistered"):
                with self.assertRaisesRegex(ValueError, "digest mismatch"):
                    next(study.inputs(self.rows, None))
            build.assert_not_called()


class Rotation(TestCase):
    def setUp(self):
        arms = ["native", "probe", "native", "native", "native", "probe", "native", "native", "native"]
        self.plan = dict(cases={c: dict(expected_sha256=c) for c in "abc"}, protocol=dict(rounds=arms))
        self.trials = []
        self.trace = ""
        for arm, order in zip(arms, ["cba", "bac", "acb"] * 3, strict=True):
            for name in order:
                index = len(self.trials)
                pid = index + 1
                self.trials.append(dict(arm=arm, case=name, index=index, pid=pid, exit_code=0, stdout_sha256=name,
                                        cpu_us=pid, user_us=index, system_us=1))
                self.trace += (f"[001] sched_process_exec: filename=/var/tmp/durante-pr/bin/{name} "
                               f"pid={pid} old_pid={pid}\n")

    def test_reverse_before_rotating_and_ignore_probe_cpu(self):
        self.trials[3]["cpu_us"] = 999999
        samples = study.samples(self.plan, "repeat", self.trials, self.trace)
        self.assertEqual(samples["c"], [1000 * t for t in (1, 8, 10, 15, 19, 24, 26)])
        with self.assertRaisesRegex(ValueError, "schedule"):
            study.samples(self.plan, "primary", self.trials, self.trace)

    def test_reject_damaged_native_completion_or_launch(self):
        for key, value in (("cpu_us", 2), ("exit_code", 1), ("stdout_sha256", "wrong"), ("index", 3)):
            trials = [dict(self.trials[0], **{key: value}), *self.trials[1:]]
            with self.subTest(key=key), self.assertRaises(ValueError):
                study.samples(self.plan, "repeat", trials, self.trace)
        with self.assertRaisesRegex(ValueError, "native exec"):
            study.samples(self.plan, "repeat", self.trials, self.trace.replace("bin/c", "bin/drrun", 1))
