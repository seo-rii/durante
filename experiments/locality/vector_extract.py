"""Compare integer work, input extraction and reduction extraction in a six-instruction loop."""
from functools import cache
from itertools import product
from struct import pack
import subprocess

from . import benchmark, default_model as model, loop_controls, stream, transfer
from .branch_runs import transitions
from .loop_controls import expected
from collect import require
from locality_client import sample_positions

SOURCE = model.HERE / "vector_extract.S"
ARCHIVE = model.HERE / "vector-extract.json.gz"
PRIOR = (transfer.BEFORE_PAIRS, transfer.BEFORE_PAIRS_CLIENT)
SOURCE_SHA256 = "05fcb3866abf4545e297a84eca3512256b0413994c53dad7fb50735bc385dea3"
BINARIES = {
    "pminsd-integer": "9df6b92376c3eb494f39e78a20b0429c85a02a37007ae77c8503c928b01bab49",
    "pminsd-loaded": "b79fe3f415473d9193814671cf6ee590f36e05cba6023ce225067e41754ffe56",
    "pminsd-reduced": "b506f2c61c3f2f4af53da9fd0e7c1d82777f8c5950e797b5f43f8a15e8de63ae",
    "pminsd-cmov": "9c8da07926982fe4f0d5fb414baec0d39785445e469f83e3ed4b731d26f85bc6",
    "paddd-integer": "06fa37a27fee95f1fd76f37e5cab9d6ef5a4daa00a6c0b2c8c58e6d9665b7833",
    "paddd-loaded": "d1de21cbac64355c855278708adec132a9474946e4fc1c4a225e2632d5d7722b",
    "paddd-reduced": "5520e1e256b1974046076f927ed9f11e732aac9fee73f532eb09559c200a9aac",
    "pxor-integer": "6b30da890c871f9565af8cdbc97934b20c9787c893274604fdd99facbb5a26d5",
    "pxor-loaded": "b08edda5c3964b6044a0ac6a5a105ede3d8ce7c6b636ef72306a1184c5b96e0b",
    "pxor-reduced": "cbfe4fa2dc7ea7764831e12b1f9121012191e3eed7484a72a72573427fe3217b",
}
WORDS, ROUNDS = 4096, 5376
# Each pass has a three-instruction setup, a scalar result check
# (CMP/JNE), then four instructions to accumulate and loop.
SPAN = 3 + 6 * WORDS + 2 + 4
INSTRUCTIONS = 5 + ROUNDS * SPAN + 11
LAST = WORDS * 0x9e3779b1 & 0xffffffff
RESULTS = {"pminsd": 0x800c4e79, "paddd": 0x144d87ff, "pxor": 0x79482fff}
FORMS = ("integer", "loaded", "reduced", "cmov")


def cases():
    # The CMOVG control belongs to the signed-minimum group only.
    for op, form in product(RESULTS, FORMS):
        if form == "cmov" and op != "pminsd":
            continue
        check = dict(integer=2 * WORDS + 17, loaded=LAST, reduced=RESULTS[op], cmov=LAST)[form]
        checksum = RESULTS[op] * ROUNDS & 0xffffffff
        yield dict(case=f"{op}-{form}", operation=op, form=form, check=check, words=WORDS, rounds=ROUNDS,
                   instructions=INSTRUCTIONS, input_sha256=benchmark.sha(b""),
                   expected_sha256=benchmark.sha(pack("<I", checksum)))


@cache
def samples():
    visits, checks, latch = [], [], []
    for blocks, target in enumerate(sample_positions(INSTRUCTIONS), 1):
        turn, offset = divmod(target - 5, SPAN)
        if not 0 <= turn < ROUNDS or offset < 3:
            continue
        if offset >= SPAN - 4:
            latch.append(turn != ROUNDS - 1)
        elif offset >= SPAN - 6:
            checks.append(False)
        else:
            visits.append((offset - 3) // 6)
    edges = [i != WORDS - 1 for i in visits], checks, latch
    return dict(blocks=blocks, branch_pairs=sum(max(0, len(x) - 1) for x in edges),
                changes=sum(map(transitions, edges)), addresses=len(visits),
                regions=len({i * 4 // 4096 for i in visits}))


def check_source():
    require(benchmark.sha(SOURCE.read_bytes()) == SOURCE_SHA256, "different vector extraction assembly")


def build(work):
    check_source()
    files = {}
    for spec in cases():
        name = spec["case"]
        binary = work / name
        obj = binary.with_suffix(".o")
        subprocess.run(["gcc", "-c", f"-DREDUCE={spec['operation']}", f"-DEXTRACT={FORMS.index(spec['form'])}",
                        f"-DWORDS={WORDS}", f"-DROUNDS={ROUNDS}", f"-DCHECK={spec['check']:#x}",
                        SOURCE, "-o", obj], check=True)
        subprocess.run(["ld", "-static", "--build-id=none", "-o", binary, obj], check=True)
        require(benchmark.sha(binary.read_bytes()) == BINARIES[name], f"different {name} binary")
        files[name] = benchmark.Case(binary, b"", spec["expected_sha256"], spec["instructions"])
    return files


def identity():
    check_source()
    return loop_controls.identity(cases(), SOURCE_SHA256, binaries_sha256=BINARIES.copy(), prior=PRIOR)


def capture(args, work, files):
    return loop_controls.capture(args, work, files, identity(), cases())


def score(data):
    prices = model.read_model()
    rows = {}
    target = samples()
    for spec, observations, native_ns in loop_controls.runs(data, identity(), cases(), expected):
        for work in observations.values():
            raw = {k: work[k] for k in target}
            raw["changes"] += work["periodic_changes"]
            require(raw == target and not any(work[k] for k in
                    ("serial_pairs", "parallel_pairs", "divides", "indirect", "write_evictions",
                     "load_delay_x4", *model.native.REP_LOCALITY)), f"{spec['case']}: unexpected reduction samples")
        row = dict(spec, **target, native_ns=native_ns)
        for arm, work in observations.items():
            row[arm + "_ns"] = model.estimate_ns(work, prices)
            row[arm + "_pressure_x128"] = work["pressure_x128"]
            row[arm + "_excess_x4"] = work["excess_x4"]
        rows[spec["operation"], spec["form"]] = row

    def ratio(left, right):
        return {arm: rows[left][arm + "_ns"] / rows[right][arm + "_ns"]
                for arm in ("native", "before", "current")}

    comparisons = [dict(operation=op, form=form, over_integer=ratio((op, form), (op, "integer")),
                        over_cmov=ratio((op, form), ("pminsd", "cmov")))
                   for op, form in product(RESULTS, ("integer", "loaded", "reduced"))]
    return loop_controls.comparison(data, list(rows.values()), comparisons=comparisons)


if __name__ == "__main__":
    stream.run(__doc__, ARCHIVE, build, capture, score)
