"""Independent timetable checks and the complete vector vs tree comparison grid."""
from collections import Counter
from itertools import pairwise, product
from pathlib import Path
from shutil import which
import subprocess
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless
from unittest.mock import patch

from . import neighbors as study
from collect import Invalid


ANSWERS = {
    (4096, "ordered"): b"32768 24 127801591788\n",
    (4096, "shuffled"): b"32768 24 127826275142\n",
    (65536, "ordered"): b"32766 2 128340705501\n",
    (65536, "shuffled"): b"32766 2 127830158965\n",
    (524288, "ordered"): b"32764 1 136773507910\n",
    (524288, "shuffled"): b"32764 1 127832486305\n",
}
INVALID = ((0, 2, 0, 0), (524289, 2, 0, 1), (8, 0, 0, 0), (8, 1, 0, 0), (8, 12, 0, 0),
           (8, 524288, 0, 1), (1, 4, -1, 0), (1, 4, 2**32, 1), (1, 4, 0, 2))


def brute(n, q, seed, shuffled):
    """Build the query order forwards and linearly scan the entire small timetable."""
    state = seed
    timetable = []
    for i in range(n):
        timetable.append(8 * i + 2 + (state >> 30))
        state = (state + 2654435761) & 0xffffffff
    order = [((i ^ (i >> 9)) * 2246822519 + seed) & (q - 1) if shuffled else i for i in range(q)]
    assert sorted(order) == list(range(q))
    exact = missed = wait = 0
    for weight, rank in enumerate(order, 1):
        arrival = 8 * n * rank // (q - 1)
        for d in timetable:
            if d >= arrival:
                exact += d == arrival
                wait += weight * (d - arrival)
                break
        else:
            missed += 1
    return exact, missed, wait


class Neighbors(TestCase):
    def test_inverse_permutation_and_boundary_departures(self):
        self.assertEqual(study.departures(1, 2, 0, 0), (0, 1, 2))
        # Departures 2 and 12. Arrival 2 is exact and arrivals 13 and 16 miss.
        self.assertEqual(study.departures(2, 8, 0, 0), (1, 2, 71))
        self.assertEqual(study.departures(2, 8, 0, 1), (1, 2, 113))
        for args in product((1, 2, 7, 32), (2, 16, 1024), (0, study.SEED, 2**32 - 1), (0, 1)):
            self.assertEqual(study.departures(*args), brute(*args), args)
        for args in (*INVALID, (True, 2, 0, 0), (1, 2.0, 0, 0), (1, 2, False, 1), (1, 2, 0, True)):
            with self.assertRaises(Invalid):
                study.departures(*args)

    def test_registered_inputs(self):
        plan = study.STUDY.plan()
        self.assertEqual((plan["queries"], plan["seed"]), (262144, 2806093829))
        self.assertEqual(study.SAMPLES, tuple(ANSWERS))
        self.assertEqual(set(plan["samples"]), {f"{n}/{order}" for n, order in ANSWERS})
        for (n, order), expected in ANSWERS.items():
            text, answer = study.generate(n, order)
            self.assertEqual(text, f"{n} 262144 2806093829 {int(order == 'shuffled')}\n".encode())
            self.assertEqual(answer, expected)
            self.assertEqual(plan["samples"][f"{n}/{order}"],
                             dict(stdin=study.trial.benchmark.sha(text), size=len(text),
                                  stdout=study.trial.benchmark.sha(answer)))
        for n in study.SIZES:
            a, b = (ANSWERS[n, order].split() for order in study.ORDERS)
            self.assertEqual(a[:2], b[:2])
            self.assertNotEqual(a[2], b[2])
        for args in ((2048, "ordered"), (4096, "random")):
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
        for compiler in ("gcc", "rust"):
            self.assertEqual(groups["by_compiler"][compiler],
                             {(f"{compiler}-vector/{n}/{o}", f"{compiler}-tree/{n}/{o}") for n, o in ANSWERS})
        self.assertEqual(groups["methods"], set.union(*groups["by_compiler"].values()))
        self.assertEqual(groups["orders"], {(f"{b}/{n}/ordered", f"{b}/{n}/shuffled") for b, n in
                                            product(study.BUILDS, study.SIZES)})
        self.assertEqual(groups["sizes"], {(f"{b}/{n}/{o}", f"{b}/{m}/{o}") for b, (n, m), o in
                                           product(study.BUILDS, pairwise(study.SIZES), study.ORDERS)})

    @skipUnless(which("g++") and which("rustc"), "requires GCC and Rust")
    def test_compiled_builds(self):
        cases = []
        for args in ((1, 2, 0, 0), (2, 8, 0, 1), (7, 1024, 2**32 - 1, 1), (17, 16, 11, 0)):
            answer = " ".join(map(str, brute(*args)))
            cases.append((" ".join(map(str, args)).encode() + b"\n", answer.encode() + b"\n"))
        cases.extend((f"{n} 262144 2806093829 {int(o == 'shuffled')}\n".encode(), answer)
                     for (n, o), answer in ANSWERS.items())
        bad = [" ".join(map(str, args)).encode() + b"\n" for args in INVALID]
        bad.extend((b"", b"1 2 1", b"+1 2 1 0", b"1 2 1 0x1", b"1 2 1 1 extra"))
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            study.trial.prepare(root, ("neighbors.cpp", "neighbors.rs"), study.COMMANDS, ())
            for build in study.BUILDS:
                for data, answer in cases:
                    result = subprocess.run([root / build], input=data, capture_output=True, timeout=10)
                    self.assertEqual((result.returncode, result.stdout, result.stderr), (0, answer, b""), (build, data))
                for data in bad:
                    result = subprocess.run([root / build], input=data, capture_output=True, timeout=10)
                    self.assertNotEqual(result.returncode, 0, (build, data))
                    self.assertEqual(result.stdout, b"")
