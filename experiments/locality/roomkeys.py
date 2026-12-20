"""Issue room keys and return the least recently used key when the ring is full.

Read N, capacity, window and a nonzero xorshift32 seed. The ring starts
empty. Make N requests for rooms numbered 1 through N. For each request
draw x with shifts left 13, right 17, left 5. Use width N if the low
three bits are zero, otherwise window. The room number is one plus
floor((x >> 3) * width / 2**29).

Each request makes its key the most recently used. Issue a key whenever
it is absent, including the first request for a room. Print the number
of issues and the sum over issues of the one-based request number times
the room number.
"""
from collections import OrderedDict
from functools import lru_cache
from itertools import product

from . import default_model as model, walk_measure as trial
from collect import require


SEED = 0x7296D4B3
SIZES = (4096, 65536, 524288)
ORDERS = ("local", "global")
SAMPLES = tuple(product(SIZES, ORDERS))
COMPILERS = ("gcc", "rust")
METHODS = ("list", "queue")
COMMANDS = trial.solver_commands("roomkeys", METHODS)
BUILDS = tuple(COMMANDS)
INPUTS = model.HERE / "roomkeys-inputs.json.gz"
ARCHIVE = model.HERE / "roomkeys.json.gz"
REGISTRATION = "08f9e2c75895102147ea8ad2140909ddbd0272d25beb482487961b97e0755ef8"
PIN = None


def solve(n, capacity, window, seed):
    """Keep live keys in order of last use, without per-room arrays or past requests."""
    require(all(type(x) is int for x in (n, capacity, window, seed)) and 1 <= n <= 524288
            and 1 <= capacity <= n and 1 <= window <= n and 0 < seed < 2**32,
            "invalid room key parameters")
    ring = OrderedDict()
    issues = weighted = 0
    for i in range(1, n + 1):
        seed ^= (seed << 13) & 0xffffffff
        seed ^= seed >> 17
        seed ^= (seed << 5) & 0xffffffff
        width = window if seed & 7 else n
        room = 1 + ((seed >> 3) * width >> 29)
        if room in ring:
            ring.move_to_end(room)
        else:
            if len(ring) == capacity:
                ring.popitem(last=False)
            ring[room] = None
            issues += 1
            weighted += i * room
    return issues, weighted


@lru_cache(maxsize=len(SAMPLES), typed=True)
def generate(n, order):
    require(type(n) is int and (n, order) in SAMPLES, "unknown room key sample")
    capacity = n // 16
    window = 64 if order == "local" else n
    result = solve(n, capacity, window, SEED)
    return f"{n} {capacity} {window} {SEED}\n".encode(), b"%d %d\n" % result


def prepare(root):
    samples = ((f"{n}/{o}", *generate(n, o)) for n, o in SAMPLES)
    return trial.prepare(root, ("roomkeys.cpp", "roomkeys.rs"), COMMANDS, samples,
                         seed=SEED, local=64, capacity_divisor=16)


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
