"""Swap the active ring halfway through a serial walk without changing the loop."""
from functools import cache
from itertools import pairwise, product
from pathlib import Path
from struct import pack
import subprocess
import sys

from . import assembly_clock, benchmark, walk_measure as trial
from collect import require

SOURCE = Path(__file__).with_name("seasons.S")
COMMANDS = (["as", "--64", "seasons.S", "-o", "seasons.o"],
            ["ld", "-static", "--build-id=none", "-o", "seasons", "seasons.o"])
LINES = 1 << 18
VISITS = (1 << 19) + 18749
ACTIVE = (512, 2048, 8192, 32768, 65536, 131072)
RINGS = ("subset", "full")
SAMPLES = tuple(product(ACTIVE, RINGS, RINGS))


def label(active, first, second):
    return f"{active}/{first}/{second}"


@cache
def answer(size):
    # The generator has full period at each power of two. One turn
    # reads every payload in 1..size. Only the tail needs stepping.
    turns, tail = divmod(VISITS, size)
    total = turns * size * (size + 1) // 2
    ordinal = 0
    for _ in range(tail):
        total += ordinal + 1
        ordinal = (1664525 * ordinal + 1013904223) % size
    line = 227769 * ordinal % LINES
    return pack("<II", 8 * line + (size == LINES), total % (1 << 32))


def fixture(active, first, second):
    require(type(active) is int and (active, first, second) in SAMPLES, "invalid ring sequence")
    raw = bytes((ACTIVE.index(active), RINGS.index(first), RINGS.index(second)))
    output = b"".join(answer(active if ring == "subset" else LINES) for ring in (first, second))
    instructions = 17 + 19 * LINES + 1 + 2 * (3 + 4 * VISITS + 5) + 10
    return raw, output, instructions


def comparisons():
    return dict(
        openings=[[label(n, a, b) for a in RINGS] for n, b in product(ACTIVE, RINGS)],
        endings=[[label(n, a, b) for b in RINGS] for n, a in product(ACTIVE, RINGS)],
        orders=[[label(n, "subset", "full"), label(n, "full", "subset")] for n in ACTIVE],
        sizes=[[label(n, a, b) for n in pair] for pair, a, b in product(pairwise(ACTIVE), RINGS, RINGS)],
    )


def prepare(root):
    source = SOURCE.read_bytes()
    (root / SOURCE.name).write_bytes(source)
    for command in COMMANDS:
        subprocess.run(command, cwd=root, check=True)
    elf = root / SOURCE.stem
    plan = dict(source=benchmark.sha(source), binary=benchmark.sha(elf.read_bytes()),
                commands=list(COMMANDS), samples={}, comparisons=comparisons())
    cases = {}
    for args in SAMPLES:
        name = label(*args)
        raw, output, count = fixture(*args)
        case = benchmark.Case(elf, raw, benchmark.sha(output), count)
        plan["samples"][name] = dict(stdin=benchmark.sha(raw), size=len(raw),
                                     stdout=case.stdout_sha256, instructions=count)
        cases[name] = case
    return plan, cases


INPUTS = trial.HERE / "seasons-inputs.json.gz"
ARCHIVE = trial.HERE / "seasons.json.gz"
REGISTRATION = "db189aee206a41b7ad57645b56f11f82c1c12fd7e514100d20ee0fc7ac016c28"
PIN = "019eed4abb6ae071e5431dcfe64f268e9fec5999cc3f041c1c8d4a99d3a5381e"
STUDY = assembly_clock.study(sys.modules[__name__], INPUTS, ARCHIVE, REGISTRATION, PIN, candidate=trial.RECURRENCE)


if __name__ == "__main__":
    trial.command_line(STUDY, __doc__)
