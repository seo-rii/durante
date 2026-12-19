"""Count ranks by scanning or sorting as the number of queries increases."""
from itertools import accumulate, pairwise, product

from . import default_model as model, walk_measure as trial
from collect import require


SEED = 0x5ED12A37
SIZES = (131072, 524288)
QUERIES = (2, 16, 64, 192, 512)
SAMPLES = tuple(product(SIZES, QUERIES))
COMPILERS = ("gcc", "rust")
METHODS = ("scan", "sorted")
BUILDS = tuple(f"{c}-{m}" for c, m in product(COMPILERS, METHODS))
INPUTS = model.HERE / "thresholds-inputs.json.gz"
ARCHIVE = model.HERE / "thresholds.json.gz"
REGISTRATION = "b8b601bf44961638d0c302be9454d266368d5c427ffe6bed508ee335d879e2f0"
PIN = "365bbf6623cbd502a53a405ff0e23e0f90f407c517ac031fb7c712286c128e07"


def draws(state, n):
    for _ in range(n):
        state = (1664525 * state + 1013904223) % 2**32
        yield state >> 16


def counts(n, q, seed):
    """Use inclusive cumulative frequencies for every possible threshold."""
    require(type(n) is int and 1 <= n <= 524288 and type(q) is int and 1 <= q <= 512
            and type(seed) is int and 0 <= seed < 2**32, "invalid rank parameters")
    frequency = [0] * 65536
    for x in draws(seed, n):
        frequency[x] += 1
    ranks = list(accumulate(frequency))
    return [ranks[t] for t in draws(2**32 - 1 - seed, q)]


def generate(n, q):
    require((n, q) in SAMPLES, "unknown rank sample")
    answers = "".join(f"{x}\n" for x in counts(n, q, SEED))
    return f"{n} {q} {SEED}\n".encode("ascii"), answers.encode("ascii")


def command(build):
    compiler, method = build.split("-")
    if compiler == "rust":
        return ["rustc", "--edition", "2024", "-O", "-Dwarnings",
                *(["--cfg", "sorted"] if method == "sorted" else []), "thresholds.rs"]
    return ["g++", "-std=c++20", "-O2", "-static", "-Wall", "-Wextra", "-Werror",
            *(["-DSORTED"] if method == "sorted" else []), "thresholds.cpp"]


COMMANDS = {b: command(b) for b in BUILDS}


def prepare(root):
    samples = ((f"{n}/{q}", *generate(n, q)) for n, q in SAMPLES)
    return trial.prepare(root, ("thresholds.cpp", "thresholds.rs"), COMMANDS, samples, seed=SEED)


def labels():
    for build, n, q in product(BUILDS, SIZES, QUERIES):
        yield f"{build}/{n}/{q}"


def schedule(cpu):
    return trial.four_build_schedule(cpu, BUILDS, SAMPLES)


def comparisons(timings):
    def methods(compilers):
        pairs = ((f"{c}-scan/{n}/{q}", f"{c}-sorted/{n}/{q}") for c, n, q in product(compilers, SIZES, QUERIES))
        return trial.contrasts(timings, pairs, choices=True)

    queries = ((f"{b}/{n}/{q}", f"{b}/{n}/{r}") for b, n, (q, r) in product(BUILDS, SIZES, pairwise(QUERIES)))
    sizes = ((f"{b}/{n}/{q}", f"{b}/{m}/{q}") for b, (n, m), q in product(BUILDS, pairwise(SIZES), QUERIES))
    return dict(methods=methods(COMPILERS), by_compiler={c: methods([c]) for c in COMPILERS},
                queries=trial.contrasts(timings, queries), sizes=trial.contrasts(timings, sizes))


STUDY = trial.Study(INPUTS, ARCHIVE, REGISTRATION, PIN, dict(base=trial.CONTROL, plus=trial.FEEDBACK),
                    COMMANDS, prepare, schedule, labels, comparisons, isolated_timer=True)


if __name__ == "__main__":
    trial.command_line(STUDY, __doc__)
