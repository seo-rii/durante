from itertools import chain, combinations
from random import Random
import unittest

from interval_cover import minimum_cover
from managed import SOLVERS, cover_answer, cover_input


def subsets(items):
    return chain.from_iterable(combinations(items, n) for n in range(len(items) + 1))


def exhaustive_cover(target, intervals):
    for selected in subsets(intervals):
        if all(any(left <= point < right for left, right in selected) for point in range(target)):
            return len(selected)
    return -1


class ManagedFixturesTest(unittest.TestCase):
    def test_interval_cover_algorithms_match_exhaustive_search(self):
        intervals = [(left, right) for right in range(1, 4) for left in range(right)]
        for fixture in subsets(intervals):
            expected = exhaustive_cover(3, fixture)
            self.assertEqual(cover_answer(3, fixture), expected)
            self.assertEqual(minimum_cover(3, fixture), expected)

    def test_generated_interval_answers_and_gap(self):
        for variant in range(1, 6):
            data, answer = cover_input(Random(variant), 63, 57, variant)
            target, count, *coords = map(int, data.split())
            intervals = list(zip(coords[::2], coords[1::2], strict=True))
            self.assertEqual(count, len(intervals))
            self.assertTrue(all(0 <= left < right <= target for left, right in intervals))
            self.assertEqual(int(answer), minimum_cover(target, intervals))
            self.assertEqual(int(answer) == -1, variant == 3)

    def test_three_distinct_problems_per_managed_runtime(self):
        self.assertEqual(set(SOLVERS), {"JAVA21", "ERLANG", "PYPY3", "JAVASCRIPT"})
        for problems in SOLVERS.values():
            self.assertEqual(len(problems), 3)
            self.assertEqual(len(set(problems)), 3)


if __name__ == "__main__":
    unittest.main()
