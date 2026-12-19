"""Check transposed grids, packed convolution and the four solver builds."""
from collections import Counter
from itertools import product
from pathlib import Path
from random import Random
from shutil import which
import subprocess
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless
from unittest.mock import patch

from . import tiles
from collect import Invalid


def brute(rows, k):
    best = max(sum(row[j + c] - ord("0") for row in rows[i:i+k] for c in range(k))
               for i in range(len(rows) - k + 1) for j in range(len(rows[0]) - k + 1))
    return f"{best}\n".encode()


def controls():
    yield [b"0"], 1
    yield [b"032198"], 1
    yield [b"9", b"4", b"1"], 1
    yield [b"321", b"654", b"987"], 3
    yield [b"000", b"099", b"099"], 2
    yield [b"9" * 65] * 64, 64
    rng = Random(81)
    for h, w in ((3, 7), (7, 3), (5, 5)):
        rows = [bytes(rng.choices(b"0123456789", k=w)) for _ in range(h)]
        for k in range(1, min(w, h) + 1):
            yield rows, k


class Tiles(TestCase):
    def test_packed_oracle(self):
        for digits in product(b"09", repeat=9):
            rows = [bytes(digits[i:i+3]) for i in (0, 3, 6)]
            for k in (1, 2, 3):
                self.assertEqual(tiles.answer(rows, k), brute(rows, k))
        for rows, k in controls():
            self.assertEqual(tiles.answer(rows, k), brute(rows, k))
        self.assertEqual(tiles.answer([b"9" * 64] * 64, 64), b"36864\n")
        for k in (0, 65):
            with self.assertRaises(Invalid):
                tiles.answer([b"9" * 65] * 65, k)

    def test_grid_pairs(self):
        self.assertEqual(tiles.SAMPLES, tuple(product((256, 512, 1024), (8, 64), ("wide", "tall"))))
        earlier = []
        for n in tiles.SIZES:
            grid = []
            for k in tiles.LENGTHS:
                wide, answer = tiles.generate(n, k, "wide")
                tall, rotated = tiles.generate(n, k, "tall")
                self.assertEqual(rotated, answer)
                self.assertLessEqual(int(answer), 9 * k * k)
                for text in (wide, tall):
                    self.assertTrue(text.isascii() and text.endswith(b"\n"))
                    self.assertLess(len(text), 2 << 20)
                head, *rows = wide.splitlines()
                self.assertEqual(head, f"{n//4} {n*4} {k}".encode())
                self.assertEqual(len(rows), n // 4)
                self.assertTrue(all(len(r) == 4 * n and r.isdigit() for r in rows))
                other, *columns = tall.splitlines()
                self.assertEqual(other, f"{n*4} {n//4} {k}".encode())
                self.assertEqual(columns, [bytes(c) for c in zip(*rows)])
                if grid:
                    self.assertEqual(rows, grid)
                grid = rows
            self.assertTrue(all(row.startswith(old) for row, old in zip(grid, earlier)))
            earlier = grid
        for args in ((0, 8, "wide"), (512, 4, "wide"), (256, 64, "other")):
            with self.assertRaises(Invalid):
                tiles.generate(*args)

    def test_schedule_and_contrasts(self):
        labels = set(tiles.labels())
        self.assertEqual(len(labels), 48)
        expected = {(label, arm): n for label in labels
                    for arm, n in (("native", 8), ("base", 2), ("plus", 2))}
        a, b = map(tiles.schedule, tiles.trial.CPUS)
        self.assertEqual(Counter(a), expected)
        self.assertEqual(b, a[:384][::-1] + a[384:480][::-1] + a[480:][::-1])

        def collect(_, pairs, *, choices=False):
            rows = list(pairs)
            self.assertEqual(len(rows), len(set(rows)))
            for left, right in rows:
                self.assertIn(left, labels)
                self.assertIn(right, labels)
                x, n, k, s = left.split("/")
                y, m, r, t = right.split("/")
                if choices:
                    self.assertEqual((n, k, s), (m, r, t))
                    self.assertTrue(x.endswith("-prefix"))
                    self.assertEqual(x.replace("-prefix", "-rolling"), y)
                else:
                    self.assertEqual(x, y)
                    self.assertEqual(sum((n != m, k != r, s != t)), 1)
                    if n != m:
                        self.assertEqual(int(n) * 2, int(m))
                    elif k != r:
                        self.assertEqual((k, r), ("8", "64"))
                    else:
                        self.assertEqual((s, t), ("wide", "tall"))
            return set(rows)

        with patch.object(tiles.trial, "contrasts", collect):
            groups = tiles.comparisons(None)
        self.assertEqual(set.union(*groups.pop("by_compiler").values()), groups["methods"])
        self.assertEqual({k: len(v) for k, v in groups.items()},
                         dict(methods=24, layouts=24, lengths=24, sizes=32))
        self.assertEqual(len(set.union(*groups.values())), 104)

    @skipUnless(which("g++") and which("clang++"), "requires both C++ compilers")
    def test_native_edges(self):
        inputs = []
        for rows, k in controls():
            header = f"{len(rows)} {len(rows[0])} {k}\n".encode()
            inputs.append((header + b"\n".join(rows) + b"\n", brute(rows, k)))
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            tiles.trial.prepare(root, ("tiles.cpp",), tiles.COMMANDS, [])
            for name in tiles.BUILDS:
                for data, expected in inputs:
                    p = subprocess.run([root / name], input=data, capture_output=True, timeout=10)
                    self.assertEqual((p.returncode, p.stdout, p.stderr), (0, expected, b""), (name, data[:40]))
                for data in (b"", b"1 2 2\n12\n", b"2 2 1\n01\n", b"1 1 1\nA\n",
                             b"1 1 1\n00\n", b"1 1 1\n0\nx\n", b"4096 4096 1\n"):
                    p = subprocess.run([root / name], input=data, capture_output=True, timeout=10)
                    self.assertNotEqual(p.returncode, 0, (name, data))
                    self.assertEqual(p.stdout, b"")
