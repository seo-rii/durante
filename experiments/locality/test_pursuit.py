"""Verify the four fuel circuits, storage permutation and serial and interleaved solvers."""
from collections import Counter
from itertools import pairwise, product
from pathlib import Path
from shutil import which
import subprocess
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless
from unittest.mock import patch

from . import pursuit as study
from collect import Invalid


INVALID = ((0, 1, 1, 0), (2, 1, 1, 0), (12, 1, 1, 0), (4194304, 1, 1, 0), (4, 0, 1, 0),
           (4, 2097153, 1, 0), (4, 1, -1, 0), (4, 1, 2**32, 0), (4, 1, 1, 2))
ANSWERS = {
    32768: b"4956 1665145 999 5618\n",
    262144: b"6694 1890378 1327037 207613\n",
    2097152: b"215281 152554 41964 8129\n",
}


def slot(i, n, seed):
    x = (i * 2654435761 + seed) % n
    y = (x ^ (x >> 7)) * 2246822507 % n
    return y ^ (y >> 12)


def brute(n, steps, seed, shuffled):
    """Walk explicit links, buying fuel only when the next bill would empty the tank."""
    state = seed
    length = n // 4
    gates = {}
    result = []
    for rider in range(4):
        route = list(range(rider * length, (rider + 1) * length))
        if shuffled:
            route = [slot(i, n, seed) for i in route]
        for gate, successor in pairwise(route + route[:1]):
            state = (1103515245 * state + 12345) & 0xffffffff
            gates[gate] = (successor, 2 * (state >> 24) - 255)
        gate = route[0]
        bought = tank = 0
        for _ in range(steps):
            gate, cost = gates[gate]
            if tank < cost:
                bought += cost - tank
                tank = cost
            tank -= cost
        result.append(bought)
    assert len(gates) == n
    return tuple(result)


class Pursuit(TestCase):
    def test_reserves(self):
        self.assertEqual(study.reserves(8, 3, 0), (0, 331, 0, 24))
        self.assertEqual(study.reserves(16, 8, 0), (328, 0, 95, 45))
        for n, seed in product((4, 8, 32, 256, 32768), (0, study.SEED, 2**32 - 1)):
            for steps in (1, n // 4, n // 4 + 1, n - 1):
                for order in (0, 1):
                    args = n, steps, seed, order
                    self.assertEqual(study.reserves(n, steps, seed), brute(*args), args)
        for args in (*(q[:3] for q in INVALID[:-1]), (True, 1, 1), (4, 1.0, 1), (4, 1, False)):
            with self.assertRaises(Invalid):
                study.reserves(*args)

    def test_registered_inputs(self):
        plan = study.STUDY.plan()
        self.assertEqual((plan["steps"], plan["seed"]), (1234567, 3509347769))
        self.assertEqual(study.SAMPLES, tuple(product(ANSWERS, ("ordered", "shuffled"))))
        self.assertEqual(set(plan["samples"]), {f"{n}/{o}" for n, o in study.SAMPLES})
        for n in ANSWERS:
            seen = bytearray(n)
            for i in range(n):
                seen[slot(i, n, study.SEED)] = 1
            self.assertEqual(seen.count(1), n)
        for n, order in study.SAMPLES:
            text, answer = study.generate(n, order)
            shuffled = int(order == "shuffled")
            self.assertEqual(text, f"{n} 1234567 3509347769 {shuffled}\n".encode())
            self.assertEqual(answer, ANSWERS[n])
            self.assertEqual(plan["samples"][f"{n}/{order}"],
                             dict(stdin=study.trial.benchmark.sha(text), size=len(text),
                                  stdout=study.trial.benchmark.sha(answer)))
        for args in ((4, "ordered"), (32768, "random")):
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
                             {(f"{c}-serial/{n}/{o}", f"{c}-interleaved/{n}/{o}") for n, o in study.SAMPLES})
        self.assertEqual(groups["methods"], set.union(*groups["by_compiler"].values()))
        self.assertEqual(groups["orders"], {(f"{b}/{n}/ordered", f"{b}/{n}/shuffled") for b, n in
                                            product(study.BUILDS, study.SIZES)})
        self.assertEqual(groups["sizes"], {(f"{b}/{n}/{o}", f"{b}/{m}/{o}") for b, (n, m), o in
                                           product(study.BUILDS, pairwise(study.SIZES), study.ORDERS)})

    @skipUnless(which("g++") and which("rustc"), "requires GCC and Rust")
    def test_compiled_builds(self):
        cases = []
        for args in ((4, 1, 1, 0), (8, 3, 0, 1), (16, 8, 0, 0), (256, 63, 24, 1), (32768, 17000, 2**32 - 1, 1)):
            fuel = brute(*args)
            cases.append((" ".join(map(str, args)).encode() + b"\n", " ".join(map(str, fuel)).encode() + b"\n"))
        cases.extend((f"{n} 1234567 3509347769 {int(o == 'shuffled')}\n".encode(), ANSWERS[n])
                     for n, o in study.SAMPLES)
        bad = [" ".join(map(str, args)).encode() + b"\n" for args in INVALID]
        bad.extend((b"", b"4 1 1", b"+4 1 1 0", b"4 1 1 0x1", b"4 1 1 1 extra"))
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            study.trial.prepare(root, ("pursuit.cpp", "pursuit.rs"), study.COMMANDS, ())
            for build in study.BUILDS:
                for data, answer in cases:
                    result = subprocess.run([root / build], input=data, capture_output=True, timeout=10)
                    self.assertEqual((result.returncode, result.stdout, result.stderr), (0, answer, b""), (build, data))
                for data in bad:
                    result = subprocess.run([root / build], input=data, capture_output=True, timeout=10)
                    self.assertNotEqual(result.returncode, 0, (build, data))
                    self.assertEqual(result.stdout, b"")
