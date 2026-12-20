"""Check every district update against its complete vote history."""
from collections import defaultdict
from itertools import product, repeat
from pathlib import Path
from shutil import which
import subprocess
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless

from . import ballots
from collect import Invalid


N = 1048576
SEED = 0x983A24C59D7F61B3
ORDERS = ("sequential", "scattered")
INVALID = ((0, 1, "sequential", 0), (N + 1, 1, "scattered", 0),
           (1, 0, "scattered", 1), (1, 3, "sequential", 1), (1, 2 * N, "sequential", 1),
           (1, 1, "other", 1), (1, 1, "scattered", -1), (1, 1, "sequential", 2**64))


def explicit(n, districts, order, state):
    history = defaultdict(list)
    answer = 0
    for i in range(n):
        state = (2862933555777941757 * state + 3037000493) & 0xffffffffffffffff
        d = (i if order == "sequential" else state // 2**44) % districts
        history[d].append((state // 2**36 % 32, state // 2**28 % 32))
        first, second = zip(*history[d])
        answer += abs(sum(first) - sum(second))
    return answer


class Ballots(TestCase):
    def test_ties_reversals_and_empty_reports(self):
        events = [(0, 31, 0), (1, 0, 4), (0, 0, 31), (1, 5, 0), (0, 0, 0),
                  (0, 0, 12), (1, 0, 0), (1, 1, 2), (0, 12, 0)]
        margins = [31, 4, 0, 1, 0, 12, 1, 0, 0]
        for length in range(1, len(events) + 1):
            self.assertEqual(ballots.unmatched(2, events[:length]), sum(margins[:length]))

    def test_order_changes_only_the_district(self):
        sequential, scattered = (list(ballots.reports(33, 8, order, SEED)) for order in ORDERS)
        self.assertEqual([d for d, _, _ in sequential], [i % 8 for i in range(33)])
        self.assertNotEqual(sequential, scattered)
        self.assertEqual([v[1:] for v in sequential], [v[1:] for v in scattered])
        for args in product((1, 7, 8, 9, 67), (1, 8, 32), ORDERS, (0, SEED, 2**64 - 1)):
            self.assertEqual(ballots.solve(*args), explicit(*args), args)

    def test_maximum_one_sided_lead(self):
        bound = 31 * N * (N + 1) // 2
        self.assertLess(31 * N, 2**25)
        self.assertTrue(2**32 < bound < 2**44)
        self.assertEqual(ballots.unmatched(1, repeat((0, 0, 31), N)), bound)

    def test_invalid_parameters_and_samples(self):
        wrong_types = ((True, 1, "scattered", 0), (1, 2.0, "sequential", 0), (1, 1, "scattered", False))
        for args in (*INVALID, *wrong_types):
            with self.assertRaises(Invalid):
                ballots.solve(*args)
        for sample in ((512.0, "sequential"), (32, "scattered"), (512, "other")):
            with self.assertRaises(Invalid):
                ballots.generate(*sample)

    def test_registered_inputs(self):
        samples = tuple(product((512, 8192, 131072, 1048576), ORDERS))
        self.assertEqual(ballots.SAMPLES, samples)
        self.assertEqual(ballots.METHODS, ("counts", "margin"))
        self.assertEqual(len(set(ballots.labels())), 32)
        for districts, order in samples:
            text, answer = ballots.generate(districts, order)
            self.assertEqual(text, f"{N} {districts} {order} {SEED}\n".encode())
            self.assertEqual(answer, b"%d\n" % int(answer))
            self.assertTrue(0 < int(answer) <= 31 * N * (N + 1) // 2)

    @skipUnless(which("g++") and which("rustc"), "GCC and Rust required")
    def test_four_registered_binaries_and_strict_input(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            plan, cases = ballots.prepare(root)
            self.assertEqual(plan, ballots.STUDY.plan())
            self.assertEqual(set(cases), set(ballots.labels()))
            self.assertEqual(set(ballots.BUILDS), {"gcc-counts", "gcc-margin", "rust-counts", "rust-margin"})
            good = [ballots.generate(*sample) for sample in ballots.SAMPLES]
            good.append((b"0001\t01\vscattered\r\n00", b"11\n"))
            single = ballots.solve(N, 1, "sequential", SEED)
            good.append((f"{N} 1 sequential {SEED}\n".encode(), b"%d\n" % single))
            for args in product((9, 67), (1, 8), ORDERS, (1, 2**64 - 1)):
                good.append((("%d %d %s %d\n" % args).encode(), b"%d\n" % explicit(*args)))
            bad = [("%d %d %s %d\n" % args).encode() for args in INVALID]
            bad.extend((b"", b"1 1 scattered", b"1 1 scattered 1 2",
                        b"1 1 scattered 1x", b"1 1 scattered 1\0"))
            for field, value in product((0, 1, 3), (b"+1", b"-1", b"18446744073709551617")):
                tokens = [b"1", b"1", b"sequential", b"1"]
                tokens[field] = value
                bad.append(b" ".join(tokens))
            for build in ballots.BUILDS:
                for text, answer in good:
                    p = subprocess.run([root / build], input=text, capture_output=True, timeout=10, check=True)
                    self.assertEqual((p.stdout, p.stderr), (answer, b""), (build, text))
                for text in bad:
                    p = subprocess.run([root / build], input=text, capture_output=True, timeout=10)
                    self.assertEqual((p.returncode, p.stdout), (1, b""), (build, text))
