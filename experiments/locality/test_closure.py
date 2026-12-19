"""Check the closure answer, graph controls and paired case definitions."""
from collections import Counter
from itertools import combinations, pairwise
from unittest import TestCase
from unittest.mock import patch

from . import benchmark, closure
from collect import Invalid


def ancestors(n, edges):
    """Propagate origins forward. Every origin at u makes one search visit to each outgoing edge."""
    incoming = [0] * n
    visits = 0
    for u, v in sorted(edges):
        sources = incoming[u] | (1 << u)
        visits += sources.bit_count()
        incoming[v] |= sources
    return sum(mask.bit_count() for mask in incoming), visits


class Closure(TestCase):
    def test_ancestors_against_all_paths(self):
        for n in range(1, 6):
            possible = list(combinations(range(n), 2))
            paths = [p for k in range(2, n + 1) for p in combinations(range(n), k)]
            for mask in range(1 << len(possible)):
                edges = {e for i, e in enumerate(possible) if mask & (1 << i)}
                reach = {(p[0], p[-1]) for p in paths if all(e in edges for e in pairwise(p))}
                self.assertEqual(ancestors(n, edges)[0], len(reach))

    def test_graphs(self):
        peak = 0
        for n in closure.SIZES:
            half = n // 2
            sinks = {}
            graphs = {}
            for layout in closure.LAYOUTS:
                text, result = closure.generate(n, layout)
                self.assertTrue(text.isascii() and text.endswith(b"\n"))
                self.assertLessEqual(len(text), 2 * 1024 * 1024)
                header, *lines = text.splitlines()
                self.assertEqual(header, f"{n} {n}".encode())
                self.assertEqual(len(lines), n)
                self.assertTrue(all(len(line) == 9 and line[4] == 32 for line in lines))
                edges = [tuple(map(int, line.split())) for line in lines]
                self.assertEqual(len(set(edges)), n)
                self.assertTrue(all(0 <= u == i // 2 < v < n for i, (u, v) in enumerate(edges)))
                sinks[layout] = [v for _, v in edges[1::2]]
                self.assertEqual(sorted(sinks[layout]), list(range(half, n)))
                graphs[layout] = set(edges)
                count, visits = ancestors(n, edges)
                self.assertEqual(result, f"{count}\n".encode())
                peak = max(peak, visits)

            # The chains have identical topology after transposing the numbered vertices.
            terminal = sinks["blocks"]
            self.assertTrue(all(row == terminal for row in sinks.values()))
            renumber = {}
            for i in range(half):
                group, position = divmod(i, closure.BLOCK)
                j = position * (half // closure.BLOCK) + group
                renumber[i] = j
                renumber[terminal[i]] = terminal[j]
            self.assertEqual({(renumber[u], renumber[v]) for u, v in graphs["blocks"]}, graphs["striped"])
            self.assertTrue(all(v >= half for u, v in graphs["flat"]))
            self.assertTrue(all((u, u + 1) in graphs["chain"] for u in range(half - 1)))
        self.assertEqual(peak, 9_440_256)

    def test_invalid_samples(self):
        for sample in [(0, "flat"), (1536, "other"), (6145, "chain")]:
            with self.assertRaises(Invalid):
                closure.generate(*sample)

    def test_registration(self):
        plan = closure.STUDY.plan()
        self.assertEqual(plan["seed"], closure.SEED)
        self.assertEqual(len(plan["samples"]), 12)
        for n, layout in closure.SAMPLES:
            text, result = closure.generate(n, layout)
            self.assertEqual(plan["samples"][f"{n}/{layout}"],
                             dict(stdin=benchmark.sha(text), stdout=benchmark.sha(result), size=len(text)))

    def test_schedule(self):
        labels = list(closure.labels())
        self.assertEqual(len(labels), 48)
        self.assertEqual(len(set(labels)), len(labels))
        expected = {(label, arm): count for label in labels for arm, count in
                    (("native", 8), ("base", 2), ("plus", 2))}
        for cpu in closure.trial.CPUS:
            self.assertEqual(Counter(closure.schedule(cpu)), expected)

    def test_comparisons(self):
        labels = set(closure.labels())

        def collect(_, pairs, *, choices=False):
            rows = list(pairs)
            self.assertEqual(len(rows), len(set(rows)))
            for a, b in rows:
                self.assertIn(a, labels)
                self.assertIn(b, labels)
                x, n, u = a.split("/")
                y, m, v = b.split("/")
                if choices:
                    self.assertEqual((n, u), (m, v))
                    self.assertEqual(y, x.replace("-search", "-bits"))
                    self.assertNotEqual(x, y)
                else:
                    self.assertEqual(x, y)
                    if n != m:
                        self.assertIn((int(n), int(m)), pairwise(closure.SIZES))
                        self.assertEqual(u, v)
                    else:
                        self.assertIn((u, v), {("flat", "chain"), ("blocks", "chain"), ("blocks", "striped")})
            return set(rows)

        with patch.object(closure.trial, "contrasts", collect):
            groups = closure.comparisons(None)
        axes = [groups[k] for k in ("methods", "layouts", "sizes")]
        self.assertEqual([len(g) for g in axes], [24, 36, 32])
        self.assertEqual(len(set.union(*axes)), 92)
        self.assertEqual(set.union(*groups["by_compiler"].values()), groups["methods"])
        self.assertEqual(set.union(*groups["by_build"].values()), groups["layouts"])
