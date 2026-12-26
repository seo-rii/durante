"""Cross-check the deletion-rank oracle by erasing points from a sorted list."""
from hashlib import sha256
from itertools import permutations, product
from pathlib import Path
from shutil import which
import subprocess
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless

from . import unlinking
from collect import Invalid


N = 1048576
SEED = 0x9E1D6248AF73CB05
ORDERS = ("random", "local")
INVALID = ((0, "local", 0), (N + 1, "random", 1), (1, "other", 1),
           (1, "random", -1), (1, "local", 2**64))


def explicit(points):
    remaining = list(range(len(points) + 2))
    total = 0
    for x in points:
        i = remaining.index(x)
        total += remaining[i + 1] - remaining[i - 1]
        remaining.pop(i)
    return total


class Unlinking(TestCase):
    def test_all_small_orders(self):
        for n in range(1, 8):
            for points in permutations(range(1, n + 1)):
                self.assertEqual(unlinking.distance_sum(points), explicit(points), points)

    def test_shuffle_and_partial_chunk(self):
        self.assertEqual(list(unlinking.permutation(8, "random", 0)), [5, 7, 6, 2, 3, 4, 8, 1])
        # The generator continues across chunk boundaries.
        local = unlinking.permutation(264, "local", SEED)
        self.assertEqual(local[:256], unlinking.permutation(256, "random", SEED))
        self.assertEqual(list(local[-8:]), [257, 263, 260, 259, 261, 262, 258, 264])
        self.assertNotEqual(local, unlinking.permutation(264, "random", SEED))
        for args in product((1, 2, 255, 256, 257, 513), ORDERS, (0, SEED, 2**64 - 1)):
            n, order, _ = args
            points = unlinking.permutation(*args)
            self.assertEqual(sorted(points), list(range(1, n + 1)))
            if order == "local":
                self.assertTrue(all(i // 256 == (x - 1) // 256 for i, x in enumerate(points)))
            self.assertEqual(unlinking.solve(*args), explicit(points), args)

    def test_removing_from_either_end_exceeds_32_bits(self):
        n = 131072
        expected = n * (n + 3) // 2
        self.assertGreater(expected, 2**32)
        for points in (range(1, n + 1), range(n, 0, -1)):
            self.assertEqual(unlinking.distance_sum(points), expected)

    def test_invalid_parameters_and_samples(self):
        wrong_types = ((True, "random", 0), (8.0, "local", 1), (1, "random", False))
        for args in (*INVALID, *wrong_types):
            with self.assertRaises(Invalid):
                unlinking.solve(*args)
        for sample in ((4096.0, "random"), (256, "local"), (4096, "other")):
            with self.assertRaises(Invalid):
                unlinking.generate(*sample)

    def test_registered_inputs(self):
        samples = tuple(product((4096, 65536, 262144, N), ORDERS))
        self.assertEqual(unlinking.SAMPLES, samples)
        self.assertEqual(unlinking.METHODS, ("records", "columns"))
        self.assertEqual(len(set(unlinking.labels())), 32)
        plan = unlinking.STUDY.plan()
        self.assertEqual((plan["chunk"], plan["seed"]), (256, SEED))
        self.assertEqual(set(plan["samples"]), {f"{n}/{o}" for n, o in samples})
        for n, order in samples:
            text, answer = unlinking.generate(n, order)
            self.assertEqual(text, f"{n} {order} {SEED}\n".encode())
            self.assertEqual(answer, b"%d\n" % int(answer))
            self.assertTrue(2 * n <= int(answer) <= n * (n + 3) // 2)
            self.assertEqual(plan["samples"][f"{n}/{order}"], dict(
                stdin=sha256(text).hexdigest(), stdout=sha256(answer).hexdigest(), size=len(text)))
        self.assertGreater(int(unlinking.generate(N, "local")[1]), 2**32)

    @skipUnless(which("g++") and which("rustc"), "GCC and Rust required")
    def test_four_registered_binaries_and_strict_input(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            plan, cases = unlinking.prepare(root)
            self.assertEqual(plan, unlinking.STUDY.plan())
            self.assertEqual(set(cases), set(unlinking.labels()))
            self.assertEqual(set(unlinking.BUILDS), {"gcc-records", "gcc-columns", "rust-records", "rust-columns"})
            good = [unlinking.generate(*sample) for sample in unlinking.SAMPLES]
            good.append((b"\t0001\vlocal\r\n00\f", b"2\n"))
            for args in product((2, 257, 519), ORDERS, (0, 2**64 - 1)):
                answer = explicit(unlinking.permutation(*args))
                good.append((("%d %s %d\n" % args).encode(), b"%d\n" % answer))
            bad = [("%d %s %d\n" % args).encode() for args in INVALID]
            bad.extend((b"", b"1", b"1 random", b"1 random 1 2", b"1 local 1x", b"1 local 1\0",
                        b"1 local \xff", b"1\tlocalX\t1", b"1.0 random 0"))
            for field, value in product((0, 2), (b"+1", b"-1", b"18446744073709551617")):
                tokens = [b"1", b"random", b"1"]
                tokens[field] = value
                bad.append(b" ".join(tokens))
            for build in unlinking.BUILDS:
                for text, answer in good:
                    p = subprocess.run([root / build], input=text, capture_output=True, timeout=10, check=True)
                    self.assertEqual((p.stdout, p.stderr), (answer, b""), (build, text))
                for text in bad:
                    p = subprocess.run([root / build], input=text, capture_output=True, timeout=10)
                    self.assertEqual((p.returncode, p.stdout, p.stderr), (1, b"", b""), (build, text))
