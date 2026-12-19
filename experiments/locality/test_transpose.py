"""Check matrix order, padding, incomplete tiles, wraparound and all paired inputs."""
from collections import Counter
from itertools import pairwise, product
from pathlib import Path
from shutil import which
import subprocess
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless
from unittest.mock import patch

from . import transpose as study
from collect import Invalid


INVALID = ((0, 1, 0, 0), (2049, 1, 0, 0), (1, 0, 0, 0), (1, 2049, 0, 0),
           (1, 1, 2, 0), (1, 1, -1, 0), (1, 1, 0, -1), (1, 1, 0, 2**32))
SHAPES = ((1, 1), (1, 65), (65, 1), (2, 3), (3, 2), (32, 32), (31, 33), (33, 65), (64, 97))


def brute(rows, cols, seed):
    """Build the rows, transpose with zip and retain the unbounded checksum."""
    matrix = []
    for _ in range(rows):
        row = []
        for _ in range(cols):
            seed = (seed + 2654435761) % 2**32
            row.append(seed)
        matrix.append(row)
    values = (x for column in zip(*matrix, strict=True) for x in column)
    return sum(k * x for k, x in enumerate(values, 1))


class Transpose(TestCase):
    def test_rectangles_and_overflow(self):
        self.assertEqual(study.checksum(2, 3, 0), 47892849014)
        self.assertNotEqual(study.checksum(2, 3, 0), study.checksum(3, 2, 0))
        for (r, c), seed in product(SHAPES, (0, 2**32 - 1, study.SEED)):
            self.assertEqual(study.checksum(r, c, seed), brute(r, c, seed) % 2**64)
        total = brute(301, 503, study.SEED)
        self.assertGreater(total, 2**64)
        self.assertEqual(study.checksum(301, 503, study.SEED), total % 2**64)
        for rows, cols, pad, seed in INVALID:
            if pad in (0, 1):
                with self.assertRaises(Invalid):
                    study.checksum(rows, cols, seed)

    def test_padding_only_changes_stride(self):
        self.assertEqual(study.SAMPLES, tuple(product((256, 1024, 2048), (0, 1))))
        plan = study.STUDY.plan()
        for n in study.SIZES:
            plain, padded = [study.generate(n, pad) for pad in (0, 1)]
            self.assertEqual(plain[1], padded[1])
            for pad, (text, answer) in enumerate((plain, padded)):
                self.assertEqual(text, f"{3 * n // 4} {n} {pad} 1123093411\n".encode())
                self.assertEqual(plan["samples"][f"{n}/{pad}"],
                                 dict(stdin=study.trial.benchmark.sha(text), size=len(text),
                                      stdout=study.trial.benchmark.sha(answer)))
        for args in ((256, 2), (512, 0)):
            with self.assertRaises(Invalid):
                study.generate(*args)

    def test_comparisons_and_two_cores(self):
        labels = set(study.labels())
        self.assertEqual(len(labels), 24)
        expected = {(label, arm): n for label in labels
                    for arm, n in (("native", 8), ("base", 2), ("plus", 2))}
        a, b = map(study.schedule, study.trial.CPUS)
        self.assertEqual(Counter(a), expected)
        self.assertEqual(b, a[:192][::-1] + a[192:240][::-1] + a[240:][::-1])

        def collect(_, pairs, *, choices=False):
            pairs = list(pairs)
            self.assertEqual(len(pairs), len(set(pairs)))
            for first, second in pairs:
                self.assertIn(first, labels)
                self.assertIn(second, labels)
                self.assertEqual(choices, first.split("/")[0] != second.split("/")[0])
            return set(pairs)

        with patch.object(study.trial, "contrasts", collect):
            groups = study.comparisons(None)
        for c in ("gcc", "rust"):
            self.assertEqual(groups["by_compiler"][c],
                             {(f"{c}-plain/{n}/{p}", f"{c}-blocked/{n}/{p}") for n, p in study.SAMPLES})
        self.assertEqual(groups["methods"], set.union(*groups["by_compiler"].values()))
        self.assertEqual(groups["strides"], {(f"{b}/{n}/0", f"{b}/{n}/1") for b, n in
                                             product(study.BUILDS, study.SIZES)})
        self.assertEqual(groups["sizes"], {(f"{b}/{n}/{p}", f"{b}/{m}/{p}") for b, (n, m), p in
                                           product(study.BUILDS, pairwise(study.SIZES), study.PADDING)})

    @skipUnless(which("g++") and which("rustc"), "requires the GCC and Rust toolchains")
    def test_all_compiled_builds(self):
        cases = []
        for (r, c), pad in product((*SHAPES, (301, 503)), (0, 1)):
            seed = 2**32 - 1
            cases.append((f"{r} {c} {pad} {seed}\n".encode(), f"{brute(r, c, seed) % 2**64}\n".encode()))
        bad = [f"{r} {c} {p} {s}\n".encode() for r, c, p, s in INVALID]
        bad.extend((b"", b"1 1 0", b"1 1 0 0x1", b"1 1 0 0 extra", b"+1 1 0 0"))
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            study.trial.prepare(root, ("transpose.cpp", "transpose.rs"), study.COMMANDS, ())
            for build in study.BUILDS:
                for data, output in cases:
                    result = subprocess.run([root / build], input=data, capture_output=True, timeout=10)
                    self.assertEqual((result.returncode, result.stdout, result.stderr), (0, output, b""), (build, data))
                for data in bad:
                    result = subprocess.run([root / build], input=data, capture_output=True, timeout=10)
                    self.assertNotEqual(result.returncode, 0, (build, data))
                    self.assertEqual(result.stdout, b"")
