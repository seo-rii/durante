"""Check agreement and separation against paired CPU observations."""
from unittest import TestCase

from . import trial_gaps as gaps
from collect import Invalid


READINGS = ("base", "plus")


def clocks(target, base, plus):
    return [dict(cpu=cpu, target_x2=target[i], base=base[i], plus=plus[i])
            for i, cpu in enumerate((0, 2))]


class TrialGaps(TestCase):
    def test_close_upper_bound_and_overstatement_are_inclusive(self):
        left = clocks((1000, 1000), (1500, 1500), (1000, 1000))
        edge = clocks((1100, 1100), (1000, 1000), (1500, 1499))
        beyond = clocks((1100, 1109), (1000, 1000), (1500, 1500))
        for a, b in ((left, edge), (edge, left)):
            result = gaps.compare([(a, b)], READINGS)
            self.assertEqual(result["close"], 1)
            self.assertEqual(result["overstatement"], dict(base=1, plus=0))
            self.assertEqual(result["minimum"]["110"]["n"], 1)
        result = gaps.compare([(left, beyond)], READINGS)
        self.assertEqual(result["close"], 0)
        self.assertEqual(result["overstatement"], dict(base=0, plus=0))

    def test_direction_and_gap_must_hold_on_both_cpus(self):
        left = clocks((100, 200), (150, 150), (1000, 1000))
        right = clocks((200, 300), (100, 100), (1600, 1499))
        for pair in ((left, right), (right, left)):
            rows = gaps.compare([pair], READINGS)["minimum"]
            self.assertEqual(rows["200"]["n"], 0)
            self.assertEqual(rows["150"]["n"], 1)
            self.assertEqual(rows["150"]["base"], dict(ordered=0, separated=0, reversed=1))
            self.assertEqual(rows["150"]["plus"], dict(ordered=1, separated=0, reversed=0))
            self.assertEqual(rows["125"]["plus"], dict(ordered=1, separated=1, reversed=0))

    def test_ties_and_conflicting_orders(self):
        left = clocks((1000, 1000), (100, 100), (100, 100))
        right = clocks((1001, 2000), (200, 50), (200, 100))
        tied = clocks((1000, 2000), (200, 200), (200, 200))
        split = clocks((500, 2000), (200, 200), (200, 200))
        result = gaps.compare([(left, b) for b in (right, tied, split)], READINGS)
        self.assertEqual(result["n"], 3)
        self.assertEqual(result["minimum"]["110"]["n"], 0)
        first = result["minimum"]["100"]
        self.assertEqual(first["n"], 1)
        for key in READINGS:
            self.assertEqual(first[key], dict(ordered=0, separated=0, reversed=0))

    def test_reject_invalid_cpu_pairs_and_clocks(self):
        pair = clocks((100, 200), (100, 100), (200, 200))
        for a, b in ((pair, pair[::-1]), (pair[::-1], pair[::-1]), (pair[:1], pair[:1])):
            with self.assertRaises(Invalid):
                gaps.compare([(a, b)], READINGS)
        for value in (0, -1, 1.0, True):
            with self.assertRaises(Invalid):
                gaps.compare([(pair, clocks((100, 200), (100, value), (200, 200)))], READINGS)

    def test_batches_accumulate_separately_for_each_axis_and_reading(self):
        left = clocks((100, 100), (200, 200), (100, 100))
        right = clocks((200, 200), (100, 100), (200, 200))
        close = clocks((101, 101), (200, 200), (200, 200))
        far = dict(gaps=gaps.compare([(left, right)], READINGS))
        near = dict(gaps=gaps.compare([(left, close)], READINGS))
        batches = dict(a=dict(clocks=dict(methods=far, changes=near)),
                       b=dict(clocks=dict(methods=near, builds=far)))
        meta = dict(authority="diagnostic_only", installed="old", candidate="new")
        combined = gaps.compare([(left, right), (left, close)], READINGS)
        self.assertEqual(gaps.summarize(dict(**meta, batches=batches)), dict(
            **meta, axes=dict(methods=combined, changes=near["gaps"], builds=far["gaps"])))
        with self.assertRaises(Invalid):
            gaps.summarize(dict(**meta, batches={}))
