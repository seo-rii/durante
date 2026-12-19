"""Compare 64-bit division predicates, repeat lengths and dependencies across restarts."""
from functools import cache
import subprocess

from . import benchmark, default_model as model, loop_controls, stream
from .loop_controls import expected
from collect import require

SOURCE = model.HERE / "division_restart.S"
ARCHIVE = model.HERE / "division-restart.json.gz"
BINARY_SET = "0ab7f96f977a2a7a7d999025afbdabd1381e8b204092d4d9dfb87abcb342533b"
BASE = (1 << 61) - 1
DELTA = BASE * 8 // 7 + 17
SEED = 123456789012345678
SHORT = (1 << 20, 4)
PHASES = ((1 << 18, 4), (1, 1 << 22))


def layouts():
    # A row is (outer runs, inner trips). Preserve the original build order.
    for kind in ("u64", "positive", "negative"):
        seed = (-97 if kind == "negative" else 97) * 257**7
        for predicate in ("rax", "rcx"):
            for copy in range(2 if kind == "u64" else 1):
                group = kind + ("-lea" if copy else "-test")
                yield group, predicate, ((1 << 19, 8),), dict(
                    DIGITS=1, SEED=seed, SIGNED=int(kind != "u64"), BASE=257, PREDICATE="%" + predicate, COPY=copy)
    for carried, mode in enumerate(("reset", "carry")):
        yield "short-long", mode, PHASES, dict(CARRY=carried)
        yield "long-short", mode, PHASES[::-1], dict(CARRY=carried)
        for gap in (2, 5, 6, 7):
            yield f"gap{gap}", mode, (SHORT,), dict(CARRY=carried, GAP=gap, GAP_LIMIT=7)
    for free, mode in enumerate(("serial", "free")):
        yield "floor", mode, (SHORT,), dict(FREE=free)


def programs():
    for group, mode, phases, options in layouts():
        flags = dict(BASE=BASE, DELTA=DELTA, SEED=SEED, CARRY=0, FREE=0, DIGITS=0,
                     SIGNED=0, GAP=2, GAP_LIMIT=2, COPY=0, PREDICATE="%rcx", RUNS2=0)
        flags.update(options)
        # Seven setup instructions, five to exit, three per phase and eight to check it.
        # A run takes four to restart, two per extra gap slot and three on exit.
        # Digit loops omit the initial LEA and check both quotient and counter.
        runs = sum(r for r, _ in phases)
        divides = sum(r * t for r, t in phases)
        per_run = 7 + 2 * (flags["GAP_LIMIT"] - 2) + 2 * flags["DIGITS"]
        per_divide = 6 - flags["DIGITS"] + flags["COPY"]
        count = 12 + 11 * len(phases) + per_run * runs + per_divide * divides
        spec = dict(case=f"{group}-{mode}", group=group, instructions=count, divides=divides)
        yield spec, flags, phases


def cases():
    return (spec for spec, _, _ in programs())


@cache
def checksum(seed, runs, trips, digits, carried, free):
    """Return the final RDX and the sum of run-ending remainders modulo 2^64."""
    if digits:
        # IDIV truncates toward zero and gives the remainder its dividend's sign.
        value = abs(seed)
        for _ in range(trips):
            require(value > 0, "premature division exit")
            value, remainder = divmod(value, 257)
        require(value == 0, "nonzero final quotient")
        last = remainder if seed >= 0 else -remainder
        total = last * runs
    else:
        require(0 <= seed < BASE and DELTA + BASE <= 1 << 64, "division input overflow")
        # A free divide always starts from the same seed. In a serial run
        # the remainder advances by DELTA for each execution of DIV.
        step = DELTA * (1 if free else trips)
        if carried:
            last, total = seed, 0
            for _ in range(runs):
                last = (last + step) % BASE
                total += last
        else:
            last = (seed + step) % BASE
            total = last * runs
    return last, total % (1 << 64)


def build(work):
    files = {}
    # The linker records this object name in each original ELF symbol table.
    obj = "restarts.o"
    for spec, flags, phases in programs():
        name = spec["case"]
        seed = flags["SEED"]
        for i, (runs, trips) in enumerate(phases, 1):
            last, total = checksum(seed, runs, trips, flags["DIGITS"], flags["CARRY"], flags["FREE"])
            flags.update({f"RUNS{i}": runs, f"TRIPS{i}": trips, f"LAST{i}": last, f"SUM{i}": total})
            if flags["CARRY"]:
                seed = last
        subprocess.run(["gcc", "-c", *(f"-D{k}={v}" for k, v in flags.items()),
                        SOURCE, "-o", obj], cwd=work, check=True)
        subprocess.run(["ld", "-static", "--build-id=none", "-o", name, obj], cwd=work, check=True)
        files[name] = benchmark.Case(work / name, b"", benchmark.sha(b""), spec["instructions"])
    digests = {name: benchmark.sha(case.binary.read_bytes()) for name, case in files.items()}
    require(model.fingerprint(digests) == BINARY_SET, "different division restart binaries")
    return files


def identity():
    return loop_controls.identity(cases(), benchmark.sha(SOURCE.read_bytes()), binaries_sha256=BINARY_SET)


def capture(args, work, files):
    return loop_controls.capture(args, work, files, identity(), cases())


def score(data):
    prices = model.read_model()
    rows, pairs, fixed = [], {}, {}
    for spec, observations, native_ns in loop_controls.runs(data, identity(), cases(), expected):
        group = spec["group"]
        for arm, inputs in observations.items():
            require(0 < inputs["divides"] <= min(spec["divides"], inputs["blocks"]) and not any(
                inputs[k] for k in ("serial_pairs", "parallel_pairs", "indirect", *model.native.REP_LOCALITY)),
                "unexpected division restart activity")
            # Within a pair the branch trace, lengths and DIV positions are identical.
            samples = tuple(inputs[k] for k in ("blocks", "branch_pairs", "changes", "divides"))
            require(fixed.setdefault((arm, group), samples) == samples, "different restart sample positions")
        old, new = observations["before"], observations["current"]
        row = dict(spec, native_ns=native_ns, before_ns=model.estimate_ns(old, prices),
                   current_ns=model.estimate_ns(new, prices), before_pressure_x128=old["pressure_x128"],
                   current_pressure_x128=new["pressure_x128"])
        rows.append(row)
        pairs.setdefault(group, {})[spec["case"].removeprefix(group + "-")] = row

    ratios = {}
    for group, pair in pairs.items():
        if "rax" in pair:
            left, right = "rax", "rcx"
        elif group == "floor":
            left, right = "serial", "free"
        else:
            left, right = "carry", "reset"
        ratios[f"{group}_{left}_over_{right}"] = {
            arm: pair[left][arm + "_ns"] / pair[right][arm + "_ns"] for arm in ("native", "before", "current")
        }
    return loop_controls.comparison(data, rows, median_ratios=ratios)


if __name__ == "__main__":
    stream.run(__doc__, ARCHIVE, build, capture, score)
