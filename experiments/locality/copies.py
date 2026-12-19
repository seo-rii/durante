"""Measure a full register copy on or off a conditional selection dependency."""
from itertools import product
from pathlib import Path
from struct import pack
import subprocess
import sys

from . import assembly_clock, benchmark, walk_measure as trial
from collect import require

SOURCE = Path(__file__).with_name("copies.S")
COMMANDS = (["as", "--64", "copies.S", "-o", "copies.o"],
            ["ld", "-static", "--build-id=none", "-o", "copies", "copies.o"])
ITERATIONS = 1 << 23
WIDTHS = (32, 64)
WORK = ("short", "long")
OPS = ("mov", "lea")
PATHS = ("direct", "copy")
SAMPLES = tuple(product(WIDTHS, WORK, OPS, PATHS))


def label(width, work, op, path):
    return f"{width}/{work}/{op}/{path}"


def fixture(width, work, op, path):
    require(type(width) is int and (width, work, op, path) in SAMPLES, "invalid copy control")
    raw = bytes((WIDTHS.index(width), WORK.index(work), OPS.index(op), PATHS.index(path)))
    # From low, 17 increments fit. The next overshoots high by two.
    # Adding 17 to high wraps to 12, selecting low and closing the cycle.
    low = (1 << width) - 309
    cycle = [low + 17 * i for i in range(1, 18)] + [(1 << width) - 5, low]
    periods, tail = divmod(ITERATIONS, len(cycle))
    checksum = periods * sum(cycle) + sum(cycle[:tail])
    updates = ITERATIONS if work == "long" else 0
    output = pack("<6Q", cycle[tail - 1], checksum % (1 << 64),
                  *(updates * n for n in (16, 22, 26, 34)))
    # Dispatch skips alignment padding and each loop takes one exit jump.
    instructions = 23 + 9 * ITERATIONS + 8 * updates + 1 + 16
    return raw, output, instructions


def comparisons():
    pairs = {op: [[label(w, k, op, path) for path in PATHS] for w, k in product(WIDTHS, WORK)]
             for op in OPS}
    pairs.update({path: [[label(w, k, op, path) for op in OPS] for w, k in product(WIDTHS, WORK)]
                  for path in PATHS})
    pairs["widths"] = [[label(w, k, op, path) for w in WIDTHS] for k, op, path in product(WORK, OPS, PATHS)]
    pairs["work"] = [[label(w, k, op, path) for k in WORK] for w, op, path in product(WIDTHS, OPS, PATHS)]
    return pairs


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


INPUTS = trial.HERE / "copies-inputs.json.gz"
ARCHIVE = trial.HERE / "copies.json.gz"
REGISTRATION = "29f17088f1fe5d68fa3a50ae4b68c760f8245229d9f44ea3d38e48d43b76df57"
PIN = "1661d3aa9442d1418d27d9f346b642d6a4ce387d894fe123f387a5985137368d"
STUDY = assembly_clock.study(sys.modules[__name__], INPUTS, ARCHIVE, REGISTRATION, PIN,
                             candidate=trial.BRANCHES, legacy_order=False)


if __name__ == "__main__":
    trial.command_line(STUDY, __doc__)
