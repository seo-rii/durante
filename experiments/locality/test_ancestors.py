"""Check the online dependency, logical oracle, layouts and comparison schedule."""
from collections import Counter
from itertools import pairwise, product
from pathlib import Path
from shutil import which
import subprocess
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless
from unittest.mock import patch

from . import ancestors as study
from collect import Invalid


ANSWERS = {
    1: b"108 281358658190124\n",
    32: b"2173 271494369910532\n",
    256: b"16411 209593649093285\n",
}
INVALID = ((0, 1, 1, 0, 0), (3, 1, 1, 0, 0), (524288, 1, 1, 0, 0),
           (4, 0, 1, 0, 0), (4, 65537, 1, 0, 0), (4, 1, 0, 0, 0),
           (4, 1, 3, 0, 0), (4, 1, 512, 0, 0), (4, 1, 1, -1, 0),
           (4, 1, 1, 2**32, 0), (4, 1, 1, 0, 2))


def slot(i, n, seed):
    x = (2654435761 * i + seed) % n
    return ((x ^ (x >> 9)) * 2246822507) % n


def brute(nodes, queries, distance, seed):
    """Construct logical parents one chain at a time and visit every requested edge."""
    parent = []
    for start in range(0, nodes, 512):
        parent.extend([0, *range(start, min(start + 512, nodes) - 1)])
    state, answer, roots, total = seed, 0, 0, 0
    for i in range(queries):
        state = (1103515245 * state + 12345) & 0xffffffff
        answer = ((state >> 14) ^ answer) & (nodes - 1)
        code = (40503 * i + seed) & 65535
        for _ in range(1 + ((code ^ (code >> 7)) & (distance - 1))):
            answer = parent[answer]
        roots += answer == 0
        total += (i + 1) * answer
    return roots, total


class Ancestors(TestCase):
    def test_ancestor_oracle(self):
        self.assertEqual(study.ancestors(1024, 7, 8, 42), (1, 20140))
        for n, q, d, seed in product((1, 16, 512, 1024, 4096), (1, 7, 257), (1, 8, 256),
                                      (0, 42, study.SEED, 2**32 - 1)):
            args = n, q, d, seed
            self.assertEqual(study.ancestors(*args), brute(*args), args)
        for args in (*(p[:4] for p in INVALID[:-1]), (True, 1, 1, 0), (1, 1.0, 1, 0),
                     (1, 1, True, 0), (1, 1, 1, False)):
            with self.assertRaises(Invalid):
                study.ancestors(*args)

    def test_registered_inputs(self):
        plan = study.STUDY.plan()
        self.assertEqual((plan["nodes"], plan["queries"], plan["seed"]), (262144, 65536, 3141592653))
        self.assertEqual(study.SAMPLES, tuple(product(ANSWERS, ("ordered", "shuffled"))))
        self.assertEqual(set(plan["samples"]), {f"{d}/{o}" for d, o in study.SAMPLES})
        seen = bytearray(study.NODES)
        for i in range(study.NODES):
            seen[slot(i, study.NODES, study.SEED)] = 1
        self.assertEqual(seen.count(1), study.NODES)
        for d, order in study.SAMPLES:
            text, answer = study.generate(d, order)
            self.assertEqual(text, f"262144 65536 {d} 3141592653 {int(order == 'shuffled')}\n".encode())
            self.assertEqual(answer, ANSWERS[d])
            self.assertEqual(plan["samples"][f"{d}/{order}"],
                             dict(stdin=study.trial.benchmark.sha(text), size=len(text),
                                  stdout=study.trial.benchmark.sha(answer)))
        for args in ((8, "ordered"), (1, "random"), (32.0, "shuffled")):
            with self.assertRaises(Invalid):
                study.generate(*args)

    def test_query_distances(self):
        codes = [(40503 * i + study.SEED) % 65536 for i in range(study.QUERIES)]
        for d in study.SIZES:
            steps = Counter(1 + (x ^ (x >> 7)) % d for x in codes)
            self.assertEqual(steps, {k: study.QUERIES // d for k in range(1, d + 1)})

    def test_schedule_and_pairings(self):
        labels = set(study.labels())
        self.assertEqual(len(labels), 24)
        self.assertTrue(study.STUDY.isolated_timer)
        expected = {(label, arm): n for label in labels for arm, n in (("native", 8), ("base", 2), ("plus", 2))}
        a, b = map(study.schedule, study.trial.CPUS)
        self.assertEqual(Counter(a), expected)
        self.assertEqual(b, a[:192][::-1] + a[192:240][::-1] + a[240:][::-1])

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
                             {(f"{c}-walk/{d}/{o}", f"{c}-lift/{d}/{o}") for d, o in study.SAMPLES})
        self.assertEqual(groups["methods"], set.union(*groups["by_compiler"].values()))
        self.assertEqual(groups["orders"], {(f"{b}/{d}/ordered", f"{b}/{d}/shuffled") for b, d in
                                            product(study.BUILDS, study.SIZES)})
        self.assertEqual(groups["sizes"], {(f"{b}/{d}/{o}", f"{b}/{e}/{o}") for b, (d, e), o in
                                           product(study.BUILDS, pairwise(study.SIZES), study.ORDERS)})

    @skipUnless(which("g++") and which("rustc"), "requires GCC and Rust")
    def test_tiny_builds(self):
        cases = []
        for args in ((1, 1, 1, 0), (16, 7, 32, 42), (1024, 7, 8, 42),
                     (512, 128, 2, 0), (2048, 513, 256, 2**32 - 1), (4096, 123, 1, study.SEED)):
            roots, total = brute(*args)
            for p in range(2):
                cases.append((" ".join(map(str, (*args, p))).encode() + b"\n", f"{roots} {total}\n".encode()))
        bad = [" ".join(map(str, args)).encode() + b"\n" for args in INVALID]
        bad.extend((b"", b"1 1 1 0", b"+1 1 1 0 0", b"1 1 1 0 0x1", b"1 1 1 0 1 extra"))
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            study.trial.prepare(root, ("ancestors.cpp", "ancestors.rs"), study.COMMANDS, ())
            for build in study.BUILDS:
                for data, answer in cases:
                    result = subprocess.run([root / build], input=data, capture_output=True, timeout=10)
                    self.assertEqual((result.returncode, result.stdout, result.stderr), (0, answer, b""), (build, data))
                for data in bad:
                    result = subprocess.run([root / build], input=data, capture_output=True, timeout=10)
                    self.assertNotEqual(result.returncode, 0, (build, data))
                    self.assertEqual(result.stdout, b"")
