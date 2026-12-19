"""Check static range minimum answers, query controls and comparisons."""
from collections import Counter
from itertools import pairwise, product
from struct import unpack
from unittest import TestCase
from unittest.mock import patch

from . import benchmark, range_min
from collect import Invalid


class RangeMin(TestCase):
    def test_window_reference(self):
        for n in range(1, 8):
            for data in product((0, 1, 2**32 - 1), repeat=n):
                for width in range(1, n + 1):
                    brute = [min(data[i:i+width]) for i in range(n - width + 1)]
                    self.assertEqual(list(range_min.window_minima(data, width)), brute)

    def test_query_sets_and_answers(self):
        samples = tuple(product((255, 256, 257), range_min.LENGTHS, range_min.ORDERS))
        with patch.object(range_min, "SAMPLES", samples), patch.object(range_min, "QUERIES", 413):
            keys, queries = {}, {}
            for n, length, order in samples:
                data, expected = range_min.generate(n, length, order)
                header_n, q, *words = unpack(f"<{2+n+2*413}I", data)
                self.assertEqual((header_n, q), (n, 413))
                a = words[:n]
                self.assertEqual(keys.setdefault(n, a), a)
                bounds = list(zip(words[n::2], words[n+1::2], strict=True))
                width = 31 if length == "short" else n // 8 + 13
                self.assertEqual({r - l for l, r in bounds}, {width})
                self.assertEqual((min(bounds), max(bounds)), ((0, width), (n - width, n)))
                if order == "ordered":
                    self.assertEqual(bounds, sorted(bounds))
                    queries[n, length] = bounds
                else:
                    self.assertEqual(queries[n, length], sorted(bounds))
                    self.assertNotEqual(queries[n, length], bounds)
                result = 14695981039346656037
                for l, r in bounds:
                    result = (result ^ min(a[l:r])) * 1099511628211 & (2**64 - 1)
                self.assertEqual(expected, f"{result}\n".encode())

    def test_unknown_samples(self):
        for key in [(0, "long", "ordered"), (16381, "tiny", "ordered"), (131072, "short", "missing")]:
            with self.assertRaises(Invalid):
                range_min.generate(*key)

    def test_registration(self):
        plan = range_min.STUDY.plan()
        self.assertEqual((plan["seed"], plan["queries"]), (range_min.SEED, 250000))
        self.assertEqual(len(plan["samples"]), 12)
        for n, length, order in range_min.SAMPLES:
            data, expected = range_min.generate(n, length, order)
            self.assertEqual(plan["samples"][f"{n}/{length}/{order}"],
                             dict(stdin=benchmark.sha(data), stdout=benchmark.sha(expected),
                                  size=4 * (2 + n + 2 * range_min.QUERIES)))

    def test_schedule(self):
        labels = list(range_min.labels())
        self.assertEqual(len(labels), 48)
        self.assertEqual(len(set(labels)), len(labels))
        expected = {(label, arm): count for label in labels for arm, count in
                    (("native", 8), ("base", 2), ("plus", 2))}
        for cpu in range_min.trial.CPUS:
            self.assertEqual(Counter(range_min.schedule(cpu)), expected)

    def test_comparisons(self):
        labels = set(range_min.labels())

        def collect(_, pairs, *, choices=False):
            rows = list(pairs)
            self.assertEqual(len(rows), len(set(rows)))
            for a, b in rows:
                self.assertIn(a, labels)
                self.assertIn(b, labels)
                x, n, width, u = a.split("/")
                y, m, other, v = b.split("/")
                if choices:
                    self.assertEqual((n, width, u), (m, other, v))
                    self.assertNotEqual(x, y)
                    self.assertEqual(y, x.replace("-sparse", "-segment"))
                else:
                    self.assertEqual(x, y)
                    if n != m:
                        self.assertIn((int(n), int(m)), pairwise(range_min.SIZES))
                        self.assertEqual((width, u), (other, v))
                    elif width != other:
                        self.assertEqual((width, other, u), ("short", "long", v))
                    else:
                        self.assertEqual((u, v), ("ordered", "shuffled"))
            return set(rows)

        with patch.object(range_min.trial, "contrasts", collect):
            groups = range_min.comparisons(None)
        axes = [groups[k] for k in ("methods", "orders", "lengths", "sizes")]
        self.assertEqual([len(g) for g in axes], [24, 24, 24, 32])
        self.assertEqual(len(set.union(*axes)), 104)
        self.assertEqual(set.union(*groups["by_compiler"].values()), groups["methods"])
        self.assertEqual(set.union(*groups["by_build"].values()), groups["orders"])
