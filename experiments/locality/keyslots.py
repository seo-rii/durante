"""Sum distances between equal keys, preserving the trace while moving the counters.

Read the request count, number of slots, number of active keys, odd
multiplier and xorshift32 seed. For each request advance the generator
by left 13, right 17 and left 5. Mask the high 19 bits by active - 1.
The slot index is that key times the multiplier modulo the table size.
Print the sum of i - j over pairs j < i with the same logical key.
"""
from functools import lru_cache
from itertools import product

from . import default_model as model, walk_measure as trial
from collect import require

SEED = 0x3AF17D69
N = 1_048_576
SLOTS = 524_288
SIZES = (256, 4096, 32768, 131072, SLOTS)
MULTIPLIERS = {"dense": 1, "spread": 2_654_435_761}
ORDERS = tuple(MULTIPLIERS)
SAMPLES = tuple(product(SIZES, ORDERS))
COMPILERS = ("gcc", "rust")
METHODS = ("packed", "split")
COMMANDS = trial.solver_commands("keyslots", METHODS)
BUILDS = tuple(COMMANDS)
INPUTS = model.HERE / "keyslots-inputs.json.gz"
ARCHIVE = model.HERE / "keyslots.json.gz"
REGISTRATION = "6b360544b56d3395a114363f236b3012172695caf7fe69b822581b5ddbcbedab"
PIN = None


@lru_cache(maxsize=len(SIZES))
def _logical_sum(n, active, state):
    """The j-th occurrence, counting from zero, has coefficient 2j - (frequency - 1)."""
    count = [0] * active
    positions = [0] * active
    weighted = 0
    for i in range(1, n + 1):
        state ^= (state << 13) & 0xffffffff
        state ^= state >> 17
        state ^= (state << 5) & 0xffffffff
        key = (state >> 13) & (active - 1)
        weighted += count[key] * i
        positions[key] += i
        count[key] += 1
    return 2 * weighted - sum((c - 1) * p for c, p in zip(count, positions, strict=True))


def solve(n, slots, active, multiplier, seed):
    """An odd multiplier permutes the slots. The oracle never visits their physical layout."""
    require(all(type(x) is int for x in (n, slots, active, multiplier, seed)) and 1 <= n <= N
            and 1 <= active <= slots <= SLOTS and active.bit_count() == 1 and slots.bit_count() == 1
            and 0 < multiplier < 2**32 and multiplier % 2 == 1 and 0 < seed < 2**32, "invalid key slots")
    return _logical_sum(n, active, seed)


def generate(active, order):
    require(type(active) is int and (active, order) in SAMPLES, "unknown key slot sample")
    multiplier = MULTIPLIERS[order]
    total = solve(N, SLOTS, active, multiplier, SEED)
    return f"{N} {SLOTS} {active} {multiplier:010d} {SEED}\n".encode(), f"{total}\n".encode()


def prepare(root):
    samples = ((f"{a}/{o}", *generate(a, o)) for a, o in SAMPLES)
    return trial.prepare(root, ("keyslots.cpp", "keyslots.rs"), COMMANDS, samples,
                         seed=SEED, count=N, slots=SLOTS, multipliers=MULTIPLIERS)


def labels():
    for build, active, order in product(BUILDS, SIZES, ORDERS):
        yield f"{build}/{active}/{order}"


def schedule(cpu):
    return trial.four_build_schedule(cpu, BUILDS, SAMPLES)


def comparisons(timings):
    return trial.solver_comparisons(timings, METHODS, SIZES, ORDERS)


STUDY = trial.Study(INPUTS, ARCHIVE, REGISTRATION, PIN, dict(base=trial.CONTROL, plus=trial.DISPATCH),
                    COMMANDS, prepare, schedule, labels, comparisons, isolated_timer=True)


if __name__ == "__main__":
    trial.command_line(STUDY, __doc__)
