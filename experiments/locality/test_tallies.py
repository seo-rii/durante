"""Check daily event replay, the rank oracle, prefix sums and trial balance."""
from collections import Counter
from itertools import pairwise, product
from pathlib import Path
from shutil import which
import subprocess
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless
from unittest.mock import patch

from . import tallies as study
from collect import Invalid


INVALID = (
    (0, 1, 1, 1, 0), (3, 1, 1, 1, 1), (524288, 1, 1, 1, 0),
    (8, 0, 1, 1, 1), (8, 65537, 1, 1, 1), (8, 1, 0, 1, 1),
    (8, 1, 65537, 1, 1), (8, 65536, 65536, 1, 1), (8, 65536, 17, 1, 1),
    (8, 1, 1, -1, 0), (8, 1, 1, 2**32, 0), (8, 1, 1, 1, 2),
)
ANSWERS = {
    (256, "updates"): b"1049033048 366535160710656\n",
    (256, "queries"): b"12761402792 4460290146908024\n",
    (8192, "updates"): b"1029362128 360003315919872\n",
    (8192, "queries"): b"12846051584 4490669594659648\n",
    (262144, "updates"): b"1057455936 369741311967232\n",
    (262144, "queries"): b"13066392800 4567469689701432\n",
}


def brute(n, period, days, seed, mix):
    """Replay every day and scan all previous events when answering a report."""
    events = []
    total = weighted = 0
    for step in range(period * days):
        i = step % period
        if i == 0:
            state = seed
        state = (1664525 * state + 1013904223) & 0xffffffff
        cell = (state >> 14) & (n - 1)
        if (i % 64 < 63 if not mix else i % 4 == 0):
            events.append(cell)
        else:
            count = sum(previous <= cell for previous in events)
            total += count
            weighted += (step + 1) * count
    return total, weighted


class Tallies(TestCase):
    def test_counts(self):
        self.assertEqual(study.totals(1, 4, 3, 0, 1), (18, 150))
        self.assertEqual(study.totals(1, 64, 2, 0, 0), (189, 20160))
        self.assertEqual(study.totals(4, 6, 2, 0, 1), (10, 90))
        for args in product((1, 4, 256, 512, 262144), (1, 4, 63, 64, 65, 129), (1, 3), (0, 2**32 - 1), (0, 1)):
            self.assertEqual(study.totals(*args), brute(*args), args)
        valid = (1, 1, 1, 0, 1)
        for i in range(5):
            with self.assertRaises(Invalid):
                study.totals(*valid[:i], True, *valid[i + 1:])
        for args in INVALID:
            with self.assertRaises(Invalid):
                study.totals(*args)

    def test_frozen_answers(self):
        self.assertEqual(study.SAMPLES, tuple(ANSWERS))
        for n, mix in ANSWERS:
            text, answer = study.generate(n, mix)
            self.assertEqual(text, f"{n} 32768 16 2241787716 {int(mix == 'queries')}\n".encode())
            self.assertEqual(answer, ANSWERS[n, mix])
        for args in ((8, "queries"), (256, "unknown"), (256.0, "updates")):
            with self.assertRaises(Invalid):
                study.generate(*args)

    def test_registered_inputs(self):
        plan = study.STUDY.plan()
        self.assertEqual((plan["period"], plan["days"], plan["seed"]), (32768, 16, 2241787716))
        self.assertEqual(set(plan["samples"]), {f"{n}/{m}" for n, m in ANSWERS})
        for n, mix in ANSWERS:
            text, answer = study.generate(n, mix)
            self.assertEqual(plan["samples"][f"{n}/{mix}"],
                             dict(stdin=study.trial.benchmark.sha(text), size=len(text),
                                  stdout=study.trial.benchmark.sha(answer)))

    def test_schedule_and_pairings(self):
        labels = set(study.labels())
        self.assertEqual(len(labels), 24)
        a, b = map(study.schedule, study.trial.CPUS)
        self.assertEqual(Counter(a), {(label, arm): n for label in labels
                                     for arm, n in (("native", 8), ("base", 2), ("plus", 2))})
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
                             {(f"{c}-fenwick/{n}/{m}", f"{c}-blocked/{n}/{m}") for n, m in ANSWERS})
        self.assertEqual(groups["methods"], set.union(*groups["by_compiler"].values()))
        self.assertEqual(groups["mixes"], {(f"{b}/{n}/updates", f"{b}/{n}/queries")
                                           for b, n in product(study.BUILDS, study.SIZES)})
        self.assertEqual(groups["sizes"], {(f"{b}/{n}/{m}", f"{b}/{k}/{m}") for b, (n, k), m in
                                           product(study.BUILDS, pairwise(study.SIZES), study.MIXES)})

    @skipUnless(which("g++") and which("rustc"), "requires GCC and Rust")
    def test_compiled_builds(self):
        cases = []
        # The 512-cell case queries 0, 255, 256 and 511 in a single day.
        for args in ((1, 1, 1, 0, 0), (1, 4, 3, 0, 1), (4, 6, 2, 0, 1), (256, 64, 2, 71, 0),
                     (512, 1024, 1, 3, 1), (1024, 127, 5, 91, 0), (262144, 129, 3, 2**32 - 1, 1)):
            total, weighted = brute(*args)
            cases.append((" ".join(map(str, args)).encode() + b"\n", f"{total} {weighted}\n".encode()))
        bad = [" ".join(map(str, args)).encode() + b"\n" for args in INVALID]
        bad.extend((b"", b"4 1 1 0", b"+4 1 1 0 0", b"4 1 1 0x1 1", b"4 1 1 1 0 extra"))
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            study.trial.prepare(root, ("tallies.cpp", "tallies.rs"), study.COMMANDS, ())
            for build in study.BUILDS:
                for data, answer in cases:
                    result = subprocess.run([root / build], input=data, capture_output=True, timeout=10)
                    self.assertEqual((result.returncode, result.stdout, result.stderr), (0, answer, b""), (build, data))
                for data in bad:
                    result = subprocess.run([root / build], input=data, capture_output=True, timeout=10)
                    self.assertNotEqual(result.returncode, 0, (build, data))
                    self.assertEqual(result.stdout, b"")
