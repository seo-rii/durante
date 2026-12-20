"""Check grid and parabolic hulls against exhaustive supporting edges."""
from collections import Counter
from itertools import permutations, product
from pathlib import Path
from shutil import which
import subprocess
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless

from . import hullarea
from collect import Invalid


ANSWERS = {
    (1024, "grid"): 128422,
    (1024, "parabola"): 93511264030044,
    (8192, "grid"): 130003,
    (8192, "parabola"): 93803511312640,
    (65536, "grid"): 130050,
    (65536, "parabola"): 93820697193628,
}
SMALL = (
    (1, 0, 0), (2, 1, 2**32 - 1), (3, 1, 0), (15, 0, 99), (17, 1, 11),
    (2, 0, 24912),  # Identical points.
    (3, 0, 1479),   # Three distinct collinear points.
    (6, 0, 7329),   # Repeated pivot.
    (6, 0, 425),    # Three points on the leftmost vertical line.
)
INVALID = ((0, 0, 0), (65537, 0, 0), (1, -1, 0), (1, 2, 0), (1, 0, -1), (1, 0, 2**32))


def brute(n, shape, state):
    """Count each directed supporting edge once, including its full collinear span."""
    points = set()
    for _ in range(n):
        state = (0x19660D * state + 0x3C6EF35F) & 0xffffffff
        x = state // 65536
        points.add((x, x**2) if shape else (x >> 8, x & 255))
    total = 0
    for (a, b), (c, d) in permutations(points, 2):
        for x, y in points:
            side = (c - a) * (y - b) - (d - b) * (x - a)
            if side < 0 or (side == 0 and (x - a) * (x - c) + (y - b) * (y - d) > 0):
                break
        else:
            total += a * d - b * c
    return total


class HullArea(TestCase):
    def test_small_hulls(self):
        self.assertEqual(hullarea.twice_area(2, 0, 24912), 0)
        self.assertEqual(hullarea.twice_area(3, 0, 1479), 0)
        for args in product(range(1, 18), (0, 1), (0, 11, 99, 425, 1479, 7329, 24912, 2**32 - 1)):
            self.assertEqual(hullarea.twice_area(*args), brute(*args), args)

    def test_invalid_inputs(self):
        for args in (*INVALID, (True, 1, 0), (1, False, 0), (1, 1, 0.0)):
            with self.assertRaises(Invalid):
                hullarea.twice_area(*args)
        for pair in ((1024.0, "grid"), (1025, "grid"), (1024, "missing")):
            with self.assertRaises(Invalid):
                hullarea.generate(*pair)

    def test_fixed_answers_and_schedule(self):
        self.assertEqual(set(hullarea.SAMPLES), set(ANSWERS))
        for (n, order), answer in ANSWERS.items():
            raw, output = hullarea.generate(n, order)
            shape = {"grid": 0, "parabola": 1}[order]
            self.assertEqual(raw, f"{n} {shape} 2718281828\n".encode())
            self.assertEqual(output, f"{answer}\n".encode())
        labels = set(hullarea.labels())
        self.assertEqual(len(labels), 24)
        counts = {(key, arm): runs for key in labels for arm, runs in (("native", 8), ("base", 2), ("plus", 2))}
        for cpu in hullarea.trial.CPUS:
            self.assertEqual(Counter(hullarea.schedule(cpu)), counts)

    @skipUnless(which("g++") and which("rustc"), "GCC and Rust required")
    def test_both_methods_in_both_languages(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            plan, cases = hullarea.prepare(root)
            self.assertEqual(plan["samples"], hullarea.STUDY.plan()["samples"])
            self.assertEqual(set(cases), set(hullarea.labels()))
            samples = []
            for n, order in hullarea.SAMPLES:
                raw, answer = hullarea.generate(n, order)
                sample = plan["samples"][f"{n}/{order}"]
                self.assertEqual(sample["stdin"], hullarea.trial.benchmark.sha(raw))
                self.assertEqual(sample["stdout"], hullarea.trial.benchmark.sha(answer))
                samples.append((raw, answer))
            samples.extend((("%d %d %d\n" % args).encode(), f"{brute(*args)}\n".encode()) for args in SMALL)
            bad = [("%d %d %d" % args).encode() for args in INVALID]
            bad.extend((b"", b"1 1", b"-1 1 0", b"1 +1 0", b"1 1 0 0", b"1 1 0x"))
            for build in hullarea.BUILDS:
                for raw, output in samples:
                    p = subprocess.run([root / build], input=raw, capture_output=True, timeout=10, check=True)
                    self.assertEqual((p.stdout, p.stderr), (output, b""), (build, raw))
                for raw in bad:
                    p = subprocess.run([root / build], input=raw, capture_output=True, timeout=10)
                    self.assertGreater(p.returncode, 0, (build, raw))
                    self.assertEqual(p.stdout, b"")
