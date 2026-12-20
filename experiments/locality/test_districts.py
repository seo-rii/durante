"""Check the path-based oracle, both SCC algorithms and their registered input shapes."""
from collections import Counter
from itertools import product
from pathlib import Path
from shutil import which
import subprocess
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless

from . import districts
from collect import Invalid


ANSWERS = {
    2048: {"local": 57536, "global": 3725018},
    16384: {"local": 463522, "global": 237099390},
    65536: {"local": 1856468, "global": 3794440738},
}
SMALL = ((1, 1, 0), (2, 2, 0), (3, 3, 2**32 - 1), (6, 3, 7), (15, 5, 11), (20, 20, 0), (100, 1, 99))
INVALID = ((0, 1, 0), (65537, 1, 0), (2, 0, 0), (2, 3, 0), (10, 4, 0), (1, 1, -1), (1, 1, 2**32))


def brute(n, width, state):
    """Take the transitive closure and count all mutually reachable ordered pairs."""
    reach = [{u} for u in range(n)]
    for block in range(0, n, width):
        for u in range(block, block + width):
            for _ in range(3):
                state = (0x19660D * state + 0x3C6EF35F) & 0xffffffff
                reach[u].add(block + state * width // 2**32)
    for k in range(n):
        for row in reach:
            if k in row:
                row.update(reach[k])
    return sum(u in reach[v] for u in range(n) for v in reach[u])


class Districts(TestCase):
    def test_components_against_transitive_closure(self):
        for n, width, seed in product(range(1, 21), range(1, 21), (0, 1, 99, 2**32 - 1)):
            if n % width == 0:
                args = (n, width, seed)
                self.assertEqual(districts.mutual_pairs(*args), brute(*args), args)

    def test_invalid_inputs(self):
        for args in (*INVALID, (True, 1, 0), (1, 1.0, 0), (1, 1, False)):
            with self.assertRaises(Invalid):
                districts.mutual_pairs(*args)
        for pair in ((2048.0, "local"), (2049, "local"), (2048, "missing")):
            with self.assertRaises(Invalid):
                districts.generate(*pair)

    def test_fixed_answers_and_schedule(self):
        self.assertEqual(len(districts.SAMPLES), 6)
        for n, order in districts.SAMPLES:
            raw, answer = districts.generate(n, order)
            width = {"local": 32, "global": n}[order]
            self.assertEqual(raw, f"{n} {width} 3670482982\n".encode())
            self.assertEqual(answer, f"{ANSWERS[n][order]}\n".encode())
        labels = set(districts.labels())
        self.assertEqual(len(labels), 24)
        counts = {(key, arm): runs for key in labels for arm, runs in (("native", 8), ("base", 2), ("plus", 2))}
        for cpu in districts.trial.CPUS:
            self.assertEqual(Counter(districts.schedule(cpu)), counts)

    @skipUnless(which("g++") and which("rustc"), "GCC and Rust required")
    def test_both_methods_in_both_languages(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            plan, cases = districts.prepare(root)
            self.assertEqual(plan["samples"], districts.STUDY.plan()["samples"])
            self.assertEqual(set(cases), set(districts.labels()))
            self.assertEqual(len(plan["samples"]), 6)
            samples = []
            for n, order in districts.SAMPLES:
                raw, answer = districts.generate(n, order)
                sample = plan["samples"][f"{n}/{order}"]
                self.assertEqual(sample["stdin"], districts.trial.benchmark.sha(raw))
                self.assertEqual(sample["stdout"], districts.trial.benchmark.sha(answer))
                samples.append((raw, answer))
            samples.extend((("%d %d %d\n" % args).encode(), f"{brute(*args)}\n".encode()) for args in SMALL)
            bad = [("%d %d %d" % args).encode() for args in INVALID]
            bad.extend((b"", b"1 2", b"-1 1 0", b"1 +1 0", b"1 1 0 0", b"1 1 0x"))
            for build in districts.BUILDS:
                for raw, output in samples:
                    p = subprocess.run([root / build], input=raw, capture_output=True, timeout=10, check=True)
                    self.assertEqual((p.stdout, p.stderr), (output, b""), (build, raw))
                for raw in bad:
                    p = subprocess.run([root / build], input=raw, capture_output=True, timeout=10)
                    self.assertGreater(p.returncode, 0, (build, raw))
                    self.assertEqual(p.stdout, b"")
