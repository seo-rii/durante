"""Measure a SIMD reload after two narrow stores or one whole store."""
from itertools import product
from pathlib import Path
from struct import pack
import subprocess

from . import benchmark
from collect import require

SOURCE = Path(__file__).with_name("forwarding.S")
COMMANDS = (["as", "--64", "forwarding.S", "-o", "forwarding.o"],
            ["ld", "-static", "--build-id=none", "-o", "forwarding", "forwarding.o"])
STORAGE = ("stack", "array")
DISTANCES = ("immediate", "spaced")
SHAPES = ("split", "whole")
TARGETS = ("separate", "reload")
AXES = dict(storage=STORAGE, distances=DISTANCES, shapes=SHAPES, targets=TARGETS)
SAMPLES = tuple(product(*AXES.values()))
ITERATIONS = 1 << 20


def label(storage, distance, shape, target):
    return f"{storage}/{distance}/{shape}/{target}"


def fixture(storage, distance, shape, target):
    args = storage, distance, shape, target
    require(args in SAMPLES, "invalid forwarding input")
    raw = bytes(48 + options.index(v) for options, v in zip(AXES.values(), args, strict=True))

    # Each iteration advances both lanes before writing them. The separate
    # control reads the unmodified seed while the reload sees the progression.
    n = ITERATIONS
    lanes = ((400001, 127), (700003, 131))
    last = [start + n * delta for start, delta in lanes]
    steps = n * (n + 1) // 2 if target == "reload" else 0
    total = [start * n + steps * delta for start, delta in lanes]
    independent = [k * n for k in (5, 8, 11, 14)]
    result = pack("<8Q", *last, *total, *independent)
    # Dispatch, core loop, final readback and jump, output and exit.
    return raw, result, 27 + n * 15 + 2 + 16


def comparisons():
    """Pair each sample once per axis, keeping the other three selectors fixed."""
    pairs = {}
    for i, (key, (a, b)) in enumerate(AXES.items()):
        pairs[key] = [[label(*args), label(*args[:i], b, *args[i+1:])] for args in SAMPLES if args[i] == a]
    return pairs


def prepare(root):
    source = SOURCE.read_bytes()
    (root / SOURCE.name).write_bytes(source)
    for command in COMMANDS:
        subprocess.run(command, cwd=root, check=True)
    binary = root / "forwarding"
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
