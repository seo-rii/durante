"""Swap two independent loads feeding the same scalar comparison.

One pointer walks consecutive dense words. The other selects indexed
lines from a disjoint array. Compare addresses already available at entry
with addresses computed by two LEAs before the loads. In each layout the
executables differ only in MOV order, with identical comparison operands
and a weighted sum of both values for each branch outcome.
"""
from functools import cache
from itertools import product
from struct import iter_unpack, pack, unpack_from
import subprocess

from . import benchmark, default_model as model, loop_controls, stream, transfer
from .branch_runs import transitions
from .sparse_compare import ORDERS, ROWS, stdin
from collect import require
from locality_client import sample_positions

SOURCE = model.HERE / "disjoint_pair.S"
ARCHIVE = model.HERE / "disjoint-pair.json.gz"
SOURCE_SHA256 = "d3fd3656f0e1d0b1389e49130b787a1501d4a72c7ea789ef237235f807b918a0"
BINARY_SHA256 = {
    "target": "e178078ce2fb3a8d045e91978917885e10f082cc227accb1acfee7fa0464b36c",
    "dense": "fced8138a18fbb0afb204a374ca511ec3689bfe16150c6ad43a710f2d4876d16",
    "lea-target": "ecc1221328ad114049b1fcfeb06870dc96547f18b5cbb9c3097b401e40c542a2",
    "lea-dense": "2c062d77bdd82f94e840ea9b9f537a401b98c116dd24ca4a5eddff3c3b50e6eb",
}
BEFORE = (transfer.BEFORE_COMPARISONS, transfer.BEFORE_COMPARISONS_CLIENT)
PROFILES = ("near", "scan", "random")
ROUNDS = 16
LAYOUTS = {"plain": ("target", "dense"), "lea": ("lea-target", "lea-dense")}
# Per visit, key (3), pair (4 or 6), one arm (4), then next (5).
PAIR_SIZE = {"plain": 4, "lea": 6}
START = 11 + 12 * ROWS + 5
SPAN = {layout: 3 + (12 + size) * ROWS + 2 for layout, size in PAIR_SIZE.items()}
INSTRUCTIONS = {layout: START + ROUNDS * span + 12 for layout, span in SPAN.items()}


def pressure(size, reads=0):
    """One transfer plus two units per read, rounded once per block."""
    return (128 * (1 + 2 * reads) + size // 2) // size


@cache
def answer(profile, order):
    sums = [0, 0]
    advance = ROWS * sum(range(ROUNDS))
    for i, (offset,) in enumerate(iter_unpack("<I", stdin(profile, order))):
        line = offset // 64
        bit = line & 1
        target, dense = line + bit * 2 * ROWS, ROWS + i
        sums[bit] += (target + dense) * ((i + 1) * ROUNDS + advance)
    return pack("<QQ", *sums)


def cases():
    for i, (profile, order) in enumerate(product(PROFILES, ORDERS)):
        input_sha = benchmark.sha(stdin(profile, order))
        expected = benchmark.sha(answer(profile, order))
        for layout, forms in LAYOUTS.items():
            for form in (forms if i % 2 == 0 else forms[::-1]):
                yield dict(case=f"{form}-{profile}-{order}", form=form, layout=layout,
                           profile=profile, order=order, visits=ROWS * ROUNDS, instructions=INSTRUCTIONS[layout],
                           input_sha256=input_sha, expected_sha256=expected)


@cache
def samples(profile, order, layout="plain"):
    """Map sample positions to both operand streams and one page per entry.

    Compare each pointer with its own previous value. Choose the target
    (RAX, the left operand in Intel syntax) on first use and ties. Also
    replay the older history. It used only the first MOV for plain
    pointers and saw neither operand when both came from indexed LEAs.
    """
    size, span = PAIR_SIZE[layout], SPAN[layout]
    contents = stdin(profile, order)
    fill, pairs, ends = [], [], []
    policies = ("keys", "motion") if layout == "lea" else ("target", "dense", "motion")
    histories = {key: [{} for _ in range(1024)] for key in policies}
    regions = dict.fromkeys(histories, 0)
    previous = None
    prior_far = False
    addresses = targets = waits = base = wait_pressure = 0

    def observe(target, dense=None):
        nonlocal addresses, targets, previous, waits, prior_far, wait_pressure
        addresses += 1
        if dense is None:
            # Both the setup read and the key load visit the offset table.
            chosen = dict.fromkeys(histories, target)
        else:
            a, b = (0, 0) if previous is None else (abs(target - previous[0]), abs(dense - previous[1]))
            distance = max(a, b)
            far = distance >= 32768
            if prior_far and far:
                waits += 1
                # Six instructions leave room to distinguish short
                # waits from the longer ones that exhaust the budget.
                cycles = 64 if distance >= 4194304 else 32 if distance >= 524288 else 16
                wait_pressure += min(2048 - pressure(size, 2), (512 * cycles + size // 2) // size)
            prior_far = far
            use_target = a >= b
            previous = target, dense
            targets += use_target
            chosen = dict(motion=target if use_target else dense)
            if layout == "plain":
                chosen.update(target=target, dense=dense)
        for key, value in chosen.items():
            regions[key] += loop_controls.new_page(histories[key], value // 4096)

    for tick, pos in enumerate(sample_positions(INSTRUCTIONS[layout]), 1):
        if pos < 5:
            base += pressure(5)  # read syscall
            continue
        if 11 <= pos < START - 5:
            base += pressure(12, 1)
            index = (pos - 11) // 12
            fill.append(index + 1 != ROWS)
            observe(4 * index)
            continue
        turn, phase = divmod(pos - START, span)
        # No samples land on setup, the pass latch or the output path.
        require(0 <= turn < ROUNDS and 3 <= phase < span - 2, "unexpected setup or exit sample")
        index, step = divmod(phase - 3, 12 + size)
        if step < 3:
            base += pressure(3, 1)
            observe(4 * index)
        elif step < 3 + size:
            base += pressure(size, 2)
            offset, = unpack_from("<I", contents, 4 * index)
            pairs.append(bool(offset & 64))
            observe(4 * ROWS + offset, (4 + 64) * ROWS + 8 * index)
        elif step < 7 + size:
            base += pressure(4)
        else:
            base += pressure(5)
            ends.append(index + 1 != ROWS)
    edges = fill, pairs, ends
    counts = dict(blocks=tick, branch_pairs=sum(max(0, len(e) - 1) for e in edges),
                  changes=sum(map(transitions, edges)), addresses=addresses)
    return counts, regions, dict(pair_samples=len(pairs), motion_targets=targets, waits=waits,
                                 base_pressure_x128=base, wait_pressure_x128=wait_pressure)


def check_source():
    require(benchmark.sha(SOURCE.read_bytes()) == SOURCE_SHA256, "different disjoint assembly")


def check_layout(target, dense, layout="plain"):
    if layout == "lea":
        a, b = bytes.fromhex("49 8b 06"), bytes.fromhex("49 8b 17")
    else:
        a, b = bytes.fromhex("48 8b 03"), bytes.fromhex("48 8b 17")
    suffix = bytes.fromhex("48 39 d0 77")
    require(target.count(a + b + suffix) == 1 and target.replace(a + b + suffix, b + a + suffix) == dense,
            "different disjoint layout")


def build(work):
    check_source()
    files = {}
    obj = work / "disjoint.o"
    for layout, forms in LAYOUTS.items():
        for i, form in enumerate(forms):
            binary = work / f"disjoint{len(files)}"
            subprocess.run(["gcc", "-c", f"-DROWS={ROWS}", f"-DROUNDS={ROUNDS}", f"-DDENSE_FIRST={i}",
                            f"-DCOMPUTED={int(layout == 'lea')}", SOURCE, "-o", obj], check=True)
            subprocess.run(["ld", "-static", "--build-id=none", "-o", binary, obj], check=True)
            require(benchmark.sha(binary.read_bytes()) == BINARY_SHA256[form], "different disjoint binary")
            files[form] = binary
        check_layout(*(files[f].read_bytes() for f in forms), layout=layout)
    return {s["case"]: benchmark.Case(files[s["form"]], stdin(s["profile"], s["order"]),
                                      s["expected_sha256"], s["instructions"]) for s in cases()}


def identity():
    check_source()
    return loop_controls.identity(cases(), SOURCE_SHA256, binary_sha256=BINARY_SHA256.copy(), prior=BEFORE)


def capture(args, work, files):
    return loop_controls.capture(args, work, files, identity(), cases())


def score(data):
    prices = model.read_model()
    rows = {}
    for spec, observations, native_ns in loop_controls.runs(data, identity(), cases(), loop_controls.expected):
        form, profile, order = spec["form"], spec["profile"], spec["order"]
        layout = spec["layout"]
        counts, regions, selected = samples(profile, order, layout)
        row = dict(spec, **counts, **selected, native_ns=native_ns)
        for arm, work in observations.items():
            policy = "keys" if layout == "lea" else form
            expected = selected["base_pressure_x128"]
            addresses = counts["addresses"]
            if arm == "current":
                expected += selected["wait_pressure_x128"]
                policy = "motion"
            elif policy == "keys":
                addresses -= selected["pair_samples"]
            raw = dict(work, changes=work["changes"] + work["periodic_changes"])
            require(all(raw[k] == v for k, v in dict(counts, addresses=addresses).items()) and
                    work["regions"] == regions[policy] and
                    work["pressure_x128"] == expected and not work["load_delay_x4"] and
                    not any(work[k] for k in ("excess_x4", "serial_pairs", "parallel_pairs", "indirect", "divides",
                                              "write_evictions", *model.native.REP_LOCALITY)),
                    f"{spec['case']}: unexpected disjoint samples")
            row[arm + "_ns"] = model.estimate_ns(work, prices)
            for key in ("addresses", "regions", "pressure_x128", "load_delay_x4"):
                row[arm + "_" + key] = work[key]
        rows[form, profile, order] = row

    def ratio(a, b):
        return {arm: rows[a][arm + "_ns"] / rows[b][arm + "_ns"] for arm in ("native", "before", "current")}

    matched = []
    for layout, profile, order in product(LAYOUTS, PROFILES, ORDERS):
        target, dense = LAYOUTS[layout]
        a, b = (dense, profile, order), (target, profile, order)
        require(rows[a]["current_ns"] == rows[b]["current_ns"], "different current estimate across MOV orders")
        matched.append(dict(layout=layout, profile=profile, order=order, dense_over_target=ratio(a, b)))
    comparisons = [dict(form=f, order=o, random_over_scan=ratio((f, "random", o), (f, "scan", o)))
                   for f, o in product(BINARY_SHA256, ORDERS)]
    return loop_controls.comparison(data, list(rows.values()), authority="diagnostic_only",
                                    matched=matched, comparisons=comparisons)


if __name__ == "__main__":
    stream.run(__doc__, ARCHIVE, build, capture, score)
