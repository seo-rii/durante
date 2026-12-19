"""Offline checks for the Rust CPU comparison. No compiler or worker needed."""

from unittest import TestCase

from experiments.locality import device_rust as study


class DeviceRust(TestCase):
    def test_small_controls(self):
        expected = {
            "jumps": [369, 18446744073709551247, 69001132, 18446744073640550415,
                      13311826023128401056, 7397932685109520100, 8934917580935526925,
                      12022370368075561409, 18321810490115112905, 9546718583573201633],
            "overlap": [0, 0, 19, 0, 1122, 0, 5057, 0, 17521, 2],
            "zerosum": [0, 0, 0, 1, 0, 7, 1, 138, 0, 1209],
            "reach": [1, 1, 2000007, 2000007, 2900161775975839485,
                      16483937627302755540, 3979292639096730302, 2130408352088697176,
                      2090168587255914464, 10303633447749222345],
        }
        self.assertEqual(study.SIZES.keys(), expected.keys())
        self.assertEqual(study.ALGORITHMS.keys(), expected.keys())
        actual = {task: [] for task in expected}
        for case in study.controls():
            task, n, variant, seed = case
            with self.subTest(case=case):
                raw = study.make(task, n, variant, seed)
                self.assertEqual(raw, study.make(*case))
                self.assertEqual(raw.split()[:2], [task.encode(), str(n).encode()])
                self.assertTrue(raw.isascii() and raw.endswith(b"\n"))
                self.assertNotIn(b"\0", raw)
                actual[task].append(study.oracle(raw))
        self.assertEqual(actual, expected)

    def test_answers_include_ties_expiry_and_shared_descendants(self):
        # A jump of length 3 is forbidden. Visiting the negative square is useful.
        base = 1_000_003
        self.assertEqual(study.oracle(b"jumps 5 2\n4 2 4 -5 3\n"),
                         (4 * base**4 + 2 * base**3 + 6 * base**2 - 3 * base) % 2**64)
        # Two intervals merely touch, two are identical.
        self.assertEqual(study.oracle(b"overlap 4 5\n0 3\n3 5\n1 4\n1 4\n"), 9)
        self.assertEqual(study.oracle(b"zerosum 5\n1 -1 0 2 -2\n"), 6)
        self.assertEqual(study.oracle(b"zerosum 4\n0 0 0 0\n"), 10)
        # The diamond has two paths to 3 but only four reachable vertices from 0.
        self.assertEqual(study.oracle(b"reach 4 4\n0 1\n0 2\n1 3\n2 3\n"),
                         4 * base**3 + 2 * base**2 + 2 * base + 1)

    def test_structured_cases_keep_the_intended_distribution(self):
        def numbers(task, variant=1):
            return list(map(int, study.make(task, 128, variant, 73).split()[2:]))

        k, *prices = numbers("jumps")
        self.assertEqual(k, 67)
        self.assertEqual([abs(p) for p in prices], numbers("jumps", 0)[1:])
        self.assertTrue(all(p <= 0 if (i // 32) % 2 == 0 else p >= 0
                            for i, p in enumerate(prices)))
        horizon, *points = numbers("overlap")
        self.assertTrue(all(x % (horizon // 1024) == 0 for x in points))
        values = numbers("zerosum")
        self.assertEqual(values[::2], [-x for x in values[1::2]])
        m, *edges = numbers("reach")
        self.assertEqual(m, numbers("reach", 0)[0])
        pairs = set(zip(edges[::2], edges[1::2], strict=True))
        self.assertEqual(len(pairs), m)
        self.assertTrue(all(u < 64 <= v for u, v in pairs))

    def test_invalid_requests_fail_before_generation(self):
        for case in [("unknown", 1, 0, 1), ("reach", 0, 0, 1), ("reach", 1, 2, 1),
                     ("jumps", 1, 0, 0), ("zerosum", 1, 0, 2**32),
                     ("overlap", study.SIZES["overlap"][-1] + 1, 1, 1)]:
            with self.subTest(case=case), self.assertRaises(ValueError):
                study.make(*case)
