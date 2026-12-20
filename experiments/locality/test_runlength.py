"""Check byte run boundaries, variable-length counts and all four encoders."""
from collections import Counter
from itertools import product
from pathlib import Path
from shutil import which
import subprocess
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless

from . import runlength
from collect import Invalid


ANSWERS = {
    (4096, "clustered"): (74, 54922),
    (4096, "noisy"): (8160, 8357444),
    (65536, "clustered"): (1207, 16832811),
    (65536, "noisy"): (130576, 2139384388),
    (1048576, "clustered"): (19164, 4253881146),
    (1048576, "noisy"): (2089216, 547675874368),
}
BOUNDARIES = (1, 127, 128, 16383, 16384)
# The eighth adjacent XOR is 0x80, 0x01 or 0x00 for these seeds.
LANES = ((9, 65536, 564), (9, 65536, 496), (9, 65536, 17))
INVALID = ((0, 1, 0), (1048577, 1, 0), (1, -1, 0), (1, 65537, 0), (1, 1, -1), (1, 1, 2**32))


def brute(n, rate, state):
    """Materialize the stream and emit a value and base-128 bytes for each run."""
    stream = bytearray(n)
    previous = 0
    for i in range(n):
        state = (0x19660D * state + 0x3C6EF35F) & 0xffffffff
        if state < rate * 65536:
            previous = state // 256 % 256
        stream[i] = previous
    out = bytearray()
    start = checksum = 0
    while start < n:
        end = start + 1
        while end < n and stream[end] == stream[start]:
            end += 1
        out.append(stream[start])
        length = end - start
        while length >= 128:
            out.append(128 + length % 128)
            length //= 128
        out.append(length)
        checksum += end
        start = end
    return len(out), checksum


class RunLength(TestCase):
    def test_byte_boundaries_and_run_lengths(self):
        for n, size in zip(BOUNDARIES, (2, 2, 3, 3, 4), strict=True):
            self.assertEqual(runlength.encoded(n, 0, 0), (size, n))
        for args in product(range(1, 25), (0, 1, 512, 32768, 65536), (0, 17, 496, 564, 2**32 - 1)):
            self.assertEqual(runlength.encoded(*args), brute(*args), args)

    def test_invalid_inputs(self):
        for args in (*INVALID, (True, 1, 0), (1, 1.0, 0), (1, 1, False)):
            with self.assertRaises(Invalid):
                runlength.encoded(*args)
        for pair in ((4096.0, "noisy"), (4097, "noisy"), (4096, "missing")):
            with self.assertRaises(Invalid):
                runlength.generate(*pair)

    def test_fixed_answers_and_schedule(self):
        self.assertEqual(set(runlength.SAMPLES), set(ANSWERS))
        for (n, order), (size, checksum) in ANSWERS.items():
            raw, output = runlength.generate(n, order)
            rate = {"clustered": 512, "noisy": 65536}[order]
            self.assertEqual(raw, f"{n} {rate} 27012026\n".encode())
            self.assertEqual(output, f"{size} {checksum}\n".encode())
        labels = set(runlength.labels())
        self.assertEqual(len(labels), 24)
        counts = {(key, arm): runs for key in labels for arm, runs in (("native", 8), ("base", 2), ("plus", 2))}
        for cpu in runlength.trial.CPUS:
            self.assertEqual(Counter(runlength.schedule(cpu)), counts)

    @skipUnless(which("g++") and which("rustc"), "GCC and Rust required")
    def test_both_methods_in_both_languages(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            plan, cases = runlength.prepare(root)
            self.assertEqual(plan["samples"], runlength.STUDY.plan()["samples"])
            self.assertEqual(set(cases), set(runlength.labels()))
            samples = []
            for (n, order), (size, checksum) in ANSWERS.items():
                raw = cases[f"gcc-scalar/{n}/{order}"].stdin
                answer = f"{size} {checksum}\n".encode()
                self.assertEqual(plan["samples"][f"{n}/{order}"]["stdout"], runlength.trial.benchmark.sha(answer))
                samples.append((raw, answer))
            small = [(n, 0, 0) for n in BOUNDARIES] + list(LANES)
            small.extend((n, 32768, 2**32 - 1) for n in range(7, 19))
            samples.extend((("%d %d %d\n" % args).encode(), ("%d %d\n" % brute(*args)).encode()) for args in small)
            bad = [("%d %d %d" % args).encode() for args in INVALID]
            bad.extend((b"", b"1 2", b"-1 1 0", b"1 +1 0", b"1 1 0 0", b"1 1 0x"))
            for build in runlength.BUILDS:
                for raw, output in samples:
                    p = subprocess.run([root / build], input=raw, capture_output=True, timeout=10, check=True)
                    self.assertEqual((p.stdout, p.stderr), (output, b""), (build, raw))
                for raw in bad:
                    p = subprocess.run([root / build], input=raw, capture_output=True, timeout=10)
                    self.assertGreater(p.returncode, 0, (build, raw))
                    self.assertEqual(p.stdout, b"")
