"""Classify binary keys on the same tree in breadth-first and preorder layouts.

Logical node 1 is the root. Children of u are 2u and 2u+1. At u
reverse their slots if u mod 5 is 2 or 4. The next key bit selects
the slot, most significant first. Leaves are at the final depth or
one level earlier when their logical number is divisible by three.
Sum the one-based query number times the final node, and count all
edges traversed. Input specifies depth, query count, the number of
varying low bits in a key and the initial xorshift32 state.
"""
from functools import lru_cache
from itertools import product

from . import default_model as model, walk_measure as trial
from collect import require

SEED = 0x6BAC271D
COUNT = 131072
SIZES = (8, 14, 19)
ORDERS = ("local", "global")
SAMPLES = tuple(product(SIZES, ORDERS))
COMPILERS = ("gcc", "rust")
METHODS = ("breadth", "preorder")
COMMANDS = trial.solver_commands("branch_layout", METHODS)
BUILDS = tuple(COMMANDS)
INPUTS = model.HERE / "branch-layout-inputs.json.gz"
ARCHIVE = model.HERE / "branch-layout.json.gz"
REGISTRATION = "df10d950166a04604b768bed9dc4df1deada86c2f572d85c0a16c95247979d0f"
PIN = "21c91bd5ff7043d0236901cfa2a0b5724990d99d4f9cb5bcf529c0d8f24de0ca"


def classify(depth, count, bits, seed):
    """Compute the logical path directly, without creating either tree layout."""
    require(all(type(n) is int for n in (depth, count, bits, seed)) and 2 <= depth <= 19
            and 1 <= count <= 131072 and 0 <= bits <= depth and 0 < seed < 2**32,
            "invalid decision tree parameters")
    total = edges = 0
    for i in range(1, count + 1):
        seed ^= (seed << 13) & 0xffffffff
        seed ^= seed >> 17
        seed ^= (seed << 5) & 0xffffffff
        key = seed % (1 << bits)
        node = 1
        for shift in reversed(range(depth)):
            slot = (key >> shift) & 1
            node = 2 * node + (slot ^ (node % 5 in (2, 4)))
            if shift == 1 and node % 3 == 0:
                break
        edges += depth - shift
        total += i * node
    return total, edges


@lru_cache(maxsize=len(SAMPLES), typed=True)
def generate(depth, order):
    require(type(depth) is int and (depth, order) in SAMPLES, "unknown decision tree sample")
    bits = 6 if order == "local" else depth
    result = classify(depth, COUNT, bits, SEED)
    return f"{depth} {COUNT} {bits} {SEED}\n".encode(), b"%d %d\n" % result


def prepare(root):
    samples = ((f"{d}/{o}", *generate(d, o)) for d, o in SAMPLES)
    return trial.prepare(root, ("branch_layout.cpp", "branch_layout.rs"), COMMANDS, samples,
                         local=6, seed=SEED, count=COUNT)


def labels():
    for build, depth, order in product(BUILDS, SIZES, ORDERS):
        yield f"{build}/{depth}/{order}"


def schedule(cpu):
    return trial.four_build_schedule(cpu, BUILDS, SAMPLES)


def comparisons(timings):
    return trial.solver_comparisons(timings, METHODS, SIZES, ORDERS)


STUDY = trial.Study(INPUTS, ARCHIVE, REGISTRATION, PIN, dict(base=trial.CONTROL, plus=trial.DISPATCH),
                    COMMANDS, prepare, schedule, labels, comparisons, isolated_timer=True)


if __name__ == "__main__":
    trial.command_line(STUDY, __doc__)
