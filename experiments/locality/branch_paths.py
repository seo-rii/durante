"""Compare six branch layouts on identical flags, including a branchless selection."""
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

SOURCE = model.HERE / "branch_paths.S"
ARCHIVE = model.HERE / "branch-paths.json.gz"
SOURCE_SHA256 = "c8c92c02537fd6fb7b29a244ede2c3363e12c9325b77d146bf45408d5244a84b"
BINARY_SHA256 = "72eb59251c1bcf7c50cf54da77ee0216b2844ab3057828ca1c930f1a3f998e1e"
ROWS, ROUNDS = 1 << 17, 80
VISITS = ROWS * ROUNDS
ORDERS = ("random", "bursts", "periodic", "sorted")
# Instructions in the first block, the intervening arms and the back edge.
# In fall the taken arm and the latch form a single six-instruction block.
LAYOUTS = {"fork": (2, 2, 4), "fall": (2, 2, 4), "sub": (3, 2, 4),
           "bridge": (2, 4, 3), "long": (2, 8, 3), "mask": (9, 0, 4)}
PAIRS = (("fall", "fork"), ("bridge", "sub"), ("long", "mask"))


@cache
def fixture(order):
    if order == "periodic":
        flags = bytes((0, 0, 1, 0, 1, 1, 0, 1)) * (ROWS // 8)
    else:
        run = {"random": 1, "bursts": 16, "sorted": 1}[order]
        half = ROWS // (2 * run)
        groups = bytearray(half) + b"\1" * half
        if order != "sorted":
            Random(188851).shuffle(groups)
        flags = bytes(groups) if run == 1 else b"".join(bytes([g]) * run for g in groups)
    require(len(flags) == ROWS and flags.count(1) == ROWS // 2, "different flag frequency")
    # Weight 1+6*i uses a global visit index across all passes.
    first = sum(1 + 6 * i for i, bit in enumerate(flags) if bit)
    right = first * ROUNDS + (ROWS // 2) * 6 * ROWS * ROUNDS * (ROUNDS - 1) // 2
    left = VISITS * (1 + 3 * (VISITS - 1)) - right
    flips = ROUNDS * transitions(flags) + (ROUNDS - 1) * (flags[0] != flags[-1])
    return flags, benchmark.sha(pack("<QQ", left, right)), flips


def stdin(form, order):
    return pack("<I4092x", tuple(LAYOUTS).index(form)) + fixture(order)[0]


def cases():
    for form, order in product(LAYOUTS, ORDERS):
        width = sum(LAYOUTS[form])
        _, answer, flips = fixture(order)
        # Fifteen instructions to dispatch, three to begin and two to
        # end each pass, then the common jump, output and exit.
        instructions = 15 + ROUNDS * (5 + ROWS * width) + 13
        yield dict(case=f"{form}-{order}", form=form, order=order, visits=VISITS, width=width,
                   instructions=instructions, transitions=flips, input_sha256=benchmark.sha(stdin(form, order)),
                   expected_sha256=answer)


@cache
def samples(form, order):
    """Recover the sampled branch outcomes and page visits from instruction ordinals."""
    head, arm, tail = LAYOUTS[form]
    width = head + arm + tail
    span = 5 + ROWS * width
    flags = fixture(order)[0]
    decisions, latch, taken_latch, passes = [], [], [], []
    addresses = []
    for blocks, target in enumerate(sample_positions(15 + ROUNDS * span + 13), 1):
        turn, offset = divmod(target - 15, span)
        if not 0 <= turn < ROUNDS or offset < 3:
            continue
        if offset >= span - 2:
            passes.append(turn != ROUNDS - 1)
            continue
        visit, pos = divmod(offset - 3, width)
        if pos < head:
            addresses.append(visit)
            if form != "mask":
                decisions.append(flags[visit])
        elif form == "fall" and flags[visit]:
            taken_latch.append(visit != ROWS - 1)
        elif pos >= head + arm:
            latch.append(visit != ROWS - 1)
    edges = (decisions, latch, taken_latch, passes)
    return dict(blocks=blocks, addresses=len(addresses), regions=len({a // 4096 for a in addresses}),
                branch_pairs=sum(max(0, len(x) - 1) for x in edges), changes=sum(map(transitions, edges)))


def check_source():
    require(benchmark.sha(SOURCE.read_bytes()) == SOURCE_SHA256, "different path assembly")


def build(work):
    check_source()
    binary = work / "branch-paths"
    obj = binary.with_suffix(".o")
    subprocess.run(["gcc", "-c", f"-DROWS={ROWS}", f"-DROUNDS={ROUNDS}", SOURCE, "-o", obj], check=True)
    subprocess.run(["ld", "-static", "--build-id=none", "-o", binary, obj], check=True)
    require(benchmark.sha(binary.read_bytes()) == BINARY_SHA256, "different path binary")
    return {s["case"]: benchmark.Case(binary, stdin(s["form"], s["order"]), s["expected_sha256"],
                                      s["instructions"]) for s in cases()}


def identity():
    check_source()
    return loop_controls.identity(cases(), SOURCE_SHA256, binary_sha256=BINARY_SHA256)


def capture(args, work, files):
    return loop_controls.capture(args, work, files, identity(), cases())


def score(data):
    prices = model.read_model()
    rows, mask = {}, {}
    for spec, observations, native_ns in loop_controls.runs(data, identity(), cases(), expected):
        form, order = spec["form"], spec["order"]
        target = samples(form, order)
        for arm, work in observations.items():
            # The model prices the nonperiodic subset. Reconstruct the
            # original successor count before comparing it to the trace.
            raw = {k: work[k] for k in target}
            raw["changes"] += work.get("periodic_changes", 0)
            require(raw == target and work["pressure_x128"] > 0
                    and not any(work[k] for k in ("serial_pairs", "parallel_pairs", "divides", "indirect",
                                                 "excess_x4", *model.native.REP_LOCALITY)),
                    f"{spec['case']}: unexpected path samples")
            if form == "mask":
                require(not work.get("periodic_changes", 0) and mask.setdefault(arm, work) == work,
                        "branchless control depends on the flags")
        old, new = observations["before"], observations["current"]
        rows[form, order] = dict(spec, **target, native_ns=native_ns, before_ns=model.estimate_ns(old, prices),
                                 current_ns=model.estimate_ns(new, prices), periodic_changes=new["periodic_changes"],
                                 before_pressure_x128=old["pressure_x128"], current_pressure_x128=new["pressure_x128"])

    arms = ("native", "before", "current")

    def ratio(left, right):
        return {arm: rows[left][arm + "_ns"] / rows[right][arm + "_ns"] for arm in arms}

    comparisons = [dict(form=form, **{f"random_over_{order}": ratio((form, "random"), (form, order))
                                     for order in ORDERS[1:]}) for form in LAYOUTS]
    matched = [dict(order=order, **{f"{a}_over_{b}": ratio((a, order), (b, order))
                                   for a, b in PAIRS}) for order in ORDERS]
    return loop_controls.comparison(data, list(rows.values()), comparisons=comparisons, matched=matched)


if __name__ == "__main__":
    stream.run(__doc__, ARCHIVE, build, capture, score)
