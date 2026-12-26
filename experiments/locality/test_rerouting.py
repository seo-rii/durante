"""Check the displacement oracle against explicit placement and weighted sums."""
from array import array
from hashlib import sha256
from itertools import permutations, product
from pathlib import Path
from shutil import which
import subprocess
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless

from . import rerouting
from collect import Invalid


N = 1048576
SEED = 0x6D4AB67C9EF12D83
ORDERS = ("random", "local")
INVALID = ((0, "local", 0), (1, "random", 1), (N + 1, "random", 1),
           (2, "other", 1), (2, "random", -1), (2, "local", 2**64))


def explicit(order, dest):
    placed = [0] * len(order)
    for value, key in enumerate(order, 1):
        placed[dest[key]] = value
    return sum(weight * value for weight, value in enumerate(placed, 1))


class Rerouting(TestCase):
    def test_composition_and_small_permutations(self):
        # Placed values are [1, 3, 4, 2]. Reversing the maps gives 23.
        self.assertEqual(rerouting.weighted_sum([2, 0, 3, 1], [3, 2, 0, 1]), 27)
        for n in range(2, 6):
            for order, dest in permutations(permutations(range(n)), 2):
                self.assertEqual(rerouting.weighted_sum(order, dest), explicit(order, dest))

    def test_seed_stream_and_equal_draws(self):
        order, dest = rerouting.permutations(8, "random", 0)
        self.assertEqual(list(order), [4, 6, 5, 1, 2, 3, 7, 0])
        self.assertEqual(list(dest), [4, 5, 0, 1, 6, 7, 3, 2])
        self.assertEqual(rerouting.solve(8, "random", 0), 141)
        # Both draws at size two initially yield [1, 0].
        for mode in ORDERS:
            order, dest = rerouting.permutations(2, mode, 0)
            self.assertEqual((list(order), list(dest)), ([1, 0], [0, 1]))
            self.assertEqual(rerouting.solve(2, mode, 0), 4)

    def test_partial_chunks_and_full_range(self):
        order, dest = rerouting.permutations(264, "local", SEED)
        self.assertEqual(list(order[-8:]), [256, 263, 259, 261, 262, 257, 260, 258])
        self.assertEqual(list(dest[-8:]), [261, 257, 262, 260, 256, 258, 263, 259])
        self.assertEqual(rerouting.solve(264, "local", SEED), 4907068)
        for args in product((2, 255, 256, 257, 511, 512, 513), ORDERS, (0, SEED, 2**64 - 1)):
            n, mode, seed = args
            pair = rerouting.permutations(*args)
            self.assertNotEqual(*pair)
            if n <= 256:
                self.assertEqual(pair, rerouting.permutations(n, "random", seed))
            for values in pair:
                self.assertEqual(sorted(values), list(range(n)))
                if mode == "local":
                    self.assertTrue(all(i // 256 == key // 256 for i, key in enumerate(values)))
            self.assertEqual(rerouting.solve(*args), explicit(*pair), args)

    def test_maximum_weighted_sum(self):
        # Opposite rotations cancel, so value p+1 returns to position p.
        order = array("I", range(1, N))
        order.append(0)
        dest = array("I", [N - 1])
        dest.extend(range(N - 1))
        maximum = N * (N + 1) * (2 * N + 1) // 6
        self.assertTrue(2**58 < maximum < 2**59)
        self.assertEqual(rerouting.weighted_sum(order, dest), maximum)

    def test_invalid_parameters_and_samples(self):
        wrong_types = ((True, "random", 0), (8.0, "local", 0), (2, "random", False))
        for args in (*INVALID, *wrong_types):
            with self.assertRaises(Invalid):
                rerouting.solve(*args)
        for sample in ((8192.0, "random"), (256, "local"), (8192, "other")):
            with self.assertRaises(Invalid):
                rerouting.generate(*sample)

    def test_registered_inputs(self):
        samples = tuple(product((8192, 65536, 262144, N), ORDERS))
        self.assertEqual(rerouting.SAMPLES, samples)
        self.assertEqual(rerouting.METHODS, ("fused", "inverse"))
        self.assertEqual(len(set(rerouting.labels())), 32)
        plan = rerouting.STUDY.plan()
        self.assertEqual((plan["chunk"], plan["seed"]), (256, SEED))
        self.assertEqual(set(plan["samples"]), {f"{n}/{mode}" for n, mode in samples})
        for n, mode in samples:
            text, answer = rerouting.generate(n, mode)
            self.assertEqual(text, f"{n} {mode} {SEED}\n".encode())
            self.assertEqual(answer, b"%d\n" % int(answer))
            self.assertTrue(n * (n + 1) * (n + 2) // 6 <= int(answer) <= n * (n + 1) * (2 * n + 1) // 6)
            self.assertEqual(plan["samples"][f"{n}/{mode}"], dict(
                stdin=sha256(text).hexdigest(), stdout=sha256(answer).hexdigest(), size=len(text)))

    @skipUnless(which("g++") and which("rustc"), "GCC and Rust required")
    def test_four_registered_binaries_and_strict_input(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            plan, cases = rerouting.prepare(root)
            self.assertEqual(plan, rerouting.STUDY.plan())
            self.assertEqual(set(cases), set(rerouting.labels()))
            self.assertEqual(set(rerouting.BUILDS), {"gcc-fused", "gcc-inverse", "rust-fused", "rust-inverse"})
            good = [rerouting.generate(*sample) for sample in rerouting.SAMPLES]
            good.append((b"\t0002\vlocal\r\n00\f", b"4\n"))
            for args in product((8, 256, 257, 520), ORDERS, (0, 2**64 - 1)):
                answer = explicit(*rerouting.permutations(*args))
                good.append((("%d %s %d\n" % args).encode(), b"%d\n" % answer))
            bad = [("%d %s %d\n" % args).encode() for args in INVALID]
            bad.extend((b"", b"2", b"2 random", b"2 random 1 2", b"2 local 1x", b"2 local 1\0",
                        b"2 local \xff", b"2\tlocalX\t1", b"2.0 random 0"))
            for field, value in product((0, 2), (b"+2", b"-2", b"18446744073709551618")):
                tokens = [b"2", b"random", b"1"]
                tokens[field] = value
                bad.append(b" ".join(tokens))
            for build in rerouting.BUILDS:
                for text, answer in good:
                    p = subprocess.run([root / build], input=text, capture_output=True, timeout=10, check=True)
                    self.assertEqual((p.stdout, p.stderr), (answer, b""), (build, text))
                for text in bad:
                    p = subprocess.run([root / build], input=text, capture_output=True, timeout=10)
                    self.assertEqual((p.returncode, p.stdout, p.stderr), (1, b"", b""), (build, text))
