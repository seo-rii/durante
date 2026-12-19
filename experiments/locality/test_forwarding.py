"""Verify the assembly control inputs and independent lane sums."""
from itertools import product
from struct import unpack
from unittest import TestCase

from . import forwarding
from collect import Invalid


class Forwarding(TestCase):
    def test_dispatch_and_equal_instruction_counts(self):
        requests = set()
        for storage, distance, shape, target in forwarding.SAMPLES:
            raw, _, instructions = forwarding.fixture(storage, distance, shape, target)
            flags = (storage == "array", distance == "spaced", shape == "whole", target == "reload")
            self.assertEqual(raw, bytes(ord("0") + bit for bit in flags))
            # Emulate the assembly's byte packing including the 32-bit truncation.
            bits = int.from_bytes(raw, "little") ^ 0x30303030
            index = ((bits * 0x08040201) & 0xFFFFFFFF) >> 24
            self.assertEqual(index, int(raw, 2))
            self.assertEqual(instructions, 15_728_685)
            requests.add(raw)
        self.assertEqual(requests, {bytes(bits) for bits in product(b"01", repeat=4)})
        self.assertEqual(len(forwarding.SAMPLES), len(requests))

    def test_stores_reloads_and_independent_arithmetic(self):
        # Pair the first and last terms of each arithmetic progression.
        # A separate read always sees the value before the first update.
        n = 1_048_576
        last = (400001 + 127 * n, 700003 + 131 * n)
        for args in forwarding.SAMPLES:
            raw, answer, _ = forwarding.fixture(*args)
            words = unpack("<8Q", answer)
            self.assertEqual(words[:2], last)
            if raw[3:] == b"1":
                sums = ((400128 + last[0]) * (n // 2), (700134 + last[1]) * (n // 2))
            else:
                sums = (400001 * n, 700003 * n)
            self.assertEqual(words[2:4], sums)
            self.assertEqual(words[4:], tuple((i + 2 * i + 2) * n for i in range(1, 5)))

    def test_controlled_contrasts(self):
        samples = {forwarding.label(*args): forwarding.fixture(*args) for args in forwarding.SAMPLES}
        self.assertEqual(len(samples), 16)
        contrasts = forwarding.comparisons()
        keys = ("storage", "distances", "shapes", "targets")
        self.assertEqual(set(contrasts), set(keys))
        for offset, key in enumerate(keys):
            pairs = contrasts[key]
            self.assertCountEqual([name for pair in pairs for name in pair], list(samples))
            for first, second in pairs:
                a, x, n = samples[first]
                b, y, m = samples[second]
                self.assertEqual(n, m)
                self.assertEqual(a[offset:offset+1], b"0")
                self.assertEqual(b, a[:offset] + b"1" + a[offset+1:])
                self.assertEqual(x[:16] + x[32:], y[:16] + y[32:])
                self.assertEqual(x[16:32] != y[16:32], key == "targets")

    def test_unknown_or_misordered_fields(self):
        for i, value in enumerate(("split", 0, "array", "separate\n")):
            args = list(forwarding.SAMPLES[0])
            args[i] = value
            with self.subTest(field=i), self.assertRaises(Invalid):
                forwarding.fixture(*args)
