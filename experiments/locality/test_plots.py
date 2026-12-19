"""Check both empty-rectangle solvers and the bitset oracle by exhaustive small grids."""
from collections import Counter
from itertools import pairwise, product
from pathlib import Path
from shutil import which
import subprocess
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless
from unittest.mock import patch

from . import plots as study
from collect import Invalid


ANSWERS = {
    128: (b"128 463104\n", b"20 103101\n"),
    512: (b"128 7160832\n", b"20 1571417\n"),
    2048: (b"128 113577984\n", b"22 25535693\n"),
}


def cell(y, x, w, mode, seed):
    """Generate one cell by its coordinates, independently of the row builder."""
    side, column = divmod(x, w // 2)
    if not mode:
        return (y // 8 + column // 8 + side) % 2 == 0
    group, shift = divmod(column, 32)
    u = (seed + 16 * y + group) & 0xffffffff
    u = ((u ^ (u >> 16)) * 2146121005) & 0xffffffff
    u = ((u ^ (u >> 15)) * 2221713035) & 0xffffffff
    return ((u ^ (u >> 16)) >> shift) & 1 != side


def brute(h, w, mode, seed):
    """Enumerate all four boundaries. A prefix sum counts occupied cells."""
    blocked = [[0] * (w + 1)]
    areas = []
    for y in range(h):
        curr = [0]
        count = 0
        for x in range(w):
            count += not cell(y, x, w, mode, seed)
            curr.append(blocked[-1][x + 1] + count)
        area = 0
        for top, prev in enumerate(blocked):
            for left in range(w):
                for right in range(left + 1, w + 1):
                    if curr[right] - curr[left] == prev[right] - prev[left]:
                        area = max(area, (y + 1 - top) * (right - left))
        areas.append(area)
        blocked.append(curr)
    return max(areas), sum(i * value for i, value in enumerate(areas, 1))


class Plots(TestCase):
    def test_exhaustive_rectangles(self):
        self.assertEqual(study.answers(3, 4, 0, 0), (6, 28))
        self.assertEqual(study.answers(3, 4, 1, 0), (2, 12))
        for shape in product(range(1, 11), (2, 4, 8, 18), (0, 1), (0, 1, study.SEED, 2**32 - 1)):
            self.assertEqual(study.answers(*shape), brute(*shape), shape)
        for shape in product((1, 3), (62, 64, 66), (0, 1), (0, 2**32 - 1)):
            self.assertEqual(study.answers(*shape), brute(*shape), shape)

    def test_equal_density_and_partial_words(self):
        for y, w, mode in product((0, 7, 8, 15, 16, 2047), (2, 30, 34, 62, 66, 1024), (0, 1)):
            bits = study.row_mask(y, w, mode, study.SEED)
            self.assertEqual(bits.bit_count(), w // 2)
            self.assertEqual(bits, sum(1 << x for x in range(w) if cell(y, x, w, mode, study.SEED)))
        self.assertNotEqual(study.row_mask(0, 1024, 0, study.SEED), study.row_mask(0, 1024, 1, study.SEED))

    def test_unknown_samples_and_invalid_shapes(self):
        for args in ((0, 2, 0, 0), (2049, 2, 0, 0), (1, 0, 0, 0), (1, 3, 0, 0), (1, 1026, 0, 0),
                     (1, 2, 2, 0), (1, 2, 0, -1), (1, 2, 0, 2**32), (True, 2, 0, 0), (2, 2, False, 0)):
            with self.assertRaises(Invalid):
                study.answers(*args)
        for args in ((128.0, "tiles"), (2048, "other"), (1024, "mixed")):
            with self.assertRaises(Invalid):
                study.generate(*args)

    def test_registered_answers(self):
        self.assertEqual(study.SAMPLES, tuple(product(ANSWERS, ("tiles", "mixed"))))
        plan = study.STUDY.plan()
        self.assertEqual((plan["width"], plan["seed"]), (1024, 1779033703))
        self.assertEqual(set(plan["samples"]), {f"{n}/{o}" for n, o in study.SAMPLES})
        for n, order in study.SAMPLES:
            raw, answer = study.generate(n, order)
            mode = int(order == "mixed")
            self.assertEqual((raw, answer), (f"{n} 1024 {mode} 1779033703\n".encode(), ANSWERS[n][mode]))
            self.assertEqual(plan["samples"][f"{n}/{order}"],
                             dict(stdin=study.trial.benchmark.sha(raw), size=len(raw),
                                  stdout=study.trial.benchmark.sha(answer)))

    def test_build_and_input_comparisons(self):
        labels = set(study.labels())
        self.assertEqual(len(labels), 24)
        self.assertTrue(study.STUDY.isolated_timer)
        a, b = map(study.schedule, study.trial.CPUS)
        self.assertEqual(Counter(a), {(label, arm): count for label in labels for arm, count in
                                      (("native", 8), ("base", 2), ("plus", 2))})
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
                             {(f"{c}-stack/{n}/{o}", f"{c}-bounds/{n}/{o}") for n, o in study.SAMPLES})
        self.assertEqual(groups["methods"], set.union(*groups["by_compiler"].values()))
        self.assertEqual(groups["orders"], {(f"{b}/{n}/tiles", f"{b}/{n}/mixed")
                                            for b, n in product(study.BUILDS, study.SIZES)})
        self.assertEqual(groups["sizes"], {(f"{b}/{n}/{o}", f"{b}/{m}/{o}") for b, (n, m), o in
                                           product(study.BUILDS, pairwise(study.SIZES), study.ORDERS)})

    @skipUnless(which("g++") and which("rustc"), "requires GCC and Rust")
    def test_all_four_builds(self):
        cases = [study.generate(*sample) for sample in study.SAMPLES]
        for h, w, seed in ((1, 2, 0), (17, 2, 9), (10, 34, 1), (3, 66, 2**32 - 1), (1, 1024, 7)):
            for mode in (0, 1):
                best, weighted = brute(h, w, mode, seed)
                raw = f"{h} {w} {mode} {seed}\n".encode()
                cases.append((raw, f"{best} {weighted}\n".encode()))
        invalid = (b"", b"1 2 0", b"1 2 0 0 extra", b"1 2 0 0x11", b"+1 2 0 0", b"1 2 0 -1", b"0 2 0 0",
                   b"1 0 0 0", b"1 3 0 0", b"2049 2 0 0", b"1 1026 0 0", b"1 2 2 0", b"1 2 1 4294967296")
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            study.trial.prepare(root, ("plots.cpp", "plots.rs"), study.COMMANDS, ())
            for build in study.BUILDS:
                for data, answer in cases:
                    result = subprocess.run([root / build], input=data, capture_output=True, timeout=10)
                    self.assertEqual((result.returncode, result.stdout, result.stderr), (0, answer, b""), (build, data))
                for data in invalid:
                    result = subprocess.run([root / build], input=data, capture_output=True, timeout=10)
                    self.assertNotEqual(result.returncode, 0, (build, data))
                    self.assertEqual(result.stdout, b"")
