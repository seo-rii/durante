"""Verify range products without running the binaries or clients."""
from unittest import TestCase
from unittest.mock import patch

import numpy as np

from . import benchmark, products
from collect import Invalid


def answer(x, y, ranges, mode):
    """Use the actual endpoints and modular prefix sums, ignoring how splits were generated."""
    a, b = x.astype(np.uint64), y.astype(np.uint64)
    positive = np.maximum(a, b) - b
    terms = a * b if mode == "dot" else positive if mode == "gap" else positive * b
    prefix = np.zeros(len(x) + 1, dtype=np.uint64)
    np.cumsum(terms, out=prefix[1:])
    subtotals = prefix[ranges[:, 1]] - prefix[ranges[:, 0]]
    total = sum(k * int(v) for k, v in enumerate(subtotals, 1))
    return f"{total % (1 << 64)}\n".encode()


class Products(TestCase):
    def test_prefix_oracle(self):
        largest = (1 << 32) - 1
        # The last five terms overflow even the conditional product prefix.
        x = np.array([0, largest, largest, largest, 13] + [largest] * 5, dtype=np.uint32)
        y = np.array([largest, largest, largest, 1, 5] + [largest // 2] * 5, dtype=np.uint32)
        ranges = np.array([(0, 5), (1, 3), (2, 10), (3, 4), (5, 10)])
        for mode in products.MODES:
            total = 0
            for k, (left, right) in enumerate(ranges, 1):
                for i in range(left, right):
                    a, b = int(x[i]), int(y[i])
                    if mode == "dot":
                        total += k * a * b
                    elif a > b:
                        total += k * (a - b) * (1 if mode == "gap" else b)
            self.assertEqual(answer(x, y, ranges, mode), f"{total % (1 << 64)}\n".encode())

    def test_inputs(self):
        plan = products.STUDY.plan()
        self.assertEqual((plan["visits"], plan["seed"]), (18874368, products.SEED))
        self.assertEqual(set(plan["builds"]), {"gcc-auto", "gcc-off", "clang-auto", "clang-off"})
        self.assertEqual(len({s["stdin"] for s in plan["samples"].values()}), 24)
        self.assertCountEqual(products.labels(), (f"{b}/{s}" for b in plan["builds"] for s in plan["samples"]))
        for n in products.SIZES:
            sparse = None
            for active in products.ACTIVE:
                body, outputs = None, {}
                for code, mode in enumerate(("dot", "branch", "mask", "gap")):
                    row = plan["samples"][f"{n}/{active}/{mode}"]
                    text, result = products.generate(n, active, mode)
                    self.assertEqual((len(text), benchmark.sha(text), benchmark.sha(result)),
                                     (row["size"], row["stdin"], row["stdout"]))
                    if body is None:
                        body = text[4:]
                    self.assertEqual(text[4:], body)
                    words = np.frombuffer(text, dtype="<u4")
                    self.assertEqual(list(words[:3]), [code, n, 2 * (18874368 // n)])
                    x, y = words[3:3+n], words[3+n:3+2*n]
                    ranges = words[3+2*n:].reshape(int(words[2]), 2)
                    self.assertEqual(answer(x, y, ranges, mode), result)
                    outputs[mode] = result
                self.assertEqual(outputs["branch"], outputs["mask"])
                self.assertTrue(np.all(ranges[:, 0] < ranges[:, 1]))
                self.assertTrue(np.all(ranges[:, 1] <= n))
                self.assertTrue(np.all(ranges % 16 == 0))
                cuts = ranges[::2, 1]
                self.assertTrue(np.all((n // 4 <= cuts) & (cuts <= 3 * n // 4)))
                self.assertTrue(np.all(ranges[::2, 0] == 0))
                self.assertTrue(np.all(ranges[1::2, 1] == n))
                np.testing.assert_array_equal(cuts, ranges[1::2, 0])
                self.assertEqual(int((ranges[:, 1] - ranges[:, 0]).sum()), 18874368)
                self.assertTrue(np.all((x > y).reshape(-1, 16).sum(axis=1) == active))
                self.assertTrue(np.all((x == y).reshape(-1, 16).sum(axis=1) == 1))
                largest = (1 << 32) - 1
                self.assertTrue({(0, largest), (largest, 1), (largest, largest)}
                                <= set(zip(x[:16], y[:16], strict=True)))
                if active == 1:
                    sparse = x, y, ranges, outputs["dot"]
                else:
                    a, b, queries, dot = sparse
                    np.testing.assert_array_equal(np.minimum(x, y), np.minimum(a, b))
                    np.testing.assert_array_equal(np.maximum(x, y), np.maximum(a, b))
                    np.testing.assert_array_equal(ranges, queries)
                    self.assertTrue(np.all((a <= b) | (x > y)))
                    self.assertEqual(outputs["dot"], dot)

    def test_invalid_samples(self):
        for params in ((0, 1, "dot"), (3072, 0, "mask"), (393216, 8, "missing")):
            with self.assertRaises(Invalid):
                products.generate(*params)

    def test_comparisons(self):
        labels = set(products.labels())

        def collect(_, pairs, *, choices=False):
            rows = list(pairs)
            self.assertEqual(len(rows), len(set(rows)))
            for a, b in rows:
                self.assertIn(a, labels)
                self.assertIn(b, labels)
                x, n, i, u = a.split("/")
                y, m, j, v = b.split("/")
                self.assertEqual(n, m)
                self.assertEqual(sum((x != y, i != j, u != v)), 1)
                if choices:
                    self.assertEqual(y, x.replace("-auto", "-off"))
                    self.assertNotEqual(x, y)
                elif i != j:
                    self.assertEqual((i, j), ("1", "8"))
                else:
                    self.assertEqual(v, "mask")
                    self.assertNotEqual(u, v)
            return set(rows)

        with patch.object(products.trial, "contrasts", collect):
            result = products.comparisons(None)
        keys = ("methods", "forms", "multiply", "selection", "densities")
        self.assertEqual([len(result[k]) for k in keys], [48, 24, 24, 24, 48])
        for key, mode in (("forms", "branch"), ("multiply", "gap"), ("selection", "dot")):
            self.assertEqual({a.split("/")[-1] for a, _ in result[key]}, {mode})
        for group, split, count in (("methods", "by_compiler", 24), ("methods", "by_mode", 12),
                                    ("methods", "by_compiler_mode", 6), ("densities", "density_by_mode", 12)):
            parts = list(result[split].values())
            self.assertEqual(set.union(*parts), result[group])
            self.assertTrue(all(len(g) == count for g in parts))
            self.assertEqual(len(result[group]), len(parts) * count)

    def test_frozen_result(self):
        result = products.STUDY.registered_score()
        self.assertEqual((result["authority"], result["launches"]), ("diagnostic_only", 2304))
        for side in ("base", "plus"):
            arm = result["arms"][side]
            new = side == "plus"
            groups = [arm[k] for k in ("methods", "forms", "multiply", "selection", "densities")]
            self.assertEqual(arm["absolute"]["within"]["130"], 59 if new else 25)
            self.assertEqual([g["stable"]["n"] for g in groups], [1, 5, 2, 12, 4])
            self.assertEqual([g["stable"]["durante"]["both"] for g in groups], [1, 4 if new else 5, 2, 12, 4])
            self.assertEqual([g["error"]["within"]["130"] for g in groups],
                             [36, 15, 15, 16, 42] if new else [45, 17, 16, 16, 42])
            self.assertEqual([arm["by_compiler"][k]["error"]["within"]["130"] for k in ("gcc", "clang")],
                             [21, 15 if new else 24])
            slow = [g["thresholds"]["200"] for g in groups]
            self.assertEqual([g["slower"] for g in slow], [0, 4, 0, 0, 4])
            self.assertEqual([g["durante"]["detected"] for g in slow], [0, 0 if new else 4, 0, 0, 0])
            self.assertEqual([g["durante"]["closer"] for g in slow], [48, 20 if new else 18, 24, 16 if new else 24, 44])
            first = arm["methods"]["first"]
            agreed = first["agreed"]
            self.assertEqual((agreed["n"], agreed["cpu"]["both"], agreed["durante"]["both"]), (40, 27, 35))
            self.assertEqual([first[k]["worse_of_two"]["within"]["130"] for k in ("cpu", "durante")],
                             [44, 37 if new else 46])
