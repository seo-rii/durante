"""Check stamp order and weighted totals against selection and suffix sums."""
from hashlib import sha256
from itertools import accumulate, permutations, product
from pathlib import Path
from shutil import which
import subprocess
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless

from . import stampmap
from collect import Invalid


N = 2_097_152
SEED = 0x6CE5F29405C8BA13
ORDERS = ("linear", "shuffled")
INVALID = ((0, "linear", 0), (N + 1, "shuffled", 1), (1, "other", 1),
           (1, "linear", -1), (1, "shuffled", 2**64))


def generated(n, order, seed):
    def draw():
        nonlocal seed
        seed = (6364136223846793005 * seed + 1442695040888963407) % 2**64
        return seed // 2**32

    codes = [draw() for _ in range(n)]
    pool = list(range(n))
    if order == "linear":
        return codes, pool
    # Pick an ID for the last open position and fill its vacant slot from the tail.
    chosen = []
    while len(pool) > 1:
        k = draw() * len(pool) // 2**32
        chosen.append(pool[k])
        pool[k] = pool[-1]
        pool.pop()
    return codes, pool + chosen[::-1]


def total(codes, ids):
    # A stamp in position p occurs in exactly p nonempty suffixes.
    suffixes = accumulate(codes[i] for i in reversed(ids))
    return sum(suffixes) & (2**64 - 1)


class StampMap(TestCase):
    def test_equal_table_and_distinct_position_weights(self):
        codes = [1817669548, 2187888307, 2784682393, 1644385741, 3416422068]
        for order, ids, answer in (("linear", [0, 1, 2, 3, 4], 38_207_146_645),
                                   ("shuffled", [3, 1, 0, 4, 2], 39_062_271_236)):
            self.assertEqual(tuple(map(list, stampmap.stream(5, order, 1))), (codes, ids))
            self.assertEqual(stampmap.solve(5, order, 1), answer)

    def test_every_record_is_used_once_and_the_draw_sequence_continues(self):
        for args in product((1, 2, 3, 5, 9, 15, 16, 17, 255, 256, 257, 1025), ORDERS, (0, 1, SEED, 2**64 - 1)):
            expected = generated(*args)
            codes, ids = stampmap.stream(*args)
            self.assertEqual((list(codes), list(ids)), expected, args)
            self.assertEqual(sorted(ids), list(range(args[0])), args)
            self.assertEqual(stampmap.solve(*args), total(*expected), args)

    def test_weighted_sum_matches_suffixes_and_wraps_at_64_bits(self):
        for codes in product((0, 1, 2**32 - 1), repeat=4):
            for ids in permutations(range(4)):
                self.assertEqual(stampmap.weighted(codes, ids), total(codes, ids))
        n = 92_682
        full = (2**32 - 1) * n * (n + 1) // 2
        self.assertTrue(2**64 < full < 2**65)
        self.assertEqual(stampmap.weighted([2**32 - 1] * n, range(n)), full - 2**64)

    def test_invalid_parameters_and_samples(self):
        for args in (*INVALID, (True, "linear", 0), (1.0, "shuffled", 0), (1, "linear", False)):
            with self.assertRaises(Invalid):
                stampmap.solve(*args)
        for sample in ((16384.0, "linear"), (17, "shuffled"), (16384, "other")):
            with self.assertRaises(Invalid):
                stampmap.generate(*sample)

    def test_registered_inputs(self):
        samples = tuple(product((16384, 131072, 524288, N), ORDERS))
        self.assertEqual(stampmap.SAMPLES, samples)
        self.assertEqual(stampmap.METHODS, ("direct", "mapped"))
        self.assertEqual(len(set(stampmap.labels())), 32)
        plan = stampmap.STUDY.plan()
        self.assertEqual(plan["seed"], SEED)
        self.assertEqual(set(plan["samples"]), {f"{n}/{o}" for n, o in samples})
        for n, order in samples:
            text, answer = stampmap.generate(n, order)
            self.assertEqual(text, f"{n} {order} {SEED}\n".encode())
            self.assertEqual(answer, b"%d\n" % int(answer))
            self.assertTrue(0 <= int(answer) < 2**64)
            self.assertEqual(plan["samples"][f"{n}/{order}"], dict(
                stdin=sha256(text).hexdigest(), stdout=sha256(answer).hexdigest(), size=len(text)))

    @skipUnless(which("g++") and which("rustc"), "GCC and Rust required")
    def test_four_registered_binaries_and_strict_input(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            plan, cases = stampmap.prepare(root)
            self.assertEqual(plan, stampmap.STUDY.plan())
            self.assertEqual(set(cases), set(stampmap.labels()))
            self.assertEqual(set(stampmap.BUILDS), {"gcc-direct", "gcc-mapped", "rust-direct", "rust-mapped"})
            good = [stampmap.generate(*sample) for sample in stampmap.SAMPLES]
            good.extend(((b"\t0019\vshuffled\r\n01\f", b"413597243531\n"), (b"23 linear 0", b"604613622840\n")))
            good.extend(((b"1 shuffled 0", b"335903614\n"), (b"5 linear 1", b"38207146645\n")))
            for args in product((1, 2, 3, 5, 31, 32, 33, 257), ORDERS, (0, 2**64 - 1)):
                good.append((("%d %s %d\n" % args).encode(), b"%d\n" % total(*generated(*args))))
            bad = [("%d %s %d\n" % args).encode() for args in INVALID]
            bad.extend((b"", b"1", b"1 shuffled", b"1 linear 1 2", b"1 shuffled 1x", b"1 linear 1\0",
                        b"1 shuffled\xc2\xa01", b"1 linear \xff", b"1.0 shuffled 0"))
            for field, value in product((0, 2), (b"+1", b"-1", b"0x1", b"18446744073709551616")):
                tokens = [b"1", b"linear", b"1"]
                tokens[field] = value
                bad.append(b" ".join(tokens))
            for build in stampmap.BUILDS:
                for text, answer in good:
                    p = subprocess.run([root / build], input=text, capture_output=True, timeout=20, check=True)
                    self.assertEqual((p.stdout, p.stderr), (answer, b""), (build, text))
                for text in bad:
                    p = subprocess.run([root / build], input=text, capture_output=True, timeout=20)
                    self.assertEqual((p.returncode, p.stdout, p.stderr), (1, b"", b""), (build, text))
