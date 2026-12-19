"""Compare integer recurrence lengths and loop overhead at fixed total work."""
from itertools import pairwise, product
from pathlib import Path
from struct import pack
import subprocess
import sys

from . import assembly_clock, benchmark, walk_measure as trial
from collect import require

SOURCE = Path(__file__).with_name("int_units.S")
COMMANDS = (["as", "--64", "int_units.S", "-o", "int_units.o"],
            ["ld", "-static", "--build-id=none", "-o", "int_units", "int_units.o"])
UPDATES = tuple(12 * ((1 << p) + offset) for p, offset in ((18, 1), (19, 5), (21, 11)))
OPERATIONS = ("add", "rol", "lea", "imul")
UNROLLS = (1, 3)
DEPENDENCIES = ("serial", "four")
AXES = (UPDATES, OPERATIONS, UNROLLS, DEPENDENCIES)
SAMPLES = tuple(product(*AXES))
SEEDS = (0xfffffffffffffff1, 0x0123456789abcdef, 0x8aef36cda19753b9, 0x445566778899aabb)


def label(n, op, unroll, dependency):
    return f"{n}/{op}/{unroll}/{dependency}"


def fixture(n, op, unroll, dependency):
    args = n, op, unroll, dependency
    require(type(n) is int and type(unroll) is int and args in SAMPLES, "invalid integer controls")
    raw = bytes(48 + values.index(x) for values, x in zip(AXES, args, strict=True))
    # Both LEA and IMUL compute 5*x modulo 2^64. No iteration depends
    # on the other registers. Evaluate the entire recurrence in closed form.
    values = list(SEEDS)
    chains = 4 if dependency == "four" else 1
    steps = n // chains
    for i in range(chains):
        x = values[i]
        if op == "add":
            x += 19 * steps
        elif op == "rol":
            shift = (7 * steps) % 64
            x = (x << shift) | (x >> (64 - shift))
        else:
            x *= pow(5, steps, 1 << 64)
        values[i] = x % (1 << 64)
    # Dispatch, arithmetic, update counter + compare + branch, jump out, write and exit.
    trips = n // (4 * unroll)
    return raw, pack("<5Q", *values, n), 23 + n + 3 * trips + 1 + 15


def comparisons():
    return dict(dependencies=[[label(n, op, u, d) for d in DEPENDENCIES]
                              for n, op, u in product(UPDATES, OPERATIONS, UNROLLS)],
                multipliers=[[label(n, op, u, d) for op in ("lea", "imul")]
                             for n, u, d in product(UPDATES, UNROLLS, DEPENDENCIES)],
                rotations=[[label(n, op, u, d) for op in ("add", "rol")]
                           for n, u, d in product(UPDATES, UNROLLS, DEPENDENCIES)],
                unrolls=[[label(n, op, u, d) for u in UNROLLS]
                         for n, op, d in product(UPDATES, OPERATIONS, DEPENDENCIES)],
                sizes=[[label(n, op, u, d) for n in pair]
                       for pair, op, u, d in product(pairwise(UPDATES), OPERATIONS, UNROLLS, DEPENDENCIES)])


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


INPUTS = trial.HERE / "int_units-inputs.json.gz"
ARCHIVE = trial.HERE / "int_units.json.gz"
REGISTRATION = "7325e4485d6d39cd26ad84b64bf44f61f7cbe48617806c71ccd8b1a7c09fadc4"
PIN = "b0378ee7386337b03d05839de8af000bab95e553d50a054426c8620fbd984de9"
STUDY = assembly_clock.study(sys.modules[__name__], INPUTS, ARCHIVE, REGISTRATION, PIN, candidate=trial.FEEDBACK)


if __name__ == "__main__":
    trial.command_line(STUDY, __doc__)
