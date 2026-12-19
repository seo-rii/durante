"""Merge equally long sorted streams with a binary heap or a tournament tree."""
from itertools import pairwise, product

from . import default_model as model, walk_measure as trial
from collect import require


EVENTS = 1 << 18
SIZES = (64, 4096, 65536)
ORDERS = ("blocked", "striped")
SAMPLES = tuple(product(SIZES, ORDERS))
COMPILERS = ("gcc", "rust")
METHODS = ("heap", "tree")
BUILDS = tuple(f"{c}-{m}" for c, m in product(COMPILERS, METHODS))
INPUTS = model.HERE / "merges-inputs.json.gz"
ARCHIVE = model.HERE / "merges.json.gz"
REGISTRATION = "ce115479b2c73b7d43369b14695ad8970294038e3b6e5c4bdb8a06600d747190"
PIN = "a589ad38321a50401798eac0da88a66cedd830efdc3d05e88f62bc4b009665d1"


def totals(k, n, order):
    """Sum (rank + 1) times each one-based coordinate without sorting events."""
    require(type(k) is int and 1 <= k <= 65536 and k.bit_count() == 1
            and type(n) is int and k <= n <= EVENTS and n % k == 0
            and type(order) is int and order in (0, 1), "invalid merge parameters")
    length = n // k
    a, b = (length, 1) if order == 0 else (1, k)

    def weighted(width, height, step, stride):
        # Sum (i + 1)(1 + step*i + stride*j) over the entire rectangle.
        linear = width * (width + 1) // 2
        quadratic = width * (width - 1) * (width + 1) // 3
        return linear * (height + stride * height * (height - 1) // 2) + step * height * quadratic

    return weighted(k, length, a, b), weighted(length, k, b, a)


def generate(k, order):
    require(type(k) is int and (k, order) in SAMPLES, "unknown merge sample")
    mode = ORDERS.index(order)
    streams, offsets = totals(k, EVENTS, mode)
    return f"{k} {EVENTS} {mode}\n".encode("ascii"), f"{streams} {offsets}\n".encode("ascii")


def command(build):
    compiler, method = build.split("-")
    if compiler == "rust":
        return ["rustc", "--edition", "2024", "-O", "-Dwarnings",
                *(["--cfg", "tree"] if method == "tree" else []), "merges.rs"]
    return ["g++", "-std=c++20", "-O2", "-static", "-Wall", "-Wextra", "-Werror",
            *(["-DTREE"] if method == "tree" else []), "merges.cpp"]


COMMANDS = {b: command(b) for b in BUILDS}


def prepare(root):
    samples = ((f"{k}/{o}", *generate(k, o)) for k, o in SAMPLES)
    return trial.prepare(root, ("merges.cpp", "merges.rs"), COMMANDS, samples, events=EVENTS)


def labels():
    for build, k, order in product(BUILDS, SIZES, ORDERS):
        yield f"{build}/{k}/{order}"


def schedule(cpu):
    return trial.four_build_schedule(cpu, BUILDS, SAMPLES)


def comparisons(timings):
    def methods(compilers):
        pairs = ((f"{c}-heap/{k}/{o}", f"{c}-tree/{k}/{o}") for c, k, o in product(compilers, SIZES, ORDERS))
        return trial.contrasts(timings, pairs, choices=True)

    orders = ((f"{b}/{k}/blocked", f"{b}/{k}/striped") for b, k in product(BUILDS, SIZES))
    sizes = ((f"{b}/{k}/{o}", f"{b}/{m}/{o}") for b, (k, m), o in product(BUILDS, pairwise(SIZES), ORDERS))
    return dict(methods=methods(COMPILERS), by_compiler={c: methods([c]) for c in COMPILERS},
                orders=trial.contrasts(timings, orders), sizes=trial.contrasts(timings, sizes))


STUDY = trial.Study(INPUTS, ARCHIVE, REGISTRATION, PIN, dict(base=trial.CONTROL, plus=trial.ADDRESS),
                    COMMANDS, prepare, schedule, labels, comparisons, isolated_timer=True)


if __name__ == "__main__":
    trial.command_line(STUDY, __doc__)
