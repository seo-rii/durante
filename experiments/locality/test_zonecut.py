"""Check endpoint walks against explicit zone pairs and both compiled methods."""
from hashlib import sha256
from itertools import pairwise, product
from pathlib import Path
from shutil import which
import subprocess
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless

from . import zonecut
from collect import Invalid


N = 2_097_152
SEED = 0xA7681C5D4E27B903
ORDERS = ("global", "local")
INVALID = ((0, "global", 0), (N + 1, "local", 1), (1, "other", 1),
           (1, "global", -1), (1, "local", 2**64))


def generated(n, order, seed):
    def draw(bound):
        nonlocal seed
        seed = (6364136223846793005 * seed + 1442695040888963407) % 2**64
        return (seed // 2**32) * bound // 2**32

    zones = [draw(4) for _ in range(0, n, 3)]
    devices = [draw(len(zones)) for _ in range(n)]
    visits = [draw(n)]
    for _ in range(1, n):
        if order == "global":
            visits.append(draw(n))
            continue
        width = min(n, 257)
        v = visits[-1] - width // 2 + draw(width)
        if v < 0:
            v += n
        elif v >= n:
            v -= n
        visits.append(v)
    return zones, devices, visits


def crossings(zones, devices, visits):
    by_endpoint = [zones[d] for d in devices]
    return sum(by_endpoint[a] != by_endpoint[b] for a, b in pairwise(visits))


class ZoneCut(TestCase):
    def test_single_visit_repeated_endpoints_and_shared_zones(self):
        self.assertEqual(zonecut.changes([3], [0], [0]), 0)
        self.assertEqual(zonecut.changes([0, 1], [0, 1], [0, 1, 0, 1]), 3)
        self.assertEqual(zonecut.changes([1, 1, 2], [2, 1, 0, 1], [0, 0, 3, 2, 0, 1]), 3)
        zones = [0, 3, 0]
        for devices in product(range(3), repeat=3):
            for visits in product(range(3), repeat=4):
                self.assertEqual(zonecut.changes(zones, devices, visits), crossings(zones, devices, visits))

    def test_device_rounding_even_windows_and_seed_limits(self):
        sizes = (1, 2, 3, 4, 5, 6, 7, 19, 23, 255, 256, 257, 258, 259, 1025)
        for args in product(sizes, ORDERS, (0, 1, SEED, 2**64 - 1)):
            expected = generated(*args)
            self.assertEqual(tuple(map(list, zonecut.stream(*args))), expected, args)
            self.assertEqual(zonecut.solve(*args), crossings(*expected), args)

    def test_ring_wraps_both_ways_and_preserves_mapping(self):
        n = 1025
        zones, devices, local = zonecut.stream(n, "local", SEED)
        others, links, wide = zonecut.stream(n, "global", SEED)
        self.assertEqual((zones, devices, local[0]), (others, links, wide[0]))
        self.assertNotEqual(local, wide)
        moves = [b - a for a, b in pairwise(local)]
        self.assertIn(0, moves)
        self.assertTrue(min(moves) < -128 and max(moves) > 128)
        self.assertTrue(all(min(abs(delta), n - abs(delta)) <= 128 for delta in moves))
        self.assertTrue(any(128 < abs(b - a) < n - 128 for a, b in pairwise(wide)))

    def test_invalid_parameters_and_samples(self):
        for args in (*INVALID, (True, "global", 0), (1.0, "local", 0), (1, "global", False)):
            with self.assertRaises(Invalid):
                zonecut.solve(*args)
        for sample in ((16384.0, "global"), (257, "local"), (16384, "other")):
            with self.assertRaises(Invalid):
                zonecut.generate(*sample)

    def test_registered_inputs(self):
        samples = tuple(product((16384, 131072, 524288, N), ORDERS))
        self.assertEqual(zonecut.SAMPLES, samples)
        self.assertEqual(zonecut.METHODS, ("direct", "mapped"))
        self.assertEqual(len(set(zonecut.labels())), 32)
        plan = zonecut.STUDY.plan()
        self.assertEqual((plan["seed"], plan["device_divisor"], plan["zones"], plan["window"]),
                         (SEED, 3, 4, 257))
        self.assertEqual(set(plan["samples"]), {f"{n}/{o}" for n, o in samples})
        for n, order in samples:
            text, answer = zonecut.generate(n, order)
            self.assertEqual(text, f"{n} {order} {SEED}\n".encode())
            self.assertEqual(answer, b"%d\n" % int(answer))
            self.assertTrue(0 <= int(answer) < n)
            self.assertEqual(plan["samples"][f"{n}/{order}"], dict(
                stdin=sha256(text).hexdigest(), stdout=sha256(answer).hexdigest(), size=len(text)))

    @skipUnless(which("g++") and which("rustc"), "GCC and Rust required")
    def test_four_registered_binaries_and_strict_input(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            plan, cases = zonecut.prepare(root)
            self.assertEqual(plan, zonecut.STUDY.plan())
            self.assertEqual(set(cases), set(zonecut.labels()))
            self.assertEqual(set(zonecut.BUILDS), {"gcc-direct", "gcc-mapped", "rust-direct", "rust-mapped"})
            good = [zonecut.generate(*sample) for sample in zonecut.SAMPLES]
            good.extend(((b"\t0019\vlocal\r\n01\f", b"8\n"), (b"23 global 0", b"14\n")))
            for args in product((1, 2, 3, 4, 255, 256, 257, 258, 1025), ORDERS, (0, 2**64 - 1)):
                good.append((("%d %s %d\n" % args).encode(), b"%d\n" % crossings(*generated(*args))))
            bad = [("%d %s %d\n" % args).encode() for args in INVALID]
            bad.extend((b"", b"1", b"1 local", b"1 global 1 2", b"1 local 1x", b"1 global 1\0",
                        b"1 local\xc2\xa01", b"1 global \xff", b"1.0 local 0"))
            for field, value in product((0, 2), (b"+1", b"-1", b"0x1", b"18446744073709551616")):
                tokens = [b"1", b"global", b"1"]
                tokens[field] = value
                bad.append(b" ".join(tokens))
            for build in zonecut.BUILDS:
                for text, answer in good:
                    p = subprocess.run([root / build], input=text, capture_output=True, timeout=20, check=True)
                    self.assertEqual((p.stdout, p.stderr), (answer, b""), (build, text))
                for text in bad:
                    p = subprocess.run([root / build], input=text, capture_output=True, timeout=20)
                    self.assertEqual((p.returncode, p.stdout, p.stderr), (1, b"", b""), (build, text))
