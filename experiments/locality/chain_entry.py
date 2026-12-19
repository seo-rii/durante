"""Compare short pointer walks with and without a NOP on the first hop."""
from functools import cache
from itertools import product
from math import gcd
from struct import pack
import subprocess

from . import benchmark, default_model as model, loop_controls, stream
from .branch_runs import transitions
from .loop_controls import expected
from collect import require
from locality_client import sample_positions

SOURCE = model.HERE / "chain_entry.S"
ARCHIVE = model.HERE / "chain-entry.json.gz"
SOURCE_SHA256 = "a91a788e47b409d0a854496c1eb45dfa4315784b66ee322a0ae9321b2bd271eb"
BINARY_SHA256 = "7b988df7a45e3ae5e1fae16d31aa5f1851a0dfa62f354acf7e31b97216f7af5e"
LAYOUTS = ("direct", "padded")
TRIPS = (2, 3, 16)
STEPS = {"near": 1, "far": 19661}
WORDS = 1 << 18
VISITS = 12 * WORDS + 48
START = 22 + 7 * WORDS + 3


def stdin(layout, trips, order, visits=VISITS):
    require(visits % trips == 0, "partial group")
    return pack("<4I", LAYOUTS.index(layout), trips, visits // trips, STEPS[order])


def output(trips, order, words=WORDS, visits=VISITS):
    # The group ends visit every multiple of gcd(step, words) once per
    # cycle. Only the last few groups require individual additions.
    groups, remainder = divmod(visits, trips)
    require(not remainder, "partial group")
    step = trips * STEPS[order]
    period = words // gcd(step, words)
    whole, tail = divmod(groups, period)
    total = whole * words * (period - 1) // 2
    total += sum(i * step % words for i in range(1, tail + 1))
    return pack("<QQ", 8 * (groups * step % words), 8 * total)


def instructions(trips):
    # The reset, NOP and jump cost three in both layouts. The latch
    # costs five. One jump and twelve instructions write the result and exit.
    return START + (VISITS // trips) * (3 + 4 * trips + 5) + 13


@cache
def plan(layout, trips, order):
    """Predict sampled blocks and adjacent pointer pairs from guest positions."""
    padded = layout == "padded"
    step = STEPS[order]
    fill, entry, loop, latch = [], [], [], []
    pages = set()
    pairs = first = nops = far = 0
    for blocks, target in enumerate(sample_positions(instructions(trips)), 1):
        if 22 <= target < START - 3:
            fill.append((target - 22) // 7 != WORDS - 1)
            continue
        group, pos = divmod(target - START, 4 * trips + 8)
        if not 0 <= group < VISITS // trips:
            require(target == 0, "unexpected dispatch or output sample")
            continue
        if pos >= 3 + 4 * trips:
            latch.append(group + 1 != VISITS // trips)
            continue
        if pos < 3 - padded:
            continue
        # Offset two is the jump in direct and the alignment NOP in
        # padded. Positions three through six are always the first hop.
        visit = max(0, (pos - 3) // 4)
        prefix = padded and visit == 0
        taken = visit + 1 < trips
        (entry if prefix else loop).append(taken)
        word = (group * trips + visit) * step % WORDS
        pages.add(8 * word // 4096)
        if pos == 2:
            nops += 1
        elif taken:
            pairs += 1
            first += prefix
            far += 8 * abs((word + step) % WORDS - word) > 64
    edges = fill, entry, loop, latch
    # A five-cycle load recurrence in the four-instruction self-loop.
    # The initial padded block branches to a different entry PC.
    raw = dict(blocks=blocks, branch_pairs=sum(max(0, len(x) - 1) for x in edges),
               changes=sum(map(transitions, edges)), addresses=len(entry) + len(loop),
               regions=len(pages), excess_x4=16 * len(loop))
    return raw, dict(baseline_pairs=pairs - first, expected_pairs=pairs, expected_far=far,
                     recovered_pairs=first, padding_samples=nops)


def cases():
    for trips, order, layout in product(TRIPS, STEPS, LAYOUTS):
        yield dict(case=f"{layout}-{trips}-{order}", layout=layout, trips=trips, order=order,
                   visits=VISITS, step_bytes=8 * STEPS[order], instructions=instructions(trips),
                   input_sha256=benchmark.sha(stdin(layout, trips, order)),
                   expected_sha256=benchmark.sha(output(trips, order)))


def check_source():
    require(benchmark.sha(SOURCE.read_bytes()) == SOURCE_SHA256, "different chain-entry assembly")


def build(work):
    check_source()
    binary = work / "chain-entry"
    obj = binary.with_suffix(".o")
    subprocess.run(["gcc", "-c", f"-DWORDS={WORDS}", f"-DVISITS={VISITS}", SOURCE, "-o", obj], check=True)
    subprocess.run(["ld", "-static", "--build-id=none", "-o", binary, obj], check=True)
    require(benchmark.sha(binary.read_bytes()) == BINARY_SHA256, "different chain-entry binary")
    return {s["case"]: benchmark.Case(binary, stdin(s["layout"], s["trips"], s["order"]),
                                      s["expected_sha256"], s["instructions"]) for s in cases()}


def identity():
    check_source()
    return loop_controls.identity(cases(), SOURCE_SHA256, binary_sha256=BINARY_SHA256)


def capture(args, work, files):
    return loop_controls.capture(args, work, files, identity(), cases())


def score(data):
    prices = model.read_model()
    rows = {}
    for spec, observations, native_ns in loop_controls.runs(data, identity(), cases(), expected):
        layout, trips, order = spec["layout"], spec["trips"], spec["order"]
        target, prediction = plan(layout, trips, order)
        for work in observations.values():
            raw = {k: work[k] for k in target}
            raw["changes"] += work.get("periodic_changes", 0)
            require(raw == target and work["pressure_x128"] > 0
                    and work["serial_pairs"] <= work["addresses"]
                    and work["serial_far"] == (work["serial_pairs"] if order == "far" else 0)
                    and not any(work[k] for k in ("parallel_pairs", "divides", "indirect",
                                                 *model.native.REP_LOCALITY)),
                    f"{spec['case']}: unexpected chain samples")
        old, new = observations["before"], observations["current"]
        require(old["serial_pairs"] == prediction["baseline_pairs"], "different baseline pair count")
        require(new["serial_pairs"] == prediction["expected_pairs"]
                and new["serial_far"] == prediction["expected_far"], "different first-hop coverage")
        rows[layout, trips, order] = dict(
            spec, **target, **prediction, native_ns=native_ns, before_ns=model.estimate_ns(old, prices),
            current_ns=model.estimate_ns(new, prices), periodic_changes=new["periodic_changes"],
            before_pairs=old["serial_pairs"], current_pairs=new["serial_pairs"],
            before_pressure_x128=old["pressure_x128"], current_pressure_x128=new["pressure_x128"])

    def ratio(left, right):
        return {arm: rows[left][arm + "_ns"] / rows[right][arm + "_ns"] for arm in ("native", "before", "current")}

    comparisons = [dict(trips=t, order=o, padded_over_direct=ratio(("padded", t, o), ("direct", t, o)))
                   for t, o in product(TRIPS, STEPS)]
    matched = [dict(layout=k, trips=t, far_over_near=ratio((k, t, "far"), (k, t, "near")))
               for k, t in product(LAYOUTS, TRIPS)]
    return loop_controls.comparison(data, list(rows.values()), comparisons=comparisons, matched=matched)


if __name__ == "__main__":
    stream.run(__doc__, ARCHIVE, build, capture, score)
