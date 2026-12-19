"""Check the inverse query order, streaks spanning laps and all four record solvers."""
from collections import Counter
from itertools import pairwise, product
from pathlib import Path
from shutil import which
import subprocess
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless
from unittest.mock import patch

from . import records as study
from collect import Invalid


INVALID = ((0, 1, 1, 0), (7, 1, 1, 0), (4194304, 1, 1, 0), (8, 0, 1, 0), (8, 524289, 1, 0),
           (1, 1, -1, 0), (1, 1, 2**32, 0), (2, 3, 1, 2))
ANSWERS = {
    (32768, "ordered"): b"713216 78\n",
    (32768, "shuffled"): b"891137 15\n",
    (262144, "ordered"): b"705520 99\n",
    (262144, "shuffled"): b"1000000 13\n",
    (2097152, "ordered"): b"704834 191\n",
    (2097152, "shuffled"): b"1086577 16\n",
}


def brute(n, laps, seed, shuffled):
    """Expand each round explicitly and count lengths between losses on small inputs."""
    state = seed
    order, scores, mentors = [], [], []
    for i in range(n):
        state = (state * 1664525 + 1013904223) & 0xffffffff
        scores.append((8 * i // n, state >> 16))
        state = (state * 1664525 + 1013904223) & 0xffffffff
        mentors.append(state * n >> 32)
        order.append(((i ^ (i >> 7)) * 2654435761 + seed) & (n - 1) if shuffled else i)
    assert sorted(order) == list(range(n))
    losses = [-1]
    for j, player in enumerate(order * laps):
        if scores[player] <= scores[mentors[player]]:
            losses.append(j)
    losses.append(n * laps)
    lengths = [b - a - 1 for a, b in pairwise(losses) if b - a > 1]
    return len(lengths), max(lengths, default=0)


class Records(TestCase):
    def test_inverse_order_and_lap_boundaries(self):
        self.assertEqual(study.streaks(1, 16, 0, 0), (0, 0))
        # The first lap is WLLW. The last win joins the first win of the next lap.
        self.assertEqual(study.streaks(4, 1, 10, 1), (2, 1))
        self.assertEqual(study.streaks(4, 2, 10, 1), (3, 2))
        for args in product((1, 8, 256, 32768), (1, 3), (0, study.SEED, 2**32 - 1), (0, 1)):
            self.assertEqual(study.streaks(*args), brute(*args), args)
        for args in (*INVALID, (True, 1, 1, 0), (1, 1.0, 1, 0), (1, 1, False, 0), (1, 1, 1, True)):
            with self.assertRaises(Invalid):
                study.streaks(*args)

    def test_registered_inputs(self):
        plan = study.STUDY.plan()
        self.assertEqual((plan["queries"], plan["seed"]), (4194304, 2535908483))
        self.assertEqual(study.SAMPLES, tuple(ANSWERS))
        self.assertEqual(set(plan["samples"]), {f"{n}/{o}" for n, o in ANSWERS})
        for (n, order), expected in ANSWERS.items():
            text, answer = study.generate(n, order)
            shuffled = int(order == "shuffled")
            self.assertEqual(text, f"{n} {4194304 // n} 2535908483 {shuffled}\n".encode())
            self.assertEqual(answer, expected)
            self.assertEqual(plan["samples"][f"{n}/{order}"],
                             dict(stdin=study.trial.benchmark.sha(text), size=len(text),
                                  stdout=study.trial.benchmark.sha(answer)))
        for args in ((8, "ordered"), (32768, "random")):
            with self.assertRaises(Invalid):
                study.generate(*args)

    def test_schedule_and_pairings(self):
        labels = set(study.labels())
        self.assertEqual(len(labels), 24)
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
                             {(f"{c}-direct/{n}/{o}", f"{c}-cached/{n}/{o}") for n, o in ANSWERS})
        self.assertEqual(groups["methods"], set.union(*groups["by_compiler"].values()))
        self.assertEqual(groups["orders"], {(f"{b}/{n}/ordered", f"{b}/{n}/shuffled") for b, n in
                                            product(study.BUILDS, study.SIZES)})
        self.assertEqual(groups["sizes"], {(f"{b}/{n}/{o}", f"{b}/{m}/{o}") for b, (n, m), o in
                                           product(study.BUILDS, pairwise(study.SIZES), study.ORDERS)})

    @skipUnless(which("g++") and which("rustc"), "requires GCC and Rust")
    def test_compiled_builds(self):
        tiny = ((1, 1, 1, 0), (4, 2, 10, 1), (256, 7, 0, 1), (32768, 4, 2**32 - 1, 1), (64, 1, 7, 0))
        cases = []
        for args in tiny:
            runs, longest = brute(*args)
            cases.append((" ".join(map(str, args)).encode() + b"\n", f"{runs} {longest}\n".encode()))
        cases.extend((f"{n} {4194304 // n} 2535908483 {int(o == 'shuffled')}\n".encode(), answer)
                     for (n, o), answer in ANSWERS.items())
        bad = [" ".join(map(str, args)).encode() + b"\n" for args in INVALID]
        bad.extend((b"", b"1 1 1", b"+1 1 1 0", b"1 1 1 0x1", b"1 1 1 1 extra"))
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            study.trial.prepare(root, ("records.cpp", "records.rs"), study.COMMANDS, ())
            for build in study.BUILDS:
                for data, answer in cases:
                    result = subprocess.run([root / build], input=data, capture_output=True, timeout=10)
                    self.assertEqual((result.returncode, result.stdout, result.stderr), (0, answer, b""), (build, data))
                for data in bad:
                    result = subprocess.run([root / build], input=data, capture_output=True, timeout=10)
                    self.assertNotEqual(result.returncode, 0, (build, data))
                    self.assertEqual(result.stdout, b"")
