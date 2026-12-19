"""Test indexed counter dependencies across different distances between visits."""
from functools import cache
from itertools import product
from random import Random
from struct import pack
import subprocess

from . import benchmark, default_model as model, loop_controls, stream, transfer
from .branch_runs import transitions
from collect import require
from locality_client import sample_positions

SOURCE = model.HERE / "index_spacing.S"
ARCHIVE = model.HERE / "index-spacing.json.gz"
SOURCE_SHA256 = "8891b7d7ab5d4669dce3852185233d8a275d60bce5cb121920e51d200ce78b79"
BINARY_SHA256 = "e055827eb157218c8674f42509f840e2b421ec6247c1bd525d70d3696191e2ab"
KEYS, PER_KEY, ROUNDS = 192, 16, 16384
ROWS = KEYS * PER_KEY
VISITS = ROWS * ROUNDS
# Two instructions start a pass, eight update a counter and advance the
# input index, and two end a pass. The read and write each check the size.
PASS = 2 + 8 * ROWS + 2
INSTRUCTIONS = 10 + ROUNDS * PASS + 10
FAR = (PER_KEY, KEYS)
CELLS = (*product((2, 16), (1, 2, 3, 4, 8, 16)), FAR)


@cache
def keys(group, gap):
    """Visit each chunk of `gap` distinct keys `group` times in order.

    For example, group 2 uses AABB at distance one and ABAB at distance
    two. A full permutation is identical for both groups, so run it once.
    """
    require((group, gap) in CELLS and not KEYS % gap and not PER_KEY % group, "invalid index spacing")
    order = list(range(KEYS))
    Random(831203).shuffle(order)
    sweep = tuple(k for i in range(0, KEYS, gap) for k in order[i:i + gap] * group)
    return sweep * (PER_KEY // group)


def counters(add):
    return pack(f"<{KEYS}I", *(3 * k + 1 + add for k in range(KEYS)))


def fixture(group, gap):
    return counters(0).ljust(4096, b"\0") + pack(f"<{ROWS}I", *keys(group, gap))


def cases():
    output = benchmark.sha(counters(PER_KEY * ROUNDS))
    for group, gap in CELLS:
        name = "permutation" if (group, gap) == FAR else f"group-{group}-gap-{gap}"
        yield dict(case=name, group=group, gap=gap, visits=VISITS, instructions=INSTRUCTIONS,
                   input_sha256=benchmark.sha(fixture(group, gap)), expected_sha256=output)


@cache
def sample_plan():
    """Recover inner-loop positions and the two back edges from exact work."""
    inner, outer = [], []
    hits = [0] * ROWS
    for blocks, target in enumerate(sample_positions(INSTRUCTIONS), 1):
        if 10 <= target < INSTRUCTIONS - 10:
            turn, pos = divmod(target - 10, PASS)
            if pos >= PASS - 2:
                outer.append(turn + 1 < ROUNDS)
            elif pos >= 2:
                i = (pos - 2) // 8
                hits[i] += 1
                inner.append(i + 1 < ROWS)
    counts = dict(blocks=blocks, branch_pairs=sum(max(0, len(edge) - 1) for edge in (inner, outer)),
                  changes=transitions(inner) + transitions(outer))
    return counts, tuple(hits)


def matches(group, gap):
    """Count equal keys after a sampled visit without crossing a pass boundary."""
    order = keys(group, gap)
    hits = sample_plan()[1]

    def count(distance):
        return sum(hits[i] for i in range(ROWS - distance) if order[i] == order[i + distance])

    return dict(sampled_visits=sum(hits), sampled_adjacent=count(1), sampled_at_gap=count(gap))


def check_source():
    require(benchmark.sha(SOURCE.read_bytes()) == SOURCE_SHA256, "different index spacing assembly")


def build(work):
    check_source()
    binary = work / "index-spacing"
    obj = binary.with_suffix(".o")
    subprocess.run(["gcc", "-c", f"-DKEYS={KEYS}", f"-DROWS={ROWS}", f"-DROUNDS={ROUNDS}",
                    SOURCE, "-o", obj], check=True)
    subprocess.run(["ld", "-static", "--build-id=none", "-o", binary, obj], check=True)
    require(benchmark.sha(binary.read_bytes()) == BINARY_SHA256, "different index spacing binary")
    return {s["case"]: benchmark.Case(binary, fixture(s["group"], s["gap"]), s["expected_sha256"], INSTRUCTIONS)
            for s in cases()}


def identity():
    check_source()
    return loop_controls.identity(cases(), SOURCE_SHA256, binary_sha256=BINARY_SHA256,
                                  prior=(transfer.BEFORE_INDEXED, transfer.BEFORE_INDEXED_CLIENT))


def capture(args, work, files):
    return loop_controls.capture(args, work, files, identity(), cases())


def score(data):
    prices = model.read_model()
    counts = sample_plan()[0]
    rows = {}
    for spec, observations, native_ns in loop_controls.runs(data, identity(), cases(), loop_controls.expected):
        cell = spec["group"], spec["gap"]
        row = dict(spec, **counts, **matches(*cell), native_ns=native_ns)
        for arm, work in observations.items():
            raw = dict(work, changes=work["changes"] + work["periodic_changes"])
            require(all(raw[k] == value for k, value in counts.items())
                    and not any(work[k] for k in ("divides", "serial_pairs", "parallel_pairs")),
                    f"{spec['case']}: unexpected index spacing samples")
            row[arm + "_ns"] = model.estimate_ns(work, prices)
            for key in ("pressure_x128", "load_delay_x4", "indirect", "addresses", "regions"):
                row[arm + "_" + key] = work[key]
        rows[cell] = row

    def ratio(a, b):
        return {arm: rows[a][arm + "_ns"] / rows[b][arm + "_ns"] for arm in ("native", "before", "current")}

    comparisons = [dict(group=group, gap=gap, over_permutation=ratio((group, gap), FAR),
                        adjacent_over_spaced=ratio((group, 1), (group, gap)))
                   for group, gap in CELLS if (group, gap) != FAR]
    return loop_controls.comparison(data, list(rows.values()), authority="diagnostic_only", comparisons=comparisons)


def main():
    stream.run(__doc__, ARCHIVE, build, capture, score)


if __name__ == "__main__":
    main()
