"""Accumulate transition scores while updating a rolling checksum.

Start at seed modulo n. Read the high two bits of each successive
xorshift32(13, 17, 5) output as symbol d. In the current group of
width states, replace offset r by (31*r + d + 1) modulo width.
A transition from u to v emits the low 32 bits of (u+1)*(v+1)+d+1.
Report the sum of the emissions and the final state.
"""
from functools import lru_cache
from itertools import product

from . import walk_measure as trial
from collect import require


SEED = 0xA1B2F3D5
STEPS = 786432
SIZES = (4096, 16384, 524288)
LOCAL = 128
ORDERS = ("local", "global")
SAMPLES = tuple(product(SIZES, ORDERS))
METHODS = ("records", "separate")
COMMANDS = trial.solver_commands("transducer", METHODS)
BUILDS = tuple(COMMANDS)
REGISTRATION = "eba30ce604dc5e1e783c1ed7620031acd6e97b04dd1b95e1fab6965131acb7fb"


@lru_cache(maxsize=1)
def _symbols(seed, steps):
    stream = bytearray(steps)
    for i in range(steps):
        seed ^= (seed << 13) & 0xffffffff
        seed ^= seed >> 17
        seed ^= (seed << 5) & 0xffffffff
        stream[i] = seed >> 30
    return bytes(stream)


@lru_cache(maxsize=len(SAMPLES), typed=True)
def walk(n, width, steps, seed):
    """Compute only the transitions taken and count distinct source states."""
    require(all(type(x) is int for x in (n, width, steps, seed))
            and 1 <= width <= n <= 524288 and n % width == 0
            and 0 <= steps <= 1048576 and 0 < seed < 2**32, "invalid transducer parameters")
    group, offset = divmod(seed % n, width)
    base = group * width
    seen = bytearray(width)
    score = 0
    for digit in _symbols(seed, steps):
        seen[offset] = 1
        nxt = (31 * offset + digit + 1) % width
        score += ((base + offset + 1) * (base + nxt + 1) + digit + 1) % 2**32
        offset = nxt
    return score, base + offset, sum(seen)


def generate(n, order):
    require(type(n) is int and (n, order) in SAMPLES, "unknown transducer sample")
    width = LOCAL if order == "local" else n
    total, last, _ = walk(n, width, STEPS, SEED)
    return f"{n} {width} {STEPS} {SEED}\n".encode("ascii"), f"{total} {last}\n".encode("ascii")


def prepare(root):
    samples = ((f"{n}/{order}", *generate(n, order)) for n, order in SAMPLES)
    return trial.prepare(root, ("transducer.cpp", "transducer.rs"), COMMANDS, samples,
                         local=LOCAL, seed=SEED, steps=STEPS)


def labels():
    for build, n, order in product(BUILDS, SIZES, ORDERS):
        yield f"{build}/{n}/{order}"
