"""Sum shortest-path costs on a ring with local or long-range weighted arcs."""
from functools import lru_cache
from itertools import product

from . import default_model as model, walk_measure as trial
from collect import require


SEED = 0x17AC2026
SIZES = (2048, 16384, 65536)
LOCAL = 16
ORDERS = ("local", "global")
SAMPLES = tuple(product(SIZES, ORDERS))
COMPILERS = ("gcc", "rust")
METHODS = ("heap", "dial")
BUILDS = tuple(f"{c}-{m}" for c, m in product(COMPILERS, METHODS))
INPUTS = model.HERE / "routecost-inputs.json.gz"
ARCHIVE = model.HERE / "routecost.json.gz"
REGISTRATION = "e40617f31adc72a6a5a67e3a3b5aac3a54df7b04ca5be769224fa52efe980f1d"
PIN = "795478dc156cba59882a8d2e8ad3299343878ccf6ff998c64aad3e528c4ec7e5"


@lru_cache(maxsize=len(SAMPLES), typed=True)
def shortest_sum(n, span, seed):
    """Scan improved vertices in ring order until no edge can shorten a path."""
    require(all(type(x) is int for x in (n, span, seed)) and 3 <= n <= 65536
            and 1 <= span <= n - 2 and 0 <= seed < 2**32, "invalid route parameters")

    def draw(width):
        nonlocal seed
        seed = (1664525 * seed + 1013904223) % 2**32
        return seed * width // 2**32

    # Each vertex has its successor and three jumps of 2..span+1, with replacement.
    roads = []
    for u in range(n):
        outgoing = [((u + 1) % n, draw(32) + 1)]
        for _ in range(3):
            outgoing.append(((u + 2 + draw(span)) % n, draw(32) + 1))
        roads.append(outgoing)

    distance = [32 * n] * n
    distance[0] = 0
    active = bytearray(n)
    active[0] = 1
    while any(active):
        for u in range(n):
            if not active[u]:
                continue
            active[u] = 0
            for v, toll in roads[u]:
                cost = distance[u] + toll
                if cost < distance[v]:
                    distance[v] = cost
                    active[v] = 1
    return sum(distance)


def generate(n, order):
    require(type(n) is int and (n, order) in SAMPLES, "unknown route sample")
    span = LOCAL if order == "local" else n - 2
    answer = shortest_sum(n, span, SEED)
    return f"{n} {span} {SEED}\n".encode("ascii"), f"{answer}\n".encode("ascii")


COMMANDS = trial.solver_commands("routecost", METHODS)


def prepare(root):
    samples = ((f"{n}/{o}", *generate(n, o)) for n, o in SAMPLES)
    return trial.prepare(root, ("routecost.cpp", "routecost.rs"), COMMANDS, samples,
                         local=LOCAL, seed=SEED)


def labels():
    for build, n, order in product(BUILDS, SIZES, ORDERS):
        yield f"{build}/{n}/{order}"


def schedule(cpu):
    return trial.four_build_schedule(cpu, BUILDS, SAMPLES)


def comparisons(timings):
    return trial.solver_comparisons(timings, METHODS, SIZES, ORDERS)


STUDY = trial.Study(INPUTS, ARCHIVE, REGISTRATION, PIN, dict(base=trial.CONTROL, plus=trial.DISPATCH),
                    COMMANDS, prepare, schedule, labels, comparisons, isolated_timer=True)


if __name__ == "__main__":
    trial.command_line(STUDY, __doc__)
