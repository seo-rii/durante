"""Compare independent and carried starts on identical sequences of successor reads."""
from array import array
from itertools import pairwise, product
from random import Random
import sys

from . import default_model as model, walk_measure as trial
from collect import require


SEED = 0x194D8AF3
SIZES = (4608, 73728, 589824)
STEPS = (4, 12, 36, 144)
HOPS = 7077888
LAYOUTS = ("linear", "random")
COMPILERS = ("gcc", "clang")
METHODS = ("carry", "independent")
BUILDS = tuple(f"{compiler}-{method}" for compiler, method in product(COMPILERS, METHODS))
SAMPLES = tuple(product(SIZES, STEPS, LAYOUTS))
INPUTS = model.HERE / "relay-inputs.json.gz"
ARCHIVE = model.HERE / "relay.json.gz"
REGISTRATION = "952c2149f045bf114d28d418e64f13cfca6ace43d5b0e73237a68910d4088161"
PIN = "1d69889796dffcdb9d0aaaf756855542c7c2292a2bc3f252d1cf792e46525bd0"


def generate(n, steps, layout):
    """Form one ring. Its checkpoints give the endpoints of all segments by rotation."""
    require((n, steps, layout) in SAMPLES and HOPS % n == 0 and n % steps == 0, "unknown relay sample")
    order = list(range(n))
    if layout == "random":
        Random(SEED ^ n).shuffle(order)
    rounds, segments = HOPS // n, n // steps
    starts = order[::steps]
    words = array("I", [n, steps, rounds]) + array("I", [0]) * n
    for i, vertex in enumerate(order):
        words[3 + order[i - 1]] = vertex
    words.extend(starts)
    # Segment i (one-based) contributes at queries i, i + segments, ...
    shift = segments * rounds * (rounds - 1) // 2
    total = sum((i * rounds + shift) * (a + 1) * (b + 1)
                for i, (a, b) in enumerate(zip(starts, starts[1:] + starts[:1]), 1))
    require(words.itemsize == 4, "requires 32-bit unsigned words")
    if sys.byteorder != "little":
        words.byteswap()
    return words.tobytes(), f"{total % (1 << 64)}\n".encode()


def command(build):
    compiler, method = build.split("-")
    return ["g++" if compiler == "gcc" else "clang++", "-std=c++20", "-O2", "-Wall", "-Wextra",
            "-Werror", *(["-DINDEPENDENT"] if method == "independent" else []), "relay.cpp"]


COMMANDS = {name: command(name) for name in BUILDS}


def prepare(root):
    samples = ((f"{n}/{k}/{layout}", *generate(n, k, layout)) for n, k, layout in SAMPLES)
    return trial.prepare(root, ("relay.cpp",), COMMANDS, samples, hops=HOPS, seed=SEED)


def labels():
    for build in BUILDS:
        for n, k, layout in SAMPLES:
            yield f"{build}/{n}/{k}/{layout}"


def schedule(cpu):
    return trial.four_build_schedule(cpu, BUILDS, SAMPLES)


def comparisons(timings):
    def methods(compilers, lengths):
        pairs = ((f"{c}-carry/{n}/{k}/{layout}", f"{c}-independent/{n}/{k}/{layout}")
                 for c, n, k, layout in product(compilers, SIZES, lengths, LAYOUTS))
        return trial.contrasts(timings, pairs, choices=True)

    def layouts(builds):
        pairs = ((f"{b}/{n}/{k}/linear", f"{b}/{n}/{k}/random") for b, n, k in product(builds, SIZES, STEPS))
        return trial.contrasts(timings, pairs)

    def lengths(builds):
        pairs = ((f"{b}/{n}/{u}/{layout}", f"{b}/{n}/{v}/{layout}")
                 for b, n, (u, v), layout in product(builds, SIZES, pairwise(STEPS), LAYOUTS))
        return trial.contrasts(timings, pairs)

    return dict(methods=methods(COMPILERS, STEPS), by_compiler={c: methods([c], STEPS) for c in COMPILERS},
                by_length={str(k): methods(COMPILERS, [k]) for k in STEPS},
                layouts=layouts(BUILDS), steps=lengths(BUILDS),
                by_build={b: dict(layouts=layouts([b]), steps=lengths([b])) for b in BUILDS})


STUDY = trial.Study(INPUTS, ARCHIVE, REGISTRATION, PIN, dict(base=trial.CONTROL, plus=trial.RESTART),
                    COMMANDS, prepare, schedule, labels, comparisons)


if __name__ == "__main__":
    trial.command_line(STUDY, __doc__)
