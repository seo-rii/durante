"""Check cross-list multiplicities, rank spacing and all four registered solvers."""
from collections import Counter
from itertools import product
from pathlib import Path
from shutil import which
import subprocess
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless

from . import colors
from collect import Invalid


ANSWERS = {4096: 4032, 32768: 262593, 262144: 16782146}
SMALL = ((1, 1, 1, 0), (1, 4096, 1024, 0), (6, 4, 3, 0), (13, 3, 251, 2**32 - 1),
         (17, 4096, 1024, 143), (64, 23, 10, 2711))
INVALID = ((0, 1, 1, 0), (262145, 1, 1, 0), (1, 0, 1, 0), (1, 4097, 1, 0),
           (1, 1, 0, 0), (1, 1, 1025, 0), (1, 1, 1, -1), (1, 1, 1, 2**32))


def brute(n, k, spacing, state):
    """Generate the actual codes and compare every left position to every right one."""
    codes = []
    for _ in range(2 * n):
        state = (0x19660D * state + 0x3C6EF35F) & 0xffffffff
        codes.append(((state * k) >> 32) * spacing)
    return sum(a == b for a, b in product(codes[:n], codes[n:]))


class Colors(TestCase):
    def test_small_cross_products(self):
        self.assertEqual(colors.matches(6, 4, 3, 0), 11)
        for args in product(range(1, 9), range(1, 9), (1, 17, 1024), (0, 1, 99, 2**32 - 1)):
            self.assertEqual(colors.matches(*args), brute(*args), args)
        self.assertEqual(colors.matches(262144, 1, 1024, 0), 2**36)

    def test_invalid_inputs(self):
        for args in (*INVALID, (True, 1, 1, 0), (1, 1.0, 1, 0), (1, 1, False, 0), (1, 1, 1, 1.0)):
            with self.assertRaises(Invalid):
                colors.matches(*args)
        for pair in ((4096.0, "dense"), (4097, "dense"), (4096, "missing")):
            with self.assertRaises(Invalid):
                colors.generate(*pair)

    def test_fixed_answers_and_schedule(self):
        plan = colors.STUDY.plan()
        self.assertEqual(len(plan["samples"]), 6)
        for n, order in colors.SAMPLES:
            raw, answer = colors.generate(n, order)
            spacing = {"dense": 1, "dispersed": 1024}[order]
            self.assertEqual(raw, f"{n} 4096 {spacing} 3222937638\n".encode())
            self.assertEqual(answer, f"{ANSWERS[n]}\n".encode())
            sample = plan["samples"][f"{n}/{order}"]
            self.assertEqual(sample["stdin"], colors.trial.benchmark.sha(raw))
            self.assertEqual(sample["stdout"], colors.trial.benchmark.sha(answer))
        labels = set(colors.labels())
        self.assertEqual(len(labels), 24)
        counts = {(key, arm): runs for key in labels for arm, runs in (("native", 8), ("base", 2), ("plus", 2))}
        for cpu in colors.trial.CPUS:
            self.assertEqual(Counter(colors.schedule(cpu)), counts)

    @skipUnless(which("g++") and which("rustc"), "GCC and Rust required")
    def test_both_methods_in_both_languages(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            plan, cases = colors.prepare(root)
            self.assertEqual(set(cases), set(colors.labels()))
            self.assertEqual(plan["samples"], colors.STUDY.plan()["samples"])
            samples = [colors.generate(*pair) for pair in colors.SAMPLES]
            samples.extend((("%d %d %d %d\n" % args).encode(), f"{brute(*args)}\n".encode()) for args in SMALL)
            samples.append((b"262144 1 1024 0\n", b"68719476736\n"))
            bad = [("%d %d %d %d" % args).encode() for args in INVALID]
            bad.extend((b"", b"1 2 3", b"-1 1 1 0", b"1 1 +1 0", b"1 1 1 0 0", b"1 1 1 0x"))
            for build in colors.BUILDS:
                for raw, output in samples:
                    p = subprocess.run([root / build], input=raw, capture_output=True, timeout=10, check=True)
                    self.assertEqual((p.stdout, p.stderr), (output, b""), (build, raw))
                for raw in bad:
                    p = subprocess.run([root / build], input=raw, capture_output=True, timeout=10)
                    self.assertGreater(p.returncode, 0, (build, raw))
                    self.assertEqual(p.stdout, b"")
