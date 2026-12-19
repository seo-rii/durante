"""Check balanced substring counts, matched tree shapes and both pairs of solvers."""
from collections import Counter
from itertools import product
from pathlib import Path
from shutil import which
import subprocess
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless

from . import brackets
from collect import Invalid


INVALID = (b"", b"[]", b"() (", b"(\n)", b"()\r", b"(\0)", b"\xff()", b"(" * 1048577)


def enumerate_balanced(text):
    total = 0
    for start in range(len(text)):
        depth = 0
        for token in text[start:]:
            depth += 1 if token == 40 else -1
            if depth < 0:
                break
            if depth == 0:
                total += 1
    return total


class Brackets(TestCase):
    def test_every_short_word_including_unmatched_characters(self):
        for n in range(1, 11):
            for symbols in product(b"()", repeat=n):
                word = bytes(symbols)
                self.assertEqual(brackets.count(word), enumerate_balanced(word), word)
        self.assertEqual(brackets.count(b")()(()())("), 6)

    def test_invalid_inputs(self):
        for text in (*INVALID, b"()\n", "()"):
            with self.assertRaises(Invalid):
                brackets.count(text)
        for sample in ((4094, "random"), (4095, "chain"), (4094., "split")):
            with self.assertRaises(Invalid):
                brackets.generate(*sample)

    def test_equal_transitions_and_answers_at_different_depths(self):
        for n, split_depth in ((4094, 23), (65534, 35), (1048574, 48)):
            k = (n - 2) // 4
            for order, peak in (("chain", k + 1), ("split", split_depth)):
                raw, answer = brackets.generate(n, order)
                self.assertEqual(answer, f"{3 * k + 1}\n".encode())
                self.assertEqual((len(raw), raw[-1:]), (n + 1, b"\n"))
                word = raw[:-1]
                self.assertEqual(Counter(zip(word, word[1:])),
                                 {(40, 41): k + 1, (40, 40): k, (41, 40): k, (41, 41): k})
                depth = maximum = 0
                for token in word:
                    depth += 1 if token == 40 else -1
                    if depth < 0:
                        self.fail("unmatched closing parenthesis")
                    maximum = max(maximum, depth)
                self.assertEqual((depth, maximum), (0, peak))

    @skipUnless(which("g++") and which("rustc"), "GCC and Rust required")
    def test_both_methods_with_both_compilers(self):
        small = (b"(", b")", b"()", b"((()))", b"()()()", b")()(()())(", b"(()())(())",
                 b"(()", b"())", b"))))(())()()(()())", b"()())()(", b")(()(()))()")
        cases = [(word, f"{enumerate_balanced(word)}\n".encode()) for word in small]
        cases.extend(brackets.generate(*sample) for sample in brackets.SAMPLES)
        # At the length limit every nonempty interval of complete pairs is valid.
        pairs = 524288
        largest = b"()" * pairs
        expected = pairs * (pairs + 1) // 2
        self.assertEqual(brackets.count(largest), expected)
        cases.append((largest + b"\n", f"{expected}\n".encode()))
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            plan, registered = brackets.prepare(root)
            self.assertEqual(len(plan["samples"]), 6)
            self.assertEqual(set(registered), set(brackets.labels()))
            for build in brackets.BUILDS:
                for raw, answer in cases:
                    p = subprocess.run([root / build], input=raw, capture_output=True, timeout=10)
                    self.assertEqual((p.returncode, p.stdout, p.stderr), (0, answer, b""),
                                     (build, len(raw), raw[:32]))
                for raw in (*INVALID, b"\n", b"()\n\n"):
                    p = subprocess.run([root / build], input=raw, capture_output=True, timeout=10)
                    self.assertGreater(p.returncode, 0, (build, len(raw), raw[:32]))
                    self.assertEqual(p.stdout, b"")
