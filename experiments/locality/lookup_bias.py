"""Cross lookup distance and branch bias at fixed work in one static ELF."""
from functools import cache
from itertools import product
from random import Random
from struct import pack, unpack
import subprocess

from . import benchmark, default_model as model, loop_controls, stream
from .branch_runs import transitions
from .loop_controls import expected
from collect import require
from locality_client import sample_positions

SOURCE = model.HERE / "lookup_bias.S"
ARCHIVE = model.HERE / "lookup-bias.json.gz"
SOURCE_SHA256 = "3e7d26a6fa3d6ff3ff0302130bcb7b2f87d86b8518abe28e0a7f67dfd4f26591"
BINARY_SHA256 = "613ec9d163ebe2fa7593de659dea80640809574557b0d7034425dff5f1f0a202"
SLOTS = {"hot": 64, "sparse": 65536}
THRESHOLDS = {"rare": 1, "frequent": 63, "random": 32, "alternating": 32}
ROWS, ROUNDS = 65536, 96
VISITS = ROWS * ROUNDS
# Four instructions for the two loads and branch, two for either arm,
# four for the back edge. Both table layouts pay for the entire fill.
START = 12 + 7 * 65536 + 4
PASS = 3 + ROWS * (4 + 2 + 4) + 2
INSTRUCTIONS = START + ROUNDS * PASS + 12


@cache
def fixture(layout, pattern):
    """The low six bits give the same table byte under either address map."""
    slots = list(range(ROWS))
    Random(731089).shuffle(slots)
    if pattern == "alternating":
        low = [x for x in slots if x % 64 < 32]
        high = [x for x in slots if x % 64 >= 32]
        slots = [x for pair in zip(low, high, strict=True) for x in pair]
    threshold = THRESHOLDS[pattern]
    decisions = bytes(x % 64 < threshold for x in slots)
    raw = pack("<B4095x", threshold) + pack(f"<{ROWS}H", *(x % SLOTS[layout] for x in slots))
    return raw, decisions


@cache
def reference(pattern):
    decisions = fixture("hot", pattern)[1]
    taken = decisions.count(1)
    right = ROUNDS * sum(i for i, b in enumerate(decisions, 1) if b) + ROWS * taken * sum(range(ROUNDS))
    left = VISITS * (VISITS + 1) // 2 - right
    flips = ROUNDS * transitions(decisions) + (ROUNDS - 1) * (decisions[0] != decisions[-1])
    return ROUNDS * taken, flips, benchmark.sha(pack("<QQ", left, right))


def cases():
    for layout, pattern in product(SLOTS, THRESHOLDS):
        data = fixture(layout, pattern)[0]
        taken, flips, answer = reference(pattern)
        yield dict(case=f"{layout}-{pattern}", layout=layout, pattern=pattern, table_bytes=SLOTS[layout] * 256,
                   visits=VISITS, taken=taken, transitions=flips, instructions=INSTRUCTIONS,
                   input_sha256=benchmark.sha(data), expected_sha256=answer)


@cache
def sample_plan():
    """Map zero-based targets to four distinct conditional PCs."""
    heads, fill, tail, passes = [], [], [], []
    for blocks, target in enumerate(sample_positions(INSTRUCTIONS), 1):
        if 12 <= target < START - 4:
            fill.append((target - 12) // 7 != 65535)
        turn, pos = divmod(target - START, PASS)
        if not 0 <= turn < ROUNDS or pos < 3:
            continue
        if pos >= PASS - 2:
            passes.append(turn != ROUNDS - 1)
            continue
        index, part = divmod(pos - 3, 10)
        if part < 4:
            heads.append(index)
        elif part >= 6:
            tail.append(index != ROWS - 1)
    pairs = sum(max(0, len(x) - 1) for x in (heads, fill, tail, passes))
    # Only the direct index stream contributes to the page history.
    counts = dict(blocks=blocks, branch_pairs=pairs, addresses=len(heads), indirect=len(heads),
                  regions=len({2 * i // 4096 for i in heads}))
    return counts, sum(map(transitions, (fill, tail, passes))), heads


def samples(pattern):
    counts, fixed, heads = sample_plan()
    decisions = fixture("hot", pattern)[1]
    return dict(counts, changes=fixed + transitions(decisions[i] for i in heads))


def local_runs(layout, pattern):
    """Require 16 unchanged prior transitions (17 identical past outcomes).

    The current address completes the pair of short steps. Its branch
    outcome is still unknown when deciding whether to hide the read.
    """
    data, decisions = fixture(layout, pattern)
    indices = unpack(f"<{ROWS}H", data[4096:])
    previous = address = None
    run = steps = total = 0
    for i in sample_plan()[2]:
        now = indices[i] * 256
        steps = steps + 1 if address is not None and abs(now - address) < 32768 else 0
        total += run >= 17 and steps >= 2
        run = run + 1 if previous == decisions[i] else 1
        previous, address = decisions[i], now
    return total


def cold_delay_x4(addresses):
    """Update the table's own page history even on short or initial steps."""
    history = loop_controls.ComparisonPages()
    previous = None
    prior_step = delay = 0
    for address in addresses:
        cold = history.insert(address // 4096)
        step = abs(address - previous) if previous is not None else 0
        if cold and prior_step >= 32768 and step >= 524288:
            cycles = 128 if step >= 4194304 else 64 if step >= 1048576 else 32
            delay += 16 * cycles // 4  # Four instructions in the lookup head.
        previous, prior_step = address, step
    return delay


def load_delay_x4(layout, pattern):
    data = fixture(layout, pattern)[0]
    indices = unpack(f"<{ROWS}H", data[4096:])
    return cold_delay_x4(indices[i] * 256 for i in sample_plan()[2])


def check_source():
    require(benchmark.sha(SOURCE.read_bytes()) == SOURCE_SHA256, "different lookup assembly")


def build(work):
    check_source()
    binary = work / "lookup-bias"
    obj = binary.with_suffix(".o")
    subprocess.run(["gcc", "-c", f"-DROWS={ROWS}", f"-DROUNDS={ROUNDS}", SOURCE, "-o", obj], check=True)
    subprocess.run(["ld", "-static", "--build-id=none", "-o", binary, obj], check=True)
    require(benchmark.sha(binary.read_bytes()) == BINARY_SHA256, "different lookup binary")
    return {s["case"]: benchmark.Case(binary, fixture(s["layout"], s["pattern"])[0], s["expected_sha256"],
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
        layout, pattern = spec["layout"], spec["pattern"]
        target = samples(pattern)
        for work in observations.values():
            raw = {k: work[k] for k in target}
            raw["changes"] += work.get("periodic_changes", 0)
            require(raw == target and not any(work[k] for k in ("serial_pairs", "parallel_pairs", "divides",
                                                               *model.native.REP_LOCALITY)),
                    f"{spec['case']}: unexpected lookup samples")
        old, new = observations["before"], observations["current"]
        delay = load_delay_x4(layout, pattern)
        require(new["load_delay_x4"] == delay, f"{spec['case']}: wrong lookup delay")
        rows[layout, pattern] = dict(spec, **target, local_runs_16=local_runs(layout, pattern), load_delay_x4=delay,
                                     native_ns=native_ns, before_ns=model.estimate_ns(old, prices),
                                     current_ns=model.estimate_ns(new, prices), periodic_changes=new["periodic_changes"],
                                     before_pressure_x128=old["pressure_x128"], current_pressure_x128=new["pressure_x128"])

    def ratio(a, b):
        return {arm: rows[a][arm + "_ns"] / rows[b][arm + "_ns"] for arm in ("native", "before", "current")}

    comparisons = [dict(layout=layout, **{f"random_over_{p}": ratio((layout, "random"), (layout, p))
                                         for p in THRESHOLDS if p != "random"}) for layout in SLOTS]
    matched = [dict(pattern=p, sparse_over_hot=ratio(("sparse", p), ("hot", p))) for p in THRESHOLDS]
    return loop_controls.comparison(data, list(rows.values()), comparisons=comparisons, matched=matched)


if __name__ == "__main__":
    stream.run(__doc__, ARCHIVE, build, capture, score)
