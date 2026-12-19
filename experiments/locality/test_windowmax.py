"""Check sliding maxima against explicit windows and both pairs of native solvers."""
from collections import Counter
from itertools import product
from pathlib import Path
from shutil import which
import subprocess
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless

from . import windowmax
from collect import Invalid


ANSWERS = {
    (4096, "rising"): 34225524608,
    (4096, "random"): 16418362906196,
    (65536, "rising"): 8795958777728,
    (65536, "random"): 279187192989490,
    (1048576, "rising"): 2251799678949248,
    (1048576, "random"): 4484939072339454,
}
SMALL = ((1, 1, 0, 0), (9, 1, 2**32 - 1, 0), (9, 9, 2**32 - 1, 2**32 - 1),
         (10, 3, 0xF000, 123), (12, 4, 4095, 42), (17, 4, 2**32 - 1, 321))
INVALID = ((0, 1, 0, 0), (1048577, 1, 0, 0), (1, 0, 0, 0), (1, 2, 0, 0),
           (1, 1, -1, 0), (1, 1, 2**32, 0), (1, 1, 0, -1), (1, 1, 0, 2**32))


def brute(n, width, mask, state):
    """Select bits with XOR and take the maximum of each full slice."""
    values = []
    for i in range(n):
        state = (0x19660D * state + 0x3C6EF35F) & 0xffffffff
        rank = i * 4096
        values.append(rank ^ ((rank ^ state) & mask))
    return sum(max(values[i:i + width]) for i in range(n - width + 1))


class WindowMax(TestCase):
    def test_small_windows(self):
        for n in range(1, 21):
            for args in product((n,), range(1, n + 1), (0, 4095, 0xF000, 2**32 - 1), (0, 99, 2**32 - 1)):
                self.assertEqual(windowmax.maxima(*args), brute(*args), args)

    def test_invalid_inputs(self):
        for args in (*INVALID, (True, 1, 0, 0), (1, 1.0, 0, 0), (1, 1, False, 0), (1, 1, 0, 1.0)):
            with self.assertRaises(Invalid):
                windowmax.maxima(*args)
        for pair in ((4096.0, "rising"), (4097, "rising"), (4096, "missing")):
            with self.assertRaises(Invalid):
                windowmax.generate(*pair)

    def test_fixed_answers_and_schedule(self):
        self.assertEqual(set(windowmax.SAMPLES), set(ANSWERS))
        for (n, order), answer in ANSWERS.items():
            raw, output = windowmax.generate(n, order)
            mask = {"rising": 4095, "random": 4294967295}[order]
            self.assertEqual(raw, f"{n} 257 {mask} 3141592653\n".encode())
            self.assertEqual(output, f"{answer}\n".encode())
        labels = set(windowmax.labels())
        self.assertEqual(len(labels), 24)
        counts = {(key, arm): runs for key in labels for arm, runs in (("native", 8), ("base", 2), ("plus", 2))}
        for cpu in windowmax.trial.CPUS:
            self.assertEqual(Counter(windowmax.schedule(cpu)), counts)

    @skipUnless(which("g++") and which("rustc"), "GCC and Rust required")
    def test_both_methods_in_both_languages(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            plan, cases = windowmax.prepare(root)
            self.assertEqual(set(cases), set(windowmax.labels()))
            self.assertEqual(plan["samples"], windowmax.STUDY.plan()["samples"])
            samples = []
            for n, order in windowmax.SAMPLES:
                raw, answer = windowmax.generate(n, order)
                sample = plan["samples"][f"{n}/{order}"]
                self.assertEqual(sample["stdin"], windowmax.trial.benchmark.sha(raw))
                self.assertEqual(sample["stdout"], windowmax.trial.benchmark.sha(answer))
                samples.append((raw, answer))
            samples.extend((("%d %d %d %d\n" % args).encode(), f"{brute(*args)}\n".encode()) for args in SMALL)
            bad = [("%d %d %d %d" % args).encode() for args in INVALID]
            bad.extend((b"", b"1 1 0", b"-1 1 0 0", b"1 +1 0 0", b"1 1 0 0 0", b"1 1 0 0x"))
            for build in windowmax.BUILDS:
                for raw, output in samples:
                    p = subprocess.run([root / build], input=raw, capture_output=True, timeout=10, check=True)
                    self.assertEqual((p.stdout, p.stderr), (output, b""), (build, raw))
                for raw in bad:
                    p = subprocess.run([root / build], input=raw, capture_output=True, timeout=10)
                    self.assertGreater(p.returncode, 0, (build, raw))
                    self.assertEqual(p.stdout, b"")
