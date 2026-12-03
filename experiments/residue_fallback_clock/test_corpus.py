"""Cross-check amounts, true minimum coin counts and the scheduled input paths."""
import json
from pathlib import Path
import unittest

from experiments.coin_solver_clock.test_corpus import residue_path
from experiments.residue_fallback_clock.corpus import cases
from experiments.residue_fallback_clock.prepare import schedule


def breadth_first_optimum(target, coins):
    # Level k encodes all newly reachable amounts using exactly k coins.
    # Removing previously reached amounts preserves the first distance to target.
    goal = 1 << target
    below_goal = (goal << 1) - 1
    level = seen = 1
    distance = 0
    while level:
        if level & goal:
            return distance
        following = 0
        for c in coins:
            following |= level << c
        level = following & below_goal & ~seen
        seen |= level
        distance += 1
    return -1


class CorpusTest(unittest.TestCase):
    def test_independent_answers_paths_and_schedule(self):
        folder = Path(__file__).resolve().parent
        registered = json.loads((folder / "registration.json").read_bytes())
        self.assertEqual([list(r) for r in schedule(registered["cases"])], registered["order"])
        for row in cases():
            with self.subTest(case=row["case"]):
                target, n, *coins = map(int, row["stdin"].split())
                self.assertEqual(n, len(coins))
                self.assertEqual(f"{breadth_first_optimum(target, coins)}\n", row["expected_stdout"])
                self.assertEqual(residue_path(target, coins), ("fallback", row["expected_iterations"]))


if __name__ == "__main__":
    unittest.main()
