"""Validate binary prefix counts including leading zeros, duplicates and empty inputs."""
from itertools import product
from pathlib import Path
from shutil import which
import subprocess
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless

from . import prefixes
from collect import Invalid


def strings(n, width, state):
    seen = set()
    for _ in range(n):
        state = (0x19660d * state + 0x3c6ef35f) & 0xffffffff
        word = f"{state:032b}"[:width].zfill(32)
        seen.update(word[:k] for k in range(1, 33))
    return len(seen)


BAD = (b"", b"5 2", b"262145 3 5", b"3 0 0", b"1 33 1", b"-1 1 2",
       b"5 3 -1", b"1 3 4294967296", b"1 1 1 2", b"5 1 +1")


class Prefixes(TestCase):
    def test_counting_by_string_length(self):
        for args in product((0, 1, 2, 9, 128), (1, 3, 16, 31, 32), (0, 1, 2**32 - 1)):
            self.assertEqual(prefixes.count(*args), strings(*args), args)
        self.assertEqual(prefixes.count(3, 1, 0), 33)
        self.assertEqual(prefixes.count(2, 1, 0), 32)

    def test_unregistered_inputs_and_invalid_parameters(self):
        for pair in ((1024, "unknown"), (1025, "wide"), (1024., "narrow")):
            with self.assertRaises(Invalid):
                prefixes.generate(*pair)
        for args in ((True, 1, 0), (1, 0, 0), (0, 33, 0), (262145, 2, 0), (1, 1, 2**32)):
            with self.assertRaises(Invalid):
                prefixes.count(*args)

    def test_fixed_outputs(self):
        self.assertEqual([int(prefixes.generate(*s)[1]) for s in prefixes.SAMPLES],
                         [3297, 23609, 8138, 313190, 8210, 3961163])
        # Twenty leading zero bits and all nodes of the remaining 12 levels.
        self.assertEqual(prefixes.count(262144, 12, prefixes.SEED), 20 + 8190)

    @skipUnless(which("g++") and which("rustc"), "GCC and Rust required")
    def test_both_methods_with_both_compilers(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            plan, cases = prefixes.prepare(root)
            self.assertEqual(set(cases), set(prefixes.labels()))
            self.assertEqual(len(plan["samples"]), 6)
            samples = [prefixes.generate(*pair) for pair in prefixes.SAMPLES]
            for args in ((0, 32, 2**32 - 1), (2, 1, 0), (3, 1, 0), (7, 32, 1), (101, 8, 2**32 - 1)):
                raw = ("%d %d %d\n" % args).encode("ascii")
                samples.append((raw, f"{strings(*args)}\n".encode("ascii")))
            for build in prefixes.BUILDS:
                for raw, output in samples:
                    p = subprocess.run([root / build], input=raw, capture_output=True, timeout=10, check=True)
                    self.assertEqual((p.stdout, p.stderr), (output, b""), (build, raw))
                for raw in BAD:
                    p = subprocess.run([root / build], input=raw, capture_output=True, timeout=10)
                    self.assertGreater(p.returncode, 0, (build, raw))
                    self.assertEqual(p.stdout, b"")
