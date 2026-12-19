"""Independent match counts, mismatch positions and CPU comparison groups."""
from collections import Counter
from itertools import product
from unittest import TestCase
from unittest.mock import patch

from . import benchmark, border
from collect import Invalid


def naive(pattern, text):
    count = sum(text.startswith(pattern, i) for i in range(len(text)))
    return f"{count}\n".encode()


class Border(TestCase):
    def test_answer(self):
        for n in range(8):
            for letters in product(b"abc", repeat=n):
                text = bytes(letters)
                for m in (2, 4, 6, 8):
                    self.assertEqual(border.answer(text, m), naive(b"ab" * (m // 2), text))
        self.assertEqual(border.answer(b"ababababcabababa", 4), b"5\n")

    def test_shapes(self):
        small = tuple(product((128, 512), (8, 32), border.SHAPES))
        with patch.object(border, "SAMPLES", small):
            for n, m in product((128, 512), (8, 32)):
                texts = {}
                for shape in border.SHAPES:
                    data, expected = border.generate(n, m, shape)
                    pattern, text, end = data.split(b"\n")
                    self.assertEqual((pattern, len(text), end), (b"ab" * (m // 2), n, b""))
                    self.assertEqual(expected, naive(pattern, text))
                    hist = Counter(text)
                    breaks = 0 if shape == "dense" else n // m
                    self.assertEqual(hist, Counter(b"a" * (n // 2) + b"b" * (n // 2 - breaks) + b"c" * breaks))
                    if shape in ("near", "scrambled"):
                        self.assertEqual(expected, b"0\n")
                        self.assertEqual(text[m-1::m], b"c" * (n // m))
                    texts[shape] = text
                self.assertEqual(texts["dense"], b"ab" * (n // 2))
                self.assertEqual(texts["near"], (pattern[:-1] + b"c") * (n // m))
                self.assertEqual(texts["clustered"], b"ab" * (n // 2 - n // m) + b"ac" * (n // m))
                self.assertNotEqual(texts["near"], texts["scrambled"])
                for i in range(0, n, 2):
                    self.assertEqual(sorted(texts["near"][i:i+2]), sorted(texts["scrambled"][i:i+2]))

    def test_design(self):
        self.assertEqual(len(border.SAMPLES), 24)
        for n, m, _ in border.SAMPLES:
            self.assertEqual((m % 2, n % m), (0, 0))
            self.assertLessEqual(m, 65536)
            self.assertLessEqual(n, 1 << 22)
            self.assertLessEqual(n + m + 2, 8 << 20)
        for case in [(0, 16, "dense"), (262144, 3, "near"), (262144, 16, "unknown")]:
            with self.assertRaises(Invalid):
                border.generate(*case)

    def test_registration(self):
        plan = border.STUDY.plan()
        self.assertEqual(plan["seed"], border.SEED)
        self.assertEqual(len(plan["samples"]), 24)
        for sample in border.SAMPLES:
            data, expected = border.generate(*sample)
            key = "/".join(map(str, sample))
            self.assertEqual(plan["samples"][key],
                             dict(stdin=benchmark.sha(data), stdout=benchmark.sha(expected), size=len(data)))

    def test_schedule(self):
        labels = set(border.labels())
        self.assertEqual(len(labels), 96)
        expected = {(label, arm): count for label in labels
                    for arm, count in (("native", 8), ("base", 2), ("plus", 2))}
        a, b = map(border.schedule, border.trial.CPUS)
        self.assertEqual(Counter(a), expected)
        native, mid = 8 * len(labels), 10 * len(labels)
        self.assertEqual(b, a[:native][::-1] + a[native:mid][::-1] + a[mid:][::-1])

    def test_comparisons(self):
        labels = set(border.labels())

        def collect(_, pairs, *, choices=False):
            rows = list(pairs)
            self.assertEqual(len(rows), len(set(rows)))
            for a, b in rows:
                self.assertIn(a, labels)
                self.assertIn(b, labels)
                x, n, m, s = a.split("/")
                y, k, t, v = b.split("/")
                if choices:
                    self.assertEqual((n, m, s), (k, t, v))
                    self.assertNotEqual(x, y)
                    self.assertEqual(x.replace("-kmp", "-z"), y)
                else:
                    self.assertEqual(x, y)
                    self.assertEqual(sum((n != k, m != t, s != v)), 1)
                    if n != k:
                        self.assertIn((int(n), int(k)), [(262144, 1048576), (1048576, 2097152)])
                    elif m != t:
                        self.assertEqual((m, t, s), ("16", "2048", "dense"))
                    else:
                        self.assertIn((s, v), [("dense", "near"), ("near", "clustered"), ("near", "scrambled")])
            return set(rows)

        with patch.object(border.trial, "contrasts", collect):
            groups = border.comparisons(None)
        self.assertEqual(set.union(*groups.pop("by_compiler").values()), groups["methods"])
        counts = dict(methods=48, breaks=24, spacing=24, shuffles=24, sizes=64, lengths=12)
        self.assertEqual({k: len(v) for k, v in groups.items()}, counts)
        self.assertEqual(len(set.union(*groups.values())), sum(counts.values()))
