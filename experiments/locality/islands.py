"""Count four-neighbor land components in grids with exactly half their cells set."""
from itertools import pairwise, product
from random import Random
from struct import pack

from . import default_model as model, walk_measure as trial
from collect import require


SEED = 0x9DBBE8A5
SIZES = (896, 1280, 1856)
LAYOUTS = ("solid", "stripes", "checker", "shuffled")
COMPILERS = ("gcc", "rust")
METHODS = ("bfs", "dsu")
BUILDS = tuple(f"{c}-{m}" for c, m in product(COMPILERS, METHODS))
SAMPLES = tuple(product(SIZES, LAYOUTS))
INPUTS = model.HERE / "islands-inputs.json.gz"
ARCHIVE = model.HERE / "islands.json.gz"
REGISTRATION = "caec1ec4d71bec4374f3c36f2cf1c340594171df498993e278655adf8685e9fc"
PIN = "e8655084c9eb81edbb0cea2daa9066e4388007ecb1d5ed3a94439f015a322c04"


def answer(n, grid):
    """Iterative DFS with explicit row boundaries, independent of the solvers' padded indexing."""
    land = bytearray(grid)
    count = 0
    for start in range(n * n):
        if not land[start]:
            continue
        count += 1
        land[start] = 0
        stack = [start]
        while stack:
            i = stack.pop()
            if i >= n and land[i - n]:
                land[i - n] = 0
                stack.append(i - n)
            if i + n < len(land) and land[i + n]:
                land[i + n] = 0
                stack.append(i + n)
            if i % n and land[i - 1]:
                land[i - 1] = 0
                stack.append(i - 1)
            if (i + 1) % n and land[i + 1]:
                land[i + 1] = 0
                stack.append(i + 1)
    return f"{count}\n".encode()


def generate(n, layout):
    require((n, layout) in SAMPLES and n % 2 == 0, "unknown islands sample")
    half = n // 2
    if layout == "solid":
        grid = (b"\x01" * half + bytes(half)) * n
    elif layout == "stripes":
        grid = (b"\x01" * n + bytes(n)) * half
    elif layout == "checker":
        grid = (b"\x01\x00" * half + b"\x00\x01" * half) * half
    else:
        grid = bytearray(b"\x01\x00") * (n * half)
        Random(SEED ^ n).shuffle(grid)
    return pack("<I", n) + grid, answer(n, grid)


def command(build):
    compiler, method = build.split("-")
    if compiler == "rust":
        return ["rustc", "--edition", "2024", "-O", "-Dwarnings",
                *(["--cfg", "dsu"] if method == "dsu" else []), "islands.rs"]
    return ["g++", "-std=c++20", "-O2", "-static", "-Wall", "-Wextra", "-Werror",
            *(["-DDSU"] if method == "dsu" else []), "islands.cpp"]


COMMANDS = {b: command(b) for b in BUILDS}


def prepare(root):
    samples = ((f"{n}/{layout}", *generate(n, layout)) for n, layout in SAMPLES)
    return trial.prepare(root, ("islands.cpp", "islands.rs"), COMMANDS, samples, seed=SEED)


def labels():
    for build in BUILDS:
        for n, layout in SAMPLES:
            yield f"{build}/{n}/{layout}"


def schedule(cpu):
    return trial.four_build_schedule(cpu, BUILDS, SAMPLES)


def comparisons(timings):
    def methods(compilers):
        pairs = ((f"{c}-bfs/{n}/{layout}", f"{c}-dsu/{n}/{layout}")
                 for c in compilers for n, layout in SAMPLES)
        return trial.contrasts(timings, pairs, choices=True)

    def layouts(builds):
        pairs = ((f"{b}/{n}/solid", f"{b}/{n}/{layout}")
                 for b, n, layout in product(builds, SIZES, LAYOUTS[1:]))
        return trial.contrasts(timings, pairs)

    sizes = ((f"{b}/{n}/{layout}", f"{b}/{m}/{layout}")
             for b, (n, m), layout in product(BUILDS, pairwise(SIZES), LAYOUTS))
    return dict(methods=methods(COMPILERS), by_compiler={c: methods([c]) for c in COMPILERS},
                layouts=layouts(BUILDS), by_build={b: layouts([b]) for b in BUILDS},
                sizes=trial.contrasts(timings, sizes))


STUDY = trial.Study(INPUTS, ARCHIVE, REGISTRATION, PIN, dict(base=trial.CONTROL, plus=trial.BALANCED),
                    COMMANDS, prepare, schedule, labels, comparisons)


if __name__ == "__main__":
    trial.command_line(STUDY, __doc__)
