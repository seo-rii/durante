"""Check inclusive endpoints, odd squares and segment boundaries."""
from collections import Counter
from itertools import pairwise, product
from math import isqrt
from pathlib import Path
from shutil import which
import subprocess
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless
from unittest.mock import patch

from . import primes
from collect import Invalid


class Primes(TestCase):
    def test_small_counts_by_trial_division(self):
        count = 0
        for n in range(1025):
            if n > 1 and all(n % d for d in range(2, isqrt(n) + 1)):
                count += 1
            self.assertEqual(primes.prime_count(n), count, n)
        for n in (-1, 80_000_001):
            with self.assertRaises(Invalid):
                primes.prime_count(n)
        with self.assertRaises(Invalid):
            primes.generate(1024)

    def test_registered_limits(self):
        known = {4_000_000: 283_146, 25_000_000: 1_565_927, 80_000_000: 4_669_382}
        self.assertEqual(primes.SAMPLES, tuple((n,) for n in known))
        for n, expected in known.items():
            data, output = primes.generate(n)
            self.assertEqual(data, f"{n}\n".encode("ascii"))
            self.assertEqual(output, f"{expected}\n".encode("ascii"))

    def test_schedule_and_comparisons(self):
        labels = set(primes.labels())
        self.assertEqual(len(labels), 12)
        expected = {(label, arm): n for label in labels
                    for arm, n in (("native", 8), ("base", 2), ("plus", 2))}
        a, b = map(primes.schedule, primes.trial.CPUS)
        self.assertEqual(Counter(a), expected)
        self.assertEqual(b, a[:96][::-1] + a[96:120][::-1] + a[120:][::-1])

        def collect(_, pairs, *, choices=False):
            pairs = list(pairs)
            self.assertEqual(len(set(pairs)), len(pairs))
            for left, right in pairs:
                self.assertIn(left, labels)
                self.assertIn(right, labels)
                if choices:
                    self.assertEqual(left.replace("-plain/", "-segment/"), right)
            return set(pairs)

        with patch.object(primes.trial, "contrasts", collect):
            groups = primes.comparisons(None)
        self.assertEqual(len(groups["methods"]), 6)
        self.assertEqual(groups["methods"], set.union(*groups["by_compiler"].values()))
        self.assertEqual(groups["sizes"], {(f"{b}/{n}", f"{b}/{m}")
                                          for b, (n, m) in product(primes.BUILDS, pairwise(primes.SIZES))})

    @skipUnless(which("g++") and which("clang++"), "requires both C++ compilers")
    def test_native_square_and_segment_edges(self):
        bounds = set(range(6))
        # 65537 is the last odd in the first segment, 65539 the first in the next.
        for center in (3**2, 5**2, 7**2, 251**2, 65537, 65539, 257**2, 131073, 131075):
            bounds.update(range(center - 1, center + 2))
        examples = {n: primes.prime_count(n) for n in bounds}
        examples[1_000_000] = 78_498
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            primes.trial.prepare(root, ("primes.cpp",), primes.COMMANDS, ())
            for name in primes.BUILDS:
                for n, expected in examples.items():
                    p = subprocess.run([root / name], input=f"{n}\n".encode("ascii"),
                                       capture_output=True, timeout=10)
                    self.assertEqual((p.returncode, p.stdout, p.stderr),
                                     (0, f"{expected}\n".encode("ascii"), b""), (name, n))
                for data in (b"", b"-1", b"80000001", b"2147483648", b"7.0", b"7 8"):
                    p = subprocess.run([root / name], input=data, capture_output=True, timeout=10)
                    self.assertNotEqual(p.returncode, 0, (name, data))
                    self.assertEqual(p.stdout, b"")
