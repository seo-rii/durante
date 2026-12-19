"""Check the daily tile inventory, exact root boundaries and both C++ implementations."""
from bisect import bisect_right
from collections import Counter
from itertools import pairwise, product
from pathlib import Path
from random import Random
from shutil import which
import subprocess
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless
from unittest.mock import patch

from . import newton
from collect import Invalid


SQUARES = tuple(i*i for i in range(32769))


def reference(days, seed, multiplier, reuse):
    """Search an integer square table and keep cumulative delivery and consumption totals."""
    state = seed
    delivered = consumed = total = 0
    for _ in range(days):
        delivered += 268_435_456 + state
        side = bisect_right(SQUARES, delivered - consumed) - 1
        total += side
        consumed = consumed + SQUARES[side] if reuse else delivered
        state = (state * multiplier + 1) & 536_870_911
    return total


def examples():
    for side in (16384, 16385, 20000, 28377):
        for delta in (-1, 0, 1):
            seed = side**2 + delta - (1 << 28)
            if seed >= 0:
                yield 1, seed, 0, 0
    for reuse in (0, 1):
        yield 500_000, 536_870_911, 536_870_911, reuse
        yield 5, 32768, 1, reuse
        yield 31, 0, 0, reuse
    rng = Random(8823)
    for n in (2, 3, 7, 8, 17, 67, 1234):
        yield n, rng.randrange(1 << 29), rng.randrange(1 << 29), rng.randrange(2)


class Newton(TestCase):
    def test_exact_sides_and_bounds(self):
        # With 16385^2 - 1 tiles, the uncorrected Newton estimate rounds up.
        x = 32768.0
        for _ in range(4):
            x = (x + (16385**2 - 1) / x) / 2
        self.assertEqual(int(x), 16385)
        self.assertEqual(newton.total_sides(1, 32768, 0, 0), 16384)
        self.assertEqual(newton.total_sides(2, 32768, 0, 1), 32769)
        self.assertEqual(newton.total_sides(2, 32768, 0, 0), 32768)
        for args in examples():
            self.assertEqual(newton.total_sides(*args), reference(*args), args)
        for args in ((0, 1, 1, 0), (500001, 0, 0, 1), (1, -1, 0, 1), (1, 1 << 29, 1, 0),
                     (1, 0, -1, 0), (1, 0, 1 << 29, 0), (1, 0, 0, 2)):
            with self.assertRaises(Invalid):
                newton.total_sides(*args)

    def test_delivery_and_reuse(self):
        multipliers = {"ordered": 1, "mixed": 1_664_525}
        policies = ("discard", "reuse")
        self.assertEqual(newton.SAMPLES, tuple(product((65_536, 196_608, 393_216), multipliers, policies)))
        results = set()
        for n, supply, policy in newton.SAMPLES:
            args = n, 0, multipliers[supply], policies.index(policy)
            data, answer = newton.generate(n, supply, policy)
            self.assertEqual(data, ("%d %d %d %d\n" % args).encode("ascii"))
            self.assertEqual(answer, f"{reference(*args)}\n".encode("ascii"))
            results.add(int(answer))
        self.assertEqual(len(results), 12)
        self.assertGreater(max(results), 2**33)
        for args in ((123, "mixed", "discard"), (65536, "bad", "reuse"), (65536, "ordered", "bad")):
            with self.assertRaises(Invalid):
                newton.generate(*args)

    def test_contrasts_and_schedule(self):
        labels = set(newton.labels())
        self.assertEqual(len(labels), 48)
        expected = {(label, arm): n for label in labels
                    for arm, n in (("native", 8), ("base", 2), ("plus", 2))}
        a, b = map(newton.schedule, newton.trial.CPUS)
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
                    self.assertEqual(left.replace("-newton/", "-sqrt/"), right)
                else:
                    self.assertEqual(x[0], y[0])
            return set(pairs)

        with patch.object(newton.trial, "contrasts", collect):
            groups = newton.comparisons(None)
        self.assertEqual(set.union(*groups.pop("by_compiler").values()), groups["methods"])
        self.assertEqual({k: len(v) for k, v in groups.items()},
                         dict(methods=24, policies=24, supplies=24, sizes=32))
        self.assertEqual(len(set.union(*groups.values())), 104)
        for name, index, levels in (("policies", 3, newton.POLICIES), ("supplies", 2, newton.SUPPLIES),
                                    ("sizes", 1, newton.SIZES)):
            self.assertEqual({(a.split("/")[index], b.split("/")[index]) for a, b in groups[name]},
                             set(pairwise(map(str, levels))))

    @skipUnless(which("g++") and which("clang++"), "requires both C++ compilers")
    def test_native_all_inputs_and_edges(self):
        inputs = [newton.generate(*args) for args in newton.SAMPLES]
        for args in examples():
            inputs.append((("%d %d %d %d\n" % args).encode(), f"{reference(*args)}\n".encode()))
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            newton.trial.prepare(root, ("newton.cpp",), newton.COMMANDS, ())
            for name in newton.BUILDS:
                for data, expected in inputs:
                    p = subprocess.run([root / name], input=data, capture_output=True, timeout=10)
                    self.assertEqual((p.returncode, p.stdout, p.stderr), (0, expected, b""), (name, data))
                for data in (b"", b"0 0 0 0", b"500001 1 1 1", b"1 -1 0 0", b"1 536870912 1 0",
                             b"1 0 -1 0", b"1 0 536870912 0", b"1 0 0 2", b"1 0 0", b"1 0 0 0 extra"):
                    p = subprocess.run([root / name], input=data, capture_output=True, timeout=10)
                    self.assertNotEqual(p.returncode, 0, (name, data))
                    self.assertEqual(p.stdout, b"")
