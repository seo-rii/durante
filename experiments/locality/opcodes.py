"""Compare direct and indirect dispatch on matched accumulator programs."""
from functools import lru_cache
from itertools import product
from random import Random

from . import default_model as model, walk_measure as trial
from collect import require


LENGTH = 32768
INITIAL = 0x89abcdef
SEED = 0x265fe13a
SIZES = (32768, 524288, 3145728)
ORDERS = ("repeating", "shuffled")
SAMPLES = tuple(product(SIZES, ORDERS))
COMPILERS = ("gcc", "rust")
METHODS = ("switch", "table")
BUILDS = tuple(f"{c}-{m}" for c, m in product(COMPILERS, METHODS))
INPUTS = model.HERE / "opcodes-inputs.json.gz"
ARCHIVE = model.HERE / "opcodes.json.gz"
REGISTRATION = "c45a907086ad2922a85a65fc4aae38952efb527aa0499e75319628a9699437cb"
PIN = "9d767a6a3f5c92a277e728bd1a114b84c07a8290d4309648e119159983f23621"


def answer(repeats, initial, tape):
    """Apply each instruction with unbounded integers, truncating after each step."""
    require(type(repeats) is int and 1 <= repeats <= 96 and type(initial) is int and 0 <= initial < 2**32
            and type(tape) is bytes and 1 <= len(tape) <= LENGTH and all(48 <= c <= 55 for c in tape),
            "invalid accumulator program")
    x = initial
    for _ in range(repeats):
        for c in tape:
            if c == 48:
                x += 0x9e3779b9
            elif c == 49:
                x ^= 0xa5a5a5a5
            elif c == 50:
                x *= 33
            elif c == 51:
                x = (x << 7) | (x >> 25)
            elif c == 52:
                x -= 0x6d2b79f5
            elif c == 53:
                x = ~x
            elif c == 54:
                x ^= x >> 16
            else:
                x = int.from_bytes(x.to_bytes(4, "big"), "little")
            x &= 0xffffffff
    return x


@lru_cache(maxsize=len(SAMPLES), typed=True)
def generate(n, order):
    require(type(n) is int and (n, order) in SAMPLES, "unknown opcode sample")
    code = bytearray(b"01234567" * (LENGTH // 8))
    if order == "shuffled":
        Random(SEED).shuffle(code)
    repeats = n // LENGTH
    tape = bytes(code)
    result = answer(repeats, INITIAL, tape)
    return f"{repeats} {INITIAL} ".encode("ascii") + tape + b"\n", f"{result}\n".encode("ascii")


COMMANDS = trial.solver_commands("opcodes", METHODS)


def prepare(root):
    samples = ((f"{n}/{o}", *generate(n, o)) for n, o in SAMPLES)
    return trial.prepare(root, ("opcodes.cpp", "opcodes.rs"), COMMANDS, samples,
                         length=LENGTH, initial=INITIAL, seed=SEED)


def labels():
    for build, n, order in product(BUILDS, SIZES, ORDERS):
        yield f"{build}/{n}/{order}"


def schedule(cpu):
    return trial.four_build_schedule(cpu, BUILDS, SAMPLES)


def comparisons(timings):
    return trial.solver_comparisons(timings, METHODS, SIZES, ORDERS)


STUDY = trial.Study(INPUTS, ARCHIVE, REGISTRATION, PIN, dict(base=trial.CONTROL, plus=trial.BRANCHES),
                    COMMANDS, prepare, schedule, labels, comparisons, isolated_timer=True)


if __name__ == "__main__":
    trial.command_line(STUDY, __doc__)
