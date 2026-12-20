"""Verify half-open coverage for every depth on small horizons and in all four builds."""
from itertools import product
from pathlib import Path
from shutil import which
import subprocess
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless
from unittest.mock import patch

from . import coverage
from collect import Invalid


N, SEED = 131072, 0xD792085B4F13BE67
MAX = 2**64 - 1
MODES = ("clustered", "uniform")
INVALID = ((0, 16, 1, "uniform", 1), (N + 1, 16, 1, "uniform", 1),
           (1, 0, 1, "clustered", 1), (1, 1048577, 1, "clustered", 1),
           (8, 16, 0, "uniform", 1), (8, 16, 9, "uniform", 1),
           (1, 16, 1, "other", 1), (1, 16, 1, "uniform", 0))


def small(n, horizon, mode, seed):
    """Generate intervals independently, leaving the right endpoints unclipped."""
    span = -(-horizon // 4) if mode == "clustered" else horizon
    events = []
    for _ in range(n):
        for shift in (-12, 25, -27):
            seed ^= seed << shift if shift > 0 else seed >> -shift
            seed %= 2**64
        word = seed * 2685821657736338717 % 2**64
        start = word // 2**32 * span // 2**32
        events.append((start, start + 1 + word // 2**27 % 32))
    return events


def depths(horizon, events):
    return [sum(a <= t < b for a, b in events) for t in range(horizon)]


class Coverage(TestCase):
    def test_tied_endpoints_and_duplicates(self):
        events = [(0, 2), (2, 4), (2, 4), (1, 2), (4, 5)]
        with patch.object(coverage, "intervals", return_value=events):
            self.assertEqual([coverage.solve(5, 6, k, "uniform", 1) for k in range(1, 6)], [5, 3, 0, 0, 0])

    def test_small_horizons_at_every_threshold(self):
        for n, h, mode, seed in product((1, 3, 11), (1, 2, 5, 17, 64), MODES, (1, SEED, MAX)):
            events = small(n, h, mode, seed)
            self.assertEqual(list(coverage.intervals(n, h, mode, seed)), [(a, min(b, h)) for a, b in events])
            counts = depths(h, events)
            for k in range(1, n + 1):
                args = n, h, k, mode, seed
                self.assertEqual(coverage.solve(*args), sum(v >= k for v in counts), args)

    def test_invalid_parameters_and_samples(self):
        for args in INVALID:
            with self.assertRaises(Invalid):
                coverage.solve(*args)
        for field, value in product((0, 1, 2, 4), (True, 1.0, -1, MAX + 1)):
            args = [1, 1, 1, "uniform", 1]
            args[field] = value
            with self.assertRaises(Invalid):
                coverage.solve(*args)
        for sample in ((8192.0, "uniform"), (1, "clustered"), (8192, "other")):
            with self.assertRaises(Invalid):
                coverage.generate(*sample)

    def test_registered_horizons_have_partial_coverage(self):
        limits = {8192: 264, 32768: 66, 131072: 17, 1048576: 2}
        self.assertEqual(coverage.SAMPLES, tuple(product(limits, MODES)))
        self.assertEqual(coverage.METHODS, ("dense", "sweep"))
        self.assertEqual(len(set(coverage.labels())), 32)
        for h, k in limits.items():
            answers = set()
            for mode in MODES:
                text, answer = coverage.generate(h, mode)
                self.assertEqual(text, f"{N} {h} {k} {mode} {SEED}\n".encode())
                self.assertEqual(answer, b"%d\n" % int(answer))
                self.assertTrue(0 < int(answer) < h)
                answers.add(answer)
            self.assertEqual(len(answers), 2)

    @skipUnless(which("g++") and which("rustc"), "GCC and Rust required")
    def test_four_binaries_and_strict_inputs(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            plan, cases = coverage.prepare(root)
            self.assertEqual(plan, coverage.STUDY.plan())
            self.assertEqual(set(cases), set(coverage.labels()))
            self.assertEqual(set(coverage.BUILDS), {"gcc-dense", "gcc-sweep", "rust-dense", "rust-sweep"})
            good = [coverage.generate(*sample) for sample in coverage.SAMPLES]
            good.append((b"0131072\t01 131072\nuniform 0001", b"1\n"))
            for h, mode, seed in product((7, 64), MODES, (1, MAX)):
                counts = depths(h, small(128, h, mode, seed))
                for k in (1, 32, 128):
                    text = f"128 {h} {k} {mode} {seed}\n".encode()
                    good.append((text, b"%d\n" % sum(v >= k for v in counts)))
            bad = [("%d %d %d %s %d\n" % args).encode() for args in INVALID]
            bad.extend((b"", b"1 1 1 uniform", b"1 1 1 uniform 1 x", b"1 1 1 uniform 1x", b"1 1 1 uniform 1\0"))
            for field, value in product((0, 1, 2, 4), (b"+1", b"-1", b"18446744073709551617")):
                tokens = [b"1", b"1", b"1", b"uniform", b"1"]
                tokens[field] = value
                bad.append(b" ".join(tokens))
            for build in coverage.BUILDS:
                for text, answer in good:
                    p = subprocess.run([root / build], input=text, capture_output=True, timeout=10, check=True)
                    self.assertEqual((p.stdout, p.stderr), (answer, b""), (build, text))
                for text in bad:
                    p = subprocess.run([root / build], input=text, capture_output=True, timeout=10)
                    self.assertEqual((p.returncode, p.stdout), (1, b""), (build, text))
