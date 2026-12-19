"""Vary successor order at fixed branch frequency and work in a single ELF."""
from functools import cache
from itertools import pairwise, product
from random import Random
from statistics import median
from struct import pack
import subprocess

from . import benchmark, default_model as model, loop_controls, stream
from .loop_controls import expected
from collect import require
from locality_client import sample_positions

SOURCE = model.HERE / "branch_runs.S"
ARCHIVE = model.HERE / "branch-runs.json.gz"
SOURCE_SHA256 = "d73b55ce0aa1df4d1b6a615c70970258841abdee74af46b284547fb3cd35945e"
BINARY_SHA256 = "e36ccb5e08af75bf0d3b49f07a5d100bf2d2560adf340888298879b9c85ccd7c"
FORMS = ("register", "table")
DENOMINATORS = (2, 4, 8)
ORDERS = ("random", "short", "long", "alternating", "periodic", "sorted")
ROWS, ROUNDS = 1 << 17, 80
VISITS = ROWS * ROUNDS
# Four instructions to start each word, eight per bit and two for the
# word back edge. Each pass has three setup and two final instructions.
WORD = 4 + 64 * 8 + 2
PASS = 3 + ROWS // 64 * WORD + 2
INSTRUCTIONS = 15 + PASS * ROUNDS + 13


def transitions(values):
    return sum(a != b for a, b in pairwise(values))


@cache
def fixture(denominator, order):
    """Generate the same decisions in byte and low-bit-first packed form."""
    # Alternating at 1/2, evenly spaced minority outcomes at lower frequencies.
    if order in ("alternating", "periodic"):
        run = 1 if order == "alternating" else 4
        data = (bytes((denominator - 1) * run) + b"\1" * run) * (ROWS // (denominator * run))
    else:
        run = {"random": 1, "short": 4, "long": 1024, "sorted": 1}[order]
        groups = ROWS // run
        flags = bytearray(groups - groups // denominator) + b"\1" * (groups // denominator)
        if order != "sorted":
            Random(407013).shuffle(flags)
        data = bytes(flags) if run == 1 else b"".join(bytes([b]) * run for b in flags)
    ones = ROWS // denominator
    require(len(data) == ROWS and data.count(1) == ones, "different branch frequency")
    packed = bytes(sum(b << i for i, b in enumerate(data[j:j + 8])) for j in range(0, ROWS, 8))
    # Both sums continue across passes, including the position offset.
    right = ROUNDS * sum(i for i, b in enumerate(data, 1) if b) + ROWS * ones * ROUNDS * (ROUNDS - 1) // 2
    left = VISITS * (VISITS + 1) // 2 - right
    changes = ROUNDS * transitions(data) + (ROUNDS - 1) * (data[0] != data[-1])
    return data + packed, benchmark.sha(pack("<QQ", left, right)), changes


def stdin(form, payload):
    return pack("<I4092x", FORMS.index(form)) + payload


def cases():
    for denominator, order in product(DENOMINATORS, ORDERS):
        payload, output, changes = fixture(denominator, order)
        for form in FORMS:
            yield dict(case=f"{form}-{denominator}-{order}", form=form, denominator=denominator, order=order,
                       visits=VISITS, taken=VISITS // denominator, transitions=changes, instructions=INSTRUCTIONS,
                       input_sha256=benchmark.sha(stdin(form, payload)), expected_sha256=output)


@cache
def sample_plan():
    """Identify each sampled branch by its instruction ordinal, before seeing any report."""
    heads, words = [], []
    edges = ([], [], [])
    for blocks, target in enumerate(sample_positions(INSTRUCTIONS), 1):
        if not 15 <= target < INSTRUCTIONS - 13:
            continue
        turn, offset = divmod(target - 15, PASS)
        if offset < 3:
            continue
        if offset >= PASS - 2:
            edges[2].append(turn != ROUNDS - 1)
            continue
        group, pos = divmod(offset - 3, WORD)
        if pos < 4:
            words.append(group * 8)
        elif pos >= WORD - 2:
            edges[1].append(group != ROWS // 64 - 1)
        else:
            bit, part = divmod(pos - 4, 8)
            if part < 2:
                heads.append(group * 64 + bit)
            elif part >= 4:
                edges[0].append(bit != 63)
    # Each conditional PC has its own history slot. First visits have
    # no predecessor. Only the forward branch depends on the input.
    pairs = sum(max(0, len(x) - 1) for x in (*edges, heads))
    return blocks, pairs, sum(map(transitions, edges)), heads, words


def samples(spec):
    blocks, pairs, fixed, heads, words = sample_plan()
    data = fixture(spec["denominator"], spec["order"])[0]
    offsets = heads if spec["form"] == "table" else words
    return dict(blocks=blocks, branch_pairs=pairs, changes=fixed + transitions(data[i] for i in heads),
                addresses=len(offsets), regions=len({i // 4096 for i in offsets}))


def build(work):
    require(benchmark.sha(SOURCE.read_bytes()) == SOURCE_SHA256, "different branch assembly")
    binary = work / "branch-runs"
    obj = binary.with_suffix(".o")
    subprocess.run(["gcc", "-c", f"-DROWS={ROWS}", f"-DROUNDS={ROUNDS}", SOURCE, "-o", obj], check=True)
    subprocess.run(["ld", "-static", "--build-id=none", "-o", binary, obj], check=True)
    require(benchmark.sha(binary.read_bytes()) == BINARY_SHA256, "different branch binary")
    files = {}
    for spec in cases():
        data = stdin(spec["form"], fixture(spec["denominator"], spec["order"])[0])
        files[spec["case"]] = benchmark.Case(binary, data, spec["expected_sha256"], INSTRUCTIONS)
    return files


def identity():
    require(benchmark.sha(SOURCE.read_bytes()) == SOURCE_SHA256, "different branch assembly")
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
            raw = {k: inputs[k] for k in target}
            raw["changes"] += inputs.get("periodic_changes", 0)
            require(raw == target and inputs["pressure_x128"] > 0
                    and not any(inputs[k] for k in ("serial_pairs", "parallel_pairs", "divides", "indirect",
                                                   "excess_x4", *model.native.REP_LOCALITY)),
                    f"{spec['case']}: unexpected branch samples")
        row = dict(spec, **target, native_ns=native_ns, before_ns=model.estimate_ns(old, prices),
                   current_ns=model.estimate_ns(new, prices), periodic_changes=new["periodic_changes"],
                   before_pressure_x128=old["pressure_x128"],
                   current_pressure_x128=new["pressure_x128"])
        rows.append(row)
        groups.setdefault((spec["form"], spec["denominator"]), {})[spec["order"]] = row

    arms = ("native", "before", "current")
    pairs = {f"random_over_{order}": order for order in ORDERS[1:]}
    comparisons = []
    for (form, denominator), group in groups.items():
        ratios = {key: {
            arm: group["random"][arm + "_ns"] / group[order][arm + "_ns"] for arm in arms
        } for key, order in pairs.items()}
        comparisons.append(dict(form=form, denominator=denominator, **ratios))
    pooled = {key: {arm: median(r[key][arm] for r in comparisons) for arm in arms} for key in pairs}
    return loop_controls.comparison(data, rows, comparisons=comparisons, median_ratios=pooled)


if __name__ == "__main__":
    stream.run(__doc__, ARCHIVE, build, capture, score)
