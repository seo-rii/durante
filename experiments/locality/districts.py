"""Count mutually reachable ordered pairs in local or unrestricted directed graphs."""
from itertools import product

from . import default_model as model, walk_measure as trial
from collect import require


SEED = 0xDAC72026
SIZES = (2048, 16384, 65536)
LOCAL = 32
ORDERS = ("local", "global")
SAMPLES = tuple(product(SIZES, ORDERS))
COMPILERS = ("gcc", "rust")
METHODS = ("kosaraju", "tarjan")
BUILDS = tuple(f"{c}-{m}" for c, m in product(COMPILERS, METHODS))
INPUTS = model.HERE / "districts-inputs.json.gz"
ARCHIVE = model.HERE / "districts.json.gz"
REGISTRATION = "8a5481e22ea42243de88837d73726abcce1d45634bf1f55c32af2cff47138a29"
PIN = "3bf3c3594ea423b520a1fe3558ec0b9aa68fd220d831c5d2fa339dd484c6bc48"


def mutual_pairs(n, width, state):
    """Use Gabow's path-based search to group the unresolved vertices into components."""
    require(all(type(x) is int for x in (n, width, state)) and 1 <= width <= n <= 65536
            and n % width == 0 and 0 <= state < 2**32, "invalid graph parameters")

    def draw():
        nonlocal state
        state = (1664525 * state + 1013904223) % 2**32
        return (state * width) >> 32

    arcs = [[u - u % width + draw() for _ in range(3)] for u in range(n)]
    position = [None] * n
    pending, roots, dfs = [], [], []

    def visit(u):
        position[u] = len(pending)
        roots.append(position[u])
        pending.append(u)
        dfs.append((u, iter(arcs[u])))

    total = 0
    for start in range(n):
        if position[start] is not None:
            continue
        visit(start)
        while dfs:
            u, edges = dfs[-1]
            v = next(edges, None)
            if v is None:
                dfs.pop()
                if position[u] == roots[-1]:
                    first = roots.pop()
                    total += (len(pending) - first) ** 2
                    while len(pending) > first:
                        position[pending.pop()] = n
            elif position[v] is None:
                visit(v)
            else:
                # An arc to an unresolved vertex merges all intervening suffixes.
                # Completed components have position n and cannot merge again.
                while roots[-1] > position[v]:
                    roots.pop()
    return total


def generate(n, order):
    require(type(n) is int and (n, order) in SAMPLES, "unknown graph sample")
    width = LOCAL if order == "local" else n
    answer = mutual_pairs(n, width, SEED)
    return f"{n} {width} {SEED}\n".encode("ascii"), f"{answer}\n".encode("ascii")


COMMANDS = trial.solver_commands("districts", METHODS)


def prepare(root):
    samples = ((f"{n}/{o}", *generate(n, o)) for n, o in SAMPLES)
    return trial.prepare(root, ("districts.cpp", "districts.rs"), COMMANDS, samples,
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
