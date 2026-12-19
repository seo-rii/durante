"""Find every occurrence with a prefix table or right-to-left skip table."""
from itertools import pairwise, product

from . import common, default_model as model, walk_measure as trial
from collect import require


SIZES = (49152, 196608, 786432)
ORDERS = ("diverse", "repeated")
BLOCK = 4096
SEED = 0x1F123BB5
PATTERN = b"AB" + b"A" * 126
SAMPLES = tuple(product(SIZES, ORDERS))
COMPILERS = ("gcc", "rust")
METHODS = ("kmp", "horspool")
BUILDS = tuple(f"{c}-{m}" for c, m in product(COMPILERS, METHODS))
INPUTS = model.HERE / "substrings-inputs.json.gz"
ARCHIVE = model.HERE / "substrings.json.gz"
REGISTRATION = "3953adb4b3374d89dca38adc35d4f8780902da182c56b429070d5532492090f6"
PIN = "2c174e191662ab43c0ab8e1cdbace000521ecba524044f6b54ff2c2f406a6eb3"


def occurrences(text, pattern):
    """Restart one position after each match to include overlapping starts."""
    require(all(type(s) is bytes and 1 <= len(s) <= limit and s.isalpha() and s.isupper()
                for s, limit in ((text, 786432), (pattern, 128))), "invalid substring words")
    count = total = index = 0
    while (found := text.find(pattern, index)) != -1:
        index = found + 1
        count += 1
        total += index
    return count, total


def generate(n, order):
    require(type(n) is int and (n, order) in SAMPLES, "unknown substring sample")
    text = bytearray()
    pair = PATTERN + PATTERN[1:]
    for i in range(n // BLOCK):
        offset = 512 + (997 * i) % 2048
        background = common.word(BLOCK, SEED + i) if order == "diverse" else b"A" * BLOCK
        text.extend(background[:offset] + pair + background[offset + len(pair):])
    text = bytes(text)
    count, total = occurrences(text, PATTERN)
    return text + b"\n" + PATTERN + b"\n", f"{count} {total}\n".encode("ascii")


def command(build):
    compiler, method = build.split("-")
    if compiler == "rust":
        return ["rustc", "--edition", "2024", "-O", "-Dwarnings",
                *(["--cfg", "horspool"] if method == "horspool" else []), "substrings.rs"]
    return ["g++", "-std=c++20", "-O2", "-static", "-Wall", "-Wextra", "-Werror",
            *(["-DHORSPOOL"] if method == "horspool" else []), "substrings.cpp"]


COMMANDS = {b: command(b) for b in BUILDS}


def prepare(root):
    samples = ((f"{n}/{o}", *generate(n, o)) for n, o in SAMPLES)
    return trial.prepare(root, ("substrings.cpp", "substrings.rs"), COMMANDS, samples,
                         seed=SEED, block=BLOCK, pattern=PATTERN.decode("ascii"))


def labels():
    for build, n, order in product(BUILDS, SIZES, ORDERS):
        yield f"{build}/{n}/{order}"


def schedule(cpu):
    return trial.four_build_schedule(cpu, BUILDS, SAMPLES)


def comparisons(timings):
    def methods(compilers):
        pairs = ((f"{c}-kmp/{n}/{o}", f"{c}-horspool/{n}/{o}") for c, n, o in product(compilers, SIZES, ORDERS))
        return trial.contrasts(timings, pairs, choices=True)

    orders = ((f"{b}/{n}/diverse", f"{b}/{n}/repeated") for b, n in product(BUILDS, SIZES))
    sizes = ((f"{b}/{n}/{o}", f"{b}/{m}/{o}") for b, (n, m), o in product(BUILDS, pairwise(SIZES), ORDERS))
    return dict(methods=methods(COMPILERS), by_compiler={c: methods([c]) for c in COMPILERS},
                orders=trial.contrasts(timings, orders), sizes=trial.contrasts(timings, sizes))


STUDY = trial.Study(INPUTS, ARCHIVE, REGISTRATION, PIN, dict(base=trial.CONTROL, plus=trial.TRAVERSAL),
                    COMMANDS, prepare, schedule, labels, comparisons, isolated_timer=True)


if __name__ == "__main__":
    trial.command_line(STUDY, __doc__)
