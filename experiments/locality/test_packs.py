"""Check the two knapsack orientations, sparse oracle and dense solvers."""
from collections import Counter
from itertools import combinations, pairwise, product
from pathlib import Path
from shutil import which
import subprocess
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless
from unittest.mock import patch

from . import packs as study
from collect import Invalid


# Capacity, answer, weight transitions, value transitions.
EXPECTED = {
    (16, "heavy"): (4257, 340, 59614, 3595),
    (16, "valuable"): (222, 6621, 3124, 75123),
    (64, "heavy"): (16610, 1594, 1029883, 59014),
    (64, "valuable"): (957, 27816, 59397, 1053400),
    (256, "heavy"): (64663, 6682, 16424658, 1030899),
    (256, "valuable"): (4055, 105602, 1030226, 16732058),
}


def brute(items, limit):
    return max(sum(v for _, v in group) for r in range(len(items) + 1)
               for group in combinations(items, r) if sum(w for w, _ in group) <= limit)


class Packs(TestCase):
    def test_small_subsets(self):
        for n in range(1, 5):
            for items in product(((1, 1), (1, 3), (2, 2), (3, 1)), repeat=n):
                for limit in range(3 * n + 1):
                    self.assertEqual(study.optimum(items, limit), brute(items, limit), (items, limit))

    def test_invalid_parameters(self):
        for items in ([], [(0, 1)], [(1, 0)], [(1025, 1)], [(1, 1025)], [(1, 1)] * 257,
                      [(1.0, 1)], [(1, True)]):
            with self.assertRaises(Invalid):
                study.optimum(items, 10)
        for limit in (-1, 262145, False, 1.0):
            with self.assertRaises(Invalid):
                study.optimum([(1, 1)], limit)
        for args in ((15, "heavy"), (16.0, "heavy"), (256, "light")):
            with self.assertRaises(Invalid):
                study.generate(*args)

    def test_same_pairs_with_weights_and_values_exchanged(self):
        self.assertEqual(study.SAMPLES, tuple(EXPECTED))
        inputs = {}
        for (n, order), (cap, best, by_weight, by_value) in EXPECTED.items():
            raw, answer = study.generate(n, order)
            header, *rows = raw.splitlines()
            self.assertEqual(header, f"{n} {cap}".encode())
            self.assertEqual(answer, f"{best}\n".encode())
            items = [tuple(map(int, row.split())) for row in rows]
            self.assertEqual(len(items), n)
            self.assertEqual(cap, sum(w for w, _ in items) // 2)
            self.assertEqual(sum(max(0, cap - w + 1) for w, _ in items), by_weight)
            self.assertEqual(n + sum((n - i - 1) * v for i, (_, v) in enumerate(items)), by_value)
            if n == 16:
                self.assertEqual(brute(items, cap), best)
            inputs[n, order] = items
        for n in study.SIZES:
            wide = inputs[n, "heavy"]
            self.assertEqual(wide, inputs[256, "heavy"][:n])
            self.assertEqual(inputs[n, "valuable"], [(v, w) for w, v in wide])

    def test_optimum_by_excluding_parcels(self):
        # Start with every parcel. In the swapped problem each unit of
        # value sacrificed buys a reduction in weight. The optimal loss
        # must clear the excess weight, and one unit less must fail.
        for n, order in study.SAMPLES:
            raw, answer = study.generate(n, order)
            header, *items = [tuple(map(int, row.split())) for row in raw.splitlines()]
            excess = sum(w for w, _ in items) - header[1]
            loss = sum(v for _, v in items) - int(answer)
            swapped = [(v, w) for w, v in items]
            self.assertLess(study.optimum(swapped, loss - 1), excess, (n, order))
            self.assertGreaterEqual(study.optimum(swapped, loss), excess, (n, order))

    def test_registered_inputs(self):
        plan = study.STUDY.plan()
        self.assertEqual(plan["seed"], 0x243f6a88)
        self.assertEqual(set(plan["samples"]), {f"{n}/{o}" for n, o in EXPECTED})
        for n, order in EXPECTED:
            text, answer = study.generate(n, order)
            self.assertEqual(plan["samples"][f"{n}/{order}"],
                             dict(stdin=study.trial.benchmark.sha(text), size=len(text),
                                  stdout=study.trial.benchmark.sha(answer)))

    def test_schedule_and_comparisons(self):
        labels = set(study.labels())
        self.assertEqual(len(labels), 24)
        self.assertTrue(study.STUDY.isolated_timer)
        expected = {(label, arm): k for label in labels for arm, k in (("native", 8), ("base", 2), ("plus", 2))}
        a, b = map(study.schedule, study.trial.CPUS)
        self.assertEqual(Counter(a), expected)
        self.assertEqual(b, a[:192][::-1] + a[192:240][::-1] + a[240:][::-1])

        def collect(_, pairs, *, choices=False):
            rows = list(pairs)
            self.assertEqual(len(rows), len(set(rows)))
            for left, right in rows:
                self.assertIn(left, labels)
                self.assertIn(right, labels)
                self.assertEqual(choices, left.split("/")[0] != right.split("/")[0])
            return set(rows)

        with patch.object(study.trial, "contrasts", collect):
            groups = study.comparisons(None)
        for c in ("gcc", "rust"):
            self.assertEqual(groups["by_compiler"][c],
                             {(f"{c}-weight/{n}/{o}", f"{c}-value/{n}/{o}") for n, o in EXPECTED})
        self.assertEqual(groups["methods"], set.union(*groups["by_compiler"].values()))
        self.assertEqual(groups["orders"], {(f"{b}/{n}/heavy", f"{b}/{n}/valuable")
                                            for b, n in product(study.BUILDS, study.SIZES)})
        self.assertEqual(groups["sizes"], {(f"{b}/{n}/{o}", f"{b}/{m}/{o}") for b, (n, m), o in
                                           product(study.BUILDS, pairwise(study.SIZES), study.ORDERS)})

    @skipUnless(which("g++") and which("rustc"), "requires GCC and Rust")
    def test_all_four_builds(self):
        cases = [study.generate(*sample) for sample in study.SAMPLES]
        for limit, items in (
                (0, [(1, 1)]), (4, [(2, 4)]), (10, [(101, 30), (2, 3)]),
                (5, [(3, 5), (2, 3), (2, 3), (1, 2)]), (8, [(4, 3), (4, 3), (5, 5)]),
                (10, [(6, 11), (5, 9), (5, 9)]), (3, [(2, 4), (3, 4)])):
            text = f"{len(items)} {limit}\n" + "".join(f"{w} {v}\n" for w, v in items)
            cases.append((text.encode(), f"{brute(items, limit)}\n".encode()))
        cases.append((b"256 262144\n" + 256 * b"1024 1024\n", b"262144\n"))
        bad = (b"", b"0 0", b"257 1", b"1 0 2", b"1 1 -1 1", b"1 1 1 +2", b"1 1 1 1 extra",
               b"1 262145 1 1", b"1 1 0 1", b"1 1 1 0", b"1 1 1025 1", b"1 1 1 1025", b"1 1 4294967297 1")
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            study.trial.prepare(root, ("packs.cpp", "packs.rs"), study.COMMANDS, ())
            for build in study.BUILDS:
                for raw, answer in cases:
                    result = subprocess.run([root / build], input=raw, capture_output=True, timeout=10)
                    self.assertEqual((result.returncode, result.stdout, result.stderr), (0, answer, b""), (build, raw))
                for raw in bad:
                    result = subprocess.run([root / build], input=raw, capture_output=True, timeout=10)
                    self.assertNotEqual(result.returncode, 0, (build, raw))
                    self.assertEqual(result.stdout, b"")
