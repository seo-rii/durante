"""Check square counts independently of the solvers' three-neighbor recurrence."""
from itertools import product
from pathlib import Path
from shutil import which
import subprocess
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless

from . import solidtiles
from collect import Invalid


SEED = 0xA73F50CB629418ED
ORDERS = ("bits", "runs")
INVALID = ((0, "bits", 0), (4097, "runs", 0), (1, "other", 0),
           (1, "bits", -1), (1, "runs", 2**64))


def grid(n, order, state):
    rows = []
    for _ in range(n):
        row = []
        for column in range(n):
            if order == "bits" or column % 32 == 0:
                state = (state ^ (state * 8192)) % 2**64
                state ^= state // 128
                state = (state ^ (state * 131072)) % 2**64
            row.append(1 - state // 2**63)
        rows.append(row)
    return rows


def explicit(rows):
    n = len(rows)
    return sum(all(rows[i][j] for i in range(y, y + side) for j in range(x, x + side))
               for side in range(1, n + 1)
               for y in range(n - side + 1) for x in range(n - side + 1))


class SolidTiles(TestCase):
    def test_every_three_by_three_grid(self):
        for rows in product(range(8), repeat=3):
            cells = [[row >> j & 1 for j in range(3)] for row in rows]
            self.assertEqual(solidtiles.squares(rows), explicit(cells), rows)

    def test_seeded_grids_and_truncated_blocks(self):
        for args in product((1, 2, 3, 9, 31, 32, 33), ORDERS, (SEED, 2**64 - 1)):
            expected = grid(*args)
            masks = [sum(bit << j for j, bit in enumerate(row)) for row in expected]
            self.assertEqual(list(solidtiles.rows(*args)), masks, args)
            self.assertEqual(solidtiles.solve(*args), explicit(expected), args)

    def test_maximum_exceeds_32_bits(self):
        expected = sum(k * k for k in range(1, 4097))
        self.assertGreater(expected, 2**32)
        self.assertEqual(solidtiles.solve(4096, "runs", 0), expected)

    def test_invalid_parameters_and_samples(self):
        for args in (*INVALID, (True, "bits", 0), (1.0, "runs", 1), (1, "bits", False)):
            with self.assertRaises(Invalid):
                solidtiles.solve(*args)
        for sample in ((128.0, "bits"), (256, "runs"), (128, "other")):
            with self.assertRaises(Invalid):
                solidtiles.generate(*sample)

    def test_registered_inputs(self):
        samples = tuple(product((128, 512, 1024, 2048), ORDERS))
        self.assertEqual(solidtiles.SAMPLES, samples)
        self.assertEqual(solidtiles.METHODS, ("rolling", "table"))
        self.assertEqual(len(set(solidtiles.labels())), 32)
        for n, order in samples:
            text, answer = solidtiles.generate(n, order)
            self.assertEqual(text, f"{n} {order} {SEED}\n".encode())
            self.assertEqual(answer, b"%d\n" % int(answer))
            self.assertTrue(0 < int(answer) < n * (n + 1) * (2 * n + 1) // 6)

    @skipUnless(which("g++") and which("rustc"), "GCC and Rust required")
    def test_four_registered_binaries_and_strict_input(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            plan, cases = solidtiles.prepare(root)
            self.assertEqual(plan, solidtiles.STUDY.plan())
            self.assertEqual(set(cases), set(solidtiles.labels()))
            self.assertEqual(set(solidtiles.BUILDS), {"gcc-rolling", "gcc-table", "rust-rolling", "rust-table"})
            good = [solidtiles.generate(*sample) for sample in solidtiles.SAMPLES]
            good.extend(((b"\f0002\tbits\v00\r\n", b"5\n"), (b"4096 runs 0", b"22914881536\n")))
            for args in product((1, 7, 33), ORDERS, (SEED, 2**64 - 1)):
                good.append((("%d %s %d\n" % args).encode(), b"%d\n" % explicit(grid(*args))))
            bad = [("%d %s %d\n" % args).encode() for args in INVALID]
            bad.extend((b"", b"1 bits", b"1 bits 1 2", b"1 bits 1x", b"1 runs 1\0",
                        b"1 bits\xc2\xa01", b"1 runs \xff"))
            for field, value in product((0, 2), (b"+1", b"-1", b"0x1", b"18446744073709551616")):
                tokens = [b"1", b"bits", b"1"]
                tokens[field] = value
                bad.append(b" ".join(tokens))
            for build in solidtiles.BUILDS:
                for text, answer in good:
                    p = subprocess.run([root / build], input=text, capture_output=True, timeout=10, check=True)
                    self.assertEqual((p.stdout, p.stderr), (answer, b""), (build, text))
                for text in bad:
                    p = subprocess.run([root / build], input=text, capture_output=True, timeout=10)
                    self.assertEqual((p.returncode, p.stdout, p.stderr), (1, b"", b""), (build, text))
