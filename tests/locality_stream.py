"""Check independent table keys and sparse reads and writes in mixed loops."""
from math import comb
from struct import pack


def _activity(args, report_for, binary, label, payload, count):
    plain, live = [report_for(args, label, binary, clock, stdin=payload) for clock in (False, True)]
    if plain["instructions"] != count or plain["rep_bytes"] or live["rep_bytes"]:
        raise ValueError(f"{label}: expected {count} instructions and no REP bytes")
    for key in ("instructions", "activity", "locality", "rep_locality"):
        if plain[key] != live[key]:
            raise ValueError(f"{label}: live page changed {key}")
    return plain["activity"]


def check_stream_controls(args, root, assemble, report_for):
    keys = 1 << 14
    rounds = 64
    # Gray order permutes the addresses of the keys. Apply the same
    # permutation when storing and reading them, so the second load
    # always sees exactly the same target sequence for a given layout.
    prepare = [
        "mov %ebx, %edi", "shr %edi", "and %r8d, %edi", "xor %ebx, %edi",
        "mov %ebx, %edx", "imul %r9d, %edx", f"and ${keys - 1}, %edx", "shl %cl, %edx",
        "mov %edx, keys(,%rdi,4)", "imul $982451653, %ebx, %eax", "imul %eax, %eax",
        "mov %eax, (%rsi,%rdx,4)", "inc %ebx", f"cmp ${keys}, %ebx", "jb prepare",
    ]
    setup = [
        "xor %eax, %eax", "xor %edi, %edi", "lea params(%rip), %rsi", "mov $32, %edx",
        "syscall", "cmp $32, %eax", "jne failed", "mov (%rsi), %r8d", "mov 4(%rsi), %r9d",
        "mov 8(%rsi), %ecx", "mov 12(%rsi), %r10d", "lea target(%rip), %rsi", "xor %ebx, %ebx",
    ]
    start = [
        "xor %ebx, %ebx", "xor %r11d, %r11d", "xor %r12d, %r12d", f"mov ${keys * rounds}, %ebp",
        "lea keys(%rip), %rdi", "jmp lookup",
    ]
    lookup = ["mov (%rdi), %eax", "cmp (%rsi,%rax,4), %r10d", "jb high"]
    advance = [
        "inc %ebx", f"and ${keys - 1}, %ebx", "mov %ebx, %edi", "shr %edi",
        "and %r8d, %edi", "xor %ebx, %edi", "lea keys(,%rdi,4), %rdi", "dec %ebp", "jnz lookup",
    ]
    finish = [
        "cmp params+16(%rip), %r11", "jne failed", "cmp params+24(%rip), %r12", "jne failed",
        "xor %edi, %edi", "mov $60, %eax", "syscall",
    ]
    binary = assemble(root, "stream-keys", "\n".join([
        ".text", ".global _start", "_start:", *setup, "prepare:", *prepare, *start,
        ".p2align 6", "lookup:", *lookup,
        "imul %rbx, %rax", "add %rax, %r11", "jmp advance",
        "high:", "imul %rbx, %rax", "add %rax, %r12", "jmp advance",
        "advance:", *advance, *finish, "failed:", "mov $1, %edi", "mov $60, %eax", "syscall",
        ".bss", "params: .skip 32", ".balign 4096", f"keys: .skip {4 * keys}",
        f"target: .skip {4 * keys * 512}", "",
    ]))
    count = (len(setup) + keys * len(prepare) + len(start) + len(finish)
             + keys * rounds * (len(lookup) + 3 + len(advance)))
    results = {}
    for name, mask, multiplier, shift, threshold in (
            ("sequential", 0, 12553, 9, 0xffffffff),
            ("gray", keys - 1, 12553, 9, 0xffffffff),
            ("constant", 0, 1, 0, 0xffffffff),
            ("mixed", 0, 1, 0, 0x7fffffff)):
        sums = [0, 0]
        for i in range(keys):
            slot = (i * multiplier % keys) << shift
            high = (i * 982451653) ** 2 % 2**32 > threshold
            sums[high] += i * slot * rounds
        payload = pack("<4I2Q", mask, multiplier, shift, threshold, *sums)
        results[name] = _activity(args, report_for, binary, "stream-" + name, payload, count)

    if not 0 < 2 * results["sequential"]["load_delay_x4"] < results["gray"]["load_delay_x4"]:
        raise ValueError(f"expected overlap only for a steady stream of keys: {results}")
    if results["constant"]["load_delay_x4"] or results["mixed"]["load_delay_x4"]:
        raise ValueError(f"unexpected cold delay for an ordered 64 KiB target: {results}")
    if results["mixed"]["pressure_x128"] <= 2 * results["constant"]["pressure_x128"]:
        raise ValueError(f"missing branch cost for ordered warm comparisons: {results}")

    _check_transfers(args, root, assemble, report_for)
    _check_writebacks(args, root, assemble, report_for)


def _check_transfers(args, root, assemble, report_for):
    # Reuse a small page set so cold misses cannot hide the stride
    # difference. Copy and increment visit the same words, with a NOP
    # keeping both loops at seven instructions per iteration.
    words, passes = 64, 4096
    setup = [
        "xor %eax, %eax", "xor %edi, %edi", "lea params(%rip), %rsi", "mov $12, %edx",
        "syscall", "cmp $12, %eax", "jne failed", "mov (%rsi), %r8d", "mov 4(%rsi), %r9d",
        "mov 8(%rsi), %ebx", "cmp $1, %ebx", "ja failed", f"mov ${passes}, %ebp",
        "lea source(%rip), %rsi", f"mov ${words}, %ecx",
    ]
    fill = ["mov %ecx, (%rsi)", "add %r8, %rsi", "dec %ecx", "jnz fill"]
    start = [
        "lea source(%rip), %rsi", "lea dest(%rip), %rdi", f"mov ${words}, %ecx", "jmp *targets(,%rbx,8)",
    ]
    store = ["mov %eax, (%rdi)", "add %r8, %rsi", "add %r9, %rdi", "dec %ecx"]
    # Source words descend from 64 to 1. Check every destination
    # against that sequence plus the selected increment.
    check = ["lea dest(%rip), %rdi", f"mov ${words}, %ecx"]
    verify = [
        "lea (%rcx,%rbx), %eax", "cmp %eax, (%rdi)", "jne failed", "add %r9, %rdi", "dec %ecx", "jnz verify",
    ]
    finish = ["xor %edi, %edi", "mov $60, %eax", "syscall"]
    binary = assemble(root, "stream-transfer", "\n".join([
        ".text", ".global _start", "_start:", *setup, "fill:", *fill, "start:", *start,
        ".p2align 6", "copy:", "mov (%rsi), %eax", "nop", *store, "jnz copy", "jmp next",
        ".p2align 6", "increment:", "mov (%rsi), %eax", "inc %eax", *store, "jnz increment", "jmp next",
        "next:", "dec %ebp", "jnz start", *check, "verify:", *verify, *finish,
        "failed:", "mov $1, %edi", "mov $60, %eax", "syscall",
        ".section .rodata", "targets: .quad copy, increment",
        ".bss", "params: .skip 12", ".balign 4096", f"source: .skip {4100 * words}",
        ".balign 4096", f"dest: .skip {4100 * words}", "",
    ]))
    count = (len(setup) + words * len(fill) + passes * (len(start) + words * (len(store) + 3) + 3)
             + len(check) + words * len(verify) + len(finish))
    costs = {}
    for name, read, write, increment in (
            ("copy", 4, 4100, 0), ("write-shifted", 4, 4100, 1), ("write-aligned", 4, 4096, 1),
            ("read-shifted", 4100, 4, 1), ("read-aligned", 4096, 4, 1), ("dense", 4, 4, 1)):
        data = pack("<3I", read, write, increment)
        activity = _activity(args, report_for, binary, "stream-" + name, data, count)
        costs[name] = activity["pressure_x128"]

    # A moving offset within a cache line reduces sparse read pressure.
    # Stores keep the full cost even when the loaded value changes.
    if not costs["dense"] < costs["read-shifted"] < costs["read-aligned"]:
        raise ValueError(f"expected a partial discount for shifted reads: {costs}")
    if not costs["dense"] < costs["copy"] == costs["write-shifted"] == costs["write-aligned"]:
        raise ValueError(f"expected full pressure for both sparse writes: {costs}")


def _check_writebacks(args, root, assemble, report_for):
    # Each pass replaces the array by its inclusive prefix sums plus
    # one. Pascal's identity gives an oracle for every final word,
    # independent of which addresses or loop body the program uses.
    words, passes = 64, 4096
    expected = [comb(passes + i, i + 1) % 2**32 for i in range(words)]
    steps = {"dense": 1, "shifted": 2049, "aligned": 2048}
    size = 1 + words * max(steps.values())
    setup = [
        "xor %eax, %eax", "xor %edi, %edi", "lea step(%rip), %rsi", "mov $4, %edx",
        "syscall", "cmp $4, %eax", "jne failed", "mov (%rsi), %edi", f"cmp ${max(steps.values())}, %edi",
        "ja failed", "lea array(%rip), %rbp", "mov $1, %r9d", f"mov ${passes}, %r12d",
    ]
    start = ["xor %eax, %eax", "mov $1, %edx", "jmp offset"]
    offset = ["mov %eax, %esi", "imul %edi, %esi", "add %r9d, %esi"]
    repeat = ["dec %r12d", "jnz start"]
    check = ["lea 4(%rbp), %rsi", "shl $2, %rdi", "xor %eax, %eax"]
    verify = [
        "mov expected(,%rax,4), %edx", "cmp %edx, (%rsi)", "jne failed",
        "add %rdi, %rsi", "inc %eax", f"cmp ${words}, %eax", "jb verify",
    ]
    finish = ["xor %edi, %edi", "mov $60, %eax", "syscall"]
    for kind in ("computed", "guarded", "clobbered", "distant"):
        if kind in ("guarded", "distant"):
            # The update has an entry address. The latch and upper
            # bound check fit the two-branch limit. Also checking the
            # lower bound adds a third branch and breaks the probe.
            lower = ["test %esi, %esi", "jz failed"] if kind == "distant" else []
            body = [
                *offset, *lower, f"cmp ${size}, %esi", "jae failed", "add (%rbp,%rsi,4), %edx",
                "mov %edx, (%rbp,%rsi,4)", f"cmp ${words - 1}, %eax", "je done",
            ]
            latch = ["inc %eax", f"cmp ${words}, %eax", "jb offset"]
        else:
            # Only the completed iteration has the address. Advancing
            # the register after the store preserves its stride but
            # invalidates it as the address of the completed access.
            body = [
                *offset, "lea (%rbp,%rsi,4), %rsi", "add (%rsi), %edx", "mov %edx, (%rsi)",
                "inc %rsi" if kind == "clobbered" else "nop",
                "inc %eax", f"cmp ${words}, %eax", "jb offset",
            ]
            latch = []
        binary = assemble(root, f"stream-{kind}", "\n".join([
            ".text", ".global _start", "_start:", *setup, "start:", *start, ".p2align 6",
            "offset:", *body, *latch, "done:", *repeat, *check, "verify:", *verify, *finish,
            "failed:", "mov $1, %edi", "mov $60, %eax", "syscall", ".section .rodata",
            "expected: .long " + ", ".join(map(str, expected)),
            ".bss", "step: .skip 4", ".balign 4096", f"array: .skip {4 * size}", "",
        ]))
        per_pass = len(start) + words * len(body) + (words - 1) * len(latch) + len(repeat)
        count = len(setup) + passes * per_pass + len(check) + words * len(verify) + len(finish)
        costs = {}
        for name, step in steps.items():
            activity = _activity(args, report_for, binary, f"{kind}-{name}", pack("<I", step), count)
            costs[name] = activity["pressure_x128"]
        if kind in ("clobbered", "distant"):
            if len(set(costs.values())) != 1:
                raise ValueError(f"unexpected stride cost for {kind} updates: {costs}")
        elif not costs["dense"] < costs["shifted"] < costs["aligned"]:
            raise ValueError(f"expected stride separation in {kind} updates: {costs}")
