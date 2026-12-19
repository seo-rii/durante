"""Measure consecutive updates of one indexed counter against independent writes."""
from functools import cache
from itertools import product
from random import Random
from struct import pack
import subprocess

from . import benchmark, default_model as model, loop_controls, stream, transfer
from .branch_runs import transitions
from collect import require
from locality_client import sample_positions

SOURCE = model.HERE / "index_reuse.S"
ARCHIVE = model.HERE / "index-reuse.json.gz"
SOURCE_SHA256 = "e2229f34d0bad5c4cef991e3a6b47c2f2fd09e11001f66f8f328cd9bcc666f6f"
BINARY_SHA256 = "8255f34ba96052b3c4720f8d2dae8d23c930d20b3a286bbd49836b005534ff28"
OPERATIONS = ("update", "independent")
RUNS = (1, 2, 3, 4, 6, 8, 12, 16, 32, 64)
KEYS, PER_KEY, ROUNDS = 256, 192, 1536
ROWS = KEYS * PER_KEY
VISITS = ROWS * ROUNDS
# Each pass jumps over the alignment padding, executes seven instructions
# per key, then decrements the pass count and branches.
PASS = 2 + 7 * ROWS + 2
INSTRUCTIONS = 15 + ROUNDS * PASS + 10


def counters(add):
    return pack(f"<{KEYS}I", *range(add, add + KEYS))


@cache
def fixture(run, operation):
    """Repeat a fixed permutation in runs, keeping each key equally frequent."""
    require(run in RUNS and PER_KEY % run == 0 and operation in OPERATIONS, "invalid index control")
    order = list(range(KEYS))
    Random(407013).shuffle(order)
    sweep = b"".join(pack("<I", key) * run for key in order)
    # The update reads its own previous store. The independent arm always
    # reads the final value minus one from an immutable, equally hot table.
    tables = counters(0) + counters(PER_KEY * ROUNDS - 1)
    header = tables + pack("<I", OPERATIONS.index(operation))
    return header.ljust(4096, b"\0") + sweep * (PER_KEY // run)


def cases():
    output = benchmark.sha(counters(PER_KEY * ROUNDS))
    for run, operation in product(RUNS, OPERATIONS):
        yield dict(case=f"{operation}-{run}", run=run, operation=operation, instructions=INSTRUCTIONS,
                   visits=VISITS, adjacent_equal=VISITS - VISITS // run,
                   input_sha256=benchmark.sha(fixture(run, operation)), expected_sha256=output)


@cache
def samples():
    """Replay the two distinct conditional back edges from instruction positions."""
    inner, outer = [], []
    for blocks, target in enumerate(sample_positions(INSTRUCTIONS), 1):
        if 15 <= target < INSTRUCTIONS - 10:
            turn, pos = divmod(target - 15, PASS)
            if pos >= PASS - 2:
                outer.append(turn + 1 < ROUNDS)
            elif pos >= 2:
                inner.append((pos - 2) // 7 + 1 < ROWS)
    return dict(blocks=blocks, branch_pairs=sum(max(0, len(edge) - 1) for edge in (inner, outer)),
                changes=transitions(inner) + transitions(outer))


def check_source():
    require(benchmark.sha(SOURCE.read_bytes()) == SOURCE_SHA256, "different index reuse assembly")


def build(work):
    check_source()
    binary = work / "index-reuse"
    obj = binary.with_suffix(".o")
    subprocess.run(["gcc", "-c", f"-DKEYS={KEYS}", f"-DROWS={ROWS}", f"-DROUNDS={ROUNDS}",
                    SOURCE, "-o", obj], check=True)
    subprocess.run(["ld", "-static", "--build-id=none", "-o", binary, obj], check=True)
    require(benchmark.sha(binary.read_bytes()) == BINARY_SHA256, "different index reuse binary")
    return {s["case"]: benchmark.Case(binary, fixture(s["run"], s["operation"]),
                                      s["expected_sha256"], INSTRUCTIONS) for s in cases()}


def identity():
    check_source()
    return loop_controls.identity(cases(), SOURCE_SHA256, binary_sha256=BINARY_SHA256,
                                  prior=(transfer.BEFORE_INDEXED, transfer.BEFORE_INDEXED_CLIENT))


def capture(args, work, files):
    return loop_controls.capture(args, work, files, identity(), cases())


def score(data):
    prices = model.read_model()
    rows, groups = [], {}
    for spec, observations, native_ns in loop_controls.runs(data, identity(), cases(), loop_controls.expected):
        row = dict(spec, **samples(), native_ns=native_ns)
        for arm, work in observations.items():
            raw = dict(work, changes=work["changes"] + work["periodic_changes"])
            require(all(raw[k] == value for k, value in samples().items())
                    and not any(work[k] for k in ("divides", "serial_pairs", "parallel_pairs")),
                    f"{spec['case']}: unexpected index reuse samples")
            row[arm + "_ns"] = model.estimate_ns(work, prices)
            for key in ("pressure_x128", "load_delay_x4", "indirect", "addresses", "regions"):
                row[arm + "_" + key] = work[key]
        rows.append(row)
        groups.setdefault(spec["run"], {})[spec["operation"]] = row

    # Separate a general cost of repeating an address from a cost specific
    # to reading back a counter that the preceding iteration just wrote.
    ratios = {run: {arm: group["update"][arm + "_ns"] / group["independent"][arm + "_ns"]
                    for arm in ("native", "before", "current")} for run, group in groups.items()}
    comparisons = [dict(run=run, update_over_independent=ratio,
                        relative_to_run_one={arm: v / ratios[1][arm] for arm, v in ratio.items()})
                   for run, ratio in ratios.items()]
    return loop_controls.comparison(data, rows, authority="diagnostic_only", comparisons=comparisons)


def main():
    stream.run(__doc__, ARCHIVE, build, capture, score)


if __name__ == "__main__":
    main()
