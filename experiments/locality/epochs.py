"""Compare clearing a table each day with leaving a day stamp at each visited index."""
from itertools import islice, pairwise, product

from . import default_model as model, visitset, walk_measure as trial
from collect import require


SEED = 0xEA698159
DAYS = 48
VISITS = 5461
SIZES = (4096, 16384, 131072, 1048576, 4194304)
SAMPLES = tuple((n,) for n in SIZES)
COMPILERS = ("gcc", "rust")
METHODS = ("clear", "stamp")
BUILDS = tuple(f"{c}-{m}" for c, m in product(COMPILERS, METHODS))
INPUTS = model.HERE / "epochs-inputs.json.gz"
ARCHIVE = model.HERE / "epochs.json.gz"
REGISTRATION = "288c07a7f63808fd0a2e90141327d3c2f2e07803f02e1648e1221595ec1595cd"
PIN = "1e9ee08c906ba0881d1d1be2fc51249b978a977aa05f1e0657a3f36cecee434d"


def score(n, days, visits, seed):
    """Split one continuous stream by day and count each day's set independently."""
    require(type(n) is int and 1 <= n <= 4194304 and n.bit_count() == 1
            and type(days) is int and 1 <= days <= 64 and type(visits) is int and 1 <= visits <= 8192
            and type(seed) is int and 1 <= seed < 2**32, "invalid daily visit parameters")
    stream = visitset.vertices(days * visits, n, seed)
    return sum(day * len(set(islice(stream, visits))) for day in range(1, days + 1))


def generate(n):
    require(type(n) is int and n in SIZES, "unknown daily visit sample")
    result = score(n, DAYS, VISITS, SEED)
    return f"{n} {DAYS} {VISITS} {SEED}\n".encode("ascii"), f"{result}\n".encode("ascii")


def command(build):
    compiler, method = build.split("-")
    if compiler == "rust":
        return ["rustc", "--edition", "2024", "-O", "-Dwarnings",
                *(["--cfg", "stamp"] if method == "stamp" else []), "epochs.rs"]
    return ["g++", "-std=c++20", "-O2", "-static", "-Wall", "-Wextra", "-Werror",
            *(["-DSTAMP"] if method == "stamp" else []), "epochs.cpp"]


COMMANDS = {b: command(b) for b in BUILDS}


def prepare(root):
    samples = ((str(n), *generate(n)) for n in SIZES)
    return trial.prepare(root, ("epochs.cpp", "epochs.rs"), COMMANDS, samples, days=DAYS, visits=VISITS, seed=SEED)


def labels():
    for build, n in product(BUILDS, SIZES):
        yield f"{build}/{n}"


def schedule(cpu):
    return trial.four_build_schedule(cpu, BUILDS, SAMPLES)


def comparisons(timings):
    def methods(compilers):
        pairs = ((f"{c}-clear/{n}", f"{c}-stamp/{n}") for c, n in product(compilers, SIZES))
        return trial.contrasts(timings, pairs, choices=True)

    sizes = ((f"{b}/{n}", f"{b}/{m}") for b, (n, m) in product(BUILDS, pairwise(SIZES)))
    return dict(methods=methods(COMPILERS), by_compiler={c: methods([c]) for c in COMPILERS},
                sizes=trial.contrasts(timings, sizes))


STUDY = trial.Study(INPUTS, ARCHIVE, REGISTRATION, PIN, dict(base=trial.CONTROL, plus=trial.FOOTPRINT),
                    COMMANDS, prepare, schedule, labels, comparisons, isolated_timer=True)


if __name__ == "__main__":
    trial.command_line(STUDY, __doc__)
