"""Check the Rust memory workloads independently of either native implementation."""
from collections import Counter
from math import isqrt
from unittest import TestCase

from . import device, device_memory as cases


def count_primes(n):
    """Count the unsieved integers >=2 at floor(n/i) without building a full table."""
    if n < 2:
        return 0
    small = range(1, isqrt(n) + 1)
    values = sorted(set(small) | {n // i for i in small}, reverse=True)
    counts = {v: v - 1 for v in values}
    for p in range(2, isqrt(n) + 1):
        if counts[p] > counts[p - 1]:
            for v in values:
                if v < p * p:
                    break
                counts[v] -= counts[v // p] - counts[p - 1]
    return counts[n]


def full_answer(raw):
    """Verify even the largest registered outputs without running a guest program."""
    task, size, *data = raw.split()
    n = int(size)
    if task == b"sieve":
        start = int(data[0])
        return count_primes(start + n - 1) - count_primes(start - 1)
    if task == b"matrix":
        import numpy as np

        # Exact even at the largest size, with at most 512 * 81 per entry.
        values = np.frombuffer(b"".join(data), dtype=np.uint8).astype(np.uint32) - 48
        a, b = values.reshape(2, n, n)
        return cases._digest(map(int, (a @ b).flat))
    if task == b"lcs":
        # One bit per increase in a row of the LCS table.
        a, b = data
        positions = Counter()
        for j, char in enumerate(b):
            positions[char] |= 1 << j
        row = 0
        for char in a:
            possible = positions[char] | row
            row = possible & ~(possible - (2 * row + 1))
        return row.bit_count()
    return cases.oracle(raw)


class DeviceMemory(TestCase):
    def test_all_registered_answers_and_input_hashes(self):
        records = device.registered(device.MEMORY)
        for first, second in zip(records[::2], records[1::2], strict=True):
            with self.subTest(case=first["case"]):
                raw = cases.make(*(first[k] for k in ("problem", "n", "variant", "seed")))
                answer = full_answer(raw)
                for r in (first, second):
                    self.assertEqual(r["input_sha256"], device.worker.digest(raw))
                    self.assertEqual(r["output"], answer)

    def test_hand_solved_answers(self):
        examples = (
            (b"sieve 1 1\n", 0),
            (b"sieve 1 2\n", 1),
            (b"sieve 9 2\n", 4),  # Exclude 11 at the right endpoint.
            # The matrix product in row-major order is 19, 22, 43, 50.
            (b"matrix 2\n12\n34\n56\n78\n", 9815556963722120005),
            (b"matrix 4\n" + b"9999\n" * 8, 12643734691106903205),  # 324 per entry
            (b"cycle 3 128\n1 2 0\n", 16906520802787011418),  # 2, 0, 1
            (b"cycle 1 128\n0\n", 12638153115695167455),
            (b"lcs 5\nabcde\nacbde\n", 4),
            (b"lcs 3\naaa\nbbb\n", 0),
            (b"lcs 4\nbaaa\naaba\n", 3),
        )
        for raw, expected in examples:
            with self.subTest(raw=raw):
                self.assertEqual(cases.oracle(raw), expected)
                self.assertEqual(full_answer(raw), expected)
        with self.assertRaisesRegex(ValueError, "cycle"):
            cases.oracle(b"cycle 4 128\n1 0 3 2\n")

    def test_controls(self):
        count = Counter()
        for args in cases.controls():
            task, n, variant, _ = args
            count[task, variant] += 1
            raw = cases.make(*args)
            self.assertEqual(cases.make(*args), raw)
            self.assertTrue(raw.isascii() and raw.endswith(b"\n"))
            self.assertEqual(raw.split()[:2], [task.encode(), str(n).encode()])
            self.assertIn(cases.oracle(raw), range(2**64))
            self.assertEqual(full_answer(raw), cases.oracle(raw))
        self.assertEqual(count, {(task, variant): 5 for task in cases.SIZES for variant in (0, 1)})

    def test_distributions(self):
        def pair(task):
            return [cases.make(task, 37, variant, 73) for variant in (0, 1)]

        self.assertEqual(pair("sieve"), [b"sieve 37 1\n", b"sieve 37 38\n"])
        full, sparse = [raw.splitlines()[1:] for raw in pair("matrix")]
        self.assertEqual(full[:37], sparse[:37])
        self.assertNotEqual(full, sparse)
        for i, row in enumerate(sparse[37:]):
            self.assertEqual(row, b"0" * i + full[i + 37][i:i+1] + b"0" * (36 - i))
        ordered, shuffled = pair("cycle")
        self.assertEqual(len(ordered), len(shuffled))
        self.assertEqual(ordered.splitlines()[0], b"cycle 37 128")
        self.assertEqual(list(map(int, ordered.split()[3:])), list(range(1, 37)) + [0])
        self.assertNotEqual(ordered, shuffled)
        self.assertEqual(sorted(map(int, shuffled.split()[3:])), list(range(37)))
        self.assertNotEqual(cases.oracle(ordered), cases.oracle(shuffled))
        small, large = [raw.split()[2:] for raw in pair("lcs")]
        for a, b in zip(small, large, strict=True):
            self.assertEqual((len(a), len(b)), (37, 37))
            self.assertEqual(set(a), set(b"ab"))
            self.assertTrue(b.isalpha() and b.islower() and len(set(b)) > 2)

    def test_parameters(self):
        self.assertEqual(cases.ALGORITHMS.keys(), cases.SIZES.keys())
        for task, sizes in cases.SIZES.items():
            self.assertEqual(len(sizes), 4)
            self.assertEqual(tuple(sorted(set(sizes))), sizes)
            for n, variant, seed in ((0, 0, 1), (sizes[-1] + 1, 0, 1), (1, True, 1), (1, 2, 1),
                                     (1, 0, 0), (1, 0, 2**32)):
                with self.assertRaises(ValueError):
                    cases.make(task, n, variant, seed)
