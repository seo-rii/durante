"""Find the minimum fuel reserve on four circuits with serial or interleaved visits."""
from array import array
from functools import lru_cache
from itertools import accumulate, islice, pairwise, product

from . import default_model as model, walk_measure as trial
from collect import require


SEED = 0xD12C65B9
STEPS = 1234567
SIZES = (32768, 262144, 2097152)
ORDERS = ("ordered", "shuffled")
SAMPLES = tuple(product(SIZES, ORDERS))
COMPILERS = ("gcc", "rust")
METHODS = ("serial", "interleaved")
BUILDS = tuple(f"{c}-{m}" for c, m in product(COMPILERS, METHODS))
INPUTS = model.HERE / "pursuit-inputs.json.gz"
ARCHIVE = model.HERE / "pursuit.json.gz"
REGISTRATION = "dfdef55cade6bbb16dcb0dda273da4a532d7efd75342b8adc2153291c57494a1"
PIN = "c13f0ddc6a2bdeaa9eac55a4b01b6d8a31032035fa082fb0c40375d3e883d594"


def reserves(n, steps, seed):
    """Work in logical gate order and jump directly to the worst complete lap."""
    require(type(n) is int and 4 <= n <= 2097152 and n.bit_count() == 1
            and type(steps) is int and 1 <= steps <= 2097152
            and type(seed) is int and 0 <= seed < 2**32, "invalid circuit parameters")

    def costs():
        state = seed
        for _ in range(n):
            state = (1103515245 * state + 12345) % 2**32
            yield 2 * (state // 2**24) - 255

    length = n // 4
    laps, tail = divmod(steps, length)
    values = costs()
    answer = []
    for _ in range(4):
        prefix = array("i", accumulate(islice(values, length), initial=0))
        net = prefix[-1]
        complete = max(prefix) + (laps - 1) * max(0, net) if laps else 0
        partial = laps * net + max(prefix[:tail + 1])
        answer.append(max(complete, partial))
    return tuple(answer)


@lru_cache(maxsize=3)
def expected(n):
    return (" ".join(map(str, reserves(n, STEPS, SEED))) + "\n").encode("ascii")


def generate(n, order):
    require(type(n) is int and (n, order) in SAMPLES, "unknown circuit sample")
    return f"{n} {STEPS} {SEED} {ORDERS.index(order)}\n".encode("ascii"), expected(n)


def command(build):
    compiler, method = build.split("-")
    if compiler == "rust":
        return ["rustc", "--edition", "2024", "-O", "-Dwarnings",
                *(["--cfg", "interleaved"] if method == "interleaved" else []), "pursuit.rs"]
    return ["g++", "-std=c++20", "-O2", "-static", "-Wall", "-Wextra", "-Werror",
            *(["-DINTERLEAVED"] if method == "interleaved" else []), "pursuit.cpp"]


COMMANDS = {b: command(b) for b in BUILDS}


def prepare(root):
    samples = ((f"{n}/{o}", *generate(n, o)) for n, o in SAMPLES)
    return trial.prepare(root, ("pursuit.cpp", "pursuit.rs"), COMMANDS, samples, steps=STEPS, seed=SEED)


def labels():
    for build, n, order in product(BUILDS, SIZES, ORDERS):
        yield f"{build}/{n}/{order}"


def schedule(cpu):
    return trial.four_build_schedule(cpu, BUILDS, SAMPLES)


def comparisons(timings):
    def methods(compilers):
        pairs = ((f"{c}-serial/{n}/{o}", f"{c}-interleaved/{n}/{o}")
                 for c, n, o in product(compilers, SIZES, ORDERS))
        return trial.contrasts(timings, pairs, choices=True)

    orders = ((f"{b}/{n}/ordered", f"{b}/{n}/shuffled") for b, n in product(BUILDS, SIZES))
    sizes = ((f"{b}/{n}/{o}", f"{b}/{m}/{o}") for b, (n, m), o in product(BUILDS, pairwise(SIZES), ORDERS))
    return dict(methods=methods(COMPILERS), by_compiler={c: methods([c]) for c in COMPILERS},
                orders=trial.contrasts(timings, orders), sizes=trial.contrasts(timings, sizes))


STUDY = trial.Study(INPUTS, ARCHIVE, REGISTRATION, PIN, dict(base=trial.CONTROL, plus=trial.DEPTH),
                    COMMANDS, prepare, schedule, labels, comparisons, isolated_timer=True)


if __name__ == "__main__":
    trial.command_line(STUDY, __doc__)
