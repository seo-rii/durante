"""Check the room-key oracle against a small ring stored in a plain list."""
from itertools import product
from pathlib import Path
from shutil import which
import subprocess
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless

from . import roomkeys as keys
from collect import Invalid


def naive(n, capacity, window, seed):
    held, issued = [], []
    for i in range(n):
        for bits in (13, -17, 5):
            seed ^= seed << bits if bits > 0 else seed >> -bits
            seed %= 2**32
        value, group = divmod(seed, 8)
        room = value * (window if group else n) // 2**29 + 1
        if room in held:
            held.remove(room)
        else:
            issued.append((i + 1) * room)
        held.insert(0, room)
        del held[capacity:]
    return len(issued), sum(issued)


INVALID = ((0, 1, 1, 1), (524289, 1, 1, 1), (8, 0, 1, 1), (8, 9, 1, 1),
           (8, 1, 0, 1), (8, 1, 9, 1), (8, 1, 1, 0), (8, 1, 1, 2**32))


class RoomKeys(TestCase):
    def test_recency_and_reissue(self):
        # Requests 1, 3, 1, 2, 3, 1, 1, 2. Refreshing 1 makes 3 the first key returned.
        self.assertEqual(keys.solve(8, 2, 3, 114), (6, 52))
        for n in range(1, 15):
            for capacity, window, seed in product(range(1, n + 1), range(1, n + 1), (1, keys.SEED, 2**32 - 1)):
                args = n, capacity, window, seed
                self.assertEqual(keys.solve(*args), naive(*args), args)
        for args in (*INVALID, (8.0, 1, 1, 1), (8, True, 1, 1), (8, 2, True, 1), (8, 2, 1, True)):
            with self.assertRaises(Invalid):
                keys.solve(*args)
        for sample in ((4096.0, "local"), (65536, "other"), (10, "global")):
            with self.assertRaises(Invalid):
                keys.generate(*sample)

    def test_registered_outputs(self):
        expected = ((554, 2181295581), (3856, 16076113970),
                    (7860, 8246152287229), (61532, 65953543040949),
                    (62537, 4230716929243950), (492518, 33723909524702182))
        self.assertEqual(len(set(keys.labels())), 24)
        self.assertEqual(keys.SAMPLES, tuple(product((4096, 65536, 524288), ("local", "global"))))
        for (n, order), pair in zip(keys.SAMPLES, expected, strict=True):
            data, answer = keys.generate(n, order)
            self.assertEqual(data, f"{n} {n // 16} {64 if order == 'local' else n} 1922487475\n".encode())
            self.assertEqual(answer, b"%d %d\n" % pair)
            self.assertLessEqual(pair[1], n * n * (n + 1) // 2)
            self.assertLess(n * n * (n + 1) // 2, 2**64)

    @skipUnless(which("g++") and which("rustc"), "GCC and Rust required")
    def test_registered_binaries_and_invalid_input(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            plan, programs = keys.prepare(root)
            self.assertEqual(plan, keys.STUDY.plan())
            self.assertEqual(set(programs), set(keys.labels()))
            good = [keys.generate(*sample) for sample in keys.SAMPLES]
            for args in ((1, 1, 1, 1), (8, 2, 3, 114), (17, 1, 1, 100), (19, 19, 19, 2**32 - 1),
                         (203, 7, 11, 2**32 - 1), (1001, 43, 1, 51)):
                good.append((b"%d %d %d %d\n" % args, b"%d %d\n" % naive(*args)))
            bad = [b"%d %d %d %d\n" % args for args in INVALID]
            bad.extend((b"", b"4 2 1", b"4 +2 1 1", b"4 2 1 -1", b"4 2 1 1a", b"4 2 1 1 1"))
            for name in keys.BUILDS:
                for data, answer in good:
                    p = subprocess.run([root / name], input=data, capture_output=True, timeout=10, check=True)
                    self.assertEqual((p.stdout, p.stderr), (answer, b""), (name, data))
                for data in bad:
                    p = subprocess.run([root / name], input=data, capture_output=True, timeout=10)
                    self.assertNotEqual(p.returncode, 0, (name, data))
                    self.assertEqual((p.stdout, p.stderr), (b"", b""))
