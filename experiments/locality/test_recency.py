"""Check interval changes against all triples in each object's history."""
from collections import defaultdict
from itertools import chain, product
from pathlib import Path
from shutil import which
import subprocess
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless

from . import recency
from collect import Invalid


N = 1048576
SEED = 0xAB35D4EA1F7396C1
ORDERS = ("uniform", "hot")
INVALID = ((0, 64, "hot", 0), (N + 1, 64, "uniform", 0),
           (1, 0, "hot", 1), (1, 32, "uniform", 1), (1, 96, "hot", 1), (1, N, "uniform", 1),
           (1, 64, "other", 1), (1, 64, "uniform", -1), (1, 64, "hot", 2**64))


def explicit(n, objects, order, state):
    history = defaultdict(list)
    for time in range(1, n + 1):
        state = (6364136223846793005 * state + 1442695040888963407) & 0xffffffffffffffff
        group, value = divmod(state // 2**42, 2**19)
        key = value % objects
        if order == "hot" and group:
            key %= objects // 64
        history[key].append(time)
    return sum(abs(a + c - 2 * b) for times in history.values()
               for a, b, c in zip(times, times[1:], times[2:]))


class Recency(TestCase):
    def test_overlapping_triples(self):
        events = [0, 1, 0, 0, 1, 1, 0, 0, 1, 1, 1]
        changes = [0, 0, 0, 1, 0, 2, 2, 2, 2, 2, 0]
        for length in range(1, len(events) + 1):
            self.assertEqual(recency.changes(2, events[:length]), sum(changes[:length]))

    def test_orders_and_history(self):
        uniform, hot = (list(recency.visits(512, 8192, order, SEED)) for order in ORDERS)
        self.assertNotEqual(uniform, hot)
        self.assertTrue(any(key >= 128 for key in hot))
        for wide, focused in zip(uniform, hot):
            self.assertTrue(0 <= wide < 8192)
            self.assertIn(focused, (wide, wide % 128))
        for args in product((1, 2, 3, 67, 1049), (64, 128, 512), ORDERS, (0, SEED, 2**64 - 1)):
            self.assertEqual(recency.solve(*args), explicit(*args), args)

    def test_total_exceeds_32_bits(self):
        # Object i is visited at 2i+1, 2i+2 and 2k+i+1.
        k = 65536
        events = chain((i for i in range(k) for _ in range(2)), range(k))
        expected = 3 * k * (k - 1) // 2
        self.assertTrue(2**32 < expected < 2**40)
        self.assertEqual(recency.changes(k, events), expected)

    def test_invalid_parameters_and_samples(self):
        wrong_types = ((True, 64, "hot", 0), (1, 64.0, "uniform", 0), (1, 64, "hot", False))
        for args in (*INVALID, *wrong_types):
            with self.assertRaises(Invalid):
                recency.solve(*args)
        for sample in ((512.0, "uniform"), (64, "hot"), (512, "other")):
            with self.assertRaises(Invalid):
                recency.generate(*sample)

    def test_registered_inputs(self):
        samples = tuple(product((512, 8192, 131072, 524288), ORDERS))
        self.assertEqual(recency.SAMPLES, samples)
        self.assertEqual(recency.METHODS, ("records", "columns"))
        self.assertEqual(len(set(recency.labels())), 32)
        for objects, order in samples:
            text, answer = recency.generate(objects, order)
            self.assertEqual(text, f"{N} {objects} {order} {SEED}\n".encode())
            self.assertEqual(answer, b"%d\n" % int(answer))
            self.assertTrue(0 < int(answer) < 2**40)

    @skipUnless(which("g++") and which("rustc"), "GCC and Rust required")
    def test_four_registered_binaries_and_strict_input(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            plan, cases = recency.prepare(root)
            self.assertEqual(plan, recency.STUDY.plan())
            self.assertEqual(set(cases), set(recency.labels()))
            self.assertEqual(set(recency.BUILDS), {"gcc-records", "gcc-columns", "rust-records", "rust-columns"})
            good = [recency.generate(*sample) for sample in recency.SAMPLES]
            good.append((b"0002\t064\vhot\r\n00", b"0\n"))
            for args in product((3, 257), (64, 512), ORDERS, (0, 2**64 - 1)):
                good.append((("%d %d %s %d\n" % args).encode(), b"%d\n" % explicit(*args)))
            bad = [("%d %d %s %d\n" % args).encode() for args in INVALID]
            bad.extend((b"", b"1 64 hot", b"1 64 hot 1 2", b"1 64 hot 1x", b"1 64 hot 1\0"))
            for field, value in product((0, 1, 3), (b"+1", b"-1", b"18446744073709551617")):
                tokens = [b"1", b"64", b"uniform", b"1"]
                tokens[field] = value
                bad.append(b" ".join(tokens))
            for build in recency.BUILDS:
                for text, answer in good:
                    p = subprocess.run([root / build], input=text, capture_output=True, timeout=10, check=True)
                    self.assertEqual((p.stdout, p.stderr), (answer, b""), (build, text))
                for text in bad:
                    p = subprocess.run([root / build], input=text, capture_output=True, timeout=10)
                    self.assertEqual((p.returncode, p.stdout), (1, b""), (build, text))
