"""Compare two signed array elements across separate bounds checks at fixed work."""
from functools import cache
from random import Random
from struct import iter_unpack, pack, pack_into
import subprocess

from . import benchmark, default_model as model, loop_controls, stream, transfer
from .branch_runs import transitions
from .loop_controls import expected
from collect import require
from locality_client import sample_positions

SOURCE = model.HERE / "two_reads.S"
ARCHIVE = model.HERE / "two-reads.json.gz"
SOURCE_SHA256 = "bf67e38a48cbb54b8ebda34d15325f62067b82a5f2fc1d09fdce11e4463c889e"
BINARY_SHA256 = "e67d323e205e16e43ad1073ec1a19cb8c8b360fdc56d88216203bb04077afa79"
BEFORE = (transfer.BEFORE_PAIRS, transfer.BEFORE_PAIRS_CLIENT)
ROWS, ROUNDS = 1 << 17, 64
VISITS = ROWS * ROUNDS
# Two guards, the comparison, one of two equal arms and a shared latch.
INSTRUCTIONS = 16 + (2 + 4 + 4 + 2 + 4) * VISITS + 12
ORDERS = {"balanced": ("random", "alternating", "periodic", "long"),
          "biased": ("random", "periodic", "long"), "fixed": ("left", "right")}


@cache
def fixture(group, order):
    """Swap only within each pair. All orders retain the same minima at every index."""
    if group == "fixed":
        flags = bytes([int(order == "right")]) * ROWS
    else:
        denominator = 2 if group == "balanced" else 8
        width = {"random": 1, "alternating": 1, "periodic": 4, "long": 1024}[order]
        flags = (bytes((denominator - 1) * width) + b"\1" * width) * (ROWS // (denominator * width))
        if order == "random":
            shuffled = bytearray(flags)
            Random(401809).shuffle(shuffled)
            flags = bytes(shuffled)

    raw = bytearray(8 * ROWS)
    sums = [0, 0]
    pairs = iter_unpack("<ii", Random(823601).randbytes(len(raw)))
    for i, (side, (a, b)) in enumerate(zip(flags, pairs, strict=True)):
        require(a != b, "ambiguous comparison")
        if (b < a) != side:
            a, b = b, a
        pack_into("<i", raw, 4 * i, a)
        pack_into("<i", raw, 4 * (ROWS + i), b)
        sums[side] += min(a, b) & 0xffffffff
    return bytes(raw), flags, benchmark.sha(pack("<QQ", *(x * ROUNDS for x in sums)))


@cache
def _spec(group, order):
    raw, flags, answer = fixture(group, order)
    flips = ROUNDS * transitions(flags) + (ROUNDS - 1) * (flags[0] != flags[-1])
    return dict(case=f"{group}-{order}", group=group, order=order, visits=VISITS,
                taken=flags.count(1) * ROUNDS, transitions=flips, instructions=INSTRUCTIONS,
                input_sha256=benchmark.sha(raw), expected_sha256=answer)


def cases():
    for group, orders in ORDERS.items():
        for order in orders:
            yield _spec(group, order).copy()


@cache
def sample_plan():
    """Predict samples at four distinct conditional PCs. Neither guard is taken."""
    left = right = 0
    decision, latch, pages = [], [], set()
    for blocks, target in enumerate(sample_positions(INSTRUCTIONS), 1):
        visit, pos = divmod(target - 16, 16)
        if not 0 <= visit < VISITS:
            continue
        if pos < 2:
            left += 1
        elif pos < 6:
            right += 1
            pages.add((visit % ROWS) // 1024)
        elif pos < 10:
            decision.append(visit % ROWS)
            pages.add((ROWS + visit % ROWS) // 1024)
        elif pos >= 12:
            latch.append(visit != VISITS - 1)
    pairs = sum(max(0, n - 1) for n in (left, right, len(decision), len(latch)))
    return blocks, pairs, decision, transitions(latch), right + len(decision), len(pages)


def samples(spec, *, current=False):
    blocks, pairs, decision, fixed, addresses, regions = sample_plan()
    flags = fixture(spec["group"], spec["order"])[1]
    return dict(blocks=blocks, addresses=addresses if current else 0, regions=regions if current else 0,
                branch_pairs=pairs,
                changes=fixed + transitions(flags[i] for i in decision))


def check_source():
    require(benchmark.sha(SOURCE.read_bytes()) == SOURCE_SHA256, "different two-read assembly")


def build(work):
    check_source()
    binary = work / "two-reads"
    obj = binary.with_suffix(".o")
    subprocess.run(["gcc", "-c", f"-DROWS={ROWS}", f"-DVISITS={VISITS}", SOURCE, "-o", obj], check=True)
    subprocess.run(["ld", "-static", "--build-id=none", "-o", binary, obj], check=True)
    require(benchmark.sha(binary.read_bytes()) == BINARY_SHA256, "different two-read binary")
    return {s["case"]: benchmark.Case(binary, fixture(s["group"], s["order"])[0], s["expected_sha256"],
                                      s["instructions"]) for s in cases()}


def identity():
    check_source()
    return loop_controls.identity(cases(), SOURCE_SHA256, binary_sha256=BINARY_SHA256, prior=BEFORE)


def capture(args, work, files):
    return loop_controls.capture(args, work, files, identity(), cases())


def score(data):
    prices = model.read_model()
    rows = {}
    for spec, observations, native_ns in loop_controls.runs(data, identity(), cases(), expected):
        for arm, work in observations.items():
            target = samples(spec, current=arm == "current")
            raw = {k: work[k] for k in target}
            raw["changes"] += work["periodic_changes"]
            require(raw == target and work["pressure_x128"] > 0
                    and not any(work[k] for k in ("serial_pairs", "parallel_pairs", "divides", "indirect",
                                                 "excess_x4", "write_evictions", *model.native.REP_LOCALITY)),
                    f"{spec['case']}: unexpected two-read samples")
        old, new = observations["before"], observations["current"]
        rows[spec["case"]] = dict(spec, **samples(spec, current=True), native_ns=native_ns,
                                  before_ns=model.estimate_ns(old, prices),
                                  current_ns=model.estimate_ns(new, prices),
                                  before_periodic_changes=old["periodic_changes"],
                                  current_periodic_changes=new["periodic_changes"],
                                  before_pressure_x128=old["pressure_x128"], current_pressure_x128=new["pressure_x128"])

    comparisons = []
    for name, row in rows.items():
        if row["order"] != "random":
            reference = "biased-random" if row["group"] == "biased" else "balanced-random"
            ratios = {arm: rows[reference][arm + "_ns"] / row[arm + "_ns"] for arm in ("native", "before", "current")}
            comparisons.append(dict(reference=reference, case=name, random_over_control=ratios))
    return loop_controls.comparison(data, list(rows.values()), comparisons=comparisons)


if __name__ == "__main__":
    stream.run(__doc__, ARCHIVE, build, capture, score)
