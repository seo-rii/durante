"""Check the line matching oracle against every bijection on small instances."""
from itertools import permutations
from pathlib import Path
from random import Random
from shutil import which
import subprocess
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless

from . import linehaul
from collect import Invalid


def brute_force(n, span, seed):
    positions = []
    for _ in range(2 * n):
        for shift in (13, -17, 5):
            seed ^= seed << shift if shift > 0 else seed >> -shift
            seed %= 2**32
        positions.append(seed * span // 2**32)
    left, right = positions[:n], positions[n:]
    return min(sum(abs(x - y) for x, y in zip(left, assignment, strict=True))
               for assignment in permutations(right))


def small_inputs():
    yield 1, 1, 1
    yield 1, 2**21, 2**32 - 1
    yield 6, 2, 1
    rng = Random(1289)
    for n in range(1, 8):
        for span in (1, 3, 257, rng.randint(1, 2**21), 2**21):
            yield n, span, rng.randrange(1, 2**32)


INVALID = ((0, 1, 1), (262145, 1, 1), (1, 0, 1), (1, 2**21 + 1, 1),
           (1, 1, 0), (1, 1, 2**32), (-1, 2, 3), (1, -2, 3), (1, 2, -3))


class LineHaul(TestCase):
    def test_exhaustive_distance_on_small_inputs(self):
        for args in small_inputs():
            self.assertEqual(linehaul.solve(*args), brute_force(*args), args)
        self.assertEqual(linehaul.solve(262144, 1, 1), 0)
        for args in (*INVALID, (True, 1, 1), (1, 2.0, 1), (1, 1, False)):
            with self.assertRaises(Invalid):
                linehaul.solve(*args)

    def test_registered_inputs(self):
        expected = (3463, 28350162, 16247, 132251304, 26445, 218086466)
        samples = linehaul.STUDY.plan()["samples"]
        self.assertEqual(len(set(linehaul.labels())), 24)
        self.assertEqual(len({row["stdin"] for row in samples.values()}), 6)
        for (n, order), value in zip(linehaul.SAMPLES, expected, strict=True):
            data, answer = linehaul.generate(n, order)
            span = 256 if order == "narrow" else 2097152
            self.assertEqual(data, f"{n} {span} 1818774833\n".encode())
            self.assertEqual(answer, f"{value}\n".encode())
        for sample in ((4096.0, "narrow"), (0, "wide"), (32768, "other")):
            with self.assertRaises(Invalid):
                linehaul.generate(*sample)

    @skipUnless(which("g++") and which("rustc"), "GCC and Rust required")
    def test_registered_binaries_and_invalid_input(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            plan, cases = linehaul.prepare(root)
            self.assertEqual(plan, linehaul.STUDY.plan())
            self.assertEqual(set(cases), set(linehaul.labels()))
            good = [linehaul.generate(*sample) for sample in linehaul.SAMPLES]
            for args in small_inputs():
                good.append((b"%d %d %d\n" % args, b"%d\n" % brute_force(*args)))
            good.append((b"\t2\v7\r\n4294967295", b"%d\n" % brute_force(2, 7, 2**32 - 1)))
            bad = [b"%d %d %d\n" % args for args in INVALID]
            bad.extend((b"", b"1 2", b"1 +2 3", b"1 2 3 4", b"1 2 3x", b"1 2 3\0",
                        b"4294967297 1 1", b"1 4294967297 1", b"1 2 4294967297"))
            for build in linehaul.BUILDS:
                for data, answer in good:
                    p = subprocess.run([root / build], input=data, capture_output=True, timeout=10, check=True)
                    self.assertEqual((p.stdout, p.stderr), (answer, b""), (build, data))
                for data in bad:
                    p = subprocess.run([root / build], input=data, capture_output=True, timeout=10)
                    self.assertNotEqual(p.returncode, 0, (build, data))
                    self.assertEqual((p.stdout, p.stderr), (b"", b""))
