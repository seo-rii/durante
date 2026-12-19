"""Count balanced substrings by a stack of counts or jumps over balanced suffixes."""
from functools import lru_cache
from itertools import product
from random import Random

from . import default_model as model, walk_measure as trial
from collect import require


SEED = 0x9834C72D
SIZES = (4094, 65534, 1048574)
ORDERS = ("chain", "split")
SAMPLES = tuple(product(SIZES, ORDERS))
COMPILERS = ("gcc", "rust")
METHODS = ("stack", "jump")
BUILDS = tuple(f"{c}-{m}" for c, m in product(COMPILERS, METHODS))
INPUTS = model.HERE / "brackets-inputs.json.gz"
ARCHIVE = model.HERE / "brackets.json.gz"
REGISTRATION = "94d60887e64b3d8e453f39cc328e5267933d3697b600eab2cd1d0f8a97238da1"
PIN = "853a0822917cb9741e76ec97f1547114e3ea7b8501908dd41de651ce6f257a2d"


def count(text):
    """Count earlier visits to the current balance since the last lower balance."""
    require(type(text) is bytes and 1 <= len(text) <= 1048576 and not text.strip(b"()"),
            "expected 1 to 1048576 parentheses")
    visits = {0: 1}
    level = total = 0
    for token in text:
        if token == ord("("):
            level += 1
            visits[level] = 1
        else:
            del visits[level]
            level -= 1
            previous = visits.get(level, 0)
            total += previous
            visits[level] = previous + 1
    return total


@lru_cache(maxsize=len(SAMPLES), typed=True)
def generate(n, order):
    require(type(n) is int and (n, order) in SAMPLES, "unknown brackets sample")
    internal = (n - 2) // 4
    if order == "chain":
        text = b"(" * internal + b"()" + b"())" * internal
    else:
        rng = Random(SEED)
        pending = [internal]
        output = bytearray()
        while pending:
            size = pending.pop()
            if size == -1:
                output.append(ord(")"))
            elif size == 0:
                output.extend(b"()")
            else:
                output.append(ord("("))
                left = rng.randrange(size)
                # Close the parent after both child subtrees.
                pending.extend((-1, size - 1 - left, left))
        text = bytes(output)
    return text + b"\n", f"{count(text)}\n".encode("ascii")


COMMANDS = trial.solver_commands("brackets", METHODS)


def prepare(root):
    samples = ((f"{n}/{o}", *generate(n, o)) for n, o in SAMPLES)
    return trial.prepare(root, ("brackets.cpp", "brackets.rs"), COMMANDS, samples, seed=SEED)


def labels():
    for build, n, order in product(BUILDS, SIZES, ORDERS):
        yield f"{build}/{n}/{order}"


def schedule(cpu):
    return trial.four_build_schedule(cpu, BUILDS, SAMPLES)


def comparisons(timings):
    return trial.solver_comparisons(timings, METHODS, SIZES, ORDERS)


STUDY = trial.Study(INPUTS, ARCHIVE, REGISTRATION, PIN, dict(base=trial.CONTROL, plus=trial.WRITEBACK),
                    COMMANDS, prepare, schedule, labels, comparisons, isolated_timer=True)


if __name__ == "__main__":
    trial.command_line(STUDY, __doc__)
