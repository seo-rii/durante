"""Verify shared histories, query priorities, solver arithmetic and comparison pairings."""
from collections import Counter
from itertools import pairwise, product
from pathlib import Path
from shutil import which
import subprocess
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless
from unittest.mock import patch

from . import ledger as study
from collect import Invalid


INVALID = ((0, 1, 1, 1, 0), (3, 1, 1, 1, 0), (131072, 1, 1, 1, 0), (1, 0, 1, 1, 0),
           (4, 3, 1, 1, 0), (1, 2, 1, 1, 0), (1, 1, 0, 1, 0), (1, 1, 262145, 1, 0),
           (1, 1, 1, -1, 0), (1, 1, 1, 2**32, 0), (1, 1, 1, 1, 2))
ANSWERS = {
    16: b"135168 903462443163648\n",
    2048: b"130208 1380776741012288\n",
    65536: b"131153 1377694362367679\n",
}


def slot(i, n, seed):
    x = (2246822519 * i + seed) % n
    y = (x ^ (x >> 11)) * 3266489917 % n
    return y ^ (y >> 7)


def brute(families, active, queries, seed, shuffled):
    """Construct each predecessor directly and follow it on every request."""
    n = 64 * families

    def place(i):
        return slot(i, n, seed) if shuffled else i

    state = seed
    ledger = {}
    for i in range(n):
        state = (1664525 * state + 1013904223) & 0xffffffff
        offset = i % 64
        if not offset:
            parent = None
        elif offset in (16, 28, 40, 52):
            parent = place(i - offset + 15)
        else:
            parent = place(i - 1)
        ledger[place(i)] = (parent, (state >> 16) - 32768)
    assert len(ledger) == n

    count = total = 0
    for i in range(queries):
        family, branch = divmod((i * 2654435761 + seed) % (4 * active), 4)
        at = place(64 * family + (27, 39, 51, 63)[branch])
        balance = 0
        for _ in range(28):
            at, change = ledger[at]
            balance += change
        assert at is None
        count += balance < 0
        total += (i + 1) * max(-balance, 0)
    return count, total


class Ledger(TestCase):
    def test_overdrafts(self):
        self.assertEqual(study.overdrafts(1, 1, 7, 42), (4, 762194))
        self.assertEqual(study.overdrafts(1, 1, 4, 20865)[0], 3)  # One balance is exactly zero.
        self.assertEqual(study.overdrafts(2, 1, 1024, 42), (512, 14900794624))
        for n, seed in product((1, 2, 16, 128), (0, 20865, study.SEED, 2**32 - 1)):
            for a in {1, n // 2 or 1, n}:
                for q in (1, 4 * a - 1, 4 * a, 4 * a + 1, 11 * a):
                    for order in (0, 1):
                        args = n, a, q, seed, order
                        self.assertEqual(study.overdrafts(*args[:4]), brute(*args), args)
        for args in (*(q[:4] for q in INVALID[:-1]), (True, 1, 1, 1), (1, True, 1, 1),
                     (1, 1, 1.0, 1), (1, 1, 1, False)):
            with self.assertRaises(Invalid):
                study.overdrafts(*args)

    def test_registered_inputs(self):
        plan = study.STUDY.plan()
        self.assertEqual((plan["families"], plan["queries"], plan["seed"]), (65536, 262144, 3051649555))
        self.assertEqual(study.SAMPLES, tuple(product(ANSWERS, ("ordered", "shuffled"))))
        self.assertEqual(set(plan["samples"]), {f"{a}/{o}" for a, o in study.SAMPLES})
        n = study.FAMILIES * 64
        seen = bytearray(n)
        for i in range(n):
            seen[slot(i, n, study.SEED)] = 1
        self.assertEqual(seen.count(1), n)
        for a, order in study.SAMPLES:
            text, answer = study.generate(a, order)
            self.assertEqual(text, f"65536 {a} 262144 3051649555 {int(order == 'shuffled')}\n".encode())
            self.assertEqual(answer, ANSWERS[a])
            self.assertEqual(plan["samples"][f"{a}/{order}"],
                             dict(stdin=study.trial.benchmark.sha(text), size=len(text),
                                  stdout=study.trial.benchmark.sha(answer)))
        for args in ((4, "ordered"), (16, "random"), (16.0, "shuffled")):
            with self.assertRaises(Invalid):
                study.generate(*args)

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
                             {(f"{c}-direct/{n}/{o}", f"{c}-cached/{n}/{o}") for n, o in study.SAMPLES})
        self.assertEqual(groups["methods"], set.union(*groups["by_compiler"].values()))
        self.assertEqual(groups["orders"], {(f"{b}/{n}/ordered", f"{b}/{n}/shuffled") for b, n in
                                            product(study.BUILDS, study.SIZES)})
        self.assertEqual(groups["sizes"], {(f"{b}/{n}/{o}", f"{b}/{m}/{o}") for b, (n, m), o in
                                           product(study.BUILDS, pairwise(study.SIZES), study.ORDERS)})

    @skipUnless(which("g++") and which("rustc"), "requires GCC and Rust")
    def test_compiled_builds(self):
        cases = []
        for args in ((1, 1, 1, 0, 0), (1, 1, 7, 42, 1), (1, 1, 4, 20865, 0),
                     (2, 1, 1024, 42, 1), (128, 128, 513, 2**32 - 1, 1), (32, 16, 23, 15, 0)):
            count, total = brute(*args)
            cases.append((" ".join(map(str, args)).encode() + b"\n", f"{count} {total}\n".encode()))
        cases.extend((f"65536 {a} 262144 3051649555 {int(o == 'shuffled')}\n".encode(), ANSWERS[a])
                     for a, o in study.SAMPLES)
        bad = [" ".join(map(str, args)).encode() + b"\n" for args in INVALID]
        bad.extend((b"", b"1 1 1 0", b"+1 1 1 0 0", b"1 1 1 0 0x1", b"1 1 1 0 1 extra"))
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            study.trial.prepare(root, ("ledger.cpp", "ledger.rs"), study.COMMANDS, ())
            for build in study.BUILDS:
                for data, answer in cases:
                    result = subprocess.run([root / build], input=data, capture_output=True, timeout=10)
                    self.assertEqual((result.returncode, result.stdout, result.stderr), (0, answer, b""), (build, data))
                for data in bad:
                    result = subprocess.run([root / build], input=data, capture_output=True, timeout=10)
                    self.assertNotEqual(result.returncode, 0, (build, data))
                    self.assertEqual(result.stdout, b"")
