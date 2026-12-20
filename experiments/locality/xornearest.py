"""Find the smallest XOR distance to a generated dictionary for every query.

Read the key width, query count, number of varying low query bits
and nonzero xorshift32 seed. Draw 2**(bits-1) keys, retaining their
low bits. Continue the same stream for the queries. Output the sum
of each minimum distance times its one-based query number, followed
by the number of exact matches.
"""
from functools import lru_cache
from itertools import product

from . import default_model as model, walk_measure as trial
from collect import require


SEED = 0x243F6A88
COUNT = 65536
SIZES = (9, 15, 19)
ORDERS = ("local", "global")
SAMPLES = tuple(product(SIZES, ORDERS))
COMPILERS = ("gcc", "rust")
METHODS = ("trie", "sweep")
COMMANDS = trial.solver_commands("xornearest", METHODS)
BUILDS = tuple(COMMANDS)
INPUTS = model.HERE / "xornearest-inputs.json.gz"
ARCHIVE = model.HERE / "xornearest.json.gz"
REGISTRATION = "5c1b7d9b7862984cdf2a98f62f43b988fd9edec2d55e8b083c1661adcdeb97c6"
PIN = "450ce50db41cf2ba0806852bb61830d960b94ddf5d3bb9429e996fded77bede8"


def solve(bits, count, varying, seed):
    """Search distances in increasing order. Neither submitted method uses this oracle."""
    require(all(type(x) is int for x in (bits, count, varying, seed)) and 2 <= bits <= 19
            and 1 <= count <= COUNT and 0 <= varying <= bits and 0 < seed < 2**32,
            "invalid nearest XOR parameters")

    def draw(width):
        nonlocal seed
        seed ^= (seed << 13) & 0xffffffff
        seed ^= seed >> 17
        seed ^= (seed << 5) & 0xffffffff
        return seed % (1 << width)

    keys = {draw(bits) for _ in range(1 << (bits - 1))}
    total = matches = 0
    for i in range(1, count + 1):
        query = draw(varying)
        distance = 0
        while query ^ distance not in keys:
            distance += 1
        total += i * distance
        matches += distance == 0
    return total, matches


@lru_cache(maxsize=len(SAMPLES), typed=True)
def generate(bits, order):
    require(type(bits) is int and (bits, order) in SAMPLES, "unknown nearest XOR sample")
    varying = 6 if order == "local" else bits
    total, hits = solve(bits, COUNT, varying, SEED)
    return f"{bits} {COUNT} {varying} {SEED}\n".encode(), f"{total} {hits}\n".encode()


def prepare(root):
    samples = ((f"{bits}/{o}", *generate(bits, o)) for bits, o in SAMPLES)
    return trial.prepare(root, ("xornearest.cpp", "xornearest.rs"), COMMANDS, samples,
                         seed=SEED, count=COUNT, local=6)


def labels():
    for build, bits, order in product(BUILDS, SIZES, ORDERS):
        yield f"{build}/{bits}/{order}"


def schedule(cpu):
    return trial.four_build_schedule(cpu, BUILDS, SAMPLES)


def comparisons(timings):
    return trial.solver_comparisons(timings, METHODS, SIZES, ORDERS)


STUDY = trial.Study(INPUTS, ARCHIVE, REGISTRATION, PIN, dict(base=trial.CONTROL, plus=trial.DISPATCH),
                    COMMANDS, prepare, schedule, labels, comparisons, isolated_timer=True)


if __name__ == "__main__":
    trial.command_line(STUDY, __doc__)
