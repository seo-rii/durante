"""Match two equally sized groups on a line at minimum total distance.

Read N, the number of possible coordinates and a nonzero xorshift32
seed. Draw N positions for each group in turn. Scale each fresh
32-bit word by the coordinate count and take the upper half of the
product. Print the smallest possible sum of absolute distances.
"""
from functools import lru_cache
from itertools import product

from . import default_model as model, walk_measure as trial
from collect import require


SEED = 0x6C684D31
SIZES = (4096, 32768, 262144)
RANGES = {"narrow": 256, "wide": 1 << 21}
ORDERS = tuple(RANGES)
SAMPLES = tuple(product(SIZES, ORDERS))
COMPILERS = ("gcc", "rust")
METHODS = ("sorted", "histogram")
COMMANDS = trial.solver_commands("linehaul", METHODS)
BUILDS = tuple(COMMANDS)
INPUTS = model.HERE / "linehaul-inputs.json.gz"
ARCHIVE = model.HERE / "linehaul.json.gz"
REGISTRATION = "8a9909181f07fb9360fbbecfe0d40ba4e662400d526d81adf904bdf35ec3b576"
PIN = None


def solve(n, span, seed):
    """Sweep the gaps between occupied positions, keeping repeated events."""
    require(all(type(x) is int for x in (n, span, seed)) and 1 <= n <= 262144
            and 1 <= span <= 1 << 21 and 0 < seed < 2**32, "invalid line matching parameters")
    events = []
    for sign in (1, -1):
        for _ in range(n):
            seed ^= (seed << 13) & 0xffffffff
            seed ^= seed >> 17
            seed ^= (seed << 5) & 0xffffffff
            events.append(((seed * span) >> 32, sign))
    events.sort()
    # At least abs(balance) pairs must cross this gap. Matching in
    # coordinate order attains that bound simultaneously at every gap.
    previous = balance = total = 0
    for position, change in events:
        total += abs(balance) * (position - previous)
        balance += change
        previous = position
    return total


@lru_cache(maxsize=len(SAMPLES), typed=True)
def generate(n, order):
    require(type(n) is int and (n, order) in SAMPLES, "unknown line matching sample")
    span = RANGES[order]
    return f"{n} {span} {SEED}\n".encode(), f"{solve(n, span, SEED)}\n".encode()


def prepare(root):
    samples = ((f"{n}/{order}", *generate(n, order)) for n, order in SAMPLES)
    return trial.prepare(root, ("linehaul.cpp", "linehaul.rs"), COMMANDS, samples,
                         seed=SEED, ranges=RANGES)


def labels():
    for build, n, order in product(BUILDS, SIZES, ORDERS):
        yield f"{build}/{n}/{order}"


def schedule(cpu):
    return trial.four_build_schedule(cpu, BUILDS, SAMPLES)


def comparisons(timings):
    return trial.solver_comparisons(timings, METHODS, SIZES, ORDERS)


STUDY = trial.Study(INPUTS, ARCHIVE, REGISTRATION, PIN, dict(base=trial.CONTROL, plus=trial.DISPATCH),
                    COMMANDS, prepare, schedule, labels, comparisons, isolated_timer=True)


if __name__ == "__main__":
    trial.command_line(STUDY, __doc__)
