"""Predecessor queries in a tree and a vector, with query order varied independently."""
from array import array
from itertools import product
from random import Random
import sys

from . import default_model as model, walk_measure as trial
from collect import require


SEED = 0x1E5A26B7
SIZES = (2048, 8192, 32768, 65536, 131072)
QUERIES = 196608
TILE = 1024
HOT = 64
LAYOUTS = ("sorted", "reverse", "tile", "random", "hot-sorted", "hot-random")
COMPILERS = ("gcc", "clang")
METHODS = ("tree", "vector")
BUILDS = tuple(f"{compiler}-{method}" for compiler, method in product(COMPILERS, METHODS))
SAMPLES = tuple(product(SIZES, LAYOUTS))
INPUTS = model.HERE / "lookup-inputs.json.gz"
ARCHIVE = model.HERE / "lookup.json.gz"
REGISTRATION = "9a9385217232dab9b2c9da9c1db4ce106eeb2008ff8a915022dc228c04907209"
PIN = "16802cc8a6a147c5a99f3d19fb4da7910ec3f115d342cf2fdf78581677786d7c"


def generate(n, layout):
    """Keep insertion order fixed. Solve each query by arithmetic on the key spacing."""
    require((n, layout) in SAMPLES, "unknown lookup sample")
    spacing = ((1 << 32) - 1) // (n + 1)
    keys = [i * spacing for i in range(1, n + 1)]
    Random(SEED ^ n).shuffle(keys)

    def query(i):
        if layout.startswith("hot-"):
            # Use one interior rank in each of 64 equal ranges.
            rank = (2 * i + 1) * n // (2 * HOT)
        else:
            rank = i * (n + 1) // QUERIES
        return rank * spacing + (i % 2) * (spacing // 2)

    if layout.startswith("hot-"):
        queries = [query(i) for i in range(HOT) for _ in range(QUERIES // HOT)]
    else:
        queries = sorted(query(i) for i in range(QUERIES))
        queries[-1] = (1 << 32) - 1
    order = Random(SEED + n)
    if layout == "reverse":
        queries.reverse()
    elif layout == "tile":
        for i in range(0, QUERIES, TILE):
            group = queries[i:i+TILE]
            order.shuffle(group)
            queries[i:i+TILE] = group
    elif layout in ("random", "hot-random"):
        order.shuffle(queries)

    total = sum(i * min(x // spacing, n) for i, x in enumerate(queries, 1)) * spacing
    words = array("I", [n, QUERIES]) + array("I", keys) + array("I", queries)
    require(words.itemsize == 4, "requires 32-bit unsigned words")
    if sys.byteorder != "little":
        words.byteswap()
    return words.tobytes(), f"{total % (1 << 64)}\n".encode()


def command(build):
    compiler, method = build.split("-")
    return ["g++" if compiler == "gcc" else "clang++", "-std=c++20", "-O2", "-Wall", "-Wextra",
            "-Werror", *(["-DVECTOR"] if method == "vector" else []), "lookup.cpp"]


COMMANDS = {b: command(b) for b in BUILDS}


def prepare(root):
    samples = ((f"{n}/{layout}", *generate(n, layout)) for n, layout in SAMPLES)
    return trial.prepare(root, ("lookup.cpp",), COMMANDS, samples, seed=SEED, queries=QUERIES, tile=TILE, hot=HOT)


def labels():
    for build in BUILDS:
        for n, layout in SAMPLES:
            yield f"{build}/{n}/{layout}"


def schedule(cpu):
    return trial.four_build_schedule(cpu, BUILDS, SAMPLES)


def comparisons(timings):
    def methods(compilers):
        pairs = ((f"{c}-tree/{n}/{layout}", f"{c}-vector/{n}/{layout}")
                 for c in compilers for n, layout in SAMPLES)
        return trial.contrasts(timings, pairs, choices=True)

    def layouts(builds, orders):
        pairs = ((f"{b}/{n}/{a}", f"{b}/{n}/{z}") for b in builds for n in SIZES for a, z in orders)
        return trial.contrasts(timings, pairs)

    full = (("sorted", "reverse"), ("sorted", "tile"), ("sorted", "random"))
    hot = (("hot-sorted", "hot-random"),)
    reuse = (("sorted", "hot-sorted"), ("random", "hot-random"))
    return dict(methods=methods(COMPILERS), by_compiler={c: methods([c]) for c in COMPILERS},
                full=layouts(BUILDS, full), hot=layouts(BUILDS, hot), reuse=layouts(BUILDS, reuse),
                shuffled=layouts(BUILDS, (("sorted", "random"),)),
                by_build={b: layouts([b], full + hot) for b in BUILDS})


STUDY = trial.Study(INPUTS, ARCHIVE, REGISTRATION, PIN, dict(base=trial.CONTROL, plus=trial.COMBINED),
                    COMMANDS, prepare, schedule, labels, comparisons)


if __name__ == "__main__":
    trial.command_line(STUDY, __doc__)
