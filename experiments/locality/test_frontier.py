"""Check the graph transformation, shortest paths and registered comparisons."""
from itertools import product
from random import Random
from struct import unpack
from unittest import TestCase
from unittest.mock import patch

from . import benchmark, frontier
from collect import Invalid


def distances(rows, sources):
    """Floyd–Warshall oracle for small graphs reconstructed from the wire."""
    n = len(rows)
    costs = [[n] * n for _ in rows]
    for u, row in enumerate(rows):
        costs[u][u] = 0
        for v, toll in row:
            costs[u][v] = min(costs[u][v], toll)
    for k in range(n):
        for row in costs:
            for j in range(n):
                row[j] = min(row[j], row[k] + costs[k][j])
    return sum(sum(costs[s]) for s in sources)


class Frontier(TestCase):
    def test_layers(self):
        # A paid trip to 1 can be superseded by a free path through 2.
        # Vertices 1 and 3 form a free cycle.
        edges = [3, 4, 6, 1, 2, 1, 2, 1]
        self.assertEqual(frontier.answer([0], edges, 2), b"0\n")
        self.assertEqual(frontier.answer([0, 3], edges, 2), b"2\n")
        with self.assertRaises(Invalid):
            frontier.answer([0], [0, 2], 1)

    def test_registration(self):
        samples = frontier.STUDY.plan()["samples"]
        self.assertEqual(len(samples), len(frontier.SAMPLES))
        for n, d, layout in frontier.SAMPLES:
            data, expected = frontier.generate(n, d, layout)
            self.assertEqual(samples[f"{n}/{d}/{layout}"],
                             dict(stdin=benchmark.sha(data), stdout=benchmark.sha(expected), size=len(data)))
            self.assertLessEqual(len(data), 8 << 20)

    def test_inputs(self):
        small = tuple(product((17, 40), (4, 10), ("local", "permuted", "cheap")))
        tables = {}
        with patch.object(frontier, "SAMPLES", small):
            for n, d, layout in small:
                data, expected = frontier.generate(n, d, layout)
                words = unpack(f"<{6+n*d}I", data)
                self.assertEqual(words[:3], (n, d, 3))
                sources = words[3:6]
                rows = [[divmod(edge, 2) for edge in words[i:i+d]] for i in range(6, len(words), d)]
                for u, row in enumerate(rows):
                    self.assertEqual(len({u, *(v for v, _ in row)}), d + 1)
                self.assertEqual(expected, f"{distances(rows, sources)}\n".encode())
                if d == 10:
                    self.assertEqual([r[:4] for r in rows], tables[n, 4, layout])
                tables[n, d, layout] = rows
                depots = (0, n // 3, 2 * n // 3)
                original = tables[n, d, "local"]
                if layout == "permuted":
                    ids = list(range(n))
                    Random(0x42b5d3a7 ^ n ^ 0xffffffff).shuffle(ids)
                    self.assertEqual(sources, tuple(ids[u] for u in depots))
                    for u, row in enumerate(original):
                        self.assertEqual(rows[ids[u]], [(ids[v], w) for v, w in row])
                else:
                    self.assertEqual(sources, depots)
                    for u, row in enumerate(rows):
                        self.assertEqual(row[0][0], (u + 1) % n)
                        for (v, w), (a, b) in zip(row, original[u], strict=True):
                            self.assertEqual(v, a)
                            self.assertLessEqual(w, b)
                    if layout == "cheap":
                        self.assertNotEqual(rows, original)

    def test_registered_sizes(self):
        for n, d, _ in frontier.SAMPLES:
            self.assertLessEqual((6 + n * d) * 4, 8 << 20)
        for case in [(0, 4, "local"), (4096, 6, "local"), (4096, 10, "missing")]:
            with self.assertRaises(Invalid):
                frontier.generate(*case)

    def test_comparisons(self):
        labels = set(frontier.labels())
        self.assertEqual(len(labels), 72)

        def collect(_, pairs, *, choices=False):
            rows = list(pairs)
            self.assertEqual(len(rows), len(set(rows)))
            for a, b in rows:
                self.assertIn(a, labels)
                self.assertIn(b, labels)
                x, n, d, u = a.split("/")
                y, m, e, v = b.split("/")
                self.assertEqual(n, m)
                if choices:
                    self.assertEqual((d, u), (e, v))
                    self.assertNotEqual(x, y)
                    self.assertEqual(y, x.replace("-deque", "-heap"))
                else:
                    self.assertEqual(x, y)
                    if d == e:
                        self.assertEqual(u, "local")
                        self.assertIn(v, {"permuted", "cheap"})
                    else:
                        self.assertEqual((d, e, u), ("4", "10", v))
            return set(rows)

        with patch.object(frontier.trial, "contrasts", collect):
            groups = frontier.comparisons(None)
        self.assertEqual([len(groups[k]) for k in ("methods", "layouts", "weights", "densities")], [36, 24, 24, 36])
        self.assertEqual(set.union(*groups["by_compiler"].values()), groups["methods"])
        self.assertEqual(set.union(*groups["by_build"].values()), groups["layouts"])
        self.assertTrue(groups["layouts"].isdisjoint(groups["weights"]))

    def test_frozen_result(self):
        result = frontier.STUDY.registered_score()
        self.assertEqual((result["authority"], result["launches"]), ("diagnostic_only", 1728))
        for side, arm in result["arms"].items():
            new = side == "plus"
            groups = [arm[k] for k in ("methods", "layouts", "weights", "densities")]
            self.assertEqual(arm["absolute"]["within"]["130"], 9)
            self.assertEqual([g["stable"]["n"] for g in groups], [23, 0, 5, 11])
            self.assertEqual([g["stable"]["durante"]["both"] for g in groups], [23, 0, 5, 11])
            self.assertEqual([g["error"]["within"]["130"] for g in groups], [32, 21, 20, 25])
            slow = [g["thresholds"]["200"] for g in groups]
            self.assertEqual([g["slower"] for g in slow], [9, 0, 0, 3])
            self.assertEqual([g["durante"]["detected"] for g in slow], [9, 0, 0, 0])
            self.assertEqual([g["durante"]["closer"] for g in slow], [22, 24, 24, 30])
            first = arm["methods"]["first"]
            agreed = first["agreed"]
            self.assertEqual(agreed["n"], 36)
            self.assertEqual(agreed["durante"]["both"], 36)
            self.assertEqual(agreed["cpu"]["both"], 35)
            self.assertEqual(first["durante"]["worse_of_two"]["within"]["130"], 30)
