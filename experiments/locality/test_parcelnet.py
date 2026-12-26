"""Check depot balances against cancellation of two multisets of depot IDs."""
from collections import Counter
from hashlib import sha256
from itertools import product
from pathlib import Path
from shutil import which
import subprocess
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless

from . import parcelnet
from collect import Invalid


N = 2097152
SEED = 0x5D1E8A7914C36FB2
ORDERS = ("global", "local")
INVALID = ((0, "global", 0), (N + 1, "local", 0), (1, "other", 1),
           (1, "global", -1), (1, "local", 2**64))


def generated(n, order, seed):
    def draw(bound):
        nonlocal seed
        seed = (6364136223846793005 * seed + 1442695040888963407) % 2**64
        return seed // 2**32 * bound // 2**32

    depots = [draw(1 + (n - 1) // 5) for _ in range(n)]
    origins, destinations = [], []
    for i in range(n):
        start = i - i % 2048 if order == "local" else 0
        end = min(n, start + 2048) if order == "local" else n
        origins.append(start + draw(end - start))
        destinations.append(start + draw(end - start))
    return depots, origins, destinations


def surplus(depots, origins, destinations):
    received = Counter(depots[key] for key in destinations)
    sent = Counter(depots[key] for key in origins)
    return sum((received - sent).values())


class ParcelNet(TestCase):
    def test_within_depot_cancellation_and_repeated_shipments(self):
        self.assertEqual(parcelnet.unbalanced([0, 0, 1], [0, 1, 2], [1, 2, 0]), 0)
        self.assertEqual(parcelnet.unbalanced([0, 0, 1], [0, 0, 1], [2, 2, 2]), 3)
        for n in range(1, 4):
            for depots in product(range(3), repeat=n):
                for endpoints in product(range(n), repeat=2 * n):
                    args = depots, endpoints[:n], endpoints[n:]
                    self.assertEqual(parcelnet.unbalanced(*args), surplus(*args), args)

    def test_draw_order_and_partial_blocks(self):
        sizes = (1, 2, 4, 5, 6, 10, 11, 17, 2047, 2048, 2049, 2061, 4096, 4097)
        for args in product(sizes, ORDERS, (0, SEED, 2**64 - 1)):
            expected = generated(*args)
            self.assertEqual(tuple(map(list, parcelnet.stream(*args))), expected, args)
            self.assertEqual(parcelnet.solve(*args), surplus(*expected), args)

    def test_local_shipments_still_cancel_across_blocks(self):
        depots, origins, destinations = parcelnet.stream(4097, "local", SEED)
        same, other, _ = parcelnet.stream(4097, "global", SEED)
        self.assertEqual(depots, same)
        self.assertNotEqual(origins, other)
        for stations in (origins, destinations):
            self.assertTrue(all(i // 2048 == station // 2048 for i, station in enumerate(stations)))
            self.assertEqual(stations[-1], 4096)
        separate = sum(surplus(depots, origins[i:i + 2048], destinations[i:i + 2048])
                       for i in range(0, 4097, 2048))
        self.assertLess(parcelnet.unbalanced(depots, origins, destinations), separate)

    def test_invalid_parameters_and_samples(self):
        for args in (*INVALID, (True, "local", 0), (1.0, "global", 1), (1, "local", False)):
            with self.assertRaises(Invalid):
                parcelnet.solve(*args)
        for sample in ((16384.0, "global"), (2048, "local"), (16384, "other")):
            with self.assertRaises(Invalid):
                parcelnet.generate(*sample)

    def test_registered_inputs(self):
        samples = tuple(product((16384, 131072, 524288, N), ORDERS))
        self.assertEqual(parcelnet.SAMPLES, samples)
        self.assertEqual(parcelnet.METHODS, ("direct", "station"))
        self.assertEqual(len(set(parcelnet.labels())), 32)
        plan = parcelnet.STUDY.plan()
        self.assertEqual((plan["seed"], plan["depot_divisor"], plan["block"]), (SEED, 5, 2048))
        self.assertEqual(set(plan["samples"]), {f"{n}/{o}" for n, o in samples})
        for n, order in samples:
            text, answer = parcelnet.generate(n, order)
            self.assertEqual(text, f"{n} {order} {SEED}\n".encode())
            self.assertEqual(answer, b"%d\n" % int(answer))
            self.assertTrue(0 <= int(answer) <= n)
            self.assertEqual(plan["samples"][f"{n}/{order}"], dict(
                stdin=sha256(text).hexdigest(), stdout=sha256(answer).hexdigest(), size=len(text)))

    @skipUnless(which("g++") and which("rustc"), "GCC and Rust required")
    def test_four_registered_binaries_and_strict_input(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            plan, cases = parcelnet.prepare(root)
            self.assertEqual(plan, parcelnet.STUDY.plan())
            self.assertEqual(set(cases), set(parcelnet.labels()))
            self.assertEqual(set(parcelnet.BUILDS), {"gcc-direct", "gcc-station", "rust-direct", "rust-station"})
            good = [parcelnet.generate(*sample) for sample in parcelnet.SAMPLES]
            good.extend(((b"\t0001\vglobal\r\n00\f", b"0\n"), (b"5 local 1", b"0\n")))
            for args in product((1, 5, 6, 10, 11, 2047, 2048, 2049, 2061, 4097), ORDERS, (0, 2**64 - 1)):
                good.append((("%d %s %d\n" % args).encode(), b"%d\n" % surplus(*generated(*args))))
            bad = [("%d %s %d\n" % args).encode() for args in INVALID]
            bad.extend((b"", b"1", b"1 local", b"1 global 1 2", b"1 local 1x", b"1 global 1\0",
                        b"1 local\xc2\xa01", b"1 global \xff", b"1.0 local 0"))
            for field, value in product((0, 2), (b"+1", b"-1", b"0x1", b"18446744073709551616")):
                tokens = [b"1", b"global", b"1"]
                tokens[field] = value
                bad.append(b" ".join(tokens))
            for build in parcelnet.BUILDS:
                for text, answer in good:
                    p = subprocess.run([root / build], input=text, capture_output=True, timeout=20, check=True)
                    self.assertEqual((p.stdout, p.stderr), (answer, b""), (build, text))
                for text in bad:
                    p = subprocess.run([root / build], input=text, capture_output=True, timeout=20)
                    self.assertEqual((p.returncode, p.stdout, p.stderr), (1, b"", b""), (build, text))
