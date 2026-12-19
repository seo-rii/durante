"""Check every registered input without executing the solver or either client."""
from itertools import product
from unittest import TestCase
from unittest.mock import patch

import numpy as np

from . import benchmark, streak
from collect import Invalid


def valid_intervals(accepted):
    """Subtract invalid intervals, partitioned by their first rejected element."""
    n = len(accepted)
    bad = np.flatnonzero(~accepted)
    left_choices = np.diff(bad, prepend=-1)
    invalid = int(left_choices @ (n - bad))
    return n * (n + 1) // 2 - invalid


class Streak(TestCase):
    def test_small_oracle(self):
        for n in range(1, 9):
            for values in product((False, True), repeat=n):
                expected = sum(all(values[i:j]) for i in range(n) for j in range(i + 1, n + 1))
                self.assertEqual(valid_intervals(np.array(values)), expected)

    def check_period(self, accepted, period):
        n = len(accepted)
        self.assertFalse(accepted[0])
        self.assertTrue(accepted[-1])
        self.assertEqual(n % period, 0)
        np.testing.assert_array_equal(accepted[:-period], accepted[period:])
        # Any shorter tiling period divides period / p for some prime p.
        rest = period
        for prime in (2, 3, 5, 43):
            if period % prime == 0:
                shift = period // prime
                self.assertFalse(np.array_equal(accepted[:period-shift], accepted[shift:period]))
                while rest % prime == 0:
                    rest //= prime
        self.assertEqual(rest, 1)
        boundaries = np.flatnonzero(accepted[1:] != accepted[:-1]) + 1
        self.assertEqual(len(boundaries), 22 * (n // 43) - 1)
        runs = np.diff(boundaries, prepend=0, append=n)
        np.testing.assert_array_equal(np.bincount(runs[::2]), np.array([0, 5, 3, 2, 0, 1]) * (n // 43))
        np.testing.assert_array_equal(np.bincount(runs[1::2]), np.array([0, 5, 3, 2, 1]) * (n // 43))

    def test_inputs(self):
        plan = streak.STUDY.plan()
        self.assertEqual((plan["visits"], plan["periods"], plan["seed"]),
                         (12538800, [43, 129, 387, 1161], streak.SEED))
        self.assertEqual(set(plan["builds"]), set(streak.BUILDS))
        self.assertEqual(len({s["stdin"] for s in plan["samples"].values()}), 21)
        for n, layout in streak.SAMPLES:
            row = plan["samples"][f"{n}/{layout}"]
            text, answer = streak.generate(n, layout)
            self.assertEqual((len(text), benchmark.sha(text), benchmark.sha(answer)),
                             (row["size"], row["stdin"], row["stdout"]))
            q = 12538800 // n
            self.assertEqual(list(np.frombuffer(text, dtype="<u4", count=2)), [n, q])
            self.assertEqual(n * q, 12538800)
            values = np.frombuffer(text, dtype=np.uint8, count=n, offset=8)
            limits = np.frombuffer(text, dtype=np.uint8, offset=8+n)
            np.testing.assert_array_equal(limits, 120 + np.arange(q) % 6)
            histogram = np.zeros(256, dtype=np.int64)
            histogram[::6] = n // 43
            np.testing.assert_array_equal(np.bincount(values, minlength=256), histogram)
            accepted = values <= limits.min()
            np.testing.assert_array_equal(accepted, values <= limits.max())
            self.assertEqual(answer, f"{q * valid_intervals(accepted)}\n".encode())
            if layout == "ascending":
                self.assertTrue(np.all(values[1:] >= values[:-1]))
            elif layout == "descending":
                self.assertTrue(np.all(values[1:] <= values[:-1]))
            else:
                self.check_period(accepted, n if layout == "mixed" else int(layout[1:]))
                # Only the interleaving changes, not the order on either side of the limit.
                for side, start, stop in ((accepted, 0, 126), (~accepted, 126, 253)):
                    expected = np.tile(np.arange(start, stop, 6, dtype=np.uint8), n // 43)
                    np.testing.assert_array_equal(values[side], expected)

    def test_invalid_samples(self):
        for params in ((0, "ascending"), (3483, "missing")):
            with self.assertRaises(Invalid):
                streak.generate(*params)

    def test_comparisons(self):
        labels = set(streak.labels())
        self.assertEqual(len(labels), 84)

        def collect(_, pairs, *, choices=False):
            rows = list(pairs)
            self.assertEqual(len(set(rows)), len(rows))
            for a, b in rows:
                self.assertIn(a, labels)
                self.assertIn(b, labels)
                x, n, u = a.split("/")
                y, m, v = b.split("/")
                self.assertEqual(n, m)
                if choices:
                    self.assertEqual(u, v)
                    self.assertEqual(y, x.replace("-endpoints", "-segments"))
                    self.assertNotEqual(x, y)
                else:
                    self.assertEqual(x, y)
                    self.assertIn(u, ("ascending", *streak.PATTERNS))
                    self.assertIn(v, ("mixed", "descending"))
            return set(rows)

        with patch.object(streak.trial, "contrasts", collect):
            result = streak.comparisons(None)
        self.assertEqual([len(result[k]) for k in ("methods", "periods", "sorted", "direction")], [42, 48, 12, 12])
        for group, split, count in (("methods", "by_compiler", 21), ("periods", "by_period", 12),
                                    ("periods", "by_size", 16), ("periods", "by_build", 12)):
            groups = list(result[split].values())
            self.assertTrue(all(len(g) == count for g in groups))
            self.assertEqual(set.union(*groups), result[group])
            self.assertEqual(len(groups) * count, len(result[group]))

    def test_frozen_result(self):
        result = streak.STUDY.registered_score()
        self.assertEqual((result["authority"], result["launches"]), ("diagnostic_only", 2016))
        for arm in result["arms"].values():
            groups = (arm["methods"], arm["periods"], arm["sorted"], arm["direction"])
            self.assertEqual(arm["absolute"]["within"]["130"], 27)
            self.assertEqual([g["n"] for g in groups], [42, 48, 12, 12])
            self.assertEqual([g["stable"]["n"] for g in groups], [9, 28, 6, 0])
            self.assertEqual([g["stable"]["durante"]["both"] for g in groups], [7, 23, 6, 0])
            self.assertEqual([g["error"]["within"]["130"] for g in groups], [16, 31, 7, 12])
            slow = arm["periods"]["thresholds"]["200"]
            self.assertEqual((slow["slower"], slow["durante"]["detected"]), (24, 16))
            missed = arm["by_build"]["clang-segments"]["thresholds"]["200"]
            self.assertEqual((missed["slower"], missed["durante"]["detected"]), (8, 0))
            later = arm["methods"]["first"]["agreed"]
            self.assertEqual((later["n"], later["cpu"]["both"], later["durante"]["both"]), (41, 37, 24))
