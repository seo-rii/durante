"""Validate the rolling maximum panel without replaying the long captures."""
from collections import Counter
from itertools import pairwise, product
from pathlib import Path
from shutil import which
import subprocess
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless
from unittest.mock import patch

from . import rolling
from collect import Invalid


EXAMPLES = (
    (1024, 0), (1024, 2**32 - 1), (1025, 2**32 - 1), (1031, 1),
    (2047, 0), (2048, 123), (2049, 0xDEADBEEF), (3107, 0xC0FFEE),
)
INVALID = ((0, 0), (1023, 0), (14_000_001, 0), (1024, -1), (1024, 2**32))


def brute(n, seed):
    stream = [seed]
    for _ in range(n - 1):
        stream.append((stream[-1] * 1664525 + 1013904223) % 2**32)
    return sum(max(stream[i:i+1024]) for i in range(n - 1023))


def wire(args):
    return ("%d %d\n" % args).encode("ascii")


class Rolling(TestCase):
    def test_first_expiry_and_block_edges(self):
        self.assertEqual(rolling.total_maxima(1024, 2**32 - 1), 2**32 - 1)
        self.assertLess(rolling.total_maxima(1025, 2**32 - 1), 2 * (2**32 - 1))
        for args in EXAMPLES:
            self.assertEqual(rolling.total_maxima(*args), brute(*args), args)
        for args in INVALID:
            with self.assertRaises(Invalid):
                rolling.total_maxima(*args)

    def test_registered_prefixes(self):
        self.assertEqual(rolling.SAMPLES, ((500_000,), (3_000_000,), (14_000_000,)))
        self.assertEqual(rolling.ANSWERS.keys(), set(rolling.SIZES))
        answers = (2_140_740_526_582_555, 12_867_630_091_655_556, 60_066_078_755_370_262)
        for n, answer in zip(rolling.SIZES, answers, strict=True):
            self.assertEqual(rolling.generate(n), (wire((n, 0xC0FFEE)), f"{answer}\n".encode("ascii")))
        with self.assertRaises(Invalid):
            rolling.generate(1024)

    def test_schedule_and_comparisons(self):
        labels = set(rolling.labels())
        self.assertEqual(len(labels), 12)
        expected = {(label, arm): n for label in labels
                    for arm, n in (("native", 8), ("base", 2), ("plus", 2))}
        a, b = map(rolling.schedule, rolling.trial.CPUS)
        self.assertEqual(Counter(a), expected)
        self.assertEqual(b, a[:96][::-1] + a[96:120][::-1] + a[120:][::-1])

        def collect(_, pairs, *, choices=False):
            pairs = list(pairs)
            self.assertEqual(len(set(pairs)), len(pairs))
            for left, right in pairs:
                self.assertIn(left, labels)
                self.assertIn(right, labels)
                if choices:
                    self.assertEqual(left.replace("-deque/", "-blocks/"), right)
                else:
                    self.assertEqual(left.split("/")[0], right.split("/")[0])
            return set(pairs)

        with patch.object(rolling.trial, "contrasts", collect):
            groups = rolling.comparisons(None)
        for compiler in ("gcc", "clang"):
            self.assertEqual(groups["by_compiler"][compiler],
                             {(f"{compiler}-deque/{n}", f"{compiler}-blocks/{n}") for n in rolling.SIZES})
        self.assertEqual(groups["methods"], set.union(*groups["by_compiler"].values()))
        self.assertEqual(groups["sizes"], {(f"{b}/{n}", f"{b}/{m}") for b, (n, m) in
                                           product(rolling.BUILDS, pairwise(rolling.SIZES))})

    @skipUnless(which("g++") and which("clang++"), "requires both C++ compilers")
    def test_short_inputs_on_all_builds(self):
        cases = [(wire(args), f"{brute(*args)}\n".encode("ascii")) for args in EXAMPLES]
        bad = [wire(args) for args in INVALID] + [b"", b"1024", b"1024 0 extra"]
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            rolling.trial.prepare(root, ("rolling.cpp",), rolling.COMMANDS, ())
            for build in rolling.BUILDS:
                for data, answer in cases:
                    run = subprocess.run([root / build], input=data, capture_output=True, timeout=10)
                    self.assertEqual((run.returncode, run.stdout, run.stderr),
                                     (0, answer, b""), (build, data))
                for data in bad:
                    run = subprocess.run([root / build], input=data, capture_output=True, timeout=10)
                    self.assertNotEqual(run.returncode, 0, (build, data))
                    self.assertEqual(run.stdout, b"")
