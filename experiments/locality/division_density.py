"""Vary the number of consecutive divides per block at fixed inputs and work."""
from functools import cache
from itertools import product
from struct import pack
import subprocess

from . import benchmark, default_model as model, loop_controls, stream
from .loop_controls import expected
from collect import require
from locality_client import sample_positions

SOURCE = model.HERE / "division_density.S"
ARCHIVE = model.HERE / "division-density.json.gz"
SOURCE_SHA256 = "8f776e73dc2ee92aefdb8a191883e8353004481eebb39d748c9383790150591f"
BINARY_SET = "d97ca27bbe741e0a0d1264b252506b6a5b3261aecba341414f4fb946f6508b9d"
WIDTHS = (1, 2, 3, 4, 6, 8, 12, 16)
LAYOUTS = ("self", "tail")
MODES = ("free", "chain")
BASE, Q, R = (1 << 36) - 5, 1734031, (1 << 35) + 103
STEPS = 3 << 21  # Per phase, unsigned DIV followed by positive signed IDIV.
FIRST = (Q + 1) * BASE + R + 1
# Four instructions before the phases, five per preheader and ten at exit.
INSTRUCTIONS = 4 + 2 * (5 + 9 * STEPS) + 10


def answer(steps):
    require(0 < R + steps < BASE and (Q + steps) * BASE + R + steps < 1 << 63,
            "division density input overflow")
    # Both phases produce the same two arithmetic progressions.
    return pack("<QQ", *(steps * (2 * seed + steps + 1) for seed in (Q, R)))


def cases():
    digest = benchmark.sha(answer(STEPS))
    for width, layout, mode in product(WIDTHS, LAYOUTS, MODES):
        require(STEPS % width == 0 and 9 * width <= 255, "invalid division block width")
        yield dict(case=f"{layout}-{mode}-{width}", layout=layout, mode=mode, width=width,
                   trips=STEPS // width, block_instructions=9 * width - (2 if layout == "tail" else 0),
                   divides=2 * STEPS, instructions=INSTRUCTIONS, expected_sha256=digest)


def flags(spec):
    chain = spec["mode"] == "chain"
    return dict(WIDTH=spec["width"], TRIPS=spec["trips"], TAIL=int(spec["layout"] == "tail"),
                CHAIN=int(chain), BASE=BASE, Q=Q, R=R, FIRST=FIRST, STEP=BASE if chain else BASE + 1)


def source_hash():
    digest = benchmark.sha(SOURCE.read_bytes())
    require(digest == SOURCE_SHA256, "changed division density assembly")
    return digest


def build(work):
    source_hash()
    files, digests = {}, {}
    for spec in cases():
        name = spec["case"]
        defines = [f"-D{k}={v}" for k, v in flags(spec).items()]
        subprocess.run(["gcc", "-c", *defines, SOURCE, "-o", "density.o"], cwd=work, check=True)
        subprocess.run(["ld", "-static", "--build-id=none", "-o", name, "density.o"], cwd=work, check=True)
        digests[name] = benchmark.sha((work / name).read_bytes())
        files[name] = benchmark.Case(work / name, b"", spec["expected_sha256"], spec["instructions"])
    require(model.fingerprint(digests) == BINARY_SET, "different division density binaries")
    return files


def identity():
    return loop_controls.identity(cases(), source_hash(), binaries_sha256=BINARY_SET)


def capture(args, work, files):
    return loop_controls.capture(args, work, files, identity(), cases())


@cache
def samples(width, layout):
    """Check the actual block partition against the pinned baseline sampler."""
    positions = tuple(sample_positions(INSTRUCTIONS))
    size = 9 * width
    # Only the self-loop carries recurrence excess. In 4d0d177 it gets
    # an eight-instruction window for DIV, versus sixteen with no excess.
    window = 8 if layout == "self" else min(16, size - 2)
    pairs = divides = 0
    for start in (9, 14 + 9 * STEPS):
        offsets = [(p - start) % size for p in positions if start <= p < start + 9 * STEPS]
        divides += min(width, 3) * sum(i < window for i in offsets)
        # The separate tail consists only of DEC and JNZ. The first
        # observation of each branch has no previous successor.
        branches = len(offsets) if layout == "self" else sum(i >= size - 2 for i in offsets)
        pairs += max(0, branches - 1)
    return dict(blocks=len(positions), branch_pairs=pairs, divides=divides)


def score(data):
    prices = model.read_model()
    rows, lookup = [], {}
    for spec, observations, native_ns in loop_controls.runs(data, identity(), cases(), expected):
        old, new = observations["before"], observations["current"]
        layout, mode, width = spec["layout"], spec["mode"], spec["width"]
        oracle = samples(width, layout)
        require(all(old[k] == v for k, v in oracle.items()), "different baseline division block layout")
        require(new["periodic_changes"] == 0 and all(new[k] == old[k] for k in ("blocks", "branch_pairs")),
                "different division sample positions")
        row = dict(spec, native_ns=native_ns, blocks=old["blocks"], branch_pairs=old["branch_pairs"])
        for arm, inputs in observations.items():
            require(inputs["divides"] > 0 and not any(inputs[k] for k in
                    ("serial_pairs", "parallel_pairs", "indirect", "addresses", *model.native.REP_LOCALITY)),
                    "unexpected division density activity")
            row[f"{arm}_ns"] = model.estimate_ns(inputs, prices)
            for key in ("divides", "pressure_x128", "excess_x4"):
                row[f"{arm}_{key}"] = inputs[key]
        lookup[layout, mode, width] = row
        rows.append(row)

    def ratio(left, right):
        return {arm: left[arm + "_ns"] / right[arm + "_ns"] for arm in ("native", "before", "current")}

    # Compare each width to the last width before the three-DIV cap.
    comparisons = []
    for layout, width in product(LAYOUTS, WIDTHS):
        free, chain = (lookup[layout, mode, width] for mode in MODES)
        comparisons.append(dict(layout=layout, width=width, chain_over_free=ratio(chain, free),
                                free_over_three=ratio(free, lookup[layout, "free", 3]),
                                chain_over_three=ratio(chain, lookup[layout, "chain", 3])))
    return loop_controls.comparison(data, rows, comparisons=comparisons)


if __name__ == "__main__":
    stream.run(__doc__, ARCHIVE, build, capture, score)
