"""Verify dynamic connectivity and exact queries independently of both forest algorithms."""
from collections import Counter
from itertools import pairwise, product
from pathlib import Path
from shutil import which
import subprocess
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless
from unittest.mock import patch

from . import connectivity
from collect import Invalid


INVALID = ((0, 0), (131073, 0), (-1, 7), (1, -1), (1, 2**32))


def graph(t):
    """Enumerate every link in the network and search from each station."""
    edges = [[] for _ in range(t)]
    width = 2
    while width <= t:
        for stop in range(width, t + 1, width):
            a, b = stop - width, stop - width // 2
            edges[a].append(b)
            edges[b].append(a)
        width *= 2
    result = []
    for station in range(t):
        reached = {station}
        todo = [station]
        while todo:
            for other in edges[todo.pop()]:
                if other not in reached:
                    reached.add(other)
                    todo.append(other)
        result.append(reached)
    return result


def brute(n, seed):
    answer = 0
    for t in range(1, n + 1):
        reachable = graph(t)
        points = []
        for _ in range(32):
            seed = (seed * 1664525 + 1013904223) & 0xFFFFFFFF
            points.append(seed * t >> 32)
        for j, (a, b) in enumerate(zip(points[::2], points[1::2], strict=True)):
            if b in reachable[a]:
                answer += 16 * (t - 1) + j + 1
    return answer


class Connectivity(TestCase):
    def test_every_pair_before_and_after_merges(self):
        for t in range(1, 34):
            reachable = graph(t)
            for a, b in product(range(t), repeat=2):
                self.assertEqual(connectivity.connected(t, a, b), b in reachable[a], (t, a, b))
        for n, seed in product(range(1, 18), (0, 1, 2**32 - 1, connectivity.SEED)):
            self.assertEqual(connectivity.total(n, seed), brute(n, seed), (n, seed))
        self.assertEqual(connectivity.total(3, 0), 930)
        for args in INVALID:
            with self.assertRaises(Invalid):
                connectivity.total(*args)

    def test_prefixes(self):
        self.assertEqual(connectivity.SAMPLES, ((4096,), (32768,), (131072,)))
        self.assertEqual(connectivity.ANSWERS.keys(), set(connectivity.SIZES))
        answers = (1_145_063_202, 72_432_358_709, 1_160_190_903_585)
        for n, answer in zip(connectivity.SIZES, answers, strict=True):
            self.assertEqual(connectivity.generate(n), (f"{n} 2961053605\n".encode(), f"{answer}\n".encode()))
        with self.assertRaises(Invalid):
            connectivity.generate(8192)

    def test_schedule_and_comparisons(self):
        labels = set(connectivity.labels())
        self.assertEqual(len(labels), 12)
        expected = {(label, arm): n for label in labels
                    for arm, n in (("native", 8), ("base", 2), ("plus", 2))}
        a, b = map(connectivity.schedule, connectivity.trial.CPUS)
        self.assertEqual(Counter(a), expected)
        self.assertEqual(b, a[:96][::-1] + a[96:120][::-1] + a[120:][::-1])

        def collect(_, pairs, *, choices=False):
            rows = list(pairs)
            self.assertEqual(len(rows), len(set(rows)))
            for left, right in rows:
                self.assertIn(left, labels)
                self.assertIn(right, labels)
                self.assertEqual(choices, left.split("/")[0] != right.split("/")[0])
            return set(rows)

        with patch.object(connectivity.trial, "contrasts", collect):
            groups = connectivity.comparisons(None)
        for c in ("gcc", "rust"):
            self.assertEqual(groups["by_compiler"][c],
                             {(f"{c}-plain/{n}", f"{c}-halve/{n}") for n in connectivity.SIZES})
        self.assertEqual(groups["methods"], set.union(*groups["by_compiler"].values()))
        self.assertEqual(groups["sizes"], {(f"{b}/{n}", f"{b}/{m}") for b, (n, m) in
                                           product(connectivity.BUILDS, pairwise(connectivity.SIZES))})

    @skipUnless(which("g++") and which("rustc"), "requires the GCC and Rust toolchains")
    def test_small_networks_on_all_builds(self):
        inputs = [(1, 0), (2, 1), (3, 0), (7, 2**32 - 1), (8, 0), (9, 0), (31, 1),
                  (32, connectivity.SEED), (33, 1), (127, connectivity.SEED)]
        cases = [(f"{n} {s}\n".encode(), f"{brute(n, s)}\n".encode()) for n, s in inputs]
        bad = [f"{n} {s}\n".encode() for n, s in INVALID] + [b"", b"2", b"2 0x10", b"2 1 extra"]
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            connectivity.trial.prepare(root, ("connectivity.cpp", "connectivity.rs"), connectivity.COMMANDS, ())
            for build in connectivity.BUILDS:
                for data, output in cases:
                    p = subprocess.run([root / build], input=data, capture_output=True, timeout=10)
                    self.assertEqual((p.returncode, p.stdout, p.stderr), (0, output, b""), (build, data))
                for data in bad:
                    p = subprocess.run([root / build], input=data, capture_output=True, timeout=10)
                    self.assertNotEqual(p.returncode, 0, (build, data))
                    self.assertEqual(p.stdout, b"")
