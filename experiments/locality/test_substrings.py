"""Check overlapping matches, alignment families, paired schedules and four builds."""
from collections import Counter
from itertools import pairwise, product
from pathlib import Path
from shutil import which
import subprocess
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless
from unittest.mock import patch

from . import substrings as study
from collect import Invalid


ANSWERS = {49152: b"24 583712\n", 196608: b"96 9398848\n", 786432: b"384 150824192\n"}


class Substrings(TestCase):
    def test_exhaustive_small_matches(self):
        words = [bytes(w) for n in range(1, 7) for w in product(b"AB", repeat=n)]
        for text, pattern in product(words, repeat=2):
            pos = [i + 1 for i in range(len(text)) if text[i:i + len(pattern)] == pattern]
            self.assertEqual(study.occurrences(text, pattern), (len(pos), sum(pos)), (text, pattern))
        for bad in (b"", b"0", b"a", b"A\x80", b"AZ ", b"A" * 786433, "ABC", 5):
            for pair in ((bad, b"A"), (b"A", bad)):
                with self.assertRaises(Invalid):
                    study.occurrences(*pair)
        with self.assertRaises(Invalid):
            study.occurrences(b"A", b"A" * 129)

    def test_shared_starts(self):
        self.assertEqual(study.SAMPLES, tuple(product(ANSWERS, ("diverse", "repeated"))))
        old = dict(diverse=b"", repeated=b"")
        for n, order in study.SAMPLES:
            data, answer = study.generate(n, order)
            self.assertEqual(answer, ANSWERS[n])
            text, pattern, end = data.split(b"\n")
            self.assertEqual((len(text), pattern, end), (n, b"AB" + b"A" * 126, b""))
            self.assertTrue(text.startswith(old[order]))
            old[order] = text
            self.assertEqual(len(set(text)), 2 if order == "repeated" else 26)
            # The two exact copies in each block share their boundary A.
            for i in range(n // 4096):
                start = 4096 * i + 512 + (997 * i) % 2048
                self.assertTrue(text.startswith(pattern, start))
                self.assertTrue(text.startswith(pattern, start + 127))
        for args in ((0, "diverse"), (49152.0, "repeated"), (49152, "other")):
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
                             {(f"{c}-kmp/{n}/{o}", f"{c}-horspool/{n}/{o}") for n, o in study.SAMPLES})
        self.assertEqual(groups["methods"], set.union(*groups["by_compiler"].values()))
        self.assertEqual(groups["orders"], {(f"{b}/{n}/diverse", f"{b}/{n}/repeated") for b, n in
                                            product(study.BUILDS, study.SIZES)})
        self.assertEqual(groups["sizes"], {(f"{b}/{n}/{o}", f"{b}/{m}/{o}") for b, (n, m), o in
                                           product(study.BUILDS, pairwise(study.SIZES), study.ORDERS)})

    @skipUnless(which("g++") and which("rustc"), "requires GCC and Rust")
    def test_native_matches_and_rejections(self):
        pairs = [(b"A", b"A"), (b"A", b"Z"), (b"A", b"AA"), (b"ABABA", b"ABA"),
                 (b"AAAAA", b"AAA"), (b"BAABABAA", b"AA"), (b"ABABACABABACA", b"ABABACA"),
                 (b"ABC" * 99 + b"Z", b"Z"), (b"Z" * 129, b"Z" * 128),
                 (b"A" * 786432, b"A")]
        cases = []
        for text, pattern in pairs:
            count, total = study.occurrences(text, pattern)
            cases.append((text + b"\n" + pattern + b"\n", f"{count} {total}\n".encode("ascii")))
        cases.extend(study.generate(49152, order) for order in study.ORDERS)
        bad = (b"", b"A", b"A B C", b"a AZ", b"A 0", b"A B\0", b"A \x99",
               b"AB " + b"A" * 129, b"A" * 786433 + b" Z")
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            study.trial.prepare(root, ("substrings.cpp", "substrings.rs"), study.COMMANDS, ())
            for build in study.BUILDS:
                for data, answer in cases:
                    run = subprocess.run([root / build], input=data, capture_output=True, timeout=10)
                    self.assertEqual((run.returncode, run.stdout, run.stderr), (0, answer, b""),
                                     (build, data[:20]))
                for data in bad:
                    run = subprocess.run([root / build], input=data, capture_output=True, timeout=10)
                    self.assertNotEqual(run.returncode, 0, (build, data[:20]))
                    self.assertEqual(run.stdout, b"")
