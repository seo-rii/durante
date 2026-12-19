"""Measure byte, word and dword forwarding with identical scalar addresses.

Each slot is four bytes wide, including the narrow cases. An extending
load consumes only the low byte or word written by the previous visit.
"""
from functools import cache
from itertools import product
from struct import pack
import subprocess

from . import benchmark, default_model as model, loop_controls, stream, transfer
from .branch_runs import transitions
from collect import require
from locality_client import sample_positions

SOURCE = model.HERE / "reload_width.S"
ARCHIVE = model.HERE / "reload-width.json.gz"
SOURCE_SHA256 = "eaf171efb910b666b882d5f5d5e4642f25fb223f3c486930d902f07e6a14fc8b"
BINARY_SET = "0d5ad234f38ed5e66a8d58ea163a8935cc899633740e12158ecfba5e9369953d"
FORMS = {"u8": (1, False), "i8": (1, True), "u16": (2, False), "i16": (2, True), "u32": (4, False)}
VARIANTS = ("next", "four", "clear")
DEPTHS = (1, 4)
# Four pages including the trailing slots. Avoid a whole number of
# byte wraps so the depth also changes the last byte of the checksum.
WORDS, ROUNDS = 4088, 4096
SEEDS = (0xb0b0b0b0, 0xb1b1b1b1, 0xb2b2b2b2, 0xb3b3b3b3)
STDIN = pack("<4I", *SEEDS)


def output(form, variant, depth):
    width, signed = FORMS[form]
    distance = 4 if variant == "four" else 1
    # The first distance slots remain unchanged across passes. Only
    # the final reload's extension is visible after truncating stores.
    modulus = 1 << (8 * width)
    seed = SEEDS[(WORDS - 1) % distance]
    last = (seed + ((WORDS - 1) // distance) * depth) % modulus
    if signed and last >= modulus // 2:
        last -= modulus
    result = 0 if variant == "clear" else (last + depth) % (1 << 32)
    slot = (result % modulus).to_bytes(width, "little").ljust(4, b"\xa5")
    return slot + pack("<I", result)


def instructions(depth):
    return 9 + ROUNDS * (4 + WORDS * (5 + depth)) + 11


def cases():
    for depth, form, variant in product(DEPTHS, FORMS, VARIANTS):
        width, signed = FORMS[form]
        yield dict(case=f"{form}-{variant}-{depth}", form=form, width=width, signed=signed, variant=variant,
                   depth=depth, distance=4 if variant == "four" else 1, visits=WORDS * ROUNDS,
                   instructions=instructions(depth), input_sha256=benchmark.sha(STDIN),
                   expected_sha256=benchmark.sha(output(form, variant, depth)))


@cache
def samples(depth):
    """A single visible address per sampled inner iteration at every width."""
    length = 4 + WORDS * (5 + depth)
    visits, passes, pages = [], [], set()
    for blocks, target in enumerate(sample_positions(instructions(depth)), 1):
        turn, pos = divmod(target - 9, length)
        if not 0 <= turn < ROUNDS or pos < 2:
            continue
        if pos >= length - 2:
            passes.append(turn + 1 < ROUNDS)
        else:
            index = (pos - 2) // (5 + depth)
            visits.append(index + 1 < WORDS)
            pages.add(index // 1024)
    return dict(blocks=blocks, addresses=len(visits), regions=len(pages),
                branch_pairs=sum(max(0, len(edge) - 1) for edge in (visits, passes)),
                changes=transitions(visits) + transitions(passes))


def check_source():
    require(benchmark.sha(SOURCE.read_bytes()) == SOURCE_SHA256, "different reload width assembly")


def build(work):
    check_source()
    files = {}
    obj = work / "reload-width.o"
    for spec in cases():
        flags = dict(WORDS=WORDS, ROUNDS=ROUNDS, WIDTH=spec["width"], SIGNED=int(spec["signed"]),
                     DIST=spec["distance"], DEPTH=spec["depth"], RESET=int(spec["variant"] == "clear"))
        path = work / spec["case"]
        subprocess.run(["gcc", "-c", *(f"-D{k}={v}" for k, v in flags.items()), SOURCE, "-o", obj], check=True)
        subprocess.run(["ld", "-static", "--build-id=none", "-o", path, obj], check=True)
        files[spec["case"]] = benchmark.Case(path, STDIN, spec["expected_sha256"], spec["instructions"])
    hashes = {name: benchmark.sha(case.binary.read_bytes()) for name, case in files.items()}
    require(model.fingerprint(hashes) == BINARY_SET, "different reload width binaries")
    return files


def identity():
    check_source()
    return loop_controls.identity(cases(), SOURCE_SHA256, binaries_sha256=BINARY_SET,
                                  prior=(transfer.BEFORE_INDEXED, transfer.BEFORE_INDEXED_CLIENT))


def capture(args, work, files):
    return loop_controls.capture(args, work, files, identity(), cases())


def score(data):
    prices = model.read_model()
    rows = {}
    for spec, observations, native_ns in loop_controls.runs(data, identity(), cases(), loop_controls.expected):
        target = samples(spec["depth"])
        row = dict(spec, **target, native_ns=native_ns)
        for arm, work in observations.items():
            raw = dict(work, changes=work["changes"] + work["periodic_changes"])
            require(all(raw[k] == v for k, v in target.items()) and not any(work[k] for k in
                    ("parallel_pairs", "serial_pairs", "indirect", "divides", "write_evictions",
                     *model.native.REP_LOCALITY)), f"{spec['case']}: unexpected reload samples")
            row[arm + "_ns"] = model.estimate_ns(work, prices)
            for field in ("excess_x4", "pressure_x128", "load_delay_x4"):
                row[arm + "_" + field] = work[field]
        rows[spec["form"], spec["variant"], spec["depth"]] = row

    def ratio(a, b):
        return {arm: rows[a][arm + "_ns"] / rows[b][arm + "_ns"] for arm in ("native", "before", "current")}

    comparisons = [dict(form=f, depth=d, next_over_four=ratio((f, "next", d), (f, "four", d)),
                        next_over_clear=ratio((f, "next", d), (f, "clear", d))) for d, f in product(DEPTHS, FORMS)]
    matched = [dict(variant=v, depth=d, u8_over_u32=ratio(("u8", v, d), ("u32", v, d)),
                    u16_over_u32=ratio(("u16", v, d), ("u32", v, d)),
                    i8_over_u8=ratio(("i8", v, d), ("u8", v, d)),
                    i16_over_u16=ratio(("i16", v, d), ("u16", v, d))) for d, v in product(DEPTHS, VARIANTS)]
    return loop_controls.comparison(data, list(rows.values()), authority="diagnostic_only",
                                    comparisons=comparisons, matched=matched)


if __name__ == "__main__":
    stream.run(__doc__, ARCHIVE, build, capture, score)
