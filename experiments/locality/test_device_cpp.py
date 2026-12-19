"""Check the C++ pair inputs and brute-force references without a compiler."""
from hashlib import sha256
from unittest import TestCase

from . import device_cpp as cases


class DeviceCpp(TestCase):
    def test_known_answers(self):
        # Hand-checked answer sequences before the unsigned fold.
        examples = (
            # Distinct counts 1, 2, 3, 2, 1 in the original query order.
            (b"ranges 5\n0 0 1 2 2\n0 1\n0 2\n0 4\n2 4\n4 4\n", 1104082019771101534),
            # LCAs 1, 0, 2, 3, 0 include self and root queries.
            (b"lca 5\n0 0 1 1\n3 4\n2 4\n2 2\n3 3\n0 1\n", 16815592935929780505),
            # Match starts 0, 1, 2 and the empty sequence.
            (b"match 5\nAAA\nAAAAA\n", 15657232601398921512),
            (b"match 5\nAAA\nAACAA\n", 14695981039346656037),
            # Lower medians 2, 2, 2, 1 when removing tied values.
            (b"median 5 2\n4 2 2 3 1\n", 11417908805339401996),
        )
        for raw, answer in examples:
            with self.subTest(raw=raw):
                self.assertEqual(cases.oracle(raw), answer)

    def test_controls(self):
        digest = sha256()
        for args in cases.controls():
            raw = cases.make(*args)
            self.assertTrue(raw.isascii())
            self.assertNotIn(b"\x00", raw)
            self.assertTrue(raw.endswith(b"\n"))
            self.assertEqual(raw.split()[:2], [args[0].encode(), str(args[1]).encode()])
            digest.update(raw)
            digest.update(cases.oracle(raw).to_bytes(8, "little"))
        self.assertEqual(digest.hexdigest(),
                         "5a46e26aa00a342a1f8a02a1df661cfc2b72405109826dc2a67a32921e8519c2")

    def test_distributions_and_seeds(self):
        self.assertEqual(cases.SIZES.keys(), cases.ALGORITHMS.keys())
        for task, sizes in cases.SIZES.items():
            self.assertEqual(tuple(sorted(set(sizes))), sizes)
            samples = {cases.make(task, 129, variant, seed)
                       for variant in (0, 1) for seed in (0x6A09E667, 0xBB67AE85)}
            self.assertEqual(len(samples), 4, task)
        random = cases.make("lca", 129, 0, 41).splitlines()
        path = cases.make("lca", 129, 1, 41).splitlines()
        self.assertEqual(random[2:], path[2:])
        self.assertEqual(list(map(int, path[1].split())), list(range(128)))
        tied = cases.make("median", 32, 1, 41).splitlines()[1]
        self.assertEqual(len(set(tied.split())), 1)

    def test_reject_invalid_parameters(self):
        for args in (("unknown", 5, 0, 1), ("ranges", 0, 0, 1), ("match", 1, 2, 1),
                     ("lca", 5, 1, 0), ("median", 15, 0, 2**32)):
            with self.assertRaises(ValueError):
                cases.make(*args)
