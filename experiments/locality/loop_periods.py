"""Vary the correlation of two consecutive loop lengths at fixed work."""
from collections import Counter
from functools import cache
from itertools import product
from random import Random
from statistics import median
from struct import pack
import subprocess

from . import benchmark, default_model as model, loop_controls, stream
from .loop_controls import expected
from collect import require

SOURCE = model.HERE / "loop_periods.S"
ARCHIVE = model.HERE / "loop-periods.json.gz"
BINARY_SET = "b9ae269bd0d5365203726c92ec657ded4f0ea3ddcbdb4c9e9f793d73c6f183b6"
# period -> copies of each distinct trip count, passes over the table
FAMILIES = {16: (1024, 116), 32: (512, 52)}
OPS = ("alu", "popcnt")
MASK = (1 << 32) - 1


@cache
def tables(period):
    copies, _ = FAMILIES[period]
    x = list(range(2, period - 1)) * copies
    Random(407013).shuffle(x)
    paired = [period - n for n in x]
    shuffled = paired.copy()
    Random(903017).shuffle(shuffled)
    histogram = {n: copies for n in range(2, period - 1)}
    result = {}
    for order, y in (("paired", paired), ("shuffled", shuffled), ("equal", x)):
        require(Counter(x) == Counter(y) == histogram and sum(x) + sum(y) == len(x) * period,
                "different loop length distribution")
        result[order] = b"".join(pack("<II", a, b) for a, b in zip(x, y, strict=True))
    return result


def value(n, op):
    result = n
    while n:
        result = (result + (n.bit_count() if op == "popcnt" else n)) & MASK
        result = ((result << 5) | (result >> 27)) & MASK
        if op == "alu":
            result ^= n
        n -= 1
    return result


def cases():
    for period, op in product(FAMILIES, OPS):
        copies, rounds = FAMILIES[period]
        rows = copies * (period - 3)
        iterations = period * rows * rounds
        # Three instructions at entry and seven at exit. Each pass adds four
        # instructions, ten per pair and five per inner-loop iteration.
        instructions = 10 + rounds * (4 + 10 * rows) + 5 * iterations
        checksum = sum(value(n, op) for n in range(2, period - 1)) * copies * rounds & MASK
        for order, data in tables(period).items():
            yield dict(case=f"{period}-{op}-{order}", period=period, op=op, order=order, rounds=rounds,
                       rows=rows, iterations=iterations, instructions=instructions, checksum=checksum,
                       table_sha256=benchmark.sha(data), expected_sha256=benchmark.sha(b""))


def check_image(templates, key, elf, data):
    prefix, embedded, suffix = elf.partition(data)
    require(embedded and data not in suffix, "missing or repeated loop table")
    require(templates.setdefault(key, (prefix, suffix)) == (prefix, suffix),
            "loop binaries differ outside the table")


def build(work):
    files, digests, templates = {}, {}, {}
    for spec in cases():
        name, period, op = spec["case"], spec["period"], spec["op"]
        data = tables(period)[spec["order"]]
        (work / "table").write_bytes(data)
        subprocess.run(["gcc", "-c", f"-DROUNDS={spec['rounds']}", f"-DPOP={int(op == 'popcnt')}",
                        f"-DCHECKSUM=0x{spec['checksum']:08x}", "-o", "periods.o", SOURCE], cwd=work, check=True)
        subprocess.run(["ld", "-static", "--build-id=none", "-o", name, "periods.o"], cwd=work, check=True)
        elf = (work / name).read_bytes()
        check_image(templates, (period, op), elf, data)
        digests[name] = benchmark.sha(elf)
        files[name] = benchmark.Case(work / name, b"", spec["expected_sha256"], spec["instructions"])
    require(model.fingerprint(digests) == BINARY_SET, "different loop period binaries")
    return files


def identity():
    return loop_controls.identity(cases(), benchmark.sha(SOURCE.read_bytes()), binaries_sha256=BINARY_SET)


def capture(args, work, files):
    return loop_controls.capture(args, work, files, identity(), cases())


def score(data):
    prices = model.read_model()
    rows = []
    for spec, observations, native_ns in loop_controls.runs(data, identity(), cases(), expected):
        for inputs in observations.values():
            require(inputs["branch_pairs"] > 0 and not any(inputs[k] for k in
                    ("serial_pairs", "parallel_pairs", "divides", "indirect", *model.native.REP_LOCALITY)),
                    "unexpected loop activity")
        old, new = observations["before"], observations["current"]
        raw = new["changes"] + new["periodic_changes"]
        require(old["branch_pairs"] == new["branch_pairs"] and old["changes"] == raw,
                "loop probe changed the raw successor counts")
        rows.append(dict(spec, native_ns=native_ns, before_ns=model.estimate_ns(old, prices),
                         current_ns=model.estimate_ns(new, prices), before_changes=old["changes"],
                         current_changes=raw, periodic_changes=new["periodic_changes"],
                         before_pressure_x128=old["pressure_x128"],
                         current_pressure_x128=new["pressure_x128"]))

    arms = ("native", "before", "current")
    pairs = {"shuffled_over_paired": ("shuffled", "paired"), "equal_over_paired": ("equal", "paired"),
             "shuffled_over_equal": ("shuffled", "equal")}
    comparisons = []
    for period, op in product(FAMILIES, OPS):
        group = {r["order"]: r for r in rows if r["period"] == period and r["op"] == op}
        ratios = {}
        for key, (left, right) in pairs.items():
            ratios[key] = {
                arm: group[left][arm + "_ns"] / group[right][arm + "_ns"] for arm in arms}
        comparisons.append(dict(period=period, op=op, **ratios))
    pooled = {key: {arm: median(r[key][arm] for r in comparisons) for arm in arms} for key in pairs}
    return loop_controls.comparison(data, rows, comparisons=comparisons, median_ratios=pooled)


if __name__ == "__main__":
    stream.run(__doc__, ARCHIVE, build, capture, score)
