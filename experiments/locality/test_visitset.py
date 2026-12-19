"""Verify xorshift32 draws, packed word boundaries and the registered input grid."""
from collections import Counter
from itertools import pairwise, product
from pathlib import Path
from shutil import which
import subprocess
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless
from unittest.mock import patch

from . import visitset as study
from collect import Invalid


INVALID = ((0, 1, 1), (524289, 1, 1), (1, 0, 1), (1, 33, 1), (1, 33554432, 1),
           (1, 1, -1), (1, 1, 0), (1, 1, 2**32))
SAMPLES = {
    (65536, 4096): 4096,
    (65536, 262144): 58032,
    (65536, 16777216): 65436,
    (524288, 4096): 4096,
    (524288, 262144): 226551,
    (524288, 16777216): 516195,
}


def brute(n, k, seed):
    """Check each identifier against all prior visits on tiny inputs."""
    visited = []
    for _ in range(n):
        seed ^= seed * 8192 % 2**32
        seed ^= seed // 131072
        seed ^= seed * 32 % 2**32
        if seed % k not in visited:
            visited.append(seed % k)
    return len(visited)


class VisitSet(TestCase):
    def test_draws_and_ranges(self):
        self.assertEqual(list(study.vertices(8, 8, 1)), [1, 1, 5, 7, 1, 0, 2, 2])
        self.assertEqual(study.distinct(8, 8, 1), 5)
        self.assertEqual(set(study.vertices(1024, 64, 1)), set(range(64)))
        for args in product((1, 2, 17, 127), (1, 16, 32, 64, 16777216), (1, study.SEED, 2**32 - 1)):
            self.assertEqual(study.distinct(*args), brute(*args), args)
        for args in (*INVALID, (True, 1, 1), (1, 2.0, 1), (1, 1, False)):
            with self.assertRaises(Invalid):
                study.distinct(*args)

    def test_registered_inputs(self):
        self.assertEqual(study.SAMPLES, tuple(SAMPLES))
        plan = study.STUDY.plan()
        self.assertEqual(plan["seed"], 3442517205)
        self.assertEqual(set(plan["samples"]), {f"{n}/{k}" for n, k in SAMPLES})
        for (n, k), count in SAMPLES.items():
            text, answer = study.generate(n, k)
            self.assertEqual(text, f"{n} {k} 3442517205\n".encode())
            self.assertEqual(answer, f"{count}\n".encode())
            self.assertEqual(plan["samples"][f"{n}/{k}"],
                             dict(stdin=study.trial.benchmark.sha(text), size=len(text),
                                  stdout=study.trial.benchmark.sha(answer)))
        with self.assertRaises(Invalid):
            study.generate(65536, 32)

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
                             {(f"{c}-word/{n}/{k}", f"{c}-packed/{n}/{k}") for n, k in SAMPLES})
        self.assertEqual(groups["methods"], set.union(*groups["by_compiler"].values()))
        self.assertEqual(groups["ranges"], {(f"{b}/{n}/{k}", f"{b}/{n}/{r}") for b, n, (k, r) in
                                            product(study.BUILDS, study.SIZES, pairwise(study.RANGES))})
        self.assertEqual(groups["sizes"], {(f"{b}/65536/{k}", f"{b}/524288/{k}") for b, k in
                                           product(study.BUILDS, study.RANGES)})

    @skipUnless(which("g++") and which("rustc"), "requires GCC and Rust")
    def test_compiled_builds(self):
        inputs = ((1, 1, 1), (8, 8, 1), (97, 16, 7), (127, 32, 2**32 - 1), (1024, 64, 1))
        cases = [(f"{n} {k} {seed}\n".encode(), f"{brute(n, k, seed)}\n".encode()) for n, k, seed in inputs]
        cases.extend((f"{n} {k} {study.SEED}\n".encode(), f"{count}\n".encode()) for (n, k), count in SAMPLES.items())
        bad = [f"{n} {k} {seed}\n".encode() for n, k, seed in INVALID]
        bad.extend((b"", b"1 1", b"1 1 0x1", b"1 1 1 extra", b"+1 1 1"))
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            study.trial.prepare(root, ("visitset.cpp", "visitset.rs"), study.COMMANDS, ())
            for build in study.BUILDS:
                for data, answer in cases:
                    result = subprocess.run([root / build], input=data, capture_output=True, timeout=10)
                    self.assertEqual((result.returncode, result.stdout, result.stderr), (0, answer, b""), (build, data))
                for data in bad:
                    result = subprocess.run([root / build], input=data, capture_output=True, timeout=10)
                    self.assertNotEqual(result.returncode, 0, (build, data))
                    self.assertEqual(result.stdout, b"")
