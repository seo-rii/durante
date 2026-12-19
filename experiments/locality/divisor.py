"""Compare Euclidean and binary GCD on equal-length inputs with the same sequence of answers."""
from itertools import pairwise, product
from math import gcd
from random import Random

from . import default_model as model, walk_measure as trial
from collect import require


SEED = 0x379C24A1
SIZES = (4096, 16384, 65536)
LAYOUTS = ("shift", "neighbors", "random", "fibonacci")
LAYOUT_PAIRS = tuple(pairwise(LAYOUTS))
COMPILERS = ("gcc", "rust")
METHODS = ("euclid", "binary")
BUILDS = tuple(f"{c}-{m}" for c, m in product(COMPILERS, METHODS))
SAMPLES = tuple(product(SIZES, LAYOUTS))
INPUTS = model.HERE / "divisor-inputs.json.gz"
ARCHIVE = model.HERE / "divisor.json.gz"
REGISTRATION = "1e103fc3bac8f2fac93f508d102524f4e21c70410a741059911536071fe62cb3"
PIN = "659a575efd0152f80a69e08a089b87f3e14e71b7fb8f694fecc237a62babcab9"


def generate(n, layout):
    require(type(n) is int and (n, layout) in SAMPLES, "unknown divisor sample")
    factors, rng = Random(SEED), Random(SEED ^ 0xB524D71A)
    fib = [0, 1]
    while len(fib) <= 31:
        fib.append(fib[-1] + fib[-2])

    lines = [f"{n}\n"]
    checksum = 0
    for i in range(1, n + 1):
        # The two multipliers are coprime. Draw the common factor from its
        # own stream so rejection sampling never changes another answer.
        factor = factors.randrange(1, 1 << 11)
        if layout == "shift":
            x, y = 1 << rng.randrange(15, 21), 1
        elif layout == "neighbors":
            x = rng.randrange(1 << 20, 1 << 21)
            y = x - 1
        elif layout == "random":
            while True:
                x, y = rng.randrange(1 << 20, 1 << 21), rng.randrange(1 << 20, 1 << 21)
                if gcd(x, y) == 1:
                    x, y = max(x, y), min(x, y)
                    break
        else:
            k = rng.randrange(25, 32)
            x, y = fib[k], fib[k - 1]
        a, b = x * factor, y * factor
        lines.append(f"{a:010d} {b:010d}\n")
        checksum += i * gcd(a, b)
    return "".join(lines).encode("ascii"), f"{checksum}\n".encode("ascii")


def command(build):
    compiler, method = build.split("-")
    if compiler == "rust":
        return ["rustc", "--edition", "2024", "-O", "-Dwarnings",
                *(["--cfg", "binary"] if method == "binary" else []), "divisor.rs"]
    return ["g++", "-std=c++20", "-O2", "-static", "-Wall", "-Wextra", "-Werror",
            *(["-DBINARY"] if method == "binary" else []), "divisor.cpp"]


COMMANDS = {b: command(b) for b in BUILDS}


def prepare(root):
    samples = ((f"{n}/{layout}", *generate(n, layout)) for n, layout in SAMPLES)
    return trial.prepare(root, ("divisor.cpp", "divisor.rs"), COMMANDS, samples, seed=SEED)


def labels():
    for build in BUILDS:
        for n, layout in SAMPLES:
            yield f"{build}/{n}/{layout}"


def schedule(cpu):
    return trial.four_build_schedule(cpu, BUILDS, SAMPLES)


def comparisons(timings):
    def methods(compilers):
        pairs = ((f"{c}-euclid/{n}/{layout}", f"{c}-binary/{n}/{layout}")
                 for c in compilers for n, layout in SAMPLES)
        return trial.contrasts(timings, pairs, choices=True)

    def layouts(builds):
        pairs = ((f"{b}/{n}/{first}", f"{b}/{n}/{second}")
                 for b, n, (first, second) in product(builds, SIZES, LAYOUT_PAIRS))
        return trial.contrasts(timings, pairs)

    sizes = ((f"{b}/{n}/{layout}", f"{b}/{m}/{layout}")
             for b, (n, m), layout in product(BUILDS, pairwise(SIZES), LAYOUTS))
    return dict(methods=methods(COMPILERS), by_compiler={c: methods([c]) for c in COMPILERS},
                layouts=layouts(BUILDS), by_build={b: layouts([b]) for b in BUILDS},
                sizes=trial.contrasts(timings, sizes))


STUDY = trial.Study(INPUTS, ARCHIVE, REGISTRATION, PIN, dict(base=trial.CONTROL, plus=trial.PHASE),
                    COMMANDS, prepare, schedule, labels, comparisons, isolated_timer=True)


if __name__ == "__main__":
    trial.command_line(STUDY, __doc__)
