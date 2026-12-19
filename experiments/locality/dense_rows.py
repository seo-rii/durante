"""Compare a hot first read and a dense second stream on a weighted grid."""
from functools import cache
from itertools import product
from random import Random
from struct import pack
import subprocess

from . import benchmark, default_model as model, loop_controls, stream, transfer
from .branch_runs import transitions
from .loop_controls import expected
from collect import require
from locality_client import sample_positions

SOURCE = model.HERE / "dense_rows.S"
ARCHIVE = model.HERE / "dense-rows.json.gz"
SOURCE_SHA256 = "46770af0635ca6b47f5c995ba4681413f7d9101dfd6de79b0900a8f03ace5310"
BINARY_SHA256 = "9b37a0c27a426473ad5e384d5d189d35252c1fe175c74598b593688046d29d11"
BEFORE = (transfer.BEFORE_ROWS, transfer.BEFORE_ROWS_CLIENT)
ROWS, WORDS, PASSES = 1024, 4096, 2
WEIGHTS = bytes(b & 7 for b in Random(174121).randbytes(WORDS - 1))
FORMATS = {2: "H", 4: "I", 8: "Q"}


@cache
def edges(weights, rows):
    """Recover the right and bottom edges without simulating the cell loop."""
    # A diagonal replaces one vertical and one horizontal move. Choose
    # up to i distinct columns with the largest positive savings. They
    # are always reachable by taking the chosen diagonals in column order.
    counts = [0] * 6

    def cost(i, j):
        value = 2 * i + 3 * j
        for saving in range(5, 0, -1):
            take = min(i, counts[saving])
            value -= saving * take
            i -= take
        return value

    bottom = [2 * (rows - 1)]
    for j, weight in enumerate(weights, 1):
        counts[max(0, 5 - weight)] += 1
        bottom.append(cost(rows - 1, j))
    right = tuple(cost(i, len(weights)) for i in range(1, rows))
    return right, tuple(bottom)


@cache
def output(width, layout):
    right, bottom = edges(WEIGHTS, ROWS)
    slots = 2 if layout == "ring" else ROWS
    trace = b"".join(pack("<II", (i % slots) * WORDS * width, value)
                     for i, value in enumerate(right, 1))
    return trace * PASSES + pack(f"<{WORDS}{FORMATS[width]}", *bottom)


@cache
def plan():
    """Map sparse targets to the common branch sites and inner iterations."""
    warm = 4 * (ROWS * WORDS * 8 // 4096)
    first = 5 * WORDS
    body = 16 * (WORDS - 1)
    row = 8 + body + 7
    span = 4 + first + 1 + (ROWS - 1) * row + 2
    start = 13 + warm + 11
    instructions = start + PASSES * span + 18
    touches, initial, cells, rows, passes = [], [], [], [], []
    for blocks, target in enumerate(sample_positions(instructions), 1):
        if 13 <= target < 13 + warm:
            touches.append(target < 13 + warm - 4)
        turn, pos = divmod(target - start, span)
        if not 0 <= turn < PASSES:
            continue
        if 4 <= pos < 4 + first:
            initial.append(pos < 4 + first - 5)
        elif pos >= span - 2:
            passes.append(turn != PASSES - 1)
        elif pos >= 4 + first + 1:
            i, cursor = divmod(pos - (4 + first + 1), row)
            if cursor >= 8 + body:
                rows.append(i != ROWS - 2)
            elif cursor >= 8:
                cells.append(cursor < 8 + body - 16)
    sites = (touches, initial, cells, rows, passes)
    return instructions, len(cells), dict(blocks=blocks, branch_pairs=sum(max(0, len(x) - 1) for x in sites),
                                           changes=sum(map(transitions, sites)))


def payload(index):
    return pack("<I", index) + WEIGHTS


def cases():
    for index, (width, carry, layout) in enumerate(product(FORMATS, ("reg", "reload"), ("ring", "full"))):
        yield dict(case=f"{width * 8}-{carry}-{layout}", index=index, width=width, carry=carry, layout=layout,
                   table_bytes=width * WORDS * (2 if layout == "ring" else ROWS),
                   cells=PASSES * (ROWS - 1) * (WORDS - 1), instructions=plan()[0],
                   input_sha256=benchmark.sha(payload(index)), expected_sha256=benchmark.sha(output(width, layout)))


def check_source():
    require(benchmark.sha(SOURCE.read_bytes()) == SOURCE_SHA256, "different dense-row assembly")


def build(work):
    check_source()
    binary = work / "dense-rows"
    obj = binary.with_suffix(".o")
    subprocess.run(["gcc", "-c", f"-DROWS={ROWS}", f"-DWORDS={WORDS}", f"-DPASSES={PASSES}", SOURCE,
                    "-o", obj], check=True)
    subprocess.run(["ld", "-static", "--build-id=none", "-o", binary, obj], check=True)
    require(benchmark.sha(binary.read_bytes()) == BINARY_SHA256, "different dense-row binary")
    return {s["case"]: benchmark.Case(binary, payload(s["index"]), s["expected_sha256"], s["instructions"])
            for s in cases()}


def identity():
    check_source()
    return loop_controls.identity(cases(), SOURCE_SHA256, binary_sha256=BINARY_SHA256, prior=BEFORE)


def capture(args, work, files):
    return loop_controls.capture(args, work, files, identity(), cases())


def score(data):
    prices = model.read_model()
    rows, baseline = {}, {}
    _, sampled_cells, target = plan()
    for spec, observations, native_ns in loop_controls.runs(data, identity(), cases(), expected):
        row = dict(spec, native_ns=native_ns, **target)
        for arm, work in observations.items():
            raw = {k: work[k] for k in target}
            raw["changes"] += work["periodic_changes"]
            require(raw == target and not any(work[k] for k in ("serial_pairs", "parallel_pairs", "divides",
                                                                "indirect", *model.native.REP_LOCALITY)),
                    f"{spec['case']}: unexpected dense-row samples")
            if arm == "before":
                key = spec["width"], spec["carry"]
                require(work["addresses"] == sampled_cells and work["regions"] == 1 and
                        baseline.setdefault(key, work) == work, "unexpected prior stream difference")
            row[arm + "_ns"] = model.estimate_ns(work, prices)
            for key in ("addresses", "regions", "excess_x4", "pressure_x128", "load_delay_x4"):
                row[arm + "_" + key] = work[key]
        rows[spec["width"], spec["carry"], spec["layout"]] = row

    comparisons = []
    for (width, carry, layout), row in rows.items():
        refs = []
        if layout == "full":
            refs.append(rows[width, carry, "ring"])
        if carry == "reload":
            refs.append(rows[width, "reg", layout])
        if width != 4:
            refs.append(rows[4, carry, layout])
        for ref in refs:
            relative = {arm: row[arm + "_ns"] / ref[arm + "_ns"] for arm in ("native", "before", "current")}
            comparisons.append(dict(case=row["case"], reference=ref["case"], relative=relative))
    return loop_controls.comparison(data, list(rows.values()), comparisons=comparisons)


if __name__ == "__main__":
    stream.run(__doc__, ARCHIVE, build, capture, score)
