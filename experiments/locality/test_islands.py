"""Verify islands connectivity, matched density and controlled comparisons."""
from collections import Counter
from itertools import pairwise, product
from struct import unpack_from
from unittest import TestCase
from unittest.mock import patch

from . import benchmark, islands
from collect import Invalid


def closure(n, grid):
    """Tiny-grid oracle. Repeatedly merge intersecting neighborhoods."""
    cells = {divmod(i, n) for i, x in enumerate(grid) if x}
    parts = []
    for i, j in cells:
        part = {(i, j)}
        for component in parts[:]:
            if any(abs(i - y) + abs(j - x) == 1 for y, x in component):
                part.update(component)
                parts.remove(component)
        parts.append(part)
    return len(parts)


class Islands(TestCase):
    def test_exhaustive(self):
        for n in range(1, 4):
            for grid in product((0, 1), repeat=n * n):
                self.assertEqual(islands.answer(n, grid), f"{closure(n, grid)}\n".encode())

    def test_geometry(self):
        small = tuple(product((4, 8, 14), islands.LAYOUTS))
        with patch.object(islands, "SAMPLES", small):
            for n, layout in small:
                data, result = islands.generate(n, layout)
                grid = data[4:]
                self.assertEqual(unpack_from("<I", data), (n,))
                self.assertEqual(Counter(grid), {0: n * n // 2, 1: n * n // 2})
                self.assertEqual(int(result), closure(n, grid))
                if layout == "shuffled":
                    self.assertEqual(islands.generate(n, layout), (data, result))
                else:
                    expected = {"solid": 1, "stripes": n // 2, "checker": n * n // 2}
                    self.assertEqual(int(result), expected[layout])

    def test_invalid_samples(self):
        for sample in [(0, "solid"), (896, "other"), (1857, "shuffled")]:
            with self.assertRaises(Invalid):
                islands.generate(*sample)

    def test_registration(self):
        plan = islands.STUDY.plan()
        self.assertEqual(plan["seed"], islands.SEED)
        self.assertEqual(len(plan["samples"]), 12)
        for n, layout in islands.SAMPLES:
            data, result = islands.generate(n, layout)
            self.assertEqual(plan["samples"][f"{n}/{layout}"],
                             dict(stdin=benchmark.sha(data), stdout=benchmark.sha(result), size=4 + n * n))
            self.assertEqual(data.count(1, 4), n * n // 2)

    def test_schedule(self):
        labels = list(islands.labels())
        self.assertEqual(len(labels), 48)
        self.assertEqual(len(set(labels)), len(labels))
        expected = {(label, arm): count for label in labels for arm, count in
                    (("native", 8), ("base", 2), ("plus", 2))}
        for cpu in islands.trial.CPUS:
            self.assertEqual(Counter(islands.schedule(cpu)), expected)

    def test_comparisons(self):
        labels = set(islands.labels())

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
                    self.assertNotEqual(x, y)
                    self.assertEqual(y, x.replace("-bfs", "-dsu"))
                else:
                    self.assertEqual(x, y)
                    if n != m:
                        self.assertIn((int(n), int(m)), pairwise(islands.SIZES))
                        self.assertEqual(u, v)
                    else:
                        self.assertEqual(u, "solid")
                        self.assertIn(v, {"stripes", "checker", "shuffled"})
            return set(rows)

        with patch.object(islands.trial, "contrasts", collect):
            groups = islands.comparisons(None)
        axes = [groups[k] for k in ("methods", "layouts", "sizes")]
        self.assertEqual([len(g) for g in axes], [24, 36, 32])
        self.assertEqual(len(set.union(*axes)), 92)
        self.assertEqual(set.union(*groups["by_compiler"].values()), groups["methods"])
        self.assertEqual(set.union(*groups["by_build"].values()), groups["layouts"])
