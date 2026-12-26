"""Check tier billing against itemized receipts and both compiled approaches."""
from hashlib import sha256
from itertools import product, repeat
from pathlib import Path
from shutil import which
import subprocess
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless

from . import pricebook
from collect import Invalid


N = 2_097_152
SEED = 0x5D0B41E6937AC2F1
ORDERS = ("global", "local")
INVALID = ((0, "global", 0), (N + 1, "local", 1), (1, "other", 1),
           (1, "global", -1), (1, "local", 2**64))


def generated(n, order, seed):
    def draw(bound):
        nonlocal seed
        seed = (6364136223846793005 * seed + 1442695040888963407) % 2**64
        return (seed // 2**32) * bound // 2**32

    prices = [1 + draw(1_000_000) for _ in range(max(1, n // 4))]
    tiers = [draw(len(prices)) for _ in range(n)]
    purchases = []
    for i in range(n):
        start = i - i % 1024 if order == "local" else 0
        end = min(start + 1024, n) if order == "local" else n
        purchases.append(start + draw(end - start))
    return prices, tiers, purchases


def receipt(prices, tiers, purchases):
    return sum(prices[tiers[sku]] for sku in purchases)


class PriceBook(TestCase):
    def test_repeated_purchases_shared_tiers_and_unused_prices(self):
        self.assertEqual(pricebook.total_cents([27, 99, 1], [1, 2, 1], [2, 0, 1, 2]), 298)
        prices = [1, 17, 1_000_000]
        for tiers in product(range(3), repeat=3):
            for purchases in product(range(3), repeat=4):
                self.assertEqual(pricebook.total_cents(prices, tiers, purchases),
                                 receipt(prices, tiers, purchases), (tiers, purchases))

    def test_largest_possible_bill(self):
        expected = N * 1_000_000
        self.assertTrue(2**40 < expected < 2**41)
        self.assertEqual(pricebook.total_cents([1_000_000], [0], repeat(0, N)), expected)

    def test_partial_blocks_and_catalog_independent_of_order(self):
        sizes = (1, 3, 4, 7, 8, 9, 15, 16, 1023, 1024, 1025, 1037, 2047, 2048, 2049)
        for args in product(sizes, ORDERS, (0, SEED, 2**64 - 1)):
            expected = generated(*args)
            self.assertEqual(tuple(map(list, pricebook.stream(*args))), expected, args)
            self.assertEqual(pricebook.solve(*args), receipt(*expected), args)
        prices, tiers, local = pricebook.stream(2049, "local", SEED)
        other_prices, other_tiers, other = pricebook.stream(2049, "global", SEED)
        self.assertEqual((prices, tiers), (other_prices, other_tiers))
        self.assertNotEqual(local, other)
        self.assertTrue(all(i // 1024 == sku // 1024 for i, sku in enumerate(local)))
        self.assertEqual(local[-1], 2048)

    def test_invalid_parameters_and_samples(self):
        for args in (*INVALID, (True, "global", 0), (1.0, "local", 0), (1, "global", False)):
            with self.assertRaises(Invalid):
                pricebook.solve(*args)
        for sample in ((16384.0, "global"), (1024, "local"), (16384, "other")):
            with self.assertRaises(Invalid):
                pricebook.generate(*sample)

    def test_registered_inputs(self):
        samples = tuple(product((16384, 131072, 524288, N), ORDERS))
        self.assertEqual(pricebook.SAMPLES, samples)
        self.assertEqual(pricebook.METHODS, ("direct", "prepriced"))
        self.assertEqual(len(set(pricebook.labels())), 32)
        plan = pricebook.STUDY.plan()
        self.assertEqual((plan["seed"], plan["tier_divisor"], plan["max_price"], plan["block"]),
                         (SEED, 4, 1_000_000, 1024))
        self.assertEqual(set(plan["samples"]), {f"{n}/{o}" for n, o in samples})
        for n, order in samples:
            text, answer = pricebook.generate(n, order)
            self.assertEqual(text, f"{n} {order} {SEED}\n".encode())
            self.assertEqual(answer, b"%d\n" % int(answer))
            self.assertTrue(2**32 < int(answer) <= n * 1_000_000)
            self.assertEqual(plan["samples"][f"{n}/{order}"], dict(
                stdin=sha256(text).hexdigest(), stdout=sha256(answer).hexdigest(), size=len(text)))

    @skipUnless(which("g++") and which("rustc"), "GCC and Rust required")
    def test_four_registered_binaries_and_strict_input(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            plan, cases = pricebook.prepare(root)
            self.assertEqual(plan, pricebook.STUDY.plan())
            self.assertEqual(set(cases), set(pricebook.labels()))
            self.assertEqual(set(pricebook.BUILDS),
                             {"gcc-direct", "gcc-prepriced", "rust-direct", "rust-prepriced"})
            good = [pricebook.generate(*sample) for sample in pricebook.SAMPLES]
            good.extend(((b"\t0001\vglobal\r\n00\f", b"78209\n"), (b"3 local 0", b"234627\n")))
            for args in product((1, 4, 7, 8, 1023, 1024, 1025, 1037, 2049), ORDERS, (0, 2**64 - 1)):
                good.append((("%d %s %d\n" % args).encode(), b"%d\n" % receipt(*generated(*args))))
            bad = [("%d %s %d\n" % args).encode() for args in INVALID]
            bad.extend((b"", b"1", b"1 local", b"1 global 1 2", b"1 local 1x", b"1 global 1\0",
                        b"1 local\xc2\xa01", b"1 global \xff", b"1.0 local 0"))
            for field, value in product((0, 2), (b"+1", b"-1", b"0x1", b"18446744073709551616")):
                tokens = [b"1", b"global", b"1"]
                tokens[field] = value
                bad.append(b" ".join(tokens))
            for build in pricebook.BUILDS:
                for text, answer in good:
                    p = subprocess.run([root / build], input=text, capture_output=True, timeout=20, check=True)
                    self.assertEqual((p.stdout, p.stderr), (answer, b""), (build, text))
                for text in bad:
                    p = subprocess.run([root / build], input=text, capture_output=True, timeout=20)
                    self.assertEqual((p.returncode, p.stdout, p.stderr), (1, b"", b""), (build, text))
