"""Compare row and column sweeps at a fixed read count and two row strides."""
from itertools import pairwise, product
from pathlib import Path
from struct import pack
import subprocess
import sys

from . import assembly_clock, benchmark, walk_measure as trial
from collect import require

SOURCE = Path(__file__).with_name("columns.S")
COMMANDS = (["as", "--64", "columns.S", "-o", "columns.o"],
            ["ld", "-static", "--build-id=none", "-o", "columns", "columns.o"])
READS = 1 << 24
SIZES = (128, 256, 512)
LAYOUTS = ("packed", "padded")
ORDERS = ("row", "column")
LOOPS = ("scalar", "unrolled")
SAMPLES = tuple(product(SIZES, LAYOUTS, ORDERS, LOOPS))


def label(n, layout, order, loop):
    return f"{n}/{layout}/{order}/{loop}"


def fixture(n, layout, order, loop):
    require(type(n) is int and (n, layout, order, loop) in SAMPLES, "invalid column control")
    raw = bytes((SIZES.index(n), LAYOUTS.index(layout), ORDERS.index(order), LOOPS.index(loop)))
    passes = READS // (n * n)
    output = pack("<Q", passes * (n * n) * (n * n + 1) // 2)
    lanes = 1 if loop == "scalar" else 4
    # Each line uses a jump over alignment bytes, then N / lanes
    # inner iterations. The fill writes only the logical elements.
    line = 6 + (n // lanes) * (2 * lanes + 3)
    instructions = 26 + n * (5 * n + 5) + 11 + passes * (4 + n * line) + 1 + 14
    return raw, output, instructions


def comparisons():
    return dict(
        sizes=[[label(n, layout, order, loop) for n in pair]
               for pair, layout, order, loop in product(pairwise(SIZES), LAYOUTS, ORDERS, LOOPS)],
        layouts=[[label(n, layout, order, loop) for layout in LAYOUTS]
                 for n, order, loop in product(SIZES, ORDERS, LOOPS)],
        orders=[[label(n, layout, order, loop) for order in ORDERS]
                for n, layout, loop in product(SIZES, LAYOUTS, LOOPS)],
        loops=[[label(n, layout, order, loop) for loop in LOOPS]
               for n, layout, order in product(SIZES, LAYOUTS, ORDERS)],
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


INPUTS = trial.HERE / "columns-inputs.json.gz"
ARCHIVE = trial.HERE / "columns.json.gz"
REGISTRATION = "f111a96c50ef83f851ee964f44eae2ca89acd2d15ec0e8c9f47b75642f1d06c1"
PIN = "341abcbcec83699ea32b98aae3215ba50d2cdd36d3fb01df38e2f4a0384e1bc3"
STUDY = assembly_clock.study(sys.modules[__name__], INPUTS, ARCHIVE, REGISTRATION, PIN, candidate=trial.TRAVERSAL)


if __name__ == "__main__":
    trial.command_line(STUDY, __doc__)
