"""Find owners of consecutive ticket ranges using search or an offline sweep."""
from functools import lru_cache
from itertools import pairwise, product

from . import default_model as model, walk_measure as trial
from collect import require


SEED = 0x61C88647
QUERIES = 1 << 18
SIZES = (1 << 12, 1 << 17, 1 << 20)
ORDERS = ("clustered", "dispersed")
SAMPLES = tuple(product(SIZES, ORDERS))
COMPILERS = ("gcc", "rust")
METHODS = ("search", "sweep")
BUILDS = tuple(f"{c}-{m}" for c, m in product(COMPILERS, METHODS))
INPUTS = model.HERE / "tickets-inputs.json.gz"
ARCHIVE = model.HERE / "tickets.json.gz"
REGISTRATION = "12e1a58406e7fc65b04ade2691f16290071c7da6938cfc33b7594804b1902e51"
PIN = "7c7d7ccb11f89ae122760187908c42653828e3c1164a0d7c009bb546824a9bca"


def mix(x):
    x = ((x ^ (x >> 16)) * 0x7feb352d) % 2**32
    x = ((x ^ (x >> 15)) * 0x846ca68b) % 2**32
    return x ^ (x >> 16)


def owner(ticket, seed):
    """Every pair covers 65,536 tickets, including pairs with one empty owner."""
    p, offset = divmod(ticket, 65536)
    split = (mix(seed ^ (2**31 + p)) % 9) * 8192
    return 2 * p + (1 if offset < split else 2)


@lru_cache(maxsize=len(SIZES), typed=True)
def totals(n, q, seed):
    """Visit each query once and invert the permutation to get its other position."""
    require(type(n) is int and 2 <= n <= 2**20 and n.bit_count() == 1
            and type(q) is int and 64 <= q <= 2**18 and q.bit_count() == 1
            and type(seed) is int and 0 <= seed < 2**32, "invalid ticket parameters")
    segment = n * 512
    inverse = pow(0x9e3779b9, -1, q)
    total = clustered = dispersed = 0
    for j in range(q):
        t = (j * 64 // q) * segment + mix(seed ^ j) % segment
        answer = owner(t, seed)
        total += answer
        clustered += answer * (j + 1)
        dispersed += answer * ((j * inverse) % q + 1)
    return total, (clustered, dispersed)


def generate(n, order):
    require(type(n) is int and (n, order) in SAMPLES, "unknown ticket sample")
    k = ORDERS.index(order)
    total, weighted = totals(n, QUERIES, SEED)
    return f"{n} {QUERIES} {k} {SEED}\n".encode("ascii"), f"{total} {weighted[k]}\n".encode("ascii")


def command(build):
    compiler, method = build.split("-")
    if compiler == "rust":
        return ["rustc", "--edition", "2024", "-O", "-Dwarnings",
                *(["--cfg", "sweep"] if method == "sweep" else []), "tickets.rs"]
    return ["g++", "-std=c++20", "-O2", "-static", "-Wall", "-Wextra", "-Werror",
            *(["-DSWEEP"] if method == "sweep" else []), "tickets.cpp"]


COMMANDS = {b: command(b) for b in BUILDS}


def prepare(root):
    samples = ((f"{n}/{o}", *generate(n, o)) for n, o in SAMPLES)
    return trial.prepare(root, ("tickets.cpp", "tickets.rs"), COMMANDS, samples, queries=QUERIES, seed=SEED)


def labels():
    for build, n, order in product(BUILDS, SIZES, ORDERS):
        yield f"{build}/{n}/{order}"


def schedule(cpu):
    return trial.four_build_schedule(cpu, BUILDS, SAMPLES)


def comparisons(timings):
    def methods(compilers):
        pairs = ((f"{c}-search/{n}/{o}", f"{c}-sweep/{n}/{o}") for c, n, o in product(compilers, SIZES, ORDERS))
        return trial.contrasts(timings, pairs, choices=True)

    orders = ((f"{b}/{n}/clustered", f"{b}/{n}/dispersed") for b, n in product(BUILDS, SIZES))
    sizes = ((f"{b}/{n}/{o}", f"{b}/{m}/{o}") for b, (n, m), o in product(BUILDS, pairwise(SIZES), ORDERS))
    return dict(methods=methods(COMPILERS), by_compiler={c: methods([c]) for c in COMPILERS},
                orders=trial.contrasts(timings, orders), sizes=trial.contrasts(timings, sizes))


STUDY = trial.Study(INPUTS, ARCHIVE, REGISTRATION, PIN, dict(base=trial.CONTROL, plus=trial.LAYOUT),
                    COMMANDS, prepare, schedule, labels, comparisons, isolated_timer=True)


if __name__ == "__main__":
    trial.command_line(STUDY, __doc__)
