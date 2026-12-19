"""Compare memory arithmetic with split loads and stores on fresh or cleared pages."""
from dataclasses import replace
from functools import cache
from itertools import product
from pathlib import Path
from struct import pack
import subprocess
import sys

from . import assembly_clock, benchmark, trial_meter, walk_measure as trial
from collect import require

SOURCE = Path(__file__).with_name("page_marks.S")
COMMANDS = (["as", "--64", "page_marks.S", "-o", "page_marks.o"],
            ["ld", "-static", "--build-id=none", "-o", "page_marks", "page_marks.o"])
SIZES = (32768, 131072)
LAYOUTS = ("dense", "sparse")
INITIALIZATION = ("fresh", "cleared")
FORMS = ("split", "memory")
AXES = dict(sizes=SIZES, layouts=LAYOUTS, initialization=INITIALIZATION, forms=FORMS)
SAMPLES = tuple(product(*AXES.values()))


def label(n, layout, init, form):
    return f"{n}/{layout}/{init}/{form}"


@cache
def histogram(n):
    counts = [0] * 2048
    state = 0xa2c79f65
    for _ in range(n):
        state ^= (state << 13) & 0xffffffff
        state ^= state >> 17
        state ^= (state << 5) & 0xffffffff
        counts[state >> 21] += 1
    return pack("<2048I", *counts)


def fixture(n, layout, init, form):
    args = n, layout, init, form
    require(type(n) is int and args in SAMPLES, "invalid page mark controls")
    stdin = bytes(48 + axis.index(x) for axis, x in zip(AXES.values(), args, strict=True))
    clear = 3 + 7 * (2048 * 1025 * 4 // 64) if init == "cleared" else 0
    visits = (17 if form == "split" else 15) * n
    # Setup, optional clear, dispatch, visits, jump, readback and output.
    return stdin, histogram(n), 13 + clear + 8 + visits + 1 + 3 + 7 * 2048 + 9


def comparisons():
    pairs = {}
    for i, (name, (first, second)) in enumerate(AXES.items()):
        pairs[name] = [[label(*args), label(*args[:i], second, *args[i + 1:])]
                       for args in SAMPLES if args[i] == first]
    return pairs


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


INPUTS = trial.HERE / "page_marks-inputs.json.gz"
ARCHIVE = trial.HERE / "page_marks.json.gz"
REGISTRATION = "fd7c9ff5a76acfcee14129761cdbcf982e04973e42310ceb12065fa37125c05a"
PIN = "c2d2dc9ac8f164567422fcfc39956606ad05b02e5d6521e8475d77ac92f654af"
STUDY = replace(assembly_clock.study(sys.modules[__name__], INPUTS, ARCHIVE, REGISTRATION, PIN,
                                     candidate=trial_meter.INDEXED, legacy_order=False),
                clients=dict(base=trial.WRITEBACK, plus=trial_meter.INDEXED))


if __name__ == "__main__":
    trial.command_line(STUDY, __doc__)
