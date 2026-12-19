"""Compare one dependent load per visit at four loop widths and nine working sets."""
from functools import cache
from struct import pack
import subprocess

from . import benchmark, default_model as model, loop_controls, stream, transfer
from .branch_runs import transitions
from collect import require, uint
from locality_client import sample_positions

SOURCE = model.HERE / "chain_width.S"
ARCHIVE = model.HERE / "chain-width.json.gz"
SOURCE_SHA256 = "0b6ee5c486b1d3e9ba442e17af725d3c8534883a43063bdc56970bd31490085b"
BINARIES = {
    "3": "c6c86dc42027c533423c40b6837739199b41965f5feecdf2f9cc4aa13128181d",
    "5": "94f18051848316b3af1c528b16ade9c3e2a0e92eaa200b5764b27f0b07e3e59e",
    "8": "eedca72e23d28654ff3540bbbd1ea624d648e2813c3fbae463d45ef9d7f25151",
    "12": "560451ee59022131148eb2550293b6a1abdaeb200b6d2c1645a6bd041d9ebae4",
}
WIDTHS = tuple(map(int, BINARIES))
BITS = (11, 13, 14, 15, 16, 17, 18, 19, 20)
WORDS = 1 << 20
VISITS = (1 << 23) + 1
START = 10 + 7 * WORDS + 2
FACTOR, INCREMENT = 0x9e3779c1, 0x6a09e621


def index_at(steps):
    """Square the affine map to skip to a sample. Smaller cycles use the low bits."""
    steps = uint(steps, "visit")
    index, factor, delta = 0, FACTOR, INCREMENT
    while steps:
        if steps & 1:
            index = (factor * index + delta) & (WORDS - 1)
        delta = ((factor + 1) * delta) & (WORDS - 1)
        factor = (factor * factor) & (WORDS - 1)
        steps >>= 1
    return index


def stdin(bits):
    return pack("<I", (1 << bits) - 1)


def cases():
    result = index_at(VISITS)
    for i, bits in enumerate(BITS):
        output = pack("<I", result & ((1 << bits) - 1))
        # Rotate the first width as the mask grows. Each input uses all
        # six native / before / current orders independently.
        start = i % len(WIDTHS)
        for width in WIDTHS[start:] + WIDTHS[:start]:
            yield dict(case=f"chain-{bits}-{width}", bits=bits, bytes=4 << bits, width=width, visits=VISITS,
                       instructions=START + width * VISITS + 9, input_sha256=benchmark.sha(stdin(bits)),
                       expected_sha256=benchmark.sha(output))


@cache
def sample_plan(width):
    """Separate the store-only initialization and the two loop back edges."""
    fill, walk, indices = [], [], []
    for blocks, target in enumerate(sample_positions(START + width * VISITS + 9), 1):
        if 10 <= target < START - 2:
            fill.append((target - 10) // 7 != WORDS - 1)
        elif START <= target < START + width * VISITS:
            visit = (target - START) // width
            walk.append(visit + 1 < VISITS)
            indices.append(index_at(visit))
    pairs = sum(walk)
    # Each full-cycle step is 33 modulo 64 words, even after masking.
    # Both directions exceed 64 bytes. A sampled exit has no second read.
    return dict(blocks=blocks, branch_pairs=sum(max(0, len(x) - 1) for x in (fill, walk)),
                changes=transitions(fill) + transitions(walk), addresses=len(walk),
                serial_pairs=pairs, serial_far=pairs), tuple(indices)


def samples(width, bits):
    counts, indices = sample_plan(width)
    # At most 1,024 consecutive pages fit without conflicts in the page
    # history. A page seen only on a store still counts on its first read.
    mask = (1 << bits) - 1
    return dict(counts, regions=len({(index & mask) // 1024 for index in indices}))


def check_source():
    require(benchmark.sha(SOURCE.read_bytes()) == SOURCE_SHA256, "different chain width assembly")


def build(work):
    check_source()
    files = {}
    obj = work / "chain-width.o"
    for width in WIDTHS:
        binary = work / f"chain-width{width}"
        subprocess.run(["gcc", "-c", f"-DWORDS={WORDS}", f"-DVISITS={VISITS}", f"-DWIDTH={width}",
                        SOURCE, "-o", obj], check=True)
        subprocess.run(["ld", "-static", "--build-id=none", "-o", binary, obj], check=True)
        require(benchmark.sha(binary.read_bytes()) == BINARIES[str(width)], f"different width {width} chain")
        files[width] = binary
    return {s["case"]: benchmark.Case(files[s["width"]], stdin(s["bits"]), s["expected_sha256"], s["instructions"])
            for s in cases()}


def identity():
    check_source()
    return loop_controls.identity(cases(), SOURCE_SHA256, binary_sha256=BINARIES.copy(),
                                  prior=(transfer.BEFORE_INDEXED, transfer.BEFORE_INDEXED_CLIENT))


def capture(args, work, files):
    return loop_controls.capture(args, work, files, identity(), cases())


def score(data):
    prices = model.read_model()
    rows = {}
    for spec, observations, native_ns in loop_controls.runs(data, identity(), cases(), loop_controls.expected):
        width, bits = spec["width"], spec["bits"]
        target = samples(width, bits)
        row = dict(spec, **target, native_ns=native_ns)
        for arm, work in observations.items():
            raw = dict(work, changes=work["changes"] + work["periodic_changes"])
            require(all(raw[k] == v for k, v in target.items()) and not any(work[k] for k in
                    ("parallel_pairs", "indirect", "divides", "write_evictions", *model.native.REP_LOCALITY)),
                    f"{spec['case']}: unexpected chain width samples")
            row[arm + "_ns"] = model.estimate_ns(work, prices)
            for field in ("bounded_hops", "load_delay_x4", "pressure_x128", "excess_x4"):
                row[arm + "_" + field] = work[field]
        rows[width, bits] = row

    def ratio(a, b):
        return {arm: rows[a][arm + "_ns"] / rows[b][arm + "_ns"] for arm in ("native", "before", "current")}

    comparisons = [dict(bits=b, bytes=4 << b, **{f"width_{w}_over_3": ratio((w, b), (3, b)) for w in WIDTHS[1:]})
                   for b in BITS]
    matched = [dict(width=w, largest_over_smallest=ratio((w, BITS[-1]), (w, BITS[0]))) for w in WIDTHS]
    return loop_controls.comparison(data, list(rows.values()), authority="diagnostic_only",
                                    comparisons=comparisons, matched=matched)


if __name__ == "__main__":
    stream.run(__doc__, ARCHIVE, build, capture, score)
