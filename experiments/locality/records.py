"""Count winning streaks by comparing two records on demand or caching the comparison."""
from array import array
from functools import lru_cache
from itertools import pairwise, product
import re

from . import default_model as model, walk_measure as trial
from collect import require


SEED = 0x9726E483
QUERIES = 4194304
SIZES = (32768, 262144, 2097152)
ORDERS = ("ordered", "shuffled")
SAMPLES = tuple(product(SIZES, ORDERS))
COMPILERS = ("gcc", "rust")
METHODS = ("direct", "cached")
BUILDS = tuple(f"{c}-{m}" for c, m in product(COMPILERS, METHODS))
INPUTS = model.HERE / "records-inputs.json.gz"
ARCHIVE = model.HERE / "records.json.gz"
REGISTRATION = "ce65c0848c5f44f530d653eddb1bbbfbe68c3b2f9877d31ac84bd6995710a5d2"
PIN = "988b86acf8272be9b1eb1f7ba84a915131052cb84b6e00d3fe985070877dbe00"


@lru_cache(maxsize=3)
def winners(n, seed):
    """Advance the generator by two draws at a time and return one flag for each player."""
    a, b, mod = 1664525, 1013904223, 2**32
    step, offset = a * a % mod, (a + 1) * b % mod
    scores, mentors = array("I"), array("I")
    state = seed
    for i in range(n):
        scores.append((8 * i // n) * 65536 + (a * state + b) % mod // 65536)
        state = (step * state + offset) % mod
        mentors.append(state * n // mod)
    return bytes(x > scores[m] for x, m in zip(scores, mentors, strict=True))


def streaks(n, laps, seed, shuffled):
    """Place each outcome in its inverse query slot and count runs in the entire sequence."""
    require(type(n) is int and 1 <= n <= 2097152 and n.bit_count() == 1
            and type(laps) is int and 1 <= laps <= QUERIES // n
            and type(seed) is int and 0 <= seed < 2**32
            and type(shuffled) is int and shuffled in (0, 1), "invalid record parameters")
    flags = winners(n, seed)
    if shuffled:
        inverse = pow(2654435761, -1, n)
        order = bytearray(n)
        for player, won in enumerate(flags):
            # Invert i XOR (i >> 7) in at most 21 bits.
            x = (player - seed) * inverse % n
            order[x ^ (x >> 7) ^ (x >> 14)] = won
        flags = order
    results = flags * laps
    runs = results.count(b"\0\1") + results[0]
    longest = max((m.end() - m.start() for m in re.finditer(b"\1+", results)), default=0)
    return runs, longest


def generate(n, order):
    require(type(n) is int and (n, order) in SAMPLES, "unknown record sample")
    laps, shuffled = QUERIES // n, ORDERS.index(order)
    runs, longest = streaks(n, laps, SEED, shuffled)
    return f"{n} {laps} {SEED} {shuffled}\n".encode("ascii"), f"{runs} {longest}\n".encode("ascii")


def command(build):
    compiler, method = build.split("-")
    if compiler == "rust":
        return ["rustc", "--edition", "2024", "-O", "-Dwarnings",
                *(["--cfg", "cached"] if method == "cached" else []), "records.rs"]
    return ["g++", "-std=c++20", "-O2", "-static", "-Wall", "-Wextra", "-Werror",
            *(["-DCACHED"] if method == "cached" else []), "records.cpp"]


COMMANDS = {b: command(b) for b in BUILDS}


def prepare(root):
    samples = ((f"{n}/{o}", *generate(n, o)) for n, o in SAMPLES)
    return trial.prepare(root, ("records.cpp", "records.rs"), COMMANDS, samples, queries=QUERIES, seed=SEED)


def labels():
    for build, n, order in product(BUILDS, SIZES, ORDERS):
        yield f"{build}/{n}/{order}"


def schedule(cpu):
    return trial.four_build_schedule(cpu, BUILDS, SAMPLES)


def comparisons(timings):
    def methods(compilers):
        pairs = ((f"{c}-direct/{n}/{o}", f"{c}-cached/{n}/{o}") for c, n, o in product(compilers, SIZES, ORDERS))
        return trial.contrasts(timings, pairs, choices=True)

    orders = ((f"{b}/{n}/ordered", f"{b}/{n}/shuffled") for b, n in product(BUILDS, SIZES))
    sizes = ((f"{b}/{n}/{o}", f"{b}/{m}/{o}") for b, (n, m), o in product(BUILDS, pairwise(SIZES), ORDERS))
    return dict(methods=methods(COMPILERS), by_compiler={c: methods([c]) for c in COMPILERS},
                orders=trial.contrasts(timings, orders), sizes=trial.contrasts(timings, sizes))


STUDY = trial.Study(INPUTS, ARCHIVE, REGISTRATION, PIN, dict(base=trial.CONTROL, plus=trial.OVERLAP),
                    COMMANDS, prepare, schedule, labels, comparisons, isolated_timer=True)


if __name__ == "__main__":
    trial.command_line(STUDY, __doc__)
