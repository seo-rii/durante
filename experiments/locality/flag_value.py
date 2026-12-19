"""Compare three ways to materialize a scalar unsigned condition as a full word.

A register progression and a memory table carry the same keys. Within
each source and consumer, only the four instructions that compare, convert
and prepare the next key may change. The gap variant moves an independent
LEA between SETB and MOVZX without changing the instruction multiset.
"""
from functools import cache
from itertools import product
from statistics import median
from struct import pack
import subprocess

from . import benchmark, default_model as model, loop_controls, stream, transfer
from .branch_runs import transitions
from collect import require
from locality_client import sample_positions

SOURCE = model.HERE / "flag_value.S"
ARCHIVE = model.HERE / "flag-value.json.gz"
SOURCE_SHA256 = "596663eb8816ac7a52a8944ce22ca625ef0f24901acf96dffc718901dc722394"
BINARY_SET = "cd163f0e643021db15fcc47e2600a64ca11493a6d58601f09594203a01850db1"
SOURCES = ("register", "memory")
USES = {"store": 0, "short": 2, "long": 5, "select": 2}
FORMS = ("clear", "extend", "gap")
RATIOS = (("extend", "clear"), ("gap", "clear"), ("extend", "gap"))
ROWS, ROUNDS = 2048, 8192
MASK = (1 << 32) - 1
SEED, STEP, LIMIT = 0xffffe352, 0x9e3779b9, 0x7f4a7c15
KEYS = tuple((SEED + i * STEP) & MASK for i in range(ROWS))
STDIN = pack(f"<{3 + ROWS}I", SEED, STEP, LIMIT, *KEYS)


@cache
def output(use):
    values = []
    for i, key in enumerate(KEYS):
        flag = int(key < LIMIT)
        value = flag
        if use == "select":
            value = STEP if flag else 0
        elif use in ("short", "long"):
            value = (flag + 384) ^ i
            if use == "long":
                value = ((5 * value + 3 + SEED) ^ STEP) & MASK
        values.append(value)
    return pack(f"<{ROWS + 1}I", *values, (SEED + ROWS * STEP) & MASK)


def instructions(ops):
    # Thirteen initial instructions and eleven to report the result.
    # Four instructions open a pass, two close it. The inner loop
    # contains the four-instruction probe, its consumer and four to
    # store the word, advance the index and test the back edge.
    return 13 + ROUNDS * (4 + ROWS * (8 + ops) + 2) + 11


def cases():
    for i, (source, use) in enumerate(product(SOURCES, USES)):
        ops = USES[use]
        shared = dict(source=source, use=use, ops=ops, visits=ROWS * ROUNDS, instructions=instructions(ops),
                      input_sha256=benchmark.sha(STDIN), expected_sha256=benchmark.sha(output(use)))
        shift = i % len(FORMS)
        for form in FORMS[shift:] + FORMS[:shift]:
            yield dict(case=f"{source}-{use}-{form}", form=form, **shared)


@cache
def samples(source, ops):
    width = 8 + ops
    span = 4 + ROWS * width + 2
    inner, latch, pages = [], [], set()
    for blocks, target in enumerate(sample_positions(instructions(ops)), 1):
        turn, offset = divmod(target - 13, span)
        if not 0 <= turn < ROUNDS:
            require(target == 0, "sampled flag setup or exit")
        elif offset >= span - 2:
            latch.append(turn + 1 < ROUNDS)
        elif offset >= 4:
            index = (offset - 4) // width
            inner.append(index + 1 < ROWS)
            if source == "memory":
                pages.add(index // 1024)
    return dict(blocks=blocks, addresses=len(inner) if source == "memory" else 0, regions=len(pages),
                branch_pairs=sum(max(0, len(e) - 1) for e in (inner, latch)),
                changes=transitions(inner) + transitions(latch))


def check_source():
    require(benchmark.sha(SOURCE.read_bytes()) == SOURCE_SHA256, "different flag value assembly")


def check_triplet(source, binaries):
    """Check all ELF bytes, including the equal-length loops and their aligned starts."""
    compare = bytes.fromhex("4439148e" if source == "memory" else "4539d3")
    setb, advance = bytes.fromhex("0f92c0"), bytes.fromhex("478d1c03")
    zero, extend = bytes.fromhex("4031c0"), bytes.fromhex("0fb6c0")
    clear = zero + compare + setb + advance
    base = binaries["clear"]
    require(base.count(clear) == 1 and
            base.replace(clear, compare + setb + extend + advance) == binaries["extend"] and
            base.replace(clear, compare + setb + advance + extend) == binaries["gap"],
            "mismatched flag value triplet")


def build(work):
    check_source()
    obj = work / "flag-value.o"
    files, hashes = {}, {}
    for spec in cases():
        case, source, form = spec["case"], spec["source"], spec["form"]
        target = work / case
        flags = dict(ROWS=ROWS, ROUNDS=ROUNDS, MEMORY=int(source == "memory"), CLEAR=int(form == "clear"),
                     GAP=int(form == "gap"), SELECT=int(spec["use"] == "select"), DEPTH=spec["ops"])
        subprocess.run(["gcc", "-c", *(f"-D{k}={v}" for k, v in flags.items()), SOURCE, "-o", obj], check=True)
        subprocess.run(["ld", "-static", "--build-id=none", "-o", target, obj], check=True)
        hashes[case] = benchmark.sha(target.read_bytes())
        files[case] = benchmark.Case(target, STDIN, spec["expected_sha256"], spec["instructions"])
    for source, use in product(SOURCES, USES):
        check_triplet(source, {form: files[f"{source}-{use}-{form}"].binary.read_bytes() for form in FORMS})
    require(model.fingerprint(hashes) == BINARY_SET, "different flag value binaries")
    return files


def identity():
    check_source()
    return loop_controls.identity(cases(), SOURCE_SHA256, binaries_sha256=BINARY_SET,
                                  prior=(transfer.BEFORE_INDEXED, transfer.BEFORE_INDEXED_CLIENT))


def capture(args, work, files):
    return loop_controls.capture(args, work, files, identity(), cases())


def score(data):
    prices = model.read_model()
    rows = {}
    for spec, observations, native_ns in loop_controls.runs(data, identity(), cases(), loop_controls.expected):
        target = samples(spec["source"], spec["ops"])
        row = dict(spec, **target, native_ns=native_ns)
        for arm, work in observations.items():
            raw = dict(work, changes=work["changes"] + work["periodic_changes"])
            require(all(raw[k] == v for k, v in target.items()) and
                    not any(work[k] for k in ("serial_pairs", "parallel_pairs", "indirect", "divides",
                                               "write_evictions", *model.native.REP_LOCALITY)),
                    f"{spec['case']}: unexpected flag value samples")
            row[arm + "_ns"] = model.estimate_ns(work, prices)
            for field in ("excess_x4", "pressure_x128", "load_delay_x4"):
                row[arm + "_" + field] = work[field]
        rows[spec["source"], spec["use"], spec["form"]] = row

    comparisons = []
    for source, use in product(SOURCES, USES):
        cell = dict(source=source, use=use, ratio_error={})
        for left, right in RATIOS:
            a, b = rows[source, use, left], rows[source, use, right]
            key = f"{left}_over_{right}"
            pair = {arm: a[arm + "_ns"] / b[arm + "_ns"] for arm in ("native", "before", "current")}
            cell[key] = pair
            cell["ratio_error"][key] = {arm: abs(pair[arm] / pair["native"] - 1) for arm in ("before", "current")}
        comparisons.append(cell)
    summary = {}
    for left, right in RATIOS:
        key = f"{left}_over_{right}"
        summary[key] = {}
        for arm in ("before", "current"):
            errors = [cell["ratio_error"][key][arm] for cell in comparisons]
            summary[key][arm] = dict(median_ratio_error=median(errors), worst_ratio_error=max(errors))
    return loop_controls.comparison(data, list(rows.values()), authority="diagnostic_only",
                                    comparisons=comparisons, ratio_summary=summary)


if __name__ == "__main__":
    stream.run(__doc__, ARCHIVE, build, capture, score)
