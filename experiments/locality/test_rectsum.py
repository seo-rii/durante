"""Check the rectangle oracle and both native methods by adding individual cells."""
from itertools import product
from pathlib import Path
from shutil import which
import subprocess
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless

from . import rectsum
from collect import Invalid


N, SEED = 131072, 0x5BA46DA321FE70C9
MAX = 2**64 - 1
MODES = ("central", "global")
INVALID = ((0, 1, "central", 1), (N + 1, 1, "global", 1), (1, 0, "global", 1),
           (1, 1025, "central", 1), (1, 64, "GLOBAL", 1), (1, 64, "other", 1),
           (1, 64, "central", -1), (1, 64, "global", MAX + 1))


def explicit(n, side, mode, seed):
    def draw():
        nonlocal seed
        seed = (seed * 2862933555777941757 + 3037000493) % 2**64
        return seed

    grid = [[draw() // 2**56 for _ in range(side)] for _ in range(side)]
    span = side if mode == "global" else min(64, side)
    start = (side - span) // 2
    answer = 0
    for _ in range(n):
        position, shape = divmod(draw(), 2**32)
        y, x = divmod(position, 65536)
        h, w = divmod(shape // 2**22, 64)
        height, width = min(h + 1, side), min(w + 1, side)
        top = start + y * (span + 1 - height) // 65536
        left = start + x * (span + 1 - width) // 65536
        for row in grid[top:top + height]:
            answer += sum(row[left:left + width])
    return answer


class RectangleSums(TestCase):
    def test_smallest_and_largest_rectangles_include_edge_cells(self):
        for side, mode, last in ((1, "global", (0, 0, 1, 1)), (7, "central", (0, 0, 7, 7)),
                                 (128, "global", (112, 64, 128, 128)), (128, "central", (80, 32, 96, 96))):
            first, second = rectsum.rectangles(2, side, mode, iter((0, MAX)))
            offset = 32 if mode == "central" and side == 128 else 0
            self.assertEqual(first, (offset, offset, offset + 1, offset + 1))
            self.assertEqual(second, last)

    def test_explicit_sums_on_both_sides_of_the_window_size(self):
        for args in product((1, 37), (1, 3, 16, 63, 64, 65, 129), MODES, (0, SEED, MAX)):
            self.assertEqual(rectsum.solve(*args), explicit(*args), args)

    def test_invalid_parameters_and_samples(self):
        for args in (*INVALID, (True, 1, "central", 0), (1, 1.0, "global", 0), (1, 1, "global", False)):
            with self.assertRaises(Invalid):
                rectsum.solve(*args)
        for sample in ((128.0, "central"), (64, "global"), (1024, "other")):
            with self.assertRaises(Invalid):
                rectsum.generate(*sample)

    def test_registered_inputs_and_integer_bounds(self):
        self.assertEqual(rectsum.SAMPLES, tuple(product((128, 256, 512, 1024), MODES)))
        self.assertEqual(len(set(rectsum.labels())), 32)
        self.assertLess(1024 * 1024 * 255, 2**28)
        self.assertLess(N * 16 * 64 * 255, 2**35)
        for side in rectsum.SIZES:
            answers = set()
            for mode in MODES:
                text, answer = rectsum.generate(side, mode)
                self.assertEqual(text, f"{N} {side} {mode} {SEED}\n".encode())
                self.assertEqual(answer, b"%d\n" % int(answer))
                self.assertTrue(0 < int(answer) <= N * 16 * 64 * 255)
                answers.add(answer)
            self.assertEqual(len(answers), 2)

    @skipUnless(which("g++") and which("rustc"), "GCC and Rust required")
    def test_four_registered_binaries_and_strict_inputs(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            plan, cases = rectsum.prepare(root)
            self.assertEqual(plan, rectsum.STUDY.plan())
            self.assertEqual(set(cases), set(rectsum.labels()))
            self.assertEqual(set(rectsum.BUILDS), {"gcc-integral", "gcc-rows", "rust-integral", "rust-rows"})
            good = [rectsum.generate(*sample) for sample in rectsum.SAMPLES]
            good.append((b"0131072\t01\vglobal\r\n00", b"0\n"))
            for args in product((1, 37), (1, 17, 65), MODES, (0, MAX)):
                good.append((("%d %d %s %d\n" % args).encode(), b"%d\n" % explicit(*args)))
            bad = [("%d %d %s %d\n" % args).encode() for args in INVALID]
            bad.extend((b"", b"1 1 global", b"1 1 global 0 2", b"1 1 central 0x", b"1 1 central 0\0"))
            for field, value in product((0, 1, 3), (b"+1", b"-1", b"18446744073709551617")):
                tokens = [b"1", b"1", b"global", b"0"]
                tokens[field] = value
                bad.append(b" ".join(tokens))
            for build in rectsum.BUILDS:
                for text, answer in good:
                    p = subprocess.run([root / build], input=text, capture_output=True, timeout=10, check=True)
                    self.assertEqual((p.stdout, p.stderr), (answer, b""), (build, text))
                for text in bad:
                    p = subprocess.run([root / build], input=text, capture_output=True, timeout=10)
                    self.assertEqual((p.returncode, p.stdout), (1, b""), (build, text))
