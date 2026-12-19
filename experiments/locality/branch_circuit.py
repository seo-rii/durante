"""Compare exact five-block circuits with permutations of the same flag bytes."""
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

SOURCE = model.HERE / "branch_circuit.S"
ARCHIVE = model.HERE / "branch-circuit.json.gz"
SOURCE_SHA256 = "3e4a208d0783bb01303889a1a8fec437e461043f943c9941b0e23e5952fb934c"
BINARY_SHA256 = "2858fa2b67897457536514a31e2a9e7db973fd4c16cca5bb8e9c6fe859348861"
ROWS, ROUNDS = 54_600, 96
VISITS = ROWS * ROUNDS
INSTRUCTIONS = 15 + 14 * VISITS + 14

# Digits encode two independent branch outcomes. The 4, 24 and 28
# motifs have identical joint counts after expansion. The 25 and 26
# motifs bracket 128 blocks more closely. The last keeps exactly the
# first branch of both-24, including the same permutation when shuffled.
PATTERNS = {
    "both-4": "0132",
    "both-24": "223300021031203311322101",
    "both-25": "2033011233312120022011030",
    "both-26": "20302311201203301213030211",
    "both-28": "2301332033110022100201132132",
    "single-24": "001100001011001111100101",
}
ORDERS = ("repeat", "shuffle")


@cache
def fixture(group, order):
    motif = bytes(8 + 2 * int(c) for c in PATTERNS[group])
    copies, remainder = divmod(ROWS, len(motif))
    require(not remainder and order in ORDERS, "invalid circuit registration")
    data = bytearray(motif) * copies
    if order == "shuffle":
        Random(618491 + len(motif)).shuffle(data)
    # An earlier match in the doubled string would be a shorter circuit.
    period = (data + data).find(data, 1)
    require(period == (ROWS if order == "shuffle" else len(motif)), "unexpected circuit period")
    sums = [copies * ROUNDS * sum(x for x in motif if (x & mask) == flag)
            for mask in (2, 4) for flag in (0, mask)]
    return bytes(data), 5 * period, benchmark.sha(pack("<4Q", *sums))


def cases():
    for group, order in product(PATTERNS, ORDERS):
        raw, period, answer = fixture(group, order)
        yield dict(case=f"{group}-{order}", group=group, order=order, block_period=period,
                   visits=VISITS, instructions=INSTRUCTIONS, input_sha256=benchmark.sha(raw),
                   expected_sha256=answer)


@cache
def sample_plan(rows=ROWS, visits=VISITS):
    """Map every sample to a conditional block or a direct jump arm."""
    first, second, latch = [], [], []
    for blocks, target in enumerate(sample_positions(15 + 14 * visits + 14), 1):
        visit, pos = divmod(target - 15, 14)
        if not 0 <= visit < visits:
            continue
        if pos < 3:
            first.append(visit % rows)
        elif 5 <= pos < 7:
            second.append(visit % rows)
        elif pos >= 9:
            latch.append(visit != visits - 1)
    # The three branch PCs have distinct history slots. Only the first
    # block reads memory, even when the pointer wraps to the first byte.
    pairs = sum(max(0, len(edge) - 1) for edge in (first, second, latch))
    fixed = dict(blocks=blocks, addresses=len(first), regions=len({i // 4096 for i in first}),
                 branch_pairs=pairs)
    return fixed, first, second, transitions(latch)


def count_samples(data, visits):
    fixed, first, second, latch = sample_plan(len(data), visits)
    changes = transitions(data[i] & 2 for i in first) + transitions(data[i] & 4 for i in second)
    return dict(fixed, changes=changes + latch)


def samples(spec):
    return count_samples(fixture(spec["group"], spec["order"])[0], VISITS)


def check_source():
    require(benchmark.sha(SOURCE.read_bytes()) == SOURCE_SHA256, "different circuit assembly")


def assemble(binary, rows, visits):
    check_source()
    obj = binary.with_suffix(".o")
    subprocess.run(["gcc", "-c", f"-DROWS={rows}", f"-DVISITS={visits}", SOURCE, "-o", obj], check=True)
    subprocess.run(["ld", "-static", "--build-id=none", "-o", binary, obj], check=True)


def build(work):
    binary = work / "branch-circuit"
    assemble(binary, ROWS, VISITS)
    require(benchmark.sha(binary.read_bytes()) == BINARY_SHA256, "different circuit binary")
    return {s["case"]: benchmark.Case(binary, fixture(s["group"], s["order"])[0], s["expected_sha256"],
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
        target = samples(spec)
        for work in observations.values():
            raw = {k: work[k] for k in target}
            raw["changes"] += work.get("periodic_changes", 0)
            require(raw == target and work["pressure_x128"] > 0
                    and not any(work[k] for k in ("serial_pairs", "parallel_pairs", "divides", "indirect",
                                                 "excess_x4", *model.native.REP_LOCALITY)),
                    f"{spec['case']}: unexpected circuit samples")
        old, new = observations["before"], observations["current"]
        rows[spec["group"], spec["order"]] = dict(
            spec, **target, native_ns=native_ns, before_ns=model.estimate_ns(old, prices),
            current_ns=model.estimate_ns(new, prices), periodic_changes=new["periodic_changes"],
            before_pressure_x128=old["pressure_x128"], current_pressure_x128=new["pressure_x128"])

    comparisons = []
    for group in PATTERNS:
        repeat, shuffle = rows[group, "repeat"], rows[group, "shuffle"]
        ratios = {arm: shuffle[arm + "_ns"] / repeat[arm + "_ns"] for arm in ("native", "before", "current")}
        comparisons.append(dict(group=group, block_period=repeat["block_period"], shuffle_over_repeat=ratios))
    return loop_controls.comparison(data, list(rows.values()), comparisons=comparisons)


if __name__ == "__main__":
    stream.run(__doc__, ARCHIVE, build, capture, score)
