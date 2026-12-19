"""Check strict comparisons of combined rates and the independent block counts."""
from collections import Counter
from fractions import Fraction
from itertools import combinations, product
from pathlib import Path
from random import Random
from shutil import which
import subprocess
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless
from unittest.mock import patch

from . import fraction_pairs
from collect import Invalid


def margin(first, second):
    a, b, c, d = first
    w, x, y, z = second
    return (c + y) * (b + x) - (a + w) * (d + z)


def examples():
    yield [(0, 1, 1, 1)]
    yield [(1, 2, 2, 4), (2, 4, 3, 6), (0, 4, 0, 8)]
    yield [(8, 10, 70, 100), (3, 100, 0, 1)]  # B loses both rounds but wins in aggregate.
    yield [(0, 1, 0, 1), (1, 1, 1, 1), (1, 2, 2, 3), (1, 2, 2, 3)]
    # Adjacent fractions just below 1 with the largest possible denominators.
    edge = [(9999999, 9999999, 10000000, 10000000), (9999999, 10000000, 9999999, 10000000)]
    yield edge
    yield [(c, d, a, b) for a, b, c, d in edge]
    rng = Random(361)
    for n in (2, 3, 7, 8, 9, 31, 32, 33, 65):
        rows = []
        for _ in range(n):
            b, d = rng.randint(1, 10000000), rng.randint(1, 10000000)
            rows.append((rng.randint(0, b), b, rng.randint(0, d), d))
        yield rows


class Fractions(TestCase):
    def test_block_counts(self):
        for m in range(1, 11):
            blocks = [k for k in range(-7, 8) for _ in range(m)]
            expected = sum(x + y > 0 for x, y in combinations(blocks, 2))
            self.assertEqual(fraction_pairs.winning_pairs(15 * m), expected)
        for n in (-15, 0, 14, 16):
            with self.assertRaises(Invalid):
                fraction_pairs.winning_pairs(n)

    def test_inputs_and_boundaries(self):
        samples = product((1440, 2880, 4080), ("near", "wide"), ("ordered", "shuffle"))
        self.assertEqual(fraction_pairs.SAMPLES, tuple(samples))
        for n in fraction_pairs.SIZES:
            cases = {}
            for gap, layout in product(fraction_pairs.GAPS, fraction_pairs.LAYOUTS):
                raw, answer = fraction_pairs.generate(n, gap, layout)
                self.assertTrue(raw.isascii() and raw.endswith(b"\n"))
                self.assertEqual(len(raw), 5 + 32 * n)
                self.assertLess(len(raw), 128 * 1024)
                header, *lines = raw.splitlines()
                self.assertEqual(header, str(n).encode())
                rows = [tuple(map(int, row.split())) for row in lines]
                self.assertEqual(len(rows), n)
                self.assertTrue(all(0 <= a <= b <= 10000000 and 0 <= c <= d <= 10000000
                                    and b - a == d - c for a, b, c, d in rows))
                self.assertEqual(answer, f"{fraction_pairs.winning_pairs(n)}\n".encode())
                cases[gap, layout] = rows
            for gap, scale in (("near", 1), ("wide", 250000)):
                ordered = cases[gap, "ordered"]
                self.assertCountEqual(ordered, cases[gap, "shuffle"])
                self.assertNotEqual(ordered, cases[gap, "shuffle"])
                self.assertEqual([c - a for a, _, c, _ in ordered],
                                 [k * scale for k in range(-7, 8) for _ in range(n // 15)])
                if n == 1440:
                    margins = Counter(max(-2, min(2, margin(x, y))) for x, y in combinations(ordered, 2))
                    self.assertEqual(margins[0], 69072)
                    self.assertEqual(margins[1] + margins[2], 483504)
                    if gap == "near":
                        self.assertEqual((margins[-1], margins[1]), (96, 96))
            for layout in fraction_pairs.LAYOUTS:
                near, wide = cases["near", layout], cases["wide", layout]
                self.assertEqual([a for a, _, _, _ in near], [a for a, _, _, _ in wide])
                self.assertEqual([(c - a) * 250000 for a, _, c, _ in near], [c - a for a, _, c, _ in wide])
                self.assertEqual(Counter(b - a for a, b, _, _ in near), {0: 1, 1: n - 1})
                self.assertTrue(all(1000000 <= b - a < 2000000 for a, b, _, _ in wide))
        for args in ((1441, "near", "ordered"), (1440, "bad", "ordered"), (4080, "wide", "bad")):
            with self.assertRaises(Invalid):
                fraction_pairs.generate(*args)

    def test_contrasts_and_schedule(self):
        labels = set(fraction_pairs.labels())
        self.assertEqual(len(labels), 48)
        expected = {(label, arm): n for label in labels
                    for arm, n in (("native", 8), ("base", 2), ("plus", 2))}
        a, b = map(fraction_pairs.schedule, fraction_pairs.trial.CPUS)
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
                    self.assertEqual(left.replace("-divide", "-cross"), right)
                else:
                    self.assertEqual(x[0], y[0])
            return set(pairs)

        with patch.object(fraction_pairs.trial, "contrasts", collect):
            groups = fraction_pairs.comparisons(None)
        self.assertEqual(set.union(*groups.pop("by_compiler").values()), groups["methods"])
        self.assertEqual({k: len(v) for k, v in groups.items()},
                         dict(methods=24, layouts=24, gaps=24, sizes=32))
        self.assertEqual(len(set.union(*groups.values())), 104)

    @skipUnless(which("g++") and which("clang++"), "requires both C++ compilers")
    def test_native_solutions(self):
        inputs = [fraction_pairs.generate(*args) for args in fraction_pairs.SAMPLES]
        for rows in examples():
            count = sum(Fraction(c + y, d + z) > Fraction(a + w, b + x)
                        for (a, b, c, d), (w, x, y, z) in combinations(rows, 2))
            wire = f"{len(rows)}\n" + "".join(f"{a} {b} {c} {d}\n" for a, b, c, d in rows)
            inputs.append((wire.encode(), f"{count}\n".encode()))
        inputs.append((b"4096\n" + b"0 10000000 10000000 10000000\n" * 4096, b"8386560\n"))
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            _, cases = fraction_pairs.prepare(root)
            self.assertEqual(set(cases), set(fraction_pairs.labels()))
            for name in fraction_pairs.BUILDS:
                for data, expected in inputs:
                    p = subprocess.run([root / name], input=data, capture_output=True, timeout=10)
                    self.assertEqual((p.returncode, p.stdout, p.stderr), (0, expected, b""), (name, data[:80]))
                for data in (b"", b"0\n", b"4097\n", b"1\n0 0 1 2\n", b"1\n0 2 0 0\n", b"1\n1 10000001 1 1\n",
                             b"1\n1 2 1 10000001\n", b"1\n-1 2 0 1\n", b"1\n0 2 -1 1\n", b"1\n2 1 0 1\n",
                             b"1\n1 2 3 2\n", b"2\n1 2 3 4\n", b"1\n1 2 3 4\nx", b"1\n0.5 1 1 2\n"):
                    p = subprocess.run([root / name], input=data, capture_output=True, timeout=10)
                    self.assertNotEqual(p.returncode, 0, (name, data))
                    self.assertEqual(p.stdout, b"")
