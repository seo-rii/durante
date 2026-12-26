"""Check that each probe matches only the events in its own batch."""
from hashlib import sha256
from itertools import product
from pathlib import Path
from shutil import which
import subprocess
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless

from . import batchjoin
from collect import Invalid


N = 2097152
SEED = 0xB651DC370197CE45
ORDERS = ("uniform", "block")
INVALID = ((0, "uniform", 0), (N + 1, "block", 0), (1, "other", 0),
           (1, "uniform", -1), (1, "block", 2**64))


def generated(n, order, seed):
    def draw(bound):
        nonlocal seed
        seed = (6364136223846793005 * seed + 1442695040888963407) % 2**64
        return (seed // 2**32) * bound // 2**32

    groups = max(1, n // 3)
    categories = [draw(groups) for _ in range(n)]
    keys = []
    for i in range(n):
        offset = i - i % 8192 if order == "block" else 0
        stop = min(n, offset + 8192) if order == "block" else n
        keys.append(offset + draw(stop - offset))
    probes = [[draw(groups) for _ in range(256)] for _ in range((n + 8191) // 8192)]
    return categories, keys, probes


def explicit(categories, keys, probes):
    events = [categories[key] for key in keys]
    total = 0
    for b, batch in enumerate(probes):
        eligible = events[8192 * b:8192 * (b + 1)]
        total += sum(i for i, target in enumerate(batch, 256 * b + 1) if target in eligible)
    return total


class BatchJoin(TestCase):
    def test_repeated_matches_and_stale_categories(self):
        # Only 7 occurs in the full batch, then only 9 in the one-event tail.
        categories = [7, 9, 7]
        keys = [0, 2] * 4096 + [1]
        probes = [[9, 7, 7] + [9] * 253, [7, 9] + [7] * 254]
        self.assertEqual(batchjoin.weighted_matches(categories, keys, probes), 2 + 3 + 258)
        self.assertEqual(batchjoin.solve(1, "block", 0), 32896)

    def test_draw_order_and_partial_batches(self):
        sizes = (1, 2, 3, 5, 6, 8191, 8192, 8193, 16387)
        for args in product(sizes, ORDERS, (0, SEED, 2**64 - 1)):
            expected = generated(*args)
            categories, keys, probes = batchjoin.stream(*args)
            self.assertEqual((list(categories), list(keys), probes), expected, args)
            self.assertEqual(batchjoin.solve(*args), explicit(*expected), args)
        groups, uniform, probes = batchjoin.stream(16385, "uniform", SEED)
        other, blocked, same = batchjoin.stream(16385, "block", SEED)
        self.assertEqual((groups, probes), (other, same))
        self.assertNotEqual(uniform, blocked)
        self.assertTrue(all(i // 8192 == key // 8192 for i, key in enumerate(blocked)))
        self.assertEqual(blocked[-1], 16384)

    def test_maximum_weighted_sum_exceeds_signed_32_bits(self):
        probes = [[0] * 256] * 256
        expected = 65536 * 65537 // 2
        self.assertGreater(expected, 2**31 - 1)
        self.assertEqual(batchjoin.weighted_matches([0], bytes(N), probes), expected)

    def test_invalid_parameters_and_samples(self):
        for args in (*INVALID, (True, "uniform", 0), (1.0, "block", 0), (1, "uniform", False)):
            with self.assertRaises(Invalid):
                batchjoin.solve(*args)
        for sample in ((16384.0, "uniform"), (8192, "block"), (16384, "other")):
            with self.assertRaises(Invalid):
                batchjoin.generate(*sample)

    def test_registered_inputs(self):
        samples = tuple(product((16384, 131072, 524288, N), ORDERS))
        self.assertEqual(batchjoin.SAMPLES, samples)
        self.assertEqual(batchjoin.METHODS, ("direct", "mapped"))
        self.assertEqual(len(set(batchjoin.labels())), 32)
        plan = batchjoin.STUDY.plan()
        self.assertEqual((plan["seed"], plan["category_divisor"], plan["batch"], plan["probes"]),
                         (SEED, 3, 8192, 256))
        self.assertEqual(set(plan["samples"]), {f"{n}/{o}" for n, o in samples})
        for n, order in samples:
            text, answer = batchjoin.generate(n, order)
            self.assertEqual(text, f"{n} {order} {SEED}\n".encode())
            self.assertEqual(answer, b"%d\n" % int(answer))
            count = 256 * ((n + 8191) // 8192)
            self.assertTrue(0 <= int(answer) <= count * (count + 1) // 2)
            self.assertEqual(plan["samples"][f"{n}/{order}"], dict(
                stdin=sha256(text).hexdigest(), stdout=sha256(answer).hexdigest(), size=len(text)))

    @skipUnless(which("g++") and which("rustc"), "GCC and Rust required")
    def test_four_registered_binaries_and_strict_input(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            plan, cases = batchjoin.prepare(root)
            self.assertEqual(plan, batchjoin.STUDY.plan())
            self.assertEqual(set(cases), set(batchjoin.labels()))
            self.assertEqual(set(batchjoin.BUILDS), {"gcc-direct", "gcc-mapped", "rust-direct", "rust-mapped"})
            good = [batchjoin.generate(*sample) for sample in batchjoin.SAMPLES]
            good.extend(((b"\t0001\vblock\r\n00\f", b"32896\n"), (b"1 uniform 0", b"32896\n")))
            for args in product((6, 8191, 8192, 8193, 16387), ORDERS, (0, 2**64 - 1)):
                good.append((("%d %s %d\n" % args).encode(), b"%d\n" % explicit(*generated(*args))))
            bad = [("%d %s %d\n" % args).encode() for args in INVALID]
            bad.extend((b"", b"1", b"1 uniform", b"1 block 1 2", b"1 uniform 1x", b"1 block 1\0",
                        b"1 uniform\xc2\xa01", b"1 block \xff", b"1.0 uniform 0"))
            for field, value in product((0, 2), (b"+1", b"-1", b"0x1", b"18446744073709551616")):
                tokens = [b"1", b"uniform", b"1"]
                tokens[field] = value
                bad.append(b" ".join(tokens))
            for build in batchjoin.BUILDS:
                for text, answer in good:
                    p = subprocess.run([root / build], input=text, capture_output=True, timeout=20, check=True)
                    self.assertEqual((p.stdout, p.stderr), (answer, b""), (build, text))
                for text in bad:
                    p = subprocess.run([root / build], input=text, capture_output=True, timeout=20)
                    self.assertEqual((p.returncode, p.stdout, p.stderr), (1, b"", b""), (build, text))
