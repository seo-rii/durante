"""Check the lattice counts, input permutations and floating-point boundary cases."""
from collections import Counter
from itertools import combinations, product
from pathlib import Path
from random import Random
from shutil import which
import subprocess
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless
from unittest.mock import patch

from . import radius
from collect import Invalid


def brute(points, r):
    return sum((x - u)**2 + (y - v)**2 <= r*r for (x, y), (u, v) in combinations(points, 2))


def examples():
    yield [(0, 0)], 0
    yield [(0, 0), (0, 0), (0, 0), (0, 1)], 0
    yield [(0, 0), (3, 4), (-3, -4), (-5, 0), (5, 1)], 5
    yield [(0, 0), (-7, 24), (15, 20), (25, 0), (24, 8)], 25
    # Squared lengths differing by one at the largest axial separation.
    edge = [(-1000000, 0), (1000000, 0), (1000000, -1), (999999, 0)]
    yield edge, 2000000
    yield edge, 1999999
    yield list(product((-1000000, 1000000), repeat=2)), 3000000
    rng = Random(946)
    for n in (2, 3, 7, 8, 9, 31, 32, 33, 65):
        yield [(rng.randint(-8, 8), rng.randint(-8, 8)) for _ in range(n)], rng.randrange(17)


class Radius(TestCase):
    def test_lattice_multiplicities(self):
        for w, h, step in product(range(1, 7), range(1, 7), (1, 3)):
            points = [(x * step, y * step) for x in range(w) for y in range(h)]
            for r in range(8 * step + 1):
                self.assertEqual(radius.lattice_pairs(w, h, step, r), brute(points, r))
        for args in ((1, 0, 1, 0), (0, 1, 1, 0), (2, 3, 0, 0), (2, 3, 1, -1)):
            with self.assertRaises(Invalid):
                radius.lattice_pairs(*args)

    def test_permutations_and_thresholds(self):
        self.assertEqual(radius.SAMPLES, tuple(product((768, 2048, 4096), (150000, 750000),
                                                       ("rows", "shuffle"))))
        for n in radius.SIZES:
            ordered = {}
            lengths = set()
            for r in radius.RADII:
                answers = set()
                for layout in radius.LAYOUTS:
                    data, answer = radius.generate(n, r, layout)
                    self.assertTrue(data.isascii() and data.endswith(b"\n"))
                    lengths.add(len(data))
                    header, *rows = data.splitlines()
                    self.assertEqual(header, f"{n} {r}".encode())
                    points = [tuple(map(int, row.split())) for row in rows]
                    self.assertEqual(len(points), n)
                    self.assertEqual(len(set(points)), n)
                    self.assertTrue(all(-1000000 <= t <= 1000000 for p in points for t in p))
                    if layout in ordered:
                        self.assertEqual(points, ordered[layout])
                    ordered[layout] = points
                    answers.add(int(answer))
                self.assertEqual(len(answers), 1)
                self.assertCountEqual(ordered["rows"], ordered["shuffle"])
                self.assertNotEqual(ordered["rows"], ordered["shuffle"])
                if n == 768:
                    self.assertEqual(answers, {brute(ordered["rows"], r)})
            self.assertEqual(len(lengths), 1)
        for args in ((512, 150000, "rows"), (768, 1, "rows"), (768, 150000, "bad")):
            with self.assertRaises(Invalid):
                radius.generate(*args)

    def test_contrasts_and_schedule(self):
        labels = set(radius.labels())
        self.assertEqual(len(labels), 48)
        expected = {(label, arm): n for label in labels
                    for arm, n in (("native", 8), ("base", 2), ("plus", 2))}
        a, b = map(radius.schedule, radius.trial.CPUS)
        self.assertEqual(Counter(a), expected)
        self.assertEqual(b, a[:384][::-1] + a[384:480][::-1] + a[480:][::-1])

        def collect(_, pairs, *, choices=False):
            pairs = list(pairs)
            self.assertEqual(len(set(pairs)), len(pairs))
            for left, right in pairs:
                self.assertIn(left, labels)
                self.assertIn(right, labels)
                x, y = left.split("/"), right.split("/")
                self.assertEqual(sum(a != b for a, b in zip(x, y, strict=True)), 1)
                if choices:
                    self.assertTrue(x[0].endswith("-sqrt"))
                    self.assertEqual(left.replace("-sqrt", "-squared"), right)
                else:
                    self.assertEqual(x[0], y[0])
            return set(pairs)

        with patch.object(radius.trial, "contrasts", collect):
            groups = radius.comparisons(None)
        self.assertEqual(set.union(*groups.pop("by_compiler").values()), groups["methods"])
        self.assertEqual({k: len(v) for k, v in groups.items()},
                         dict(methods=24, layouts=24, radii=24, sizes=32))
        self.assertEqual(len(set.union(*groups.values())), 104)

    @skipUnless(which("g++") and which("clang++"), "requires both C++ compilers")
    def test_native_edges(self):
        inputs = []
        for points, r in examples():
            text = f"{len(points)} {r}\n" + "".join(f"{x} {y}\n" for x, y in points)
            inputs.append((text.encode(), f"{brute(points, r)}\n".encode()))
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            radius.trial.prepare(root, ("radius.cpp",), radius.COMMANDS, ())
            for name in radius.BUILDS:
                for data, expected in inputs:
                    p = subprocess.run([root / name], input=data, capture_output=True, timeout=10)
                    self.assertEqual((p.returncode, p.stdout, p.stderr), (0, expected, b""), (name, data))
                for data in (b"", b"0 1\n", b"4097 0\n", b"1 -1\n0 0\n", b"1 3000001\n0 0\n",
                             b"1 0\n-1000001 0\n", b"1 0\n0 1000001\n", b"2 0\n0 0\n",
                             b"1 0\n0 0\nx", b"1 0\n0.5 0\n"):
                    p = subprocess.run([root / name], input=data, capture_output=True, timeout=10)
                    self.assertNotEqual(p.returncode, 0, (name, data))
                    self.assertEqual(p.stdout, b"")
