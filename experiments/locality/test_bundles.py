"""Check optimal merge costs, the matched orders and the comparison pairs."""
from collections import Counter
from functools import cache
from itertools import combinations, combinations_with_replacement, pairwise, product
from unittest import TestCase
from unittest.mock import patch

from . import benchmark, bundles
from collect import Invalid


@cache
def optimum(files):
    """Explore every choice of two files, with no greedy ordering assumption."""
    if len(files) == 1:
        return 0

    def combine(i, j):
        size = files[i] + files[j]
        rest = [x for k, x in enumerate(files) if k != i and k != j]
        return size + optimum(tuple(sorted(rest + [size])))

    return min(combine(i, j) for i, j in combinations(range(len(files)), 2))


class Bundles(TestCase):
    def test_exhaustive(self):
        for n in range(1, 8):
            for weights in combinations_with_replacement((1, 2, 3, 8), n):
                self.assertEqual(bundles.answer(reversed(weights)), f"{optimum(weights)}\n".encode())
        # Equal leaves in a complete tree all have depth 12. Exercise a cost above 32 bits.
        self.assertEqual(int(bundles.answer([999_999] * 4096)), 4096 * 999_999 * 12)

    def test_matched_inputs(self):
        n = 96
        small = tuple(product((n,), bundles.DOMAINS, bundles.ORDERS))
        with patch.object(bundles, "SAMPLES", small):
            data = {(d, o): bundles.generate(n, d, o) for _, d, o in small}
            self.assertEqual(data["spread", "shuffled"], bundles.generate(n, "spread", "shuffled"))
        weights = {}
        for key, (stdin, _) in data.items():
            header, line, tail = stdin.split(b"\n")
            self.assertEqual((header, tail), (str(n).encode(), b""))
            words = line.split(b" ")
            self.assertEqual(len(words), n)
            self.assertTrue(all(w.isdigit() and len(w) == 6 for w in words))
            weights[key] = list(map(int, words))
            self.assertEqual(sum(weights[key]), 484_000 * n)
        for d in bundles.DOMAINS:
            self.assertNotEqual(weights[d, "sorted"], weights[d, "shuffled"])
            self.assertEqual(weights[d, "sorted"], sorted(weights[d, "shuffled"]))
            self.assertEqual(data[d, "sorted"][1], data[d, "shuffled"][1])
        for o in bundles.ORDERS:
            spread = weights["spread", o]
            tied = weights["tied", o]
            self.assertEqual(len(set(spread)), n)
            self.assertEqual(len(set(tied)), 16)
            self.assertEqual(set(Counter(tied).values()), {n // 16})
            self.assertEqual(tied, [124_000 + 48_000 * ((x - 100_000) // 48_000) for x in spread])

    def test_invalid_samples(self):
        for sample in ((1, "spread", "sorted"), (48_000, "wide", "sorted"), (96_000, "tied", "random")):
            with self.assertRaises(Invalid):
                bundles.generate(*sample)

    def test_registration(self):
        plan = bundles.STUDY.plan()
        self.assertEqual((plan["seed"], plan["width"], plan["levels"]), (bundles.SEED, 768_000, 16))
        self.assertEqual(len(plan["samples"]), 12)
        for n, d, o in bundles.SAMPLES:
            data, result = bundles.generate(n, d, o)
            self.assertEqual(len(data), len(str(n)) + 1 + 7 * n)
            self.assertLessEqual(len(data), 2 << 20)
            self.assertTrue(data.isascii())
            self.assertEqual(plan["samples"][f"{n}/{d}/{o}"],
                             dict(stdin=benchmark.sha(data), stdout=benchmark.sha(result), size=len(data)))

    def test_schedule(self):
        labels = list(bundles.labels())
        self.assertEqual(len(labels), 48)
        self.assertEqual(len(set(labels)), len(labels))
        expected = {(label, arm): count for label in labels for arm, count in
                    (("native", 8), ("base", 2), ("plus", 2))}
        for cpu in bundles.trial.CPUS:
            self.assertEqual(Counter(bundles.schedule(cpu)), expected)

    def test_comparisons(self):
        labels = set(bundles.labels())

        def collect(_, pairs, *, choices=False):
            rows = list(pairs)
            self.assertEqual(len(rows), len(set(rows)))
            for a, b in rows:
                self.assertIn(a, labels)
                self.assertIn(b, labels)
                x, n, d, o = a.split("/")
                y, m, e, p = b.split("/")
                self.assertEqual(sum((x != y, n != m, d != e, o != p)), 1)
                self.assertEqual(choices, x != y)
                if choices:
                    self.assertEqual(y, x.replace("-heap", "-queues"))
                elif n != m:
                    self.assertIn((int(n), int(m)), pairwise(bundles.SIZES))
                elif d != e:
                    self.assertEqual((d, e), ("spread", "tied"))
                else:
                    self.assertEqual((o, p), ("sorted", "shuffled"))
            return set(rows)

        with patch.object(bundles.trial, "contrasts", collect):
            groups = bundles.comparisons(None)
        axes = [groups[k] for k in ("methods", "orders", "domains", "sizes")]
        self.assertEqual([len(g) for g in axes], [24, 24, 24, 32])
        self.assertEqual(len(set.union(*axes)), 104)
        self.assertEqual(set.union(*groups["by_compiler"].values()), groups["methods"])
        self.assertEqual(set.union(*groups["by_build"].values()), groups["orders"])
