"""Compare bounds-checked and plain walks of the same single-link ring."""
from itertools import pairwise, product
from pathlib import Path
from struct import pack
import subprocess
import sys

from . import assembly_clock, benchmark, walk_measure as trial
from collect import require

SOURCE = Path(__file__).with_name("barriers.S")
COMMANDS = (["as", "--64", "barriers.S", "-o", "barriers.o"],
            ["ld", "-static", "--build-id=none", "-o", "barriers", "barriers.o"])
LINES = 1 << 18
VISITS = 1 << 20
ACTIVE = (64, 512, 4096, 16384, 65536, LINES)
LAYOUTS = ("ordered", "shuffled")
GUARDS = ("plain", "checked")
SAMPLES = tuple(product(ACTIVE, LAYOUTS, GUARDS))


def label(active, layout, guard):
    return f"{active}/{layout}/{guard}"


def fixture(active, layout, guard):
    require(type(active) is int and (active, layout, guard) in SAMPLES, "invalid bounds control")
    raw = bytes((ACTIVE.index(active), LAYOUTS.index(layout), GUARDS.index(guard)))
    rounds = VISITS // active
    # Both maps have period active. The last hop returns to the
    # origin, so only the first link is needed for each checksum.
    checksum = 0
    for i in range(rounds):
        start = i % active
        link = start + 1 if layout == "ordered" else 1664525 * start + 1013904223
        checksum = ((33 * checksum + 8 * (link % active)) ^ (8 * start)) % (1 << 32)
    result = pack("<II", 8 * (rounds % active), checksum)
    body = 5 if guard == "checked" else 3
    instructions = 27 + 10 * LINES + 3 + rounds * (5 + body * (active - 1) + 5) + 1 + 12
    return raw, result, instructions


def comparisons():
    return dict(
        layouts=[[label(n, layout, guard) for layout in LAYOUTS] for n, guard in product(ACTIVE, GUARDS)],
        guards=[[label(n, layout, guard) for guard in GUARDS] for n, layout in product(ACTIVE, LAYOUTS)],
        sizes=[[label(n, layout, guard) for n in pair]
               for pair, layout, guard in product(pairwise(ACTIVE), LAYOUTS, GUARDS)],
        extremes=[[label(n, layout, guard) for n in (ACTIVE[0], ACTIVE[-1])]
                  for layout, guard in product(LAYOUTS, GUARDS)],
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


INPUTS = trial.HERE / "barriers-inputs.json.gz"
ARCHIVE = trial.HERE / "barriers.json.gz"
REGISTRATION = "7c7608a816c053e18b4b4ba893da5a0888e9e18f5fc27879d789e568e3bb1b4c"
PIN = "e7b398b3d6e07932149a8b5bd8b88cf8c92e401cf822225f56b70d5eb9961a6e"
STUDY = assembly_clock.study(sys.modules[__name__], INPUTS, ARCHIVE, REGISTRATION, PIN, candidate=trial.TRAVERSAL)


if __name__ == "__main__":
    trial.command_line(STUDY, __doc__)
