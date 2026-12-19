"""Test a pointer for null, then read the next or current node's payload."""
from functools import cache
from itertools import pairwise, product
from random import Random
from struct import pack, pack_into
import subprocess

from . import benchmark, default_model as model, loop_controls, stream, transfer
from .branch_runs import transitions
from .loop_controls import expected
from collect import require
from locality_client import sample_positions

SOURCE = model.HERE / "pointer_tested.S"
ARCHIVE = model.HERE / "pointer-tested.json.gz"
SOURCE_SHA256 = "801f48bf83cecc42998864727de9b0a9f4bb4cc57706c28005593ee14eebd774"
BINARY_SHA256 = "f72e4de35d9201764cf2a2964d2e9aa4fc227fe13d0ee173395c3ac81e5eb72a"
BEFORE = (transfer.BEFORE_INTERVALS, transfer.BEFORE_INTERVALS_CLIENT)
FORMS = ("next", "same")
ORDERS = ("linear", "random", "small", "near", "far")
NODES, VISITS = 1 << 18, 1 << 23
START = 15 + 11 * NODES + 5
INSTRUCTIONS = START + (3 + 7) * VISITS + 15


@cache
def cycle(order):
    """All cycles start at zero. Only the transition table depends on the layout."""
    if order in ("near", "far"):
        return (0, 1 if order == "near" else NODES // 2)
    count = 1024 if order == "small" else NODES
    tail = list(range(1, count))
    if order != "linear":
        Random(831567).shuffle(tail)
    return (0, *tail)


@cache
def links(order):
    raw = bytearray(4 * NODES)
    # The zero-filled final edge closes the ring. Other unused nodes point to zero.
    for i, j in pairwise(cycle(order)):
        pack_into("<I", raw, 4 * i, j)
    return bytes(raw)


def stdin(form, order):
    return pack("<I", FORMS.index(form)) + links(order)


def output(form, ring, visits):
    """Compose the base-five rolling hash by doubling complete cycles."""
    passes, tail = divmod(visits, len(ring))
    require(not tail and passes > 0 and not passes & (passes - 1), "expected a power of two full cycles")
    h, mod = 0, 1 << 64
    for node in (ring[1:] + ring[:1] if form == "next" else ring):
        h = (5 * h + node) % mod
    scale = pow(5, len(ring), mod)
    for _ in range(passes.bit_length() - 1):
        h = (h * (scale + 1)) % mod
        scale = scale * scale % mod
    return pack("<QQ", passes * sum(ring), h)


@cache
def _spec(form, order):
    ring = cycle(order)
    return dict(case=f"{form}-{order}", form=form, order=order, nodes=len(ring), visits=VISITS,
                instructions=INSTRUCTIONS, input_sha256=benchmark.sha(stdin(form, order)),
                expected_sha256=benchmark.sha(output(form, ring, VISITS)))


def cases():
    for form, order in product(FORMS, ORDERS):
        yield _spec(form, order).copy()


@cache
def sample_plan():
    """Locate samples in initialization, the pointer test and the payload block."""
    fill, walk = [], []
    for blocks, pos in enumerate(sample_positions(INSTRUCTIONS), 1):
        if 15 <= pos < START - 5:
            fill.append((pos - 15) // 11)
        elif START <= pos < START + 10 * VISITS:
            i, slot = divmod(pos - START, 10)
            walk.append((i, slot < 3))
        else:
            require(pos == 0, "unexpected dispatch or output sample")
    return blocks, fill, walk


@cache
def samples(form, order):
    """Replay sampled pages and characterize link reuse independently of client prices."""
    blocks, fill, walk = sample_plan()
    ring = cycle(order)
    pages = [{} for _ in range(1024)]
    # The input buffer immediately follows the arena, with one word for mode.
    regions = sum(loop_controls.new_page(pages, NODES // 64 + (i + 1) // 1024) for i in fill)
    targets = [{} for _ in range(64)]
    cold, distant, heads = 0, 0, 0
    latches = []
    for i, head in walk:
        origin = ring[i % len(ring)]
        target = ring[(i + 1) % len(ring)]
        if head:
            heads += 1
            cold += loop_controls.new_page(targets, target // 64)
            distant += abs(target - origin) >= 64
        else:
            latches.append(i + 1 < VISITS)
        node = origin if head or form == "same" else target
        regions += loop_controls.new_page(pages, node // 64)
    counts = dict(blocks=blocks, addresses=len(fill) + len(walk), regions=regions,
                  branch_pairs=len(fill) + len(walk) - 3,
                  changes=transitions(i + 1 < NODES for i in fill) + transitions(latches))
    return counts, dict(sampled_heads=heads, cold_target_pages=cold, hops_at_least_4k=distant)


def check_source():
    require(benchmark.sha(SOURCE.read_bytes()) == SOURCE_SHA256, "different pointer test assembly")


def build(work):
    check_source()
    binary = work / "pointer-tested"
    obj = binary.with_suffix(".o")
    subprocess.run(["gcc", "-c", f"-DNODES={NODES}", f"-DVISITS={VISITS}", SOURCE, "-o", obj], check=True)
    subprocess.run(["ld", "-static", "--build-id=none", "-o", binary, obj], check=True)
    require(benchmark.sha(binary.read_bytes()) == BINARY_SHA256, "different pointer test binary")
    return {s["case"]: benchmark.Case(binary, stdin(s["form"], s["order"]), s["expected_sha256"],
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
        target, reuse = samples(spec["form"], spec["order"])
        row = dict(spec, **target, **reuse, native_ns=native_ns)
        for arm, work in observations.items():
            raw = {k: work[k] for k in target}
            raw["changes"] += work["periodic_changes"]
            require(raw == target and not any(work[k] for k in (
                "serial_pairs", "parallel_pairs", "divides", "overlapped_divides", "indirect",
                "write_evictions", *model.native.REP_LOCALITY)), f"{spec['case']}: unexpected pointer samples")
            row[arm + "_ns"] = model.estimate_ns(work, prices)
            row[arm + "_load_delay_x4"] = work["load_delay_x4"]
            row[arm + "_pressure_x128"] = work["pressure_x128"]
        rows[spec["case"]] = row

    comparisons = []
    pairs = [(f"{form}-{a}", f"{form}-{b}") for form in FORMS
             for a, b in (("random", "linear"), ("random", "small"), ("far", "near"))]
    pairs.extend((f"next-{order}", f"same-{order}") for order in ORDERS)
    for a, b in pairs:
        ratios = {arm: rows[a][arm + "_ns"] / rows[b][arm + "_ns"] for arm in ("native", "before", "current")}
        comparisons.append(dict(numerator=a, denominator=b, ratios=ratios))
    return loop_controls.comparison(data, list(rows.values()), comparisons=comparisons)


if __name__ == "__main__":
    stream.run(__doc__, ARCHIVE, build, capture, score)
