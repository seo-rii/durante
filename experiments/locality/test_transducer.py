"""Check both weighted table layouts with an explicit machine on small groups."""
from collections import Counter
from itertools import product
from pathlib import Path
from random import Random
from shutil import which
import subprocess
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless

from . import transducer as study
from collect import Invalid


ANSWERS = {
    (4096, "local"): (725520040864, 908, 128),
    (4096, "global"): (3339846874784, 1676, 4096),
    (16384, "local"): (138036491096992, 13196, 128),
    (16384, "global"): (53416323159712, 1676, 16384),
    (524288, "local"): (2415813523919776, 193420, 128),
    (524288, "global"): (1657664270948000, 460428, 407683),
}
INVALID = ((0, 1, 0, 1), (524289, 1, 1, 1), (8, 0, 1, 1), (8, 9, 1, 1), (8, 3, 1, 1),
           (8, 4, 1048577, 1), (8, 4, -1, 1), (8, 4, 1, 0), (8, 4, 1, 2**32))


def small_inputs():
    # The last example wraps the product (65535 + 1)^2 at every step.
    yield from ((1, 1, 0, 1), (1, 1, 31, 2**32 - 1), (12, 3, 0, 17), (65536, 1, 123, 65535))
    rng = Random(27349)
    for _ in range(20):
        width = rng.randrange(1, 41)
        yield width * rng.randrange(1, 9), width, rng.randrange(1, 420), rng.randrange(1, 2**32)


def explicit(n, width, steps, seed):
    state = seed % n
    start = state - state % width
    table = {}
    for u in range(start, start + width):
        for value in range(1, 5):
            v = start + (u * 31 + value) % width
            table[u, value] = v, (u * v + u + v + value + 1) & 0xffffffff
    seen, total = set(), 0
    for _ in range(steps):
        seed ^= seed * 8192 % 2**32
        seed ^= seed // 131072
        seed ^= seed * 32 % 2**32
        seen.add(state)
        state, weight = table[state, seed // 2**30 + 1]
        total += weight
    return total, state, len(seen)


def encode(args):
    return ("%d %d %d %d\n" % args).encode()


class Transducer(TestCase):
    def test_emissions_and_visited_sources(self):
        for args in small_inputs():
            self.assertEqual(study.walk(*args), explicit(*args), args)

    def test_invalid_parameters(self):
        for args in (*INVALID, (True, 1, 1, 1), (1, 1.0, 1, 1), (1, 1, False, 1), (1, 1, 1, True)):
            with self.assertRaises(Invalid):
                study.walk(*args)
        for args in ((4096.0, "local"), (4096, "unknown"), (128, "global")):
            with self.assertRaises(Invalid):
                study.generate(*args)

    def test_registered_trials(self):
        self.assertCountEqual(study.SAMPLES, ANSWERS)
        self.assertCountEqual(study.labels(), [f"{compiler}-{method}/{n}/{order}"
                              for compiler, method, (n, order) in
                              product(("gcc", "rust"), ("records", "separate"), ANSWERS)])
        self.assertEqual(Counter(study._symbols(study.SEED, study.STEPS)),
                         {0: 196668, 1: 196431, 2: 196999, 3: 196334})
        for (n, order), (total, last, visited) in ANSWERS.items():
            args = n, 128 if order == "local" else n, 786432, 2712859605
            self.assertEqual(study.walk(*args), (total, last, visited))
            self.assertEqual(study.generate(n, order), (encode(args), f"{total} {last}\n".encode()))

    @skipUnless(which("g++") and which("rustc"), "GCC and Rust required")
    def test_both_layouts_in_both_languages(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            plan, cases = study.prepare(root)
            self.assertEqual(study.trial.model.fingerprint(plan), study.REGISTRATION)
            self.assertEqual(set(cases), set(study.labels()))
            self.assertEqual(len({c.stdin for c in cases.values()}), 6)
            self.assertEqual(len({c.stdout_sha256 for c in cases.values()}), 6)
            good = [study.generate(*sample) for sample in study.SAMPLES]
            for args in small_inputs():
                total, last, _ = explicit(*args)
                good.append((encode(args), f"{total} {last}\n".encode()))
            bad = [encode(args) for args in INVALID]
            bad.extend((b"", b"8 4 3", b"8 +4 1 1", b"8 4 1 1x", b"8 4 1 1 9", b"4294967304 4 1 2"))
            for build in study.BUILDS:
                for raw, answer in good:
                    run = subprocess.run([root / build], input=raw, capture_output=True, timeout=20, check=True)
                    self.assertEqual((run.stdout, run.stderr), (answer, b""), (build, raw))
                for raw in bad:
                    run = subprocess.run([root / build], input=raw, capture_output=True, timeout=20)
                    self.assertGreater(run.returncode, 0, (build, raw))
                    self.assertEqual(run.stdout, b"")
