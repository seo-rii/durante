"""Check the LCS oracle and the four builds at word and carry boundaries."""
from collections import Counter
from itertools import combinations, pairwise, product
from pathlib import Path
from shutil import which
import subprocess
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless
from unittest.mock import patch

from . import common
from collect import Invalid


def subsequences(word):
    return {bytes(letters) for n in range(len(word) + 1) for letters in combinations(word, n)}


class Common(TestCase):
    def test_small_exhaustive_oracle(self):
        sets = {bytes(w): subsequences(w) for n in range(5) for w in product(b"AB", repeat=n)}
        for a, b in product(sets, repeat=2):
            brute = max(map(len, sets[a] & sets[b]))
            self.assertEqual(common.length(a, b), brute, (a, b))
        self.assertEqual(common.length(b"ABCBDAB", b"BDCABA"), 4)

    def test_registered_prefixes(self):
        self.assertEqual(common.SAMPLES, ((1024,), (4096,), (8193,)))
        prefixes = (b"GSAOWSTPOMTZAHDW", b"EENZGFFTJHMULALN")
        for n, expected in zip(common.SIZES, (326, 1332, 2657), strict=True):
            data, answer = common.generate(n)
            a, b, end = data.split(b"\n")
            self.assertEqual((len(a), len(b), end), (n, n, b""))
            self.assertEqual(answer, f"{expected}\n".encode("ascii"))
            self.assertTrue(a.startswith(prefixes[0]) and b.startswith(prefixes[1]))
            self.assertTrue(all(65 <= c <= 90 for c in a + b))
            prefixes = a, b
        for args in ((0, 1), (10_001, 1), (1, -1), (1, 2**32)):
            with self.assertRaises(Invalid):
                common.word(*args)
        with self.assertRaises(Invalid):
            common.generate(8192)

    def test_schedule_and_comparisons(self):
        labels = set(common.labels())
        self.assertEqual(len(labels), 12)
        expected = {(key, arm): count for key in labels
                    for arm, count in (("native", 8), ("base", 2), ("plus", 2))}
        first, second = map(common.schedule, common.trial.CPUS)
        self.assertEqual(Counter(first), expected)
        self.assertEqual(second, first[:96][::-1] + first[96:120][::-1] + first[120:][::-1])

        def contrasts(_, pairs, *, choices=False):
            rows = list(pairs)
            self.assertEqual(len(set(rows)), len(rows))
            for a, b in rows:
                self.assertTrue(a in labels and b in labels)
                self.assertEqual(choices, a.split("/")[0] != b.split("/")[0])
            return set(rows)

        with patch.object(common.trial, "contrasts", contrasts):
            panels = common.comparisons(None)
        for c in ("gcc", "rust"):
            self.assertEqual(panels["by_compiler"][c], {(f"{c}-row/{n}", f"{c}-bits/{n}") for n in common.SIZES})
        self.assertEqual(panels["methods"], set.union(*panels["by_compiler"].values()))
        self.assertEqual(panels["sizes"], {(f"{b}/{s}", f"{b}/{t}") for b, (s, t) in
                                          product(common.BUILDS, pairwise(common.SIZES))})

    @skipUnless(which("g++") and which("rustc"), "requires GCC and Rust")
    def test_native_word_edges_and_borrow(self):
        pairs = [(b"ABCBDAB", b"BDCABA"), (b"A", b"Z"), (b"A", b"B" * 9999 + b"A"),
                 (b"A" * 10_000, b"A"), (b"AB", b"A" + b"C" * 191 + b"B"),
                 (b"ZY" * 99, b"YZ" * 99), (b"A" * 192 + b"Z", b"A" * 193)]
        for n in (63, 64, 65, 127, 128, 129):
            pairs.append((b"A" * n, b"A" * n))
            pairs.append((common.word(n + 7, 0), common.word(n, 2**32 - 1)))
        invalid = (b"", b"A", b"A B C", b"a AZ", b"A 0", b"A B\0", b"A \x99",
                   b"AB " + b"A" * 10_001, b"A" * 10_001 + b" Z")
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            common.trial.prepare(root, ("common.cpp", "common.rs"), common.COMMANDS, ())
            for build in common.BUILDS:
                for a, b in pairs:
                    case = a + b"\n" + b + b"\n"
                    answer = f"{common.length(a, b)}\n".encode("ascii")
                    run = subprocess.run([root / build], input=case, capture_output=True, timeout=10)
                    self.assertEqual((run.returncode, run.stdout, run.stderr), (0, answer, b""),
                                     (build, len(a), len(b)))
                for case in invalid:
                    run = subprocess.run([root / build], input=case, capture_output=True, timeout=10)
                    self.assertNotEqual(run.returncode, 0, (build, case[:20]))
                    self.assertEqual(run.stdout, b"")
