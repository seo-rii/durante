"""Compare bulk decimal parsing with grouped, cyclic and shuffled field widths."""
from functools import lru_cache
from itertools import pairwise, product
from random import Random

from . import default_model as model, walk_measure as trial
from collect import require


SEED = 0x31C56E29
SIZES = (65536, 262144, 1048576)
WIDTHS = ("short", "wide")
ORDERS = ("grouped", "cyclic", "mixed")
COMPILERS = ("gcc", "clang")
METHODS = ("manual", "chars")
BUILDS = tuple(f"{c}-{m}" for c, m in product(COMPILERS, METHODS))
SAMPLES = tuple(product(SIZES, WIDTHS, ORDERS))
INPUTS = model.HERE / "digits-inputs.json.gz"
ARCHIVE = model.HERE / "digits.json.gz"
REGISTRATION = "831a2e0138518c1c87462a7294ab669ea4698d96a61db8bb0221fd78561632a0"
PIN = "0e97e04831c560a20254e9ffef31e12e8d64e27d1689b6a1286bd74370506448"


@lru_cache(maxsize=1)
def fields(n, width):
    """Preserve every short token as the suffix of the corresponding wide token."""
    suffix = Random(SEED ^ n)
    prefix = Random(SEED ^ n ^ 0x10000000)
    groups = []
    total = 0
    for digits in range(1, 5):
        scale = 10 ** digits
        low = 0 if digits == 1 else scale // 10
        values = [low, scale - 1]
        values.extend(suffix.randrange(low, scale) for _ in range(n // 4 - 2))
        if width == "wide":
            values = [prefix.randrange(1000, 10000) * scale + x for x in values]
        total += sum(values)
        groups.append(tuple(str(x).encode() for x in values))
    return groups, f"{total}\n".encode()


def generate(n, width, order):
    require((n, width, order) in SAMPLES, "unknown decimal parsing sample")
    groups, answer = fields(n, width)
    if order == "grouped":
        layout = bytearray(i for i in range(4) for _ in range(n // 4))
    else:
        layout = bytearray(range(4)) * (n // 4)
        if order == "mixed":
            Random(SEED ^ n ^ 0x20000000).shuffle(layout)
    streams = [iter(group) for group in groups]
    line = b" ".join(next(streams[i]) for i in layout)
    return f"{n}\n".encode() + line + b"\n", answer


def command(build):
    compiler, method = build.split("-")
    return ["g++" if compiler == "gcc" else "clang++", "-std=c++20", "-O2", "-static", "-Wall", "-Wextra",
            "-Werror", *(["-DFROM_CHARS"] if method == "chars" else []), "digits.cpp"]


COMMANDS = {b: command(b) for b in BUILDS}


def prepare(root):
    samples = ((f"{n}/{w}/{o}", *generate(n, w, o)) for n, w, o in SAMPLES)
    return trial.prepare(root, ("digits.cpp",), COMMANDS, samples, seed=SEED)


def labels():
    for build in BUILDS:
        for n, w, o in SAMPLES:
            yield f"{build}/{n}/{w}/{o}"


def schedule(cpu):
    return trial.four_build_schedule(cpu, BUILDS, SAMPLES)


def comparisons(timings):
    def methods(compilers):
        pairs = ((f"{c}-manual/{n}/{w}/{o}", f"{c}-chars/{n}/{w}/{o}")
                 for c in compilers for n, w, o in SAMPLES)
        return trial.contrasts(timings, pairs, choices=True)

    def orders(builds):
        pairs = ((f"{b}/{n}/{w}/{o}", f"{b}/{n}/{w}/mixed")
                 for b, n, w, o in product(builds, SIZES, WIDTHS, ("grouped", "cyclic")))
        return trial.contrasts(timings, pairs)

    widths = ((f"{b}/{n}/short/{o}", f"{b}/{n}/wide/{o}") for b, n, o in product(BUILDS, SIZES, ORDERS))
    sizes = ((f"{b}/{n}/{w}/{o}", f"{b}/{m}/{w}/{o}")
             for b, (n, m), w, o in product(BUILDS, pairwise(SIZES), WIDTHS, ORDERS))
    return dict(methods=methods(COMPILERS), by_compiler={c: methods([c]) for c in COMPILERS},
                orders=orders(BUILDS), by_build={b: orders([b]) for b in BUILDS},
                widths=trial.contrasts(timings, widths), sizes=trial.contrasts(timings, sizes))


STUDY = trial.Study(INPUTS, ARCHIVE, REGISTRATION, PIN, dict(base=trial.CONTROL, plus=trial.BALANCED),
                    COMMANDS, prepare, schedule, labels, comparisons)


if __name__ == "__main__":
    trial.command_line(STUDY, __doc__)
