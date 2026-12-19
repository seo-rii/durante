"""Cross-check palindrome counts, matched character frequencies and solver outputs."""
from collections import Counter
from itertools import pairwise, product
from pathlib import Path
from shutil import which
import subprocess
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless
from unittest.mock import patch

from . import mirrors as study
from collect import Invalid


SHUFFLED = {2048: 3342, 32768: 54409, 262144: 435816}
INVALID = (b"", b"A", b"a b", b"a\nb", b"a\r", b"a\x00b", b"\xff", b"x" * 262145)


def enumerate_palindromes(text):
    return sum(text[i:j] == text[i:j][::-1] for i in range(len(text)) for j in range(i + 1, len(text) + 1))


class Mirrors(TestCase):
    def test_suffix_tree_counts_overlapping_occurrences(self):
        for size in range(1, 8):
            for letters in product(b"abc", repeat=size):
                word = bytes(letters)
                self.assertEqual(study.count(word), enumerate_palindromes(word), word)
        self.assertEqual(study.count(b"abba"), 6)
        self.assertEqual(study.count(b"ababa"), 9)
        self.assertEqual(study.count(b"aaaa"), 10)

    def test_invalid_inputs(self):
        for text in (*INVALID, "abc"):
            with self.assertRaises(Invalid):
                study.count(text)
        for args in ((2048, "sorted"), (2048.0, "shuffled"), (2049, "runs")):
            with self.assertRaises(Invalid):
                study.generate(*args)

    def test_matched_blocks_and_nested_sizes(self):
        self.assertEqual(study.SAMPLES, tuple(product(SHUFFLED, ("shuffled", "runs"))))
        block = b"a" * 128 + b"b" * 128 + b"c" * 128 + b"d" * 128
        counts = Counter(block)
        previous = b""
        for n, answer in SHUFFLED.items():
            raw, expected = study.generate(n, "shuffled")
            self.assertEqual(expected, f"{answer}\n".encode())
            self.assertEqual((len(raw), raw[-1:]), (n + 1, b"\n"))
            self.assertTrue(raw.startswith(previous))
            previous = raw[:-1]
            for start in range(0, n, 512):
                self.assertEqual(Counter(raw[start:start + 512]), counts)

            # Reversing any transition between runs would need a missing letter pair.
            raw, expected = study.generate(n, "runs")
            self.assertEqual(raw, block * (n // 512) + b"\n")
            self.assertEqual(expected, f"{n * 129 // 2}\n".encode())

    def test_schedule_and_comparisons(self):
        labels = set(study.labels())
        self.assertEqual(len(labels), 24)
        self.assertTrue(study.STUDY.isolated_timer)
        self.assertEqual(study.STUDY.clients, dict(base=study.trial.CONTROL, plus=study.trial.BRANCHES))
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
                             {(f"{c}-expand/{n}/{o}", f"{c}-manacher/{n}/{o}") for n, o in study.SAMPLES})
        self.assertEqual(groups["methods"], set.union(*groups["by_compiler"].values()))
        self.assertEqual(groups["orders"], {(f"{b}/{n}/shuffled", f"{b}/{n}/runs")
                                            for b, n in product(study.BUILDS, study.SIZES)})
        self.assertEqual(groups["sizes"], {(f"{b}/{n}/{o}", f"{b}/{m}/{o}") for b, (n, m), o in
                                           product(study.BUILDS, pairwise(study.SIZES), study.ORDERS)})

    @skipUnless(which("g++") and which("rustc"), "requires GCC and Rust")
    def test_all_four_builds(self):
        small = (b"a", b"aa", b"ab", b"aaa", b"aca", b"abba", b"abbaabba", b"abacaba",
                 b"abcbaaaabcba", b"abcdeedcbabcbabc", b"ab" * 83, b"z" * 128)
        cases = [(word, f"{enumerate_palindromes(word)}\n".encode()) for word in small]
        cases += [study.generate(*sample) for sample in study.SAMPLES]
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            study.trial.prepare(root, ("mirrors.cpp", "mirrors.rs"), study.COMMANDS, ())
            for build in study.BUILDS:
                # Force an answer above 2^32 only on the linear implementation.
                extra = [(b"x" * 262144, b"34359869440\n")] if build.endswith("-manacher") else []
                for raw, answer in cases + extra:
                    result = subprocess.run([root / build], input=raw, capture_output=True, timeout=10)
                    self.assertEqual((result.returncode, result.stdout, result.stderr), (0, answer, b""),
                                     (build, len(raw), raw[:32]))
                for raw in (*INVALID, b"\n", b"ab\n\n"):
                    result = subprocess.run([root / build], input=raw, capture_output=True, timeout=10)
                    self.assertNotEqual(result.returncode, 0, (build, len(raw), raw[:32]))
                    self.assertEqual(result.stdout, b"")
