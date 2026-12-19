"""Alternate one fixed word and a ring at equal work within one executable."""
from functools import cache
from itertools import product
from struct import pack
import subprocess

from . import benchmark, default_model as model, loop_controls, stream, transfer, vector_update
from collect import require

SOURCE = model.HERE / "vector_phase.S"
ARCHIVE = model.HERE / "vector-phase.json.gz"
SOURCE_SHA256 = "fa32db2a6ea979952338a45b9104cf8fa25c4542533aaa80e02525e757592668"
BINARY = "579b565c4a2f1c4ebb965814123c24d3219816e93f2e60174422a7be5a0624e4"
START, INDEX, UPDATE, VISITS = 15, 8, 7, 1 << 24
INSTRUCTIONS = START + VISITS * (INDEX + UPDATE) + 9
WORDS = (2, 512)
CHUNKS = (1 << 12, 1 << 15, 1 << 17, 1 << 20)
ORDERS = ("fixed", "ring")


def fixture(words, chunk, first):
    """The ring and the fixed word each receive exactly half the visits."""
    require(words in WORDS and chunk in CHUNKS and first in ORDERS and
            VISITS % (2 * chunk) == 0 and chunk % words == 0, "invalid vector phase")
    seeds = [(i * 271 + 1) * (1 << 33) + i for i in range(513)]
    # Count down from VISITS-1. The chunk bit is set in the first phase.
    raw = pack("<513Q2Q3I", *seeds, 19, 9, words - 1, chunk, chunk if first == "ring" else 0)
    for i in range(words):
        seeds[i] += 10 * (VISITS // (2 * words))
    seeds[512] += 10 * (VISITS // 2)
    return raw, pack("<513Q", *seeds)


def cases():
    for words, chunk, first in product(WORDS, CHUNKS, ORDERS):
        raw, expected = fixture(words, chunk, first)
        yield dict(case=f"phase-{words}-{chunk}-{first}", words=words, chunk=chunk, first=first,
                   phases=VISITS // chunk, instructions=INSTRUCTIONS, input_sha256=benchmark.sha(raw),
                   expected_sha256=benchmark.sha(expected))


def identity():
    require(benchmark.sha(SOURCE.read_bytes()) == SOURCE_SHA256, "changed vector phase assembly")
    return loop_controls.identity(cases(), SOURCE_SHA256, binary_sha256=BINARY,
                                  prior=(transfer.BEFORE_ALIGNMENT, transfer.BEFORE_ALIGNMENT_CLIENT))


def build(work):
    identity()
    obj, exe = work / "phase.o", work / "phase"
    subprocess.run(["as", "--64", SOURCE, "-o", obj], check=True)
    subprocess.run(["ld", "-static", "--build-id=none", "-o", exe, obj], check=True)
    require(benchmark.sha(exe.read_bytes()) == BINARY, "different vector phase binary")
    files = {}
    for spec in cases():
        raw, _ = fixture(spec["words"], spec["chunk"], spec["first"])
        files[spec["case"]] = benchmark.Case(exe, raw, spec["expected_sha256"], INSTRUCTIONS)
    return files


def capture(args, work, files):
    return loop_controls.capture(args, work, files, identity(), cases())


def offset(visit, words, chunk, first):
    """Count forward from zero, independently of the guest's mask selection."""
    fixed = (visit // chunk % 2 == 0) == (first == "fixed")
    return 4096 if fixed else 8 * (words - 1 - visit % words)


@cache
def geometry(words, chunk, first):
    return vector_update.update_geometry(
        start=START, index=INDEX, update=UPDATE, visits=VISITS, instructions=INSTRUCTIONS,
        offset=lambda i: offset(i, words, chunk, first))


def pressure(row, arm):
    """Charge the two reads and ordinary issue work on every update."""
    def charge(units):
        return (128 * units + UPDATE // 2) // UPDATE

    checks = row["blocks"] - 1 - row["addresses"]
    base = 26 + checks * (128 // INDEX) + row["addresses"] * charge(5)
    if arm == "before":
        # The prior client already distinguished exact from nearby matches.
        near = row["close_updates"] - row["same_updates"]
        total = base + near * charge(40 - UPDATE) + row["same_updates"] * charge(56 - 4 - UPDATE)
        return total
    total = vector_update.pressure(row, loads=2, depth=2, index=INDEX, update=UPDATE, arm=arm)
    return total


def score(data):
    prices = model.read_model()
    rows = {}
    for spec, observations, native_ns in loop_controls.runs(data, identity(), cases(), loop_controls.expected):
        key = spec["words"], spec["chunk"], spec["first"]
        row = dict(spec, **geometry(*key), native_ns=native_ns)
        for arm, work in observations.items():
            require(all(work[k] == row[k] for k in ("blocks", "branch_pairs", "addresses", "regions"))
                    and work["pressure_x128"] == pressure(row, arm)
                    and not any(work[k] for k in ("serial_pairs", "parallel_pairs", "divides", "indirect",
                                                  "changes", "periodic_changes", "excess_x4", "write_evictions",
                                                  "load_delay_x4", "overlapped_divides", "bounded_hops",
                                                  *model.native.REP_LOCALITY)),
                    f"{spec['case']}: unexpected {arm} vector phase samples")
            row[arm + "_ns"] = model.estimate_ns(work, prices)
            row[arm + "_pressure_x128"] = work["pressure_x128"]
        rows[key] = row

    def ratios(a, b):
        return {arm: rows[a][arm + "_ns"] / rows[b][arm + "_ns"] for arm in ("native", "before", "current")}

    comparisons = [dict(case=row["case"], over_fixed_first=ratios(k, (*k[:2], "fixed")),
                        over_longest=ratios(k, (k[0], CHUNKS[-1], k[2])),
                        over_pair=ratios(k, (2, *k[1:]))) for k, row in rows.items()]
    return loop_controls.comparison(data, list(rows.values()), authority="diagnostic_only", comparisons=comparisons)


if __name__ == "__main__":
    stream.run(__doc__, ARCHIVE, build, capture, score)
