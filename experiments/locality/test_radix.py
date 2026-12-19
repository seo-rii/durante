"""Check rank checksums, unsigned byte boundaries and the registered sorting grid."""
from collections import Counter
from itertools import combinations_with_replacement, pairwise, product
from pathlib import Path
from shutil import which
import subprocess
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless
from unittest.mock import patch

from . import radix as study
from collect import Invalid


INVALID = ((0, 0), (1048577, 0), (1, -1), (1, 2**64))
ANSWERS = {
    4096: 24133143322776872,
    16384: 384293669573530851,
    65536: 6142430026598454372,
    262144: 6087784581272878354,
    1048576: 7322314919232413917,
}


def brute(n, state):
    """Every key of rank i is the maximum in i pairs, including its own diagonal."""
    keys = []
    for _ in range(n):
        state = (6364136223846793005 * state + 1442695040888963407) & 0xffffffffffffffff
        keys.append(state >> 32)
    return sum(max(a, b) for a, b in combinations_with_replacement(keys, 2)) % 2**64


def boundaries():
    """Select a seed by inverting one draw to force the first key."""
    inverse = pow(6364136223846793005, -1, 2**64)
    for value in (0, 255, 256, 65535, 65536, 2**24 - 1, 2**24, 2**31 - 1, 2**31, 2**32 - 1):
        yield value, ((value << 32) - 1442695040888963407) * inverse % 2**64


class Radix(TestCase):
    def test_keys_and_rank_sum(self):
        self.assertEqual(list(study.keys(5, 0)), [335903614, 436792849, 2599843874, 1723210473, 1647660250])
        self.assertEqual(study.checksum(5, 0), 26044531324)
        for args in product((1, 2, 17, 257), (0, study.SEED, 2**64 - 1)):
            self.assertEqual(study.checksum(*args), brute(*args), args)
        for key, seed in boundaries():
            self.assertEqual(study.checksum(1, seed), key)
            self.assertEqual(study.checksum(31, seed), brute(31, seed))
        for args in (*INVALID, (True, 0), (1.0, 0), (1, False)):
            with self.assertRaises(Invalid):
                study.checksum(*args)

    def test_duplicates_and_wraparound(self):
        keys = sorted(study.keys(262144, study.SEED))
        self.assertEqual(sum(a == b for a, b in pairwise(keys)), 12)
        total = sum(i * key for i, key in enumerate(keys, 1))
        self.assertEqual(divmod(total, 2**64), (5, ANSWERS[262144]))

    def test_registered_inputs(self):
        plan = study.STUDY.plan()
        self.assertEqual(study.SAMPLES, tuple((n,) for n in ANSWERS))
        self.assertEqual(plan["seed"], 12534521916725227947)
        self.assertEqual(set(plan["samples"]), set(map(str, ANSWERS)))
        for n, checksum in ANSWERS.items():
            text, answer = study.generate(n)
            self.assertEqual(text, f"{n} 12534521916725227947\n".encode())
            self.assertEqual(answer, f"{checksum}\n".encode())
            self.assertEqual(plan["samples"][str(n)],
                             dict(stdin=study.trial.benchmark.sha(text), size=len(text),
                                  stdout=study.trial.benchmark.sha(answer)))
        with self.assertRaises(Invalid):
            study.generate(4097)

    def test_schedule_and_pairings(self):
        labels = set(study.labels())
        self.assertEqual(len(labels), 20)
        expected = {(label, arm): n for label in labels for arm, n in (("native", 8), ("base", 2), ("plus", 2))}
        a, b = map(study.schedule, study.trial.CPUS)
        self.assertEqual(Counter(a), expected)
        self.assertEqual(b, a[:160][::-1] + a[160:200][::-1] + a[200:][::-1])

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
                             {(f"{c}-comparison/{n}", f"{c}-byte/{n}") for n in ANSWERS})
        self.assertEqual(groups["methods"], set.union(*groups["by_compiler"].values()))
        self.assertEqual(groups["sizes"], {(f"{b}/{n}", f"{b}/{m}") for b, (n, m) in
                                           product(study.BUILDS, pairwise(study.SIZES))})

    @skipUnless(which("g++") and which("rustc"), "requires GCC and Rust")
    def test_compiled_builds(self):
        inputs = [(1, 0), (5, 0), (257, 2**64 - 1), *((31, seed) for _, seed in boundaries())]
        cases = [(f"{n} {s}\n".encode(), f"{brute(n, s)}\n".encode()) for n, s in inputs]
        cases.extend((f"{n} 12534521916725227947\n".encode(), f"{total}\n".encode()) for n, total in ANSWERS.items())
        bad = [f"{n} {s}\n".encode() for n, s in INVALID]
        bad.extend((b"", b"1", b"1 0x1", b"1 0 extra", b"+1 0"))
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            study.trial.prepare(root, ("radix.cpp", "radix.rs"), study.COMMANDS, ())
            for build in study.BUILDS:
                for data, answer in cases:
                    result = subprocess.run([root / build], input=data, capture_output=True, timeout=10)
                    self.assertEqual((result.returncode, result.stdout, result.stderr), (0, answer, b""), (build, data))
                for data in bad:
                    result = subprocess.run([root / build], input=data, capture_output=True, timeout=10)
                    self.assertNotEqual(result.returncode, 0, (build, data))
                    self.assertEqual(result.stdout, b"")
