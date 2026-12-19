"""Validate exact delay sums, both loop orders and the registered gate schedules."""
from collections import Counter
from itertools import product
from pathlib import Path
from shutil import which
import subprocess
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless

from . import lanes
from collect import Invalid


ANSWERS = {
    (8192, 1): (35821110, 102338461082),
    (8192, 1024): (31714972, 88768282057),
    (131072, 1): (7982716560, 336599370717792),
    (131072, 1024): (6970599524, 280060542535411),
    (2097152, 1): (2025081654550, 1358592052961205306),
    (2097152, 1024): (1768186859789, 1128253503710864529),
}
SMALL = ((1, 1, 0, 0), (8, 2, 1, 7161), (15, 3, 3, 2**32 - 1), (1024, 1024, 5, 7),
         (3000, 5, 8, 0), (3003, 7, 8, 937))
INVALID = ((0, 1, 0, 0), (2097153, 1, 1, 0), (1, 0, 1, 1), (1025, 1025, 2, 0),
           (4, 3, 1, 0), (2, 1, 9, 0), (1, 1, 0, -1), (1, 1, 0, 2**32))


def simulate(n, width, stages, state):
    """Follow each departure through its gates, one trip at a time."""
    gates = []
    for _ in range(width * stages):
        state = (0x19660d * state + 0x3c6ef35f) & 0xffffffff
        travel = state // 2**24
        state = (0x19660d * state + 0x3c6ef35f) & 0xffffffff
        gates.append((travel, state * n // 2**32))

    total = weighted = 0
    for i in range(n):
        time = i
        for index in range(i % width, len(gates), width):
            travel, opening = gates[index]
            time += travel
            if time < opening:
                time = opening
        total += time - i
        weighted += (i + 1) * (time - i)
    return total, weighted


class Lanes(TestCase):
    def test_trip_by_trip(self):
        self.assertEqual(lanes.delays(8, 2, 1, 7161), (27, 104))
        self.assertEqual(lanes.delays(2097152, 1024, 0, 0), (0, 0))
        for width, count, stages, seed in product((1, 2, 5, 16), (1, 8, 517), (0, 1, 3, 8), (0, 7161, 2**32 - 1)):
            args = (width * count, width, stages, seed)
            self.assertEqual(lanes.delays(*args), simulate(*args), args)

    def test_invalid_inputs(self):
        for args in (*INVALID, (True, 1, 0, 0), (1, 1.0, 3, 0), (1, 1, -1, 0)):
            with self.assertRaises(Invalid):
                lanes.delays(*args)
        for pair in ((8192.0, "single"), (8193, "parallel"), (8192, "missing")):
            with self.assertRaises(Invalid):
                lanes.generate(*pair)

    def test_fixed_inputs_and_schedule(self):
        samples = {}
        for n, order in lanes.SAMPLES:
            width = {"single": 1, "parallel": 1024}[order]
            raw, answer = lanes.generate(n, order)
            self.assertEqual(raw, f"{n} {width} 8 1518276917\n".encode())
            samples[n, width] = tuple(map(int, answer.split()))
        self.assertEqual(samples, ANSWERS)
        labels = set(lanes.labels())
        self.assertEqual(len(labels), 24)
        counts = {(key, arm): runs for key in labels for arm, runs in (("native", 8), ("base", 2), ("plus", 2))}
        for cpu in lanes.trial.CPUS:
            self.assertEqual(Counter(lanes.schedule(cpu)), counts)

    @skipUnless(which("g++") and which("rustc"), "GCC and Rust required")
    def test_both_methods_in_both_languages(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            plan, cases = lanes.prepare(root)
            self.assertEqual(set(cases), set(lanes.labels()))
            self.assertEqual(len(plan["samples"]), 6)
            samples = [lanes.generate(*pair) for pair in lanes.SAMPLES]
            for args in SMALL:
                raw = ("%d %d %d %d\n" % args).encode()
                samples.append((raw, ("%d %d\n" % simulate(*args)).encode()))
            bad = [("%d %d %d %d" % args).encode() for args in INVALID]
            bad.extend((b"", b"1 1 1", b"-1 1 0 0", b"1 1 +1 0", b"1 1 0 0 0", b"1 1 0 3x"))
            for build in lanes.BUILDS:
                for raw, output in samples:
                    p = subprocess.run([root / build], input=raw, capture_output=True, timeout=10, check=True)
                    self.assertEqual((p.stdout, p.stderr), (output, b""), (build, raw))
                for raw in bad:
                    p = subprocess.run([root / build], input=raw, capture_output=True, timeout=10)
                    self.assertGreater(p.returncode, 0, (build, raw))
                    self.assertEqual(p.stdout, b"")
