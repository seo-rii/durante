"""Reorder the same runs of byte flags in loops that map or filter them."""
from itertools import pairwise, product
from pathlib import Path
from random import Random
from struct import pack
import subprocess
import sys

from . import assembly_clock, benchmark, walk_measure as trial
from collect import require

SOURCE = Path(__file__).with_name("gates.S")
COMMANDS = (["as", "--64", "gates.S", "-o", "gates.o"],
            ["ld", "-static", "--build-id=none", "-o", "gates", "gates.o"])
VISITS = 1 << 22
SIZES = (256, 2048, 16384)
LAYOUTS = ("periodic", "shuffled")
LOOPS = ("map", "filter")
SAMPLES = tuple(product(SIZES, LAYOUTS, LOOPS))


def label(n, layout, loop):
    return f"{n}/{layout}/{loop}"


def pattern(n, layout):
    # Each sign gets the same run-length histogram. Shuffle the two
    # lists independently while keeping the first and last bits fixed.
    zeros = [1, 2, 1, 5, 1, 3, 1, 2] * (n // 32)
    ones = [3, 1, 1, 2, 5, 1, 2, 1] * (n // 32)
    if layout == "shuffled":
        rng = Random(0xB9C88312 ^ n)
        rng.shuffle(zeros)
        rng.shuffle(ones)
    bits = "".join("0" * a + "1" * b for a, b in zip(zeros, ones, strict=True))
    return int(bits[::-1], 2).to_bytes(n // 8, "little")


def fixture(n, layout, loop):
    require(type(n) is int and (n, layout, loop) in SAMPLES, "invalid gate control")
    raw = bytes((SIZES.index(n), LOOPS.index(loop))) + pattern(n, layout)
    output = pack("<II", n // 2, n // 2 - 1 if loop == "map" else 2)
    # Seven instructions per unpacked bit and five per packed byte.
    # Both loops execute thirteen instructions per zero and one together.
    passes = VISITS // n
    instructions = 23 + 5 * (n // 8) + 7 * n + 2 + 5 * passes + 13 * (VISITS // 2) + 1 + 5 + 8 * n + 12
    return raw, output, instructions


def comparisons():
    return dict(
        sizes=[[label(n, layout, loop) for n in pair]
               for pair, layout, loop in product(pairwise(SIZES), LAYOUTS, LOOPS)],
        layouts=[[label(n, layout, loop) for layout in LAYOUTS]
                 for n, loop in product(SIZES, LOOPS)],
        loops=[[label(n, layout, loop) for loop in LOOPS]
               for n, layout in product(SIZES, LAYOUTS)],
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


INPUTS = trial.HERE / "gates-inputs.json.gz"
ARCHIVE = trial.HERE / "gates.json.gz"
REGISTRATION = "7cf6d48db95daa1c156a9c12eb90363ed6a91f698a34b9aecf651ffb1d1cc2e0"
PIN = "ac166f726461aeedfa5a1373834e8c8d011e3fb2eb298e066e9ab685ed821340"
STUDY = assembly_clock.study(sys.modules[__name__], INPUTS, ARCHIVE, REGISTRATION, PIN,
                             candidate=trial.BRANCHES, legacy_order=False)


if __name__ == "__main__":
    trial.command_line(STUDY, __doc__)
