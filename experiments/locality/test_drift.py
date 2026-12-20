"""Check each selected robot's distance by summing its entire move history."""
from collections import defaultdict
from itertools import product
from pathlib import Path
from shutil import which
import subprocess
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless

from . import drift
from collect import Invalid


N = 786432
SEED = 0xCDF7C0936A149E25
INVALID = ((0, 64, "local", 1), (N + 1, 64, "random", 1), (1, 32, "local", 1),
           (1, 96, "random", 1), (1, 2**21, "local", 1), (1, 64, "RANDOM", 1),
           (1, 64, "other", 1), (1, 64, "local", -1), (1, 64, "random", 2**64))


def explicit(n, robots, order, seed):
    history = defaultdict(list)
    answer = 0
    for i in range(n):
        word = (seed + (i + 1) * 0x9E3779B97F4A7C15) % 2**64
        for shift, factor in ((30, 0xBF58476D1CE4E5B9), (27, 0x94D049BB133111EB)):
            word = (word ^ (word >> shift)) * factor % 2**64
        word ^= word >> 31
        robot = word // 2**44 % robots
        if order == "local":
            if i % 64 == 0:
                start = robot - robot % 64
            robot = start + robot % 64
        a, b, c, d = (word // 16**j % 16 for j in range(4))
        history[robot].append((a - b, c - d))
        answer += sum(abs(sum(axis)) for axis in zip(*history[robot]))
    return answer


class Drift(TestCase):
    def test_zero_seed_and_first_two_moves(self):
        # SplitMix64 starts with e220a8397b1dcdaf and 6e789e6aa1b965f4.
        self.assertEqual(list(drift.moves(2, 2**20, "random", 0)), [(0xe220a, 5, 1), (0x6e789, -11, -1)])
        self.assertEqual(list(drift.moves(2, 2**20, "local", 0)), [(0xe220a, 5, 1), (0xe2209, -11, -1)])
        self.assertEqual(drift.solve(2, 2**20, "local", 0), 18)

    def test_prefix_distances_before_and_after_cluster_changes(self):
        for args in product((1, 15, 63, 64, 65, 193), (64, 128, 1024), ("local", "random"), (0, SEED, 2**64 - 1)):
            self.assertEqual(drift.solve(*args), explicit(*args), args)
        self.assertEqual(drift.solve(193, 64, "local", SEED), drift.solve(193, 64, "random", SEED))

    def test_invalid_parameters_and_samples(self):
        for args in (*INVALID, (True, 64, "local", 0), (1, 64.0, "local", 0), (1, 64, "random", False)):
            with self.assertRaises(Invalid):
                drift.solve(*args)
        for sample in ((1024.0, "random"), (64, "local"), (16384, "other")):
            with self.assertRaises(Invalid):
                drift.generate(*sample)

    def test_registered_inputs_and_integer_bounds(self):
        samples = tuple(product((1024, 16384, 131072, 1048576), ("local", "random")))
        self.assertEqual(drift.SAMPLES, samples)
        self.assertEqual(len(set(drift.labels())), 32)
        self.assertLess(30 * N, 2**25)
        self.assertLess(15 * N * (N + 1), 2**44)
        for robots, order in samples:
            text, answer = drift.generate(robots, order)
            self.assertEqual(text, f"{N} {robots} {order} {SEED}\n".encode())
            self.assertEqual(answer, b"%d\n" % int(answer))
            self.assertTrue(0 < int(answer) <= 15 * N * (N + 1))

    @skipUnless(which("g++") and which("rustc"), "GCC and Rust required")
    def test_four_registered_binaries_and_unsigned_input(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            plan, cases = drift.prepare(root)
            self.assertEqual(plan, drift.STUDY.plan())
            self.assertEqual(set(cases), set(drift.labels()))
            self.assertEqual(set(drift.BUILDS),
                             {"gcc-cartesian", "gcc-diagonal", "rust-cartesian", "rust-diagonal"})
            good = [drift.generate(*sample) for sample in drift.SAMPLES]
            good.append((b"0002\t1048576\vlocal\r\n00", b"18\n"))
            for args in product((63, 193), (64, 256), ("local", "random"), (1, 2**64 - 1)):
                good.append((("%d %d %s %d\n" % args).encode(), b"%d\n" % explicit(*args)))
            bad = [("%d %d %s %d\n" % args).encode() for args in INVALID]
            bad.extend((b"", b"1 64 local", b"1 64 random 1 2", b"1 64 local 1x", b"1 64 local 1\0"))
            for field, value in product((0, 1, 3), (b"+64", b"-64", b"18446744073709551680")):
                tokens = [b"1", b"64", b"random", b"0"]
                tokens[field] = value
                bad.append(b" ".join(tokens))
            for build in drift.BUILDS:
                for text, answer in good:
                    p = subprocess.run([root / build], input=text, capture_output=True, timeout=10, check=True)
                    self.assertEqual((p.stdout, p.stderr), (answer, b""), (build, text))
                for text in bad:
                    p = subprocess.run([root / build], input=text, capture_output=True, timeout=10)
                    self.assertEqual((p.returncode, p.stdout), (1, b""), (build, text))
