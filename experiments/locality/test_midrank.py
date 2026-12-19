"""Check the lower central rank, tied keys and all four median solvers."""
from collections import Counter
from itertools import product
from pathlib import Path
from shutil import which
import subprocess
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless

from . import midrank
from collect import Invalid


ANSWERS = {
    8192: {"distinct": 2136134822, "repeated": 7},
    65536: {"distinct": 2141446230, "repeated": 7},
    524288: {"distinct": 2150019746, "repeated": 8},
}
SMALL = ((1, 32, 0), (2, 32, 0), (3, 32, 2**32 - 1), (10, 4, 0), (17, 1, 4096), (256, 32, 20))
INVALID = ((0, 1, 0), (524289, 1, 0), (1, 0, 0), (1, 33, 0), (1, 1, -1), (1, 1, 2**32))


def brute(n, width, state):
    """Generate the truncated keys and order the entire list."""
    keys = []
    for _ in range(n):
        state = (0x19660D * state + 0x3C6EF35F) & 0xffffffff
        keys.append(state // 2**(32 - width))
    return sorted(keys)[(n - 1) // 2]


class Midrank(TestCase):
    def test_middle_and_ties(self):
        # The two central keys share the same upper half but differ in the low half.
        self.assertEqual(midrank.lower_median(256, 32, 20), 2256589194)
        for args in product(range(1, 10), (1, 4, 16, 31, 32), (0, 1, 99, 2**32 - 1)):
            self.assertEqual(midrank.lower_median(*args), brute(*args), args)

    def test_invalid_inputs(self):
        for args in (*INVALID, (True, 1, 0), (1, 1.0, 0), (1, 1, False)):
            with self.assertRaises(Invalid):
                midrank.lower_median(*args)
        for pair in ((8192.0, "distinct"), (8193, "distinct"), (8192, "missing")):
            with self.assertRaises(Invalid):
                midrank.generate(*pair)

    def test_fixed_answers_and_schedule(self):
        plan = midrank.STUDY.plan()
        self.assertEqual(len(plan["samples"]), 6)
        for n, order in midrank.SAMPLES:
            raw, answer = midrank.generate(n, order)
            width = {"distinct": 32, "repeated": 4}[order]
            self.assertEqual(raw, f"{n} {width} 1374429222\n".encode())
            self.assertEqual(answer, f"{ANSWERS[n][order]}\n".encode())
            sample = plan["samples"][f"{n}/{order}"]
            self.assertEqual(sample["stdin"], midrank.trial.benchmark.sha(raw))
            self.assertEqual(sample["stdout"], midrank.trial.benchmark.sha(answer))
        labels = set(midrank.labels())
        self.assertEqual(len(labels), 24)
        counts = {(key, arm): runs for key in labels for arm, runs in (("native", 8), ("base", 2), ("plus", 2))}
        for cpu in midrank.trial.CPUS:
            self.assertEqual(Counter(midrank.schedule(cpu)), counts)

    @skipUnless(which("g++") and which("rustc"), "GCC and Rust required")
    def test_both_methods_in_both_languages(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            plan, cases = midrank.prepare(root)
            self.assertEqual(set(cases), set(midrank.labels()))
            self.assertEqual(plan["samples"], midrank.STUDY.plan()["samples"])
            samples = [midrank.generate(*pair) for pair in midrank.SAMPLES]
            samples.extend((("%d %d %d\n" % args).encode(), f"{brute(*args)}\n".encode()) for args in SMALL)
            bad = [("%d %d %d" % args).encode() for args in INVALID]
            bad.extend((b"", b"1 2", b"-1 1 0", b"1 +1 0", b"1 1 0 0", b"1 1 0x"))
            for build in midrank.BUILDS:
                for raw, output in samples:
                    p = subprocess.run([root / build], input=raw, capture_output=True, timeout=10, check=True)
                    self.assertEqual((p.stdout, p.stderr), (output, b""), (build, raw))
                for raw in bad:
                    p = subprocess.run([root / build], input=raw, capture_output=True, timeout=10)
                    self.assertGreater(p.returncode, 0, (build, raw))
                    self.assertEqual(p.stdout, b"")
