"""Compare deque and heap shortest paths while changing graph layout and tolls."""
from array import array
from functools import lru_cache
from itertools import product
from random import Random
import sys

from . import default_model as model, walk_measure as trial
from collect import require


SEED = 0x42B5D3A7
RADIUS = 512
SIZES = (4096, 32768, 196608)
DEGREES = (4, 10)
LAYOUTS = ("local", "permuted", "cheap")
COMPILERS = ("gcc", "clang")
METHODS = ("deque", "heap")
BUILDS = tuple(f"{c}-{m}" for c, m in product(COMPILERS, METHODS))
SAMPLES = tuple(product(SIZES, DEGREES, LAYOUTS))
INPUTS = model.HERE / "frontier-inputs.json.gz"
ARCHIVE = model.HERE / "frontier.json.gz"
REGISTRATION = "9bd046ba59195eacba8ba497cb3d286a59888dedb59a5936c015ae4ea7dc3431"
PIN = "493f5f6ddfddbb8f2a628dee44a23740c79f4d1fadde3c2c69884eb02e9482ac"


@lru_cache(maxsize=1)
def roads(n):
    """One list of ten destinations and three-bit tickets per vertex."""
    rng = Random(SEED ^ n)
    span = min(RADIUS, (n - 1) // 2)
    offsets = [*range(-span, 0), *range(2, span + 1)]
    edges = array("I")
    for u in range(n):
        # The ring edge makes the graph strongly connected at either degree.
        for delta in (1, *rng.sample(offsets, max(DEGREES) - 1)):
            edges.append(((u + delta) % n << 3) | rng.getrandbits(3))
    return edges


def answer(sources, edges, degree):
    """Close each toll layer under free travel before entering the next one."""
    n = len(edges) // degree
    total = 0
    for source in sources:
        reached = bytearray(n)
        layer = array("I", [source])
        cost = 0
        while layer:
            later = array("I")
            # Iteration includes newly appended free destinations.
            for u in layer:
                if reached[u]:
                    continue
                reached[u] = 1
                total += cost
                for edge in edges[u*degree:(u+1)*degree]:
                    v = edge >> 1
                    if not reached[v]:
                        (later if edge & 1 else layer).append(v)
            cost += 1
            layer = later
        require(all(reached), "unreachable vertex")
    return f"{total}\n".encode()


@lru_cache(maxsize=1)
def graph(n, degree, cheap):
    sources = array("I", [0, n // 3, 2 * n // 3])
    tickets = roads(n)
    width = max(DEGREES)
    edges = array("I")
    threshold = 4 if cheap else 1
    for i in range(0, len(tickets), width):
        for ticket in tickets[i:i+degree]:
            edges.append(((ticket >> 3) << 1) | ((ticket & 7) >= threshold))
    return sources, edges, answer(sources, edges, degree)


def generate(n, degree, layout):
    require((n, degree, layout) in SAMPLES, "unknown frontier sample")
    sources, edges, expected = graph(n, degree, layout == "cheap")
    if layout == "permuted":
        ids = list(range(n))
        Random(SEED ^ n ^ 0xffffffff).shuffle(ids)
        sources = array("I", (ids[u] for u in sources))
        mapped = array("I", [0]) * len(edges)
        for u, v in enumerate(ids):
            for j in range(degree):
                edge = edges[u * degree + j]
                mapped[v * degree + j] = (ids[edge >> 1] << 1) | (edge & 1)
        edges = mapped
    words = array("I", [n, degree, len(sources)]) + sources + edges
    require(words.itemsize == 4, "requires 32-bit unsigned words")
    if sys.byteorder != "little":
        words.byteswap()
    return words.tobytes(), expected


def command(build):
    compiler, method = build.split("-")
    return ["g++" if compiler == "gcc" else "clang++", "-std=c++20", "-O2", "-static", "-Wall", "-Wextra",
            "-Werror", *(["-DHEAP"] if method == "heap" else []), "frontier.cpp"]


COMMANDS = {b: command(b) for b in BUILDS}


def prepare(root):
    samples = ((f"{n}/{d}/{layout}", *generate(n, d, layout)) for n, d, layout in SAMPLES)
    return trial.prepare(root, ("frontier.cpp",), COMMANDS, samples, seed=SEED, radius=RADIUS)


def labels():
    for build in BUILDS:
        for n, d, layout in SAMPLES:
            yield f"{build}/{n}/{d}/{layout}"


def schedule(cpu):
    return trial.four_build_schedule(cpu, BUILDS, SAMPLES)


def comparisons(timings):
    def methods(compilers):
        pairs = ((f"{c}-deque/{n}/{d}/{layout}", f"{c}-heap/{n}/{d}/{layout}")
                 for c in compilers for n, d, layout in SAMPLES)
        return trial.contrasts(timings, pairs, choices=True)

    def layouts(builds, second):
        pairs = ((f"{b}/{n}/{d}/local", f"{b}/{n}/{d}/{second}")
                 for b, n, d in product(builds, SIZES, DEGREES))
        return trial.contrasts(timings, pairs)

    densities = ((f"{b}/{n}/4/{layout}", f"{b}/{n}/10/{layout}")
                 for b, n, layout in product(BUILDS, SIZES, LAYOUTS))
    return dict(methods=methods(COMPILERS), by_compiler={c: methods([c]) for c in COMPILERS},
                layouts=layouts(BUILDS, "permuted"), by_build={b: layouts([b], "permuted") for b in BUILDS},
                weights=layouts(BUILDS, "cheap"), densities=trial.contrasts(timings, densities))


STUDY = trial.Study(INPUTS, ARCHIVE, REGISTRATION, PIN, dict(base=trial.CONTROL, plus=trial.ADAPTIVE),
                    COMMANDS, prepare, schedule, labels, comparisons)


if __name__ == "__main__":
    trial.command_line(STUDY, __doc__)
