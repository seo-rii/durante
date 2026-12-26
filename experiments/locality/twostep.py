"""Sum squared displacements after two steps through a functional graph.

Read the ASCII whitespace-separated fields n, order and seed. The numbers
are unsigned decimal integers, 1 <= n <= 2**21 and 0 <= seed < 2**64.
For each draw with bound b, starting at the seed, replace the state by
(6364136223846793005 * state + 1442695040888963407) modulo 2**64 and
return floor(b * (state >> 32) / 2**32).

Draw one successor for each vertex, in order from 0 to n-1. In global
order draw from all n vertices. In local order draw within the vertex's
aligned block of 1024 vertices, truncating the final block at n. Use the
size of the block as the bound and add its first vertex to the draw.

Next draw n starting vertices with replacement from all n vertices in
both orders. Sum (x - successor[successor[x]])**2 over these starts x.
The result is at most n * (n-1)**2 < 2**63.
"""
from array import array
from functools import lru_cache
from itertools import product

from . import default_model as model, walk_measure as trial
from collect import require


N = 2_097_152
SIZES = (16384, 131072, 524288, N)
ORDERS = ("global", "local")
SEED = 0xEA4D6F2C71B38A05
MULTIPLIER = 6364136223846793005
INCREMENT = 1442695040888963407
BLOCK = 1024
SAMPLES = tuple(product(SIZES, ORDERS))
COMPILERS = ("gcc", "rust")
METHODS = ("direct", "table")
COMMANDS = trial.solver_commands("twostep", METHODS)
BUILDS = tuple(COMMANDS)
INPUTS = model.HERE / "twostep-inputs.json.gz"
ARCHIVE = model.HERE / "twostep.json.gz"
REGISTRATION = "38e101537d1eb92922177335188c30bc109a479c5ec2bb7d087eb24f89b9f3e0"
PIN = None


def stream(n, order, state):
    width = BLOCK if order == "local" else n
    successors, starts = array("I"), array("I")
    for first in range(0, n, width):
        count = min(width, n - first)
        for _ in range(count):
            state = (state * MULTIPLIER + INCREMENT) & 0xffffffffffffffff
            successors.append(first + ((count * (state >> 32)) >> 32))
    for _ in range(n):
        state = (state * MULTIPLIER + INCREMENT) & 0xffffffffffffffff
        starts.append((n * (state >> 32)) >> 32)
    return successors, starts


def squared_displacement(successors, starts):
    """Count visits first and weight the distance for each distinct start."""
    counts = array("I", [0]) * len(successors)
    for start in starts:
        counts[start] += 1
    return sum(count * (start - successors[successors[start]])**2
               for start, count in enumerate(counts) if count)


def solve(n, order, seed):
    require(type(n) is int and 1 <= n <= N and order in ORDERS
            and type(seed) is int and 0 <= seed < 2**64, "invalid two-step parameters")
    return squared_displacement(*stream(n, order, seed))


@lru_cache(maxsize=len(SAMPLES), typed=True)
def generate(n, order):
    require(type(n) is int and (n, order) in SAMPLES, "unknown two-step sample")
    answer = solve(n, order, SEED)
    return f"{n} {order} {SEED}\n".encode(), f"{answer}\n".encode()


def prepare(root):
    samples = ((f"{n}/{order}", *generate(n, order)) for n, order in SAMPLES)
    return trial.prepare(root, ("twostep.cpp", "twostep.rs"), COMMANDS, samples,
                         seed=SEED, multiplier=MULTIPLIER, increment=INCREMENT, block=BLOCK)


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
