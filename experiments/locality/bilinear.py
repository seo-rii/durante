"""Dense matrix products with a packed or padded right operand."""
from functools import lru_cache
from itertools import pairwise, product

from . import default_model as model, walk_measure as trial
from collect import require


SEED = 0xD03A75E1
SIZES = (96, 256, 512)
ORDERS = ("packed", "padded")
SAMPLES = tuple(product(SIZES, ORDERS))
COMPILERS = ("gcc", "rust")
METHODS = ("dot", "row")
BUILDS = tuple(f"{c}-{m}" for c, m in product(COMPILERS, METHODS))
INPUTS = model.HERE / "bilinear-inputs.json.gz"
ARCHIVE = model.HERE / "bilinear.json.gz"
REGISTRATION = "1f3a86cfce51156aec9c5f95589f3db8ce6cafd430a36e034acdbc10788dfa88"
PIN = "e4eef1da0dcae11a622a781bb221c94ada544cd581f306e7dd2c3a435d6582ff"


def entry(offset, seed):
    x = ((seed + offset) * 0x9e3779b9) % 2**32
    x = ((x ^ (x >> 16)) * 0x85ebca6b) % 2**32
    return x ^ (x >> 13)


@lru_cache(maxsize=len(SIZES), typed=True)
def checksums(n, seed):
    """Evaluate (uᵀA)(Bv) and tr(AB) in quadratic time with unbounded sums."""
    require(type(n) is int and 1 <= n <= 512 and type(seed) is int and 0 <= seed < 2**32,
            "invalid matrix parameters")
    total = trace = 0
    for k in range(n):
        left = right = 0
        for i in range(n):
            a = entry(i * n + k, seed)
            b = entry(n * n + k * n + i, seed)
            left += (2 * i + 1) * a
            right += (2 * i + 3) * b
            trace += a * b
        total += left * right
    return total % 2**32, trace % 2**32


def generate(n, order):
    require(type(n) is int and (n, order) in SAMPLES, "unknown matrix sample")
    pad = ORDERS.index(order)
    total, trace = checksums(n, SEED)
    return f"{n} {pad} {SEED}\n".encode("ascii"), f"{total} {trace}\n".encode("ascii")


def command(build):
    compiler, method = build.split("-")
    if compiler == "rust":
        return ["rustc", "--edition", "2024", "-O", "-Dwarnings",
                *(["--cfg", "row"] if method == "row" else []), "bilinear.rs"]
    return ["g++", "-std=c++20", "-O2", "-static", "-Wall", "-Wextra", "-Werror",
            *(["-DROW"] if method == "row" else []), "bilinear.cpp"]


COMMANDS = {b: command(b) for b in BUILDS}


def prepare(root):
    samples = ((f"{n}/{o}", *generate(n, o)) for n, o in SAMPLES)
    return trial.prepare(root, ("bilinear.cpp", "bilinear.rs"), COMMANDS, samples, padding=[0, 1], seed=SEED)


def labels():
    for build, n, order in product(BUILDS, SIZES, ORDERS):
        yield f"{build}/{n}/{order}"


def schedule(cpu):
    return trial.four_build_schedule(cpu, BUILDS, SAMPLES)


def comparisons(timings):
    def methods(compilers):
        pairs = ((f"{c}-dot/{n}/{o}", f"{c}-row/{n}/{o}") for c, n, o in product(compilers, SIZES, ORDERS))
        return trial.contrasts(timings, pairs, choices=True)

    orders = ((f"{b}/{n}/packed", f"{b}/{n}/padded") for b, n in product(BUILDS, SIZES))
    sizes = ((f"{b}/{n}/{o}", f"{b}/{m}/{o}") for b, (n, m), o in product(BUILDS, pairwise(SIZES), ORDERS))
    return dict(methods=methods(COMPILERS), by_compiler={c: methods([c]) for c in COMPILERS},
                orders=trial.contrasts(timings, orders), sizes=trial.contrasts(timings, sizes))


STUDY = trial.Study(INPUTS, ARCHIVE, REGISTRATION, PIN, dict(base=trial.CONTROL, plus=trial.TRAVERSAL),
                    COMMANDS, prepare, schedule, labels, comparisons, isolated_timer=True)


if __name__ == "__main__":
    trial.command_line(STUDY, __doc__)
