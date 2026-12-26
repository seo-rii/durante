"""Check the weighted visit counts against explicit two-edge walks."""
from array import array
from hashlib import sha256
from itertools import product
from pathlib import Path
from shutil import which
import subprocess
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless

from . import twostep
from collect import Invalid


N = 2097152
SEED = 0xEA4D6F2C71B38A05
ORDERS = ("global", "local")
INVALID = ((0, "global", 0), (N + 1, "local", 1), (1, "other", 1),
           (1, "global", -1), (1, "local", 2**64))


def generated(n, order, seed):
    values = []
    for i in range(2 * n):
        first, end = 0, n
        if order == "local" and i < n:
            first = (i // 1024) * 1024
            end = min(n, first + 1024)
        seed = (6364136223846793005 * seed + 1442695040888963407) % 2**64
        values.append(first + (seed // 2**32) * (end - first) // 2**32)
    return values[:n], values[n:]


def explicit(successors, starts):
    total = 0
    for start in starts:
        vertex = start
        for _ in range(2):
            vertex = successors[vertex]
        total += (vertex - start)**2
    return total


class TwoStep(TestCase):
    def test_repeated_starts_cycles_and_small_graphs(self):
        self.assertEqual(twostep.squared_displacement([1, 0], [1, 0]), 0)
        self.assertEqual(twostep.squared_displacement([1, 2, 0], [0, 0, 2]), 9)
        for n in range(1, 5):
            for graph in product(range(n), repeat=n):
                for starts in product(range(n), repeat=n):
                    self.assertEqual(twostep.squared_displacement(graph, starts),
                                     explicit(graph, starts), (graph, starts))

    def test_local_edges_partial_blocks_and_global_starts(self):
        sizes = (1, 2, 5, 1023, 1024, 1025, 1037, 2047, 2048, 2049)
        for args in product(sizes, ORDERS, (0, SEED, 2**64 - 1)):
            expected = generated(*args)
            edges, starts = twostep.stream(*args)
            self.assertEqual((list(edges), list(starts)), expected, args)
            self.assertEqual(twostep.solve(*args), explicit(*expected), args)
        local, starts = twostep.stream(2049, "local", SEED)
        other, same = twostep.stream(2049, "global", SEED)
        self.assertEqual(starts, same)
        self.assertNotEqual(local, other)
        self.assertEqual(local[-1], 2048)
        self.assertTrue(all(i // 1024 == v // 1024 for i, v in enumerate(local)))

    def test_widest_squared_distance_and_total(self):
        expected = N * (N - 1)**2
        self.assertTrue(2**62 < expected < 2**63)
        self.assertEqual(twostep.squared_displacement(array("I", [N - 1]) * N, array("I", [0]) * N),
                         expected)

    def test_invalid_parameters_and_samples(self):
        for args in (*INVALID, (True, "global", 0), (1.0, "local", 0), (1, "global", False)):
            with self.assertRaises(Invalid):
                twostep.solve(*args)
        for sample in ((16384.0, "global"), (1024, "local"), (16384, "other")):
            with self.assertRaises(Invalid):
                twostep.generate(*sample)

    def test_registered_inputs(self):
        samples = tuple(product((16384, 131072, 524288, N), ORDERS))
        self.assertEqual(twostep.SAMPLES, samples)
        self.assertEqual(twostep.METHODS, ("direct", "table"))
        self.assertEqual(len(set(twostep.labels())), 32)
        plan = twostep.STUDY.plan()
        self.assertEqual((plan["seed"], plan["block"]), (SEED, 1024))
        self.assertEqual(set(plan["samples"]), {f"{n}/{o}" for n, o in samples})
        for n, order in samples:
            text, answer = twostep.generate(n, order)
            self.assertEqual(text, f"{n} {order} {SEED}\n".encode())
            self.assertEqual(answer, b"%d\n" % int(answer))
            width = n if order == "global" else 1024
            self.assertTrue(0 <= int(answer) <= n * (width - 1)**2)
            self.assertEqual(plan["samples"][f"{n}/{order}"], dict(
                stdin=sha256(text).hexdigest(), stdout=sha256(answer).hexdigest(), size=len(text)))

    @skipUnless(which("g++") and which("rustc"), "GCC and Rust required")
    def test_four_registered_binaries_and_strict_input(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            plan, cases = twostep.prepare(root)
            self.assertEqual(plan, twostep.STUDY.plan())
            self.assertEqual(set(cases), set(twostep.labels()))
            self.assertEqual(set(twostep.BUILDS), {"gcc-direct", "gcc-table", "rust-direct", "rust-table"})
            good = [twostep.generate(*sample) for sample in twostep.SAMPLES]
            good.extend(((b"\t0001\vglobal\r\n00\f", b"0\n"), (b"1 local 0", b"0\n")))
            for args in product((3, 1023, 1024, 1025, 1037, 2049), ORDERS, (0, 2**64 - 1)):
                good.append((("%d %s %d\n" % args).encode(), b"%d\n" % explicit(*generated(*args))))
            bad = [("%d %s %d\n" % args).encode() for args in INVALID]
            bad.extend((b"", b"1", b"1 local", b"1 global 1 2", b"1 local 1x", b"1 global 1\0",
                        b"1 local\xc2\xa01", b"1 global \xff", b"1.0 local 0"))
            for field, value in product((0, 2), (b"+1", b"-1", b"0x1", b"18446744073709551616")):
                tokens = [b"1", b"global", b"1"]
                tokens[field] = value
                bad.append(b" ".join(tokens))
            for build in twostep.BUILDS:
                for text, answer in good:
                    p = subprocess.run([root / build], input=text, capture_output=True, timeout=20, check=True)
                    self.assertEqual((p.stdout, p.stderr), (answer, b""), (build, text))
                for text in bad:
                    p = subprocess.run([root / build], input=text, capture_output=True, timeout=20)
                    self.assertEqual((p.returncode, p.stdout, p.stderr), (1, b"", b""), (build, text))
