"""Minimum spanning trees on a ring with sparse or dense chords."""
from functools import lru_cache
from itertools import pairwise, product

from . import default_model as model, walk_measure as trial
from collect import require


SEED = 0x54A73C1D
SIZES = (2048, 8192, 32768)
ORDERS = ("sparse", "dense")
WIDTHS = (2, 24)
SAMPLES = tuple(product(SIZES, ORDERS))
COMPILERS = ("gcc", "rust")
METHODS = ("kruskal", "prim")
BUILDS = tuple(f"{c}-{m}" for c, m in product(COMPILERS, METHODS))
INPUTS = model.HERE / "junctions-inputs.json.gz"
ARCHIVE = model.HERE / "junctions.json.gz"
REGISTRATION = "1594ebd4f2a05daa0e3a96052a74de57e7661b81287bbc276ea0207ae2ca6aa0"
PIN = "fc10deaf3d39320bf9a44cf381d76ef2acd93af883cf3f5111f44a47ddf2dfd5"


def edges(n, k, seed):
    """Generate the ring first. Sparse edges retain their weights in the dense graph."""
    require(type(n) is int and 4 <= n <= 32768 and n.bit_count() == 1
            and type(k) is int and 1 <= k <= min(n // 4, 24)
            and type(seed) is int and 0 <= seed < 2**32, "invalid junction parameters")
    for j in range(k):
        distance = 1 + (j * 0x9e3779b9) % (n // 4)
        for u in range(n):
            x = (seed ^ (32 * u + j)) * 0x7feb352d % 2**32
            x = (x ^ (x >> 16)) * 0x846ca68b % 2**32
            yield x ^ (x >> 15), u, (u + distance) % n


def tree(n, k, seed):
    """Borůvka contraction. Distinct weights make every chosen edge mandatory."""
    # Packed comparisons keep the original endpoints and avoid copying
    # a graph of Python tuples during contraction.
    packed = [(w << 32) | (u << 16) | v for w, u, v in edges(n, k, seed)]
    component = list(range(n))
    count = n
    total = peak = 0
    while count > 1:
        cheapest = [1 << 64] * count
        for edge in packed:
            a = component[(edge >> 16) & 65535]
            b = component[edge & 65535]
            if a != b:
                if edge < cheapest[a]:
                    cheapest[a] = edge
                if edge < cheapest[b]:
                    cheapest[b] = edge

        links = [[] for _ in range(count)]
        chosen = set(cheapest)
        require((1 << 64) not in chosen, "disconnected graph")
        for edge in chosen:
            w = edge >> 32
            total += w
            peak = max(peak, w)
            a = component[(edge >> 16) & 65535]
            b = component[edge & 65535]
            links[a].append(b)
            links[b].append(a)

        # Flood each connected part of the chosen forest, contracting
        # all its edges in a single round without union-find.
        groups = [-1] * count
        new_count = 0
        for start in range(count):
            if groups[start] >= 0:
                continue
            groups[start] = new_count
            stack = [start]
            while stack:
                for v in links[stack.pop()]:
                    if groups[v] < 0:
                        groups[v] = new_count
                        stack.append(v)
            new_count += 1
        require(count - new_count == len(chosen), "cycle in minimum cuts")
        component = [groups[c] for c in component]
        count = new_count
    return total, peak


@lru_cache(maxsize=len(SAMPLES), typed=True)
def generate(n, order):
    require(type(n) is int and (n, order) in SAMPLES, "unknown junction sample")
    k = WIDTHS[ORDERS.index(order)]
    total, peak = tree(n, k, SEED)
    return f"{n} {k} {SEED}\n".encode("ascii"), f"{total} {peak}\n".encode("ascii")


def command(build):
    compiler, method = build.split("-")
    if compiler == "rust":
        return ["rustc", "--edition", "2024", "-O", "-Dwarnings",
                *(["--cfg", "prim"] if method == "prim" else []), "junctions.rs"]
    return ["g++", "-std=c++20", "-O2", "-static", "-Wall", "-Wextra", "-Werror",
            *(["-DPRIM"] if method == "prim" else []), "junctions.cpp"]


COMMANDS = {b: command(b) for b in BUILDS}


def prepare(root):
    samples = ((f"{n}/{o}", *generate(n, o)) for n, o in SAMPLES)
    return trial.prepare(root, ("junctions.cpp", "junctions.rs"), COMMANDS, samples, widths=list(WIDTHS), seed=SEED)


def labels():
    for build, n, order in product(BUILDS, SIZES, ORDERS):
        yield f"{build}/{n}/{order}"


def schedule(cpu):
    return trial.four_build_schedule(cpu, BUILDS, SAMPLES)


def comparisons(timings):
    def methods(compilers):
        pairs = ((f"{c}-kruskal/{n}/{o}", f"{c}-prim/{n}/{o}") for c, n, o in product(compilers, SIZES, ORDERS))
        return trial.contrasts(timings, pairs, choices=True)

    orders = ((f"{b}/{n}/sparse", f"{b}/{n}/dense") for b, n in product(BUILDS, SIZES))
    sizes = ((f"{b}/{n}/{o}", f"{b}/{m}/{o}") for b, (n, m), o in product(BUILDS, pairwise(SIZES), ORDERS))
    return dict(methods=methods(COMPILERS), by_compiler={c: methods([c]) for c in COMPILERS},
                orders=trial.contrasts(timings, orders), sizes=trial.contrasts(timings, sizes))


STUDY = trial.Study(INPUTS, ARCHIVE, REGISTRATION, PIN, dict(base=trial.CONTROL, plus=trial.TRAVERSAL),
                    COMMANDS, prepare, schedule, labels, comparisons, isolated_timer=True)


if __name__ == "__main__":
    trial.command_line(STUDY, __doc__)
