from hashlib import sha256
import json
from pathlib import Path
import unittest

from experiments.frontier_fill_clock import corpus
from experiments.frontier_short_clock.test_corpus import frontier


class NewInventories(unittest.TestCase):
    def test_prospective_cases_and_exact_answers(self):
        earlier = Path(corpus.__file__).resolve().parents[1] / "frontier_short_clock" / "registration.json"
        historic = {c["input_sha256"] for c in json.loads(earlier.read_bytes())["cases"]}
        rows = corpus.cases()
        self.assertEqual(len(rows), 12)
        self.assertEqual(len({r["input_sha256"] for r in rows}), 12)
        self.assertFalse(historic.intersection(r["input_sha256"] for r in rows))
        effort = set()
        for family, denoms in corpus.FAMILIES.items():
            optimum, visits = frontier(corpus.TARGET, denoms)
            effort.add(visits)
            group = [r for r in rows if r["family"] == family]
            self.assertEqual([r["scale"] for r in group], list(corpus.SCALES))
            for r in group:
                target, count, *coins = map(int, r["stdin"].split())
                self.assertEqual(target, corpus.TARGET * r["scale"])
                self.assertEqual((count, len(set(coins))), (6, 6))
                self.assertEqual(coins, [c * r["scale"] for c in denoms])
                self.assertEqual(r["expected_stdout"], f"{optimum}\n")
                self.assertEqual(r["input_sha256"], sha256(r["stdin"].encode()).hexdigest())
        self.assertEqual(len(effort), 4)
