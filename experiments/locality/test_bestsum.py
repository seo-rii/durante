"""Enumerate nonempty slices independently of both linear-time solvers."""
from itertools import product
from pathlib import Path
from shutil import which
import subprocess
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless

from . import bestsum
from collect import Invalid


SEED = 0xD1B54A32D192ED03
ORDERS = ("mixed", "runs")
INVALID = ((0, "mixed", 0), (4194305, "runs", 0), (1, "other", 0),
           (1, "runs", -1), (1, "mixed", 2**64))


def numbers(n, order, seed):
    states = [(seed * pow(6364136223846793005, i + 1, 2**64)) % 2**64 for i in range(n)]
    result = []
    for i, state in enumerate(states):
        sign = states[i if order == "mixed" else i // 64 * 64] // 2**63
        magnitude = 2**30 - state // 2**33 % 2**30
        result.append((1 - 2 * sign) * magnitude)
    return result


def explicit(values):
    return max(sum(values[i:j]) for i in range(len(values)) for j in range(i + 1, len(values) + 1))


class BestSum(TestCase):
    def test_every_short_sequence(self):
        for n in range(1, 7):
            for values in product((-3, -1, 1, 3), repeat=n):
                self.assertEqual(bestsum.best_sum(values), explicit(values), values)
        self.assertEqual(bestsum.best_sum([-5, -2, -8]), -2)
        with self.assertRaises(Invalid):
            bestsum.best_sum([])

    def test_signed_blocks_and_partial_tail(self):
        for args in product((1, 2, 17, 63, 64, 65, 129), ORDERS, (SEED, 2**64 - 1)):
            expected = numbers(*args)
            self.assertEqual(list(bestsum.values(*args)), expected, args)
            self.assertEqual(bestsum.solve(*args), explicit(expected), args)
        mixed, runs = (bestsum.values(257, order, SEED) for order in ORDERS)
        self.assertNotEqual(mixed, runs)
        self.assertEqual(list(map(abs, mixed)), list(map(abs, runs)))
        for i, value in enumerate(runs):
            self.assertEqual(value < 0, mixed[i // 64 * 64] < 0)

    def test_nonempty_and_wide_sums(self):
        # Both seeds are fixed points of multiplication by an odd integer.
        for order in ORDERS:
            self.assertEqual(bestsum.solve(65, order, 2**63), -(2**30))
            self.assertEqual(bestsum.solve(65, order, 0), 65 * 2**30)
        self.assertEqual(bestsum.solve(4194304, "mixed", 0), 2**52)

    def test_invalid_parameters_and_samples(self):
        for args in (*INVALID, (True, "mixed", 0), (1.0, "runs", 1), (1, "mixed", False)):
            with self.assertRaises(Invalid):
                bestsum.solve(*args)
        for sample in ((16384.0, "mixed"), (256, "runs"), (16384, "other")):
            with self.assertRaises(Invalid):
                bestsum.generate(*sample)

    def test_registered_inputs(self):
        samples = tuple(product((16384, 131072, 1048576, 4194304), ORDERS))
        self.assertEqual(bestsum.SAMPLES, samples)
        self.assertEqual(bestsum.METHODS, ("kadane", "prefix"))
        self.assertEqual(len(set(bestsum.labels())), 32)
        for n, order in samples:
            text, answer = bestsum.generate(n, order)
            self.assertEqual(text, f"{n} {order} {SEED}\n".encode())
            self.assertEqual(answer, b"%d\n" % int(answer))
            self.assertTrue(0 < int(answer) < n * 2**30)

    @skipUnless(which("g++") and which("rustc"), "GCC and Rust required")
    def test_four_registered_binaries_and_strict_input(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            plan, cases = bestsum.prepare(root)
            self.assertEqual(plan, bestsum.STUDY.plan())
            self.assertEqual(set(cases), set(bestsum.labels()))
            self.assertEqual(set(bestsum.BUILDS), {"gcc-kadane", "gcc-prefix", "rust-kadane", "rust-prefix"})
            good = [bestsum.generate(*sample) for sample in bestsum.SAMPLES]
            good.extend(((b"\f0002\tmixed\v00\r\n", b"2147483648\n"),
                         (b"4194304 runs 0", b"4503599627370496\n"),
                         (b"4194304 mixed 9223372036854775808", b"-1073741824\n")))
            for args in product((1, 9, 63, 64, 65, 129), ORDERS, (SEED, 2**64 - 1)):
                good.append((("%d %s %d\n" % args).encode(), b"%d\n" % explicit(numbers(*args))))
            bad = [("%d %s %d\n" % args).encode() for args in INVALID]
            bad.extend((b"", b"1 mixed", b"1 runs 1 2", b"1 mixed 1x", b"1 runs 1\0",
                        b"1 mixed\xc2\xa01", b"1 runs \xff"))
            for field, value in product((0, 2), (b"+1", b"-1", b"0x1", b"18446744073709551616")):
                tokens = [b"1", b"mixed", b"1"]
                tokens[field] = value
                bad.append(b" ".join(tokens))
            for build in bestsum.BUILDS:
                for text, answer in good:
                    p = subprocess.run([root / build], input=text, capture_output=True, timeout=20, check=True)
                    self.assertEqual((p.stdout, p.stderr), (answer, b""), (build, text))
                for text in bad:
                    p = subprocess.run([root / build], input=text, capture_output=True, timeout=20)
                    self.assertEqual((p.returncode, p.stdout, p.stderr), (1, b"", b""), (build, text))
