"""Compare stable and changing branch outcomes at the same repeated addresses."""
from functools import cache
from random import Random
from statistics import median
from struct import pack
import subprocess

from . import benchmark, default_model as model, loop_controls, stream
from .branch_runs import transitions
from .loop_controls import expected
from collect import require
from locality_client import sample_positions

SOURCE = model.HERE / "branch_reuse.S"
ARCHIVE = model.HERE / "branch-reuse.json.gz"
SOURCE_SHA256 = "2e7b3f994f7ad6514da145e35f6e6d1e54ae6e47030e4bc0e8445dd6ad1142b3"
BINARY_SHA256 = "db9704185176515448277336d0fb7063215da2fe56278a3c19ba78dcb35c48f8"
SPANS = (1, 2, 16, 128, 1024, 8192, 65536)
CAPACITY = max(SPANS)
ROWS, ROUNDS = 1 << 17, 64
VISITS = ROWS * ROUNDS
# Both arms take two instructions. Each 32-decision selector word needs
# four setup instructions and a two-instruction back edge.
WORD = 4 + 32 * (2 + 2 + 6) + 2
PASS = 4 + ROWS // 32 * WORD + 2
INSTRUCTIONS = 15 + ROUNDS * PASS + 12


@cache
def shuffled(size):
    bits = bytearray(size - size // 2) + b"\1" * (size // 2)
    Random(407013 + size).shuffle(bits)
    return bytes(bits)


@cache
def fixture(span, order):
    """Keep all addresses and table bytes identical within a span."""
    require(span in SPANS and ROWS % (2 * span) == 0, "invalid branch span")
    table = shuffled(span)
    if order == "fixed":
        decisions = table * (ROWS // span)
    elif order == "flip":
        decisions = (table + bytes(1 - b for b in table)) * (ROWS // (2 * span))
    else:
        require(order == "random", "unknown branch order")
        # Identical outcomes at every span, including the single fixed address.
        decisions = shuffled(ROWS)
    require(decisions.count(1) == ROWS // 2, "unbalanced branch decisions")
    # TEST is true when the two one-hot values select the same bit.
    masks = bytes(1 << (1 ^ table[i % span] ^ b) for i, b in enumerate(decisions))
    packed = bytes(masks[i] | masks[i + 1] << 2 | masks[i + 2] << 4 | masks[i + 3] << 6
                   for i in range(0, ROWS, 4))
    raw = pack("<I4092x", span - 1) + bytes(1 << b for b in table).ljust(CAPACITY, b"\0") + packed
    return raw, decisions


@cache
def reference(span, order):
    data, decisions = fixture(span, order)
    taken = ROUNDS * sum(i for i, b in enumerate(decisions, 1) if b)
    taken += ROWS * (ROWS // 2) * sum(range(ROUNDS))
    other = VISITS * (VISITS + 1) // 2 - taken
    changes = ROUNDS * transitions(decisions) + (ROUNDS - 1) * (decisions[-1] != decisions[0])
    return benchmark.sha(data), benchmark.sha(pack("<QQ", other, taken)), changes


def cases():
    for span in SPANS:
        # A fixed outcome at one address cannot be balanced.
        orders = ("flip", "random") if span == 1 else ("fixed", "flip", "random")
        for order in orders:
            input_digest, output_digest, changes = reference(span, order)
            yield dict(case=f"{span}-{order}", span=span, order=order, instructions=INSTRUCTIONS,
                       visits=VISITS, taken=VISITS // 2, transitions=changes,
                       input_sha256=input_digest, expected_sha256=output_digest)


@cache
def sample_plan():
    """Locate sampled TESTs, selector loads and the three loop branches."""
    heads, words = [], []
    edges = ([], [], [])
    for blocks, target in enumerate(sample_positions(INSTRUCTIONS), 1):
        if not 15 <= target < INSTRUCTIONS - 12:
            continue
        turn, offset = divmod(target - 15, PASS)
        if offset < 4:
            continue
        if offset >= PASS - 2:
            edges[2].append(turn + 1 < ROUNDS)
            continue
        group, pos = divmod(offset - 4, WORD)
        if pos < 4:
            words.append(group * 8)
        elif pos >= WORD - 2:
            edges[1].append(group + 1 < ROWS // 32)
        else:
            bit, part = divmod(pos - 4, 10)
            if part < 2:
                heads.append(group * 32 + bit)
            elif part >= 4:
                edges[0].append(bit != 31)
    # The four conditional block PCs occupy different history slots.
    pairs = sum(max(0, len(x) - 1) for x in (*edges, heads))
    return blocks, pairs, sum(map(transitions, edges)), heads, words


def samples(spec):
    blocks, pairs, fixed, heads, words = sample_plan()
    span = spec["span"]
    decisions = fixture(span, spec["order"])[1]
    # The selector stream and the table start on disjoint page boundaries.
    regions = len({i // 4096 for i in words}) + len({i % span // 4096 for i in heads})
    changes = fixed + transitions(decisions[i] for i in heads)
    return dict(blocks=blocks, branch_pairs=pairs, changes=changes,
                addresses=len(heads) + len(words), regions=regions)


def reuse(spec):
    """Compare each sampled decision with the previous one at its address."""
    span = spec["span"]
    decisions = fixture(span, spec["order"])[1]
    heads = sample_plan()[3]
    seen, changed = {}, 0
    for i in heads:
        address, value = i % span, decisions[i]
        changed += seen.get(address, value) != value
        seen[address] = value
    return dict(sampled_tests=len(heads), revisits=len(heads) - len(seen), changed_on_revisit=changed)


def check_source():
    require(benchmark.sha(SOURCE.read_bytes()) == SOURCE_SHA256, "different branch reuse assembly")


def build(work):
    check_source()
    binary = work / "branch-reuse"
    obj = binary.with_suffix(".o")
    subprocess.run(["gcc", "-c", f"-DROWS={ROWS}", f"-DROUNDS={ROUNDS}", f"-DCAPACITY={CAPACITY}",
                    SOURCE, "-o", obj], check=True)
    subprocess.run(["ld", "-static", "--build-id=none", "-o", binary, obj], check=True)
    require(benchmark.sha(binary.read_bytes()) == BINARY_SHA256, "different branch reuse binary")
    return {s["case"]: benchmark.Case(binary, fixture(s["span"], s["order"])[0],
                                      s["expected_sha256"], INSTRUCTIONS) for s in cases()}


def identity():
    check_source()
    return loop_controls.identity(cases(), SOURCE_SHA256, binary_sha256=BINARY_SHA256)


def capture(args, work, files):
    return loop_controls.capture(args, work, files, identity(), cases())


def score(data):
    prices = model.read_model()
    rows, groups = [], {}
    for spec, observations, native_ns in loop_controls.runs(data, identity(), cases(), expected):
        target = samples(spec)
        old, new = observations["before"], observations["current"]
        for inputs in observations.values():
            raw = dict(inputs, changes=inputs["changes"] + inputs.get("periodic_changes", 0))
            require(all(raw[k] == value for k, value in target.items()) and inputs["pressure_x128"] > 0
                    and not any(inputs[k] for k in ("serial_pairs", "parallel_pairs", "divides", "indirect",
                                                   "excess_x4", *model.native.REP_LOCALITY)),
                    f"{spec['case']}: unexpected branch reuse samples")
        row = dict(spec, **target, **reuse(spec), native_ns=native_ns, before_ns=model.estimate_ns(old, prices),
                   current_ns=model.estimate_ns(new, prices), periodic_changes=new["periodic_changes"],
                   before_pressure_x128=old["pressure_x128"], current_pressure_x128=new["pressure_x128"])
        rows.append(row)
        groups.setdefault(spec["span"], {})[spec["order"]] = row

    arms = ("native", "before", "current")
    comparisons = []
    for span, group in groups.items():
        ratios = {f"random_over_{order}": {
            arm: group["random"][arm + "_ns"] / group[order][arm + "_ns"] for arm in arms
        } for order in ("fixed", "flip") if order in group}
        comparisons.append(dict(span=span, **ratios))
    pooled = {key: {arm: median(r[key][arm] for r in comparisons if key in r) for arm in arms}
              for key in ("random_over_fixed", "random_over_flip")}
    return loop_controls.comparison(data, rows, comparisons=comparisons, median_ratios=pooled)


if __name__ == "__main__":
    stream.run(__doc__, ARCHIVE, build, capture, score)
