"""Use explicit rotations on small inputs to check the oracle and both doubling algorithms."""
from pathlib import Path
from shutil import which
import subprocess
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless

from . import suffixorder as rotations
from collect import Invalid


def brute_force(n, period, seed):
    text = []
    for _ in range(period):
        for shift in (13, -17, 5):
            seed ^= seed << shift if shift > 0 else seed >> -shift
            seed %= 2**32
        text.append(seed // 2**30)
    text *= n // period
    ordered = sorted((text[i:] + text[:i], i + 1) for i in range(n))
    return sum(rank * start for rank, (_, start) in enumerate(ordered, 1))


INVALID = ((0, 1, 1), (65537, 1, 1), (1, 0, 1), (3, 2, 1), (3, 6, 1), (5, 5, 0), (4, 1, 2**32))


class SuffixOrder(TestCase):
    def test_small_rotations_with_all_divisors_and_position_ties(self):
        for n in range(1, 42):
            for period in range(1, n + 1):
                if n % period:
                    continue
                for seed in (1, rotations.SEED, 2**32 - 1):
                    args = n, period, seed
                    self.assertEqual(rotations.solve(*args), brute_force(*args), args)
        n = 65536
        self.assertEqual(rotations.solve(n, 1, 1), n * (n + 1) * (2 * n + 1) // 6)

    def test_invalid_parameters_and_unregistered_samples(self):
        for args in (*INVALID, (4.0, 1, 1), (4, True, 1), (4, 1, True), (1, 1, -1)):
            with self.assertRaises(Invalid):
                rotations.solve(*args)
        for sample in ((1024.0, "global"), (1024, "unknown"), (256, "periodic")):
            with self.assertRaises(Invalid):
                rotations.generate(*sample)

    def test_registered_cases_and_answers(self):
        expected = (261487973, 271283456, 137960915739, 138874062848, 70294759059099, 71101974069248)
        self.assertEqual(len(set(rotations.labels())), 24)
        for (n, order), result in zip(rotations.SAMPLES, expected, strict=True):
            data, answer = rotations.generate(n, order)
            period = n if order == "global" else 32
            self.assertEqual(data, f"{n} {period} 2752067619\n".encode())
            self.assertEqual(answer, b"%d\n" % result)

    @skipUnless(which("g++") and which("rustc"), "GCC and Rust required")
    def test_four_registered_binaries_non_power_of_two_inputs_and_errors(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            plan, programs = rotations.prepare(root)
            self.assertEqual(plan, rotations.STUDY.plan())
            self.assertEqual(set(programs), set(rotations.labels()))
            good = [rotations.generate(*sample) for sample in rotations.SAMPLES]
            for args in ((1, 1, 1), (2, 2, 1), (9, 1, 42), (15, 5, 1), (37, 37, 2**32 - 1), (42, 21, 7)):
                good.append((b"%d %d %d\n" % args, b"%d\n" % brute_force(*args)))
            bad = [b"%d %d %d\n" % args for args in INVALID]
            bad.extend((b"", b"8 2", b"8 +2 1", b"8 2 -1", b"8 2 1a", b"8 2 1 1"))
            for name in rotations.BUILDS:
                for data, answer in good:
                    p = subprocess.run([root / name], input=data, capture_output=True, timeout=10, check=True)
                    self.assertEqual((p.stdout, p.stderr), (answer, b""), (name, data))
                for data in bad:
                    p = subprocess.run([root / name], input=data, capture_output=True, timeout=10)
                    self.assertNotEqual(p.returncode, 0, (name, data))
                    self.assertEqual((p.stdout, p.stderr), (b"", b""), (name, data))
