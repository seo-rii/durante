"""Compare two layouts of the same four-symbol finite automaton.

The seed selects the starting state and the digit stream. Each group of
width states tracks the remainder of the starting state extended by the
digits read so far in base four. Add each state after its transition.
"""
from functools import lru_cache
from itertools import product

from . import walk_measure as trial
from collect import require


SEED = 0xD41A2306
STEPS = 1 << 20
SIZES = (4096, 131072, 1048576)
LOCAL = 256
ORDERS = ("local", "global")
SAMPLES = tuple(product(SIZES, ORDERS))
COMPILERS = ("gcc", "rust")
METHODS = ("rows", "columns")
BUILDS = tuple(f"{c}-{m}" for c, m in product(COMPILERS, METHODS))
COMMANDS = trial.solver_commands("automaton", METHODS)
REGISTRATION = "fa246c73061e234ddd7f3067671704632d6734a8a55d0a3108e774b2b42213f9"


@lru_cache(maxsize=len(SAMPLES), typed=True)
def walk(n, width, steps, seed):
    """Compute the remainder directly, tracking distinct states in one byte each."""
    require(all(type(v) is int for v in (n, width, steps, seed)) and 1 <= width <= n <= 1048576
            and n % width == 0 and 0 <= steps <= 1048576 and 0 <= seed < 2**32,
            "invalid automaton parameters")
    group, remainder = divmod(seed % n, width)
    base = group * width
    total = steps * base
    visited = bytearray(width)
    for _ in range(steps):
        seed = (1664525 * seed + 1013904223) % 2**32
        remainder = (4 * remainder + (seed >> 30)) % width
        total += remainder
        visited[remainder] = 1
    return total, base + remainder, sum(visited)


def generate(n, order):
    require(type(n) is int and (n, order) in SAMPLES, "unknown automaton sample")
    width = LOCAL if order == "local" else n
    total, last, _ = walk(n, width, STEPS, SEED)
    return f"{n} {width} {STEPS} {SEED}\n".encode("ascii"), f"{total} {last}\n".encode("ascii")


def prepare(root):
    samples = ((f"{n}/{order}", *generate(n, order)) for n, order in SAMPLES)
    return trial.prepare(root, ("automaton.cpp", "automaton.rs"), COMMANDS, samples,
                         local=LOCAL, seed=SEED, steps=STEPS)


def labels():
    for build, n, order in product(BUILDS, SIZES, ORDERS):
        yield f"{build}/{n}/{order}"
