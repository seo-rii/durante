"""Vary dependent loads per back edge while preserving the sequence of reads."""
from array import array
from itertools import product
from random import Random
import sys

from . import default_model as model, walk_measure as trial
from collect import require


SEED = 0x6138CD79
SIZES = (6144, 65536, 524288)
HOPS = 12600056
LAYOUTS = ("linear", "random", "near-first", "far-first")
FACTORS = (1, 2, 8, 28)
BUILDS = tuple(f"u{u}" for u in FACTORS)
SAMPLES = tuple(product(SIZES, LAYOUTS))
INPUTS = model.HERE / "unroll-inputs.json.gz"
ARCHIVE = model.HERE / "unroll.json.gz"
REGISTRATION = "10f89f2ccb3c7e2e67894165719d56253640a4fdf58dc1ffd14ee1ce6f73f6e8"
PIN = "b021f038a7d464ed59b58a7a9cfbaeb1cf2fcecefeb43ccef62b6494096fb835"


def generate(n, layout):
    """Relabel one ring and obtain the final vertex from its cyclic position."""
    require((n, layout) in SAMPLES, "unknown unroll sample")
    rng = Random(SEED ^ n)
    if layout in ("linear", "random"):
        order = list(range(n))
        if layout == "random":
            rng.shuffle(order)
    else:
        low, high = list(range(n // 4)), list(range(n // 4, n // 2))
        rng.shuffle(low)
        rng.shuffle(high)
        pairs = [p for group in zip(low, high, strict=True) for p in group]
        require(all(abs(p - pairs[i - 1]) >= 9 for i, p in enumerate(pairs)), "short interpair jump")
        order = [v for p in pairs for v in (2 * p, 2 * p + 1)]
    phase = int(layout == "far-first")
    words = array("I", [n, order[phase], HOPS]) + array("I", [0]) * n
    for i, v in enumerate(order):
        words[3 + order[i - 1]] = v
    result = order[(phase + HOPS) % n]
    require(words.itemsize == 4, "requires 32-bit unsigned words")
    if sys.byteorder != "little":
        words.byteswap()
    return words.tobytes(), f"{result}\n".encode()


COMMANDS = {f"u{u}": ["g++", "-std=c++20", "-O2", "-static", "-Wall", "-Wextra", "-Werror",
                      f"-DUNROLL_COUNT={u}", "unroll.cpp"] for u in FACTORS}


def prepare(root):
    samples = ((f"{n}/{layout}", *generate(n, layout)) for n, layout in SAMPLES)
    return trial.prepare(root, ("unroll.cpp",), COMMANDS, samples, hops=HOPS, seed=SEED, factors=list(FACTORS))


def labels():
    for build in BUILDS:
        for n, layout in SAMPLES:
            yield f"{build}/{n}/{layout}"


def schedule(cpu):
    return trial.four_build_schedule(cpu, BUILDS, SAMPLES)


def comparisons(timings):
    def methods(builds, layouts=LAYOUTS):
        pairs = ((f"u1/{n}/{layout}", f"{b}/{n}/{layout}") for b, n, layout in product(builds, SIZES, layouts))
        return trial.contrasts(timings, pairs, choices=True)

    def orders(builds, a, b):
        pairs = ((f"{build}/{n}/{a}", f"{build}/{n}/{b}") for build, n in product(builds, SIZES))
        return trial.contrasts(timings, pairs)

    return dict(methods=methods(BUILDS[1:]), by_unroll={b: methods([b]) for b in BUILDS[1:]},
                ordinary=methods(BUILDS[1:], LAYOUTS[:2]), alternating=methods(BUILDS[1:], LAYOUTS[2:]),
                layouts=orders(BUILDS, "linear", "random"), phases=orders(BUILDS, "near-first", "far-first"),
                by_build={b: orders([b], "linear", "random") for b in BUILDS},
                by_phase={b: orders([b], "near-first", "far-first") for b in BUILDS})


STUDY = trial.Study(INPUTS, ARCHIVE, REGISTRATION, PIN, dict(base=trial.CONTROL, plus=trial.REPAIRED),
                    COMMANDS, prepare, schedule, labels, comparisons)


if __name__ == "__main__":
    trial.command_line(STUDY, __doc__)
