"""Check unsigned wraparound, every residual length and the registered comparisons."""
from collections import Counter
from itertools import pairwise, product
from pathlib import Path
from shutil import which
import subprocess
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless
from unittest.mock import patch

from . import affine as study
from collect import Invalid


MAX = 2**64 - 1
INVALID = ((-1, 1, 1, 1), (1_000_000_001, 0, 0, 0), (1, -1, 0, 0), (1, 0, -1, 0), (1, 0, 0, -1),
           (1, 2**64, 0, 0), (1, 0, 2**64, 0), (1, 0, 0, 2**64))
TINY = [(n, study.MULTIPLIER, study.INCREMENT, study.SEED) for n in range(16)]
TINY.extend(((3, 2, 1, 5), (8, 0, 0, MAX), (17, 0, MAX, 0), (24, 1, MAX, MAX), (513, MAX, MAX, MAX)))


def brute(n, a, b, x):
    for _ in range(n):
        x = (a * x + b) & MAX
    return x


class Affine(TestCase):
    def test_oracle(self):
        for args in TINY:
            self.assertEqual(study.final_state(*args), brute(*args), args)
        # At the upper bound a = 1 makes the result a plain modular sum.
        self.assertEqual(study.final_state(1_000_000_000, 1, MAX, 7), (7 - 1_000_000_000) & MAX)
        for args in INVALID + ((True, 0, 0, 0), (0, 1.0, 0, 0)):
            with self.assertRaises(Invalid):
                study.final_state(*args)

    def test_registered_inputs(self):
        plan = study.STUDY.plan()
        self.assertEqual(study.SIZES, (32_000_003, 250_000_005, 960_000_007))
        self.assertEqual(set(plan["samples"]), set(map(str, study.SIZES)))
        for n in study.SIZES:
            text, answer = study.generate(n)
            self.assertEqual(text, f"{n} 6364136223846793005 1442695040888963407 15875664120729256737\n".encode())
            self.assertEqual(plan["samples"][str(n)],
                             dict(stdin=study.trial.benchmark.sha(text), size=len(text),
                                  stdout=study.trial.benchmark.sha(answer)))
        with self.assertRaises(Invalid):
            study.generate(32_000_000)

    def test_schedule_and_pairings(self):
        labels = set(study.labels())
        self.assertEqual(len(labels), 12)
        expected = {(label, arm): n for label in labels
                    for arm, n in (("native", 8), ("base", 2), ("plus", 2))}
        a, b = map(study.schedule, study.trial.CPUS)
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

        with patch.object(study.trial, "contrasts", collect):
            groups = study.comparisons(None)
        for c in ("gcc", "rust"):
            self.assertEqual(groups["by_compiler"][c],
                             {(f"{c}-direct/{n}", f"{c}-composed/{n}") for n in study.SIZES})
        self.assertEqual(groups["methods"], set.union(*groups["by_compiler"].values()))
        self.assertEqual(groups["sizes"], {(f"{b}/{n}", f"{b}/{m}")
                                           for b, (n, m) in product(study.BUILDS, pairwise(study.SIZES))})

    @skipUnless(which("g++") and which("rustc"), "requires the GCC and Rust toolchains")
    def test_all_compiled_builds(self):
        def encode(args):
            return (" ".join(map(str, args)) + "\n").encode()

        cases = [(encode(args), f"{brute(*args)}\n".encode()) for args in TINY]
        bad = [encode(args) for args in INVALID]
        bad.extend((b"", b"1 1 0", b"1 1 0 2x", b"1 1 0 2 3", b"+1 1 0 2"))
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            study.trial.prepare(root, ("affine.cpp", "affine.rs"), study.COMMANDS, ())
            for build in study.BUILDS:
                for data, output in cases:
                    result = subprocess.run([root / build], input=data, capture_output=True, timeout=10)
                    self.assertEqual((result.returncode, result.stdout, result.stderr), (0, output, b""), (build, data))
                for data in bad:
                    result = subprocess.run([root / build], input=data, capture_output=True, timeout=10)
                    self.assertNotEqual(result.returncode, 0, (build, data))
                    self.assertEqual(result.stdout, b"")
