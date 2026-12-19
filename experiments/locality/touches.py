"""Separate sparse page allocation from repeated reads on the same index stream."""
from collections import Counter
from functools import cache
from itertools import pairwise, product
from pathlib import Path
from struct import pack
import subprocess
import sys

from . import assembly_clock, benchmark, walk_measure as trial
from collect import require

SOURCE = Path(__file__).with_name("touches.S")
COMMANDS = (["as", "--64", "touches.S", "-o", "touches.o"],
            ["ld", "-static", "--build-id=none", "-o", "touches", "touches.o"])
UPDATES = (65536, 262144)
KIB = (256, 8192, 65536)
RANGES = ("hot", "spread")
MODES = ("read", "write")
AXES = (UPDATES, KIB, RANGES, MODES)
SAMPLES = tuple(product(*AXES))
SEED = 0xCAB00D1E


def label(n, kib, area, mode):
    return f"{n}/{kib}/{area}/{mode}"


@cache
def histogram(n, words):
    """Compute the old-value sum from unordered pairs of visits to the same word."""
    visits = Counter()
    state = SEED
    for _ in range(n):
        state = (1664525 * state + 1013904223) % 2**32
        index = state // 256 % words
        visits[index] += 1
    pairs = sum(c * (c - 1) // 2 for c in visits.values())
    total = sum(i * c for i, c in visits.items())
    return state, visits[index], total, pairs


def fixture(n, kib, area, mode):
    args = n, kib, area, mode
    require(type(n) is int and type(kib) is int and args in SAMPLES, "invalid sparse memory controls")
    raw = bytes(48 + values.index(x) for values, x in zip(AXES, args, strict=True))
    words = kib * 1024 // 4 // (16 if area == "hot" else 1)
    state, last, total, pairs = histogram(n, words)
    if mode == "read":
        last = pairs = 0
    # Setup, one twelve-instruction loop per visit, jump out, result and exit.
    return raw, pack("<IIQQ", state, last, total, pairs), 29 + 12 * n + 1 + 15


def comparisons():
    return dict(writes=[[label(n, k, a, m) for m in MODES] for n, k, a in product(UPDATES, KIB, RANGES)],
                spreads=[[label(n, k, a, m) for a in RANGES] for n, k, m in product(UPDATES, KIB, MODES)],
                footprints=[[label(n, k, a, m) for k in pair]
                            for n, pair, a, m in product(UPDATES, pairwise(KIB), RANGES, MODES)],
                sizes=[[label(n, k, a, m) for n in UPDATES] for k, a, m in product(KIB, RANGES, MODES)])


def prepare(root):
    source = SOURCE.read_bytes()
    (root / SOURCE.name).write_bytes(source)
    for command in COMMANDS:
        subprocess.run(command, cwd=root, check=True)
    binary = root / SOURCE.stem
    samples, cases = {}, {}
    for args in SAMPLES:
        name = label(*args)
        raw, expected, instructions = fixture(*args)
        digest = benchmark.sha(expected)
        samples[name] = dict(stdin=benchmark.sha(raw), stdout=digest, size=len(raw), instructions=instructions)
        cases[name] = benchmark.Case(binary, raw, digest, instructions)
    plan = dict(source=benchmark.sha(source), binary=benchmark.sha(binary.read_bytes()),
                commands=list(COMMANDS), samples=samples, comparisons=comparisons())
    return plan, cases


INPUTS = trial.HERE / "touches-inputs.json.gz"
ARCHIVE = trial.HERE / "touches.json.gz"
REGISTRATION = "2e120f9c85d55eb96a87b96cd3301f685257f8678bcbfd3bfe591e1cbb51d853"
PIN = "75a3e2a6d752f32106157cc9cd426270a59b75e6c28cbd4b147dbc9f8215d611"
STUDY = assembly_clock.study(sys.modules[__name__], INPUTS, ARCHIVE, REGISTRATION, PIN, candidate=trial.ROTATION)


if __name__ == "__main__":
    trial.command_line(STUDY, __doc__)
