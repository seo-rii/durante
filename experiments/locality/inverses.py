"""Compute prime-field reciprocals one by one or with a single product inversion."""
from functools import lru_cache
from itertools import product

from . import default_model as model, walk_measure as trial
from collect import require


PRIME = 754974721
SEED = 5
SIZES = (2048, 32768, 196608)
ORDERS = ("small", "scattered")
SAMPLES = tuple(product(SIZES, ORDERS))
COMPILERS = ("gcc", "rust")
METHODS = ("single", "batch")
BUILDS = tuple(f"{c}-{m}" for c, m in product(COMPILERS, METHODS))
INPUTS = model.HERE / "inverses-inputs.json.gz"
ARCHIVE = model.HERE / "inverses.json.gz"
REGISTRATION = "401ac20e8387aa5407ec8b67309917a975f03237fccb3b2c6854c9d0dec4e775"
PIN = "a46ab7f07886826b85f5da04b9920611bd52c45413e706820b7dd6c640ac53d5"


@lru_cache(maxsize=len(SAMPLES), typed=True)
def answers(n, mode, seed):
    """Fermat's little theorem gives each reciprocal independently, including the zero convention."""
    require(all(type(x) is int for x in (n, mode, seed)) and 1 <= n <= 196608 and mode in (0, 1)
            and 0 <= seed < 2**32, "invalid inverse count, mode or seed")
    total = weighted = 0
    for i in range(1, n + 1):
        seed = (1664525 * seed + 1013904223) % 2**32
        x = 1 + (seed // 32) % 4 if mode == 0 else 1 + seed % (PRIME - 1)
        if seed % 32 == 0:
            x = 0
        y = pow(x, PRIME - 2, PRIME)
        total += y
        weighted += i * y
    return total, weighted


def generate(n, order):
    require(type(n) is int and (n, order) in SAMPLES, "unknown inverse sample")
    mode = ORDERS.index(order)
    total, weighted = answers(n, mode, SEED)
    return f"{n} {mode} {SEED}\n".encode("ascii"), f"{total} {weighted}\n".encode("ascii")


COMMANDS = trial.solver_commands("inverses", METHODS)


def prepare(root):
    samples = ((f"{n}/{o}", *generate(n, o)) for n, o in SAMPLES)
    return trial.prepare(root, ("inverses.cpp", "inverses.rs"), COMMANDS, samples, prime=PRIME, seed=SEED)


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
