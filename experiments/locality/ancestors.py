"""Online ancestor queries by direct parent walks or binary lifting."""
from functools import lru_cache
from itertools import pairwise, product

from . import default_model as model, walk_measure as trial
from collect import require


NODES = 262144
QUERIES = 65536
SEED = 3141592653
SIZES = (1, 32, 256)
ORDERS = ("ordered", "shuffled")
SAMPLES = tuple(product(SIZES, ORDERS))
COMPILERS = ("gcc", "rust")
METHODS = ("walk", "lift")
BUILDS = tuple(f"{c}-{m}" for c, m in product(COMPILERS, METHODS))
INPUTS = model.HERE / "ancestors-inputs.json.gz"
ARCHIVE = model.HERE / "ancestors.json.gz"
REGISTRATION = "a34d2a962bade4930b463ab515e9c26a1d0afdbeee2ef95c1ed60326a078b49a"
PIN = "7144c5cdce8c3c3f3ada08bdb2cd994b372fda13920636cd0084c68b2fa99425"


def ancestors(nodes, queries, distance, seed):
    """Compute each answer in logical numbering by subtracting within a branch."""
    require(type(nodes) is int and 1 <= nodes <= NODES and nodes.bit_count() == 1
            and type(queries) is int and 1 <= queries <= QUERIES
            and type(distance) is int and 1 <= distance <= 256 and distance.bit_count() == 1
            and type(seed) is int and 0 <= seed < 2**32, "invalid ancestor parameters")
    state = seed
    previous = roots = total = 0
    for i in range(queries):
        state = (1103515245 * state + 12345) % 2**32
        node = ((state >> 14) ^ previous) % nodes
        code = (40503 * i + seed) % 65536
        steps = 1 + (code ^ (code >> 7)) % distance
        previous = node - steps if steps <= node % 512 else 0
        roots += previous == 0
        total += (i + 1) * previous
    return roots, total


@lru_cache(maxsize=len(SIZES))
def expected(distance):
    roots, total = ancestors(NODES, QUERIES, distance, SEED)
    return f"{roots} {total}\n".encode("ascii")


def generate(distance, order):
    require(type(distance) is int and (distance, order) in SAMPLES, "unknown ancestor sample")
    text = f"{NODES} {QUERIES} {distance} {SEED} {ORDERS.index(order)}\n"
    return text.encode("ascii"), expected(distance)


def command(build):
    compiler, method = build.split("-")
    if compiler == "rust":
        return ["rustc", "--edition", "2024", "-O", "-Dwarnings",
                *(["--cfg", "lift"] if method == "lift" else []), "ancestors.rs"]
    return ["g++", "-std=c++20", "-O2", "-static", "-Wall", "-Wextra", "-Werror",
            *(["-DLIFT"] if method == "lift" else []), "ancestors.cpp"]


COMMANDS = {b: command(b) for b in BUILDS}


def prepare(root):
    samples = ((f"{n}/{o}", *generate(n, o)) for n, o in SAMPLES)
    return trial.prepare(root, ("ancestors.cpp", "ancestors.rs"), COMMANDS, samples,
                         nodes=NODES, queries=QUERIES, seed=SEED)


def labels():
    for build, n, order in product(BUILDS, SIZES, ORDERS):
        yield f"{build}/{n}/{order}"


def schedule(cpu):
    return trial.four_build_schedule(cpu, BUILDS, SAMPLES)


def comparisons(timings):
    def methods(compilers):
        pairs = ((f"{c}-walk/{n}/{o}", f"{c}-lift/{n}/{o}") for c, n, o in product(compilers, SIZES, ORDERS))
        return trial.contrasts(timings, pairs, choices=True)

    orders = ((f"{b}/{n}/ordered", f"{b}/{n}/shuffled") for b, n in product(BUILDS, SIZES))
    sizes = ((f"{b}/{n}/{o}", f"{b}/{m}/{o}") for b, (n, m), o in product(BUILDS, pairwise(SIZES), ORDERS))
    return dict(methods=methods(COMPILERS), by_compiler={c: methods([c]) for c in COMPILERS},
                orders=trial.contrasts(timings, orders), sizes=trial.contrasts(timings, sizes))


STUDY = trial.Study(INPUTS, ARCHIVE, REGISTRATION, PIN, dict(base=trial.CONTROL, plus=trial.RESIDENT),
                    COMMANDS, prepare, schedule, labels, comparisons, isolated_timer=True)


if __name__ == "__main__":
    trial.command_line(STUDY, __doc__)
