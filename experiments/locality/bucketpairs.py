"""Count unordered pairs of requests that land in the same bucket.

Read three ASCII whitespace-separated fields n, order and seed. The
numbers are unsigned decimal integers with 1 <= n <= 2**21 and
0 <= seed < 2**64. Starting at the seed, for each draw with bound b
replace the state by (6364136223846793005 * state + 1442695040888963407)
modulo 2**64 and return floor(b * (state >> 32) / 2**32).

Draw each key's bucket in key order from 0 to n-1 with bound max(1, n//8).
Then draw n request keys with replacement. For global order draw from
all n keys. For local order each request i draws from the aligned block
of 1024 keys that contains i, truncating the final block at n. Use the
block length as the bound and add the first key of the block.

Count each i < j whose request keys have equal buckets, including equal
keys and matches across blocks. The result is at most n * (n-1) // 2 < 2**41.
"""
from array import array
from functools import lru_cache
from itertools import product

from . import default_model as model, walk_measure as trial
from collect import require


N = 2_097_152
SIZES = (16384, 131072, 524288, N)
ORDERS = ("global", "local")
SEED = 0x91CB4671A50DFE23
MULTIPLIER = 6364136223846793005
INCREMENT = 1442695040888963407
BUCKET_DIVISOR = 8
BLOCK = 1024
SAMPLES = tuple(product(SIZES, ORDERS))
COMPILERS = ("gcc", "rust")
METHODS = ("direct", "aggregated")
COMMANDS = trial.solver_commands("bucketpairs", METHODS)
BUILDS = tuple(COMMANDS)
INPUTS = model.HERE / "bucketpairs-inputs.json.gz"
ARCHIVE = model.HERE / "bucketpairs.json.gz"
REGISTRATION = "fd2ca522af653ad182d5d340e52b3e895585e5cbc7547f465a4bf0af1b0fbc98"
PIN = None


def stream(n, order, state):
    def draw(bound):
        nonlocal state
        state = (state * MULTIPLIER + INCREMENT) & 0xffffffffffffffff
        return (bound * (state >> 32)) >> 32

    count = max(1, n // BUCKET_DIVISOR)
    buckets = array("I", (draw(count) for _ in range(n)))
    requests = array("I")
    width = BLOCK if order == "local" else n
    for first in range(0, n, width):
        length = min(width, n - first)
        requests.extend(first + draw(length) for _ in range(length))
    return buckets, requests


def count_pairs(buckets, requests):
    """Credit a new request once for each earlier request in its bucket."""
    seen = array("I", [0]) * (max(buckets) + 1)
    pairs = 0
    for key in requests:
        bucket = buckets[key]
        pairs += seen[bucket]
        seen[bucket] += 1
    return pairs


def solve(n, order, seed):
    require(type(n) is int and 1 <= n <= N and order in ORDERS
            and type(seed) is int and 0 <= seed < 2**64, "invalid bucket pair parameters")
    return count_pairs(*stream(n, order, seed))


@lru_cache(maxsize=len(SAMPLES), typed=True)
def generate(n, order):
    require(type(n) is int and (n, order) in SAMPLES, "unknown bucket pair sample")
    answer = solve(n, order, SEED)
    return f"{n} {order} {SEED}\n".encode(), f"{answer}\n".encode()


def prepare(root):
    samples = ((f"{n}/{order}", *generate(n, order)) for n, order in SAMPLES)
    return trial.prepare(root, ("bucketpairs.cpp", "bucketpairs.rs"), COMMANDS, samples,
                         seed=SEED, multiplier=MULTIPLIER, increment=INCREMENT,
                         bucket_divisor=BUCKET_DIVISOR, block=BLOCK)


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
