"""Compare two moving reads with equal, opposed, unequal or zero steps."""
from functools import cache
from itertools import product
from struct import pack
import subprocess

from . import benchmark, default_model as model, loop_controls, stream
from .branch_runs import transitions
from .loop_controls import expected
from collect import require
from locality_client import sample_positions

SOURCE = model.HERE / "paired_reads.S"
ARCHIVE = model.HERE / "paired-reads.json.gz"
SOURCE_SHA256 = "81fdaa50582cf5378198cd9fcc052f775c996ee1edfc2bd6967ad45f0fd4c9b9"
BINARY_SHA256 = "a9464a277ab679d096a08965e013b9417069065ce28d10b661a54539e9e31c9e"
STEPS = {"forward4": (4, 4), "reverse4": (-4, -4), "forward8": (8, 8), "opposed4": (4, -4),
         "unequal": (4, 8), "fixed": (4, 0), "forward12": (12, 12), "forward16": (16, 16)}
DESTINATIONS = ("inplace", "separate")
ROWS, ROUNDS = 512, 16384
# Dispatch, eight instructions per initialized word, then compute both
# start pointers. Each pass has a four-instruction entry and a two-op latch.
START = 21 + 8 * 4 * ROWS + 13
SPAN = 4 + 8 * ROWS + 2
INSTRUCTIONS = START + ROUNDS * SPAN + 10


def stdin(form, destination):
    return pack("<iiI", *STEPS[form], DESTINATIONS.index(destination))


def output(form, destination, rows=ROWS, rounds=ROUNDS):
    """Return all three buffers including untouched words and the two gaps."""
    def positions(step):
        first = max(0, -(rows - 1) * step)
        return ((first + i * step) // 4 for i in range(rows))

    left = list(range(1, 4 * rows + 1))
    right = [7 + 3 * i for i in range(4 * rows)]
    result = [0] * (4 * rows)
    a, b = STEPS[form]
    for i, j in zip(positions(a), positions(b)):
        # A separate store overwrites the previous pass. In place, the same
        # word is read again only after all other rows have been visited.
        if destination == "inplace":
            left[i] += rounds * right[j]
        else:
            result[i] = left[i] + right[j]
    width = f"{4 * rows}I"
    return pack(f"<{width}64x{width}64x{width}", *left, *right, *result)


@cache
def plan():
    fill, visits, latch = [], [], []
    for blocks, target in enumerate(sample_positions(INSTRUCTIONS), 1):
        if 21 <= target < START - 13:
            fill.append((target - 21) // 8 != 4 * ROWS - 1)
        turn, offset = divmod(target - START, SPAN)
        if 0 <= turn < ROUNDS:
            if offset >= SPAN - 2:
                latch.append(turn != ROUNDS - 1)
            elif offset >= 4:
                visits.append((offset - 4) // 8)
    # Only a taken inner branch exposes the next step to the sampler.
    taken = [i != ROWS - 1 for i in visits]
    edges = fill, taken, latch
    return (dict(blocks=blocks, branch_pairs=sum(max(0, len(x) - 1) for x in edges),
                 changes=sum(map(transitions, edges)), addresses=len(visits)), tuple(visits), sum(taken))


@cache
def samples(form):
    counters, visits, _ = plan()
    step = STEPS[form][0]
    start = max(0, -(ROWS - 1) * step)
    return dict(counters, regions=len({(start + i * step) // 4096 for i in visits}))


def cases():
    for form, destination in product(STEPS, DESTINATIONS):
        a, b = STEPS[form]
        yield dict(case=f"{form}-{destination}", form=form, destination=destination, left_step=a, right_step=b,
                   candidate=a == b and 0 < abs(a) <= 8, visits=ROWS * ROUNDS, instructions=INSTRUCTIONS,
                   input_sha256=benchmark.sha(stdin(form, destination)),
                   expected_sha256=benchmark.sha(output(form, destination)))


def check_source():
    require(benchmark.sha(SOURCE.read_bytes()) == SOURCE_SHA256, "different paired-read assembly")


def build(work):
    check_source()
    binary = work / "paired-reads"
    obj = binary.with_suffix(".o")
    subprocess.run(["gcc", "-c", f"-DROWS={ROWS}", f"-DROUNDS={ROUNDS}", SOURCE, "-o", obj], check=True)
    subprocess.run(["ld", "-static", "--build-id=none", "-o", binary, obj], check=True)
    require(benchmark.sha(binary.read_bytes()) == BINARY_SHA256, "different paired-read binary")
    return {s["case"]: benchmark.Case(binary, stdin(s["form"], s["destination"]),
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
        form, destination = spec["form"], spec["destination"]
        target = samples(form)
        for work in observations.values():
            raw = {k: work[k] for k in target}
            raw["changes"] += work.get("periodic_changes", 0)
            require(raw == target and work["pressure_x128"] > 0
                    and not any(work[k] for k in ("serial_pairs", "parallel_pairs", "divides", "indirect",
                                                 "excess_x4", *model.native.REP_LOCALITY)),
                    f"{spec['case']}: unexpected paired-read samples")
        old, new = observations["before"], observations["current"]
        rows[form, destination] = dict(spec, **target, native_ns=native_ns,
                                       before_ns=model.estimate_ns(old, prices),
                                       current_ns=model.estimate_ns(new, prices),
                                       periodic_changes=new["periodic_changes"],
                                       before_pressure_x128=old["pressure_x128"],
                                       current_pressure_x128=new["pressure_x128"])

    def ratio(left, right):
        return {arm: rows[left][arm + "_ns"] / rows[right][arm + "_ns"] for arm in ("native", "before", "current")}

    comparisons = [dict(form=form, destination=d,
                        over_forward4=ratio((form, d), ("forward4", d)))
                   for form, d in rows if form != "forward4"]
    matched = [dict(form=form, separate_over_inplace=ratio((form, "separate"), (form, "inplace")))
               for form in STEPS]
    return loop_controls.comparison(data, list(rows.values()), sampled_steps=plan()[2],
                                    comparisons=comparisons, matched=matched)


if __name__ == "__main__":
    stream.run(__doc__, ARCHIVE, build, capture, score)
