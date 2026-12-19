"""Check long-pair generators and tiny exact references without timing a host."""
from hashlib import sha256
from unittest import TestCase

from . import device_long as cases


class DeviceLong(TestCase):
    def test_hand_solved_instances(self):
        examples = (
            # Choose weights 2 and 5. No item fits the second example.
            (b"pack 5 7\n3 4\n4 5\n2 4\n6 11\n5 9\n", 13),
            (b"pack 1 2\n3 1\n", 0),
            # One duplicate pair, three pairs on the boundary, one far point.
            (b"radius 5 5\n0 0\n3 4\n0 0\n6 8\n49999 0\n", 4),
            # Distances [[0,1,3], [6,0,2], [4,5,0]] include an indirect shortcut.
            (b"routes 3\n019\n002\n400\n", 15581792930271379750),
            # (-1 + x)(1 + x) gives coefficients 2**32 - 1, 0, 1.
            (b"poly 2\n4294967295 1\n1 1\n", 5466097995462792017),
            (b"poly 1\n2147483648\n2\n", 12638153115695167455),
        )
        for raw, expected in examples:
            with self.subTest(raw=raw):
                self.assertEqual(cases.oracle(raw), expected)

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
                         "046b03baa9fb605e771379ad73275d8a20553d5bcc78279bca177bea6baae9e6")

    def test_paired_distributions(self):
        def pair(task):
            return [cases.make(task, 32, v, 411).splitlines()[1:] for v in (0, 1)]

        for task in ("pack", "radius"):
            a, b = pair(task)
            self.assertEqual([line.split()[::-1] for line in a], [line.split() for line in b])
        self.assertEqual(cases.oracle(cases.make("radius", 32, 0, 411)),
                         cases.oracle(cases.make("radius", 32, 1, 411)))
        sparse, dense = pair("routes")
        self.assertNotEqual(sparse, dense)
        for i, (a, b) in enumerate(zip(sparse, dense, strict=True)):
            self.assertEqual(a[i], ord("0"))
            self.assertNotEqual(a[(i + 1) % len(a)], ord("0"))
            self.assertTrue(all(x == ord("0") or x == y for x, y in zip(a, b, strict=True)))
        (a, b), (c, d) = pair("poly")
        self.assertEqual(b, d)
        self.assertIn(b"0", c.split())
        self.assertTrue(all(y in (b"0", x) for x, y in zip(a.split(), c.split(), strict=True)))

    def test_parameters(self):
        self.assertEqual(cases.SIZES.keys(), cases.ALGORITHMS.keys())
        for task, sizes in cases.SIZES.items():
            self.assertEqual(len(sizes), 4)
            self.assertEqual(tuple(sorted(set(sizes))), sizes)
            for n, variant, seed in ((0, 0, 1), (sizes[-1] + 1, 0, 1), (1, 2, 1),
                                     (1, 0, 0), (1, 0, 2**32)):
                with self.assertRaises(ValueError):
                    cases.make(task, n, variant, seed)
