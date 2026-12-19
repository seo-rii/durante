"""Vary the number of pages touched by two equivalent indexed update loops."""
from collections import Counter
from functools import cache
from itertools import pairwise, product
from pathlib import Path
from struct import pack
import subprocess
import sys

from . import assembly_clock, benchmark, walk_measure as trial
from collect import require

SOURCE = Path(__file__).with_name("scatter.S")
COMMANDS = (["as", "--64", "scatter.S", "-o", "scatter.o"],
            ["ld", "-static", "--build-id=none", "-o", "scatter", "scatter.o"])
PAGES = (16, 64, 128, 512, 2048, 16384)
UPDATES = (65536, 262144)
FORMS = ("indexed", "pointer")
AXES = (PAGES, UPDATES, FORMS)
SAMPLES = tuple(product(*AXES))
SEED = 0x6D2B79F5


def label(pages, n, form):
    return f"{pages}/{n}/{form}"


@cache
def histogram(pages, n):
    """Map high bits to a strided page and ten more bits to a word on that page."""
    counts = Counter()
    state = SEED
    for _ in range(n):
        state ^= (state << 13) & 0xffffffff
        state ^= state >> 17
        state ^= (state << 5) & 0xffffffff
        page = (state * pages >> 32) * (16384 // pages)
        word = 1024 * page + ((state >> 8) & 1023)
        counts[word] += 1
    total = sum(i * c for i, c in counts.items())
    pairs = sum(c * (c - 1) // 2 for c in counts.values())
    return state, counts[word], total, pairs


def fixture(pages, n, form):
    args = pages, n, form
    require(type(pages) is int and type(n) is int and args in SAMPLES, "invalid scatter controls")
    raw = bytes(48 + axis.index(x) for axis, x in zip(AXES, args, strict=True))
    # Setup, loop, jump to common exit, then write and exit.
    return raw, pack("<IIQQ", *histogram(pages, n)), 24 + 21 * n + 1 + 18


def comparisons():
    return dict(footprints=[[label(k, n, f) for k in pair] for pair, n, f in product(pairwise(PAGES), UPDATES, FORMS)],
                sizes=[[label(k, n, f) for n in UPDATES] for k, f in product(PAGES, FORMS)],
                forms=[[label(k, n, f) for f in FORMS] for k, n in product(PAGES, UPDATES)])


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


INPUTS = trial.HERE / "scatter-inputs.json.gz"
ARCHIVE = trial.HERE / "scatter.json.gz"
REGISTRATION = "a3d34997aee4d2838d67de38599230f76fe19c337afd5643a65464fe094959e7"
PIN = "15f8b97fde1bf01c2fdbc74b89606d5e50c669cc44bfe740d8c23102ad7b5bcb"
STUDY = assembly_clock.study(sys.modules[__name__], INPUTS, ARCHIVE, REGISTRATION, PIN, candidate=trial.TRAFFIC)


if __name__ == "__main__":
    trial.command_line(STUDY, __doc__)
