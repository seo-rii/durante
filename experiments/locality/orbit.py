"""Every vertex starts a walk. Compare step-by-step traversal with binary lifting."""
from array import array
from itertools import product
from random import Random
import sys

from . import default_model as model, walk_measure as trial
from collect import require


SIZES = (6144, 24576, 98304, 393216, 786432)
STEPS = (5, 23)
QUERIES = 786432
SEED = 0x42636B4F
LAYOUTS = ("linear", "tile", "lanes16", "lanes48", "lanes128", "random")
COMPILERS = ("gcc", "clang", "rust")
METHODS = ("walk", "lift")
BUILDS = tuple(f"{compiler}-{method}" for compiler, method in product(COMPILERS, METHODS))
SAMPLES = tuple(product(SIZES, STEPS, LAYOUTS))
INPUTS = model.HERE / "orbit-inputs.json.gz"
ARCHIVE = model.HERE / "orbit.json.gz"
REGISTRATION = "a6592a2080c90e64e484dea035740d262eaa953ebd288a665507ff65770b1ee8"
PIN = "d0dd84e3e9bedc5dd2e67a19d3946df1863ac8cbc22060688ca8ddefc53c1fd1"


def generate(n, steps, layout):
    """Rotate the entire cyclic order once to solve every starting point."""
    require((n, steps, layout) in SAMPLES and QUERIES % n == 0, "unknown orbit sample")
    order = list(range(n))
    rng = Random(SEED ^ n)
    if layout == "random":
        rng.shuffle(order)
    elif layout == "tile":
        for i in range(0, n, 2048):
            group = order[i:i+2048]
            rng.shuffle(group)
            order[i:i+2048] = group
    elif layout.startswith("lanes"):
        lanes = int(layout[5:])
        require(n % lanes == 0, "unequal lanes")
        order = [(i % lanes) * (n // lanes) + i // lanes for i in order]

    rounds = QUERIES // n
    words = array("I", [n, steps, rounds]) + array("I", [0]) * n
    dot = 0
    for j, v in enumerate(order):
        words[3 + order[j - 1]] = v
        dot += (v + 1) * (order[(j + steps) % n] + 1)
    # In round r every start's weight increases by n*r. The endpoints
    # still form a permutation, so their sum is independent of layout.
    total = rounds * dot + n * (rounds * (rounds - 1) // 2) * (n * (n + 1) // 2)
    require(words.itemsize == 4, "requires 32-bit unsigned words")
    if sys.byteorder != "little":
        words.byteswap()
    return words.tobytes(), f"{total % (1 << 64)}\n".encode()


def command(build):
    compiler, method = build.split("-")
    lift = method == "lift"
    if compiler == "rust":
        return ["rustc", "--edition", "2024", "-O", "-Dwarnings", *(["--cfg", "lift"] if lift else []), "orbit.rs"]
    return ["g++" if compiler == "gcc" else "clang++", "-std=c++20", "-O2", "-Wall", "-Wextra",
            "-Werror", *(["-DLIFT"] if lift else []), "orbit.cpp"]


COMMANDS = {k: command(k) for k in BUILDS}


def prepare(root):
    samples = ((f"{n}/{k}/{layout}", *generate(n, k, layout)) for n, k, layout in SAMPLES)
    return trial.prepare(root, ("orbit.cpp", "orbit.rs"), COMMANDS, samples, queries=QUERIES, seed=SEED)


def labels():
    for build in BUILDS:
        for n, k, layout in SAMPLES:
            yield f"{build}/{n}/{k}/{layout}"


def schedule(cpu):
    """Two six-position Williams squares, with opposite second-half order."""
    inputs = sorted((f"{n}/{k}/{layout}" for n, k, layout in SAMPLES), key=model.fingerprint)
    base = (0, 1, 5, 2, 4, 3)
    native = []
    for r in range(12):
        for name in inputs[r:] + inputs[:r]:
            for i in base[::-1 if r >= 6 else 1]:
                native.append((BUILDS[(i + r) % 6] + "/" + name, "native"))
    cases = [key for key, _ in native[:len(inputs) * len(BUILDS)]]
    return trial.schedule(cpu, native, cases)


def comparisons(timings):
    def methods(compilers):
        pairs = ((f"{c}-walk/{n}/{k}/{layout}", f"{c}-lift/{n}/{k}/{layout}")
                 for c in compilers for n, k, layout in SAMPLES)
        return trial.contrasts(timings, pairs, choices=True)

    def layouts(builds):
        pairs = ((f"{b}/{n}/{k}/linear", f"{b}/{n}/{k}/{layout}") for b in builds
                 for n, k, layout in SAMPLES if layout != "linear")
        return trial.contrasts(timings, pairs)

    lengths = ((f"{b}/{n}/5/{layout}", f"{b}/{n}/23/{layout}")
               for b, n, layout in product(BUILDS, SIZES, LAYOUTS))
    return dict(methods=methods(COMPILERS), by_compiler={c: methods([c]) for c in COMPILERS},
                walk=layouts(b for b in BUILDS if b.endswith("-walk")),
                lift=layouts(b for b in BUILDS if b.endswith("-lift")),
                by_build={b: layouts([b]) for b in BUILDS}, steps=trial.contrasts(timings, lengths))


STUDY = trial.Study(INPUTS, ARCHIVE, REGISTRATION, PIN, dict(base=trial.CONTROL, plus=trial.EXPANDED),
                    COMMANDS, prepare, schedule, labels, comparisons)


if __name__ == "__main__":
    trial.command_line(STUDY, __doc__)
