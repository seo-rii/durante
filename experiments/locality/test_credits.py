"""Check transfer totals against a full scan after every event."""
from itertools import product
from pathlib import Path
from shutil import which
import subprocess
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless

from . import credits
from collect import Invalid


N, SEED = 786432, 0xBD1037C68F5249A1
MAX = 2**64 - 1
INVALID = ((0, 16, "full", 1), (N + 1, 16, "hubs", 1), (1, 8, "hubs", 1),
           (1, 0, "full", 1), (1, 24, "full", 1), (1, 2**21, "full", 1),
           (1, 16, "hub", 1), (1, 16, "FULL", 1), (1, 16, "hubs", 0))


def brute_force(accounts, events):
    balance = [0] * accounts
    answer = 0
    for source, target, value in events:
        balance[source] -= value
        balance[target] += value
        answer += sum(v * v for v in balance)
    return answer


def small(n, accounts, mode, seed):
    events = []
    for _ in range(n):
        for shift in (13, -7, 17):
            seed ^= seed << shift if shift > 0 else seed >> -shift
            seed %= 2**64
        source = seed // 2**44 % accounts
        target = seed // 2**24 % (accounts if mode == "full" else 16)
        amount = 1 + seed // 256 % 65536 % 3
        events.append((source, target, amount))
    return brute_force(accounts, events)


class Credits(TestCase):
    def test_all_short_histories_including_self_transfers_and_reversals(self):
        events = list(product(range(2), range(2), range(1, 4)))
        for n in range(1, 4):
            for history in product(events, repeat=n):
                self.assertEqual(credits.integral(2, history), brute_force(2, history), history)

    def test_generator_and_totals_on_small_inputs(self):
        for args in product((1, 2, 7, 63), (16, 32, 64), ("hubs", "full"), (1, SEED, MAX)):
            self.assertEqual(credits.solve(*args), small(*args), args)

    def test_invalid_parameters_and_samples(self):
        for args in INVALID:
            with self.assertRaises(Invalid):
                credits.solve(*args)
        for field, value in product((0, 1, 3), (True, 16.0, -1, MAX + 1)):
            args = [1, 16, "hubs", 1]
            args[field] = value
            with self.assertRaises(Invalid):
                credits.solve(*args)
        for sample in ((1024.0, "full"), (16, "full"), (1024, "other")):
            with self.assertRaises(Invalid):
                credits.generate(*sample)

    def test_registered_samples_and_signed_bound(self):
        samples = tuple(product((1024, 32768, 262144, 1048576), ("hubs", "full")))
        self.assertEqual(credits.SAMPLES, samples)
        self.assertEqual(credits.METHODS, ("running", "weighted"))
        self.assertEqual(len(set(credits.labels())), 32)
        self.assertLess(18 * N**3, 2**63)
        for accounts, mode in samples:
            text, answer = credits.generate(accounts, mode)
            self.assertEqual(text, f"{N} {accounts} {mode} {SEED}\n".encode())
            self.assertEqual(answer, b"%d\n" % int(answer))
            self.assertTrue(0 < int(answer) <= 18 * N**3)
            self.assertEqual(int(answer) % 2, 0)

    @skipUnless(which("g++") and which("rustc"), "GCC and Rust required")
    def test_four_registered_binaries_and_strict_inputs(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            plan, cases = credits.prepare(root)
            self.assertEqual(plan, credits.STUDY.plan())
            self.assertEqual(set(cases), set(credits.labels()))
            self.assertEqual(set(credits.BUILDS),
                             {"gcc-running", "gcc-weighted", "rust-running", "rust-weighted"})
            good = [credits.generate(*sample) for sample in credits.SAMPLES]
            good.append((b"0001\t0016\nhubs 0001\n", b"0\n"))
            for args in product((2, 63), (16, 64), ("hubs", "full"), (1, MAX)):
                good.append((("%d %d %s %d\n" % args).encode(), b"%d\n" % small(*args)))
            bad = [("%d %d %s %d\n" % args).encode() for args in INVALID]
            bad.extend((b"", b"1 16 hubs", b"1 16 hubs 1 x", b"1 16 hubs 1x", b"1 16 hubs 1\0"))
            for field, value in product((0, 1, 3), (b"+16", b"-16", b"18446744073709551632")):
                tokens = [b"1", b"16", b"hubs", b"1"]
                tokens[field] = value
                bad.append(b" ".join(tokens))
            for build in credits.BUILDS:
                for text, answer in good:
                    p = subprocess.run([root / build], input=text, capture_output=True, timeout=10, check=True)
                    self.assertEqual((p.stdout, p.stderr), (answer, b""), (build, text))
                for text in bad:
                    p = subprocess.run([root / build], input=text, capture_output=True, timeout=10)
                    self.assertEqual((p.returncode, p.stdout), (1, b""), (build, text))
