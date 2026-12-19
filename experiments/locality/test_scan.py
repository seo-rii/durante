"""Validate the registered conditional scans without measuring the clients."""
from itertools import product
from unittest import TestCase
from unittest.mock import patch

import numpy as np

from . import benchmark, scan
from collect import Invalid


def answer(values, limits):
    """Expand each threshold against the actual input, using signed differences."""
    total = 0
    for limit in limits:
        delta = np.subtract(values, limit, dtype=np.int64)
        np.maximum(delta, 0, out=delta)
        # All inputs here are below 2^31. Only the unsigned sum can wrap.
        np.square(delta, out=delta)
        total += int(delta.sum(dtype=np.uint64))
    return f"{total % (1 << 64)}\n".encode()


class Scan(TestCase):
    def test_orders_and_answers(self):
        plan = scan.STUDY.plan()
        self.assertEqual(set(plan["builds"]), set(scan.BUILDS))
        self.assertEqual(len({s["stdin"] for s in plan["samples"].values()}), 24)
        self.assertEqual((plan["visits"], plan["scale"], plan["seed"]), (1 << 24, 4096, scan.SEED))
        for n, d in product(scan.SIZES, scan.DIVISORS):
            ascending = np.arange(n, dtype=np.uint32) * 4096
            q = (1 << 24) // n
            cuts = (n - n // d - 1) * 4096 + np.arange(q) * 17 % 4096
            expected = answer(ascending, cuts)
            histogram = None
            for layout, period in (("sorted", n), ("short", 64), ("long", 2048), ("mixed", n)):
                label = f"{n}/{d}/{layout}"
                row = plan["samples"][label]
                text, output = scan.generate(n, d, layout)
                self.assertEqual((len(text), benchmark.sha(text), benchmark.sha(output)),
                                 (row["size"], row["stdin"], row["stdout"]))
                self.assertEqual(output, expected)
                data = np.frombuffer(text, dtype="<u4")
                self.assertEqual(list(data[:2]), [n, q])
                values, limits = data[2:2+n], data[2+n:]
                np.testing.assert_array_equal(limits, cuts)
                keep = values > limits.min()
                np.testing.assert_array_equal(keep, values > limits.max())
                split = n - n // d
                np.testing.assert_array_equal(values[~keep], ascending[:split])
                np.testing.assert_array_equal(values[keep], ascending[split:])
                self.assertFalse(keep[0])
                self.assertTrue(keep[-1])
                if layout == "sorted":
                    np.testing.assert_array_equal(values, ascending)
                    continue
                np.testing.assert_array_equal(keep, np.tile(keep[:period], n // period))
                # Each period is a power of two, so this excludes all its proper divisors.
                self.assertFalse(np.array_equal(keep[:period//2], keep[period//2:period]))
                boundaries = np.flatnonzero(keep != np.roll(keep, 1))
                self.assertEqual(len(boundaries), 2 * n * (d - 1) // (d * d))
                runs = np.diff(np.append(boundaries, n))
                counts = [np.bincount(runs[i::2]).tolist() for i in (0, 1)]
                if histogram is None:
                    histogram = counts
                self.assertEqual(counts, histogram)

    def test_invalid_samples(self):
        for params in ((0, 2, "sorted"), (8192, 4, "short"), (65536, 8, "unknown")):
            with self.assertRaises(Invalid):
                scan.generate(*params)

    def test_comparisons(self):
        labels = set(scan.labels())

        def check(_, pairs, *, choices=False):
            rows = list(pairs)
            self.assertEqual(len(rows), len(set(rows)))
            for a, b in rows:
                self.assertIn(a, labels)
                self.assertIn(b, labels)
                self.assertEqual(sum(x != y for x, y in zip(a.split("/"), b.split("/"), strict=True)), 1)
                self.assertEqual(choices, a.split("/")[0] != b.split("/")[0])
            return len(rows)

        with patch.object(scan.trial, "contrasts", check):
            result = scan.comparisons(None)
        self.assertEqual([result[k] for k in ("methods", "periods", "mixed", "rates")], [48, 72, 24, 48])
        self.assertEqual(result["by_build"], {b: 18 for b in scan.BUILDS})
        self.assertEqual(result["by_compiler"], {c: 24 for c in scan.COMPILERS})

    def test_frozen_result(self):
        result = scan.STUDY.registered_score()
        self.assertEqual((result["authority"], result["launches"]), ("diagnostic_only", 2304))
        for arm in result["arms"].values():
            groups = (arm["methods"], arm["periods"], arm["mixed"], arm["rates"])
            self.assertEqual(arm["absolute"]["within"]["130"], 21)
            self.assertEqual([g["n"] for g in groups], [48, 72, 24, 48])
            self.assertEqual([g["stable"]["n"] for g in groups], [4, 8, 4, 2])
            self.assertEqual([g["stable"]["durante"]["both"] for g in groups], [4, 1, 4, 2])
            self.assertEqual([g["error"]["within"]["130"] for g in groups], [28, 59, 21, 41])
            periods = arm["by_build"]["gcc-if"]
            self.assertEqual((periods["stable"]["n"], periods["error"]["within"]["130"]), (8, 5))
            slow = periods["thresholds"]["200"]
            self.assertEqual((slow["slower"], slow["durante"]["detected"]), (4, 0))
            later = arm["methods"]["first"]["agreed"]
            self.assertEqual((later["n"], later["cpu"]["both"], later["durante"]["both"]), (44, 36, 37))
