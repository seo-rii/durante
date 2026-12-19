"""Compare scalar and packed SSE2 divides and square roots with matched multiplies."""
from itertools import product
from math import isqrt
from pathlib import Path
from struct import pack
import subprocess

from . import benchmark
from collect import require

SOURCE = Path(__file__).with_name("fp_units.S")
COMMANDS = (["as", "--64", "fp_units.S", "-o", "fp_units.o"],
            ["ld", "-static", "--build-id=none", "-o", "fp_units", "fp_units.o"])
FORMATS = ("ss", "sd", "ps", "pd")
FAMILIES = ("div", "sqrt")
DEPENDENCIES = ("serial", "four")
OPERATIONS = ("mul", "special")
AXES = (FORMATS, FAMILIES, DEPENDENCIES, OPERATIONS)
SAMPLES = tuple(product(*AXES))
ITERATIONS = (1 << 20) + 1


def label(fmt, family, dependency, operation):
    return f"{fmt}/{family}/{dependency}/{operation}"


def rounded(n, d, unit):
    """Round (n/d) in integer units of 2^-23 or 2^-52 to the nearest even significand."""
    require(unit * d <= n < 8 * unit * d, "outside normal control range")
    step = 1 if n < 2 * unit * d else 2 if n < 4 * unit * d else 4
    k, rem = divmod(n, step * d)
    if 2 * rem > step * d or (2 * rem == step * d and k % 2):
        k += 1
    return k * step


def update(x, bias, unit, family, operation):
    """Round after each instruction, including the operation before the addition."""
    if operation == "mul":
        value = rounded(10 * x if family == "div" else 9 * x, 16, unit)
    elif family == "div":
        value = rounded(8 * x, 13, unit)
    else:
        # Square the midpoint between consecutive representable roots.
        step = 1 if x < 4 * unit else 2
        k = isqrt(x * unit) // step
        diff = 4 * x * unit - ((2 * k + 1) * step) ** 2
        if diff > 0 or (diff == 0 and k % 2):
            k += 1
        value = k * step
    return rounded(value + bias, 1, unit)


def final_lane(x, bias, unit, family, operation, copies):
    """Skip identical pairs of iterations only after observing exact state repetition."""
    for _ in range(min(128, ITERATIONS // 2)):
        previous = x
        for addend in (bias, bias + unit // 2):
            for _ in range(copies):
                x = update(x, addend, unit, family, operation)
        if x == previous:
            break
    else:
        raise ValueError("no exact two-step cycle")
    if ITERATIONS % 2:
        for _ in range(copies):
            x = update(x, bias, unit, family, operation)
    return x


def fixture(fmt, family, dependency, operation):
    args = fmt, family, dependency, operation
    require(args in SAMPLES, "invalid floating-point controls")
    raw = bytes(48 + options.index(v) for options, v in zip(AXES, args, strict=True))
    single = fmt.endswith("s")
    lanes, unit = (4, 1 << 23) if single else (2, 1 << 52)
    values = []
    for reg in range(4):
        copies = 1 if dependency == "four" else 4 if reg == 0 else 0
        for lane in range(lanes):
            x = (36 + 4 * reg + lane) * (unit // 16)
            if copies and (lane == 0 or fmt.startswith("p")):
                bias = (18, 19, 21, 23)[lane] * (unit // 16)
                x = final_lane(x, bias, unit, family, operation, copies)
            values.append(x / unit)
    checksum = ITERATIONS * (ITERATIONS + 1) // 2
    answer = pack("<16fQ" if single else "<8dQ", *values, checksum)
    # Input, dispatch and setup, 12 instructions per trip, jump out, write and exit.
    return raw, answer, 31 + ITERATIONS * 12 + 1 + 15


def comparisons():
    pairs = {}
    # The high format bit selects width, the low bit precision.
    for key, i, stride in (("widths", 0, 2), ("precision", 0, 1), ("families", 1, 1),
                           ("dependencies", 2, 1), ("operations", 3, 1)):
        pairs[key] = []
        for args in SAMPLES:
            k = AXES[i].index(args[i])
            if not k & stride:
                other = args[:i] + (AXES[i][k + stride],) + args[i + 1:]
                pairs[key].append([label(*args), label(*other)])
    return pairs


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
