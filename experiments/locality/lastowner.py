"""Sum the last event position for each owner, weighted by its one-based ID.

Read three ASCII whitespace-separated fields n, order and seed. The
numbers are unsigned decimal integers, 1 <= n <= 2**21 and 0 <= seed < 2**64.
Before each draw replace the state by 6364136223846793005 times the
state plus 1442695040888963407 modulo 2**64, starting at the seed.
For bound b return floor(b * (state >> 32) / 2**32).

Draw owners for keys 0..n-1 with bound max(1, n//8), then draw n keys
with replacement. Uniform events use bound n. Popular events use bound
max(1, n//256) except at positions 16, 32, ... where the bound is n.

An owner's last position is zero if absent. Sum (owner+1) * position
over all owners. With m owners the sum is at most n*m*(m+1)/2 < 2**57.
"""
from array import array
from functools import lru_cache
from itertools import product

from . import default_model as model, walk_measure as trial
from collect import require


N = 2_097_152
SIZES = (16384, 131072, 524288, N)
ORDERS = ("uniform", "popular")
SEED = 0xBC8927DE41F605A3
MULTIPLIER = 6364136223846793005
INCREMENT = 1442695040888963407
OWNER_DIVISOR = 8
POPULAR_DIVISOR = 256
PERIOD = 16
SAMPLES = tuple(product(SIZES, ORDERS))
COMPILERS = ("gcc", "rust")
METHODS = ("direct", "staged")
COMMANDS = trial.solver_commands("lastowner", METHODS)
BUILDS = tuple(COMMANDS)
INPUTS = model.HERE / "lastowner-inputs.json.gz"
ARCHIVE = model.HERE / "lastowner.json.gz"
REGISTRATION = "91c0559fafb3453d59e853377137ef30b6d1f6043f2a34751d4c30a7b6735cf4"
PIN = None


def stream(n, order, state):
    count = max(1, n // OWNER_DIVISOR)
    popular = max(1, n // POPULAR_DIVISOR)
    owners, events = array("I"), array("I")
    for _ in range(n):
        state = (state * MULTIPLIER + INCREMENT) & 0xffffffffffffffff
        owners.append((count * (state >> 32)) >> 32)
    for position in range(1, n + 1):
        state = (state * MULTIPLIER + INCREMENT) & 0xffffffffffffffff
        bound = popular if order == "popular" and position % PERIOD else n
        events.append((bound * (state >> 32)) >> 32)
    return owners, events


def weighted_last(owners, events):
    """The first visit to an owner in reverse order fixes its contribution."""
    seen = bytearray(len(owners))
    total = 0
    for i in range(len(events) - 1, -1, -1):
        owner = owners[events[i]]
        if not seen[owner]:
            seen[owner] = 1
            total += (owner + 1) * (i + 1)
    return total


def solve(n, order, seed):
    require(type(n) is int and 1 <= n <= N and order in ORDERS
            and type(seed) is int and 0 <= seed < 2**64, "invalid last owner parameters")
    return weighted_last(*stream(n, order, seed))


@lru_cache(maxsize=len(SAMPLES), typed=True)
def generate(n, order):
    require(type(n) is int and (n, order) in SAMPLES, "unknown last owner sample")
    answer = solve(n, order, SEED)
    return f"{n} {order} {SEED}\n".encode(), f"{answer}\n".encode()


def prepare(root):
    samples = ((f"{n}/{order}", *generate(n, order)) for n, order in SAMPLES)
    return trial.prepare(root, ("lastowner.cpp", "lastowner.rs"), COMMANDS, samples,
                         seed=SEED, multiplier=MULTIPLIER, increment=INCREMENT,
                         owner_divisor=OWNER_DIVISOR, popular_divisor=POPULAR_DIVISOR, period=PERIOD)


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
