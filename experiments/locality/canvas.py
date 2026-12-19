"""Recover overlapping rectangle counts in two passes or one row at a time."""
from functools import lru_cache
from itertools import pairwise, product

from . import default_model as model, walk_measure as trial
from collect import require


RECTANGLES = 1024
SEED = 0x243f6a88
SIZES = (128, 512, 2048)
ORDERS = ("packed", "padded")
SAMPLES = tuple(product(SIZES, ORDERS))
COMPILERS = ("gcc", "rust")
METHODS = ("split", "fused")
BUILDS = tuple(f"{c}-{m}" for c, m in product(COMPILERS, METHODS))
INPUTS = model.HERE / "canvas-inputs.json.gz"
ARCHIVE = model.HERE / "canvas.json.gz"
REGISTRATION = "16aeebe34eeb919cb678439d03c0738195e2ae0fe6d52bf8457452472f657c9a"
PIN = "e892256b374ed8f8b0f1743059a876ba2125298f31bcad1399949cf57b3a0c43"


@lru_cache(maxsize=len(SIZES), typed=True)
def answers(n, k, seed):
    """Integrate rectangles and pair intersections without reconstructing a grid."""
    require(all(type(x) is int for x in (n, k, seed)) and 1 <= n <= 2048 and 0 <= k <= 1024
            and 0 <= seed < 2**32, "invalid canvas dimensions or seed")

    def coordinate():
        nonlocal seed
        seed = (1664525 * seed + 1013904223) % 2**32
        return (seed >> 16) % n

    squares = weighted = 0
    rectangles = []
    for _ in range(k):
        top, bottom = sorted((coordinate(), coordinate()))
        left, right = sorted((coordinate(), coordinate()))
        area = (bottom - top + 1) * (right - left + 1)
        # Opposite cells have a constant sum of row-major ranks.
        weighted += area * (2 + (top + bottom) * n + left + right) // 2
        squares += area
        for t, b, l, r in rectangles:
            height = min(bottom, b) - max(top, t) + 1
            width = min(right, r) - max(left, l) + 1
            if height > 0 and width > 0:
                squares += 2 * height * width
        rectangles.append((top, bottom, left, right))
    return squares, weighted


def generate(n, order):
    require(type(n) is int and (n, order) in SAMPLES, "unknown canvas sample")
    squares, weighted = answers(n, RECTANGLES, SEED)
    raw = f"{n} {RECTANGLES} {ORDERS.index(order)} {SEED}\n".encode("ascii")
    return raw, f"{squares} {weighted}\n".encode("ascii")


def command(build):
    compiler, method = build.split("-")
    if compiler == "rust":
        return ["rustc", "--edition", "2024", "-O", "-Dwarnings",
                *(["--cfg", "fused"] if method == "fused" else []), "canvas.rs"]
    return ["g++", "-std=c++20", "-O2", "-static", "-Wall", "-Wextra", "-Werror",
            *(["-DFUSED"] if method == "fused" else []), "canvas.cpp"]


COMMANDS = {b: command(b) for b in BUILDS}


def prepare(root):
    samples = ((f"{n}/{o}", *generate(n, o)) for n, o in SAMPLES)
    return trial.prepare(root, ("canvas.cpp", "canvas.rs"), COMMANDS, samples, rectangles=RECTANGLES, seed=SEED)


def labels():
    for build, n, order in product(BUILDS, SIZES, ORDERS):
        yield f"{build}/{n}/{order}"


def schedule(cpu):
    return trial.four_build_schedule(cpu, BUILDS, SAMPLES)


def comparisons(timings):
    def methods(compilers):
        pairs = ((f"{c}-split/{n}/{o}", f"{c}-fused/{n}/{o}") for c, n, o in product(compilers, SIZES, ORDERS))
        return trial.contrasts(timings, pairs, choices=True)

    orders = ((f"{b}/{n}/packed", f"{b}/{n}/padded") for b, n in product(BUILDS, SIZES))
    sizes = ((f"{b}/{n}/{o}", f"{b}/{m}/{o}") for b, (n, m), o in product(BUILDS, pairwise(SIZES), ORDERS))
    return dict(methods=methods(COMPILERS), by_compiler={c: methods([c]) for c in COMPILERS},
                orders=trial.contrasts(timings, orders), sizes=trial.contrasts(timings, sizes))


STUDY = trial.Study(INPUTS, ARCHIVE, REGISTRATION, PIN, dict(base=trial.CONTROL, plus=trial.BRANCHES),
                    COMMANDS, prepare, schedule, labels, comparisons, isolated_timer=True)


if __name__ == "__main__":
    trial.command_line(STUDY, __doc__)
