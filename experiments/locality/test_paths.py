"""Check path counts, the two traversal orders and paired comparisons."""
from collections import Counter
from itertools import pairwise, product
from pathlib import Path
from shutil import which
import subprocess
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless
from unittest.mock import patch

from . import paths
from collect import Invalid


class Paths(TestCase):
    def test_formula_and_boundaries(self):
        self.assertEqual([paths.count(n) for n in range(6)], [1, 2, 6, 20, 70, 252])
        # The first central binomial coefficient greater than the modulus.
        self.assertEqual(paths.count(16), 601_080_390)
        self.assertEqual(paths.count(17), 2_333_606_220 - 2 * 1_000_000_007)
        for n in (-1, 6145, 0.5, True):
            with self.assertRaises(Invalid):
                paths.count(n)
        for n in (0, 1, 6145):
            with self.assertRaises(Invalid):
                paths.generate(n)

    def test_samples(self):
        self.assertEqual(paths.SAMPLES, ((2048,), (4096,), (6144,)))
        for n, answer in ((2048, 7_047_899), (4096, 581_365_164), (6144, 875_839_796)):
            self.assertEqual(paths.generate(n), (f"{n}\n".encode(), f"{answer}\n".encode()))

    def test_contrasts_and_schedule(self):
        labels = set(paths.labels())
        self.assertEqual(len(labels), 12)
        expected = {(label, arm): n for label in labels
                    for arm, n in (("native", 8), ("base", 2), ("plus", 2))}
        a, b = map(paths.schedule, paths.trial.CPUS)
        self.assertEqual(Counter(a), expected)
        self.assertEqual(b, a[:96][::-1] + a[96:120][::-1] + a[120:][::-1])

        def collect(_, pairs, *, choices=False):
            rows = list(pairs)
            self.assertEqual(len(rows), len(set(rows)))
            for left, right in rows:
                self.assertIn(left, labels)
                self.assertIn(right, labels)
                self.assertEqual(choices, left.split("/")[0] != right.split("/")[0])
            return set(rows)

        with patch.object(paths.trial, "contrasts", collect):
            groups = paths.comparisons(None)
        for compiler in ("gcc", "clang"):
            self.assertEqual(groups["by_compiler"][compiler],
                             {(f"{compiler}-row/{n}", f"{compiler}-diagonal/{n}") for n in paths.SIZES})
        self.assertEqual(set.union(*groups["by_compiler"].values()), groups["methods"])
        self.assertEqual(groups["sizes"], {(f"{b}/{x}", f"{b}/{y}")
                                           for b, (x, y) in product(paths.BUILDS, pairwise(paths.SIZES))})

    @skipUnless(which("g++") and which("clang++"), "requires both C++ compilers")
    def test_all_builds(self):
        # Exercise both sides of each diagonal length change and modular reduction.
        examples = (0, 1, 2, 3, 4, 7, 8, 15, 16, 17, 31, 32, 33, 127, 1025, *paths.SIZES)
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            plan, cases = paths.prepare(root)
            self.assertEqual(set(paths.labels()), cases.keys())
            self.assertEqual(plan["modulus"], 1_000_000_007)
            for build in paths.BUILDS:
                for n in examples:
                    p = subprocess.run([root / build], input=f"{n}\n".encode(), capture_output=True, timeout=10)
                    self.assertEqual((p.returncode, p.stdout, p.stderr),
                                     (0, f"{paths.count(n)}\n".encode(), b""), (build, n))
                for data in (b"", b"-1", b"6145", b"4294967296", b"1.5", b"1 2", b"abc"):
                    p = subprocess.run([root / build], input=data, capture_output=True, timeout=10)
                    self.assertNotEqual(p.returncode, 0, (build, data))
                    self.assertEqual(p.stdout, b"")
