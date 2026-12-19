"""Check the two-team schedules and scoring without executing guest code."""
from unittest import TestCase
from unittest.mock import patch

import numpy as np

from . import benchmark, lead
from collect import Invalid


def answer(home, away, bonuses):
    """Measure each win's distance from the last loss or draw. Score every replay."""
    won = home > away
    index = np.arange(1, len(won) + 1, dtype=np.uint64)
    previous = np.maximum.accumulate(np.where(won, 0, index))
    weights = (index - previous)[won]
    scores = home[won].astype(np.uint64)
    total = sum(int(weights @ (scores + b)) for b in bonuses)
    return f"{total % (1 << 64)}\n".encode()


class Lead(TestCase):
    def test_streak_resets(self):
        home = np.array([2, 5, 4, 6, 1, 7], dtype=np.uint32)
        away = np.array([0, 1, 4, 3, 8, 1], dtype=np.uint32)
        self.assertEqual(answer(home, away, [0, 10]), b"100\n")

    def test_inputs(self):
        samples = lead.STUDY.plan()["samples"]
        for n, d, layout in lead.SAMPLES:
            data, expected = lead.generate(n, d, layout)
            self.assertEqual(samples[f"{n}/{d}/{layout}"],
                             dict(stdin=benchmark.sha(data), stdout=benchmark.sha(expected), size=len(data)))
            q = 12582912 // n
            words = np.frombuffer(data, dtype="<u4")
            self.assertEqual(list(words[:2]), [n, q])
            home, away, bonuses = np.split(words[2:], [n, 2*n])
            self.assertEqual(len(bonuses), q)
            self.assertEqual(list(bonuses[:2]), [0, 0xffffffff])
            self.assertEqual(answer(home, away, bonuses), expected)
            won = home > away
            self.assertEqual(int(won.sum()), n // d)
            self.assertEqual(int((home == away).sum()), n // 8)
            # Concatenating non-wins and wins recovers the same games in
            # ascending home order. A cyclic shift generates away ranks.
            levels = np.arange(n, dtype=np.uint64) * 0xffffffff // (n - 1)
            np.testing.assert_array_equal(np.concatenate((home[~won], home[won])), levels)
            levels[n//8:] = np.roll(levels[n//8:], -n//d)
            np.testing.assert_array_equal(np.concatenate((away[~won], away[won])), levels)
            if layout == "sorted":
                self.assertTrue(np.all(home[1:] > home[:-1]))
                continue
            p = {"short": 96, "long": 1536, "mixed": n}[layout]
            np.testing.assert_array_equal(won[:-p], won[p:])
            # Every period used here has only the prime divisors 2 and 3.
            for factor in (2, 3):
                k = p // factor
                self.assertFalse(np.array_equal(won[k:p], won[:p-k]))

    def test_invalid_samples(self):
        for params in [(0, 2, "mixed"), (3072, 3, "sorted"), (98304, 4, "missing")]:
            with self.assertRaises(Invalid):
                lead.generate(*params)

    def test_comparisons(self):
        labels = set(lead.labels())
        self.assertEqual(len(labels), 96)

        def collect(_, pairs, *, choices=False):
            rows = list(pairs)
            self.assertEqual(len(set(rows)), len(rows))
            for a, b in rows:
                self.assertIn(a, labels)
                self.assertIn(b, labels)
                x, n, d, u = a.split("/")
                y, m, e, v = b.split("/")
                self.assertEqual(n, m)
                if choices:
                    self.assertEqual((d, u), (e, v))
                    self.assertNotEqual(x, y)
                    self.assertEqual(y, x.replace("-branch", "-mask"))
                else:
                    self.assertEqual(x, y)
                    if u == v:
                        self.assertEqual((d, e), ("2", "4"))
                    else:
                        self.assertEqual((d, v), (e, "mixed"))
            return set(rows)

        with patch.object(lead.trial, "contrasts", collect):
            groups = lead.comparisons(None)
        self.assertEqual([len(groups[k]) for k in ("methods", "periods", "mixed", "rates")], [48, 48, 24, 48])
        self.assertEqual(set.union(*groups["by_compiler"].values()), groups["methods"])
        self.assertEqual(set.union(*groups["by_build"].values()), groups["periods"])

    def test_frozen_result(self):
        result = lead.STUDY.registered_score()
        self.assertEqual((result["authority"], result["launches"]), ("diagnostic_only", 2304))
        for side, arm in result["arms"].items():
            new = side == "plus"
            groups = [arm[k] for k in ("methods", "periods", "mixed", "rates")]
            self.assertEqual(arm["absolute"]["within"]["130"], 64 if new else 29)
            self.assertEqual([g["stable"]["n"] for g in groups], [8, 17, 9, 5])
            self.assertEqual([g["stable"]["durante"]["both"] for g in groups], [8, 11, 8, 5])
            self.assertEqual([g["error"]["within"]["130"] for g in groups], [20, 31, 15, 45] if new else [8, 31, 15, 45])
            slow = [g["thresholds"]["200"] for g in groups]
            self.assertEqual([g["slower"] for g in slow], [4, 9, 5, 0])
            self.assertEqual([g["durante"]["detected"] for g in slow], [0, 0, 0, 0])
            self.assertEqual([g["durante"]["closer"] for g in slow], [44, 37, 18, 48])
            first = arm["methods"]["first"]
            agreed = first["agreed"]
            self.assertEqual(agreed["n"], 39)
            self.assertEqual(agreed["durante"]["both"], 20 if new else 14)
            self.assertEqual(agreed["cpu"]["both"], 29)
            self.assertEqual(first["durante"]["worse_of_two"]["within"]["130"], 20 if new else 10)
