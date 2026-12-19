"""Cross-check the rectangle oracle, reconstruction loops and layout pairs."""
from collections import Counter
from itertools import pairwise, product
from pathlib import Path
from shutil import which
import subprocess
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless
from unittest.mock import patch

from . import canvas as study
from collect import Invalid


ANSWERS = {
    128: b"317786209 16078050798\n",
    512: b"5139497283 3958244352443\n",
    2048: b"84245858653 1060973580413877\n",
}
# Two adjacent halves share a boundary where opposite updates must cancel.
HALVES = ((4, 2, 1106), (4, 2, 930))  # top/bottom and left/right
NESTED = (4, 2, 2913)  # the full canvas and its central 2 by 2 square
SMALL = ((1, 0, 0), (1, 1024, 1), (2, 1, 5), (3, 2, 0), (3, 2, 1),
         *HALVES, NESTED, (7, 47, 42), (17, 120, 2**32 - 1))
INVALID = ((0, 1, 0, 1), (2049, 2, 1, 3), (8, 1025, 0, 1), (5, 3, 2, 6), (2, 0, 1, 2**32))


def paint(n, k, seed):
    """Mark each covered cell individually, including both rectangle endpoints."""
    cells = [0] * (n * n)
    for _ in range(k):
        points = []
        for _ in range(4):
            seed = (0x19660d * seed + 0x3c6ef35f) & 0xffffffff
            points.append((seed // 65536) % n)
        y, v, x, u = points
        for row in range(min(y, v), max(y, v) + 1):
            for col in range(min(x, u), max(x, u) + 1):
                cells[row * n + col] += 1
    return sum(t * t for t in cells), sum(i * t for i, t in enumerate(cells, 1))


class Canvas(TestCase):
    def test_independent_small_grids(self):
        for args in product(range(1, 10), range(13), (0, 1, 37, 2**32 - 1)):
            self.assertEqual(study.answers(*args), paint(*args), args)
        self.assertEqual(study.answers(1, 1024, 1), (1024**2, 1024))
        # Two rectangles in the rightmost column overlap at the middle cell.
        self.assertEqual(study.answers(3, 2, 0), (1 + 4 + 1, 3 + 2 * 6 + 9))

    def test_shared_and_interior_corners(self):
        for args in HALVES:
            self.assertEqual(study.answers(*args), (16, sum(range(1, 17))))
        self.assertEqual(study.answers(*NESTED), (12 + 4 * 4, sum(range(1, 17)) + 6 + 7 + 10 + 11))

    def test_invalid_parameters(self):
        for args in ((0, 1, 2), (2049, 1, 2), (1, -1, 1), (1, 1025, 2), (3, 0, -1), (4, 4, 2**32),
                     (True, 1, 0), (1, False, 0), (1, 1, 0.0)):
            with self.assertRaises(Invalid):
                study.answers(*args)
        for args in ((64, "packed"), (128.0, "padded"), (2048, "unknown")):
            with self.assertRaises(Invalid):
                study.generate(*args)

    def test_layout_changes_only_the_stride(self):
        self.assertEqual(study.SAMPLES, tuple(product(ANSWERS, ("packed", "padded"))))
        expected = {}
        for n, order in study.SAMPLES:
            text, answer = study.generate(n, order)
            self.assertEqual(text, f"{n} 1024 {int(order == 'padded')} 608135816\n".encode())
            self.assertEqual(answer, ANSWERS[n])
            expected[f"{n}/{order}"] = dict(stdin=study.trial.benchmark.sha(text), size=len(text),
                                             stdout=study.trial.benchmark.sha(answer))
        plan = study.STUDY.plan()
        self.assertEqual((plan["rectangles"], plan["seed"]), (1024, 608135816))
        self.assertEqual(plan["samples"], expected)

    def test_schedule_and_comparisons(self):
        labels = set(study.labels())
        self.assertEqual(len(labels), 24)
        self.assertTrue(study.STUDY.isolated_timer)
        expected = {(label, arm): k for label in labels for arm, k in (("native", 8), ("base", 2), ("plus", 2))}
        a, b = map(study.schedule, study.trial.CPUS)
        self.assertEqual(Counter(a), expected)
        self.assertEqual(b, a[:192][::-1] + a[192:240][::-1] + a[240:][::-1])

        def collect(_, pairs, *, choices=False):
            rows = list(pairs)
            self.assertEqual(len(rows), len(set(rows)))
            for left, right in rows:
                self.assertIn(left, labels)
                self.assertIn(right, labels)
                self.assertEqual(choices, left.split("/")[0] != right.split("/")[0])
            return set(rows)

        with patch.object(study.trial, "contrasts", collect):
            groups = study.comparisons(None)
        for c in ("gcc", "rust"):
            self.assertEqual(groups["by_compiler"][c],
                             {(f"{c}-split/{n}/{o}", f"{c}-fused/{n}/{o}") for n, o in study.SAMPLES})
        self.assertEqual(groups["methods"], set.union(*groups["by_compiler"].values()))
        self.assertEqual(groups["orders"], {(f"{b}/{n}/packed", f"{b}/{n}/padded")
                                            for b, n in product(study.BUILDS, study.SIZES)})
        self.assertEqual(groups["sizes"], {(f"{b}/{n}/{o}", f"{b}/{m}/{o}") for b, (n, m), o in
                                           product(study.BUILDS, pairwise(study.SIZES), study.ORDERS)})

    @skipUnless(which("g++") and which("rustc"), "requires GCC and Rust")
    def test_all_four_builds(self):
        cases = [study.generate(*sample) for sample in study.SAMPLES]
        for n, k, seed in SMALL:
            squares, weighted = paint(n, k, seed)
            for pad in (0, 1):
                cases.append((f"{n} {k} {pad} {seed}\n".encode(), f"{squares} {weighted}\n".encode()))
        bad = [" ".join(map(str, args)).encode() for args in INVALID]
        bad.extend((b"", b"1 1 0", b"+2 4 0 1", b"2 4 -1 0", b"2 4 0 0x20", b"1 1 0 1 extra"))
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            study.trial.prepare(root, ("canvas.cpp", "canvas.rs"), study.COMMANDS, ())
            for build in study.BUILDS:
                for raw, answer in cases:
                    result = subprocess.run([root / build], input=raw, capture_output=True, timeout=10)
                    self.assertEqual((result.returncode, result.stdout, result.stderr), (0, answer, b""), (build, raw))
                for raw in bad:
                    result = subprocess.run([root / build], input=raw, capture_output=True, timeout=10)
                    self.assertNotEqual(result.returncode, 0, (build, raw))
                    self.assertEqual(result.stdout, b"")
