"""Compare loop exits driven by a quotient or an independent digit count."""
from functools import cache
from itertools import product
from random import Random
from statistics import median
from struct import pack
import subprocess

from . import benchmark, default_model as model, loop_controls, stream
from .loop_controls import expected
from collect import require

SOURCE = model.HERE / "division_loop.S"
ARCHIVE = model.HERE / "division-loop.json.gz"
BINARY_SET = "153b3c307c8818b633bc831cb369649982097cda3f8e501a9de4078805935665"
LEVELS = {2: (4, 8, 12, 16, 20, 24, 28, 30), 5: (2, 3, 4, 5, 6, 8, 10, 12)}
ROUNDS = {2: 32, 5: 64}
ORDERS = ("random", "runs", "fixed", "long", "grouped")
TARGETS = ("eax", "ecx")


@cache
def table(base, order):
    # Each row stores a positive, signed-32-bit power and its digit count.
    # The quotient and the independent counter reach zero on the same turn.
    levels = LEVELS[base]
    digits = list(levels) * 2048
    Random(407013).shuffle(digits)
    if order == "runs":
        digits = [n for n in digits[:len(digits) // 16] for _ in range(16)]
    elif order == "grouped":
        digits.sort()
    elif order in ("fixed", "long"):
        digits = [levels[3 if order == "fixed" else -1]] * len(digits)
    else:
        require(order == "random", "unknown division order")
    values = {n: pack("<II", base ** (n - 1), n) for n in levels}
    return b"".join(values[n] for n in digits), sum(digits)


def cases():
    for base, signed, order, target in product(LEVELS, (0, 1), ORDERS, TARGETS):
        raw, digits = table(base, order)
        rows = len(raw) // 8
        divides = digits * ROUNDS[base]
        # Three setup and five successful exit instructions. Per pass, four
        # outer-loop instructions, eight per row and five per division.
        count = 8 + ROUNDS[base] * (4 + 8 * rows) + 5 * divides
        yield dict(case=f"{base}-{signed}-{order}-{target}", base=base, signed=signed, order=order,
                   target=target, divides=divides, instructions=count)


def build(work):
    files = {}
    # Give the ELF file symbol a fixed name across builds.
    obj = "division.o"
    for spec in cases():
        base, target, name = spec["base"], spec["target"], spec["case"]
        (work / "table").write_bytes(table(base, spec["order"])[0])
        subprocess.run(["gcc", "-c", f"-DSIGNED={spec['signed']}", f"-DROUNDS={ROUNDS[base]}", f"-DBASE={base}",
                        f"-DTEST=%{target}", "-o", obj, SOURCE], cwd=work, check=True)
        subprocess.run(["ld", "-o", name, obj], cwd=work, check=True)
        # A nonzero quotient or count after any row sets the error exit.
        files[name] = benchmark.Case(work / name, b"", benchmark.sha(b""), spec["instructions"])
    digests = {name: benchmark.sha(case.binary.read_bytes()) for name, case in files.items()}
    require(model.fingerprint(digests) == BINARY_SET, "different division loop binaries")
    return files


def identity():
    return loop_controls.identity(cases(), benchmark.sha(SOURCE.read_bytes()), binaries_sha256=BINARY_SET)


def capture(args, work, files):
    return loop_controls.capture(args, work, files, identity(), cases())


def score(data):
    prices = model.read_model()
    rows, fixed = [], {}
    for spec, observations, native_ns in loop_controls.runs(data, identity(), cases(), expected):
        for arm, inputs in observations.items():
            require(0 < inputs["divides"] <= spec["divides"] and not any(inputs[k] for k in
                    ("serial_pairs", "parallel_pairs", "indirect", *model.native.REP_LOCALITY)),
                    "unexpected division loop activity")
            # DIV/IDIV and the register in TEST leave the branch trace unchanged.
            key = arm, spec["base"], spec["order"]
            samples = inputs["blocks"], inputs["branch_pairs"]
            require(fixed.setdefault(key, samples) == samples, "different loop sample positions")
        old, new = observations["before"], observations["current"]
        rows.append(dict(spec, native_ns=native_ns, before_ns=model.estimate_ns(old, prices),
                         current_ns=model.estimate_ns(new, prices), before_pressure_x128=old["pressure_x128"],
                         current_pressure_x128=new["pressure_x128"]))

    lookup = {(r["base"], r["signed"], r["order"], r["target"]): r for r in rows}

    def ratios(left, right):
        return {arm: median(lookup[(b, s) + left][arm + "_ns"] / lookup[(b, s) + right][arm + "_ns"]
                            for b, s in product(LEVELS, (0, 1))) for arm in ("native", "before", "current")}

    paired = {f"eax_over_ecx_{order}": ratios((order, "eax"), (order, "ecx")) for order in ORDERS}
    for target in TARGETS:
        paired[f"random_over_grouped_{target}"] = ratios(("random", target), ("grouped", target))
    return loop_controls.comparison(data, rows, median_ratios=paired)


if __name__ == "__main__":
    stream.run(__doc__, ARCHIVE, build, capture, score)
