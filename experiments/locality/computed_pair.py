"""Compare two scalar loads at the same direct and computed addresses.

Use the index permutations from sparse_compare. Here a preceding block
supplies a record pointer. The comparison block uses that pointer or a
freshly computed pointer to read the same two words. Both targets share
a cache line. The two checksums depend on the visit order and values.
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

SOURCE = model.HERE / "computed_pair.S"
ARCHIVE = model.HERE / "computed-pair.json.gz"
SOURCE_SHA256 = "4d3b765b51feba08b48593018b443fee2abfe56a301f0793fd91cb99e70b609f"
BINARY_SHA256 = {
    "direct": "da84d0e840448663856421a21369bc365b14496c2b1c3b3660e34940c7a9fdf4",
    "calculated": "33d6a36311d86995323fea08d9d2ae281cd6dd883687d80f01b02e93cdc25707",
}
BEFORE = (transfer.BEFORE_COMPARISONS, transfer.BEFORE_COMPARISONS_CLIENT)
PROFILES = ("near", "scan", "random")
ROUNDS = 16
# Each pass has a two-instruction prelude and latch. Each visit runs
# key (3), pair (6), one equal-length arm (3), and next (4).
START, SPAN = 10 + 9 * ROWS + 5, 2 + 16 * ROWS + 2
INSTRUCTIONS = START + ROUNDS * SPAN + 12


@cache
def answer(profile, order):
    totals = [0, 0]
    # Each visit contributes its one-based position times the larger
    # word. Across passes these positions form an arithmetic progression.
    advance = ROWS * sum(range(ROUNDS))
    for i, (offset,) in enumerate(iter_unpack("<I", stdin(profile, order)), 1):
        line = offset // 64
        totals[line & 1] += (i * ROUNDS + advance) * (line | 1)
    return pack("<QQ", *totals)


def cases():
    forms = tuple(BINARY_SHA256)
    for i, (profile, order) in enumerate(product(PROFILES, ORDERS)):
        input_sha = benchmark.sha(stdin(profile, order))
        expected = benchmark.sha(answer(profile, order))
        for form in (forms if i % 2 == 0 else forms[::-1]):
            yield dict(case=f"{form}-{profile}-{order}", form=form, profile=profile, order=order,
                       visits=ROWS * ROUNDS, instructions=INSTRUCTIONS,
                       input_sha256=input_sha, expected_sha256=expected)


@cache
def samples(profile, order):
    """Replay both histories, with and without the pair's page.

    The offset table starts on a page boundary. The destination array
    immediately follows it. Ignoring the displacement of either MOV
    leaves the page unchanged, including for the pointer advanced by 32.
    """
    contents = stdin(profile, order)
    fill, keys, pairs, ends, passes = [], [], [], [], []
    pages = [{} for _ in range(1024)]
    regions = 0
    for tick, pos in enumerate(sample_positions(INSTRUCTIONS), 1):
        if 10 <= pos < START - 5:
            index = (pos - 10) // 9
            fill.append(index + 1 != ROWS)
            keys.append(index // 1024)
            regions += loop_controls.new_page(pages, keys[-1])
            continue
        turn, phase = divmod(pos - START, SPAN)
        if not 0 <= turn < ROUNDS or phase < 2:
            continue
        if phase >= SPAN - 2:
            passes.append(turn + 1 != ROUNDS)
            continue
        index, step = divmod(phase - 2, 16)
        if step < 3:
            keys.append(index // 1024)
            regions += loop_controls.new_page(pages, keys[-1])
        elif step < 9:
            offset, = unpack_from("<I", contents, 4 * index)
            pairs.append(bool(offset & 64))
            regions += loop_controls.new_page(pages, (4 * ROWS + offset) // 4096)
        elif step >= 12:
            ends.append(index + 1 != ROWS)
    edges = fill, pairs, ends, passes
    counts = dict(blocks=tick, branch_pairs=sum(max(0, len(e) - 1) for e in edges),
                  changes=sum(map(transitions, edges)))
    # All 256 index pages fit in the history without the record stream.
    return counts, dict(addresses=len(keys), regions=len(set(keys))), dict(
        addresses=len(keys) + len(pairs), regions=regions)


def check_source():
    require(benchmark.sha(SOURCE.read_bytes()) == SOURCE_SHA256, "different pair assembly")


def check_layout(direct, calculated):
    # MOV RBX to RDI, ADD 32, two indexed fields, CMP, JA.
    prefix = bytes.fromhex("48 89 df 48 83 c7 20")
    suffix = bytes.fromhex("48 39 d0 77")
    first = prefix + bytes.fromhex("48 8b 43 00 48 8b 53 08") + suffix
    second = prefix + bytes.fromhex("48 8b 47 e0 48 8b 57 e8") + suffix
    require(direct.count(first) == 1 and direct.replace(first, second) == calculated, "different pair layout")


def build(work):
    check_source()
    files = {}
    obj = work / "pair.o"
    for i, form in enumerate(BINARY_SHA256):
        binary = work / f"pair{i}"
        subprocess.run(["gcc", "-c", f"-DROWS={ROWS}", f"-DROUNDS={ROUNDS}", f"-DCALCULATED={i}",
                        SOURCE, "-o", obj], check=True)
        subprocess.run(["ld", "-static", "--build-id=none", "-o", binary, obj], check=True)
        require(benchmark.sha(binary.read_bytes()) == BINARY_SHA256[form], "different pair binary")
        files[form] = binary
    check_layout(*(p.read_bytes() for p in files.values()))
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
    counters = {}
    for spec, observations, native_ns in loop_controls.runs(data, identity(), cases(), loop_controls.expected):
        form, profile, order = spec["form"], spec["profile"], spec["order"]
        work = observations["current"]
        require(counters.setdefault((profile, order), work) == work, "different pair work across encodings")
        counts, index_only, full = samples(profile, order)
        row = dict(spec, **counts, native_ns=native_ns, pair_samples=full["addresses"] - index_only["addresses"])
        for arm, work in observations.items():
            address = index_only if form == "calculated" and arm == "before" else full
            raw = dict(work, changes=work["changes"] + work["periodic_changes"])
            require(all(raw[k] == v for k, v in (counts | address).items()) and
                    not any(work[k] for k in ("serial_pairs", "parallel_pairs", "indirect", "divides",
                                              "write_evictions", *model.native.REP_LOCALITY)),
                    f"{spec['case']}: unexpected pair samples")
            row[arm + "_ns"] = model.estimate_ns(work, prices)
            for k in ("addresses", "regions", "pressure_x128", "load_delay_x4"):
                row[arm + "_" + k] = work[k]
        rows[form, profile, order] = row

    def ratio(a, b):
        return {arm: rows[a][arm + "_ns"] / rows[b][arm + "_ns"] for arm in ("native", "before", "current")}

    matched = [dict(profile=p, order=o, calculated_over_direct=ratio(("calculated", p, o), ("direct", p, o)))
               for p, o in product(PROFILES, ORDERS)]
    comparisons = [dict(form=f, order=o, random_over_scan=ratio((f, "random", o), (f, "scan", o)))
                   for f, o in product(BINARY_SHA256, ORDERS)]
    return loop_controls.comparison(data, list(rows.values()), authority="diagnostic_only",
                                    matched=matched, comparisons=comparisons)


if __name__ == "__main__":
    stream.run(__doc__, ARCHIVE, build, capture, score)
