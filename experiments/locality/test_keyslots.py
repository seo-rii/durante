"""Check distances by enumerating equal logical keys independently of the slot layout."""
from itertools import combinations, product
from pathlib import Path
from shutil import which
import subprocess
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless

from . import keyslots as keys
from collect import Invalid


N, SLOTS, SPREAD, SEED = 1048576, 524288, 2654435761, 0x3AF17D69
MAX_U32 = 2**32 - 1
ALL_DISTANCES = N * (N - 1) * (N + 1) // 6
INVALID = ((0, 1, 1, 1, 1), (N + 1, 1, 1, 1, 1), (1, 0, 1, 1, 1), (1, 2 * SLOTS, 1, 1, 1),
           (8, 3, 2, 1, 1), (8, 4, 3, 1, 1), (8, 2, 4, 1, 1), (8, 2, 0, 1, 1),
           (8, 2, 1, 0, 1), (8, 2, 1, 2, 1), (8, 2, 1, -1, 1), (8, 2, 1, 1, 0))


def brute_force(n, active, seed):
    # An odd multiplier permutes the slots, preserving equality of logical keys.
    sequence = []
    for _ in range(n):
        for shift in (13, -17, 5):
            seed ^= seed << shift if shift > 0 else seed >> -shift
            seed %= 2**32
        sequence.append(seed // 8192 % active)
    return sum(j - i for i, j in combinations(range(n), 2) if sequence[i] == sequence[j])


class KeySlots(TestCase):
    def test_distances_for_all_pairs_on_small_inputs(self):
        for n, slots, seed in product((1, 2, 9, 37), (1, 4, 32), (1, SEED, MAX_U32)):
            for bit in range(slots.bit_length()):
                active = 1 << bit
                expected = brute_force(n, active, seed)
                for multiplier in (1, SPREAD, MAX_U32):
                    args = n, slots, active, multiplier, seed
                    self.assertEqual(keys.solve(*args), expected, args)

    def test_single_key_at_maximum_length(self):
        self.assertGreater(ALL_DISTANCES, MAX_U32)
        self.assertLess(ALL_DISTANCES, 2**64)
        self.assertEqual(keys.solve(N, 1, 1, MAX_U32, 1), ALL_DISTANCES)

    def test_invalid_parameters_and_samples(self):
        for args in INVALID:
            with self.assertRaises(Invalid):
                keys.solve(*args)
        for field, value in product(range(5), (True, 1.0, 2**32 + 1)):
            args = [1] * 5
            args[field] = value
            with self.assertRaises(Invalid):
                keys.solve(*args)
        for sample in ((256.0, "dense"), (128, "spread"), (4096, "other")):
            with self.assertRaises(Invalid):
                keys.generate(*sample)

    def test_registered_inputs_and_layout_invariance(self):
        sizes = (256, 4096, 32768, 131072, 524288)
        self.assertEqual(keys.SAMPLES, tuple(product(sizes, ("dense", "spread"))))
        self.assertEqual(keys.METHODS, ("packed", "split"))
        self.assertEqual(len(set(keys.labels())), 40)
        for active in sizes:
            dense, answer = keys.generate(active, "dense")
            spread, other = keys.generate(active, "spread")
            self.assertEqual(dense, f"{N} {SLOTS} {active} 0000000001 {SEED}\n".encode())
            self.assertEqual(spread, f"{N} {SLOTS} {active} {SPREAD} {SEED}\n".encode())
            self.assertEqual(answer, other)
            self.assertEqual(answer, b"%d\n" % int(answer))
            self.assertGreater(int(answer), 0)
            self.assertLessEqual(int(answer), ALL_DISTANCES)

    @skipUnless(which("g++") and which("rustc"), "GCC and Rust required")
    def test_four_registered_binaries_and_strict_unsigned_input(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            plan, programs = keys.prepare(root)
            self.assertEqual(plan, keys.STUDY.plan())
            self.assertEqual(set(programs), set(keys.labels()))
            self.assertEqual(set(keys.BUILDS), {"gcc-packed", "gcc-split", "rust-packed", "rust-split"})
            good = [keys.generate(*sample) for sample in keys.SAMPLES]
            good.append((b"0004 0002 0001 0003 0001\n", b"10\n"))
            good.append((b"1048576 1 1 4294967295 1\n", b"%d\n" % ALL_DISTANCES))
            for args in ((1, 1, 1, 1, 1), (37, 8, 4, SPREAD, MAX_U32), (127, 32, 32, MAX_U32, 1)):
                n, _, active, _, seed = args
                good.append((b"%d %d %d %d %d\n" % args, b"%d\n" % brute_force(n, active, seed)))
            bad = [b"%d %d %d %d %d\n" % args for args in INVALID]
            bad.extend((b"", b"1 1 1 1", b"1 1 1 1 1 1", b"1 1 1 1 1x", b"1 1 1 1 1\0"))
            for field, value in product(range(5), (b"+1", b"-1", b"4294967297")):
                tokens = [b"1"] * 5
                tokens[field] = value
                bad.append(b" ".join(tokens))
            for build in keys.BUILDS:
                for data, answer in good:
                    p = subprocess.run([root / build], input=data, capture_output=True, timeout=10, check=True)
                    self.assertEqual((p.stdout, p.stderr), (answer, b""), (build, data))
                for data in bad:
                    p = subprocess.run([root / build], input=data, capture_output=True, timeout=10)
                    self.assertEqual((p.returncode, p.stdout), (1, b""), (build, data))
