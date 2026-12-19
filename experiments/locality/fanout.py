"""Hold a base pointer or reload it before the same independent reads."""
from itertools import pairwise, product
from pathlib import Path
from struct import pack
import subprocess

from . import benchmark
from collect import require

SOURCE = Path(__file__).with_name("fanout.S")
COMMANDS = (["as", "--64", "fanout.S", "-o", "fanout.o"],
            ["ld", "-static", "--build-id=none", "-o", "fanout", "fanout.o"])
WIDTHS = (1, 2, 4)
SIZES = (4, 1024)
STRIDES = (1, 73)
BASES = ("held", "loaded")
ITERATIONS = (1 << 21) + 17
SAMPLES = tuple(product(WIDTHS, SIZES, STRIDES, BASES))


def label(width, kib, stride, base):
    return f"{width}/{kib}/{stride}/{base}"


def fixture(width, kib, stride, base):
    require(all(type(k) is int for k in (width, kib, stride)) and (width, kib, stride, base) in SAMPLES,
            "invalid pointer controls")
    raw = bytes((48 + WIDTHS.index(width), 48 + SIZES.index(kib),
                 48 + STRIDES.index(stride), 48 + BASES.index(base)))
    # Each odd step visits every word of the power-of-two range once
    # per period. The final partial period distinguishes the strides.
    words = 128 * kib
    rounds, rest = divmod(ITERATIONS, words)
    first = rounds * words * (words + 1) // 2 + sum((i * stride) % words + 1 for i in range(rest))
    sums = [first + i * 8 * ITERATIONS if i < width else 0 for i in range(4)]
    # Include the padding initialization, indirect jump to a loop,
    # unconditional jump out and final write and exit.
    setup = 28 + 4 * (words + 24) + 8
    instructions = setup + (5 + 2 * width) * ITERATIONS + 1 + 14
    return raw, pack("<4Q", *sums), instructions


def comparisons():
    return dict(bases=[[label(w, n, s, b) for b in BASES] for w, n, s in product(WIDTHS, SIZES, STRIDES)],
                widths=[[label(w, n, s, b) for w in pair]
                        for pair, n, s, b in product(pairwise(WIDTHS), SIZES, STRIDES, BASES)],
                sizes=[[label(w, n, s, b) for n in SIZES] for w, s, b in product(WIDTHS, STRIDES, BASES)],
                strides=[[label(w, n, s, b) for s in STRIDES] for w, n, b in product(WIDTHS, SIZES, BASES)])


def prepare(root):
    """Bind all treatments to one ELF and the exact bytes of each query and response."""
    source = SOURCE.read_bytes()
    (root / SOURCE.name).write_bytes(source)
    for command in COMMANDS:
        subprocess.run(command, cwd=root, check=True)
    binary = root / "fanout"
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
