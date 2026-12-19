"""Check decimal wire format, width controls, answers and comparison coverage."""
from collections import Counter
from itertools import pairwise, product
from random import Random
from unittest import TestCase
from unittest.mock import patch

from . import benchmark, digits
from collect import Invalid


def sum_columns(tokens):
    """Add decimal columns directly without converting a complete integer token."""
    columns = [0] * 8
    for token in tokens:
        for place, ch in enumerate(reversed(token)):
            columns[place] += ch - ord("0")
    total = sum(column * 10 ** i for i, column in enumerate(columns))
    return f"{total}\n".encode()


class Digits(TestCase):
    def test_wire(self):
        self.assertEqual(sum_columns([b"0", b"1", b"99999999"]), b"100000000\n")
        samples = tuple(product((8, 128, 1536), ("short", "wide"), ("grouped", "cyclic", "mixed")))
        short = {}
        with patch.object(digits, "SAMPLES", samples):
            for n, width, order in samples:
                data, answer = digits.generate(n, width, order)
                count, line, end = data.split(b"\n")
                self.assertEqual((count, end), (str(n).encode(), b""))
                tokens = line.split(b" ")
                self.assertEqual(len(tokens), n)
                self.assertTrue(all(t.isdigit() and (t == b"0" or not t.startswith(b"0")) for t in tokens))
                self.assertEqual(answer, sum_columns(tokens))
                extra = 4 if width == "wide" else 0
                lengths = list(range(1 + extra, 5 + extra)) * (n // 4)
                if order == "grouped":
                    lengths.sort()
                elif order == "mixed":
                    Random(0x31c56e29 ^ n ^ 0x20000000).shuffle(lengths)
                self.assertEqual(list(map(len, tokens)), lengths)
                if extra:
                    self.assertEqual([t[4:] for t in tokens], short[n, order])
                    if n == 1536:
                        self.assertGreater(int(answer), 2 ** 32)
                else:
                    short[n, order] = tokens
                    for edge in (0, 9, 10, 99, 100, 999, 1000, 9999):
                        self.assertIn(str(edge).encode(), tokens)
                # Stable grouping recovers the exact order inside every width.
                if order == "grouped":
                    original = (tokens, answer, len(data))
                self.assertEqual((sorted(tokens, key=len), answer, len(data)), original)

    def test_sizes(self):
        for n, w, _ in digits.SAMPLES:
            self.assertEqual(n % 4, 0)
            self.assertTrue(8 <= n <= 1 << 20)
            bytes_per_four = 14 if w == "short" else 30
            self.assertLessEqual(len(str(n)) + 1 + n // 4 * bytes_per_four, 8 << 20)
        for params in ((0, "short", "mixed"), (65536, "one", "cyclic"), (262144, "wide", "other")):
            with self.assertRaises(Invalid):
                digits.generate(*params)

    def test_registration(self):
        plan = digits.STUDY.plan()
        self.assertEqual(plan["seed"], digits.SEED)
        self.assertEqual(len(plan["samples"]), 18)
        for sample in digits.SAMPLES:
            data, expected = digits.generate(*sample)
            key = "/".join(map(str, sample))
            self.assertEqual(plan["samples"][key],
                             dict(stdin=benchmark.sha(data), stdout=benchmark.sha(expected), size=len(data)))

    def test_schedule(self):
        names = set(digits.labels())
        self.assertEqual(len(names), 72)
        for cpu in (0, 2):
            expected = {(name, arm): count for name in names
                        for arm, count in (("native", 8), ("base", 2), ("plus", 2))}
            self.assertEqual(Counter(digits.schedule(cpu)), expected)

    def test_comparisons(self):
        labels = set(digits.labels())

        def collect(_, pairs, *, choices=False):
            rows = list(pairs)
            self.assertEqual(len(rows), len(set(rows)))
            for a, b in rows:
                self.assertIn(a, labels)
                self.assertIn(b, labels)
                x, n, w, u = a.split("/")
                y, m, v, z = b.split("/")
                self.assertEqual(sum((x != y, n != m, w != v, u != z)), 1)
                self.assertEqual(choices, x != y)
                if choices:
                    self.assertEqual(y, x.replace("-manual", "-chars"))
                elif w != v:
                    self.assertEqual((w, v), ("short", "wide"))
                elif n != m:
                    self.assertIn((int(n), int(m)), list(pairwise(digits.SIZES)))
                else:
                    self.assertEqual(z, "mixed")
            return set(rows)

        with patch.object(digits.trial, "contrasts", collect):
            groups = digits.comparisons(None)
        axes = [groups[k] for k in ("methods", "orders", "widths", "sizes")]
        self.assertEqual(list(map(len, axes)), [36, 48, 36, 48])
        self.assertEqual(len(set.union(*axes)), 168)
        self.assertEqual(set.union(*groups["by_compiler"].values()), groups["methods"])
        self.assertEqual(set.union(*groups["by_build"].values()), groups["orders"])
