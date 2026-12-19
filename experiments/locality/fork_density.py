"""Compare adjacent conditional tests on repeated, mixed and shuffled paths.

Every visit uses two successive tests followed by a loop latch. Three
sites branch both ways, including both versions of the second test.
Keep the joint outcomes fixed across schedules, even for rare outcomes.
"""
from functools import cache
from itertools import product
import subprocess

from . import benchmark, default_model as model, fork_history, loop_controls, stream, transfer
from collect import require
from locality_client import sample_positions

SOURCE = model.HERE / "fork_density.S"
ARCHIVE = model.HERE / "fork-density.json.gz"
SOURCE_SHA256 = "f1b9f9ebeaa7b099895705b9efbe123f880173f1e904d338d1173ff5ba3ca392"
BINARY_SHA256 = "e56d29c7290954a3682fb2fd9afda8dff8d05f60e13a24f71a29045ee6911dd3"
BEFORE = (transfer.BEFORE_COMPARISONS, transfer.BEFORE_COMPARISONS_CLIENT)
GROUPS = ("balanced", "biased", "sparse", "coupled")
ORDERS = fork_history.ORDERS
ROWS, VISITS = fork_history.ROWS, fork_history.VISITS
START, SPAN = 12, 6 + 7 + 3
INSTRUCTIONS = START + SPAN * VISITS + 12


@cache
def stdin(group, order):
    # Reuse the six-bit tokens of the alternating test and join control.
    # A piece of sixteen visits now spans 48 blocks, with fresh gaps of
    # 12 or 24. A repeated 64-visit motif spans 192 blocks.
    tokens = fork_history.tokens(order)
    if group == "coupled":
        # Balanced marginal outcomes that disagree on one visit in eight.
        return bytes((v & 1) + 2 * ((v & 1) ^ (v & 14 == 0)) for v in tokens)
    mask = {"balanced": 1, "biased": 3, "sparse": 7}[group]
    shift = max(2, mask.bit_length())
    return bytes((v & mask == mask) + 2 * (v >> shift & mask == mask) for v in tokens)


def distinct_paths(data, blocks):
    """Count circular block windows starting at the first test."""
    visits, tail = divmod(blocks, 3)
    # The PC of the first test is fixed. Only the next PC reveals bit zero.
    mask = 1 if tail == 2 else 0
    padded = data + data[:visits]
    return len({(padded[i:i + visits], padded[i + visits] & mask) for i in range(len(data))})


@cache
def _spec(group, order):
    data = stdin(group, order)
    # The two accumulators use exactly the weights of the first two
    # outputs of the three-fork control.
    expected = fork_history.answer(data)[:16]
    return dict(case=f"{group}-{order}", group=group, order=order,
                instructions=INSTRUCTIONS, visits=VISITS, period_blocks=3 * (data + data).find(data, 1),
                paths_32=distinct_paths(data, 32), paths_64=distinct_paths(data, 64),
                joint=[data.count(i) for i in range(4)], input_sha256=benchmark.sha(data),
                expected_sha256=benchmark.sha(expected))


def cases():
    for key in product(GROUPS, ORDERS):
        spec = _spec(*key)
        yield dict(spec, joint=spec["joint"].copy())


@cache
def samples(group, order):
    """Replay successor changes at each sampled PC without predicting them."""
    data = stdin(group, order)
    previous = {}
    pairs = changes = indirect = 0
    for blocks, pos in enumerate(sample_positions(INSTRUCTIONS), 1):
        visit, offset = divmod(pos - START, SPAN)
        if not 0 <= visit < VISITS:
            require(pos == 0, "unexpected setup or output sample")
            continue
        flags = data[visit % ROWS]
        first, second = 1 + (flags & 1), 3 + (flags >> 1)
        if offset < 6:
            site, target = 0, first
        elif offset < 13:
            site, target = first, second
        else:
            site, target = second, 0 if visit + 1 < VISITS else 5
        indirect += offset < 13
        if site in previous:
            pairs += 1
            changes += previous[site] != target
        previous[site] = target
    return dict(blocks=blocks, addresses=0, regions=0, indirect=indirect,
                branch_pairs=pairs, changes=changes, divides=0, excess_x4=0)


def check_source():
    require(benchmark.sha(SOURCE.read_bytes()) == SOURCE_SHA256, "different fork density assembly")


def build(work):
    check_source()
    binary = work / "fork-density"
    obj = binary.with_suffix(".o")
    subprocess.run(["gcc", "-c", f"-DROWS={ROWS}", f"-DVISITS={VISITS}", SOURCE, "-o", obj], check=True)
    subprocess.run(["ld", "-static", "--build-id=none", "-o", binary, obj], check=True)
    require(benchmark.sha(binary.read_bytes()) == BINARY_SHA256, "different fork density binary")
    return {s["case"]: benchmark.Case(binary, stdin(s["group"], s["order"]),
                                      s["expected_sha256"], INSTRUCTIONS) for s in cases()}


def identity():
    check_source()
    return loop_controls.identity(cases(), SOURCE_SHA256, binary_sha256=BINARY_SHA256, prior=BEFORE)


def capture(args, work, files):
    return loop_controls.capture(args, work, files, identity(), cases())


def score(data):
    prices = model.read_model()
    rows = {}
    for spec, observations, native_ns in loop_controls.runs(data, identity(), cases(), loop_controls.expected):
        key = spec["group"], spec["order"]
        target = samples(*key)
        row = dict(spec, **target, native_ns=native_ns)
        for arm, work in observations.items():
            raw = dict(work, changes=work["changes"] + work["periodic_changes"])
            require(all(raw[k] == v for k, v in target.items()) and work["pressure_x128"] > 0
                    and not any(work[k] for k in ("serial_pairs", "parallel_pairs", "overlapped_divides",
                                                 "write_evictions", "load_delay_x4", *model.native.REP_LOCALITY)),
                    f"{spec['case']}: unexpected adjacent fork samples")
            row[arm + "_ns"] = model.estimate_ns(work, prices)
            for field in ("periodic_changes", "pressure_x128"):
                row[arm + "_" + field] = work[field]
        rows[key] = row

    def ratio(group, a, b):
        return {arm: rows[group, a][arm + "_ns"] / rows[group, b][arm + "_ns"]
                for arm in ("native", "before", "current")}

    comparisons = [dict(group=g, shuffled_over_repeat=ratio(g, "shuffled", "repeat"),
                        shuffled_over_fragments=ratio(g, "shuffled", "fragments"),
                        fragments_over_repeat=ratio(g, "fragments", "repeat")) for g in GROUPS]
    return loop_controls.comparison(data, list(rows.values()), authority="diagnostic_only",
                                    comparisons=comparisons)


if __name__ == "__main__":
    stream.run(__doc__, ARCHIVE, build, capture, score)
