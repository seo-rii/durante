"""Vary the number of independent running maxima in one load, select and store loop."""
from itertools import product
from pathlib import Path
import subprocess
import sys

from . import assembly_clock, benchmark, walk_measure as trial
from collect import require

SOURCE = Path(__file__).with_name("stages.S")
COMMANDS = (["as", "--64", "stages.S", "-o", "stages.o"],
            ["ld", "-static", "--build-id=none", "-o", "stages", "stages.o"])
WORDS = 512
PASSES = (1 << 22) // WORDS
LAGS = (1, 2, 4, 8)
WIDTHS = (4, 8)
ORDERS = ("first", "second")
SAMPLES = tuple(product(LAGS, WIDTHS, ORDERS))


def label(lag, width, order):
    return f"{lag}/{width}/{order}"


def fixture(lag, width, order):
    require(type(lag) is int and type(width) is int and (lag, width, order) in SAMPLES,
            "invalid stage control")
    raw = bytes((LAGS.index(lag), WIDTHS.index(width), ORDERS.index(order)))
    # Within a descending block of 16, the first value of each lane
    # wins until the next block. Compute each output independently.
    scale = (1 << (8 * width - 9)) + 1
    output = b"".join(((i // 16 * 16 + 15 - i % lag) * scale).to_bytes(width, "little")
                      for i in range(WORDS))
    instructions = 36 + 7 * WORDS + PASSES * (6 + 10 * WORDS)
    return raw, output, instructions


def comparisons():
    return dict(
        lags=[[label(1, width, order), label(lag, width, order)]
              for lag, width, order in product(LAGS[1:], WIDTHS, ORDERS)],
        widths=[[label(lag, width, order) for width in WIDTHS] for lag, order in product(LAGS, ORDERS)],
        orders=[[label(lag, width, order) for order in ORDERS] for lag, width in product(LAGS, WIDTHS)],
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


INPUTS = trial.HERE / "stages-inputs.json.gz"
ARCHIVE = trial.HERE / "stages.json.gz"
REGISTRATION = "1ea96513c21518fdf01649d502cf8789d871dde26c76aacd589702972da32549"
PIN = "ba995d28dd8745ca2f59e771f0bf4ff3cd970e6bea64e62f39bcce34a5087f77"
STUDY = assembly_clock.study(sys.modules[__name__], INPUTS, ARCHIVE, REGISTRATION, PIN,
                             candidate=trial.BRANCHES, legacy_order=False)


if __name__ == "__main__":
    trial.command_line(STUDY, __doc__)
