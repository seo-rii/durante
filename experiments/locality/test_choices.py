"""Verify inclusive subset counts, the input registration and the comparison schedule."""
from collections import Counter
from itertools import combinations, pairwise, product
from pathlib import Path
from random import Random
from shutil import which
import subprocess
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless
from unittest.mock import patch

from . import choices as study
from collect import Invalid


# Budget in the original input units and number of feasible subsets.
ANSWERS = {
    (24, "narrow"): (2687017, 5892064),
    (24, "wide"): (25417804543, 5724211),
    (34, "narrow"): (3997757, 5515549856),
    (34, "wide"): (37254966409, 5271332134),
    (40, "narrow"): (4718664, 339644061824),
    (40, "wide"): (43611662187, 319963951962),
}


def brute(values, budget):
    return sum(sum(subset) <= budget for n in range(len(values) + 1) for subset in combinations(values, n))


class Choices(TestCase):
    def test_all_small_subsets(self):
        for n in range(1, 6):
            for weights in product(range(3), repeat=n):
                for budget in range(sum(weights) + 2):
                    self.assertEqual(study.count(weights, budget), brute(weights, budget), (weights, budget))
        self.assertEqual(study.count([0] * 40, 0), 2**40)
        self.assertEqual(study.count([65535, 65535], 65535), 3)

    def test_invalid_inputs(self):
        for args in (([], 0), ([1] * 41, 1), ([True], 0), ([1.0], 0), ([-1], 0), ([65536], 1),
                     ([0], -1), ([0], True), ([1], 1.0), ([1], 65536)):
            with self.assertRaises(Invalid):
                study.count(*args)
        study.generate(24, "narrow")
        for args in ((12, "narrow"), (24.0, "narrow"), (24, "random")):
            with self.assertRaises(Invalid):
                study.generate(*args)

    def test_frozen_pairs(self):
        self.assertEqual(study.SAMPLES, tuple(ANSWERS))
        prefix = {}
        for (n, order), (limit, expected) in ANSWERS.items():
            text, answer = study.generate(n, order)
            k, budget, *weights = map(int, text.decode("ascii").split())
            self.assertEqual((k, budget, len(weights)), (n, limit, n))
            self.assertEqual(answer, f"{expected}\n".encode())
            self.assertTrue(all(0 <= w < 2**32 and w % 65537 == 0 for w in weights))
            units = [w // 65537 for w in weights]
            self.assertEqual(budget, (9 * sum(units) // 20) * 65537)
            if order in prefix:
                self.assertEqual(units[:len(prefix[order])], prefix[order])
            prefix[order] = units
            if order == "wide":
                self.assertEqual(len(set(units)), n)
                self.assertGreater(budget, 2**32)
                self.assertEqual([u >> 13 for u in units], prefix["narrow"])
            else:
                self.assertIn(0, units)
                self.assertLessEqual(len(set(units)), 8)

    def test_registered_inputs(self):
        plan = study.STUDY.plan()
        self.assertEqual((plan["seed"], plan["scale"]), (2738958700, 65537))
        self.assertEqual(set(plan["samples"]), {f"{n}/{o}" for n, o in ANSWERS})
        for n, order in study.SAMPLES:
            text, answer = study.generate(n, order)
            self.assertEqual(plan["samples"][f"{n}/{order}"],
                             dict(stdin=study.trial.benchmark.sha(text), size=len(text),
                                  stdout=study.trial.benchmark.sha(answer)))

    def test_schedule_and_pairings(self):
        labels = set(study.labels())
        self.assertEqual(len(labels), 24)
        self.assertTrue(study.STUDY.isolated_timer)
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
                             {(f"{c}-search/{n}/{o}", f"{c}-merge/{n}/{o}") for n, o in study.SAMPLES})
        self.assertEqual(groups["methods"], set.union(*groups["by_compiler"].values()))
        self.assertEqual(groups["orders"], {(f"{b}/{n}/narrow", f"{b}/{n}/wide") for b, n in
                                            product(study.BUILDS, study.SIZES)})
        self.assertEqual(groups["sizes"], {(f"{b}/{n}/{o}", f"{b}/{m}/{o}") for b, (n, m), o in
                                           product(study.BUILDS, pairwise(study.SIZES), study.ORDERS)})

    @skipUnless(which("g++") and which("rustc"), "requires GCC and Rust")
    def test_compiled_builds(self):
        top = 2**32 - 1
        cases = [([0], 0), ([1], 0), ([0, 3, 3, 7], 3), ([top, top], 2 * top),
                 ([top, 1, 0, top], top), ([top, top, top], top - 1)]
        rng = Random(6061)
        for n in range(1, 16):
            for bound in (8, 2**32):
                weights = [rng.randrange(bound) for _ in range(n)]
                cases.append((weights, rng.randrange(sum(weights) + 1)))
        data = [(f"{len(w)} {b}\n{' '.join(map(str, w))}\n".encode(), f"{brute(w, b)}\n".encode())
                for w, b in cases]
        data.append((b"40 0\n" + b"0 " * 40 + b"\n", b"1099511627776\n"))
        invalid = (b"", b"0 0", b"41 0 " + b"1 " * 41, b"2 0 1", b"1 0 0 1", b"+1 0 0", b"1 0 -1",
                   b"1 -1 0", b"1 0 0x10", b"1 0 4294967296", b"1 4294967296 0", b"1 18446744073709551616 0")
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            study.trial.prepare(root, ("choices.cpp", "choices.rs"), study.COMMANDS, ())
            for build in study.BUILDS:
                for text, answer in data:
                    result = subprocess.run([root / build], input=text, capture_output=True, timeout=10)
                    self.assertEqual((result.returncode, result.stdout, result.stderr), (0, answer, b""), (build, text))
                for text in invalid:
                    result = subprocess.run([root / build], input=text, capture_output=True, timeout=10)
                    self.assertNotEqual(result.returncode, 0, (build, text))
                    self.assertEqual(result.stdout, b"")
