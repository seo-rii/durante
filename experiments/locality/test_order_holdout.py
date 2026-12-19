"""Check standalone inversion inputs and wait4 receipts without running solvers."""
from collections import Counter
from unittest import TestCase

from experiments.locality import order_holdout as study, revision, transfer


class Registration(TestCase):
    def test_frozen_measurements(self):
        self.assertEqual(study.model.fingerprint(revision.read(study.ARCHIVE)),
                         "c3d6c696548caa7680f243c8c96e50c794eb20c76c1425358edaf2fc68f63190")

    def test_two_new_inputs_and_three_new_implementations(self):
        rows = revision.read(study.ARCHIVE)["reference"]
        transfer.check_reference(study, rows)
        prior = study.prior_pairs()
        self.assertEqual(len(prior), 3139)
        self.assertEqual([(r["pattern"], r["solver"]) for r in rows],
                         [(p, s) for p in ("shuffled", "runs") for s in ("merge", "fenwick", "segtree")])
        for index, key, n, times in ((0, "binary_sha256", 3, 2), (1, "input_sha256", 2, 3)):
            ids = Counter(r[key] for r in rows)
            self.assertEqual(sorted(ids.values()), [times] * n)
            self.assertTrue(set(ids).isdisjoint(p[index] for p in prior))
        for pattern in ("shuffled", "runs"):
            group = [r for r in rows if r["pattern"] == pattern]
            self.assertEqual(len({(r["input_sha256"], r["expected_sha256"]) for r in group}), 1)
        for row in rows:
            for boot in ("gce_samples_ns", "peer_samples_ns"):
                self.assertEqual(len(row[boot]), 7)
                self.assertTrue(all(type(t) is int and t > 0 and t % 1000 == 0 for t in row[boot]))
        for key in ("binary_sha256", "source_sha256", "generator_sha256", "input_sha256",
                    "expected_sha256", "peer_samples_ns"):
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, "different order statistics holdout"):
                next(study.inputs([dict(rows[0], **{key: None}), *rows[1:]], None))


class Comparisons(TestCase):
    def test_repeat_accuracy_and_two_different_pairings(self):
        ms = 1_000_000
        # On the second boot, every solver pair reverses on the shuffled
        # input. Only Fenwick and the segment tree swap on the runs input.
        rows, estimates = [], []
        for pattern, primary, repeat in (("shuffled", (10, 30, 90), (90, 30, 10)),
                                         ("runs", (20, 60, 180), (20, 180, 60))):
            for solver, first, second in zip(("merge", "fenwick", "segtree"), primary, repeat, strict=True):
                rows.append(dict(problem="inversions", panel=study.PANEL, input_sha256=pattern,
                                 binary_sha256=solver, gce_samples_ns=[first * ms] * 7,
                                 peer_samples_ns=[second * ms] * 7))
                estimates.append(first * ms)
        # The outlier removes one stable solver pair without moving the median.
        rows[3]["peer_samples_ns"][-1] = 65 * ms
        result = study.comparisons(rows, estimates)
        self.assertEqual(result["solvers"], dict(pairs=6, primary_correct=6, repeat_correct=2,
                                                 stable=1, stable_correct=1, predicted_ties=0))
        # Input ordering compares the two inputs per binary on the first boot.
        self.assertEqual(result["inputs"], dict(stable=3, stable_correct=3, repeated=6, both_within_30pct=2))
        self.assertEqual((result["repeat"]["n"], result["repeat"]["within_30pct"]), (6, 2))
        self.assertEqual(result["repeat"]["at_least_100ms"], dict(n=1, within_30pct=0))


class NativeRounds(TestCase):
    def setUp(self):
        self.plan = dict(cases={"x": {"expected_sha256": "answer"}},
                         protocol=dict(rounds=["native", "branch"] + ["native"] * 6))
        self.trials = [
            dict(index=i, pid=900 + i, case="x", arm=arm, exit_code=0,
                 stdout_sha256="answer", user_us=100 + i, system_us=1)
            for i, arm in enumerate(self.plan["protocol"]["rounds"])]

    def test_exclude_instrumented_round_even_when_its_cpu_is_plausible(self):
        first = study.samples(self.plan, "primary", self.trials)["x"]
        self.assertEqual(first, [101000, 103000, 104000, 105000, 106000, 107000, 108000])
        second = [dict(t, index=i) for i, t in enumerate(reversed(self.trials))]
        self.assertEqual(study.samples(self.plan, "repeat", second)["x"], first[::-1])
        with self.assertRaisesRegex(ValueError, "schedule"):
            study.samples(self.plan, "repeat", self.trials)

    def test_reject_missing_duplicated_or_invalid_receipts(self):
        for key, value in dict(index=False, arm="outer", case="other", pid=0, exit_code=1,
                               user_us=-1, system_us=True, stdout_sha256="wrong").items():
            changed = [dict(self.trials[0], **{key: value}), *self.trials[1:]]
            with self.subTest(key=key), self.assertRaises(ValueError):
                study.samples(self.plan, "primary", changed)
        for trials in (self.trials[:-1], self.trials + self.trials[:1]):
            with self.assertRaises(ValueError):
                study.samples(self.plan, "primary", trials)


class MilanHost(TestCase):
    def test_detect_changed_boot_machine_plan_and_steal_ticks(self):
        platform = dict(cpu_platform="AMD Milan", machine_type="n2d-standard-4", threads_per_core=1)
        host = dict(archive_sha256="archive", platform=platform, exit=0, boot_sha256="one")
        registration = dict(archive_sha256="archive", payload={"plan.json": "plan"}, expected_rows={".": 8})
        stats = "cpu1 1 2 3 4 5 6 7 8"
        place = dict(phase="primary", boot_sha256="one", plan_sha256="plan", before=stats, after=stats)
        study.verify_host("primary", host, registration, place, 8)
        for machine, guest, n in (({}, dict(boot_sha256="two"), 8), ({}, dict(after=stats + "1"), 8),
                                  ({}, dict(plan_sha256="old"), 8), ({}, {}, 7),
                                  (dict(cpu_platform="AMD Rome"), {}, 8), (dict(threads_per_core=2), {}, 8)):
            with self.subTest(machine=machine, guest=guest, n=n), self.assertRaisesRegex(ValueError, "Milan"):
                study.verify_host("primary", dict(host, platform={**platform, **machine}),
                                  registration, {**place, **guest}, n)
