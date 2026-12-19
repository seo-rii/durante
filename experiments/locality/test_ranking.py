"""Check ranking answers, multiset controls and registered comparisons."""
from collections import Counter
from itertools import product
from struct import unpack
from unittest import TestCase
from unittest.mock import patch

from . import benchmark, ranking
from collect import Invalid


def brute(keys):
    return sum(x > y for i, x in enumerate(keys) for y in keys[i+1:])


class Ranking(TestCase):
    def test_strict(self):
        for n in range(1, 6):
            for keys in product(range(1, n + 1), repeat=n):
                self.assertEqual(ranking.answer(keys), f"{brute(keys)}\n".encode())
        n = 100000
        self.assertEqual(ranking.answer(range(n, 0, -1)), b"4999950000\n")

    def test_orders_and_buckets(self):
        small = tuple(product((128, 259), ranking.DOMAINS, ranking.ORDERS))
        wide, ascending = {}, {}
        with patch.object(ranking, "SAMPLES", small):
            for n, domain, order in small:
                data, expected = ranking.generate(n, domain, order)
                length, *keys = unpack(f"<{n+1}I", data)
                self.assertEqual(length, n)
                self.assertEqual(expected, f"{brute(keys)}\n".encode())
                if domain == "wide":
                    wide[n, order] = keys
                    self.assertEqual((min(keys), max(keys)), (1, n))
                    self.assertGreaterEqual(keys.count(1), 2)
                    self.assertGreaterEqual(keys.count(n), 2)
                else:
                    self.assertEqual(keys, [1 + 64 * (v - 1) // n for v in wide[n, order]])
                if order == "sorted":
                    ascending[n, domain] = keys
                    self.assertEqual(expected, b"0\n")
                ordered = ascending[n, domain]
                self.assertEqual(sorted(keys), ordered)
                changes = sum(a != b for a, b in zip(keys, ordered, strict=True))
                if order == "reverse":
                    self.assertEqual(keys, ordered[::-1])
                elif order == "nearly":
                    self.assertGreater(changes, 0)
                    self.assertLessEqual(changes, 2 * (n // 64))
                elif order == "random":
                    self.assertGreater(changes, n // 2)

    def test_invalid_samples(self):
        for case in [(0, "wide", "random"), (16384, "small", "random"), (65536, "limited", "missing")]:
            with self.assertRaises(Invalid):
                ranking.generate(*case)

    def test_registration(self):
        samples = ranking.STUDY.plan()["samples"]
        self.assertEqual(len(samples), 24)
        for n, domain, order in ranking.SAMPLES:
            data, expected = ranking.generate(n, domain, order)
            self.assertEqual(samples[f"{n}/{domain}/{order}"],
                             dict(stdin=benchmark.sha(data), stdout=benchmark.sha(expected), size=4 * (n + 1)))
            if order == "reverse" and n == 262144:
                self.assertGreater(int(expected), 2**32)

    def test_schedule(self):
        labels = list(ranking.labels())
        self.assertEqual(len(labels), 96)
        self.assertEqual(len(set(labels)), len(labels))
        expected = {(label, arm): count for label in labels for arm, count in
                    (("native", 8), ("base", 2), ("plus", 2))}
        for cpu in ranking.trial.CPUS:
            self.assertEqual(Counter(ranking.schedule(cpu)), expected)

    def test_comparisons(self):
        labels = set(ranking.labels())

        def collect(_, pairs, *, choices=False):
            rows = list(pairs)
            self.assertEqual(len(rows), len(set(rows)))
            for a, b in rows:
                self.assertIn(a, labels)
                self.assertIn(b, labels)
                x, n, d, u = a.split("/")
                y, m, e, v = b.split("/")
                if choices:
                    self.assertEqual((n, d, u), (m, e, v))
                    self.assertNotEqual(x, y)
                    self.assertEqual(y, x.replace("-merge", "-fenwick"))
                else:
                    self.assertEqual(x, y)
                    if n != m:
                        self.assertEqual((int(m), d, u), (4 * int(n), e, v))
                    elif d != e:
                        self.assertEqual((d, e, u), ("wide", "limited", v))
                    else:
                        self.assertEqual(u, "sorted")
                        self.assertIn(v, {"reverse", "random", "nearly"})
            return set(rows)

        with patch.object(ranking.trial, "contrasts", collect):
            groups = ranking.comparisons(None)
        axes = [groups[k] for k in ("methods", "orders", "domains", "sizes")]
        self.assertEqual([len(g) for g in axes], [48, 72, 48, 64])
        self.assertEqual(len(set.union(*axes)), 232)
        self.assertEqual(set.union(*groups["by_compiler"].values()), groups["methods"])
        self.assertEqual(set.union(*groups["by_build"].values()), groups["orders"])
