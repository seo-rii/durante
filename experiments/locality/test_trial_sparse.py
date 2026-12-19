"""Check the held-out calibration, integer charges and decision accounting."""
from fractions import Fraction
from math import ceil
from unittest import TestCase

from . import trial_sparse as study, trial_v15r1, worker_clock
from .test_trial_projection import example
from collect import Invalid


def group(name):
    g = example(name)
    for spec in g["specs"]:
        spec["binary_sha256"] = name + spec["binary_sha256"]
    for pair in g["observed"].values():
        for row in pair:
            row["installed"] = row["plus"]
    for key, pair in g["samples"].items():
        g["samples"][key] = [(ns, 100, 1, 2, 3, 4) for ns, *_ in pair]
    return g


class SparseTime(TestCase):
    def test_missing_samples_are_bounded_and_discounted_once(self):
        ticks = (1 << 64) * 10**9
        work = dict(regions=32, addresses=64, blocks=8192, pressure_x128=8192 * 64, load_delay_x4=8192 * 2)
        expected = ticks * Fraction(32, 64) * Fraction(32, 96) * 63 / 2
        self.assertEqual(study.sparse_ticks(work, ticks), int(expected))
        for b, a, r in ((0, 0, 0), (100, 0, 0), (100, 100, 20), (100, 4, 0)):
            self.assertEqual(study.sparse_ticks(dict(blocks=b, addresses=a, regions=r), ticks), 0)
        for updates in (dict(regions=65), dict(addresses=9000), dict(blocks=-1)):
            with self.assertRaises(Invalid):
                study.sparse_ticks(work | updates, ticks)

    def test_clock_splits_only_original_pressure_and_rounds_once(self):
        work = dict(instructions=1000, blocks=17, branch_pairs=5, regions=2, addresses=4,
                    pressure_x128=70, load_delay_x4=1, excess_x4=9)
        prices = dict(launch=2500, instructions=3, pressure_x128=7, excess_x4=8)
        frozen = dict(prices=prices, ticks_per_ns=10)
        branch = 70 * 7 * 5 // 17
        sparse = int(3000 * Fraction(2, 4) * Fraction(2, 66) * Fraction(13, 4)
                     * Fraction(17 * 128, 17 * 128 + 70 + 32))
        raw = ceil((2500 + 3000 + 102 * 7 + 9 * 8) / 10)
        terms = 2500, 3000, branch, 490 - branch, raw * 10 - 5990, sparse
        self.assertEqual(study.terms(raw, *study.contributions(work, prices), ticks=10), terms)
        expected = sum(amount * price for amount, price in zip(terms, study.SPARSE, strict=True))
        self.assertEqual(study.SPARSE(raw, work, frozen), ceil(Fraction(expected, 10_000_000)))
        with self.assertRaises(Invalid):
            study.SPARSE(1, work, frozen)
        with self.assertRaises(Invalid):
            study.SPARSE(raw, dict(work, branch_pairs=18), frozen)

    def test_whole_batch_is_omitted_and_no_repeats_or_verdicts_enter_fit(self):
        groups = {name: group(name) for name in ("a", "b", "c")}
        full, omitted = study.calibrate(groups)
        for g in groups.values():
            g["cells"].clear()
            for rows in g["observed"].values():
                for row in rows:
                    row["worker"] *= 500
            for reports in g["samples"].values():
                reports[1] = (10**12, 1, 1, 1, 1, 1)
        self.assertEqual(study.calibrate(groups), (full, omitted))
        for pair in groups["a"]["observed"].values():
            for row in pair:
                row["target_x2"] *= 2
        revised, folds = study.calibrate(groups)
        self.assertNotEqual(full, revised)
        self.assertEqual(folds["a"], omitted["a"])
        self.assertNotEqual(folds["b"], omitted["b"])
        with self.assertRaisesRegex(Invalid, "repeated"):
            study.calibrate(dict(groups, repeated=groups["a"]))

    def test_incomplete_pairs_and_misaligned_samples(self):
        g = group("a")
        del g["observed"]["a", "gcc-a/1"]
        self.assertEqual(len(study.cases(g)), 2)
        g["samples"]["a", "rust-a/1", 2].reverse()
        with self.assertRaisesRegex(Invalid, "first"):
            study.cases(g)
        del g["observed"]["a", "rust-b/1"]
        with self.assertRaisesRegex(Invalid, "no completed"):
            study.cases(g)

    def test_previous_clock_uses_its_own_fold_and_samples(self):
        old = {"batch": example()}
        new = {"batch": group("p")}
        new["batch"]["specs"] = example()["specs"]
        first = {"batch": (None, worker_clock.Clock(1_000_000, 1, 0, 0, 0))}
        second = {"batch": (None, study.Clock(1_000_000, 1_000_000, 1_000_000, 1_000_000, 1_000_000, 0))}
        result = trial_v15r1.changes(old, new, second, previous_clocks=first)
        for cpu in (0, 2):
            self.assertEqual(result["by_cpu"][cpu], dict(corrected=2, regressed=0, still_correct=2, still_wrong=0))
        with self.assertRaisesRegex(Invalid, "folds"):
            trial_v15r1.changes(old, new, second, previous_clocks={})
        self.assertEqual(old, {"batch": example()})
