"""0/1 knapsack with a weight table or an exact-value table."""
from functools import lru_cache
from itertools import pairwise, product

from . import default_model as model, walk_measure as trial
from collect import require


SEED = 0x243f6a88
SIZES = (16, 64, 256)
ORDERS = ("heavy", "valuable")
SAMPLES = tuple(product(SIZES, ORDERS))
COMPILERS = ("gcc", "rust")
METHODS = ("weight", "value")
BUILDS = tuple(f"{c}-{m}" for c, m in product(COMPILERS, METHODS))
INPUTS = model.HERE / "packs-inputs.json.gz"
ARCHIVE = model.HERE / "packs.json.gz"
REGISTRATION = "bf7ece927e00d1bb55a7b283c86b1cc1151c9b179fdb4e1a5f23c23f722f0633"
PIN = "bfe9cd0e17907059c4ed76a9feb2043cf1b98aeaaea08c91b954eb5f8a0d41e2"


def optimum(items, limit):
    """Keep nondominated subsets without allocating either dense table."""
    require(type(limit) is int and 0 <= limit <= 256 * 1024 and 1 <= len(items) <= 256
            and all(type(x) is int and 1 <= x <= 1024 for w, v in items for x in (w, v)),
            "invalid pack parameters")
    frontier = [(0, 0)]
    for w, v in items:
        added = [(a + w, b + v) for a, b in frontier if a + w <= limit]
        # Within one weight consider the best value first. A lighter or
        # equally heavy subset with at least this value dominates the rest.
        candidates = sorted(frontier + added, key=lambda p: (p[0], -p[1]))
        frontier = []
        for a, b in candidates:
            if not frontier or b > frontier[-1][1]:
                frontier.append((a, b))
    return frontier[-1][1]


@lru_cache(maxsize=len(SAMPLES), typed=True)
def generate(n, order):
    require(type(n) is int and (n, order) in SAMPLES, "unknown pack sample")
    state = SEED
    items = []
    for _ in range(n):
        state = (1664525 * state + 1013904223) % 2**32
        wide, narrow = 1 + (state >> 22), 1 + ((state >> 16) & 63)
        items.append((wide, narrow) if order == "heavy" else (narrow, wide))
    limit = sum(w for w, _ in items) // 2
    text = f"{n} {limit}\n" + "".join(f"{w} {v}\n" for w, v in items)
    return text.encode("ascii"), f"{optimum(items, limit)}\n".encode("ascii")


def command(build):
    compiler, method = build.split("-")
    if compiler == "rust":
        return ["rustc", "--edition", "2024", "-O", "-Dwarnings",
                *(["--cfg", "value"] if method == "value" else []), "packs.rs"]
    return ["g++", "-std=c++20", "-O2", "-static", "-Wall", "-Wextra", "-Werror",
            *(["-DVALUE"] if method == "value" else []), "packs.cpp"]


COMMANDS = {b: command(b) for b in BUILDS}


def prepare(root):
    samples = ((f"{n}/{o}", *generate(n, o)) for n, o in SAMPLES)
    return trial.prepare(root, ("packs.cpp", "packs.rs"), COMMANDS, samples, seed=SEED)


def labels():
    for build, n, order in product(BUILDS, SIZES, ORDERS):
        yield f"{build}/{n}/{order}"


def schedule(cpu):
    return trial.four_build_schedule(cpu, BUILDS, SAMPLES)


def comparisons(timings):
    def methods(compilers):
        pairs = ((f"{c}-weight/{n}/{o}", f"{c}-value/{n}/{o}") for c, n, o in product(compilers, SIZES, ORDERS))
        return trial.contrasts(timings, pairs, choices=True)

    orders = ((f"{b}/{n}/heavy", f"{b}/{n}/valuable") for b, n in product(BUILDS, SIZES))
    sizes = ((f"{b}/{n}/{o}", f"{b}/{m}/{o}") for b, (n, m), o in product(BUILDS, pairwise(SIZES), ORDERS))
    return dict(methods=methods(COMPILERS), by_compiler={c: methods([c]) for c in COMPILERS},
                orders=trial.contrasts(timings, orders), sizes=trial.contrasts(timings, sizes))


STUDY = trial.Study(INPUTS, ARCHIVE, REGISTRATION, PIN, dict(base=trial.CONTROL, plus=trial.BRANCHES),
                    COMMANDS, prepare, schedule, labels, comparisons, isolated_timer=True)


if __name__ == "__main__":
    trial.command_line(STUDY, __doc__)
