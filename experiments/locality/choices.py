"""Count subsets within a budget, with many or few repeated sums."""
from functools import lru_cache
from itertools import pairwise, product

from . import default_model as model, walk_measure as trial
from collect import require


SEED = 0xA341316C
SCALE = 65537
SIZES = (24, 34, 40)
ORDERS = ("narrow", "wide")
SAMPLES = tuple(product(SIZES, ORDERS))
COMPILERS = ("gcc", "rust")
METHODS = ("search", "merge")
BUILDS = tuple(f"{c}-{m}" for c, m in product(COMPILERS, METHODS))
INPUTS = model.HERE / "choices-inputs.json.gz"
ARCHIVE = model.HERE / "choices.json.gz"
REGISTRATION = "2dd7b73a444182d2d3a17351d75f71daf4ec9f06531208fb467b3b9e88a05f2a"
PIN = "51e9dedc4902b459360cedb77adfbed306d2b15c7709ec2b7cc47da7271d59aa"


def count(units, budget):
    """Sum the coefficients through the budget in the product of (1 + x**u)."""
    require(1 <= len(units) <= 40 and all(type(u) is int and 0 <= u <= 65535 for u in units)
            and type(budget) is int and 0 <= budget <= len(units) * 65535, "invalid choice units")
    # A base larger than the number of subsets prevents carries. Drop
    # higher powers permanently since all subsequent shifts are nonnegative.
    bits = len(units) + 1
    mask = (1 << (bits * (budget + 1))) - 1
    value = 1
    for u in units:
        value = (value + (value << (bits * u))) & mask
    # Each power of the base reduces to one. The sum of the
    # coefficients is also smaller than the modulus.
    return value % ((1 << bits) - 1)


@lru_cache(maxsize=len(SAMPLES), typed=True)
def generate(n, order):
    require(type(n) is int and (n, order) in SAMPLES, "unknown choice sample")
    x = SEED
    units = []
    for _ in range(n):
        x = (1664525 * x + 1013904223) % 2**32
        units.append(x >> (29 if order == "narrow" else 16))
    budget = 9 * sum(units) // 20
    weights = " ".join(str(u * SCALE) for u in units)
    text = f"{n} {budget * SCALE}\n{weights}\n"
    return text.encode("ascii"), f"{count(units, budget)}\n".encode("ascii")


def command(build):
    compiler, method = build.split("-")
    if compiler == "rust":
        return ["rustc", "--edition", "2024", "-O", "-Dwarnings",
                *(["--cfg", "merge"] if method == "merge" else []), "choices.rs"]
    return ["g++", "-std=c++20", "-O2", "-static", "-Wall", "-Wextra", "-Werror",
            *(["-DMERGE"] if method == "merge" else []), "choices.cpp"]


COMMANDS = {b: command(b) for b in BUILDS}


def prepare(root):
    samples = ((f"{n}/{o}", *generate(n, o)) for n, o in SAMPLES)
    return trial.prepare(root, ("choices.cpp", "choices.rs"), COMMANDS, samples, seed=SEED, scale=SCALE)


def labels():
    for build, n, order in product(BUILDS, SIZES, ORDERS):
        yield f"{build}/{n}/{order}"


def schedule(cpu):
    return trial.four_build_schedule(cpu, BUILDS, SAMPLES)


def comparisons(timings):
    def methods(compilers):
        pairs = ((f"{c}-search/{n}/{o}", f"{c}-merge/{n}/{o}") for c, n, o in product(compilers, SIZES, ORDERS))
        return trial.contrasts(timings, pairs, choices=True)

    orders = ((f"{b}/{n}/narrow", f"{b}/{n}/wide") for b, n in product(BUILDS, SIZES))
    sizes = ((f"{b}/{n}/{o}", f"{b}/{m}/{o}") for b, (n, m), o in product(BUILDS, pairwise(SIZES), ORDERS))
    return dict(methods=methods(COMPILERS), by_compiler={c: methods([c]) for c in COMPILERS},
                orders=trial.contrasts(timings, orders), sizes=trial.contrasts(timings, sizes))


STUDY = trial.Study(INPUTS, ARCHIVE, REGISTRATION, PIN, dict(base=trial.CONTROL, plus=trial.TRAVERSAL),
                    COMMANDS, prepare, schedule, labels, comparisons, isolated_timer=True)


if __name__ == "__main__":
    trial.command_line(STUDY, __doc__)
