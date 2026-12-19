"""Check tariff totals, generated inputs and eager/lazy solver comparisons."""
from collections import Counter
from itertools import pairwise, product
from pathlib import Path
from shutil import which
import subprocess
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless
from unittest.mock import patch

from . import prefilled as study
from collect import Invalid


INVALID = ((0, 1, 0), (16777217, 1, 0), (1, 0, 0), (1, 524289, 0), (1, 1, -1), (1, 1, 2**32))
ANSWERS = {4096: 3768497313, 1048576: 962086077383, 16777216: 15393347224707}


def brute(n, visits, state):
    """Charge each visit against a mutable list of tariffs."""
    tariffs = list(range(11, 11 + 7 * n, 7))
    paid = 0
    for _ in range(visits):
        state = (22695477 * state + 1) & 0xFFFFFFFF
        station = state * n >> 32
        paid += tariffs[station]
        tariffs[station] += 1
    return paid


class Prefilled(TestCase):
    def test_oracle_and_bounds(self):
        self.assertEqual(list(study.stations(4, 7, 0)), [0, 0, 2, 2, 0, 2, 2])
        self.assertEqual(study.total(4, 7, 0), 142)
        for args in product((1, 3, 17, 1024), (1, 7, 131), (0, study.SEED, 2**32 - 1)):
            self.assertEqual(study.total(*args), brute(*args), args)
        self.assertEqual(study.total(1, 524288, 0), 137444458496)
        for args in INVALID + ((True, 1, 0), (1, 1.0, 0), (1, 1, False)):
            with self.assertRaises(Invalid):
                study.total(*args)

    def test_registered_inputs(self):
        plan = study.STUDY.plan()
        self.assertEqual(study.SAMPLES, tuple((n,) for n in ANSWERS))
        self.assertEqual(set(plan["samples"]), set(map(str, ANSWERS)))
        for n, total in ANSWERS.items():
            text, answer = study.generate(n)
            self.assertEqual(text, f"{n} 262147 1914417937\n".encode())
            self.assertEqual(answer, f"{total}\n".encode())
            self.assertEqual(plan["samples"][str(n)],
                             dict(stdin=study.trial.benchmark.sha(text), size=len(text),
                                  stdout=study.trial.benchmark.sha(answer)))
        with self.assertRaises(Invalid):
            study.generate(4097)

    def test_table_coverage(self):
        for n, distinct in zip(study.SIZES, (4096, 231964, 260161), strict=True):
            seen = set(study.stations(n, study.VISITS, study.SEED))
            self.assertEqual(len(seen), distinct)
            self.assertEqual({station // 1024 for station in seen}, set(range(n // 1024)))

    def test_schedule_and_pairings(self):
        labels = set(study.labels())
        self.assertEqual(len(labels), 12)
        expected = {(label, arm): n for label in labels for arm, n in (("native", 8), ("base", 2), ("plus", 2))}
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
                             {(f"{c}-eager/{n}", f"{c}-lazy/{n}") for n in ANSWERS})
        self.assertEqual(groups["methods"], set.union(*groups["by_compiler"].values()))
        self.assertEqual(groups["sizes"], {(f"{b}/{n}", f"{b}/{m}") for b, (n, m) in
                                           product(study.BUILDS, pairwise(study.SIZES))})

    @skipUnless(which("g++") and which("rustc"), "requires GCC and Rust")
    def test_compiled_builds(self):
        inputs = ((1, 1, 0), (4, 7, 0), (31, 113, 2**32 - 1), (65537, 75, 0))
        cases = [(f"{n} {v} {s}\n".encode(), f"{brute(n, v, s)}\n".encode()) for n, v, s in inputs]
        cases.append((b"1 524288 0\n", b"137444458496\n"))
        cases.extend((f"{n} 262147 1914417937\n".encode(), f"{total}\n".encode()) for n, total in ANSWERS.items())
        bad = [f"{n} {v} {s}\n".encode() for n, v, s in INVALID]
        bad.extend((b"", b"1 1", b"1 1 0x1", b"1 1 0 extra", b"+1 1 0"))
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            study.trial.prepare(root, ("prefilled.cpp", "prefilled.rs"), study.COMMANDS, ())
            for build in study.BUILDS:
                for data, answer in cases:
                    result = subprocess.run([root / build], input=data, capture_output=True, timeout=10)
                    self.assertEqual((result.returncode, result.stdout, result.stderr), (0, answer, b""), (build, data))
                for data in bad:
                    result = subprocess.run([root / build], input=data, capture_output=True, timeout=10)
                    self.assertNotEqual(result.returncode, 0, (build, data))
                    self.assertEqual(result.stdout, b"")
