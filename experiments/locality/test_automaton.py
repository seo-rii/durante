"""Check the automaton against explicit transition tables and both native solvers."""
from itertools import product
from pathlib import Path
from random import Random
from shutil import which
import subprocess
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless

from . import automaton
from collect import Invalid


ANSWERS = {
    (4096, "local"): (938950761, 836, 256),
    (4096, "global"): (2146171497, 1604, 4096),
    (131072, "local"): (9528885353, 9028, 256),
    (131072, "global"): (68693809769, 91716, 131027),
    (1048576, "local"): (696723652713, 664388, 256),
    (1048576, "global"): (549552675433, 1009220, 663562),
}
INVALID = ((0, 1, 0, 0), (1048577, 1, 1, 0), (8, 0, 1, 0), (8, 9, 1, 0), (8, 3, 1, 0),
           (8, 4, 1048577, 0), (8, 4, -1, 0), (8, 4, 0, -1), (8, 4, 1, 2**32))


def small_inputs():
    yield from ((1, 1, 0, 0), (1, 1, 11, 2**32 - 1), (17, 1, 1, 8), (10, 5, 0, 19))
    random = Random(12640)
    for _ in range(16):
        width = random.randrange(1, 30)
        yield width * random.randrange(1, 10), width, random.randrange(1, 500), random.getrandbits(32)


def brute(n, width, steps, seed):
    table = [[base + (offset * 4 + digit) % width for digit in range(4)]
             for base in range(0, n, width) for offset in range(width)]
    state, visited = seed % n, []
    for _ in range(steps):
        seed = (0x19660D * seed + 0x3C6EF35F) & 0xffffffff
        state = table[state][seed // 2**30]
        visited.append(state)
    return sum(visited), state, len(set(visited))


class Automaton(TestCase):
    def test_remainders_against_explicit_tables(self):
        for args in small_inputs():
            self.assertEqual(automaton.walk(*args), brute(*args), args)

    def test_reject_invalid_inputs(self):
        for args in (*INVALID, (True, 1, 1, 1), (1, 1.0, 1, 1), (1, 1, False, 1), (1, 1, 1, True)):
            with self.assertRaises(Invalid):
                automaton.walk(*args)
        for args in ((4096.0, "local"), (4096, "other"), (2048, "local")):
            with self.assertRaises(Invalid):
                automaton.generate(*args)

    def test_registered_traces_and_visited_states(self):
        self.assertEqual(set(automaton.SAMPLES), set(ANSWERS))
        labels = {f"{compiler}-{method}/{n}/{order}" for compiler, method, (n, order)
                  in product(("gcc", "rust"), ("rows", "columns"), ANSWERS)}
        self.assertCountEqual(automaton.labels(), labels)
        for (n, order), (total, last, count) in ANSWERS.items():
            width = 256 if order == "local" else n
            args = n, width, 1048576, 3558482694
            self.assertEqual(automaton.walk(*args), (total, last, count))
            self.assertEqual(automaton.generate(n, order),
                             (("%d %d %d %d\n" % args).encode(), f"{total} {last}\n".encode()))

    @skipUnless(which("g++") and which("rustc"), "GCC and Rust required")
    def test_both_layouts_in_both_languages(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            plan, cases = automaton.prepare(root)
            self.assertEqual(automaton.trial.model.fingerprint(plan), automaton.REGISTRATION)
            self.assertEqual(set(cases), set(automaton.labels()))
            self.assertEqual(len({c.stdin for c in cases.values()}), 6)
            self.assertEqual(len({c.stdout_sha256 for c in cases.values()}), 6)
            samples = [automaton.generate(n, order) for n, order in automaton.SAMPLES]
            for args in small_inputs():
                total, last, _ = brute(*args)
                samples.append((("%d %d %d %d\n" % args).encode(), f"{total} {last}\n".encode()))
            bad = [("%d %d %d %d" % args).encode() for args in INVALID]
            bad.extend((b"", b"1 1 2", b"-1 1 1 0", b"1 +1 1 0", b"1 1 1 0 0", b"1 1 1 0x"))
            for build in automaton.BUILDS:
                for raw, answer in samples:
                    run = subprocess.run([root / build], input=raw, capture_output=True, timeout=20, check=True)
                    self.assertEqual((run.stdout, run.stderr), (answer, b""), (build, raw))
                for raw in bad:
                    run = subprocess.run([root / build], input=raw, capture_output=True, timeout=20)
                    self.assertGreater(run.returncode, 0, (build, raw))
                    self.assertEqual(run.stdout, b"")
