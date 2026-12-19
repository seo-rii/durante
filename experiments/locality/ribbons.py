"""Contrast conditional branches and conditional moves in an equal-work LCS row."""
from itertools import pairwise, product
from pathlib import Path
from struct import pack
import subprocess
import sys

from . import assembly_clock, benchmark, walk_measure as trial
from collect import require

SOURCE = Path(__file__).with_name("ribbons.S")
COMMANDS = (["as", "--64", "ribbons.S", "-o", "ribbons.o"],
            ["ld", "-static", "--build-id=none", "-o", "ribbons", "ribbons.o"])
SIZES = (256, 768, 1536)
RATES = ("low", "half")
PATTERNS = ("regular", "random")
UPDATES = ("branch", "select")
SAMPLES = tuple(product(SIZES, RATES, PATTERNS, UPDATES))


def label(n, rate, pattern, update):
    return f"{n}/{rate}/{pattern}/{update}"


def shuffle(n, alphabet, seed):
    word = bytearray(i % alphabet for i in range(n))
    x = seed
    for i in range(n - 1, 0, -1):
        x ^= (x << 13) & 0xffffffff
        x ^= x >> 17
        x ^= (x << 5) & 0xffffffff
        j = x % (i + 1)
        word[i], word[j] = word[j], word[i]
    return bytes(word)


def expected(a, b):
    # Each set bit marks a column where the prefix LCS increases by one.
    masks = [0] * 256
    for i, c in enumerate(b):
        masks[c] |= 1 << i
    bits = total = 0
    for c in a:
        x = bits | masks[c]
        bits = x & ~(x - ((bits << 1) | 1))
        total += bits.bit_count()
    return pack("<II", bits.bit_count(), total)


def fixture(n, rate, pattern, update):
    require(type(n) is int and (n, rate, pattern, update) in SAMPLES, "invalid row control")
    if pattern == "random":
        alphabet = 2 if rate == "half" else 8
        a = shuffle(n, alphabet, 0x9e3779b9)
        b = shuffle(n, alphabet, 0x243f6a88)
    elif rate == "half":
        a, b = bytes((0, 1)) * (n // 2), bytes((1, 0)) * (n // 2)
    else:
        a, b = bytes(n), bytes([1]) * n
    raw = pack("<BH", UPDATES.index(update), n) + a + b
    return raw, expected(a, b), 38 + 8 * n + 11 * n * n


def comparisons():
    return dict(
        updates=[[label(n, r, p, u) for u in UPDATES] for n, r, p in product(SIZES, RATES, PATTERNS)],
        patterns=[[label(n, r, p, u) for p in PATTERNS] for n, r, u in product(SIZES, RATES, UPDATES)],
        rates=[[label(n, r, p, u) for r in RATES] for n, p, u in product(SIZES, PATTERNS, UPDATES)],
        sizes=[[label(n, r, p, u) for n in pair]
               for pair, r, p, u in product(pairwise(SIZES), RATES, PATTERNS, UPDATES)],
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
        raw, expected_output, instructions = fixture(*args)
        digest = benchmark.sha(expected_output)
        samples[name] = dict(stdin=benchmark.sha(raw), stdout=digest, size=len(raw), instructions=instructions)
        cases[name] = benchmark.Case(binary, raw, digest, instructions)
    plan = dict(source=benchmark.sha(source), binary=benchmark.sha(binary.read_bytes()),
                commands=list(COMMANDS), samples=samples, comparisons=comparisons())
    return plan, cases


INPUTS = trial.HERE / "ribbons-inputs.json.gz"
ARCHIVE = trial.HERE / "ribbons.json.gz"
REGISTRATION = "aa75dba95a7236c55fe2f8b518379e9a982155cbae0413f2712682b6f54f8ac7"
PIN = "60c1503052ccf913eab50018cca89592ce158566265db21f8680a56859fb6392"
STUDY = assembly_clock.study(sys.modules[__name__], INPUTS, ARCHIVE, REGISTRATION, PIN, candidate=trial.RESIDENT)


if __name__ == "__main__":
    trial.command_line(STUDY, __doc__)
