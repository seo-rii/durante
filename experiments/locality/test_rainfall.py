"""Compare rainfall totals with an explicit sum over time at each station."""
from collections import defaultdict
from itertools import pairwise, product
from pathlib import Path
from shutil import which
import subprocess
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless

from . import rainfall
from collect import Invalid


N = 1_572_864
SEED = 0x6E624EB70DAFD37D
MAX_SEED = 2**64 - 1
INVALID = ((0, 1, "cyclic", 1), (N + 1, 1, "random", 1), (1, 0, "cyclic", 1),
           (1, 1048577, "random", 1), (1, 1, "Random", 1), (1, 1, "0", 1),
           (1, 1, "cyclic", -1), (1, 1, "random", 2**64))


def explicit(n, stations, order, seed):
    observations = defaultdict(list)
    for t in range(n):
        seed = (6364136223846793005 * seed + 1442695040888963407) % 2**64
        high, low = divmod(seed, 2**32)
        station = t % stations if order == "cyclic" else high * stations // 2**32
        observations[station].append((t, low // 4096))
    return sum(rate for visits in observations.values()
               for (start, rate), (stop, _) in pairwise(visits) for _ in range(start, stop))


def encode(n, stations, order, seed):
    return f"{n} {stations} {order} {seed}\n".encode()


class Rainfall(TestCase):
    def test_every_interval_on_small_inputs(self):
        for args in product(range(1, 16), range(1, 9), ("cyclic", "random"), (0, 1, SEED, MAX_SEED)):
            self.assertEqual(rainfall.solve(*args), explicit(*args), args)

    def test_only_closed_intervals_contribute_and_products_exceed_uint32(self):
        # With seed zero the first intensity is bits 12 through 31 of the increment.
        self.assertEqual(rainfall.solve(8192, 8192, "cyclic", 0), 0)
        self.assertEqual(rainfall.solve(8193, 8192, "cyclic", 0), 8192 * 0xf7678)
        self.assertLess(N * N * (2**20 - 1), 2**62)

    def test_invalid_parameters_and_samples(self):
        for args in (*INVALID, (True, 1, "cyclic", 0), (1, 1.0, "random", 0), (1, 1, "cyclic", False)):
            with self.assertRaises(Invalid):
                rainfall.solve(*args)
        for sample in ((512.0, "cyclic"), (1024, "random"), (16384, "other")):
            with self.assertRaises(Invalid):
                rainfall.generate(*sample)

    def test_registered_inputs_and_answers(self):
        samples = tuple(product((512, 16384, 262144, 1048576), ("cyclic", "random")))
        self.assertEqual(rainfall.SAMPLES, samples)
        self.assertEqual(len(set(rainfall.labels())), 32)
        for stations, order in samples:
            data, answer = rainfall.generate(stations, order)
            self.assertEqual(data, encode(N, stations, order, SEED))
            self.assertEqual(answer, b"%d\n" % int(answer))
            self.assertGreater(int(answer), 0)
            self.assertLess(int(answer), 2**62)

    @skipUnless(which("g++") and which("rustc"), "GCC and Rust required")
    def test_four_binaries_and_strict_input(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            plan, programs = rainfall.prepare(root)
            self.assertEqual(plan, rainfall.STUDY.plan())
            self.assertEqual(set(programs), set(rainfall.labels()))
            self.assertEqual(set(rainfall.BUILDS), {"gcc-packed", "gcc-split", "rust-packed", "rust-split"})
            good = [rainfall.generate(*sample) for sample in rainfall.SAMPLES]
            for args in ((1, 1, "random", 0), (31, 3, "cyclic", MAX_SEED), (79, 17, "random", MAX_SEED)):
                good.append((encode(*args), b"%d\n" % explicit(*args)))
            good.append((b"\t08193 8192\vcyclic\r\n00", b"%d\n" % (8192 * 0xf7678)))
            bad = [encode(*args) for args in INVALID]
            bad.extend((b"", b"1 1 cyclic", b"1 1 random 1 2", b"1 1 random 2x", b"1 1 cyclic 1\0",
                        b"+1 1 random 1", b"1 -1 random 1", b"1 1 cyclic +1",
                        b"4294967297 1 cyclic 1", b"1 4294967297 random 1"))
            for build in rainfall.BUILDS:
                for data, answer in good:
                    p = subprocess.run([root / build], input=data, capture_output=True, timeout=10, check=True)
                    self.assertEqual((p.stdout, p.stderr), (answer, b""), (build, data))
                for data in bad:
                    p = subprocess.run([root / build], input=data, capture_output=True, timeout=10)
                    self.assertEqual((p.returncode, p.stdout), (1, b""), (build, data))
