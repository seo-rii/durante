"""Check strict endpoint lengths, multiplicities, compiler parity and schedules."""
from collections import Counter
from itertools import pairwise, product
from pathlib import Path
from shutil import which
import subprocess
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless
from unittest.mock import patch

from . import tails as study
from collect import Invalid


ANSWERS = {
    (65536, "ordered"): b"32768 2 46914106736640\n",
    (65536, "shuffled"): b"467 2 552475524636\n",
    (262144, "ordered"): b"32768 8 750619265138688\n",
    (262144, "shuffled"): b"976 1 18129941014260\n",
    (1048576, "ordered"): b"32768 32 12009882471628800\n",
    (1048576, "shuffled"): b"1961 3 577801525059785\n",
}
INVALID = ((0, 1, 0, 0), (9, 1, 0, 1), (2097152, 2, 0, 1),
           (8, 0, 0, 1), (8, 3, 0, 0), (8, 16, 0, 1), (131072, 131072, 0, 1),
           (2, 1, -1, 0), (2, 1, 2**32, 1), (2, 1, 0, 2))


def ranks(n, k, seed, shuffled):
    for i in range(n):
        if shuffled:
            x = (i * 0x7feb352d + seed) % n
            i = ((x ^ (x >> 10)) * 0x846ca68b) % n
        yield i * k // n


def brute(*args):
    """Visit every nonempty subset of positions and keep the longest at each endpoint."""
    data = list(ranks(*args))
    lengths = [0] * len(data)
    for mask in range(1, 1 << len(data)):
        chain = [v for i, v in enumerate(data) if mask & (1 << i)]
        if all(a < b for a, b in pairwise(chain)):
            last = mask.bit_length() - 1
            lengths[last] = max(lengths[last], len(chain))
    best = max(lengths)
    return best, lengths.count(best), sum(i * length for i, length in enumerate(lengths, 1))


class Tails(TestCase):
    def test_every_small_seed_and_rank_count(self):
        for logn in range(4):
            n = 1 << logn
            for logk, seed, mode in product(range(logn + 1), range(n), (0, 1)):
                args = n, 1 << logk, seed, mode
                self.assertEqual(study.endpoints(*args), brute(*args), args)
        self.assertEqual(list(ranks(8, 4, 3, 1)), [0, 0, 3, 3, 2, 2, 1, 1])
        self.assertEqual(study.endpoints(8, 4, 3, 1), (2, 6, 69))

    def test_invalid_inputs(self):
        for args in (*INVALID, (True, 1, 0, 0), (4, 2.0, 0, 0), (4, 1, True, 1), (4, 2, 0, False)):
            with self.assertRaises(Invalid):
                study.endpoints(*args)
        for args in ((8, "ordered"), (65536, "random"), (65536.0, "shuffled")):
            with self.assertRaises(Invalid):
                study.generate(*args)

    def test_frozen_pairs(self):
        self.assertEqual(study.SAMPLES, tuple(ANSWERS))
        for n, order in study.SAMPLES:
            mode = int(order == "shuffled")
            text, answer = study.generate(n, order)
            self.assertEqual(text, f"{n} 32768 1657262675 {mode}\n".encode())
            self.assertEqual(answer, ANSWERS[n, order])
            if mode:
                counts = Counter(ranks(n, study.RANKS, study.SEED, mode))
                self.assertEqual(len(counts), study.RANKS)
                self.assertEqual(set(counts.values()), {n // study.RANKS})

    def test_registered_inputs(self):
        plan = study.STUDY.plan()
        self.assertEqual((plan["ranks"], plan["seed"]), (32768, 1657262675))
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
                             {(f"{c}-search/{n}/{o}", f"{c}-fenwick/{n}/{o}") for n, o in study.SAMPLES})
        self.assertEqual(groups["methods"], set.union(*groups["by_compiler"].values()))
        self.assertEqual(groups["orders"], {(f"{b}/{n}/ordered", f"{b}/{n}/shuffled") for b, n in
                                            product(study.BUILDS, study.SIZES)})
        self.assertEqual(groups["sizes"], {(f"{b}/{n}/{o}", f"{b}/{m}/{o}") for b, (n, m), o in
                                           product(study.BUILDS, pairwise(study.SIZES), study.ORDERS)})

    @skipUnless(which("g++") and which("rustc"), "requires GCC and Rust")
    def test_compiled_builds(self):
        cases = []
        for args in ((1, 1, 0, 0), (8, 1, 0, 1), (8, 4, 3, 1), (8, 8, 31, 0), (8, 8, 2**32 - 1, 1),
                     (4096, 64, 2**32 - 1, 1), (65536, 65536, 0, 0)):
            answer = brute(*args) if args[0] <= 8 else study.endpoints(*args)
            cases.append((" ".join(map(str, args)).encode() + b"\n", " ".join(map(str, answer)).encode() + b"\n"))
        bad = [" ".join(map(str, args)).encode() + b"\n" for args in INVALID]
        bad.extend((b"", b"1 1 0", b"+1 1 0 0", b"1 1 0x10 1", b"1 1 0 0 extra"))
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            study.trial.prepare(root, ("tails.cpp", "tails.rs"), study.COMMANDS, ())
            for build in study.BUILDS:
                for data, answer in cases:
                    result = subprocess.run([root / build], input=data, capture_output=True, timeout=10)
                    self.assertEqual((result.returncode, result.stdout, result.stderr), (0, answer, b""), (build, data))
                for data in bad:
                    result = subprocess.run([root / build], input=data, capture_output=True, timeout=10)
                    self.assertNotEqual(result.returncode, 0, (build, data))
                    self.assertEqual(result.stdout, b"")
