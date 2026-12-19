"""Check the equal-work pointer controls without using a host clock."""
from itertools import product
from struct import unpack
from unittest import TestCase

from . import fanout
from collect import Invalid


class Fanout(TestCase):
    def test_requests_and_dynamic_counts(self):
        counts = {(1, 4): 14_682_378, (1, 1024): 15_204_618,
                  (2, 4): 18_876_716, (2, 1024): 19_398_956,
                  (4, 4): 27_265_392, (4, 1024): 27_787_632}
        requests = set()
        for args in fanout.SAMPLES:
            w, n, s, b = args
            raw, _, instructions = fanout.fixture(*args)
            self.assertEqual(raw, bytes((48 + {1: 0, 2: 1, 4: 2}[w], 48 + (n == 1024),
                                         48 + (s == 73), 48 + (b == "loaded"))))
            self.assertEqual(instructions, counts[w, n])
            requests.add(raw)
        self.assertEqual(requests, {bytes(row) for row in product(b"012", b"01", b"01", b"01")})
        self.assertEqual(len(fanout.SAMPLES), len(requests))

    def test_lane_sums_and_bounds_by_traversal(self):
        for kib, stride in product(fanout.SIZES, fanout.STRIDES):
            n = kib * 1024 // 8
            index = 0
            visits = []
            for _ in range(n):
                visits.append(index)
                index = (index + stride) & (n - 1)
            self.assertEqual(index, 0)
            self.assertEqual(len(set(visits)), n)
            self.assertLess(max(visits) + 24, n + 24)
            repeats, tail = divmod(2_097_169, n)
            sums = []
            for offset in (0, 8, 16, 24):
                values = [1 + i + offset for i in visits]
                sums.append(repeats * sum(values) + sum(values[:tail]))
            for width, base in product(fanout.WIDTHS, fanout.BASES):
                _, answer, _ = fanout.fixture(width, kib, stride, base)
                self.assertEqual(list(unpack("<4Q", answer)), sums[:width] + [0] * (4 - width))

    def test_only_one_input_coordinate_changes(self):
        samples = {fanout.label(*args): fanout.fixture(*args) for args in fanout.SAMPLES}
        self.assertEqual(len(samples), 24)
        pairs = fanout.comparisons()
        self.assertEqual(set(pairs), {"widths", "sizes", "strides", "bases"})
        for i, axis in enumerate(("widths", "sizes", "strides", "bases")):
            self.assertEqual(len(pairs[axis]), 16 if i == 0 else 12)
            self.assertEqual(len({tuple(p) for p in pairs[axis]}), len(pairs[axis]))
            self.assertEqual({label for pair in pairs[axis] for label in pair}, samples.keys())
            for a, b in pairs[axis]:
                x, left, first = samples[a]
                y, right, second = samples[b]
                self.assertEqual(y, x[:i] + bytes([x[i] + 1]) + x[i + 1:])
                self.assertEqual(left == right, axis == "bases")
                self.assertEqual(first == second, axis in ("strides", "bases"))

    def test_invalid_fixture(self):
        for i, value in enumerate((True, 4.0, 1.0, "other")):
            args = list(fanout.SAMPLES[0])
            args[i] = value
            with self.assertRaises(Invalid):
                fanout.fixture(*args)
        for bad in ((3, 4, 1, "held"), (1, 8, 1, "held"), (2, 4, 2, "loaded")):
            with self.assertRaises(Invalid):
                fanout.fixture(*bad)
