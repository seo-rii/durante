"""Check peak backlog against all short intervals and both compiled methods."""
from hashlib import sha256
from itertools import product
from pathlib import Path
from shutil import which
import subprocess
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless

from . import queuepeak
from collect import Invalid


N = 2_097_152
SEED = 0x672BC5A91E438DF7
ORDERS = ("burst", "mixed")
INVALID = ((0, "burst", 0), (N + 1, "mixed", 1), (1, "other", 1),
           (1, "burst", -1), (1, "mixed", 2**64))


def generated(n, order, seed):
    def draw(bound):
        nonlocal seed
        seed = (6364136223846793005 * seed + 1442695040888963407) % 2**64
        return (seed // 2**32) * bound // 2**32

    changes = []
    for i in range(n):
        if order == "mixed" or i % 64 == 0:
            busy = draw(2)
        arrivals = draw(32) + 32 * busy
        capacity = draw(32) + 32 * (1 - busy)
        changes.append(arrivals - capacity)
    return changes


def interval_peak(changes):
    """Include the empty interval, then try every start and end."""
    best = 0
    for start in range(len(changes)):
        total = 0
        for change in changes[start:]:
            total += change
            if total > best:
                best = total
    return best


class QueuePeak(TestCase):
    def test_empty_queue_and_all_short_sequences(self):
        self.assertEqual(queuepeak.peak([-63, -1, -7]), 0)
        self.assertEqual(queuepeak.peak([-7, 3, -1, 5, -12, 6]), 7)
        for changes in product((-3, -1, 1, 3), repeat=5):
            self.assertEqual(queuepeak.peak(changes), interval_peak(changes), changes)

    def test_signed_changes_and_partial_blocks(self):
        sizes = (1, 2, 3, 63, 64, 65, 127, 128, 129)
        for args in product(sizes, ORDERS, (0, 1, 2, SEED, 2**64 - 1)):
            expected = generated(*args)
            changes = queuepeak.stream(*args)
            self.assertEqual((changes.typecode, changes.itemsize), ("i", 4))
            self.assertEqual(list(changes), expected, args)
            self.assertTrue(all(1 <= abs(change) <= 63 for change in changes))
            self.assertEqual(queuepeak.solve(*args), interval_peak(expected), args)

    def test_unused_service_expires_and_waiting_jobs_cross_blocks(self):
        self.assertEqual(queuepeak.solve(64, "burst", 0), 0)
        self.assertEqual(queuepeak.solve(65, "burst", 0), 42)
        self.assertEqual(queuepeak.solve(64, "burst", 2), 2157)
        self.assertEqual(queuepeak.solve(65, "burst", 2), 2165)
        self.assertEqual(queuepeak.solve(65, "mixed", 2), 219)

    def test_invalid_parameters_and_samples(self):
        for args in (*INVALID, (True, "burst", 0), (1.0, "mixed", 0), (1, "burst", False)):
            with self.assertRaises(Invalid):
                queuepeak.solve(*args)
        for sample in ((16384.0, "burst"), (64, "mixed"), (16384, "other")):
            with self.assertRaises(Invalid):
                queuepeak.generate(*sample)

    def test_registered_inputs(self):
        samples = tuple(product((16384, 131072, 524288, N), ORDERS))
        self.assertEqual(queuepeak.SAMPLES, samples)
        self.assertEqual(queuepeak.METHODS, ("direct", "prefix"))
        self.assertEqual(len(set(queuepeak.labels())), 32)
        plan = queuepeak.STUDY.plan()
        self.assertEqual((plan["seed"], plan["block"], plan["bound"]), (SEED, 64, 32))
        self.assertEqual(set(plan["samples"]), {f"{n}/{o}" for n, o in samples})
        for n, order in samples:
            text, answer = queuepeak.generate(n, order)
            self.assertEqual(text, f"{n} {order} {SEED}\n".encode())
            self.assertEqual(answer, b"%d\n" % int(answer))
            self.assertTrue(0 <= int(answer) <= 63 * n)
            self.assertEqual(plan["samples"][f"{n}/{order}"], dict(
                stdin=sha256(text).hexdigest(), stdout=sha256(answer).hexdigest(), size=len(text)))

    @skipUnless(which("g++") and which("rustc"), "GCC and Rust required")
    def test_four_registered_binaries_and_strict_input(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            plan, cases = queuepeak.prepare(root)
            self.assertEqual(plan, queuepeak.STUDY.plan())
            self.assertEqual(set(cases), set(queuepeak.labels()))
            self.assertEqual(set(queuepeak.BUILDS), {"gcc-direct", "gcc-prefix", "rust-direct", "rust-prefix"})
            good = [queuepeak.generate(*sample) for sample in queuepeak.SAMPLES]
            good.extend(((b"\t0065\vburst\r\n00\f", b"42\n"), (b"65 mixed 2", b"219\n")))
            for args in product((1, 2, 63, 64, 65, 127, 128, 129), ORDERS, (0, 2, 2**64 - 1)):
                good.append((("%d %s %d\n" % args).encode(), b"%d\n" % interval_peak(generated(*args))))
            bad = [("%d %s %d\n" % args).encode() for args in INVALID]
            bad.extend((b"", b"1", b"1 mixed", b"1 burst 1 2", b"1 mixed 1x", b"1 burst 1\0",
                        b"1 mixed\xc2\xa01", b"1 burst \xff", b"1.0 mixed 0"))
            for field, value in product((0, 2), (b"+1", b"-1", b"0x1", b"18446744073709551616")):
                tokens = [b"1", b"burst", b"1"]
                tokens[field] = value
                bad.append(b" ".join(tokens))
            for build in queuepeak.BUILDS:
                for text, answer in good:
                    p = subprocess.run([root / build], input=text, capture_output=True, timeout=20, check=True)
                    self.assertEqual((p.stdout, p.stderr), (answer, b""), (build, text))
                for text in bad:
                    p = subprocess.run([root / build], input=text, capture_output=True, timeout=20)
                    self.assertEqual((p.returncode, p.stdout, p.stderr), (1, b"", b""), (build, text))
