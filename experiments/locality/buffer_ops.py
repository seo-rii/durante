"""Compare the cost of read and write calls at equal byte and instruction counts."""
from itertools import pairwise, product
from pathlib import Path
import subprocess
import sys

from . import assembly_clock, benchmark, walk_measure as trial
from collect import require

SOURCE = Path(__file__).with_name("buffer_ops.S")
COMMANDS = (["as", "--64", "buffer_ops.S", "-o", "buffer_ops.o"],
            ["ld", "-static", "--build-id=none", "-o", "buffer_ops", "buffer_ops.o"])
BLOCK = 4096
SIZES = (BLOCK, 4 * BLOCK, 12 * BLOCK)
DIRECTIONS = ("read", "write")
CHUNKS = (1, 256)
SAMPLES = tuple(product(SIZES, DIRECTIONS, CHUNKS))


def label(n, direction, chunk):
    return f"{n}/{direction}/{chunk}"


def fixture(n, direction, chunk):
    require(type(n) is int and type(chunk) is int and (n, direction, chunk) in SAMPLES,
            "invalid buffer controls")
    header = f"{SIZES.index(n)}{DIRECTIONS.index(direction)}{CHUNKS.index(chunk)}\n".encode("ascii")
    data = bytes((i ^ (i >> 8)) & 255 for i in range(n))
    # Both loops cost seven instructions per successful call. The input
    # header is one fixed read in the 23-instruction setup.
    count = 23 + 7 * (n // chunk + n // BLOCK) + 3 + 3
    return header.ljust(BLOCK, b"\0") + data, data, count


def comparisons():
    return dict(chunks=[[label(n, d, c) for c in CHUNKS] for n, d in product(SIZES, DIRECTIONS)],
                directions=[[label(n, d, c) for d in DIRECTIONS] for n, c in product(SIZES, CHUNKS)],
                sizes=[[label(n, d, c) for n in pair]
                       for pair, d, c in product(pairwise(SIZES), DIRECTIONS, CHUNKS)])


def prepare(root):
    source = SOURCE.read_bytes()
    (root / SOURCE.name).write_bytes(source)
    for command in COMMANDS:
        subprocess.run(command, cwd=root, check=True)
    binary = root / SOURCE.stem
    samples, cases = {}, {}
    for n, direction, chunk in SAMPLES:
        name = label(n, direction, chunk)
        raw, expected, instructions = fixture(n, direction, chunk)
        digest = benchmark.sha(expected)
        reads, writes = n // chunk, n // BLOCK
        if direction == "write":
            reads, writes = writes, reads
        samples[name] = dict(stdin=benchmark.sha(raw), stdout=digest, size=len(raw), instructions=instructions,
                             reads=1 + reads, writes=writes)
        cases[name] = benchmark.Case(binary, raw, digest, instructions)
    plan = dict(source=benchmark.sha(source), binary=benchmark.sha(binary.read_bytes()),
                commands=list(COMMANDS), samples=samples, comparisons=comparisons())
    return plan, cases


INPUTS = trial.HERE / "buffer_ops-inputs.json.gz"
ARCHIVE = trial.HERE / "buffer_ops.json.gz"
REGISTRATION = "3dfcd76871a2ef7187499181577416673052e42c5e5a19d2b22259ff1c38c0a9"
PIN = "1d73ba0d58b4e27a013e5ca5d07ceda146efc1d9ce0248fa2dc9c8de8b106a37"
STUDY = assembly_clock.study(sys.modules[__name__], INPUTS, ARCHIVE, REGISTRATION, PIN, candidate=trial.ROTATION)


if __name__ == "__main__":
    trial.command_line(STUDY, __doc__)
