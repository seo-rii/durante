"""Measure unrolled scalar search with adjacent fall-through and taken branches.

All three layouts visit the same words, with the same instruction count.
One alternates equal pointers in different registers. Another takes each
branch to continue searching. Native time is measured separately.
"""
from functools import cache
from struct import pack
import subprocess

from . import benchmark, default_model as model, loop_controls, stream, transfer
from collect import require
from locality_client import sample_positions

SOURCE = model.HERE / "scan_checks.S"
ARCHIVE = model.HERE / "scan-checks.json.gz"
SOURCE_SHA256 = "102be4ee3d0d57cf0fed1b79f3077494fc30ef5112c765508be7471db3f829ae"
BINARY_SHA256 = {
    "direct": "de8159b48e8e20caa335ba1dd31e829b7f611571ba96754e94af798ce939afc0",
    "alternate": "86f2d8d2fe0400bfc3aa142eb32228fa1bd8a55ee265ccc1260718e8cfaa39e9",
    "taken": "4c7a7ec951fc6642fa65538a2faf886ad936da85ecd81227e3c6efb12154994d",
}
WORDS, ROUNDS = 1 << 18, 64
STOPS = {"quarter": WORDS // 4, "middle": WORDS // 2 + 1, "last": WORDS - 1, "miss": WORDS}


@cache
def stdin(stop):
    data = bytearray(4 * WORDS)
    if stop < WORDS:
        data[4 * stop:4 * stop + 4] = pack("<i", -1)
    return bytes(data)


def span(stop):
    # Setup, four CMP/Jcc pairs and a four-instruction latch per
    # complete record, the matching prefix or miss, and the pass end.
    groups, lane = divmod(stop, 4)
    tail = 1 if stop == WORDS else 2 * (lane + 1) + 3
    return 3 + 12 * groups + tail + 4


def cases():
    for i, (position, stop) in enumerate(STOPS.items()):
        source = benchmark.sha(stdin(stop))
        answer = benchmark.sha(pack("<q", ROUNDS * 4 * (stop - WORDS)))
        for form in (BINARY_SHA256 if i % 2 == 0 else reversed(BINARY_SHA256)):
            yield dict(case=f"{form}-{position}", form=form, position=position,
                       instructions=11 + ROUNDS * span(stop) + 11,
                       input_sha256=source, expected_sha256=answer)


@cache
def samples(position):
    """Count sampled visits to each of the four comparisons and the latch."""
    stop = STOPS[position]
    period = span(stop)
    visits = [0] * 5
    pages = set()
    for blocks, target in enumerate(sample_positions(11 + ROUNDS * period + 11), 1):
        if target == 0:
            continue
        turn, phase = divmod(target - 11, period)
        group, step = divmod(phase - 3, 12)
        # The four inputs have no sample on a matching record, a pass
        # boundary, or a final loop exit. Check this before assuming the
        # same outcome on every sampled visit to a site.
        require(turn < ROUNDS and 0 <= group < stop // 4 and
                (step < 8 or 4 * (group + 1) < WORDS), "unexpected exit sample")
        visits[min(step // 2, 4)] += 1
        if step < 8:
            pages.add(group // 256)
    counts = dict(blocks=blocks, addresses=sum(visits[:4]), regions=len(pages),
                  branch_pairs=sum(max(0, n - 1) for n in visits))
    # The startup read has five instructions. Every comparison has
    # one entry and one read. A latch has four instructions and no load.
    pressure = 26 + 192 * counts["addresses"] + 32 * visits[4]
    return counts, pressure, tuple(visits[:4])


def savings(form, visits):
    # Successive memory checks need the same address registers. The
    # fourth check can fall through into the scalar loop latch in either
    # register layout. A taken edge never qualifies. After one initial
    # visit and 16 confirmations each saved entry costs 128 / 2.
    eligible = {"direct": visits, "alternate": visits[-1:], "taken": ()}
    return 64 * sum(max(0, n - 17) for n in eligible[form])


def source_hash():
    digest = benchmark.sha(SOURCE.read_bytes())
    require(digest == SOURCE_SHA256, "different unrolled scan assembly")
    return digest


def build(work):
    source_hash()
    files = {}
    obj = work / "scan.o"
    for form, digest in BINARY_SHA256.items():
        binary = work / form
        subprocess.run(["gcc", "-c", f"-DBYTES={4 * WORDS}", f"-DROUNDS={ROUNDS}",
                        f"-DALTERNATE={int(form == 'alternate')}", f"-DTAKEN={int(form == 'taken')}",
                        SOURCE, "-o", obj], check=True)
        subprocess.run(["ld", "-static", "--build-id=none", "-o", binary, obj], check=True)
        require(benchmark.sha(binary.read_bytes()) == digest, "different unrolled scan binary")
        files[form] = binary
    return {s["case"]: benchmark.Case(files[s["form"]], stdin(STOPS[s["position"]]), s["expected_sha256"],
                                      s["instructions"]) for s in cases()}


def identity():
    return loop_controls.identity(cases(), source_hash(), binary_sha256=BINARY_SHA256.copy(),
                                  prior=(transfer.BEFORE_COMPARISONS, transfer.BEFORE_COMPARISONS_CLIENT))


def capture(args, work, files):
    return loop_controls.capture(args, work, files, identity(), cases())


def score(data):
    prices = model.read_model()
    rows = {}
    for spec, observations, native_ns in loop_controls.runs(data, identity(), cases(), loop_controls.expected):
        position, form = spec["position"], spec["form"]
        counts, pressure, visits = samples(position)
        saved = savings(form, visits)
        row = dict(spec, **counts, native_ns=native_ns, saved_pressure_x128=saved)
        for arm, work in observations.items():
            require(all(work[k] == v for k, v in counts.items()) and
                    work["pressure_x128"] == pressure - (saved if arm == "current" else 0) and
                    not any(work[k] for k in ("changes", "periodic_changes", "indirect", "divides", "excess_x4",
                                              "serial_pairs", "parallel_pairs", "write_evictions", "load_delay_x4",
                                              *model.native.REP_LOCALITY)), f"{spec['case']}: unexpected scan work")
            row[arm + "_ns"] = model.estimate_ns(work, prices)
            row[arm + "_pressure_x128"] = work["pressure_x128"]
        rows[position, form] = row
    comparisons = []
    for position in STOPS:
        direct = rows[position, "direct"]
        for form in ("alternate", "taken"):
            ratios = {arm: rows[position, form][arm + "_ns"] / direct[arm + "_ns"]
                      for arm in ("native", "before", "current")}
            comparisons.append(dict(position=position, form=form, over_direct=ratios))
    return loop_controls.comparison(data, list(rows.values()), authority="diagnostic_only", comparisons=comparisons)


if __name__ == "__main__":
    stream.run(__doc__, ARCHIVE, build, capture, score)
