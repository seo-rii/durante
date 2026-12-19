"""Find the next departure in a sorted vector or a search tree."""
from itertools import pairwise, product

from . import default_model as model, walk_measure as trial
from collect import require


SEED = 0xA7419805
QUERIES = 262144
SIZES = (4096, 65536, 524288)
ORDERS = ("ordered", "shuffled")
SAMPLES = tuple(product(SIZES, ORDERS))
COMPILERS = ("gcc", "rust")
METHODS = ("vector", "tree")
BUILDS = tuple(f"{c}-{m}" for c, m in product(COMPILERS, METHODS))
INPUTS = model.HERE / "neighbors-inputs.json.gz"
ARCHIVE = model.HERE / "neighbors.json.gz"
REGISTRATION = "7ee365f5211efe840c35c279df85621b77b241cfe4d79de735598dbe6d5bd911"
PIN = "1b47f932da7980f59bb4184442897b8227f0f0d76e91ab7844ce1d7f9fd664af"


def departures(n, q, seed, shuffled):
    """Visit requests in chronological order and recover each one's original priority."""
    require(type(n) is int and 1 <= n <= 524288
            and type(q) is int and 2 <= q <= QUERIES and q.bit_count() == 1
            and type(seed) is int and 0 <= seed < 2**32
            and type(shuffled) is int and shuffled in (0, 1), "invalid timetable parameters")

    def at(slot):
        return 8 * slot + 2 + ((seed + slot * 2654435761) % 2**32 // 2**30)

    inverse = pow(2246822519, -1, q)
    exact = missed = wait = 0
    for rank in range(q):
        t = 8 * n * rank // (q - 1)
        slot = t // 8
        if slot < n and at(slot) < t:
            slot += 1
        if slot == n:
            missed += 1
            continue
        delay = at(slot) - t
        exact += delay == 0
        if shuffled:
            x = (rank - seed) * inverse % q
            # XOR with the upper nine bits is its own inverse on 18 bits.
            priority = (x ^ (x >> 9)) + 1
        else:
            priority = rank + 1
        wait += priority * delay
    return exact, missed, wait


def generate(n, order):
    require(type(n) is int and (n, order) in SAMPLES, "unknown timetable sample")
    shuffled = ORDERS.index(order)
    exact, missed, wait = departures(n, QUERIES, SEED, shuffled)
    return f"{n} {QUERIES} {SEED} {shuffled}\n".encode("ascii"), f"{exact} {missed} {wait}\n".encode("ascii")


def command(build):
    compiler, method = build.split("-")
    if compiler == "rust":
        return ["rustc", "--edition", "2024", "-O", "-Dwarnings",
                *(["--cfg", "tree"] if method == "tree" else []), "neighbors.rs"]
    return ["g++", "-std=c++20", "-O2", "-static", "-Wall", "-Wextra", "-Werror",
            *(["-DTREE"] if method == "tree" else []), "neighbors.cpp"]


COMMANDS = {b: command(b) for b in BUILDS}


def prepare(root):
    samples = ((f"{n}/{o}", *generate(n, o)) for n, o in SAMPLES)
    return trial.prepare(root, ("neighbors.cpp", "neighbors.rs"), COMMANDS, samples, queries=QUERIES, seed=SEED)


def labels():
    for build, n, order in product(BUILDS, SIZES, ORDERS):
        yield f"{build}/{n}/{order}"


def schedule(cpu):
    return trial.four_build_schedule(cpu, BUILDS, SAMPLES)


def comparisons(timings):
    def methods(compilers):
        pairs = ((f"{c}-vector/{n}/{o}", f"{c}-tree/{n}/{o}") for c, n, o in product(compilers, SIZES, ORDERS))
        return trial.contrasts(timings, pairs, choices=True)

    orders = ((f"{b}/{n}/ordered", f"{b}/{n}/shuffled") for b, n in product(BUILDS, SIZES))
    sizes = ((f"{b}/{n}/{o}", f"{b}/{m}/{o}") for b, (n, m), o in product(BUILDS, pairwise(SIZES), ORDERS))
    return dict(methods=methods(COMPILERS), by_compiler={c: methods([c]) for c in COMPILERS},
                orders=trial.contrasts(timings, orders), sizes=trial.contrasts(timings, sizes))


STUDY = trial.Study(INPUTS, ARCHIVE, REGISTRATION, PIN, dict(base=trial.CONTROL, plus=trial.DEPTH),
                    COMMANDS, prepare, schedule, labels, comparisons, isolated_timer=True)


if __name__ == "__main__":
    trial.command_line(STUDY, __doc__)
