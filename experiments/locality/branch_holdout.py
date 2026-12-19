"""Check unequal branch paths on three equivalent two-threshold reductions."""
from bisect import bisect_right
from collections import defaultdict
from functools import cache
from itertools import accumulate, product
from random import Random
from struct import pack
import subprocess

from . import benchmark, default_model as model, loop_controls, stream, transfer
from .branch_runs import transitions
from .loop_controls import expected
from collect import require
from locality_client import sample_positions

SOURCE = model.HERE / "branch_holdout.S"
ARCHIVE = model.HERE / "branch-holdout.json.gz"
SOURCE_SHA256 = "8f9afdcd0da886401b23316741fc7689b2fa4d46ce29f581fa9060070c04911c"
BINARY_SHA256 = {
    "fork": "a2d06df36be901ce494ef7a9488cbf96a01aac44274331010dee8e7fb0055c98",
    "guards": "415c4003adfbc1fa8ae48623985bf0c4bd5dd04e96ba9508b81cbf07f927b13c",
    "rare": "ffdaafc0a2d76a8fc323573a1a55bec9fbd7d7feddf756de55df82ea4cbb58b7",
}
ROWS, ROUNDS = 1 << 16, 96
ORDERS = ("random", "tiles", "zigzag", "sorted")

# Each executed block has an instruction count, a conditional branch site
# (identified by the block's entry PC), and its outcome. Falling through
# the last adjustment puts its three instructions in the latch block.
LATCH = (3, "latch", None)
EXTENDED = (6, "extended", None)
PATHS = {
    "fork": (((3, "first", False), (4, None, None), LATCH),
             ((3, "first", True), (9, "second", True), LATCH),
             ((3, "first", True), (9, "second", False), EXTENDED)),
    "guards": (((7, "first", True), LATCH),
               ((7, "first", False), (5, "second", True), LATCH),
               ((7, "first", False), (5, "second", False), EXTENDED)),
    "rare": (((7, "first", True), (2, "second", True), LATCH),
             ((7, "first", True), (2, "second", False), EXTENDED),
             ((7, "first", False), (5, "surcharge", False), EXTENDED)),
}


@cache
def fixture(order):
    values = list(range(ROWS))
    if order in ("random", "tiles"):
        Random(527099).shuffle(values)
        if order == "tiles":
            for i in range(0, ROWS, 37):
                values[i:i + 37] = sorted(values[i:i + 37])
    elif order == "zigzag":
        values = [v for pair in zip(values[:ROWS // 2], values[ROWS // 2:]) for v in pair]
    else:
        require(order == "sorted", "unknown threshold order")
    bands = bytes((x > 32767) + (x > 64511) for x in values)
    # Visit ordinals continue across the 96 passes over the same permutation.
    shift = ROWS * sum(range(ROUNDS))
    sums = [sum(max(0, x - limit) * (i * ROUNDS + shift) for i, x in enumerate(values, 1))
            for limit in (0, 32767, 64511)]
    return pack(f"<{ROWS}H", *values), bands, benchmark.sha(pack("<QQQ", *sums))


@cache
def widths(form):
    return tuple(sum(block[0] for block in path) for path in PATHS[form])


def cases():
    for form, order in product(PATHS, ORDERS):
        raw, bands, answer = fixture(order)
        # Twelve instructions before the passes and thirteen for output and exit.
        span = 5 + sum(bands.count(band) * width for band, width in enumerate(widths(form)))
        yield dict(case=f"{form}-{order}", form=form, order=order, visits=ROWS * ROUNDS,
                   instructions=12 + ROUNDS * span + 13, input_sha256=benchmark.sha(raw),
                   expected_sha256=answer)


@cache
def samples(form, order):
    """Locate each sample in a variable-length path by its instruction ordinal."""
    bands = fixture(order)[1]
    lengths = widths(form)
    starts = list(accumulate((lengths[b] for b in bands), initial=0))
    span = 3 + starts[-1] + 2
    addresses, edges = [], defaultdict(list)
    for blocks, target in enumerate(sample_positions(12 + ROUNDS * span + 13), 1):
        turn, offset = divmod(target - 12, span)
        if not 0 <= turn < ROUNDS or offset < 3:
            continue
        if offset >= span - 2:
            edges["pass"].append(turn != ROUNDS - 1)
            continue
        visit = bisect_right(starts, offset - 3) - 1
        pos = offset - 3 - starts[visit]
        path = PATHS[form][bands[visit]]
        if pos < path[0][0]:
            addresses.append(2 * visit)
        for length, site, taken in path:
            if pos < length:
                if site:
                    edges[site].append(visit != ROWS - 1 if taken is None else taken)
                break
            pos -= length
    return dict(blocks=blocks, addresses=len(addresses), regions=len({a // 4096 for a in addresses}),
                branch_pairs=sum(len(x) - 1 for x in edges.values()), changes=sum(map(transitions, edges.values())))


def check_source():
    require(benchmark.sha(SOURCE.read_bytes()) == SOURCE_SHA256, "different threshold assembly")


def build(work):
    check_source()
    files = {}
    for form, digest in BINARY_SHA256.items():
        binary = work / f"branch-holdout-{form}"
        obj = binary.with_suffix(".o")
        subprocess.run(["gcc", "-c", f"-DROWS={ROWS}", f"-DROUNDS={ROUNDS}", f"-DFORK={int(form == 'fork')}",
                        f"-DRARE={int(form == 'rare')}", SOURCE, "-o", obj], check=True)
        subprocess.run(["ld", "-static", "--build-id=none", "-o", binary, obj], check=True)
        require(benchmark.sha(binary.read_bytes()) == digest, f"different {form} binary")
        files[form] = binary
    return {s["case"]: benchmark.Case(files[s["form"]], fixture(s["order"])[0], s["expected_sha256"],
                                      s["instructions"]) for s in cases()}


def identity():
    check_source()
    return loop_controls.identity(cases(), SOURCE_SHA256, binary_sha256=BINARY_SHA256.copy())


def capture(args, work, files):
    return loop_controls.capture(args, work, files, identity(), cases())


def score(data, *, previous=False):
    prices = model.read_model()
    rows = {}
    meta = identity()
    if previous:
        meta.update(current_source=transfer.BEFORE_HOPS, current=transfer.BEFORE_HOPS_CLIENT)
        data = dict(data, rows=transfer.earlier_observations("branch_holdout", data, "rows"))
    for spec, observations, native_ns in loop_controls.runs(data, meta, cases(), expected):
        form, order = spec["form"], spec["order"]
        target = samples(form, order)
        for work in observations.values():
            raw = {k: work[k] for k in target}
            raw["changes"] += work.get("periodic_changes", 0)
            require(raw == target and work["pressure_x128"] > 0
                    and not any(work[k] for k in ("serial_pairs", "parallel_pairs", "divides", "indirect",
                                                 "excess_x4", *model.native.REP_LOCALITY)),
                    f"{spec['case']}: unexpected threshold samples")
        old, new = observations["before"], observations["current"]
        rows[form, order] = dict(spec, **target, native_ns=native_ns, before_ns=model.estimate_ns(old, prices),
                                 current_ns=model.estimate_ns(new, prices), periodic_changes=new["periodic_changes"],
                                 before_pressure_x128=old["pressure_x128"], current_pressure_x128=new["pressure_x128"])

    def ratio(left, right):
        return {arm: rows[left][arm + "_ns"] / rows[right][arm + "_ns"] for arm in ("native", "before", "current")}

    comparisons = [dict(form=form, **{f"random_over_{order}": ratio((form, "random"), (form, order))
                                     for order in ORDERS[1:]}) for form in PATHS]
    matched = [dict(order=order, guards_over_fork=ratio(("guards", order), ("fork", order))) for order in ORDERS]
    return loop_controls.comparison(data, list(rows.values()), comparisons=comparisons, matched=matched)


if __name__ == "__main__":
    stream.run(__doc__, ARCHIVE, build, capture, score)
