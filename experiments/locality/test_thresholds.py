"""Check inclusive rank queries, exact prefixes and every method pairing."""
from collections import Counter
from itertools import pairwise, product
from pathlib import Path
from shutil import which
import subprocess
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless
from unittest.mock import patch

from . import thresholds as study
from collect import Invalid


INVALID = ((0, 1, 0), (524289, 1, 0), (1, 0, 0), (1, 513, 0), (1, 1, -1), (1, 1, 2**32))


def brute(n, q, seed):
    """Reconstruct both streams and explicitly count all successful comparisons."""
    def stream(state, count):
        result = []
        for _ in range(count):
            state = (state * 1664525 + 1013904223) & 0xFFFFFFFF
            result.append(state // 65536)
        return result

    values = stream(seed, n)
    return [sum(x <= t for x in values) for t in stream(seed ^ 0xFFFFFFFF, q)]


class Thresholds(TestCase):
    def test_bounds_and_equal_values(self):
        # First thresholds are 0, 65535, and the same value as the first array element.
        self.assertEqual(study.counts(3, 4, 8349), [0, 3, 2, 3])
        self.assertEqual(study.counts(3, 4, 34152), [3, 1, 2, 0])
        self.assertEqual(study.counts(1, 1, 126434), [1])
        for args in product((1, 7, 513), (1, 15, 512), (0, 2**32 - 1, study.SEED)):
            self.assertEqual(study.counts(*args), brute(*args), args)
        for args in INVALID:
            with self.assertRaises(Invalid):
                study.counts(*args)

    def test_fixed_array_and_query_prefixes(self):
        self.assertEqual(study.SAMPLES, tuple(product((131072, 524288), (2, 16, 64, 192, 512))))
        plan = study.STUDY.plan()
        for n in study.SIZES:
            earlier = b""
            for q in study.QUERIES:
                text, answer = study.generate(n, q)
                self.assertEqual(text, f"{n} {q} 1590766135\n".encode())
                self.assertTrue(answer.startswith(earlier))
                self.assertEqual(len(answer.splitlines()), q)
                self.assertLessEqual(len(answer), 4096)
                self.assertEqual(plan["samples"][f"{n}/{q}"],
                                 dict(stdin=study.trial.benchmark.sha(text), size=len(text),
                                      stdout=study.trial.benchmark.sha(answer)))
                earlier = answer
        with self.assertRaises(Invalid):
            study.generate(131072, 17)

    def test_schedule_and_pairings(self):
        labels = set(study.labels())
        self.assertEqual(len(labels), 40)
        expected = {(label, arm): n for label in labels
                    for arm, n in (("native", 8), ("base", 2), ("plus", 2))}
        a, b = map(study.schedule, study.trial.CPUS)
        self.assertEqual(Counter(a), expected)
        self.assertEqual(b, a[:320][::-1] + a[320:400][::-1] + a[400:][::-1])

        def collect(_, pairs, *, choices=False):
            rows = list(pairs)
            self.assertEqual(len(rows), len(set(rows)))
            for left, right in rows:
                self.assertIn(left, labels)
                self.assertIn(right, labels)
                self.assertEqual(choices, left.split("/")[0] != right.split("/")[0])
            return set(rows)

        with patch.object(study.trial, "contrasts", collect):
            groups = study.comparisons(None)
        for c in ("gcc", "rust"):
            self.assertEqual(groups["by_compiler"][c],
                             {(f"{c}-scan/{n}/{q}", f"{c}-sorted/{n}/{q}") for n, q in study.SAMPLES})
        self.assertEqual(groups["methods"], set.union(*groups["by_compiler"].values()))
        self.assertEqual(groups["queries"], {(f"{b}/{n}/{q}", f"{b}/{n}/{r}") for b, n, (q, r) in
                                             product(study.BUILDS, study.SIZES, pairwise(study.QUERIES))})
        self.assertEqual(groups["sizes"], {(f"{b}/131072/{q}", f"{b}/524288/{q}") for b, q in
                                           product(study.BUILDS, study.QUERIES)})

    @skipUnless(which("g++") and which("rustc"), "requires the GCC and Rust toolchains")
    def test_all_compiled_builds(self):
        inputs = [(1, 1, 126434), (3, 4, 8349), (3, 4, 34152), (13, 512, 0), (4096, 31, 2**32 - 1)]
        cases = [(f"{n} {q} {seed}\n".encode(), "".join(f"{r}\n" for r in brute(n, q, seed)).encode())
                 for n, q, seed in inputs]
        bad = [f"{n} {q} {seed}\n".encode() for n, q, seed in INVALID]
        bad.extend((b"", b"1 1", b"1 1 0x1", b"1 1 0 extra", b"+1 1 0"))
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            study.trial.prepare(root, ("thresholds.cpp", "thresholds.rs"), study.COMMANDS, ())
            for build in study.BUILDS:
                for data, output in cases:
                    result = subprocess.run([root / build], input=data, capture_output=True, timeout=10)
                    self.assertEqual((result.returncode, result.stdout, result.stderr), (0, output, b""), (build, data))
                for data in bad:
                    result = subprocess.run([root / build], input=data, capture_output=True, timeout=10)
                    self.assertNotEqual(result.returncode, 0, (build, data))
                    self.assertEqual(result.stdout, b"")
