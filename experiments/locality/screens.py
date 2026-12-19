"""Vertical box sums by column or by row with the same image and row stride."""
from itertools import pairwise, product

from . import default_model as model, walk_measure as trial
from collect import require


SEED = 0x7599EC13
HEIGHT = 4096
WINDOW = 257
SIZES = (256, 512, 1024)
ORDERS = ("packed", "padded")
SAMPLES = tuple(product(SIZES, ORDERS))
COMPILERS = ("gcc", "rust")
METHODS = ("column", "row")
BUILDS = tuple(f"{c}-{m}" for c, m in product(COMPILERS, METHODS))
INPUTS = model.HERE / "screens-inputs.json.gz"
ARCHIVE = model.HERE / "screens.json.gz"
REGISTRATION = "bba0058f86eeda9fb314db1072cad4ec3096c96950924d8b384eb8d8a9eebcb7"
PIN = "4df9f8d7be73a5c435b3e278b290fbdeb7187945d582c63d4b90d53634e048f3"


def checksums(h, w, k, seed):
    """Count the contribution of each source row to the entire output."""
    require(all(type(x) is int for x in (h, w, k, seed)) and 1 <= k <= h <= 4096 and 1 <= w <= 1024
            and 0 <= seed < 2**32, "invalid image dimensions or seed")

    def factor(i):
        return 1 + ((seed ^ i) * 0x9e3779b9 % 2**32 >> 24)

    across = [factor(2 * x + 1) for x in range(w)]
    width_sum = sum(across)
    x_moment = sum(x * v for x, v in enumerate(across, 1))
    count = y_moment = 0
    for y in range(h):
        lo, hi = max(0, y - k + 1), min(y, h - k)
        contribution = factor(2 * y) * (hi - lo + 1)
        count += contribution
        y_moment += (lo + hi) * contribution // 2
    return count * width_sum, (y_moment * w * width_sum + count * x_moment) % 2**64


def generate(n, order):
    require(type(n) is int and (n, order) in SAMPLES, "unknown screen sample")
    total, weighted = checksums(HEIGHT, n, WINDOW, SEED)
    raw = f"{HEIGHT} {n} {WINDOW} {ORDERS.index(order)} {SEED}\n"
    return raw.encode("ascii"), f"{total} {weighted}\n".encode("ascii")


def command(build):
    compiler, method = build.split("-")
    if compiler == "rust":
        return ["rustc", "--edition", "2024", "-O", "-Dwarnings",
                *(["--cfg", "row"] if method == "row" else []), "screens.rs"]
    return ["g++", "-std=c++20", "-O2", "-static", "-Wall", "-Wextra", "-Werror",
            *(["-DROW"] if method == "row" else []), "screens.cpp"]


COMMANDS = {b: command(b) for b in BUILDS}


def prepare(root):
    samples = ((f"{n}/{o}", *generate(n, o)) for n, o in SAMPLES)
    return trial.prepare(root, ("screens.cpp", "screens.rs"), COMMANDS, samples,
                         height=HEIGHT, window=WINDOW, padding=[0, 1], seed=SEED)


def labels():
    for build, n, order in product(BUILDS, SIZES, ORDERS):
        yield f"{build}/{n}/{order}"


def schedule(cpu):
    return trial.four_build_schedule(cpu, BUILDS, SAMPLES)


def comparisons(timings):
    def methods(compilers):
        pairs = ((f"{c}-column/{n}/{o}", f"{c}-row/{n}/{o}") for c, n, o in product(compilers, SIZES, ORDERS))
        return trial.contrasts(timings, pairs, choices=True)

    orders = ((f"{b}/{n}/packed", f"{b}/{n}/padded") for b, n in product(BUILDS, SIZES))
    sizes = ((f"{b}/{n}/{o}", f"{b}/{m}/{o}") for b, (n, m), o in product(BUILDS, pairwise(SIZES), ORDERS))
    return dict(methods=methods(COMPILERS), by_compiler={c: methods([c]) for c in COMPILERS},
                orders=trial.contrasts(timings, orders), sizes=trial.contrasts(timings, sizes))


STUDY = trial.Study(INPUTS, ARCHIVE, REGISTRATION, PIN, dict(base=trial.CONTROL, plus=trial.LAYOUT),
                    COMMANDS, prepare, schedule, labels, comparisons, isolated_timer=True)


if __name__ == "__main__":
    trial.command_line(STUDY, __doc__)
