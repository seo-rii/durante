"""Compare consecutive untaken guards with the same guards taken every time.

The taken path changes visit order, including backward jumps. Both paths
use the same branch PCs, number of instructions, latch and input addresses.
"""
from functools import cache
from itertools import product
from struct import pack
import subprocess

from . import benchmark, default_model as model, loop_controls, stream, transfer
from .branch_runs import transitions
from collect import require
from locality_client import sample_positions

SOURCE = model.HERE / "guard_chain.S"
ARCHIVE = model.HERE / "guard-chain.json.gz"
SOURCE_SHA256 = "0f79202d8e0e35d6c0281da21ed4a6d5eb1841436429560f52ba2a9e97b86638"
BINARIES = {
    "0": "c4277e58e78f138600efcd99e6860544096f9be7efcf7c16f4f6d08bc0053c3b",
    "2": "f9c3720df1ea1554c49523d13afb3ea41126d81d2e26b1fb705947d96bc01332",
}
LAYOUTS = tuple(product((3, 5, 8), (4, 8)))
PATHS = ("fallthrough", "taken")
READS = (0, 2)
VISITS = 1 << 22
KEY = 0x5b61d432


def fixture(guards, width, path):
    right = KEY ^ PATHS.index(path)
    return pack("<III", LAYOUTS.index((guards, width)), KEY, right), pack("<QQ", VISITS * KEY, VISITS * right)


def instructions(guards, width):
    # A selector jump ends setup. Four instructions close every pass,
    # then a jump, the checked write and exit take thirteen instructions.
    return 16 + VISITS * (guards * width + 4) + 13


def cases():
    for i, (guards, width) in enumerate(LAYOUTS):
        for path in (PATHS if i % 2 == 0 else PATHS[::-1]):
            raw, answer = fixture(guards, width, path)
            for reads in (READS if path == PATHS[0] else READS[::-1]):
                yield dict(case=f"{guards}-{width}-{reads}-{path}", guards=guards, width=width, reads=reads,
                           path=path, visits=VISITS, taken=VISITS * guards if path == "taken" else 0,
                           instructions=instructions(guards, width), input_sha256=benchmark.sha(raw),
                           expected_sha256=benchmark.sha(answer))


@cache
def samples(guards, width, reads):
    """Reordering the guard PCs permutes their histories. Each stays constant."""
    length = guards * width + 4
    sites = [0] * guards
    latch = []
    for blocks, target in enumerate(sample_positions(instructions(guards, width)), 1):
        turn, pos = divmod(target - 16, length)
        if 0 <= turn < VISITS:
            if pos < guards * width:
                sites[pos // width] += 1
            else:
                latch.append(turn + 1 < VISITS)
    pairs = sum(max(0, n - 1) for n in (*sites, len(latch)))
    # Both direct reads are in one block, on one page. Only one entry
    # address per sampled block contributes to the ordinary counters.
    addresses = sum(sites) if reads else 0
    return dict(blocks=blocks, branch_pairs=pairs, changes=transitions(latch),
                addresses=addresses, regions=int(bool(addresses)))


def check_source():
    require(benchmark.sha(SOURCE.read_bytes()) == SOURCE_SHA256, "different guard chain assembly")


def check_layout(registers, memory):
    # The only ELF differences are two register moves versus two direct loads.
    moves = bytes.fromhex("44 89 c0 44 89 ca")
    loads = bytes.fromhex("8b 46 04 8b 56 08")
    require(registers.count(moves) == sum(n for n, _ in LAYOUTS) and registers.replace(moves, loads) == memory,
            "different guard operands")
    for n, width in LAYOUTS:
        # The first two JNEs skip N-2 guards. Each other JNE goes back
        # one guard. All offsets are relative to the end of the branch.
        stride = width + 6
        body = moves + b"\x90" * (width - 4) + bytes.fromhex("39 d0 75")
        forward = body + pack("b", (n - 2) * stride)
        backward = body + pack("b", -2 * stride)
        latch = bytes.fromhex("49 01 c2 49 01 d3 ff c9 75") + pack("b", -n * stride - 10)
        require(registers.count(forward * 2 + backward * (n - 2) + latch) == 1, "different guard targets")


def build(work):
    check_source()
    files = {}
    obj = work / "guard-chain.o"
    for reads in READS:
        binary = work / f"guard-chain{reads}"
        subprocess.run(["gcc", "-c", f"-DVISITS={VISITS}", f"-DREADS={reads}", SOURCE, "-o", obj], check=True)
        subprocess.run(["ld", "-static", "--build-id=none", "-o", binary, obj], check=True)
        require(benchmark.sha(binary.read_bytes()) == BINARIES[str(reads)], f"different {reads}-read guard binary")
        files[reads] = binary
    check_layout(*(files[r].read_bytes() for r in READS))
    return {s["case"]: benchmark.Case(files[s["reads"]], fixture(s["guards"], s["width"], s["path"])[0],
                                      s["expected_sha256"], s["instructions"]) for s in cases()}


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
        key = spec["guards"], spec["width"], spec["reads"]
        target = samples(*key)
        row = dict(spec, **target, native_ns=native_ns)
        for arm, work in observations.items():
            raw = dict(work, changes=work["changes"] + work["periodic_changes"])
            require(all(raw[k] == v for k, v in target.items()) and not any(work[k] for k in
                    ("serial_pairs", "parallel_pairs", "divides", "indirect", "excess_x4",
                     "write_evictions", *model.native.REP_LOCALITY)), f"{spec['case']}: unexpected guard samples")
            row[arm + "_ns"] = model.estimate_ns(work, prices)
            row[arm + "_pressure_x128"] = work["pressure_x128"]
            row[arm + "_load_delay_x4"] = work["load_delay_x4"]
        rows[*key, spec["path"]] = row

    def ratio(a, b):
        return {arm: rows[a][arm + "_ns"] / rows[b][arm + "_ns"] for arm in ("native", "before", "current")}

    comparisons = [dict(guards=n, width=w, reads=r, taken_over_fallthrough=ratio((n, w, r, "taken"),
                                                                              (n, w, r, "fallthrough")))
                   for (n, w), r in product(LAYOUTS, READS)]
    matched = [dict(guards=n, width=w, path=p, two_over_zero=ratio((n, w, 2, p), (n, w, 0, p)))
               for (n, w), p in product(LAYOUTS, PATHS)]
    return loop_controls.comparison(data, list(rows.values()), authority="diagnostic_only",
                                    comparisons=comparisons, matched=matched)


if __name__ == "__main__":
    stream.run(__doc__, ARCHIVE, build, capture, score)
