"""Compare first writes to fresh memory with repeated writes in one ELF."""
from itertools import product
from pathlib import Path
from struct import pack
import subprocess

from . import benchmark
from collect import require

SOURCE = Path(__file__).with_name("sweeps.S")
COMMANDS = (["as", "--64", "sweeps.S", "-o", "sweeps.o"],
            ["ld", "-static", "--build-id=none", "-o", "sweeps", "sweeps.o"])
SIZES = (1, 4)
WIDTHS = (8, 128)
LAYOUTS = ("repeat", "disjoint")
WORK = ("alone", "extra")
PASSES = 8
MULTIPLIES = 1 << 23
SAMPLES = tuple(product(SIZES, WIDTHS, LAYOUTS, WORK))


def label(mib, width, layout, work):
    return f"{mib}/{width}/{layout}/{work}"


def fixture(mib, width, layout, work):
    require(type(mib) is int and type(width) is int and (mib, width, layout, work) in SAMPLES,
            "invalid memory sweep")
    raw = bytes((SIZES.index(mib), WIDTHS.index(width), LAYOUTS.index(layout), WORK.index(work)))
    edges = [i if layout == "disjoint" else PASSES for i in range(1, PASSES + 1) for _ in range(2)]
    extra = work == "extra"
    result = pack("<17Q", *edges, pow(1664525, MULTIPLIES, 1 << 64) if extra else 1)
    # Six setup instructions and four at the bottom of every pass.
    # The scalar loop also jumps over the unrolled loop and its alignment.
    loops = (mib << 20) // width
    inner = 4 * loops + 1 if width == 8 else 11 * loops
    writes = PASSES * (6 + inner + 4)
    compute = 3 + (1 + 3 * MULTIPLIES if extra else 0)
    finish = 4 + 8 * PASSES + 10
    return raw, result, 16 + writes + compute + finish


def comparisons():
    return dict(layouts=[[label(n, w, where, tail) for where in LAYOUTS]
                         for n, w, tail in product(SIZES, WIDTHS, WORK)],
                compute=[[label(n, w, where, tail) for tail in WORK]
                         for n, w, where in product(SIZES, WIDTHS, LAYOUTS)])


def prepare(root):
    """Assemble once in a private build directory and bind all input and output bytes."""
    source = SOURCE.read_bytes()
    (root / SOURCE.name).write_bytes(source)
    for command in COMMANDS:
        subprocess.run(command, cwd=root, check=True)
    binary = root / "sweeps"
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
