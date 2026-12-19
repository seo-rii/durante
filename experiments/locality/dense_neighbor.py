"""Compare contiguous stores after one scalar read or two adjacent reads.

One static loop writes each row once. The next row reads either the row
just written or the same immutable lookup row. Compare two alternating
destinations with a full table at equal cell count and instruction count.
Before the first row, touch every page once or the first page repeatedly.
"""
from functools import cache
from itertools import product
import shutil
from struct import pack
import subprocess

from . import benchmark, default_model as model, loop_controls, stream, transfer
from .branch_runs import transitions
from collect import require
from locality_client import sample_positions

ARCHIVE = model.HERE / "dense-neighbor.json.gz"
BEFORE = (transfer.BEFORE_COMPARISONS, transfer.BEFORE_COMPARISONS_CLIENT)
ROWS, WORDS = 1024, 4096
STRIDE, SEED = 4 * WORDS, 0x9E3779B1
PAGES = ROWS * STRIDE // 4096
LAYOUTS = {"ring": 2, "full": ROWS}
PREP = {"full": 4096, "same": 0}
# Positions are zero based. Each row has a seven-instruction prologue,
# a six-instruction cell loop and twelve instructions to record and advance.
TOUCH = 18
TOUCH_END = TOUCH + 4 * PAGES
FILL = TOUCH_END + 7
START = FILL + 5 * WORDS + 4
SPAN = 7 + 6 * (WORDS - 1) + 12
INSTRUCTIONS = START + ROWS * SPAN + 17

# The eight choices per operation come from stdin. The copy loop uses
# one four-byte NOP in place of the four-byte XOR, preserving all PCs.
ASSEMBLY = f"""
.global _start
.bss
.p2align 12
table:   .skip {STRIDE * ROWS}
seed:    .skip {STRIDE}
header:  .skip 8
trace:   .skip {12 * ROWS}
options: .skip 12

.text
_start:
    xor %eax, %eax
    xor %edi, %edi
    lea options(%rip), %rsi
    mov $12, %edx
    syscall
    cmp %edx, %eax
    jne error
    mov (%rsi), %r12d
    and ${ROWS - 1}, %r12d
    or $1, %r12d
    mov 4(%rsi), %r13d
    mov 8(%rsi), %ebx
# Only bit 12 may be set. The stride is either zero or one page.
    test $-4097, %ebx
    jne error
    lea table(%rip), %r15
    mov %r15, %rdi
    mov ${PAGES}, %ecx
    jmp touch
touch:
    movb $0, (%rdi)
    add %rbx, %rdi
    dec %ecx
    jne touch
# Verify the stride and the distance actually traversed independently.
    mov %ebx, header(%rip)
    sub %r15, %rdi
    mov %edi, header+4(%rip)
    lea seed(%rip), %r10
    xor %ecx, %ecx
    xor %eax, %eax
    jmp fill
fill:
    add ${SEED}, %eax
    mov %eax, (%r10,%rcx,4)
    inc %ecx
    cmp ${WORDS}, %ecx
    jne fill
    xor %r11d, %r11d
    lea trace(%rip), %r14
    mov %r10, %rsi
    jmp row
row:
    mov %r11d, %r8d
    and %r12d, %r8d
    imul ${STRIDE}, %r8d, %r8d
    lea (%r15,%r8), %rdi
    movl ${SEED}, (%rdi)
    mov $1, %ecx
    jmp cell
.p2align 6, 0xcc
cell:
    mov (%rsi,%rcx,4), %eax
    xor -4(%rsi,%rcx,4), %eax
    mov %eax, (%rdi,%rcx,4)
    inc %ecx
    cmp ${WORDS}, %ecx
    jne cell
# Return source and destination offsets plus the right edge of each row.
    mov %rsi, %rdx
    sub %r15, %rdx
    mov %edx, (%r14)
    mov %r8d, 4(%r14)
    mov %eax, 8(%r14)
    add $12, %r14
    mov %rdi, %rsi
    test %r13d, %r13d
    cmovz %r10, %rsi
    inc %r11d
    cmp ${ROWS}, %r11d
    jne row
    mov %rdi, %rbx
    mov $1, %eax
    mov $1, %edi
    lea header(%rip), %rsi
    mov ${8 + 12 * ROWS}, %edx
    syscall
    cmp %edx, %eax
    jne error
    mov $1, %eax
    mov %rbx, %rsi
    mov ${STRIDE}, %edx
    syscall
    cmp %edx, %eax
    jne error
    xor %edi, %edi
    mov $60, %eax
    syscall
error:
    mov $1, %edi
    mov $60, %eax
    syscall
.section .note.GNU-stack,"",@progbits
""".encode()
SOURCES = {
    "neighbor": ASSEMBLY,
    "copy": ASSEMBLY.replace(b"xor -4(%rsi,%rcx,4), %eax", b"nopl (%rax,%rax,1)"),
}
SOURCE_SHA256 = {
    "neighbor": "18c17fad30934b674a94ed1a4d51e032df7810fc8af98bd2e03ac4f4d02de45a",
    "copy": "6990bb8a9a1e06eba2ca8b83238a24dd3ae05e42ca9a305dd4d4465e9f1607d4",
}
BINARY_SHA256 = {
    "neighbor": "df49f6ddd4c37a3e9fb665ad75e1cec469fa75260352a9c414408c90f94adab6",
    "copy": "00ba0357c301a92bfaa682156c53f80f55ff6745c16774ba25932f54f2461967",
}


def value(row, column):
    """Apply (1 + left_shift)**row over GF(2) with zero left padding."""
    # The odd binomial coefficients occur at submasks of the row number.
    result, shift = 0, row
    while True:
        if shift <= column:
            result ^= ((column - shift + 1) * SEED) & 0xffffffff
        if not shift:
            return result
        shift = (shift - 1) & row


def stdin(source, layout, prep):
    return pack("<III", LAYOUTS[layout] - 1, source == "previous", PREP[prep])


def offsets(source, layout, row):
    slots = LAYOUTS[layout]
    read = (row - 1) % slots if row and source == "previous" else ROWS
    return read * STRIDE, row % slots * STRIDE


@cache
def output(operation, source, layout, prep):
    stride = PREP[prep]
    trace = bytearray(pack("<II", stride, stride * PAGES))
    for row in range(ROWS):
        # Copying leaves each seed word unchanged, even after many rows.
        depth = 0 if operation == "copy" else row + 1 if source == "previous" else 1
        trace.extend(pack("<III", *offsets(source, layout, row), value(depth, WORDS - 1)))
    return bytes(trace) + pack(f"<{WORDS}I", *(value(depth, j) for j in range(WORDS)))


def cases():
    cells = ROWS * (WORDS - 1)
    for operation, source, layout, prep in product(SOURCES, ("previous", "lookup"), LAYOUTS, PREP):
        # Count intervening table stores for an interior column. Before the
        # next row reads column j the old row has WORDS-1-j stores left,
        # then the new row writes its boundary and columns 1 through j-1.
        slots = LAYOUTS[layout]
        prepared = PAGES if prep == "full" else 1
        name = f"{source}-{layout}-{prep}"
        if operation == "copy":
            name = "copy-" + name
        yield dict(case=name, operation=operation, source=source, layout=layout, prep=prep, cells=cells,
                   page_stride=PREP[prep], prepared_pages=prepared,
                   unprepared_destination_pages=max(0, slots * STRIDE // 4096 - prepared),
                   read_bytes=(4 if operation == "copy" else 8) * cells,
                   stored_bytes=ROWS * STRIDE, destination_bytes=slots * STRIDE,
                   stores_before_read=WORDS - 1 if source == "previous" else None,
                   stores_before_overwrite=slots * WORDS - 1 if slots < ROWS else None,
                   instructions=INSTRUCTIONS, input_sha256=benchmark.sha(stdin(source, layout, prep)),
                   expected_sha256=benchmark.sha(output(operation, source, layout, prep)))


def source_hash():
    digest = {op: benchmark.sha(src) for op, src in SOURCES.items()}
    require(digest == SOURCE_SHA256, "different dense-neighbor assembly")
    return digest


def build(work):
    source_hash()
    binaries = {}
    obj = work / "dense.o"
    cc = shutil.which("cc") or "clang"
    for op, source in SOURCES.items():
        binary = work / f"dense-{op}"
        subprocess.run([cc, "-c", "-x", "assembler", "-", "-o", obj], input=source, check=True)
        subprocess.run(["ld", "-static", "-s", "--build-id=none", "-o", binary, obj], check=True)
        require(benchmark.sha(binary.read_bytes()) == BINARY_SHA256[op], f"different dense-{op} binary")
        binaries[op] = binary
    # Check the whole ELF, including padding. A shorter NOP could move
    # the branch sites even if the instruction totals still matched.
    neighbor = binaries["neighbor"].read_bytes()
    xor, nop = bytes.fromhex("33 44 8e fc"), bytes.fromhex("0f 1f 04 00")
    require(neighbor.count(xor) == 1 and neighbor.replace(xor, nop) == binaries["copy"].read_bytes(),
            "different dense loop layout")
    return {s["case"]: benchmark.Case(binaries[s["operation"]], stdin(s["source"], s["layout"], s["prep"]),
                                      s["expected_sha256"], s["instructions"]) for s in cases()}


def identity():
    return loop_controls.identity(cases(), source_hash(), binary_sha256=BINARY_SHA256.copy(), prior=BEFORE)


def capture(args, work, files):
    return loop_controls.capture(args, work, files, identity(), cases())


@cache
def plan():
    """Recover sampled cells and branch outcomes from instruction offsets."""
    touches, fill, cells, tails, visits = [], [], [], [], []
    prologues = 0
    for blocks, pos in enumerate(sample_positions(INSTRUCTIONS), 1):
        if TOUCH <= pos < TOUCH_END:
            touches.append(pos < TOUCH_END - 4)
        elif FILL <= pos < START - 4:
            fill.append(pos < START - 9)
        elif START <= pos < START + ROWS * SPAN:
            row, phase = divmod(pos - START, SPAN)
            if phase >= SPAN - 12:
                tails.append(row + 1 != ROWS)
            elif phase >= 7:
                column = 1 + (phase - 7) // 6
                visits.append((row, column))
                cells.append(column + 1 != WORDS)
            else:
                prologues += 1
        else:
            require(pos == 0, "unexpected setup or output sample")
    sites = touches, fill, cells, tails
    counts = dict(blocks=blocks, branch_pairs=sum(max(0, len(site) - 1) for site in sites),
                  changes=sum(map(transitions, sites)), addresses=len(visits))
    # One unit per entry, rounded in 128ths after dividing by block
    # length. The first sample is the five-instruction read syscall.
    fixed = 26 + 32 * len(touches) + 26 * len(fill) + 18 * prologues + 11 * len(tails)
    # Only the full-page stride confirms successive large steps. Each
    # cold page after the first observation fills the pressure budget.
    overhead = dict(same=fixed, full=fixed + (2048 - 32) * sum(touches[1:]))
    return counts, tuple(visits), overhead


def coverage(source, layout):
    """Count pages at the sampled column, independently of the client's counters."""
    reads, writes = set(), set()
    for row, column in plan()[1]:
        src, dst = offsets(source, layout, row)
        reads.add((row, (src + 4 * column) // 4096))
        writes.add((row, (dst + 4 * column) // 4096))
    readbacks = sum((row - 1, page) in writes for row, page in reads)
    # Count each page once per row. A later write to the same virtual
    # page reuses a destination even when no stored value is read back.
    pages = len({page for _, page in writes})
    return dict(read_pages=len({page for _, page in reads}), store_pages=pages,
                store_page_reuses=len(writes) - pages, readback_pages=readbacks)


def score(data):
    prices = model.read_model()
    target, _, overhead = plan()
    rows, counters = {}, {}
    for spec, observations, native_ns in loop_controls.runs(data, identity(), cases(), loop_controls.expected):
        operation, source, layout = spec["operation"], spec["source"], spec["layout"]
        row = dict(spec, **target, **coverage(source, layout), native_ns=native_ns)
        # The six-instruction loop pays one unit per entry and two
        # per read. The copy's NOP contributes no memory operation.
        baseline = overhead[spec["prep"]] + (64 if operation == "copy" else 107) * target["addresses"]
        # An output allocation per newly sampled page would add two
        # pressure units each, regardless of the number of source reads.
        row["allocation_pressure_x128"] = 256 * row["store_pages"]
        for arm, work in observations.items():
            counts = {key: work[key] for key in target}
            counts["changes"] += work["periodic_changes"]
            require(counts == target and not any(work[k] for k in ("serial_pairs", "parallel_pairs", "divides",
                                                                    "overlapped_divides", "indirect",
                                                                    *model.native.REP_LOCALITY)),
                    f"{spec['case']}: unexpected dense-neighbor work")
            if arm == "before":
                # The original client tracks the first read. It sees the
                # same lookup row regardless of where the result is stored.
                require(work["regions"] == row["read_pages"] and work["pressure_x128"] == baseline,
                        f"{spec['case']}: different baseline read coverage or pressure")
            row[arm + "_ns"] = model.estimate_ns(work, prices)
            for key in ("regions", "write_evictions", "excess_x4", "pressure_x128", "load_delay_x4"):
                row[arm + "_" + key] = work[key]
        rows[operation, source, layout, spec["prep"]] = row
        counters[spec["case"]] = observations
    comparisons = []
    for (operation, source, layout, prep), row in rows.items():
        refs = []
        if layout == "full":
            refs.append(rows[operation, source, "ring", prep])
        if source == "previous":
            refs.append(rows[operation, "lookup", layout, prep])
        if prep == "full":
            refs.append(rows[operation, source, layout, "same"])
        for ref in refs:
            relative = {arm: row[arm + "_ns"] / ref[arm + "_ns"] for arm in ("native", "before", "current")}
            same = {arm: counters[row["case"]][arm] == counters[ref["case"]][arm] for arm in ("before", "current")}
            comparisons.append(dict(operation=operation, case=row["case"], reference=ref["case"],
                                    same_counters=same, relative=relative))
    return loop_controls.comparison(data, list(rows.values()), authority="diagnostic_only", comparisons=comparisons)


if __name__ == "__main__":
    stream.run(__doc__, ARCHIVE, build, capture, score)
