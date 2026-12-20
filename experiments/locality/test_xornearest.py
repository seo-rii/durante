"""Use exhaustive pairwise XOR on small dictionaries to check the independent answer generator."""
from itertools import product
from pathlib import Path
from shutil import which
import subprocess
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless

from . import xornearest as xor
from collect import Invalid


def brute_force(bits, count, varying, seed):
    values = []
    for _ in range((1 << (bits - 1)) + count):
        for amount in (13, -17, 5):
            seed ^= seed << amount if amount > 0 else seed >> -amount
            seed %= 2**32
        values.append(seed)
    keys = [k & ((1 << bits) - 1) for k in values[:-count]]
    queries = [q & ((1 << varying) - 1) for q in values[-count:]]
    distances = [min(q ^ k for k in keys) for q in queries]
    return sum(i * d for i, d in enumerate(distances, 1)), distances.count(0)


INVALID = ((1, 1, 0, 1), (20, 1, 1, 1), (7, 0, 4, 1), (8, 65537, 1, 1),
           (3, 7, -1, 1), (3, 7, 4, 1), (3, 7, 1, 0), (3, 7, 1, 2**32))


class XorNearest(TestCase):
    def test_all_query_widths_against_exhaustive_search(self):
        for bits in range(2, 11):
            for varying, seed in product(range(bits + 1), (1, xor.SEED, 2**32 - 1)):
                args = bits, 37, varying, seed
                self.assertEqual(xor.solve(*args), brute_force(*args), args)
        for args in (*INVALID, (2.0, 1, 1, 1), (2, True, 1, 1), (2, 1, False, 1)):
            with self.assertRaises(Invalid):
                xor.solve(*args)
        for sample in ((9.0, "local"), (9, "other"), (10, "global")):
            with self.assertRaises(Invalid):
                xor.generate(*sample)

    def test_fixed_queries_and_answers(self):
        expected = ((4002109463, 21522), (3332026907, 24830), (2409477480, 26741),
                    (3307843843, 25941), (3202135173, 23729), (3295481483, 25756))
        self.assertEqual(len(set(xor.labels())), 24)
        for (bits, order), pair in zip(xor.SAMPLES, expected, strict=True):
            data, answer = xor.generate(bits, order)
            self.assertEqual(data, f"{bits} 65536 {6 if order == 'local' else bits} 608135816\n".encode())
            self.assertEqual(answer, b"%d %d\n" % pair)

    @skipUnless(which("g++") and which("rustc"), "GCC and Rust required")
    def test_registered_binaries_and_invalid_input(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            plan, programs = xor.prepare(root)
            self.assertEqual(plan, xor.STUDY.plan())
            self.assertEqual(set(programs), set(xor.labels()))
            good = [xor.generate(*sample) for sample in xor.SAMPLES]
            for args in ((2, 1, 0, 7), (3, 25, 1, 1), (10, 40, 10, 2**32 - 1)):
                good.append((b"%d %d %d %d\n" % args, b"%d %d\n" % brute_force(*args)))
            bad = [b"%d %d %d %d\n" % args for args in INVALID]
            bad.extend((b"", b"4 2 1", b"4 +2 1 1", b"4 2 1 1a", b"4 2 1 1 1"))
            for name in xor.BUILDS:
                for data, answer in good:
                    p = subprocess.run([root / name], input=data, capture_output=True, timeout=10, check=True)
                    self.assertEqual((p.stdout, p.stderr), (answer, b""), (name, data))
                for data in bad:
                    p = subprocess.run([root / name], input=data, capture_output=True, timeout=10)
                    self.assertNotEqual(p.returncode, 0, (name, data))
                    self.assertEqual((p.stdout, p.stderr), (b"", b""))
