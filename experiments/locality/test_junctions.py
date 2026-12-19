"""Check the graph generator, spanning tree answers, builds and replay schedule."""
from collections import Counter
from itertools import combinations, pairwise, product
from pathlib import Path
from shutil import which
import subprocess
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless
from unittest.mock import patch

from . import junctions as study
from collect import Invalid


ANSWERS = {
    (2048, "sparse"): b"2340479484658 3901616956\n",
    (2048, "dense"): b"216771678048 636543372\n",
    (8192, "sparse"): b"9355290690899 3915918384\n",
    (8192, "dense"): b"860651562081 838638682\n",
    (32768, "sparse"): b"37584045539421 4009184431\n",
    (32768, "dense"): b"3477205591791 892990163\n",
}
INVALID = ((0, 1, 0), (2, 1, 0), (7, 1, 0), (65536, 1, 0), (8, 0, 0),
           (8, 3, 0), (128, 25, 0), (8, 1, -1), (8, 1, 2**32))


def brute(n, k, seed):
    """Check connectivity for every subset of n - 1 edges."""
    best = None
    for links in combinations(study.edges(n, k, seed), n - 1):
        reached = {0}
        while True:
            more = {v for _, a, b in links if a in reached or b in reached for v in (a, b)}
            if not more - reached:
                break
            reached.update(more)
        if len(reached) == n:
            costs = [w for w, _, _ in links]
            score = sum(costs), max(costs)
            if best is None or score < best:
                best = score
    return best


class Junctions(TestCase):
    def test_all_small_trees(self):
        for n, k in ((4, 1), (8, 1), (8, 2)):
            for seed in (0, 3, 2**32 - 1):
                self.assertEqual(study.tree(n, k, seed), brute(n, k, seed), (n, k, seed))
        self.assertEqual(study.tree(8, 2, 3), (8070752191, 2420394188))

    def test_sparse_subgraph_has_unchanged_weights(self):
        for n in (128, 1024):
            sparse, dense = [set(study.edges(n, k, study.SEED)) for k in (2, 24)]
            self.assertLess(sparse, dense)
            self.assertEqual(len({w for w, _, _ in dense}), n * 24)
            self.assertEqual(len({frozenset((a, b)) for _, a, b in dense}), n * 24)
            self.assertEqual(Counter(v for _, a, b in dense for v in (a, b)), dict.fromkeys(range(n), 48))
            self.assertTrue(all(1 <= (v - u) % n <= n // 4 for _, u, v in dense))
            self.assertEqual({u for _, u, v in sparse if v == (u + 1) % n}, set(range(n)))

    def test_invalid_inputs(self):
        for args in (*INVALID, (4.0, 1, 0), (4, True, 0), (4, 1, False)):
            with self.assertRaises(Invalid):
                study.tree(*args)
        study.generate(2048, "sparse")
        for args in ((8, "sparse"), (2048.0, "sparse"), (2048, "random")):
            with self.assertRaises(Invalid):
                study.generate(*args)

    def test_frozen_pairs(self):
        self.assertEqual(study.SAMPLES, tuple(ANSWERS))
        for n, order in study.SAMPLES:
            text, answer = study.generate(n, order)
            width = 2 if order == "sparse" else 24
            self.assertEqual(text, f"{n} {width} 1420246045\n".encode())
            self.assertEqual(answer, ANSWERS[n, order])

    def test_registered_inputs(self):
        plan = study.STUDY.plan()
        self.assertEqual((plan["widths"], plan["seed"]), ([2, 24], 1420246045))
        self.assertEqual(set(plan["samples"]), {f"{n}/{o}" for n, o in ANSWERS})
        for n, order in study.SAMPLES:
            text, answer = study.generate(n, order)
            self.assertEqual(plan["samples"][f"{n}/{order}"],
                             dict(stdin=study.trial.benchmark.sha(text), size=len(text),
                                  stdout=study.trial.benchmark.sha(answer)))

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
                             {(f"{c}-kruskal/{n}/{o}", f"{c}-prim/{n}/{o}") for n, o in study.SAMPLES})
        self.assertEqual(groups["methods"], set.union(*groups["by_compiler"].values()))
        self.assertEqual(groups["orders"], {(f"{b}/{n}/sparse", f"{b}/{n}/dense") for b, n in
                                            product(study.BUILDS, study.SIZES)})
        self.assertEqual(groups["sizes"], {(f"{b}/{n}/{o}", f"{b}/{m}/{o}") for b, (n, m), o in
                                           product(study.BUILDS, pairwise(study.SIZES), study.ORDERS)})

    @skipUnless(which("g++") and which("rustc"), "requires GCC and Rust")
    def test_compiled_builds(self):
        cases = []
        for args in ((4, 1, 0), (8, 1, 3), (8, 2, 2**32 - 1), (128, 24, 1), (512, 7, 91)):
            answer = brute(*args) if args[0] <= 8 else study.tree(*args)
            cases.append((" ".join(map(str, args)).encode() + b"\n", " ".join(map(str, answer)).encode() + b"\n"))
        bad = [" ".join(map(str, args)).encode() + b"\n" for args in INVALID]
        bad.extend((b"", b"4 1", b"+4 1 0", b"4 1 0x10", b"4 1 0 extra"))
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            study.trial.prepare(root, ("junctions.cpp", "junctions.rs"), study.COMMANDS, ())
            for build in study.BUILDS:
                for data, answer in cases:
                    result = subprocess.run([root / build], input=data, capture_output=True, timeout=10)
                    self.assertEqual((result.returncode, result.stdout, result.stderr), (0, answer, b""), (build, data))
                for data in bad:
                    result = subprocess.run([root / build], input=data, capture_output=True, timeout=10)
                    self.assertNotEqual(result.returncode, 0, (build, data))
                    self.assertEqual(result.stdout, b"")
