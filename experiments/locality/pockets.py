"""Vary reuse of scattered records at a fixed address span and instruction count."""
from itertools import pairwise, product
from pathlib import Path
from struct import pack
import subprocess
import sys

from . import assembly_clock, benchmark, walk_measure as trial
from collect import require

SOURCE = Path(__file__).with_name("pockets.S")
COMMANDS = (["as", "--64", "pockets.S", "-o", "pockets.o"],
            ["ld", "-static", "--build-id=none", "-o", "pockets", "pockets.o"])
LINES = 1 << 18
VISITS = (1 << 20) + 23117
ACTIVE = (64, 256, 1024, 4096, 16384, LINES)
LAYOUTS = ("nearby", "scattered")
LATCHES = ("register", "stack")
SAMPLES = tuple(product(ACTIVE, LAYOUTS, LATCHES))


def label(active, layout, latch):
    return f"{active}/{layout}/{latch}"


def fixture(active, layout, latch):
    require(type(active) is int and (active, layout, latch) in SAMPLES, "invalid record walk")
    raw = bytes(48 + i for i in (ACTIVE.index(active), LAYOUTS.index(layout), LATCHES.index(latch)))
    turns, tail = divmod(VISITS, active)
    total = (turns * active * (active + 1) + tail * (tail + 1)) // 2
    line = tail
    if layout == "scattered":
        x = tail * 0xb56d % LINES
        line = ((x ^ (x >> 9)) * 61305) % LINES
    instructions = 24 + 28 * LINES + 9 + 7 * VISITS + 1 + 12
    return raw, pack("<II", 8 * line, total % (1 << 32)), instructions


def comparisons():
    return dict(
        layouts=[[label(n, layout, latch) for layout in LAYOUTS] for n, latch in product(ACTIVE, LATCHES)],
        latches=[[label(n, layout, latch) for latch in LATCHES] for n, layout in product(ACTIVE, LAYOUTS)],
        sizes=[[label(n, layout, latch) for n in pair]
               for pair, layout, latch in product(pairwise(ACTIVE), LAYOUTS, LATCHES)],
        extremes=[[label(n, layout, latch) for n in (ACTIVE[0], ACTIVE[-1])]
                  for layout, latch in product(LAYOUTS, LATCHES)],
    )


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


INPUTS = trial.HERE / "pockets-inputs.json.gz"
ARCHIVE = trial.HERE / "pockets.json.gz"
REGISTRATION = "bc909f3424241ef19455d03923e04b407ae6f52be18cc7ddd5e00cc0f792d3f4"
PIN = "5ed8e21c30c5ae5c05f3fc4b98f821c445a950f23b7240be3ba50a0bdeeeb326"
STUDY = assembly_clock.study(sys.modules[__name__], INPUTS, ARCHIVE, REGISTRATION, PIN, candidate=trial.RESIDENT)


if __name__ == "__main__":
    trial.command_line(STUDY, __doc__)
