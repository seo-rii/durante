"""Total overdrafts on shared account histories with and without cached balances."""
from functools import lru_cache
from itertools import islice, pairwise, product

from . import default_model as model, walk_measure as trial
from collect import require


SEED = 0xB5E47A13
FAMILIES = 65536
QUERIES = 262144
SIZES = (16, 2048, FAMILIES)
ORDERS = ("ordered", "shuffled")
SAMPLES = tuple(product(SIZES, ORDERS))
COMPILERS = ("gcc", "rust")
METHODS = ("direct", "cached")
BUILDS = tuple(f"{c}-{m}" for c, m in product(COMPILERS, METHODS))
INPUTS = model.HERE / "ledger-inputs.json.gz"
ARCHIVE = model.HERE / "ledger.json.gz"
REGISTRATION = "9a6fc1b81aeafb4478febe77d978f1863f4b3864020b1a89e2ea7b1ba233ace2"
PIN = "c15ab45fb09050457c50b31276591205bf069f5780b722ef458568e6bdd028f5"


def overdrafts(families, active, queries, seed):
    """Accumulate sibling balances in generation order and invert the query permutation."""
    require(type(families) is int and 1 <= families <= FAMILIES and families.bit_count() == 1
            and type(active) is int and 1 <= active <= families and active.bit_count() == 1
            and type(queries) is int and 1 <= queries <= QUERIES
            and type(seed) is int and 0 <= seed < 2**32, "invalid ledger parameters")

    def entries():
        state = seed
        for _ in range(64 * active):
            state = (1664525 * state + 1013904223) % 2**32
            yield state // 65536 - 32768

    changes = entries()
    period = 4 * active
    inverse = pow(2654435761, -1, period)
    count = total = 0
    for family in range(active):
        opening = sum(islice(changes, 16))
        for branch in range(4):
            balance = opening + sum(islice(changes, 12))
            first = ((4 * family + branch - seed) * inverse) % period + 1
            if balance < 0 and first <= queries:
                repeats = (queries - first) // period + 1
                last = first + (repeats - 1) * period
                count += repeats
                total += -balance * ((first + last) * repeats // 2)
    return count, total


@lru_cache(maxsize=len(SIZES))
def expected(active):
    count, total = overdrafts(FAMILIES, active, QUERIES, SEED)
    return f"{count} {total}\n".encode("ascii")


def generate(active, order):
    require(type(active) is int and (active, order) in SAMPLES, "unknown ledger sample")
    shuffled = ORDERS.index(order)
    text = f"{FAMILIES} {active} {QUERIES} {SEED} {shuffled}\n"
    return text.encode("ascii"), expected(active)


def command(build):
    compiler, method = build.split("-")
    if compiler == "rust":
        return ["rustc", "--edition", "2024", "-O", "-Dwarnings",
                *(["--cfg", "cached"] if method == "cached" else []), "ledger.rs"]
    return ["g++", "-std=c++20", "-O2", "-static", "-Wall", "-Wextra", "-Werror",
            *(["-DCACHED"] if method == "cached" else []), "ledger.cpp"]


COMMANDS = {b: command(b) for b in BUILDS}


def prepare(root):
    samples = ((f"{n}/{o}", *generate(n, o)) for n, o in SAMPLES)
    return trial.prepare(root, ("ledger.cpp", "ledger.rs"), COMMANDS, samples,
                         families=FAMILIES, queries=QUERIES, seed=SEED)


def labels():
    for build, n, order in product(BUILDS, SIZES, ORDERS):
        yield f"{build}/{n}/{order}"


def schedule(cpu):
    return trial.four_build_schedule(cpu, BUILDS, SAMPLES)


def comparisons(timings):
    def methods(compilers):
        pairs = ((f"{c}-direct/{n}/{o}", f"{c}-cached/{n}/{o}") for c, n, o in product(compilers, SIZES, ORDERS))
        return trial.contrasts(timings, pairs, choices=True)

    orders = ((f"{b}/{n}/ordered", f"{b}/{n}/shuffled") for b, n in product(BUILDS, SIZES))
    sizes = ((f"{b}/{n}/{o}", f"{b}/{m}/{o}") for b, (n, m), o in product(BUILDS, pairwise(SIZES), ORDERS))
    return dict(methods=methods(COMPILERS), by_compiler={c: methods([c]) for c in COMPILERS},
                orders=trial.contrasts(timings, orders), sizes=trial.contrasts(timings, sizes))


STUDY = trial.Study(INPUTS, ARCHIVE, REGISTRATION, PIN, dict(base=trial.CONTROL, plus=trial.CURSORS),
                    COMMANDS, prepare, schedule, labels, comparisons, isolated_timer=True)


if __name__ == "__main__":
    trial.command_line(STUDY, __doc__)
