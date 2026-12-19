"""Check daily boundaries, exact visit scores and the clear/stamp comparison grid."""
from collections import Counter
from itertools import pairwise, product
from pathlib import Path
from shutil import which
import subprocess
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless
from unittest.mock import patch

from . import epochs as study
from collect import Invalid


INVALID = ((0, 1, 1, 1), (7, 1, 1, 1), (8388608, 1, 1, 1), (1, 0, 1, 1), (1, 65, 1, 1),
           (1, 1, 0, 1), (1, 1, 8193, 1), (1, 1, 1, 0), (1, 1, 1, -1), (1, 1, 1, 2**32))
ANSWERS = {4096: 3551829, 16384: 5465865, 131072: 6287296, 1048576: 6404385, 4194304: 6417519}


def brute(n, days, visits, seed):
    """Check tiny inputs by searching the day's previous visits."""
    total = 0
    for day in range(1, days + 1):
        prior = []
        for _ in range(visits):
            seed ^= seed * 8192 % 2**32
            seed ^= seed // 131072
            seed ^= seed * 32 % 2**32
            if seed % n not in prior:
                total += day
            prior.append(seed % n)
    return total


class Epochs(TestCase):
    def test_continuous_stream_and_daily_reset(self):
        # Day one sees 1, 1, 5 and day two sees 7, 1, 0.
        self.assertEqual(study.score(8, 2, 3, 1), 8)
        self.assertEqual(study.score(1, 64, 8192, 1), 2080)
        for args in product((1, 16, 4194304), (1, 2, 64), (1, 37), (1, study.SEED, 2**32 - 1)):
            self.assertEqual(study.score(*args), brute(*args), args)
        for args in (*INVALID, (True, 1, 1, 1), (1, 1.0, 1, 1), (1, 1, True, 1), (1, 1, 1, True)):
            with self.assertRaises(Invalid):
                study.score(*args)

    def test_registered_inputs(self):
        plan = study.STUDY.plan()
        self.assertEqual((plan["days"], plan["visits"], plan["seed"]), (48, 5461, 3932782937))
        self.assertEqual(study.SAMPLES, tuple((n,) for n in ANSWERS))
        self.assertEqual(set(plan["samples"]), set(map(str, ANSWERS)))
        for n, total in ANSWERS.items():
            text, answer = study.generate(n)
            self.assertEqual(text, f"{n} 48 5461 3932782937\n".encode())
            self.assertEqual(answer, f"{total}\n".encode())
            self.assertEqual(plan["samples"][str(n)],
                             dict(stdin=study.trial.benchmark.sha(text), size=len(text),
                                  stdout=study.trial.benchmark.sha(answer)))
        with self.assertRaises(Invalid):
            study.generate(8192)

    def test_schedule_and_pairings(self):
        labels = set(study.labels())
        self.assertEqual(len(labels), 20)
        expected = {(label, arm): n for label in labels for arm, n in (("native", 8), ("base", 2), ("plus", 2))}
        a, b = map(study.schedule, study.trial.CPUS)
        self.assertEqual(Counter(a), expected)
        self.assertEqual(b, a[:160][::-1] + a[160:200][::-1] + a[200:][::-1])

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
            self.assertEqual(groups["by_compiler"][c], {(f"{c}-clear/{n}", f"{c}-stamp/{n}") for n in ANSWERS})
        self.assertEqual(groups["methods"], set.union(*groups["by_compiler"].values()))
        self.assertEqual(groups["sizes"], {(f"{b}/{n}", f"{b}/{m}") for b, (n, m) in
                                           product(study.BUILDS, pairwise(study.SIZES))})

    @skipUnless(which("g++") and which("rustc"), "requires GCC and Rust")
    def test_compiled_builds(self):
        samples = ((1, 1, 1, 1), (8, 2, 3, 1), (32, 64, 127, 2**32 - 1), (4194304, 1, 2, 5))
        cases = [(" ".join(map(str, args)).encode() + b"\n", f"{brute(*args)}\n".encode()) for args in samples]
        cases.append((b"1 64 8192 1\n", b"2080\n"))
        cases.extend((f"{n} 48 5461 3932782937\n".encode(), f"{total}\n".encode()) for n, total in ANSWERS.items())
        bad = [" ".join(map(str, args)).encode() + b"\n" for args in INVALID]
        bad.extend((b"", b"1 1 1", b"1 1 1 0x1", b"1 1 1 1 extra", b"+1 1 1 1"))
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            study.trial.prepare(root, ("epochs.cpp", "epochs.rs"), study.COMMANDS, ())
            for build in study.BUILDS:
                for data, answer in cases:
                    result = subprocess.run([root / build], input=data, capture_output=True, timeout=10)
                    self.assertEqual((result.returncode, result.stdout, result.stderr), (0, answer, b""), (build, data))
                for data in bad:
                    result = subprocess.run([root / build], input=data, capture_output=True, timeout=10)
                    self.assertNotEqual(result.returncode, 0, (build, data))
                    self.assertEqual(result.stdout, b"")
