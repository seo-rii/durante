"""Check GCD workload shape, pair orientation and both native algorithms."""
from collections import Counter
from itertools import pairwise, product
from math import gcd
from pathlib import Path
from random import Random
from shutil import which
import subprocess
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless
from unittest.mock import patch

from . import divisor
from collect import Invalid


class Divisor(TestCase):
    def test_matched_answers_and_division_lengths(self):
        rng = Random(divisor.SEED)
        factors = [rng.randrange(1, 2048) for _ in range(max(divisor.SIZES))]
        bodies = {}
        for n, layout in divisor.SAMPLES:
            data, result = divisor.generate(n, layout)
            self.assertTrue(data.isascii())
            self.assertLessEqual(len(data), 2 << 20)
            self.assertEqual(len(data), len(str(n)) + 1 + 22 * n)
            header, body = data.split(b"\n", 1)
            self.assertEqual(header, str(n).encode())
            self.assertTrue(body.startswith(bodies.get(layout, b"")))
            bodies[layout] = body
            self.assertEqual(result, f"{sum(i * f for i, f in enumerate(factors[:n], 1))}\n".encode())
            lengths = set()
            remainders = subtractions = 0
            for line, f in zip(body.splitlines(), factors[:n], strict=True):
                a, b = map(int, line.split())
                if not (0 < b < a < 2**32 and line == f"{a:010d} {b:010d}".encode()):
                    self.fail((layout, a, b))
                if n == max(divisor.SIZES):
                    x, y = a, b
                    while y:
                        x, y = x // (x & -x), y // (y & -y)
                        x, y = min(x, y), abs(x - y)
                        subtractions += 1
                steps = 0
                while b:
                    a, b = b, a % b
                    steps += 1
                self.assertEqual(a, f)
                lengths.add(steps)
                remainders += steps
            if n == max(divisor.SIZES):
                totals = {"shift": (65_536, 65_536), "neighbors": (131_072, 1_015_986),
                          "random": (844_292, 1_014_696), "fibonacci": (1_703_719, 880_013)}
                self.assertEqual((remainders, subtractions), totals[layout])
            if layout == "random":
                self.assertGreater(len(lengths), 10)
            else:
                self.assertEqual(lengths, {"shift": {1}, "neighbors": {2},
                                           "fibonacci": set(range(23, 30))}[layout])

    def test_invalid_samples(self):
        for args in ((0, "random"), (4096.0, "neighbors"), (4096, "other"), (65537, "fibonacci")):
            with self.assertRaises(Invalid):
                divisor.generate(*args)

    def test_schedule_and_contrasts(self):
        labels = set(divisor.labels())
        self.assertEqual(len(labels), 48)
        for cpu in divisor.trial.CPUS:
            self.assertEqual(Counter(divisor.schedule(cpu)), {
                (name, arm): k for name in labels for arm, k in (("native", 8), ("base", 2), ("plus", 2))
            })
        self.assertTrue(divisor.STUDY.isolated_timer)

        def collect(_, pairs, *, choices=False):
            rows = list(pairs)
            self.assertEqual(len(rows), len(set(rows)))
            for a, b in rows:
                self.assertIn(a, labels)
                self.assertIn(b, labels)
                x, n, u = a.split("/")
                y, m, v = b.split("/")
                if choices:
                    self.assertEqual((x.split("-")[1], y.split("-")[1]), ("euclid", "binary"))
                    self.assertEqual((x.split("-")[0], n, u), (y.split("-")[0], m, v))
                elif n == m:
                    self.assertEqual(x, y)
                    self.assertIn((u, v), pairwise(divisor.LAYOUTS))
                else:
                    self.assertEqual((x, u), (y, v))
                    self.assertIn((int(n), int(m)), pairwise(divisor.SIZES))
            return set(rows)

        with patch.object(divisor.trial, "contrasts", collect):
            groups = divisor.comparisons(None)
        axes = [groups[k] for k in ("methods", "layouts", "sizes")]
        self.assertEqual([len(g) for g in axes], [24, 36, 32])
        self.assertEqual(len(set.union(*axes)), 92)
        self.assertEqual(set.union(*groups["by_compiler"].values()), groups["methods"])
        self.assertEqual(set.union(*groups["by_build"].values()), groups["layouts"])

    @skipUnless(which("g++") and which("rustc"), "requires the GCC and Rust toolchains")
    def test_native_edge_cases(self):
        top = 2**32 - 1
        cases = [
            [(1, 1)],
            [(120, 36), (36, 120), (7, 35), (8, 1), (1, 8)],
            [(top, top), (top - 1, top), (2**31, 2**31), (2**31, 2**30), (1, top)],
            [(2_971_215_073, 1_836_311_903), (480, 96), (18, 18), (12, 90)],
            list(product(range(1, 17), repeat=2)),
        ]
        invalid = (b"", b"0\n", b"65537\n", b"1\n1", b"1\n0 1", b"1\n1 0", b"1\n-1 2",
                   b"1\n4294967296 1", b"1\n2 3 4")
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            divisor.trial.prepare(root, ("divisor.cpp", "divisor.rs"), divisor.COMMANDS, [])
            for build in divisor.BUILDS:
                for pairs in cases:
                    data = f"{len(pairs)}\n" + "".join(f"{a:010d} {b:010d}\n" for a, b in pairs)
                    value = sum(i * gcd(a, b) for i, (a, b) in enumerate(pairs, 1))
                    run = subprocess.run([root / build], input=data.encode(), capture_output=True, timeout=5)
                    self.assertEqual((run.returncode, run.stdout, run.stderr), (0, f"{value}\n".encode(), b""),
                                     build)
                for data in invalid:
                    run = subprocess.run([root / build], input=data, capture_output=True, timeout=5)
                    self.assertNotEqual(run.returncode, 0, (build, data))
                    self.assertEqual(run.stdout, b"", (build, data))
