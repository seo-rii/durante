"""Check the minimum length against direct enumeration of short segments."""
from hashlib import sha256
from itertools import product
from pathlib import Path
from shutil import which
import subprocess
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless

from . import shortspan
from collect import Invalid


SEED = 0x91E5483A1B6F70CD
ORDERS = ("random", "bursts")
INVALID = ((0, "random", 0), (524289, "bursts", 0), (1, "other", 0),
           (1, "bursts", -1), (1, "random", 2**64))


def numbers(n, order, state):
    values = []
    for i in range(n):
        state = (6364136223846793005 * state + 1442695040888963407) & 0xffffffffffffffff
        high = state // 2**54
        if order == "random":
            values.append(1 + high)
        else:
            values.append(1024 + high if i % 64 == 63 else 1 + high // 128)
    return values


def explicit(values):
    n = len(values)
    best = n + 1
    for start in range(n):
        total = 0
        for end in range(start, n):
            total += values[end]
            if total > 7 * n:
                best = min(best, end + 1 - start)
                break
    return best if best <= n else 0


class ShortSpan(TestCase):
    def test_all_short_sequences_and_exact_thresholds(self):
        for n in range(1, 7):
            for values in product((1, 7, 8, 15), repeat=n):
                self.assertEqual(shortspan.shortest(values), explicit(values), values)
        self.assertEqual(shortspan.shortest([7] * 9), 0)
        self.assertEqual(shortspan.shortest([7] * 8 + [8]), 9)
        self.assertEqual(shortspan.shortest([1, 11, 11]), 2)
        self.assertEqual(shortspan.shortest([1, 1, 22]), 1)

    def test_generator_and_partial_bursts(self):
        for args in product((1, 63, 64, 65, 128, 513), ORDERS, (0, SEED, 2**64 - 1)):
            expected = numbers(*args)
            self.assertEqual(list(shortspan.values(*args)), expected, args)
            self.assertEqual(shortspan.solve(*args), explicit(expected), args)
        self.assertEqual(shortspan.solve(1, "bursts", 0), 0)
        self.assertEqual(shortspan.solve(1, "bursts", 14), 1)

    def test_invalid_parameters_and_samples(self):
        for args in (*INVALID, (True, "random", 0), (1.0, "bursts", 1), (1, "random", False)):
            with self.assertRaises(Invalid):
                shortspan.solve(*args)
        for sample in ((4096.0, "random"), (256, "bursts"), (4096, "other")):
            with self.assertRaises(Invalid):
                shortspan.generate(*sample)

    def test_registered_inputs(self):
        samples = tuple(product((4096, 32768, 131072, 524288), ORDERS))
        self.assertEqual(shortspan.SAMPLES, samples)
        self.assertEqual(shortspan.METHODS, ("window", "prefix"))
        self.assertEqual(len(set(shortspan.labels())), 32)
        plan = shortspan.STUDY.plan()
        self.assertEqual((plan["period"], plan["seed"]), (64, SEED))
        self.assertEqual(set(plan["samples"]), {f"{n}/{order}" for n, order in samples})
        for n, order in samples:
            text, answer = shortspan.generate(n, order)
            self.assertEqual(text, f"{n} {order} {SEED}\n".encode())
            self.assertEqual(answer, b"%d\n" % int(answer))
            self.assertTrue(1 <= int(answer) <= n)
            self.assertEqual(plan["samples"][f"{n}/{order}"], dict(
                stdin=sha256(text).hexdigest(), stdout=sha256(answer).hexdigest(), size=len(text)))

    @skipUnless(which("g++") and which("rustc"), "GCC and Rust required")
    def test_four_registered_binaries_and_strict_input(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            plan, cases = shortspan.prepare(root)
            self.assertEqual(plan, shortspan.STUDY.plan())
            self.assertEqual(set(cases), set(shortspan.labels()))
            self.assertEqual(set(shortspan.BUILDS), {"gcc-window", "gcc-prefix", "rust-window", "rust-prefix"})
            good = [shortspan.generate(*sample) for sample in shortspan.SAMPLES]
            good.extend(((b"\f0001\tbursts\v00\r\n", b"0\n"), (b"1 bursts 14", b"1\n")))
            for args in product((1, 63, 64, 65, 513), ORDERS, (0, 2**64 - 1)):
                good.append((("%d %s %d\n" % args).encode(), b"%d\n" % explicit(numbers(*args))))
            bad = [("%d %s %d\n" % args).encode() for args in INVALID]
            bad.extend((b"", b"1 random", b"1 bursts 1 2", b"1 random 1x", b"1 bursts 1\0",
                        b"1 random\xc2\xa01", b"1 bursts \xff"))
            for field, value in product((0, 2), (b"+1", b"-1", b"0x1", b"18446744073709551616")):
                tokens = [b"1", b"random", b"1"]
                tokens[field] = value
                bad.append(b" ".join(tokens))
            for build in shortspan.BUILDS:
                for text, answer in good:
                    p = subprocess.run([root / build], input=text, capture_output=True, timeout=20, check=True)
                    self.assertEqual((p.stdout, p.stderr), (answer, b""), (build, text))
                for text in bad:
                    p = subprocess.run([root / build], input=text, capture_output=True, timeout=20)
                    self.assertEqual((p.returncode, p.stdout, p.stderr), (1, b"", b""), (build, text))
