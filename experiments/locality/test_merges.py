"""Check both stream orders, both queue structures and their common registration."""
from collections import Counter
from itertools import pairwise, product
from pathlib import Path
from shutil import which
import subprocess
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless
from unittest.mock import patch

from . import merges as study
from collect import Invalid


ANSWERS = {
    (64, "blocked"): b"1483110154240 70752696401920\n",
    (64, "striped"): b"1116785213440 93842439208960\n",
    (4096, "blocked"): b"93842439208960 1116785213440\n",
    (4096, "striped"): b"70752696401920 1483110154240\n",
    (65536, "blocked"): b"1501221350604800 85900001280\n",
    (65536, "striped"): b"1219746373959680 107374510080\n",
}
SMALL = ((1, 1), (1, 7), (2, 6), (4, 4), (4, 20), (8, 24), (16, 112), (64, 128))
INVALID = ((0, 1, 0), (3, 6, 1), (131072, 131072, 1), (2, 0, 1), (8, 4, 1),
           (4, 10, 1), (1, 262145, 1), (2, 4, -1), (2, 4, 2))


def brute(k, n, order):
    """Build each sorted input independently, then sort all its events together."""
    length = n // k
    events = []
    for stream in range(k):
        times = range(stream, n, k) if order else range(stream * length, (stream + 1) * length)
        events.extend((time, stream + 1, pos) for pos, time in enumerate(times, 1))
    events.sort()
    assert [t for t, _, _ in events] == list(range(n))
    return (sum(i * stream for i, (_, stream, _) in enumerate(events, 1)),
            sum(i * pos for i, (_, _, pos) in enumerate(events, 1)))


class Merges(TestCase):
    def test_complete_small_grids(self):
        for k, length, order in product((1, 2, 4, 8, 16, 32), range(1, 34), (0, 1)):
            n = k * length
            self.assertEqual(study.totals(k, n, order), brute(k, n, order), (k, n, order))
        # A single stream and a single event per stream each have just one possible order.
        for k, n in SMALL:
            self.assertEqual(study.totals(k, n, 0) == study.totals(k, n, 1), k in (1, n))

    def test_invalid_parameters(self):
        for args in (*INVALID, (True, 2, 0), (4.0, 8, 0), (2, 8.0, 0), (2, 8, False)):
            with self.assertRaises(Invalid):
                study.totals(*args)
        for args in ((4, "blocked"), (64.0, "striped"), (4096, "none")):
            with self.assertRaises(Invalid):
                study.generate(*args)

    def test_registered_inputs(self):
        self.assertEqual(study.SAMPLES, tuple(ANSWERS))
        plan = study.STUDY.plan()
        self.assertEqual(plan["events"], 262144)
        self.assertEqual(set(plan["samples"]), {f"{k}/{o}" for k, o in ANSWERS})
        for k, order in study.SAMPLES:
            text, answer = study.generate(k, order)
            self.assertEqual(text, f"{k} 262144 {int(order == 'striped')}\n".encode())
            self.assertEqual(answer, ANSWERS[k, order])
            self.assertEqual(plan["samples"][f"{k}/{order}"],
                             dict(stdin=study.trial.benchmark.sha(text), size=len(text),
                                  stdout=study.trial.benchmark.sha(answer)))

    def test_schedule_and_comparisons(self):
        labels = set(study.labels())
        self.assertEqual(len(labels), 24)
        self.assertTrue(study.STUDY.isolated_timer)
        expected = {(label, arm): k for label in labels for arm, k in (("native", 8), ("base", 2), ("plus", 2))}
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
                             {(f"{c}-heap/{k}/{o}", f"{c}-tree/{k}/{o}") for k, o in study.SAMPLES})
        self.assertEqual(groups["methods"], set.union(*groups["by_compiler"].values()))
        self.assertEqual(groups["orders"], {(f"{b}/{k}/blocked", f"{b}/{k}/striped")
                                            for b, k in product(study.BUILDS, study.SIZES)})
        self.assertEqual(groups["sizes"], {(f"{b}/{k}/{o}", f"{b}/{m}/{o}") for b, (k, m), o in
                                           product(study.BUILDS, pairwise(study.SIZES), study.ORDERS)})

    @skipUnless(which("g++") and which("rustc"), "requires GCC and Rust")
    def test_all_four_builds(self):
        cases = [study.generate(*sample) for sample in study.SAMPLES]
        for k, n in SMALL:
            for order in (0, 1):
                streams, offsets = brute(k, n, order)
                cases.append((f"{k} {n} {order}\n".encode(), f"{streams} {offsets}\n".encode()))
        bad = [" ".join(map(str, args)).encode() for args in INVALID]
        bad.extend((b"", b"1 1", b"+2 4 0", b"2 4 0x0", b"4294967297 1 1", b"1 1 0 extra"))
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            study.trial.prepare(root, ("merges.cpp", "merges.rs"), study.COMMANDS, ())
            for build in study.BUILDS:
                for raw, answer in cases:
                    result = subprocess.run([root / build], input=raw, capture_output=True, timeout=10)
                    self.assertEqual((result.returncode, result.stdout, result.stderr), (0, answer, b""), (build, raw))
                for raw in bad:
                    result = subprocess.run([root / build], input=raw, capture_output=True, timeout=10)
                    self.assertNotEqual(result.returncode, 0, (build, raw))
                    self.assertEqual(result.stdout, b"")
