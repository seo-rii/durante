"""Compare handler placement and target loads at the same indirect jump and call sites."""
from dataclasses import replace
from functools import cache
from itertools import product
from math import comb
from pathlib import Path
from random import Random
from struct import pack
import subprocess
import sys

from . import assembly_clock, benchmark, trial_meter, walk_measure as trial
from collect import require

SOURCE = Path(__file__).with_name("dispatches.S")
COMMANDS = (["as", "--64", "dispatches.S", "-o", "dispatches.o"],
            ["ld", "-static", "--build-id=none", "-o", "dispatches", "dispatches.o"])
VISITS = 1 << 21
LAYOUTS = ("aligned", "shifted")
ROUTES = ("memory", "register", "guard")
PATTERNS = ("fixed", "cycle", "blocked", "shuffled")
SIZES = (256, 8192)
FORMS = ("jump", "call")
SAMPLES = tuple(product(LAYOUTS, ROUTES, PATTERNS, SIZES, FORMS))


def label(layout, route, pattern, n, form):
    name = f"{pattern}/{n}/{form}"
    if route != "memory":
        name = f"{route}/{name}"
    return name if layout == "aligned" else f"{layout}/{name}"


@cache
def program(pattern, n):
    tape = list(range(8)) * (n // 8)
    if pattern == "fixed":
        tape = [0] * n
    elif pattern == "blocked":
        tape = [i // 4 % 8 for i in range(n)]
    elif pattern == "shuffled":
        Random(0x70159A12 ^ n).shuffle(tape)
    words = (sum(x << (3 * i) for i, x in enumerate(tape[k:k + 8])) for k in range(0, n, 8))
    payload = b"".join(w.to_bytes(3, "little") for w in words)

    # In pass k (zero-based), each prefix already includes k full passes.
    passes = VISITS // n
    total = sum(tape) + n
    prefixes = sum((n - i) * (x + 1) for i, x in enumerate(tape))
    answer = pack("<QQ", passes * total, passes * prefixes + comb(passes, 2) * total * n)
    return payload, answer


def fixture(layout, route, pattern, n, form):
    require(type(n) is int and (layout, route, pattern, n, form) in SAMPLES, "invalid dispatch control")
    payload, answer = program(pattern, n)
    mode = 6 * LAYOUTS.index(layout) + 2 * ROUTES.index(route) + FORMS.index(form)
    raw = bytes((SIZES.index(n), mode)) + payload
    # Header, five instructions per packed triple, seven per decoded
    # index, dispatch, visits, jump to finish and output. An explicit
    # table load costs one extra instruction and a range check costs two.
    step = {"memory": 9, "register": 10, "guard": 12}[route]
    count = 19 + 5 * (n // 8) + 7 * n + 7 + step * VISITS + 1 + 12
    return raw, answer, count


def comparisons():
    def pairs(axis, a, b):
        return [[label(*args), label(*args[:axis], b, *args[axis + 1:])] for args in SAMPLES if args[axis] == a]

    return dict(
        layouts=pairs(0, *LAYOUTS), forms=pairs(4, *FORMS), sizes=pairs(3, *SIZES),
        targets=pairs(2, "fixed", "cycle"), runs=pairs(2, "cycle", "blocked"), order=pairs(2, "cycle", "shuffled"),
        register=pairs(1, "memory", "register"), guard=pairs(1, "register", "guard"),
    )


def prepare(root):
    source = SOURCE.read_bytes()
    (root / SOURCE.name).write_bytes(source)
    for command in COMMANDS:
        subprocess.run(command, cwd=root, check=True)
    binary = root / SOURCE.stem
    samples, cases = {}, {}
    for args in SAMPLES:
        name = label(*args)
        raw, answer, instructions = fixture(*args)
        digest = benchmark.sha(answer)
        samples[name] = dict(stdin=benchmark.sha(raw), stdout=digest, size=len(raw), instructions=instructions)
        cases[name] = benchmark.Case(binary, raw, digest, instructions)
    plan = dict(source=benchmark.sha(source), binary=benchmark.sha(binary.read_bytes()),
                commands=list(COMMANDS), samples=samples, comparisons=comparisons())
    return plan, cases


INPUTS = trial.HERE / "dispatches-inputs.json.gz"
ARCHIVE = trial.HERE / "dispatches.json.gz"
REGISTRATION = "8e68e2bf1ce95037194f2c984302c460f394c796091cd7be2c1c143c1c63501c"
PIN = "76fd32fc5e51253f4ee7c2a985feb0e483003e52a6e1bb77fc241cd3ef6e52a9"
STUDY = replace(assembly_clock.study(sys.modules[__name__], INPUTS, ARCHIVE, REGISTRATION, PIN,
                                     candidate=trial_meter.DISPATCH, legacy_order=False),
                clients=dict(base=trial_meter.SHORT, plus=trial_meter.DISPATCH))


if __name__ == "__main__":
    trial.command_line(STUDY, __doc__)
