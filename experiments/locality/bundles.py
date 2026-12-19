"""Measure optimal binary file merging with a heap and two sorted queues."""
from bisect import bisect_right
from itertools import pairwise, product
from random import Random

from . import default_model as model, walk_measure as trial
from collect import require


SEED = 0x47B7032D
SIZES = (48_000, 96_000, 192_000)
DOMAINS = ("spread", "tied")
ORDERS = ("sorted", "shuffled")
WIDTH = 768_000
LEVELS = 16
COMPILERS = ("gcc", "rust")
METHODS = ("heap", "queues")
BUILDS = tuple(f"{c}-{m}" for c, m in product(COMPILERS, METHODS))
SAMPLES = tuple(product(SIZES, DOMAINS, ORDERS))
INPUTS = model.HERE / "bundles-inputs.json.gz"
ARCHIVE = model.HERE / "bundles.json.gz"
REGISTRATION = "ef9e3a65863486ff0cd2c1caf5b19608cca8caab7d8d8913280fbb43beddddb7"
PIN = "b39ccd0e6a26739714a56683c9c2164bfda9bf3f42a5619bcb37eddb17360ccd"


def answer(weights):
    """Merge an entire prefix before sorting the remaining multiset again."""
    files = sorted(weights)
    total = 0
    while len(files) > 1:
        # Until this prefix runs out, no newly created file can be
        # strictly smaller than any element in it. Leave an odd tail.
        end = bisect_right(files, files[0] + files[1])
        end -= end % 2
        merged = [files[i] + files[i + 1] for i in range(0, end, 2)]
        total += sum(merged)
        files = sorted(files[end:] + merged)
    return f"{total}\n".encode()


def generate(n, domain, order):
    require((n, domain, order) in SAMPLES, "unknown bundles sample")
    levels = n if domain == "spread" else LEVELS
    require(n % levels == 0 and WIDTH % (2 * levels) == 0, "uneven bundle sizes")
    step = WIDTH // levels
    weights = [100_000 + step // 2 + i * step for i in range(levels) for _ in range(n // levels)]
    if order == "shuffled":
        Random(SEED ^ n).shuffle(weights)
    return f"{n}\n{' '.join(map(str, weights))}\n".encode(), answer(weights)


def command(build):
    compiler, method = build.split("-")
    if compiler == "rust":
        return ["rustc", "--edition", "2024", "-O", "-Dwarnings",
                *(["--cfg", "queues"] if method == "queues" else []), "bundles.rs"]
    return ["g++", "-std=c++20", "-O2", "-static", "-Wall", "-Wextra", "-Werror",
            *(["-DQUEUES"] if method == "queues" else []), "bundles.cpp"]


COMMANDS = {b: command(b) for b in BUILDS}


def prepare(root):
    samples = ((f"{n}/{d}/{o}", *generate(n, d, o)) for n, d, o in SAMPLES)
    return trial.prepare(root, ("bundles.cpp", "bundles.rs"), COMMANDS, samples, seed=SEED,
                         width=WIDTH, levels=LEVELS)


def labels():
    for build in BUILDS:
        for n, d, o in SAMPLES:
            yield f"{build}/{n}/{d}/{o}"


def schedule(cpu):
    return trial.four_build_schedule(cpu, BUILDS, SAMPLES)


def comparisons(timings):
    def methods(compilers):
        pairs = ((f"{c}-heap/{n}/{d}/{o}", f"{c}-queues/{n}/{d}/{o}")
                 for c in compilers for n, d, o in SAMPLES)
        return trial.contrasts(timings, pairs, choices=True)

    def orders(builds):
        pairs = ((f"{b}/{n}/{d}/sorted", f"{b}/{n}/{d}/shuffled")
                 for b, n, d in product(builds, SIZES, DOMAINS))
        return trial.contrasts(timings, pairs)

    domains = ((f"{b}/{n}/spread/{o}", f"{b}/{n}/tied/{o}")
               for b, n, o in product(BUILDS, SIZES, ORDERS))
    sizes = ((f"{b}/{n}/{d}/{o}", f"{b}/{m}/{d}/{o}")
             for b, (n, m), d, o in product(BUILDS, pairwise(SIZES), DOMAINS, ORDERS))
    return dict(methods=methods(COMPILERS), by_compiler={c: methods([c]) for c in COMPILERS},
                orders=orders(BUILDS), by_build={b: orders([b]) for b in BUILDS},
                domains=trial.contrasts(timings, domains), sizes=trial.contrasts(timings, sizes))


STUDY = trial.Study(INPUTS, ARCHIVE, REGISTRATION, PIN, dict(base=trial.CONTROL, plus=trial.BALANCED),
                    COMMANDS, prepare, schedule, labels, comparisons, isolated_timer=True)


if __name__ == "__main__":
    trial.command_line(STUDY, __doc__)
