"""Bounds checks and dependent loads, separate from v15 grading."""
from array import array
from dataclasses import replace
from random import Random
import sys

from . import default_model as model, walk_measure as trial
from collect import require

HERE = model.HERE
INPUTS = HERE / "guard-walk-inputs.json.gz"
ARCHIVE = HERE / "guard-walk.json.gz"
REGISTRATION = "31b4ca5a3c0e05ab96b4a32ec5e9d884ef9671b25d568c2663eacdd7c469f716"
PIN = "77224a1c171a6cba089f691874821ea3396b73dfdeab393b44231cca55a4e25e"
FIRST = "2c678b2301fce67a847bb8a519f8a971ded6cc1cdc67d13957b284c0d62dbc63"
SIZES = (4096, 32768, 131072, 491520)
LAYOUTS = ("linear", "local", "striped", "random")
QUERIES, STEPS = 65537, 193
BUILDS = ("gcc", "clang", "rust", "gcc_unchecked", "clang_unchecked")
ROUNDS = 10


def generate(n, layout, queries=QUERIES, steps=STEPS):
    """Relabel a single ring. Solve by adding an offset in the inverse map."""
    require(n in SIZES and layout in LAYOUTS and 0 < queries <= QUERIES and 0 < steps <= STEPS,
            "invalid ring specification")
    order = list(range(n))
    rng = Random(0x5BE0CD19 ^ n)
    if layout == "random":
        rng.shuffle(order)
    elif layout == "local":
        for i in range(0, n, 1024):
            group = order[i:i+1024]
            rng.shuffle(group)
            order[i:i+1024] = group
    elif layout == "striped":
        stride = n // 64
        order = [(i % 64) * stride + i // 64 for i in order]
    positions = [0] * n
    words = array("I", [n, queries, steps]) + array("I", [0]) * n
    for i, v in enumerate(order):
        positions[v] = i
        words[3 + order[i - 1]] = v
    result = 14695981039346656037
    for q in range(queries):
        vertex = order[(positions[q % n] + steps) % n]
        result = (result ^ vertex) * 1099511628211 % (1 << 64)
    require(words.itemsize == 4, "requires 32-bit unsigned words")
    if sys.byteorder != "little":
        words.byteswap()
    return words.tobytes(), f"{result}\n".encode()


def command(build):
    if build == "rust":
        return ["rustc", "--edition", "2024", "-O", "-Dwarnings", "guard_walk.rs"]
    return ["g++" if build.startswith("gcc") else "clang++", "-std=c++20", "-O2", "-Wall", "-Wextra",
            "-Werror", *(["-DUNCHECKED"] if build.endswith("_unchecked") else []), "guard_walk.cpp"]


COMMANDS = {name: command(name) for name in BUILDS}


def prepare(root):
    samples = ((f"{n}/{layout}", *generate(n, layout)) for n in SIZES for layout in LAYOUTS)
    return trial.prepare(root, ("guard_walk.rs", "guard_walk.cpp"), COMMANDS, samples, queries=QUERIES, steps=STEPS)


def schedule(cpu):
    """Ten balanced build orders, followed by two comparisons with client order exchanged."""
    labels = sorted((f"{n}/{layout}" for n in SIZES for layout in LAYOUTS), key=model.fingerprint)
    base = (0, 1, 4, 2, 3)
    native = []
    for r in range(ROUNDS):
        for label in labels[r:] + labels[:r]:
            for k in base[::-1 if r >= 5 else 1]:
                native.append((BUILDS[(k + r) % 5] + "/" + label, "native"))
    names = [name for name, _ in native[:len(labels)*len(BUILDS)]]
    return trial.schedule(cpu, native, names)


def labels():
    for build in BUILDS:
        for n in SIZES:
            for layout in LAYOUTS:
                yield f"{build}/{n}/{layout}"


def comparisons(timings):
    def layouts(names):
        return trial.contrasts(timings, ((f"{build}/{n}/linear", f"{build}/{n}/{layout}")
                                         for build in names for n in SIZES for layout in LAYOUTS[1:]))

    cpp = ((f"{build}/{n}/{layout}", f"{build}_unchecked/{n}/{layout}")
           for build in ("gcc", "clang") for n in SIZES for layout in LAYOUTS)
    return dict(layouts=layouts(BUILDS), by_build={k: layouts((k,)) for k in BUILDS},
                checked_vs_unchecked=trial.contrasts(timings, cpp))


ORIGINAL = trial.Study(INPUTS, ARCHIVE, REGISTRATION, PIN, dict(base=trial.CONTROL, plus=FIRST),
                       COMMANDS, prepare, schedule, labels, comparisons)
EXPANDED = replace(ORIGINAL, archive=HERE / "guard-walk-expanded.json.gz",
                   digest="eb582da4b4b93f84ade4fec39c137e5c4c8eb6075f7c11a2da06f897307a5cd7", clients=dict(base=trial.CONTROL, plus=trial.EXPANDED))


if __name__ == "__main__":
    trial.command_line(ORIGINAL, __doc__, expanded=EXPANDED)
