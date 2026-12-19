"""Check dense products, padding invariance, registered builds and paired comparisons."""
from collections import Counter
from itertools import pairwise, product
from pathlib import Path
from shutil import which
import subprocess
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless
from unittest.mock import patch

from . import bilinear as study
from collect import Invalid


ANSWERS = {
    96: b"737948429 2546131621\n",
    256: b"3376848487 2484422197\n",
    512: b"3836866632 2295993269\n",
}
INVALID = ((0, 0, 0), (513, 1, 0), (4, 2, 0), (4, -1, 0), (4, 0, -1), (4, 1, 2**32))


def brute(n, seed):
    """Build every cell of the product before evaluating either checksum."""
    mask = 2**32 - 1
    data = []
    for x in range(seed, seed + 2 * n**2):
        v = ((x & mask) * 2654435769) & mask
        v = ((v ^ (v >> 16)) * 2246822507) & mask
        data.append(v ^ (v >> 13))
    rows = [data[i:i + n] for i in range(0, len(data), n)]
    columns = list(zip(*rows[n:], strict=True))
    cells = [[sum(a * b for a, b in zip(row, col, strict=True)) & mask for col in columns]
             for row in rows[:n]]
    fingerprint = sum((2 * i + 1) * (2 * j + 3) * cells[i][j] for i, j in product(range(n), repeat=2))
    return fingerprint & mask, sum(cells[i][i] for i in range(n)) & mask


class Bilinear(TestCase):
    def test_full_products(self):
        for n, seed in product((*range(1, 10), 16, 31, 32, 33), (0, 1, 91, study.SEED, 2**32 - 1)):
            self.assertEqual(study.checksums(n, seed), brute(n, seed), (n, seed))
        self.assertEqual(study.checksums(3, 2**32 - 1), (642756797, 917664470))

    def test_invalid_inputs(self):
        study.checksums(1, 0)
        for args in ((True, 0), (1.0, 0), (1, False), (0, 1), (513, 0), (4, -1), (4, 2**32)):
            with self.assertRaises(Invalid):
                study.checksums(*args)
        for args in ((32, "packed"), (96.0, "packed"), (512, "wide")):
            with self.assertRaises(Invalid):
                study.generate(*args)

    def test_frozen_pairs(self):
        self.assertEqual(study.SAMPLES, tuple(product(ANSWERS, ("packed", "padded"))))
        for n, answer in ANSWERS.items():
            for pad, order in enumerate(("packed", "padded")):
                self.assertEqual(study.generate(n, order), (f"{n} {pad} 3493492193\n".encode(), answer))

    def test_registered_inputs(self):
        plan = study.STUDY.plan()
        self.assertEqual((plan["padding"], plan["seed"]), ([0, 1], 3493492193))
        self.assertEqual(set(plan["samples"]), {f"{n}/{o}" for n, o in study.SAMPLES})
        for n, order in study.SAMPLES:
            text, answer = study.generate(n, order)
            self.assertEqual(plan["samples"][f"{n}/{order}"],
                             dict(stdin=study.trial.benchmark.sha(text), size=len(text),
                                  stdout=study.trial.benchmark.sha(answer)))

    def test_schedule_and_pairings(self):
        labels = set(study.labels())
        self.assertEqual(len(labels), 24)
        self.assertTrue(study.STUDY.isolated_timer)
        expected = {(label, arm): n for label in labels for arm, n in (("native", 8), ("base", 2), ("plus", 2))}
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
                             {(f"{c}-dot/{n}/{o}", f"{c}-row/{n}/{o}") for n, o in study.SAMPLES})
        self.assertEqual(groups["methods"], set.union(*groups["by_compiler"].values()))
        self.assertEqual(groups["orders"], {(f"{b}/{n}/packed", f"{b}/{n}/padded") for b, n in
                                            product(study.BUILDS, study.SIZES)})
        self.assertEqual(groups["sizes"], {(f"{b}/{n}/{o}", f"{b}/{m}/{o}") for b, (n, m), o in
                                           product(study.BUILDS, pairwise(study.SIZES), study.ORDERS)})

    @skipUnless(which("g++") and which("rustc"), "requires GCC and Rust")
    def test_compiled_builds(self):
        cases = []
        for n, seed in ((1, 1), (2, 0), (3, 2**32 - 1), (16, 91), (33, 7)):
            total, trace = brute(n, seed)
            for pad in (0, 1):
                cases.append((f"{n} {pad} {seed}\n".encode(), f"{total} {trace}\n".encode()))
        cases.extend(study.generate(*s) for s in study.SAMPLES)
        bad = [" ".join(map(str, args)).encode() + b"\n" for args in INVALID]
        bad.extend((b"", b"3 1", b"+1 1 0", b"1 1 0x10", b"1 0 0 extra"))
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            study.trial.prepare(root, ("bilinear.cpp", "bilinear.rs"), study.COMMANDS, ())
            for build in study.BUILDS:
                for data, answer in cases:
                    result = subprocess.run([root / build], input=data, capture_output=True, timeout=10)
                    self.assertEqual((result.returncode, result.stdout, result.stderr), (0, answer, b""), (build, data))
                for data in bad:
                    result = subprocess.run([root / build], input=data, capture_output=True, timeout=10)
                    self.assertNotEqual(result.returncode, 0, (build, data))
                    self.assertEqual(result.stdout, b"")
