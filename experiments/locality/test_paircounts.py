"""Verify the generated keys, exact pair counts and registered comparisons."""
from collections import Counter
from itertools import combinations, pairwise, product
from pathlib import Path
from shutil import which
import subprocess
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless
from unittest.mock import patch

from . import paircounts as study
from collect import Invalid


INVALID = ((0, 1, 0), (524289, 1, 0), (1, 0, 0), (1, 16777217, 0), (1, 1, -1), (1, 1, 2**32))
SAMPLES = {
    (65536, 16): 134225460,
    (65536, 524288): 4131,
    (65536, 16777216): 128,
    (524288, 16): 8589943363,
    (524288, 524288): 261992,
    (524288, 16777216): 8149,
}


def brute(n, k, seed):
    """Compare every unordered pair on tiny inputs."""
    values = []
    for _ in range(n):
        seed = (1664525 * seed + 1013904223) & 0xFFFFFFFF
        values.append((seed * k) >> 32)
    return sum(x == y for x, y in combinations(values, 2))


class PairCounts(TestCase):
    def test_bounds_and_multiplicities(self):
        self.assertEqual(list(study.keys(7, 4, 0)), [0, 1, 3, 2, 1, 2, 1])
        self.assertEqual(study.pairs(7, 4, 0), 4)
        for args in product((1, 2, 13, 127), (1, 3, 17, 16777216), (0, study.SEED, 2**32 - 1)):
            self.assertEqual(study.pairs(*args), brute(*args), args)
        self.assertEqual(study.pairs(524288, 1, 0), 137438691328)
        for args in INVALID:
            with self.assertRaises(Invalid):
                study.pairs(*args)

    def test_registered_inputs(self):
        self.assertEqual(study.SAMPLES, tuple(SAMPLES))
        plan = study.STUDY.plan()
        self.assertEqual(set(plan["samples"]), {f"{n}/{k}" for n, k in SAMPLES})
        for (n, k), count in SAMPLES.items():
            text, answer = study.generate(n, k)
            self.assertEqual(text, f"{n} {k} 1317884183\n".encode())
            self.assertEqual(answer, f"{count}\n".encode())
            self.assertEqual(plan["samples"][f"{n}/{k}"],
                             dict(stdin=study.trial.benchmark.sha(text), size=len(text),
                                  stdout=study.trial.benchmark.sha(answer)))
        with self.assertRaises(Invalid):
            study.generate(65536, 17)

    def test_schedule_and_pairings(self):
        labels = set(study.labels())
        self.assertEqual(len(labels), 24)
        expected = {(label, arm): n for label in labels for arm, n in (("native", 8), ("base", 2), ("plus", 2))}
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
                             {(f"{c}-table/{n}/{k}", f"{c}-sorted/{n}/{k}") for n, k in SAMPLES})
        self.assertEqual(groups["methods"], set.union(*groups["by_compiler"].values()))
        self.assertEqual(groups["ranges"], {(f"{b}/{n}/{k}", f"{b}/{n}/{r}") for b, n, (k, r) in
                                            product(study.BUILDS, study.SIZES, pairwise(study.RANGES))})
        self.assertEqual(groups["sizes"], {(f"{b}/65536/{k}", f"{b}/524288/{k}") for b, k in
                                           product(study.BUILDS, study.RANGES)})

    @skipUnless(which("g++") and which("rustc"), "requires GCC and Rust")
    def test_compiled_builds(self):
        inputs = ((1, 1, 0), (7, 4, 0), (113, 31, 2**32 - 1), (75, 65537, 0))
        cases = [(f"{n} {k} {seed}\n".encode(), f"{brute(n, k, seed)}\n".encode()) for n, k, seed in inputs]
        cases.append((b"524288 1 0\n", b"137438691328\n"))
        bad = [f"{n} {k} {seed}\n".encode() for n, k, seed in INVALID]
        bad.extend((b"", b"1 1", b"1 1 0x1", b"1 1 0 extra", b"+1 1 0"))
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            study.trial.prepare(root, ("paircounts.cpp", "paircounts.rs"), study.COMMANDS, ())
            for build in study.BUILDS:
                for data, answer in cases:
                    result = subprocess.run([root / build], input=data, capture_output=True, timeout=10)
                    self.assertEqual((result.returncode, result.stdout, result.stderr), (0, answer, b""), (build, data))
                for data in bad:
                    result = subprocess.run([root / build], input=data, capture_output=True, timeout=10)
                    self.assertNotEqual(result.returncode, 0, (build, data))
                    self.assertEqual(result.stdout, b"")
