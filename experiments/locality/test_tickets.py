"""Check bucket boundaries, query permutations and the four ticket solvers."""
from collections import Counter
from itertools import pairwise, product
from pathlib import Path
from shutil import which
import subprocess
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless
from unittest.mock import patch

from . import tickets as study
from collect import Invalid


ANSWERS = {
    (4096, "clustered"): b"537013974 93839501401739\n",
    (4096, "dispersed"): b"537013974 70387996418739\n",
    (131072, "clustered"): b"17180126730 3002257383992241\n",
    (131072, "dispersed"): b"17180126730 2251870476243049\n",
    (1048576, "clustered"): b"137437944874 24017488172025700\n",
    (1048576, "dispersed"): b"137437944874 18014339224540724\n",
}
SMALL = ((2, 64, 0), (2, 64, 9), (4, 128, 0), (16, 64, 1), (32, 512, 42), (256, 1024, 2**32 - 1))
INVALID = ((0, 64, 0, 1), (1, 64, 0, 1), (6, 64, 0, 1), (2**21, 64, 0, 1),
           (2, 0, 0, 1), (2, 32, 0, 1), (2, 96, 0, 1), (2, 2**19, 0, 1),
           (2, 64, 0, -1), (2, 64, 0, 2**32))


def allocations(n, seed):
    """Lay out tickets explicitly in lots of 8,192 for tiny examples."""
    lots = []
    for p in range(n // 2):
        a = study.mix(seed ^ (0x80000000 | p)) % 9
        lots.extend([2 * p + 1] * a + [2 * p + 2] * (8 - a))
    return lots


def requests(n, q, order, seed):
    step = (1, 0x9e3779b9)[order]
    for i in range(q):
        j = (i * step) & (q - 1)
        start = (j // (q // 64)) * (n << 9)
        yield start | (study.mix(seed ^ j) & ((n << 9) - 1))


def brute(n, q, order, seed):
    table = allocations(n, seed)
    owners = [table[t // 8192] for t in requests(n, q, order, seed)]
    return sum(owners), sum(i * value for i, value in enumerate(owners, 1))


class Tickets(TestCase):
    def test_constant_pair_oracle_and_empty_ranges(self):
        self.assertEqual(allocations(2, 0), [1] * 8)
        self.assertEqual(allocations(2, 9), [2] * 8)
        self.assertEqual(allocations(4, 0)[8:], [3] + [4] * 7)
        for n, q, seed in SMALL:
            for i, value in enumerate(allocations(n, seed)):
                for offset in (0, 8191):
                    self.assertEqual(study.owner(i * 8192 + offset, seed), value)
            total, weighted = study.totals(n, q, seed)
            for order in (0, 1):
                self.assertEqual(brute(n, q, order, seed), (total, weighted[order]))

    def test_permutation_changes_locality_only(self):
        n, q, seed = 32, 1024, 7
        grouped, spread = [list(requests(n, q, k, seed)) for k in (0, 1)]
        self.assertEqual(Counter(grouped), Counter(spread))
        segment = n * 512
        self.assertEqual([x // segment for x in grouped], [j // 16 for j in range(q)])
        self.assertTrue(all(x // segment != y // segment for x, y in pairwise(spread)))
        self.assertNotEqual(*study.totals(n, q, seed)[1])

    def test_invalid_parameters(self):
        for n, q, _, seed in INVALID:
            with self.assertRaises(Invalid):
                study.totals(n, q, seed)
        for args in ((2.0, 64, 0), (2, 64.0, 0), (2, 64, False)):
            with self.assertRaises(Invalid):
                study.totals(*args)
        for args in ((2, "clustered"), (4096.0, "clustered"), (4096, "random")):
            with self.assertRaises(Invalid):
                study.generate(*args)

    def test_registered_inputs(self):
        self.assertEqual(study.SAMPLES, tuple(ANSWERS))
        plan = study.STUDY.plan()
        self.assertEqual((plan["queries"], plan["seed"]), (262144, 1640531527))
        self.assertEqual(set(plan["samples"]), {f"{n}/{o}" for n, o in ANSWERS})
        for n, order in study.SAMPLES:
            text, answer = study.generate(n, order)
            self.assertEqual(text, f"{n} 262144 {int(order == 'dispersed')} 1640531527\n".encode())
            self.assertEqual(answer, ANSWERS[n, order])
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
                             {(f"{c}-search/{n}/{o}", f"{c}-sweep/{n}/{o}") for n, o in study.SAMPLES})
        self.assertEqual(groups["methods"], set.union(*groups["by_compiler"].values()))
        self.assertEqual(groups["orders"], {(f"{b}/{n}/clustered", f"{b}/{n}/dispersed")
                                            for b, n in product(study.BUILDS, study.SIZES)})
        self.assertEqual(groups["sizes"], {(f"{b}/{n}/{o}", f"{b}/{m}/{o}")
                                           for b, (n, m), o in product(study.BUILDS, pairwise(study.SIZES), study.ORDERS)})

    @skipUnless(which("g++") and which("rustc"), "requires GCC and Rust")
    def test_compiled_builds(self):
        cases = [study.generate(*args) for args in study.SAMPLES]
        for n, q, seed in SMALL:
            for order in (0, 1):
                total, weighted = brute(n, q, order, seed)
                cases.append((f"{n} {q} {order} {seed}\n".encode(), f"{total} {weighted}\n".encode()))
        bad = [" ".join(map(str, args)).encode() for args in (*INVALID, (2, 64, 2, 0))]
        bad.extend((b"", b"2 64 0", b"+2 64 0 0", b"2 64 0 0x10", b"2 64 0 0 extra"))
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            study.trial.prepare(root, ("tickets.cpp", "tickets.rs"), study.COMMANDS, ())
            for build in study.BUILDS:
                for raw, answer in cases:
                    result = subprocess.run([root / build], input=raw, capture_output=True, timeout=10)
                    self.assertEqual((result.returncode, result.stdout, result.stderr), (0, answer, b""), (build, raw))
                for raw in bad:
                    result = subprocess.run([root / build], input=raw, capture_output=True, timeout=10)
                    self.assertNotEqual(result.returncode, 0, (build, raw))
                    self.assertEqual(result.stdout, b"")
