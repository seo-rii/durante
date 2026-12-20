"""Compare generated subset sums with exhaustive selection of individual items."""
from itertools import combinations, product
from pathlib import Path
from shutil import which
import subprocess
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless

from . import subsetweights as sw
from collect import Invalid


N = 256
SEED = 0x4CAD88E3F590271D
ORDERS = ("dense", "sparse")
# The first two dense items weigh 63 and 1961. Their sum needs a carry.
CARRY_SEED = 2**64 - 10 * 2**53
EDGES = (
    ((1, 1, "dense", 0), 1), ((1, 65, "dense", 0), 1),
    ((1, 63, "sparse", 0), 0), ((1, 64, "sparse", 0), 1), ((1, 128, "sparse", 0), 1),
    ((2, 2023, "dense", CARRY_SEED), 2), ((2, 2024, "dense", CARRY_SEED), 3),
)
INVALID = ((0, 1, "dense", 0), (N + 1, 1, "sparse", 0), (1, 0, "sparse", 0),
           (1, 131072, "dense", 0), (1, 1, "other", 0), (1, 1, "dense", -1),
           (1, 1, "sparse", 2**64))


def explicit(n, limit, order, state):
    items = []
    for _ in range(n):
        state = (6364136223846793005 * state + 1) & 0xffffffffffffffff
        dense = state // 2**53 + 1
        items.append(dense if order == "dense" else (dense + 63) // 64 * 64)
    sums = {sum(group) for k in range(1, n + 1) for group in combinations(items, k)}
    return sum(s <= limit for s in sums)


class SubsetWeights(TestCase):
    def test_single_use_exact_words_carry_and_partial_tail(self):
        self.assertEqual(list(sw.weights(2, "dense", CARRY_SEED)), [63, 1961])
        for args, expected in EDGES:
            self.assertEqual(explicit(*args), expected, args)
            self.assertEqual(sw.solve(*args), expected, args)

    def test_all_subsets_including_duplicate_totals(self):
        for args in product((1, 5, 10), (1, 63, 64, 65, 1023, 3001, 131071), ORDERS,
                            (0, SEED, 2**64 - 1)):
            self.assertEqual(sw.solve(*args), explicit(*args), args)

    def test_invalid_parameters_and_samples(self):
        wrong_types = ((True, 1, "dense", 0), (1, 1.0, "sparse", 0), (1, 1, "dense", False))
        for args in (*INVALID, *wrong_types):
            with self.assertRaises(Invalid):
                sw.solve(*args)
        for sample in ((1023.0, "dense"), (65, "sparse"), (1023, "other")):
            with self.assertRaises(Invalid):
                sw.generate(*sample)

    def test_registered_inputs(self):
        samples = tuple(product((1023, 8191, 32767, 131071), ORDERS))
        self.assertEqual(sw.SAMPLES, samples)
        self.assertEqual(sw.METHODS, ("bytes", "packed"))
        self.assertEqual(len(set(sw.labels())), 32)
        for limit, order in samples:
            text, answer = sw.generate(limit, order)
            self.assertEqual(text, f"{N} {limit} {order} {SEED}\n".encode())
            self.assertEqual(answer, b"%d\n" % int(answer))
            bound = limit if order == "dense" else limit // 64
            self.assertTrue(0 < int(answer) <= bound)

    @skipUnless(which("g++") and which("rustc"), "GCC and Rust required")
    def test_four_registered_binaries_and_strict_input(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            plan, cases = sw.prepare(root)
            if sw.REGISTRATION is not None:
                self.assertEqual(plan, sw.STUDY.plan())
            self.assertEqual(set(cases), set(sw.labels()))
            self.assertEqual(set(sw.BUILDS), {"gcc-bytes", "gcc-packed", "rust-bytes", "rust-packed"})
            good = [sw.generate(*sample) for sample in sw.SAMPLES]
            good.append((b"0001\t064\vsparse\r\n00", b"1\n"))
            for args, expected in EDGES:
                good.append((("%d %d %s %d\n" % args).encode(), b"%d\n" % expected))
            for args in product((10,), (65, 1023, 3001, 131071), ORDERS, (SEED, 2**64 - 1)):
                good.append((("%d %d %s %d\n" % args).encode(), b"%d\n" % explicit(*args)))
            bad = [("%d %d %s %d\n" % args).encode() for args in INVALID]
            bad.extend((b"", b"1 1 dense", b"1 1 dense 1 2", b"1 1 sparse 1x", b"1 1 dense 1\0"))
            for field, value in product((0, 1, 3), (b"+1", b"-1", b"18446744073709551617")):
                tokens = [b"1", b"1", b"dense", b"1"]
                tokens[field] = value
                bad.append(b" ".join(tokens))
            for build in sw.BUILDS:
                for text, answer in good:
                    p = subprocess.run([root / build], input=text, capture_output=True, timeout=10, check=True)
                    self.assertEqual((p.stdout, p.stderr), (answer, b""), (build, text))
                for text in bad:
                    p = subprocess.run([root / build], input=text, capture_output=True, timeout=10)
                    self.assertEqual((p.returncode, p.stdout), (1, b""), (build, text))
