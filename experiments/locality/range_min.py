"""Static range minima by sparse table or segment tree, with fixed and reordered queries."""
from array import array
from collections import deque
from itertools import pairwise, product
from random import Random
import sys

from . import default_model as model, walk_measure as trial
from collect import require


SEED = 0x93280F47
SIZES = (16381, 131072, 524287)
QUERIES = 250000
LENGTHS = ("short", "long")
ORDERS = ("ordered", "shuffled")
COMPILERS = ("gcc", "rust")
METHODS = ("sparse", "segment")
BUILDS = tuple(f"{c}-{m}" for c, m in product(COMPILERS, METHODS))
SAMPLES = tuple(product(SIZES, LENGTHS, ORDERS))
INPUTS = model.HERE / "range_min-inputs.json.gz"
ARCHIVE = model.HERE / "range_min.json.gz"
REGISTRATION = "495a99402bf21a7c915ee5d9078991e1891ad065049893ba52c4d6df67d2ac2d"
PIN = "94b0e478bc414317a4fb6d9eff1c911a81918ca2210d55aa0e2cfd20185d3fb3"


def window_minima(values, width):
    """Independent linear scan for all queries of the same width."""
    active = deque()
    for i, x in enumerate(values):
        if active and active[0] <= i - width:
            active.popleft()
        while active and values[active[-1]] >= x:
            active.pop()
        active.append(i)
        if i + 1 >= width:
            yield values[active[0]]


def generate(n, length, order):
    require((n, length, order) in SAMPLES, "unknown range minimum sample")
    width = 31 if length == "short" else n // 8 + 13
    rng = Random(SEED ^ n)
    values = [rng.getrandbits(32) for _ in range(n)]
    minima = list(window_minima(values, width))
    # Reuse the same draws across lengths, scaled to the available
    # windows. Include both endpoints even on the largest array.
    starts = [0, n - width]
    starts.extend(rng.getrandbits(32) * len(minima) >> 32 for _ in range(QUERIES - 2))
    if order == "ordered":
        starts.sort()
    words = array("I", [n, QUERIES])
    words.extend(values)
    result = 14695981039346656037
    for left in starts:
        words.append(left)
        words.append(left + width)
        result = (result ^ minima[left]) * 1099511628211 % (1 << 64)
    require(words.itemsize == 4, "requires 32-bit unsigned words")
    if sys.byteorder != "little":
        words.byteswap()
    return words.tobytes(), f"{result}\n".encode()


def command(build):
    compiler, method = build.split("-")
    if compiler == "rust":
        return ["rustc", "--edition", "2024", "-O", "-Dwarnings",
                *(["--cfg", "segment"] if method == "segment" else []), "range_min.rs"]
    return ["g++", "-std=c++20", "-O2", "-static", "-Wall", "-Wextra", "-Werror",
            *(["-DSEGMENT"] if method == "segment" else []), "range_min.cpp"]


COMMANDS = {b: command(b) for b in BUILDS}


def prepare(root):
    samples = ((f"{n}/{length}/{o}", *generate(n, length, o)) for n, length, o in SAMPLES)
    return trial.prepare(root, ("range_min.cpp", "range_min.rs"), COMMANDS, samples, seed=SEED, queries=QUERIES)


def labels():
    for build in BUILDS:
        for n, length, order in SAMPLES:
            yield f"{build}/{n}/{length}/{order}"


def schedule(cpu):
    return trial.four_build_schedule(cpu, BUILDS, SAMPLES)


def comparisons(timings):
    def methods(compilers):
        pairs = ((f"{c}-sparse/{n}/{length}/{o}", f"{c}-segment/{n}/{length}/{o}")
                 for c in compilers for n, length, o in SAMPLES)
        return trial.contrasts(timings, pairs, choices=True)

    def orders(builds):
        pairs = ((f"{b}/{n}/{length}/ordered", f"{b}/{n}/{length}/shuffled")
                 for b, n, length in product(builds, SIZES, LENGTHS))
        return trial.contrasts(timings, pairs)

    lengths = ((f"{b}/{n}/short/{o}", f"{b}/{n}/long/{o}") for b, n, o in product(BUILDS, SIZES, ORDERS))
    sizes = ((f"{b}/{n}/{length}/{o}", f"{b}/{m}/{length}/{o}")
             for b, (n, m), length, o in product(BUILDS, pairwise(SIZES), LENGTHS, ORDERS))
    return dict(methods=methods(COMPILERS), by_compiler={c: methods([c]) for c in COMPILERS},
                orders=orders(BUILDS), by_build={b: orders([b]) for b in BUILDS},
                lengths=trial.contrasts(timings, lengths), sizes=trial.contrasts(timings, sizes))


STUDY = trial.Study(INPUTS, ARCHIVE, REGISTRATION, PIN, dict(base=trial.CONTROL, plus=trial.BALANCED),
                    COMMANDS, prepare, schedule, labels, comparisons)


if __name__ == "__main__":
    trial.command_line(STUDY, __doc__)
