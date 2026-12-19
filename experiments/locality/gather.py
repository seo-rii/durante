"""Vary target spread, visit order and branch outcomes for the same indirect read."""
from functools import cache
from itertools import pairwise, product
from pathlib import Path
from struct import pack
import subprocess
import sys

from . import assembly_clock, benchmark, walk_measure as trial
from collect import require

SOURCE = Path(__file__).with_name("gather.S")
COMMANDS = (["as", "--64", "gather.S", "-o", "gather.o"],
            ["ld", "-static", "--build-id=none", "-o", "gather", "gather.o"])
KEYS = 32768
EXTENTS_KIB = (128, 2048, 16384)
SCANS = (16, 64)
ORDERS = ("ordered", "shuffled")
OUTCOMES = ("constant", "mixed")
AXES = (EXTENTS_KIB, SCANS, ORDERS, OUTCOMES)
SAMPLES = tuple(product(*AXES))


def label(extent, scans, order, outcome):
    return f"{extent}/{scans}/{order}/{outcome}"


@cache
def split(extent, order, outcome):
    """Partition key sums in one pass, without constructing or loading a target table."""
    stride = extent * 256 // KEYS
    state = 0xC001D00D
    fingerprint = above = total = hits = 0
    for i in range(KEYS):
        j = i
        if order == "shuffled":
            v = (i * 0x4453) % KEYS
            j = ((v ^ (v >> 7)) * 0x345B) % KEYS
        word = j * stride + ((j * 0x9E3779B9 >> 16) % stride)
        fingerprint += i * word
        total += word
        state ^= (state << 13) & 0xffffffff
        state ^= state >> 17
        state ^= (state << 5) & 0xffffffff
        if outcome == "mixed" and state >> 31:
            above += word
            hits += 1
    return fingerprint, total - above, above, KEYS - hits, hits


def fixture(extent, scans, order, outcome):
    args = extent, scans, order, outcome
    require(type(extent) is int and type(scans) is int and args in SAMPLES, "invalid gather controls")
    raw = bytes(48 + values.index(item) for values, item in zip(AXES, args, strict=True))
    fingerprint, *counts = split(extent, order, outcome)
    expected = pack("<QQQII", fingerprint, *(x * scans for x in counts))
    # One 64-byte store group per line, one setup loop and two equal-length branch arms.
    setup = 27 + 7 * ((16 << 20) // 64) + 3 + 32 * KEYS + 4
    return raw, expected, setup + (4 + 9 * KEYS) * scans + 15


def comparisons():
    result = {}
    for i, name in enumerate(("extents", "scans", "orders", "outcomes")):
        result[name] = []
        for left, right in pairwise(AXES[i]):
            for args in SAMPLES:
                if args[i] == left:
                    other = args[:i] + (right,) + args[i + 1:]
                    result[name].append([label(*args), label(*other)])
    return result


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


INPUTS = trial.HERE / "gather-inputs.json.gz"
ARCHIVE = trial.HERE / "gather.json.gz"
REGISTRATION = "380efcf8c805fb468a0d53d41ad1766f11699150aca5591c188ab12125e27ea0"
PIN = "317cdc66e26433b3b3fd21ec7cc720b8351f68841be50548a6278b63a044c573"
STUDY = assembly_clock.study(sys.modules[__name__], INPUTS, ARCHIVE, REGISTRATION, PIN, candidate=trial.FOOTPRINT)


if __name__ == "__main__":
    trial.command_line(STUDY, __doc__)
