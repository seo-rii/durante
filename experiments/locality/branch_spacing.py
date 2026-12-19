"""Move a two-byte conditional jump without changing its outcomes or work.

The JG block and its fall-through arm map to one four-byte slot in two
layouts. A two-byte history distinguishes them at all four alignments.
The address and order of the input bytes stay fixed across each quartet.
"""
from functools import cache
from random import Random
from struct import pack
import subprocess

from . import benchmark, default_model as model, loop_controls, stream, transfer
from collect import require
from locality_client import sample_positions

SOURCE = model.HERE / "branch_spacing.S"
ARCHIVE = model.HERE / "branch-spacing.json.gz"
SOURCE_SHA256 = "f458e9bcc9004079b06f730fa7647289b935ee1a5903a0dc021159e4d6934e33"
BINARY_SHA256 = {
    "shift-0": "41eadf99e2a38c00548751f6f4091e62b353ae5a1487f3f5f331fb7e84b973ff",
    "shift-1": "c74884b5bcb7d005e572bc5f2fd431efdcaa1bc09904ef6148306b8388478959",
    "shift-2": "781525c05fc5535b7cc9e07494466f7f7e0735b2b4fe4f7b664ad0e17ab384c9",
    "shift-3": "f5667a1a1a58f76f8687f0b7a6a70727bcbc0baa6af6073d55b3c7592587a0a3",
}
ORDERS = ("sorted", "alternating", "mixed")
ROWS, ROUNDS = 32768, 256
VISITS = ROWS * ROUNDS
# Two pass setup instructions, eight instructions per visit, one
# unconditional jump out of the last arm, then DEC and JNZ.
START, PASS = 12, 2 + 8 * ROWS + 3
INSTRUCTIONS = START + ROUNDS * PASS + 12
SIGN, NEXT = 0x48, 0x80  # Offsets from the page-aligned _start.


@cache
def stdin(order):
    require(order in ORDERS, "unknown branch order")
    if order == "alternating":
        return b"\xff\x01" * (ROWS // 2)
    data = bytearray(b"\xff" * (ROWS // 2) + b"\x01" * (ROWS // 2))
    if order == "mixed":
        Random(104729).shuffle(data)
    return bytes(data)


def cases():
    for i, order in enumerate(ORDERS):
        data = stdin(order)
        positive = sum(j for j, b in enumerate(data, 1) if b == 1)
        right = ROUNDS * positive + ROWS * (ROWS // 2) * sum(range(ROUNDS))
        left = VISITS * (VISITS + 1) // 2 - right
        for shift in (range(4) if i % 2 == 0 else reversed(range(4))):
            layout = f"shift-{shift}"
            yield dict(case=f"{layout}-{order}", layout=layout, shift=shift, order=order, visits=VISITS,
                       instructions=INSTRUCTIONS, input_sha256=benchmark.sha(data),
                       expected_sha256=benchmark.sha(pack("<QQ", left, right)))


@cache
def samples(order, shift, width):
    """Replay sampled conditional edges with one last (site, outcome) per slot."""
    data = stdin(order)
    sign = SIGN + shift
    history, pages = {}, set()
    pairs = changes = reads = sign_changes = 0
    for blocks, target in enumerate(sample_positions(INSTRUCTIONS), 1):
        turn, phase = divmod(target - START, PASS)
        if not 0 <= turn < ROUNDS or phase < 2 or phase == PASS - 3:
            continue
        if phase >= PASS - 2:
            pc, taken = NEXT, turn + 1 != ROUNDS
        else:
            j, pos = divmod(phase - 2, 8)
            if pos < 2:
                reads += 1
                pages.add(j // 4096)
                pc, taken = sign - 5, False  # No zero bytes.
            elif pos == 2:
                pc, taken = sign, data[j] == 1
            else:
                pc = sign + (20 if data[j] == 1 else 2)
                taken = j + 1 != ROWS
        slot = pc // width
        site, prior = history.get(slot, (None, None))
        if site == pc:
            pairs += 1
            changes += taken != prior
            sign_changes += pc == sign and taken != prior
        history[slot] = pc, taken
    return dict(blocks=blocks, addresses=reads, regions=len(pages), branch_pairs=pairs, changes=changes), sign_changes


def source_hash():
    digest = benchmark.sha(SOURCE.read_bytes())
    require(digest == SOURCE_SHA256, "different branch spacing assembly")
    return digest


def check_layout(image, shift):
    # CMP byte [RSI], 0 / JE error / JG positive / INC R11. Verify
    # both latch offsets as well as the fall-through at JG + 2.
    text = image[4096:]
    sign = SIGN + shift
    check = bytes((0x80, 0x3e, 0, 0x74, 0x71 - shift, 0x7f, 0x12))
    require(text[sign - 5:sign + 2] == check and text[NEXT:NEXT + 4] == bytes.fromhex("41 ff c8 75")
            and all(text[sign + k:sign + k + 3] == bytes.fromhex("49 ff c3") for k in (2, 20)),
            "different branch spacing layout")


def build(work):
    source_hash()
    files = {}
    obj = work / "spacing.o"
    for shift, (layout, digest) in enumerate(BINARY_SHA256.items()):
        binary = work / layout
        subprocess.run(["gcc", "-c", f"-DROWS={ROWS}", f"-DROUNDS={ROUNDS}", f"-DSHIFT={shift}",
                        SOURCE, "-o", obj], check=True)
        subprocess.run(["ld", "-static", "--build-id=none", "-o", binary, obj], check=True)
        image = binary.read_bytes()
        require(benchmark.sha(image) == digest, "different branch spacing binary")
        check_layout(image, shift)
        files[layout] = binary
    return {s["case"]: benchmark.Case(files[s["layout"]], stdin(s["order"]), s["expected_sha256"],
                                      s["instructions"]) for s in cases()}


def identity():
    return loop_controls.identity(cases(), source_hash(), binary_sha256=BINARY_SHA256.copy(),
                                  prior=(transfer.BEFORE_COMPARISONS, transfer.BEFORE_COMPARISONS_CLIENT))


def capture(args, work, files):
    return loop_controls.capture(args, work, files, identity(), cases())


def score(data):
    prices = model.read_model()
    rows = []
    counters = {}
    for spec, observations, native_ns in loop_controls.runs(data, identity(), cases(), loop_controls.expected):
        work = observations["current"]
        require(counters.setdefault(spec["order"], work) == work, "different work across shifts")
        row = dict(spec, native_ns=native_ns)
        for arm, work in observations.items():
            counts, sign_changes = samples(spec["order"], spec["shift"], 4 if arm == "before" else 2)
            raw = dict(work, changes=work["changes"] + work["periodic_changes"])
            require(all(raw[k] == v for k, v in counts.items()) and work["pressure_x128"] > 0 and
                    not any(work[k] for k in ("serial_pairs", "parallel_pairs", "indirect", "divides", "excess_x4",
                                               "write_evictions", "load_delay_x4", *model.native.REP_LOCALITY)),
                    f"{spec['case']}: unexpected branch spacing samples")
            row[arm + "_ns"] = model.estimate_ns(work, prices)
            row[arm + "_sign_changes"] = sign_changes
            for key in ("branch_pairs", "changes", "periodic_changes", "pressure_x128"):
                row[arm + "_" + key] = raw[key]
        rows.append(row)
    comparisons = []
    for order in ORDERS:
        group = [row for row in rows if row["order"] == order]
        ratios = {}
        for arm in ("native", "before", "current"):
            times = [row[arm + "_ns"] for row in group]
            ratios[arm] = max(times) / min(times)
        comparisons.append(dict(order=order, max_over_min=ratios))
    return loop_controls.comparison(data, rows, authority="diagnostic_only", comparisons=comparisons)


if __name__ == "__main__":
    stream.run(__doc__, ARCHIVE, build, capture, score)
