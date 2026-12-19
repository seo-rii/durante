"""Compare two consecutive guards sharing an index in one freestanding ELF.

The first uses two dependent indexed loads. The second reads only registers.
For each span the same lookup, sign test and address order precede three
possible outcomes of the second guard. It can copy the sign, test a separate
fixed bit at each index, or change across visits to the very same index.
"""
from functools import cache
from random import Random
from statistics import median
from struct import pack
import subprocess

from . import benchmark, default_model as model, loop_controls, stream, transfer
from .branch_runs import transitions
from .loop_controls import expected
from collect import require
from locality_client import sample_positions


SOURCE = model.HERE / "indexed_guards.S"
ARCHIVE = model.HERE / "indexed-guards.json.gz"
SOURCE_SHA256 = "54b632e248d6ba3a1cd973457bccf2fe5919312a002a84c022865b59cbbecccc"
BINARY_SHA256 = "375a5fc0879d8383ce4396069a4b928c1fcb1e7c3dcae8c3fbc790bfd94e80f0"
SPANS = (32, 256, 1024, 4096)
ORDERS = ("same", "indexed", "changing")
CAPACITY = max(SPANS)
ROWS, ROUNDS = 65536, 64
VISITS = ROWS * ROUNDS
# Each conditional guard has two distinct two-instruction arms.
STEP = 4 + 2 + 3 + 2 + 6
WORD = 4 + 64 * STEP + 2
PASS = 3 + ROWS // 64 * WORD + 2
INSTRUCTIONS = 18 + ROUNDS * PASS + 14


@cache
def changing():
    # Each index sees equally many zeros and ones within a pass.
    rng = Random(84173)
    first = bytes(rng.getrandbits(1) for _ in range(ROWS // 2))
    return first + bytes(1 - bit for bit in first)


@cache
def fixture(span, order):
    require(span in SPANS and order in ORDERS and ROWS % (2 * span) == 0, "invalid guard fixture")
    indices = list(range(span))
    Random(23743 + span).shuffle(indices)
    # A permutation of 0..span-1 gives each of the four bit pairs equal weight.
    first = bytes(i & 1 for i in indices) * (ROWS // span)
    low = bytes((i >> 1) & 1 for i in indices) * (ROWS // span)
    second = {"same": first, "indexed": low, "changing": changing()}[order]
    entries = [(i & 1) << 31 | (i >> 1) & 1 for i in range(span)]
    selectors = bytes(a ^ b for a, b in zip(second, low, strict=True))
    packed = bytes(sum(b << i for i, b in enumerate(selectors[j:j + 8])) for j in range(0, ROWS, 8))
    raw = (pack("<I4092x", span - 1) + pack(f"<{span}I", *indices).ljust(4 * CAPACITY, b"\0")
           + pack(f"<{span}I", *entries).ljust(4 * CAPACITY, b"\0") + packed)
    return raw, first, second


def checksums(bits):
    require(bits.count(1) == ROWS // 2, "unbalanced guard")
    taken = ROUNDS * sum(i for i, b in enumerate(bits, 1) if b) + ROWS * (ROWS // 2) * sum(range(ROUNDS))
    return VISITS * (VISITS + 1) // 2 - taken, taken


@cache
def reference(span, order):
    raw, first, second = fixture(span, order)
    output = pack("<4Q", *checksums(first), *checksums(second))
    return benchmark.sha(raw), benchmark.sha(output)


def cases():
    for span in SPANS:
        for order in ORDERS:
            stdin, stdout = reference(span, order)
            yield dict(case=f"{span}-{order}", span=span, order=order, instructions=INSTRUCTIONS,
                       visits=VISITS, taken_per_guard=VISITS // 2, input_sha256=stdin, expected_sha256=stdout)


@cache
def sample_plan():
    """Locate both guards, selector loads and back edges by instruction ordinal."""
    heads, guards, words = [], [], []
    edges = ([], [], [])
    for blocks, target in enumerate(sample_positions(INSTRUCTIONS), 1):
        if not 18 <= target < INSTRUCTIONS - 14:
            continue
        turn, offset = divmod(target - 18, PASS)
        if offset < 3:
            continue
        if offset >= PASS - 2:
            edges[2].append(turn + 1 != ROUNDS)
            continue
        group, pos = divmod(offset - 3, WORD)
        if pos < 4:
            words.append(group * 8)
        elif pos >= WORD - 2:
            edges[1].append(group + 1 != ROWS // 64)
        else:
            bit, part = divmod(pos - 4, STEP)
            if part < 4:
                heads.append(group * 64 + bit)
            elif 6 <= part < 9:
                guards.append(group * 64 + bit)
            elif part >= 11:
                edges[0].append(bit != 63)
    pairs = sum(max(0, len(s) - 1) for s in (heads, guards, *edges))
    return blocks, pairs, sum(map(transitions, edges)), heads, guards, words


def samples(spec):
    blocks, pairs, edges, heads, guards, words = sample_plan()
    span = spec["span"]
    _, first, second = fixture(span, spec["order"])
    regions = len({i % span * 4 // 4096 for i in heads}) + len({i // 4096 for i in words})
    changes = edges + transitions(first[i] for i in heads) + transitions(second[i] for i in guards)
    return dict(blocks=blocks, branch_pairs=pairs, changes=changes, indirect=len(heads),
                addresses=len(heads) + len(words), regions=regions)


def guard_counts(spec):
    """Measure the second guard's sampled transitions and changes at a repeated index."""
    _, _, _, heads, guards, _ = sample_plan()
    _, first, second = fixture(spec["span"], spec["order"])
    previous, changed = {}, 0
    for i in guards:
        key = i % spec["span"]
        changed += previous.get(key, second[i]) != second[i]
        previous[key] = second[i]
    return dict(first_changes=transitions(first[i] for i in heads),
                second_changes=transitions(second[i] for i in guards),
                second_samples=len(guards), revisits=len(guards) - len(previous), changed_on_revisit=changed)


def check_source():
    require(benchmark.sha(SOURCE.read_bytes()) == SOURCE_SHA256, "changed indexed guard source")


def build(work):
    check_source()
    binary = work / "indexed-guards"
    obj = binary.with_suffix(".o")
    subprocess.run(["gcc", "-c", f"-DROWS={ROWS}", f"-DROUNDS={ROUNDS}", f"-DCAPACITY={CAPACITY}",
                    SOURCE, "-o", obj], check=True)
    subprocess.run(["ld", "-static", "--build-id=none", "-o", binary, obj], check=True)
    require(benchmark.sha(binary.read_bytes()) == BINARY_SHA256, "changed indexed guard binary")
    return {s["case"]: benchmark.Case(binary, fixture(s["span"], s["order"])[0],
                                      s["expected_sha256"], INSTRUCTIONS) for s in cases()}


def identity():
    check_source()
    return loop_controls.identity(cases(), SOURCE_SHA256, binary_sha256=BINARY_SHA256,
                                  prior=(transfer.BEFORE_ROWS, transfer.BEFORE_ROWS_CLIENT))


def capture(args, work, files):
    return loop_controls.capture(args, work, files, identity(), cases())


def score(data):
    prices = model.read_model()
    rows, groups = [], {}
    for spec, observations, native_ns in loop_controls.runs(data, identity(), cases(), expected):
        target = samples(spec)
        row = dict(spec, **target, **guard_counts(spec), native_ns=native_ns)
        for arm, inputs in observations.items():
            raw = dict(inputs, changes=inputs["changes"] + inputs["periodic_changes"])
            require(all(raw[k] == v for k, v in target.items()) and inputs["pressure_x128"] > 0
                    and not any(inputs[k] for k in ("serial_pairs", "parallel_pairs", "divides",
                                                   "excess_x4", *model.native.REP_LOCALITY)),
                    f"{spec['case']}: unexpected indexed guard samples")
            row[arm + "_ns"] = model.estimate_ns(inputs, prices)
            row[arm + "_pressure_x128"] = inputs["pressure_x128"]
            row[arm + "_periodic_changes"] = inputs["periodic_changes"]
        rows.append(row)
        groups.setdefault(spec["span"], {})[spec["order"]] = row
    comparisons = []
    for span, group in groups.items():
        ratios = {f"changing_over_{order}": {arm: group["changing"][arm + "_ns"] / group[order][arm + "_ns"]
                                             for arm in ("native", "before", "current")} for order in ORDERS[:2]}
        comparisons.append(dict(span=span, **ratios))
    pooled = {key: {arm: median(r[key][arm] for r in comparisons) for arm in ("native", "before", "current")}
              for key in ("changing_over_same", "changing_over_indexed")}
    return loop_controls.comparison(data, rows, comparisons=comparisons, median_ratios=pooled)


if __name__ == "__main__":
    stream.run(__doc__, ARCHIVE, build, capture, score)
