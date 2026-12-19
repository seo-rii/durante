"""Compare immediate parent reuse and bounds checks while ascending a binary tree."""
from itertools import pairwise, product
from pathlib import Path
from struct import pack
import subprocess
import sys

from . import assembly_clock, benchmark, walk_measure as trial
from collect import require

SOURCE = Path(__file__).with_name("tiered.S")
COMMANDS = (["as", "--64", "tiered.S", "-o", "tiered.o"],
            ["ld", "-static", "--build-id=none", "-o", "tiered", "tiered.o"])
SIZES = (512, 32768, 1048576)
PASSES = (4864, 43, 1)
BUFFERS = ("linked", "split")
BOUNDS = ("plain", "checked")
SAMPLES = tuple(product(SIZES, BUFFERS, BOUNDS))


def label(n, buffer, bounds):
    return f"{n}/{buffer}/{bounds}"


def fixture(n, buffer, bounds):
    require(type(n) is int and (n, buffer, bounds) in SAMPLES, "invalid tiered control")
    size = SIZES.index(n)
    raw = bytes((size, BUFFERS.index(buffer), BOUNDS.index(bounds)))
    levels = n.bit_length() - 2
    paths, passes = n // 8, PASSES[size]
    if buffer == "linked":
        # The first pass lowers the root from N/2 - 1 to 3 in steps
        # of four. The last selected pair in each subtree also fixes
        # the minimum on the left edge, even on subsequent passes.
        total = paths * (n // 4 + 1) + (passes - 1) * paths * 3
        edge = [n // 2 - max(4, 2 << k) + 3 for k in range(levels)]
    else:
        # The right child of each parent always holds the smaller input.
        total = paths * passes * (n - 3)
        edge = [n - (n >> (k + 1)) - 1 for k in range(levels)]
    output = pack(f"<{levels + 1}Q", total, *edge)
    instructions = 22 + 4 * n + 5 + passes * (3 + paths * (6 + 11 * levels)) + 1 + 4 + 5 * levels + 11
    return raw, output, instructions


def comparisons():
    return dict(
        sizes=[[label(n, buffer, bounds) for n in pair]
               for pair, buffer, bounds in product(pairwise(SIZES), BUFFERS, BOUNDS)],
        buffers=[[label(n, buffer, bounds) for buffer in BUFFERS]
                 for n, bounds in product(SIZES, BOUNDS)],
        bounds=[[label(n, buffer, bounds) for bounds in BOUNDS]
                for n, buffer in product(SIZES, BUFFERS)],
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


INPUTS = trial.HERE / "tiered-inputs.json.gz"
ARCHIVE = trial.HERE / "tiered.json.gz"
REGISTRATION = "0db19eef13a38b11952e38400e235d1e2e1f40f46ae0080adc52472d717808db"
PIN = "50598f0cc0a4cdc5cc6df23664c54e3de222c6ef3b90d59eb3d73626850555c0"
STUDY = assembly_clock.study(sys.modules[__name__], INPUTS, ARCHIVE, REGISTRATION, PIN,
                             candidate=trial.BRANCHES, legacy_order=False)


if __name__ == "__main__":
    trial.command_line(STUDY, __doc__)
