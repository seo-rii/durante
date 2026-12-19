"""Fixed work and layout checks for the first-touch controls."""
from itertools import product
from struct import unpack
from unittest import TestCase

from . import sweeps
from collect import Invalid


class Sweeps(TestCase):
    def test_every_bit_pattern_and_instruction_count(self):
        counts = {(1, 8): 4_194_489, (1, 128): 721_073, (4, 8): 16_777_401, (4, 128): 2_883_761}
        requests = set()
        for case in sweeps.SAMPLES:
            mib, width, layout, tail = case
            raw, _, instructions = sweeps.fixture(*case)
            self.assertEqual(tuple(raw), (mib == 4, width == 128, layout == "disjoint", tail == "extra"))
            self.assertEqual(instructions, counts[mib, width] + (25_165_825 if tail == "extra" else 0))
            requests.add(raw)
        self.assertEqual(requests, {bytes(bits) for bits in product(range(2), repeat=4)})
        self.assertEqual(len(sweeps.SAMPLES), len(requests))

    def test_first_and_last_words_after_all_passes(self):
        for case in sweeps.SAMPLES:
            raw, answer, _ = sweeps.fixture(*case)
            n = (4 if raw[0] else 1) << 20
            bases = [i * n * raw[2] for i in range(8)]
            edges = [address for start in bases for address in (start, start + n - 8)]
            memory = {}
            for i, start in enumerate(bases):
                self.assertEqual(start % 4096, 0)
                self.assertLessEqual(start + n, 32 << 20)
                memory[start] = memory[start + n - 8] = i + 1
            self.assertEqual(len(memory), 16 if raw[2] else 2)
            values = unpack("<17Q", answer)
            self.assertEqual(list(values[:16]), [memory[p] for p in edges])
            self.assertEqual(values[-1], 0xfa46cba7e2000001 if raw[3] else 1)

    def test_paired_axes(self):
        samples = {sweeps.label(*case): sweeps.fixture(*case) for case in sweeps.SAMPLES}
        self.assertEqual(len(samples), 16)
        pairs = sweeps.comparisons()
        self.assertEqual(set(pairs), {"layouts", "compute"})
        for axis, offset in (("layouts", 2), ("compute", 3)):
            self.assertCountEqual([key for pair in pairs[axis] for key in pair], list(samples))
            for first, second in pairs[axis]:
                x, left, a = samples[first]
                y, right, b = samples[second]
                self.assertEqual(y, x[:offset] + b"\x01" + x[offset + 1:])
                self.assertEqual(x[offset], 0)
                self.assertEqual(b - a, 0 if offset == 2 else 25_165_825)
                self.assertEqual(left[:128] == right[:128], offset == 3)
                self.assertEqual(left[128:] == right[128:], offset == 2)

    def test_unknown_parameters(self):
        for field, value in enumerate((True, 8.0, "other", "unknown")):
            case = list(sweeps.SAMPLES[0])
            case[field] = value
            with self.assertRaises(Invalid):
                sweeps.fixture(*case)
