"""Check the edit oracle, diagonal frontier boundaries and paired input schedule."""
from collections import Counter
from itertools import pairwise, product
from pathlib import Path
from shutil import which
import subprocess
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless
from unittest.mock import patch

from . import edits as study
from .test_common import subsequences
from collect import Invalid


ANSWERS = {768: (12, 1054), 3072: (46, 4170), 6000: (90, 8112)}


class Edits(TestCase):
    def test_exhaustive_small_distances(self):
        # Retain a common word and pay for every other letter on either side.
        sets = {bytes(w): subsequences(w) for n in range(1, 6) for w in product(b"AB", repeat=n)}
        for a, b in product(sets, repeat=2):
            cost = min(len(a) + len(b) - 2 * len(keep) for keep in sets[a] & sets[b])
            self.assertEqual(study.distance(a, b), cost, (a, b))
        for bad in (b"", b"0", b"a", b"A\x80", b"AZ ", b"A" * 6001, "ABC", 5):
            for pair in ((bad, b"A"), (b"A", bad)):
                with self.assertRaises(Invalid):
                    study.distance(*pair)

    def test_sample_pairs(self):
        self.assertEqual(study.SAMPLES, tuple(product(ANSWERS, ("near", "far"))))
        previous = b"", b""
        for n, (near, far) in ANSWERS.items():
            near_data, near_out = study.generate(n, "near")
            far_data, far_out = study.generate(n, "far")
            self.assertEqual((near_out, far_out), (f"{near}\n".encode(), f"{far}\n".encode()))
            a, b, end = near_data.split(b"\n")
            x, y, other_end = far_data.split(b"\n")
            self.assertEqual((a, end, other_end), (x, b"", b""))
            self.assertEqual((len(a), len(b), len(y)), (n, n, n))
            self.assertTrue(a.startswith(previous[0]) and y.startswith(previous[1]))
            previous = a, y
            for i in range(0, n, 128):
                block = a[i:i + 128]
                self.assertEqual(b[i:i + 128], block[1:] + block[:1])
            self.assertLessEqual(near, 2 * ((n + 127) // 128))
            self.assertGreater(far, n)
        for args in ((0, "near"), (6000.0, "far"), (3072, "same")):
            with self.assertRaises(Invalid):
                study.generate(*args)

    def test_schedule_and_pairings(self):
        labels = set(study.labels())
        self.assertEqual(len(labels), 24)
        self.assertTrue(study.STUDY.isolated_timer)
        expected = {(key, arm): count for key in labels
                    for arm, count in (("native", 8), ("base", 2), ("plus", 2))}
        first, second = map(study.schedule, study.trial.CPUS)
        self.assertEqual(Counter(first), expected)
        self.assertEqual(second, first[:192][::-1] + first[192:240][::-1] + first[240:][::-1])

        def collect(_, pairs, *, choices=False):
            rows = list(pairs)
            self.assertEqual(len(rows), len(set(rows)))
            for a, b in rows:
                self.assertTrue(a in labels and b in labels)
                self.assertEqual(choices, a.split("/")[0] != b.split("/")[0])
            return set(rows)

        with patch.object(study.trial, "contrasts", collect):
            groups = study.comparisons(None)
        for c in ("gcc", "rust"):
            self.assertEqual(groups["by_compiler"][c],
                             {(f"{c}-row/{n}/{o}", f"{c}-myers/{n}/{o}") for n, o in study.SAMPLES})
        self.assertEqual(groups["methods"], set.union(*groups["by_compiler"].values()))
        self.assertEqual(groups["orders"], {(f"{b}/{n}/near", f"{b}/{n}/far") for b, n in
                                            product(study.BUILDS, study.SIZES)})
        self.assertEqual(groups["sizes"], {(f"{b}/{n}/{o}", f"{b}/{m}/{o}") for b, (n, m), o in
                                           product(study.BUILDS, pairwise(study.SIZES), study.ORDERS)})

    @skipUnless(which("g++") and which("rustc"), "requires GCC and Rust")
    def test_frontier_edges(self):
        pairs = [(b"A", b"A"), (b"A", b"Z"), (b"A", b"B" * 64), (b"A" * 129, b"A"),
                 (b"ABCBDAB", b"BDCABA"), (b"ABB", b"BAB"), (b"ABC", b"ACBD"),
                 (b"AB" * 63, b"BA" * 63), (b"XYZ" * 43, b"Q" * 17 + b"XYZ" * 43),
                 (b"Y" * 6000, b"Y" * 6000), (b"Y" * 5999 + b"A", b"Y" * 6000)]
        bad = (b"", b"A", b"A B C", b"a AZ", b"A 0", b"A B\0", b"A \x99",
               b"AB " + b"A" * 6001, b"A" * 6001 + b" Z")
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            study.trial.prepare(root, ("edits.cpp", "edits.rs"), study.COMMANDS, ())
            for build in study.BUILDS:
                for a, b in pairs:
                    data = a + b"\n" + b + b"\n"
                    answer = f"{study.distance(a, b)}\n".encode("ascii")
                    run = subprocess.run([root / build], input=data, capture_output=True, timeout=10)
                    self.assertEqual((run.returncode, run.stdout, run.stderr), (0, answer, b""),
                                     (build, len(a), len(b)))
                for data in bad:
                    run = subprocess.run([root / build], input=data, capture_output=True, timeout=10)
                    self.assertNotEqual(run.returncode, 0, (build, data[:20]))
                    self.assertEqual(run.stdout, b"")
