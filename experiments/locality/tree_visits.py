"""Compare balanced and irregular recursive sums with identical work per pair."""
from bisect import bisect_right
from functools import cache
from itertools import product
from random import Random
from struct import pack
import subprocess

from . import benchmark, default_model as model, loop_controls, stream
from .branch_runs import transitions
from .loop_controls import expected
from collect import require
from locality_client import sample_positions

SOURCE = model.HERE / "tree_visits.S"
ARCHIVE = model.HERE / "tree-visits.json.gz"
SOURCE_SHA256 = "002a4ff8a88770a255c5031c701576961141cc12a03051b6a9257a1a0d87fa86"
BINARY_SHA256 = "7c52a437aa9a00467f71ad43a1b8236a1fbbbe42089ce6bd854509a183eeb524"
DEPTHS = (2, 3, 4, 6, 9, 15)
SHAPES = ("balanced", "irregular")
LEAVES, ROUNDS = 1 << 15, 64


@cache
def fixture(depth, shape):
    """Keep the leaf sequence and every root's sum fixed. Only move the splits."""
    require(depth in DEPTHS and shape in SHAPES, "unknown tree control")
    raw = bytearray()
    rng = Random(906187 + depth)
    leaves = iter(1 + (61 * i + 17) % 251 for i in range(LEAVES))
    digest, height = 0, 0

    def emit(n, level):
        nonlocal digest, height
        if n == 1:
            height = max(height, level)
            value = next(leaves)
            raw.append(value)
        else:
            raw.append(0)
            left = n // 2 if shape == "balanced" else rng.randrange(1, n)
            value = emit(left, level + 1) + emit(n - left, level + 1)
        digest = (9 * digest + value) % (1 << 64)
        return value

    total = sum(emit(1 << depth, 0) for _ in range(LEAVES >> depth))
    # Each pass extends the polynomial hash by one coefficient per return.
    factor = pow(9, len(raw), 1 << 64)
    combined = 0
    for _ in range(ROUNDS):
        combined = (factor * combined + digest) % (1 << 64)
    return bytes(raw), height, benchmark.sha(pack("<QQ", total * ROUNDS, combined))


def cases():
    for depth, shape in product(DEPTHS, SHAPES):
        raw, height, answer = fixture(depth, shape)
        trees = LEAVES >> depth
        splits = LEAVES - trees
        nodes = LEAVES + splits
        require(len(raw) == nodes and raw.count(0) == splits, "wrong tree size")
        # Every leaf executes 7 instructions, every split 12 excluding
        # children. Each node reads a byte and a return address. A split
        # also pops its first subtotal. Root and pass loops each cost four.
        span = 4 + 4 * trees + 7 * LEAVES + 12 * splits
        yield dict(case=f"{shape}-{depth}", shape=shape, depth=depth, max_depth=height,
                   roots=trees, nodes=nodes, leaves=LEAVES, rounds=ROUNDS, visits=ROUNDS * nodes,
                   loads=ROUNDS * (2 * nodes + splits), instructions=11 + ROUNDS * span + 12,
                   input_sha256=benchmark.sha(raw), expected_sha256=answer)


@cache
def samples(depth, shape):
    """Reparse the byte stream to locate function entries in a single pass."""
    raw = fixture(depth, shape)[0]
    starts = []
    cursor = 1  # Reset the input pointer.

    def visit():
        nonlocal cursor
        leaf = raw[len(starts)] != 0
        starts.append(cursor)
        if leaf:
            cursor += 7
        else:
            cursor += 5  # Read, advance, test, branch and call.
            visit()
            cursor += 2  # Save left subtotal and call.
            visit()
            cursor += 5  # Restore, sum, hash and return.

    roots = LEAVES >> depth
    root_span = 4 + 7 * (1 << depth) + 12 * ((1 << depth) - 1)
    for i in range(roots):
        cursor += 1
        visit()
        cursor += 3
        require(cursor == 1 + (i + 1) * root_span, "wrong root size")
    require(len(starts) == len(raw), "trailing tree bytes")
    span = cursor + 3
    entries, more, end, passes = [], [], [], []
    for blocks, target in enumerate(sample_positions(11 + ROUNDS * span + 12), 1):
        turn, pos = divmod(target - 11, span)
        if not 0 <= turn < ROUNDS or pos < 1:
            continue
        if pos == cursor:
            end.append(False)
        elif pos > cursor:
            passes.append(turn != ROUNDS - 1)
        elif (pos - 1) % root_span >= root_span - 3:
            more.append(pos < cursor - 3)
        else:
            index = bisect_right(starts, pos) - 1
            if index >= 0 and pos - starts[index] < 4:
                entries.append(index)
    # Only the four-instruction entry reads outside the stack. All four
    # sampled conditional block PCs have distinct history slots.
    edges = (entries, more, end, passes)
    return dict(blocks=blocks, addresses=len(entries), regions=len({i // 4096 for i in entries}),
                branch_pairs=sum(max(0, len(x) - 1) for x in edges),
                changes=transitions(bool(raw[i]) for i in entries) + transitions(more) + transitions(passes))


def check_source():
    require(benchmark.sha(SOURCE.read_bytes()) == SOURCE_SHA256, "different tree assembly")


def build(work):
    check_source()
    binary = work / "tree-visits"
    obj = binary.with_suffix(".o")
    subprocess.run(["gcc", "-c", f"-DCAPACITY={2 * LEAVES}", f"-DROUNDS={ROUNDS}", SOURCE, "-o", obj], check=True)
    subprocess.run(["ld", "-static", "--build-id=none", "-o", binary, obj], check=True)
    require(benchmark.sha(binary.read_bytes()) == BINARY_SHA256, "different tree binary")
    return {s["case"]: benchmark.Case(binary, fixture(s["depth"], s["shape"])[0], s["expected_sha256"],
                                      s["instructions"]) for s in cases()}


def identity():
    check_source()
    return loop_controls.identity(cases(), SOURCE_SHA256, binary_sha256=BINARY_SHA256)


def capture(args, work, files):
    return loop_controls.capture(args, work, files, identity(), cases())


def score(data):
    prices = model.read_model()
    rows = {}
    for spec, observations, native_ns in loop_controls.runs(data, identity(), cases(), expected):
        depth, shape = spec["depth"], spec["shape"]
        target = samples(depth, shape)
        for work in observations.values():
            raw = {k: work[k] for k in target}
            raw["changes"] += work.get("periodic_changes", 0)
            require(raw == target and not work.get("write_evictions", 0)
                    and not any(work[k] for k in ("serial_pairs", "parallel_pairs", "divides", "indirect",
                                                 "excess_x4", *model.native.REP_LOCALITY)),
                    f"{spec['case']}: unexpected tree samples")
        old, new = observations["before"], observations["current"]
        rows[depth, shape] = dict(
            spec, **target, native_ns=native_ns, before_ns=model.estimate_ns(old, prices),
            current_ns=model.estimate_ns(new, prices), periodic_changes=new["periodic_changes"],
            before_pressure_x128=old["pressure_x128"], current_pressure_x128=new["pressure_x128"])

    comparisons = []
    for depth in DEPTHS:
        balanced, irregular = rows[depth, "balanced"], rows[depth, "irregular"]
        ratios = {arm: irregular[arm + "_ns"] / balanced[arm + "_ns"] for arm in ("native", "before", "current")}
        comparisons.append(dict(depth=depth, irregular_over_balanced=ratios))
    return loop_controls.comparison(data, list(rows.values()), comparisons=comparisons)


if __name__ == "__main__":
    stream.run(__doc__, ARCHIVE, build, capture, score)
