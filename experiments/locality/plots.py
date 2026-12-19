"""Largest empty rectangles by a monotone stack and by horizontal bounds."""
from functools import lru_cache
from itertools import pairwise, product

from . import default_model as model, walk_measure as trial
from collect import require


SEED = 0x6a09e667
WIDTH = 1024
SIZES = (128, 512, 2048)
ORDERS = ("tiles", "mixed")
SAMPLES = tuple(product(SIZES, ORDERS))
COMPILERS = ("gcc", "rust")
METHODS = ("stack", "bounds")
BUILDS = tuple(f"{c}-{m}" for c, m in product(COMPILERS, METHODS))
INPUTS = model.HERE / "plots-inputs.json.gz"
ARCHIVE = model.HERE / "plots.json.gz"
REGISTRATION = "b9f40678a263e54086816b2179c8004c964657e38f19b01cf67d763cb2133c97"
PIN = "98385594395658f83c12cd95d8107fe5cee5efa91083574373dd77bf9f202adb"


def row_mask(y, w, mode, seed):
    """Bit x is one exactly when column x is empty."""
    half = w // 2
    first = 0
    for block in range((half + 31) // 32):
        if mode:
            z = (seed + y * 16 + block) % 2**32
            z = ((z ^ (z >> 16)) * 0x7feb352d) % 2**32
            z = ((z ^ (z >> 15)) * 0x846ca68b) % 2**32
            bits = z ^ (z >> 16)
        else:
            bits = 0xff00ff00 if (y // 8) % 2 else 0x00ff00ff
        first |= bits << (32 * block)
    mask = (1 << half) - 1
    return (first & mask) | ((~first & mask) << half)


@lru_cache(maxsize=len(SAMPLES), typed=True)
def answers(h, w, mode, seed):
    """Intersect row bitsets for every possible height ending at a given row."""
    require(all(type(x) is int for x in (h, w, mode, seed)) and 1 <= h <= 2048 and 2 <= w <= 1024
            and w % 2 == 0 and mode in (0, 1) and 0 <= seed < 2**32, "invalid plot dimensions or mask")
    rows = []
    best = weighted = 0
    for y in range(h):
        common = row_mask(y, w, mode, seed)
        rows.append(common)
        area = 0
        for height, line in enumerate(reversed(rows), 1):
            common &= line
            if not common:
                break
            run, width = common, 0
            while run:
                width += 1
                run &= run >> 1
            area = max(area, height * width)
        best = max(best, area)
        weighted += (y + 1) * area
    return best, weighted


def generate(n, order):
    require(type(n) is int and (n, order) in SAMPLES, "unknown plot sample")
    mode = ORDERS.index(order)
    best, weighted = answers(n, WIDTH, mode, SEED)
    return f"{n} {WIDTH} {mode} {SEED}\n".encode("ascii"), f"{best} {weighted}\n".encode("ascii")


def command(build):
    compiler, method = build.split("-")
    if compiler == "rust":
        return ["rustc", "--edition", "2024", "-O", "-Dwarnings",
                *(["--cfg", "bounds"] if method == "bounds" else []), "plots.rs"]
    return ["g++", "-std=c++20", "-O2", "-static", "-Wall", "-Wextra", "-Werror",
            *(["-DBOUNDS"] if method == "bounds" else []), "plots.cpp"]


COMMANDS = {b: command(b) for b in BUILDS}


def prepare(root):
    samples = ((f"{n}/{o}", *generate(n, o)) for n, o in SAMPLES)
    return trial.prepare(root, ("plots.cpp", "plots.rs"), COMMANDS, samples, width=WIDTH, seed=SEED)


def labels():
    for build, n, order in product(BUILDS, SIZES, ORDERS):
        yield f"{build}/{n}/{order}"


def schedule(cpu):
    return trial.four_build_schedule(cpu, BUILDS, SAMPLES)


def comparisons(timings):
    def methods(compilers):
        pairs = ((f"{c}-stack/{n}/{o}", f"{c}-bounds/{n}/{o}") for c, n, o in product(compilers, SIZES, ORDERS))
        return trial.contrasts(timings, pairs, choices=True)

    orders = ((f"{b}/{n}/tiles", f"{b}/{n}/mixed") for b, n in product(BUILDS, SIZES))
    sizes = ((f"{b}/{n}/{o}", f"{b}/{m}/{o}") for b, (n, m), o in product(BUILDS, pairwise(SIZES), ORDERS))
    return dict(methods=methods(COMPILERS), by_compiler={c: methods([c]) for c in COMPILERS},
                orders=trial.contrasts(timings, orders), sizes=trial.contrasts(timings, sizes))


STUDY = trial.Study(INPUTS, ARCHIVE, REGISTRATION, PIN, dict(base=trial.CONTROL, plus=trial.ADDRESS),
                    COMMANDS, prepare, schedule, labels, comparisons, isolated_timer=True)


if __name__ == "__main__":
    trial.command_line(STUDY, __doc__)
