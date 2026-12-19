"""Change loop unrolling at a fixed number of full-width pointer loads."""
from itertools import pairwise, product
from pathlib import Path
from struct import pack
import subprocess
import sys

from . import assembly_clock, benchmark, walk_measure as trial
from collect import require

SOURCE = Path(__file__).with_name("spokes.S")
COMMANDS = (["as", "--64", "spokes.S", "-o", "spokes.o"],
            ["ld", "-static", "--build-id=none", "-Ttext-segment=0x100000000", "-o", "spokes", "spokes.o"])
EXTENTS_KIB = (256, 2048, 16384)
LANES = (1, 3)
VISITS = 786456
UNROLLS = (3, 6, 12, 24)
SHAPES = tuple((u, VISITS // u) for u in UNROLLS)
SAMPLES = tuple((k, w, *s) for k, w, s in product(EXTENTS_KIB, LANES, SHAPES))


def label(extent, lanes, unroll, rounds):
    return f"{extent}/{lanes}/{unroll}x{rounds}"


def fixture(extent, lanes, unroll, rounds):
    args = extent, lanes, unroll, rounds
    require(all(type(x) is int for x in args) and args in SAMPLES, "invalid pointer walk")
    raw = bytes(48 + i for i in (EXTENTS_KIB.index(extent), LANES.index(lanes), UNROLLS.index(unroll)))
    nodes = extent * 16
    offsets = []
    for i in range(3):
        # Advance each active lane by its share of the total visits in ring order.
        position = i * (nodes // 3) + (VISITS // lanes if i < lanes else 0)
        x = position * 0xb56d % nodes
        offsets.append(64 * (((x ^ (x >> 7)) * 0x594d) % nodes))
    setup = 28 + 15 * nodes + 23
    return raw, pack("<3Q", *offsets), setup + (unroll + 2) * rounds + 1 + 16


def comparisons():
    return dict(
        unroll=[[label(k, w, *s) for s in pair] for k, w, pair in product(EXTENTS_KIB, LANES, pairwise(SHAPES))],
        extremes=[[label(k, w, *s) for s in (SHAPES[0], SHAPES[-1])] for k, w in product(EXTENTS_KIB, LANES)],
        lanes=[[label(k, w, *s) for w in LANES] for k, s in product(EXTENTS_KIB, SHAPES)],
        extents=[[label(k, w, *s) for k in pair] for pair, w, s in product(pairwise(EXTENTS_KIB), LANES, SHAPES)],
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


INPUTS = trial.HERE / "spokes-inputs.json.gz"
ARCHIVE = trial.HERE / "spokes.json.gz"
REGISTRATION = "aee9f1ccf30038bdbdccb2dad8c39393d78d736f48437e4bb87d52c0b1f00da7"
PIN = "463927c6429f68f3112820cc95b9ab6e296fb04bdf68a9f7c77ab9bcda7eeb45"
STUDY = assembly_clock.study(sys.modules[__name__], INPUTS, ARCHIVE, REGISTRATION, PIN, candidate=trial.DEPTH)


if __name__ == "__main__":
    trial.command_line(STUDY, __doc__)
