"""Count parcels left over at depots after cancelling arrivals against departures.

Read three ASCII whitespace-separated fields n, order and seed. Both
numbers are unsigned decimal integers, 1 <= n <= 2**21 and 0 <= seed < 2**64.
Start the state at seed. Each draw with bound b first replaces the state
by (6364136223846793005 * state + 1442695040888963407) modulo 2**64, then
returns floor(b * (state >> 32) / 2**32).

Assign stations 0 through n-1 to depots by drawing once per station
with bound ceil(n/5). Then for each parcel i from 0 through n-1 draw
its origin and destination stations in that order, with replacement.
In global order draw from all n stations. In local order both draws
use the length of the aligned block of 2048 stations containing i,
truncated at n, as their bound. Add the block's first station to each.

Sum max(arrivals - departures, 0) across depots after all n parcels.
A parcel within one depot cancels itself. Depots can serve stations
from different blocks, and the total is at most n.
"""
from array import array
from functools import lru_cache
from itertools import product

from . import default_model as model, walk_measure as trial
from collect import require


N = 2_097_152
SIZES = (16384, 131072, 524288, N)
ORDERS = ("global", "local")
SEED = 0x5D1E8A7914C36FB2
MULTIPLIER = 6364136223846793005
INCREMENT = 1442695040888963407
DEPOT_DIVISOR = 5
BLOCK = 2048
SAMPLES = tuple(product(SIZES, ORDERS))
COMPILERS = ("gcc", "rust")
METHODS = ("direct", "station")
COMMANDS = trial.solver_commands("parcelnet", METHODS)
BUILDS = tuple(COMMANDS)
INPUTS = model.HERE / "parcelnet-inputs.json.gz"
ARCHIVE = model.HERE / "parcelnet.json.gz"
REGISTRATION = "85d89845def0564ba06b030f25c78e1f0c531f8a612733cb635b6cc0faa0b8c9"
PIN = None


def stream(n, order, state):
    def draw(bound):
        nonlocal state
        state = (state * MULTIPLIER + INCREMENT) & 0xffffffffffffffff
        return (bound * (state >> 32)) >> 32

    count = (n + DEPOT_DIVISOR - 1) // DEPOT_DIVISOR
    depots = array("I", (draw(count) for _ in range(n)))
    origins, destinations = array("I"), array("I")
    width = BLOCK if order == "local" else n
    for first in range(0, n, width):
        length = min(width, n - first)
        for _ in range(length):
            origins.append(first + draw(length))
            destinations.append(first + draw(length))
    return depots, origins, destinations


def unbalanced(depots, origins, destinations):
    """Every net arrival has one net departure elsewhere. Count both, then halve."""
    departures = array("I", [0]) * (max(depots) + 1)
    arrivals = array("I", [0]) * len(departures)
    for origin, destination in zip(origins, destinations, strict=True):
        departures[depots[origin]] += 1
        arrivals[depots[destination]] += 1
    return sum(abs(a - d) for a, d in zip(arrivals, departures, strict=True)) // 2


def solve(n, order, seed):
    require(type(n) is int and 1 <= n <= N and order in ORDERS
            and type(seed) is int and 0 <= seed < 2**64, "invalid parcel parameters")
    return unbalanced(*stream(n, order, seed))


@lru_cache(maxsize=len(SAMPLES), typed=True)
def generate(n, order):
    require(type(n) is int and (n, order) in SAMPLES, "unknown parcel sample")
    answer = solve(n, order, SEED)
    return f"{n} {order} {SEED}\n".encode(), f"{answer}\n".encode()


def prepare(root):
    samples = ((f"{n}/{order}", *generate(n, order)) for n, order in SAMPLES)
    return trial.prepare(root, ("parcelnet.cpp", "parcelnet.rs"), COMMANDS, samples,
                         seed=SEED, multiplier=MULTIPLIER, increment=INCREMENT,
                         depot_divisor=DEPOT_DIVISOR, block=BLOCK)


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
