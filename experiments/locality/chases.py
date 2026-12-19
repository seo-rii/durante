"""Interleave independent walks over a single ring at fixed load and instruction counts."""
from itertools import pairwise, product
from pathlib import Path
from struct import pack
import subprocess
import sys

from . import assembly_clock, benchmark, walk_measure as trial
from collect import require

SOURCE = Path(__file__).with_name("chases.S")
COMMANDS = (["as", "--64", "chases.S", "-o", "chases.o"],
            ["ld", "-static", "--build-id=none", "-o", "chases", "chases.o"])
EXTENTS_KIB = (32, 256, 2048, 16384)
VISITS = (262144, 786432)
# The four treatments each spend eight loads per loop across these lanes.
SHAPES = ((1, 8), (2, 4), (4, 2), (8, 1))
SAMPLES = tuple((k, n, *shape) for k, n, shape in product(EXTENTS_KIB, VISITS, SHAPES))


def label(extent, visits, lanes, depth):
    return f"{extent}/{visits}/{lanes}x{depth}"


def fixture(extent, visits, lanes, depth):
    args = extent, visits, lanes, depth
    require(all(type(x) is int for x in args) and args in SAMPLES, "invalid chase controls")
    raw = bytes(48 + i for i in (EXTENTS_KIB.index(extent), VISITS.index(visits), SHAPES.index((lanes, depth))))
    nodes = extent * 16
    # Each line's byte offset appears visits / nodes times. Active
    # endpoints permute the active starts. Inactive starts stay put.
    total = visits * (nodes - 1) * 32
    seeds = 0
    for i in range(0, nodes, nodes // 8):
        u = (i * 0x4453) % nodes
        seeds += 64 * (((u ^ (u >> 5)) * 0x345B) % nodes)
    # Eight seed saves, eight loads per loop and one jump to finish.
    setup = 26 + 15 * nodes + 2 * 8 + 14
    return raw, pack("<QQ", total, seeds), setup + 18 * (visits // 8) + 1 + 22


def comparisons():
    return dict(
        extents=[[label(k, n, *s) for k in pair] for pair, n, s in product(pairwise(EXTENTS_KIB), VISITS, SHAPES)],
        visits=[[label(k, n, *s) for n in VISITS] for k, s in product(EXTENTS_KIB, SHAPES)],
        lanes=[[label(k, n, *s) for s in pair] for k, n, pair in product(EXTENTS_KIB, VISITS, pairwise(SHAPES))],
        serial=[[label(k, n, *s) for s in (SHAPES[0], SHAPES[-1])] for k, n in product(EXTENTS_KIB, VISITS)],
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


INPUTS = trial.HERE / "chases-inputs.json.gz"
ARCHIVE = trial.HERE / "chases.json.gz"
REGISTRATION = "7b4ac02a2d2711dac1cd26fd430cb9b8ef8da6565e9530ab360877b6fcdd5616"
PIN = "d00ff421afe8e195365274ec8307b7eefdb2827a83911d1dab1cf0b22ea5266d"
STUDY = assembly_clock.study(sys.modules[__name__], INPUTS, ARCHIVE, REGISTRATION, PIN, candidate=trial.OVERLAP)


if __name__ == "__main__":
    trial.command_line(STUDY, __doc__)
