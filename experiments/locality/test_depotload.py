"""Compare peak delivery loads with itemized invoices and both compiled approaches."""
from collections import Counter
from hashlib import sha256
from itertools import cycle, product, repeat
from pathlib import Path
from shutil import which
import subprocess
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless

from . import depotload
from collect import Invalid


N = 2_097_152
SEED = 0xB2F50D9674113A8B
ORDERS = ("global", "local")
INVALID = ((0, "global", 0), (N + 1, "local", 1), (1, "other", 1),
           (1, "global", -1), (1, "local", 2**64))


def generated(n, order, seed):
    def draw(bound):
        nonlocal seed
        seed = (6364136223846793005 * seed + 1442695040888963407) % 2**64
        return (seed // 2**32) * bound // 2**32

    count = max(1, n // 6)
    depots = [draw(count) for _ in range(n)]
    sites = []
    for i in range(n):
        start = i - i % 4096 if order == "local" else 0
        end = min(start + 4096, n) if order == "local" else n
        length = end - start
        if i % 3 == 2:
            length = max(1, length // 16)
        sites.append(start + draw(length))
    return count, depots, sites


def invoice(count, depots, sites):
    by_site = Counter()
    for site, weight in zip(sites, cycle(range(1, 17))):
        by_site[site] += weight
    by_depot = Counter()
    for site, weight in by_site.items():
        by_depot[depots[site]] += weight
    winner = min(by_depot, key=lambda i: (-by_depot[i], i))
    return by_depot[winner] * count + winner


class DepotLoad(TestCase):
    def test_ties_repeated_sites_and_shared_depots(self):
        # Depot loads are 33, 53 and 53 for this generated input.
        self.assertEqual(depotload.solve(18, "global", 193), 53 * 3 + 1)
        for depots in product(range(3), repeat=3):
            for sites in product(range(3), repeat=4):
                self.assertEqual(depotload.peak_load(3, depots, sites), invoice(3, depots, sites))

    def test_largest_possible_load_and_highest_depot(self):
        count = N // 6
        peak = (N // 16) * sum(range(1, 17))
        answer = depotload.peak_load(count, [count - 1], repeat(0, N))
        self.assertEqual(divmod(answer, count), (17_825_792, count - 1))
        self.assertEqual(answer, (peak + 1) * count - 1)
        self.assertTrue(2**42 < answer < 2**44)

    def test_hot_deliveries_cross_block_boundaries(self):
        sizes = (1, 5, 6, 11, 12, 15, 16, 17, 31, 32, 4095, 4096, 4097, 4173, 8193)
        for args in product(sizes, ORDERS, (0, SEED, 2**64 - 1)):
            expected = generated(*args)
            count, depots, sites = depotload.stream(*args)
            self.assertEqual((count, list(depots), list(sites)), expected, args)
            self.assertEqual(depotload.solve(*args), invoice(*expected), args)
        _, depots, local = depotload.stream(8193, "local", SEED)
        _, others, wide = depotload.stream(8193, "global", SEED)
        self.assertEqual(depots, others)
        self.assertNotEqual(local, wide)
        self.assertTrue(all(i // 4096 == site // 4096 for i, site in enumerate(local)))
        self.assertTrue(all(site % 4096 < 256 for site in local[2::3]))
        self.assertEqual(local[-1], 8192)

    def test_invalid_parameters_and_samples(self):
        for args in (*INVALID, (True, "global", 0), (1.0, "local", 0), (1, "global", False)):
            with self.assertRaises(Invalid):
                depotload.solve(*args)
        for sample in ((16384.0, "global"), (4096, "local"), (16384, "other")):
            with self.assertRaises(Invalid):
                depotload.generate(*sample)

    def test_registered_inputs(self):
        samples = tuple(product((16384, 131072, 524288, N), ORDERS))
        self.assertEqual(depotload.SAMPLES, samples)
        self.assertEqual(depotload.METHODS, ("direct", "grouped"))
        self.assertEqual(len(set(depotload.labels())), 32)
        plan = depotload.STUDY.plan()
        self.assertEqual((plan["seed"], plan["depot_divisor"], plan["weight_period"],
                          plan["hot_period"], plan["hot_divisor"], plan["block"]),
                         (SEED, 6, 16, 3, 16, 4096))
        self.assertEqual(set(plan["samples"]), {f"{n}/{o}" for n, o in samples})
        for n, order in samples:
            text, answer = depotload.generate(n, order)
            self.assertEqual(text, f"{n} {order} {SEED}\n".encode())
            self.assertEqual(answer, b"%d\n" % int(answer))
            peak, _ = divmod(int(answer), n // 6)
            self.assertTrue(0 < peak <= n // 16 * 136)
            self.assertEqual(plan["samples"][f"{n}/{order}"], dict(
                stdin=sha256(text).hexdigest(), stdout=sha256(answer).hexdigest(), size=len(text)))

    @skipUnless(which("g++") and which("rustc"), "GCC and Rust required")
    def test_four_registered_binaries_and_strict_input(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            plan, cases = depotload.prepare(root)
            self.assertEqual(plan, depotload.STUDY.plan())
            self.assertEqual(set(cases), set(depotload.labels()))
            self.assertEqual(set(depotload.BUILDS),
                             {"gcc-direct", "gcc-grouped", "rust-direct", "rust-grouped"})
            good = [depotload.generate(*sample) for sample in depotload.SAMPLES]
            good.extend(((b"\t0001\vglobal\r\n00\f", b"1\n"), (b"18 local 193", b"160\n")))
            for args in product((1, 6, 12, 16, 17, 32, 4095, 4096, 4097, 4173), ORDERS, (0, 2**64 - 1)):
                good.append((("%d %s %d\n" % args).encode(), b"%d\n" % invoice(*generated(*args))))
            bad = [("%d %s %d\n" % args).encode() for args in INVALID]
            bad.extend((b"", b"1", b"1 local", b"1 global 1 2", b"1 local 1x", b"1 global 1\0",
                        b"1 local\xc2\xa01", b"1 global \xff", b"1.0 local 0"))
            for field, value in product((0, 2), (b"+1", b"-1", b"0x1", b"18446744073709551616")):
                tokens = [b"1", b"global", b"1"]
                tokens[field] = value
                bad.append(b" ".join(tokens))
            for build in depotload.BUILDS:
                for text, answer in good:
                    p = subprocess.run([root / build], input=text, capture_output=True, timeout=20, check=True)
                    self.assertEqual((p.stdout, p.stderr), (answer, b""), (build, text))
                for text in bad:
                    p = subprocess.run([root / build], input=text, capture_output=True, timeout=20)
                    self.assertEqual((p.returncode, p.stdout, p.stderr), (1, b"", b""), (build, text))
