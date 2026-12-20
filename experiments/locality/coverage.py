"""Count slots in [0, horizon) covered by at least k half-open intervals.

Read n, horizon, k, clustered or uniform, and a nonzero xorshift64* seed.
Advance the state with right 12, left 25 and right 27. Multiply by the
constant below modulo 2**64 for the output word only. Scale its high
32 bits into the first ceil(horizon / 4) slots or the whole horizon.
The length is one plus bits 27..31. Clip the end at the horizon.
"""
from functools import lru_cache
from itertools import product

from . import default_model as model, walk_measure as trial
from collect import require


N = 131_072
SIZES = (8192, 32768, 131072, 1048576)
ORDERS = ("clustered", "uniform")
SEED = 0xD792085B4F13BE67
MULTIPLIER = 2685821657736338717
SAMPLES = tuple(product(SIZES, ORDERS))
COMPILERS = ("gcc", "rust")
METHODS = ("dense", "sweep")
COMMANDS = trial.solver_commands("coverage", METHODS)
BUILDS = tuple(COMMANDS)
INPUTS = model.HERE / "coverage-inputs.json.gz"
ARCHIVE = model.HERE / "coverage.json.gz"
REGISTRATION = "b3fb667aa05e1bf23e4f5ebd02d9ed1a3ed888baf2a2eab7f227fc8ee44e10eb"
PIN = None


def intervals(n, horizon, mode, state):
    mask = (1 << 64) - 1
    span = horizon if mode == "uniform" else (horizon + 3) // 4
    for _ in range(n):
        state ^= state >> 12
        state ^= (state << 25) & mask
        state ^= state >> 27
        word = state * MULTIPLIER & mask
        start = ((word >> 32) * span) >> 32
        length = 1 + ((word >> 27) & 31)
        yield start, min(start + length, horizon)


def solve(n, horizon, k, mode, seed):
    """Visit each covered slot directly. Each interval takes at most 32 updates."""
    require(all(type(x) is int for x in (n, horizon, k, seed)) and 1 <= k <= n <= N
            and 1 <= horizon <= SIZES[-1] and mode in ORDERS and 0 < seed < 2**64,
            "invalid coverage parameters")
    hits = [0] * horizon
    for start, end in intervals(n, horizon, mode, seed):
        for t in range(start, end):
            hits[t] += 1
    return sum(count >= k for count in hits)


@lru_cache(maxsize=len(SAMPLES), typed=True)
def generate(horizon, mode):
    require(type(horizon) is int and (horizon, mode) in SAMPLES, "unknown coverage sample")
    # Round the expected uniform depth before clipping, using mean length 33/2.
    k = (33 * N + horizon) // (2 * horizon)
    answer = solve(N, horizon, k, mode, SEED)
    return f"{N} {horizon} {k} {mode} {SEED}\n".encode(), f"{answer}\n".encode()


def prepare(root):
    samples = ((f"{h}/{o}", *generate(h, o)) for h, o in SAMPLES)
    return trial.prepare(root, ("coverage.cpp", "coverage.rs"), COMMANDS, samples,
                         count=N, seed=SEED, multiplier=MULTIPLIER)


def labels():
    for build, horizon, mode in product(BUILDS, SIZES, ORDERS):
        yield f"{build}/{horizon}/{mode}"


def schedule(cpu):
    return trial.four_build_schedule(cpu, BUILDS, SAMPLES)


def comparisons(timings):
    return trial.solver_comparisons(timings, METHODS, SIZES, ORDERS)


STUDY = trial.Study(INPUTS, ARCHIVE, REGISTRATION, PIN, dict(base=trial.CONTROL, plus=trial.DISPATCH),
                    COMMANDS, prepare, schedule, labels, comparisons, isolated_timer=True)


if __name__ == "__main__":
    trial.command_line(STUDY, __doc__)
