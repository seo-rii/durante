"""Count strict inversions with a merge sort and a Fenwick tree on the same ranks."""
from array import array
from itertools import pairwise, product
from random import Random
import sys

from . import default_model as model, walk_measure as trial
from collect import require


SEED = 0x129AC08D
LIMIT = 64
SIZES = (16384, 65536, 262144)
DOMAINS = ("wide", "limited")
ORDERS = ("sorted", "nearly", "reverse", "random")
COMPILERS = ("gcc", "clang")
METHODS = ("merge", "fenwick")
BUILDS = tuple(f"{c}-{m}" for c, m in product(COMPILERS, METHODS))
SAMPLES = tuple(product(SIZES, DOMAINS, ORDERS))
INPUTS = model.HERE / "ranking-inputs.json.gz"
ARCHIVE = model.HERE / "ranking.json.gz"
REGISTRATION = "1d937d16604fa26a6b20e1e67dc7ced402590dc9b58a5f6416dd569128ea9fde"
PIN = "5c99a814fe3edcbdc9de4f51c8630d88a21cc3ee4d5e0fe98cf5732fe8e7417a"


def answer(keys):
    """Count each inversion at the most significant bit where its ranks differ."""
    n = len(keys)
    total = 0
    for bit in range((n - 1).bit_length()):
        ones = [0] * (((n - 1) >> (bit + 1)) + 1)
        for x in keys:
            part = (x - 1) >> bit
            prefix = part >> 1
            if part & 1:
                ones[prefix] += 1
            else:
                total += ones[prefix]
    return f"{total}\n".encode()


def generate(n, domain, order):
    require((n, domain, order) in SAMPLES, "unknown ranking sample")
    rng = Random(SEED ^ n)
    keys = [1, 1, n, n] + [rng.randrange(1, n + 1) for _ in range(n - 4)]
    keys.sort()
    if order == "nearly":
        positions = rng.sample(range(n), 2 * (n // 64))
        for i, j in zip(positions[::2], positions[1::2], strict=True):
            keys[i], keys[j] = keys[j], keys[i]
    elif order == "reverse":
        keys.reverse()
    elif order == "random":
        rng.shuffle(keys)
    # Bucket after permuting so each wide/limited pair uses identical positions.
    if domain == "limited":
        keys = [1 + (x - 1) * LIMIT // n for x in keys]
    words = array("I", [n])
    words.extend(keys)
    require(words.itemsize == 4, "requires 32-bit unsigned words")
    if sys.byteorder != "little":
        words.byteswap()
    return words.tobytes(), answer(keys)


def command(build):
    compiler, method = build.split("-")
    return ["g++" if compiler == "gcc" else "clang++", "-std=c++20", "-O2", "-static", "-Wall", "-Wextra",
            "-Werror", *(["-DFENWICK"] if method == "fenwick" else []), "ranking.cpp"]


COMMANDS = {b: command(b) for b in BUILDS}


def prepare(root):
    samples = ((f"{n}/{d}/{o}", *generate(n, d, o)) for n, d, o in SAMPLES)
    return trial.prepare(root, ("ranking.cpp",), COMMANDS, samples, seed=SEED, limit=LIMIT)


def labels():
    for build in BUILDS:
        for n, d, o in SAMPLES:
            yield f"{build}/{n}/{d}/{o}"


def schedule(cpu):
    return trial.four_build_schedule(cpu, BUILDS, SAMPLES)


def comparisons(timings):
    def methods(compilers):
        pairs = ((f"{c}-merge/{n}/{d}/{o}", f"{c}-fenwick/{n}/{d}/{o}")
                 for c in compilers for n, d, o in SAMPLES)
        return trial.contrasts(timings, pairs, choices=True)

    def orders(builds):
        pairs = ((f"{b}/{n}/{d}/sorted", f"{b}/{n}/{d}/{o}")
                 for b, n, d, o in product(builds, SIZES, DOMAINS, ORDERS[1:]))
        return trial.contrasts(timings, pairs)

    domains = ((f"{b}/{n}/wide/{o}", f"{b}/{n}/limited/{o}")
               for b, n, o in product(BUILDS, SIZES, ORDERS))
    sizes = ((f"{b}/{n}/{d}/{o}", f"{b}/{m}/{d}/{o}")
             for b, (n, m), d, o in product(BUILDS, pairwise(SIZES), DOMAINS, ORDERS))
    return dict(methods=methods(COMPILERS), by_compiler={c: methods([c]) for c in COMPILERS},
                orders=orders(BUILDS), by_build={b: orders([b]) for b in BUILDS},
                domains=trial.contrasts(timings, domains), sizes=trial.contrasts(timings, sizes))


STUDY = trial.Study(INPUTS, ARCHIVE, REGISTRATION, PIN, dict(base=trial.CONTROL, plus=trial.BALANCED),
                    COMMANDS, prepare, schedule, labels, comparisons)


if __name__ == "__main__":
    trial.command_line(STUDY, __doc__)
