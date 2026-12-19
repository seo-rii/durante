"""Check the field-power oracle, zero handling and all four reciprocal solvers."""
from collections import Counter
from itertools import pairwise, product
from math import isqrt
from pathlib import Path
from shutil import which
import subprocess
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless
from unittest.mock import patch

from . import inverses as study
from collect import Invalid


# Select the initial state so that the next scattered residue equals p - 1.
LAST = (754974719 - 1013904223) * pow(1664525, -1, 2**32) % 2**32
SMALL = tuple(product((1, 3, 32, 33, 34), (0, 1), (5, 2**32 - 1))) + ((1, 1, LAST),)
ANSWERS = {
    (2048, "small"): (717729302464, 735720853407680),
    (2048, "scattered"): (751997194552, 765898689696697),
    (32768, "small"): (11483668839424, 188160687028075520),
    (32768, "scattered"): (11982300819008, 196468030151682379),
    (196608, "small"): (68902013036544, 6773417030122137600),
    (196608, "scattered"): (71957545728430, 7069665821788804295),
}


def direct(n, mode, seed):
    """Use direct modular inversion and verify each individual product."""
    total = weighted = 0
    for i in range(n):
        seed = (0x19660d * seed + 0x3c6ef35f) & 0xffffffff
        if not seed & 31:
            continue
        x = 1 + (seed % 754974720 if mode else ((seed >> 5) & 3))
        y = pow(x, -1, 754974721)
        if x * y % 754974721 != 1:
            raise AssertionError("invalid inverse")
        total += y
        weighted += (i + 1) * y
    return total, weighted


class Inverses(TestCase):
    def test_prime_and_checksum_bounds(self):
        p = study.PRIME
        self.assertEqual(p, 754974721)
        self.assertTrue(all(p % d for d in range(2, isqrt(p) + 1)))
        self.assertLess((p - 1) ** 2, 2**63)
        n = max(study.SIZES)
        self.assertLess((p - 1) * n * (n + 1) // 2, 2**64)

    def test_zero_positions_and_last_residue(self):
        for mode in (0, 1):
            # The registered seed gives zeros at positions 1, 33, 65, ...
            self.assertEqual(study.answers(1, mode, 5), (0, 0))
            for pos in (33, 65, 97):
                self.assertEqual(study.answers(pos, mode, 5), study.answers(pos - 1, mode, 5))
        self.assertEqual(study.answers(1, 1, LAST), (754974720, 754974720))
        for args in SMALL:
            self.assertEqual(study.answers(*args), direct(*args), args)

    def test_registered_cases(self):
        self.assertEqual(tuple(ANSWERS), study.SAMPLES)
        for (n, order), expected in ANSWERS.items():
            mode = int(order == "scattered")
            self.assertEqual(direct(n, mode, 5), expected)
            text, answer = study.generate(n, order)
            self.assertEqual(text, f"{n} {mode} 5\n".encode())
            self.assertEqual(answer, f"{expected[0]} {expected[1]}\n".encode())

    def test_invalid_samples(self):
        for args in ((0, 0, 1), (196609, 1, 1), (1, 2, 1), (1, 1, -1), (1, 1, 2**32),
                     (True, 0, 0), (1, False, 0), (1, 1, 0.0)):
            with self.assertRaises(Invalid):
                study.answers(*args)
        for args in ((2048, "missing"), (2048.0, "small"), (33, "scattered")):
            with self.assertRaises(Invalid):
                study.generate(*args)

    def test_schedule_and_pairs(self):
        labels = set(study.labels())
        self.assertEqual(len(labels), 24)
        self.assertTrue(study.STUDY.isolated_timer)
        a, b = map(study.schedule, study.trial.CPUS)
        self.assertEqual(Counter(a), {(k, arm): n for k in labels for arm, n in
                                     (("native", 8), ("base", 2), ("plus", 2))})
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
                             {(f"{c}-single/{n}/{o}", f"{c}-batch/{n}/{o}") for n, o in study.SAMPLES})
        self.assertEqual(groups["methods"], set.union(*groups["by_compiler"].values()))
        self.assertEqual(groups["orders"], {(f"{b}/{n}/small", f"{b}/{n}/scattered")
                                            for b, n in product(study.BUILDS, study.SIZES)})
        self.assertEqual(groups["sizes"], {(f"{b}/{n}/{o}", f"{b}/{m}/{o}") for b, (n, m), o in
                                           product(study.BUILDS, pairwise(study.SIZES), study.ORDERS)})

    @skipUnless(which("g++") and which("rustc"), "requires GCC and Rust")
    def test_all_four_builds(self):
        cases = [study.generate(*sample) for sample in study.SAMPLES]
        for n, mode, seed in SMALL:
            a, b = direct(n, mode, seed)
            cases.append((f"{n} {mode} {seed}\n".encode(), f"{a} {b}\n".encode()))
        bad = (b"", b"1 0", b"0 0 0", b"196609 1 0", b"1 2 0", b"1 1 4294967296", b"1 0 -1",
               b"+1 1 0", b"1 0 0x10", b"2 0 5 extra")
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            study.trial.prepare(root, ("inverses.cpp", "inverses.rs"), study.COMMANDS, ())
            for build in study.BUILDS:
                for raw, answer in cases:
                    result = subprocess.run([root / build], input=raw, capture_output=True, timeout=10)
                    self.assertEqual((result.returncode, result.stdout, result.stderr), (0, answer, b""), (build, raw))
                for raw in bad:
                    result = subprocess.run([root / build], input=raw, capture_output=True, timeout=10)
                    self.assertNotEqual(result.returncode, 0, (build, raw))
                    self.assertEqual(result.stdout, b"")
