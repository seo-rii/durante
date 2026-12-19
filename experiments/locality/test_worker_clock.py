"""Exact arithmetic at the boundary between counter prices and worker time."""
from fractions import Fraction
from math import ceil
from unittest import TestCase

from . import worker_clock as clock


class WorkerClock(TestCase):
    def setUp(self):
        self.prices = dict(instructions=19, pressure_x128=5, excess_x4=7)
        self.frozen = dict(prices=self.prices, ticks_per_ns=10**9)
        self.work = dict(instructions=100, blocks=3, branch_pairs=2, pressure_x128=7, excess_x4=1)

    def test_integer_split_with_no_sampled_load_delay(self):
        self.assertEqual(clock.contributions(self.work, self.prices), (1900, 42, 28))
        work = dict(self.work, excess_x4=0, load_delay_x4=1_000_000)
        self.assertEqual(clock.contributions(work, self.prices), (1900, 35, 23))
        self.assertEqual(clock.contributions(dict(work, branch_pairs=3), self.prices), (1900, 35, 35))
        empty = dict(work, blocks=0, branch_pairs=0, pressure_x128=0)
        self.assertEqual(clock.contributions(empty, self.prices), (1900, 0, 0))

    def test_signed_correction_uses_one_final_ceiling(self):
        # An extra fractional tick of branch pressure would reduce the ceiling.
        test = clock.Clock(1_000_000, 0, 0, 1, -2)
        work = dict(self.work, branch_pairs=1, pressure_x128=0, excess_x4=1, blocks=2)
        self.assertEqual(test(10, work, self.frozen), 11)
        work.update(excess_x4=2)
        self.assertEqual(test(10, work, self.frozen), 10)

    def test_large_intermediates_remain_exact(self):
        n = 2**60 + 15
        work = {key: value * n for key, value in self.work.items()}
        expected = ceil(Fraction(1_154_404 * n, 10**6) + 508_804
                        + Fraction(n * (812_508 * 1900 + 130_631 * 42 - 454_819 * 28), 10**15))
        self.assertEqual(clock.WORKER(n, work, self.frozen), expected)
