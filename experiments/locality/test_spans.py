"""Check interval generation, two coverage thresholds and the four builds."""
from collections import Counter
from itertools import product
from pathlib import Path
from shutil import which
import subprocess
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless

from . import spans
from collect import Invalid


ANSWERS = {
    (2048, "dense"): (1883, 1463),
    (2048, "sparse"): (120512, 93632),
    (16384, "dense"): (15025, 11666),
    (16384, "sparse"): (961600, 746624),
    (131072, "dense"): (120333, 93494),
    (131072, "sparse"): (7701312, 5983616),
}
INVALID = ((0, 1, 0), (131073, 1, 0), (1, 0, 0), (1, 65, 0), (1, 1, -1), (1, 1, 2**32))


def enumerate_cells(n, scale, state):
    """Test each expanded cell for membership in each half-open interval."""
    intervals = []
    for _ in range(n):
        state = (0x19660D * state + 0x3C6EF35F) & 0xFFFFFFFF
        left = state * n >> 32
        state = (0x19660D * state + 0x3C6EF35F) & 0xFFFFFFFF
        right = min(n, left + 1 + (state >> 30))
        intervals.append((scale * left, scale * right))
    counts = [sum(a <= x < b for a, b in intervals) for x in range(scale * n)]
    return sum(c >= 1 for c in counts), sum(c >= 2 for c in counts)


class Spans(TestCase):
    def test_clipped_duplicate_and_touching_intervals(self):
        self.assertEqual(spans.coverage(5, 2, 2), (10, 6))
        self.assertEqual(spans.coverage(1, 64, 2**32 - 1), (64, 0))
        for args in product((1, 2, 3, 5, 13, 31), (1, 3, 64), (0, 1, 2, 17, 2**32 - 1)):
            self.assertEqual(spans.coverage(*args), enumerate_cells(*args), args)

    def test_invalid_inputs(self):
        for args in (*INVALID, (True, 1, 0), (1, 1.0, 0), (1, 1, False)):
            with self.assertRaises(Invalid):
                spans.coverage(*args)
        for pair in ((2048.0, "dense"), (2049, "sparse"), (2048, "invalid")):
            with self.assertRaises(Invalid):
                spans.generate(*pair)

    def test_registered_inputs_and_schedule(self):
        plan = spans.STUDY.plan()
        self.assertEqual(set(spans.SAMPLES), set(ANSWERS))
        for (n, order), (covered, doubled) in ANSWERS.items():
            raw, expected = spans.generate(n, order)
            scale = {"dense": 1, "sparse": 64}[order]
            self.assertEqual(raw, f"{n} {scale} 2718281828\n".encode())
            self.assertEqual(expected, f"{covered} {doubled}\n".encode())
            self.assertEqual(plan["samples"][f"{n}/{order}"],
                             dict(size=len(raw), stdin=spans.trial.benchmark.sha(raw),
                                  stdout=spans.trial.benchmark.sha(expected)))
        labels = set(spans.labels())
        self.assertEqual(len(labels), 24)
        counts = {(name, arm): n for name in labels for arm, n in (("native", 8), ("base", 2), ("plus", 2))}
        for cpu in spans.trial.CPUS:
            self.assertEqual(Counter(spans.schedule(cpu)), counts)

    @skipUnless(which("g++") and which("rustc"), "GCC and Rust required")
    def test_both_methods_in_both_languages(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            plan, cases = spans.prepare(root)
            self.assertEqual(plan, spans.STUDY.plan())
            self.assertEqual(set(cases), set(spans.labels()))
            samples = [spans.generate(*pair) for pair in spans.SAMPLES]
            for args in ((1, 64, 0), (5, 2, 2), (13, 3, 2**32 - 1), (31, 1, 17)):
                samples.append((("%d %d %d\n" % args).encode(), ("%d %d\n" % enumerate_cells(*args)).encode()))
            bad = [("%d %d %d" % args).encode() for args in INVALID]
            bad.extend((b"", b"1 1", b"1 1 0 0", b"1 +1 0", b"1 1 0x", b"-1 1 2"))
            for build in spans.BUILDS:
                for raw, expected in samples:
                    p = subprocess.run([root / build], input=raw, capture_output=True, timeout=10, check=True)
                    self.assertEqual((p.stdout, p.stderr), (expected, b""), (build, raw))
                for raw in bad:
                    p = subprocess.run([root / build], input=raw, capture_output=True, timeout=10)
                    self.assertGreater(p.returncode, 0, (build, raw))
                    self.assertEqual(p.stdout, b"")
