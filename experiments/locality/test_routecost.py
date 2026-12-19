"""Check ring shortcuts, repeated bucket wraps and both shortest-path methods."""
from collections import Counter
from itertools import product
from pathlib import Path
from shutil import which
import subprocess
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless

from . import routecost
from collect import Invalid


ANSWERS = {
    (2048, "local"): 1112257,
    (2048, "global"): 122582,
    (16384, "local"): 69770998,
    (16384, "global"): 1326779,
    (65536, "local"): 1125012445,
    (65536, "global"): 6176770,
}
SMALL = ((3, 1, 0), (3, 1, 2**32 - 1), (8, 6, 22), (13, 4, 79), (29, 27, 1), (37, 1, 123))
INVALID = ((0, 1, 0), (2, 1, 0), (65537, 1, 0), (3, 0, 0), (4, 3, 0), (3, 1, -1), (3, 1, 2**32))


def brute(n, span, state):
    """Keep the cheapest parallel edge, then compute all pairs by Floyd-Warshall."""
    d = [[10**9] * n for _ in range(n)]
    for u in range(n):
        d[u][u] = 0
        words = []
        for _ in range(7):
            state = (0x19660D * state + 0x3C6EF35F) & 0xffffffff
            words.append(state)
        for i in range(4):
            step = 1 if i == 0 else 2 + (words[2 * i - 1] * span >> 32)
            v = (u + step) % n
            d[u][v] = min(d[u][v], 1 + (words[2 * i] >> 27))
    for k, u, v in product(range(n), repeat=3):
        d[u][v] = min(d[u][v], d[u][k] + d[k][v])
    return sum(d[0])


class RouteCost(TestCase):
    def test_small_graphs_and_parallel_edges(self):
        for n in range(3, 14):
            for span, seed in product(range(1, n - 1), (0, 1, 19, 2**32 - 1)):
                self.assertEqual(routecost.shortest_sum(n, span, seed), brute(n, span, seed), (n, span, seed))
        self.assertEqual(routecost.shortest_sum(65536, 1, 0), 7216808324)

    def test_invalid_inputs(self):
        for args in (*INVALID, (3.0, 1, 0), (3, True, 0), (3, 1, False)):
            with self.assertRaises(Invalid):
                routecost.shortest_sum(*args)
        for pair in ((2048.0, "local"), (2049, "global"), (2048, "missing")):
            with self.assertRaises(Invalid):
                routecost.generate(*pair)

    def test_fixed_answers_and_schedule(self):
        self.assertEqual(set(routecost.SAMPLES), set(ANSWERS))
        for (n, order), answer in ANSWERS.items():
            raw, expected = routecost.generate(n, order)
            span = 16 if order == "local" else n - 2
            self.assertEqual(raw, f"{n} {span} 397156390\n".encode())
            self.assertEqual(expected, f"{answer}\n".encode())
        labels = set(routecost.labels())
        self.assertEqual(len(labels), 24)
        counts = {(key, arm): runs for key in labels for arm, runs in (("native", 8), ("base", 2), ("plus", 2))}
        for cpu in routecost.trial.CPUS:
            self.assertEqual(Counter(routecost.schedule(cpu)), counts)

    def test_registered_plan(self):
        plan = routecost.STUDY.plan()
        samples = {}
        for n, order in routecost.SAMPLES:
            raw, expected = routecost.generate(n, order)
            samples[f"{n}/{order}"] = dict(size=len(raw), stdin=routecost.trial.benchmark.sha(raw),
                                           stdout=routecost.trial.benchmark.sha(expected))
        self.assertEqual(plan["samples"], samples)

    @skipUnless(which("g++") and which("rustc"), "GCC and Rust required")
    def test_both_methods_in_both_languages(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            _, cases = routecost.prepare(root)
            self.assertEqual(set(cases), set(routecost.labels()))
            samples = [routecost.generate(*pair) for pair in routecost.SAMPLES]
            samples.extend((("%d %d %d\n" % args).encode(), f"{brute(*args)}\n".encode()) for args in SMALL)
            samples.append((b"65536 1 0\n", b"7216808324\n"))
            bad = [("%d %d %d" % args).encode() for args in INVALID]
            bad.extend((b"", b"3 1", b"-3 1 0", b"3 +1 0", b"3 1 0 0", b"3 1 0x"))
            for build in routecost.BUILDS:
                for raw, output in samples:
                    p = subprocess.run([root / build], input=raw, capture_output=True, timeout=10, check=True)
                    self.assertEqual((p.stdout, p.stderr), (output, b""), (build, raw))
                for raw in bad:
                    p = subprocess.run([root / build], input=raw, capture_output=True, timeout=10)
                    self.assertGreater(p.returncode, 0, (build, raw))
                    self.assertEqual(p.stdout, b"")
