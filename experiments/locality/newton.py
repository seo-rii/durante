"""Sum square side lengths with or without a dependency on yesterday's unused tiles."""
from itertools import pairwise, product
from math import isqrt

from . import default_model as model, walk_measure as trial
from collect import require


MODULUS = 1 << 29
SEED = 0
SIZES = (65_536, 196_608, 393_216)
SUPPLIES = {"ordered": 1, "mixed": 1_664_525}
POLICIES = ("discard", "reuse")
COMPILERS = ("gcc", "clang")
METHODS = ("newton", "sqrt")
BUILDS = tuple(f"{c}-{m}" for c, m in product(COMPILERS, METHODS))
SAMPLES = tuple(product(SIZES, SUPPLIES, POLICIES))
INPUTS = model.HERE / "newton-inputs.json.gz"
ARCHIVE = model.HERE / "newton.json.gz"
REGISTRATION = "8e10422b24ad3842f0a3893b94b3b75c9a717ec91007ce09890c511765ac7827"
PIN = "5d10a3de8531b6356dd1fd15194cf379d0e642e76a7e771f58d1a7643bb69fd7"


def total_sides(days, seed, multiplier, reuse):
    """Keep integer inventory and use an exact integer square root each day."""
    require(1 <= days <= 500_000 and 0 <= seed < MODULUS and 0 <= multiplier < MODULUS
            and reuse in (0, 1), "invalid tile supply")
    available = total = 0
    state = seed
    for _ in range(days):
        available += (1 << 28) + state
        side = isqrt(available)
        total += side
        available = available - side**2 if reuse else 0
        state = (multiplier * state + 1) % MODULUS
    return total


def generate(n, supply, policy):
    require((n, supply, policy) in SAMPLES, "unknown tile supply sample")
    args = (n, SEED, SUPPLIES[supply], POLICIES.index(policy))
    wire = " ".join(map(str, args)) + "\n"
    return wire.encode("ascii"), f"{total_sides(*args)}\n".encode("ascii")


def command(build):
    compiler, method = build.split("-")
    return ["g++" if compiler == "gcc" else "clang++", "-std=c++20", "-O2", "-static", "-Wall",
            "-Wextra", "-Werror", *(["-DNEWTON"] if method == "newton" else []), "newton.cpp"]


COMMANDS = {b: command(b) for b in BUILDS}


def prepare(root):
    samples = (("/".join(map(str, args)), *generate(*args)) for args in SAMPLES)
    return trial.prepare(root, ("newton.cpp",), COMMANDS, samples, seed=SEED)


def labels():
    for build in BUILDS:
        for n, supply, policy in SAMPLES:
            yield f"{build}/{n}/{supply}/{policy}"


def schedule(cpu):
    return trial.four_build_schedule(cpu, BUILDS, SAMPLES)


def comparisons(timings):
    def methods(compilers):
        pairs = ((f"{c}-newton/{n}/{s}/{p}", f"{c}-sqrt/{n}/{s}/{p}")
                 for c in compilers for n, s, p in SAMPLES)
        return trial.contrasts(timings, pairs, choices=True)

    policies = ((f"{b}/{n}/{s}/discard", f"{b}/{n}/{s}/reuse")
                for b, n, s in product(BUILDS, SIZES, SUPPLIES))
    supplies = ((f"{b}/{n}/ordered/{p}", f"{b}/{n}/mixed/{p}")
                for b, n, p in product(BUILDS, SIZES, POLICIES))
    sizes = ((f"{b}/{n}/{s}/{p}", f"{b}/{m}/{s}/{p}")
             for b, (n, m), s, p in product(BUILDS, pairwise(SIZES), SUPPLIES, POLICIES))
    return dict(methods=methods(COMPILERS), by_compiler={c: methods([c]) for c in COMPILERS},
                policies=trial.contrasts(timings, policies), supplies=trial.contrasts(timings, supplies),
                sizes=trial.contrasts(timings, sizes))


STUDY = trial.Study(INPUTS, ARCHIVE, REGISTRATION, PIN, dict(base=trial.CONTROL, plus=trial.ARITHMETIC),
                    COMMANDS, prepare, schedule, labels, comparisons, isolated_timer=True)


if __name__ == "__main__":
    trial.command_line(STUDY, __doc__)
