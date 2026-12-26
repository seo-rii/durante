"""Check the reverse scan against an explicit history for each owner."""
from array import array
from hashlib import sha256
from itertools import product
from pathlib import Path
from shutil import which
import subprocess
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless

from . import lastowner
from collect import Invalid


N = 2097152
SEED = 0xBC8927DE41F605A3
ORDERS = ("uniform", "popular")
INVALID = ((0, "popular", 0), (N + 1, "uniform", 1), (1, "other", 1),
           (1, "uniform", -1), (1, "popular", 2**64))


def generated(n, order, seed):
    period = [n] if order == "uniform" else [max(1, n // 256)] * 15 + [n]
    bounds = [max(1, n // 8)] * n + [period[i % len(period)] for i in range(n)]
    draws = []
    for bound in bounds:
        seed = (6364136223846793005 * seed + 1442695040888963407) % 2**64
        draws.append((seed // 2**32) * bound // 2**32)
    return draws[:n], draws[n:]


def explicit(owners, events):
    history = [[] for _ in range(max(owners) + 1)]
    for position, key in enumerate(events, 1):
        history[owners[key]].append(position)
    return sum(weight * times[-1] for weight, times in enumerate(history, 1) if times)


class LastOwner(TestCase):
    def test_repeated_keys_shared_owners_and_absences(self):
        # Owner 0 ends at 4 and owner 1 ends at 5. Owners 2 and 3 never appear.
        self.assertEqual(lastowner.weighted_last([1, 0, 1, 2, 3], [1, 2, 0, 1, 2]), 14)
        for n in range(1, 5):
            for owners in product(range(min(n, 3)), repeat=n):
                for events in product(range(n), repeat=n):
                    self.assertEqual(lastowner.weighted_last(owners, events), explicit(owners, events),
                                     (owners, events))

    def test_draw_order_bounds_and_partial_periods(self):
        sizes = (1, 7, 8, 9, 15, 16, 17, 31, 32, 33, 255, 256, 257, 511, 512, 513)
        for args in product(sizes, ORDERS, (0, SEED, 2**64 - 1)):
            expected = generated(*args)
            owners, events = lastowner.stream(*args)
            self.assertEqual((list(owners), list(events)), expected, args)
            self.assertEqual(lastowner.solve(*args), explicit(*expected), args)
        table, uniform = lastowner.stream(1025, "uniform", SEED)
        other, popular = lastowner.stream(1025, "popular", SEED)
        self.assertEqual(table, other)
        self.assertNotEqual(uniform, popular)
        self.assertEqual(uniform[15::16], popular[15::16])
        self.assertTrue(all(key < 4 for i, key in enumerate(popular, 1) if i % 16))

    def test_maximum_size_and_wide_products(self):
        # Eight sweeps leave owner j at position 7*m + j + 1.
        m = N // 8
        owners = array("I", range(m)) * 8
        events = array("I", range(m)) * 8
        expected = 7 * m * m * (m + 1) // 2 + m * (m + 1) * (2 * m + 1) // 6
        self.assertTrue(2**55 < expected < 2**57)
        self.assertEqual(lastowner.weighted_last(owners, events), expected)

    def test_invalid_parameters_and_samples(self):
        for args in (*INVALID, (True, "uniform", 0), (1.0, "popular", 1), (1, "uniform", False)):
            with self.assertRaises(Invalid):
                lastowner.solve(*args)
        for sample in ((16384.0, "uniform"), (256, "popular"), (16384, "other")):
            with self.assertRaises(Invalid):
                lastowner.generate(*sample)

    def test_registered_inputs(self):
        samples = tuple(product((16384, 131072, 524288, N), ORDERS))
        self.assertEqual(lastowner.SAMPLES, samples)
        self.assertEqual(lastowner.METHODS, ("direct", "staged"))
        self.assertEqual(len(set(lastowner.labels())), 32)
        plan = lastowner.STUDY.plan()
        self.assertEqual((plan["seed"], plan["owner_divisor"], plan["popular_divisor"], plan["period"]),
                         (SEED, 8, 256, 16))
        self.assertEqual(set(plan["samples"]), {f"{n}/{o}" for n, o in samples})
        for n, order in samples:
            text, answer = lastowner.generate(n, order)
            self.assertEqual(text, f"{n} {order} {SEED}\n".encode())
            self.assertEqual(answer, b"%d\n" % int(answer))
            m = n // 8
            self.assertTrue(n <= int(answer) <= n * m * (m + 1) // 2)
            self.assertEqual(plan["samples"][f"{n}/{order}"], dict(
                stdin=sha256(text).hexdigest(), stdout=sha256(answer).hexdigest(), size=len(text)))

    @skipUnless(which("g++") and which("rustc"), "GCC and Rust required")
    def test_four_registered_binaries_and_strict_input(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            plan, cases = lastowner.prepare(root)
            self.assertEqual(plan, lastowner.STUDY.plan())
            self.assertEqual(set(cases), set(lastowner.labels()))
            self.assertEqual(set(lastowner.BUILDS), {"gcc-direct", "gcc-staged", "rust-direct", "rust-staged"})
            good = [lastowner.generate(*sample) for sample in lastowner.SAMPLES]
            good.append((b"\t0001\vpopular\r\n00\f", b"1\n"))
            for args in product((1, 15, 16, 17, 256, 513), ORDERS, (0, 2**64 - 1)):
                answer = explicit(*generated(*args))
                good.append((("%d %s %d\n" % args).encode(), b"%d\n" % answer))
            bad = [("%d %s %d\n" % args).encode() for args in INVALID]
            bad.extend((b"", b"1", b"1 uniform", b"1 popular 1 2", b"1 uniform 1x", b"1 popular 1\0",
                        b"1 uniform\xc2\xa01", b"1 popular \xff", b"1.0 uniform 0"))
            for field, value in product((0, 2), (b"+1", b"-1", b"0x1", b"18446744073709551617")):
                tokens = [b"1", b"uniform", b"1"]
                tokens[field] = value
                bad.append(b" ".join(tokens))
            for build in lastowner.BUILDS:
                for text, answer in good:
                    p = subprocess.run([root / build], input=text, capture_output=True, timeout=20, check=True)
                    self.assertEqual((p.stdout, p.stderr), (answer, b""), (build, text))
                for text in bad:
                    p = subprocess.run([root / build], input=text, capture_output=True, timeout=20)
                    self.assertEqual((p.returncode, p.stdout, p.stderr), (1, b"", b""), (build, text))
