"""Separate scattered first writes from reads, sequential stores and repeated page hits."""
from collections import Counter
from struct import pack


def checked_activity(args, label, binary, data, count, report_for):
    plain, live = [report_for(args, label, binary, clock, stdin=data) for clock in (False, True)]
    if plain["instructions"] != count or plain["rep_bytes"] or live["rep_bytes"]:
        raise ValueError(f"{label}: expected {count} instructions and no REP bytes")
    for key in ("instructions", "activity", "locality", "rep_locality"):
        if plain[key] != live[key]:
            raise ValueError(f"{label}: live page changed {key}")
    activity = plain["activity"]
    if not 0 <= activity["load_delay_x4"] <= 2048 * activity["blocks"]:
        raise ValueError(f"{label}: delay outside sample budget {activity}")
    return activity


def check_sparse_controls(args, root, assemble, report_for):
    rounds = 1 << 18
    words = 1 << 21
    random = (0xcab00d1e, 1664525, 1013904223)
    # All streams use the same multiply, add, shift and mask. The two
    # distant pages differ in one address bit and are 4 MiB apart.
    layouts = {
        "sparse": (*random, words - 1, 2048),
        "tiny": (*random, 2047, 2),
        "distant": (*random, (1 << 20) | 1023, 2),
        "ring16": (*random, (15 << 17) | 1023, 16),
        "ring128": (*random, (127 << 14) | 1023, 128),
        "sequential": (0, 1, 8 << 8, words - 1, 2048),
    }
    inputs = {}
    for layout, (seed, multiplier, step, mask, pages) in layouts.items():
        state = seed
        counts = Counter()
        for _ in range(rounds):
            state = (multiplier * state + step) % 2**32
            counts[(state >> 8) & mask] += 1
        if len({index // 1024 for index in counts}) != pages:
            raise ValueError(f"{layout}: unexpected number of distinct pages")
        total = sum(index * n for index, n in counts.items())
        # Every unordered pair of visits contributes exactly one to the
        # sum of the old values when each visit increments the word.
        pairs = sum(n * (n - 1) // 2 for n in counts.values())
        last_count = counts[(state >> 8) & mask]
        for write in (False, True):
            inputs[layout, write] = tuple(pack("<5I4xQQ", seed, multiplier, step, mask, write, total, count)
                                           for count in (pairs * write, len(counts) if write else rounds, last_count))

    # A single instruction can read and replace a table entry. Include
    # a three-instruction update block after a separate bounds check.
    inplace = {
        "guarded-inc": ("incl", 4, ("sparse", "tiny", "ring16")),
        "add": ("addl $1,", 4, ("sparse", "sequential")),
        "dec": ("decq", 8, ("sparse",)),
        "sub": ("subq %r10,", 8, ("sparse",)),
        "warm-add": ("addl $1,", 4, ("sparse",)),
        "locked": ("lock incl", 4, ("sparse",)),
        "narrow": ("incw", 4, ("sparse",)),
        "lost-index": ("addl $1,", 4, ("sparse",)),
    }
    for mode in ("direct", "guarded", "pointer", "overlap", "compare", "marker", "clobbered",
                 "scalar", "vector", *inplace):
        setup = [
            "xor %eax, %eax", "xor %edi, %edi", "lea params(%rip), %rsi",
            "mov $40, %edx", "syscall", "cmp $40, %eax", "jne failed",
            "mov (%rsi), %ebx", "mov 4(%rsi), %r15d", "mov 8(%rsi), %r14d",
            "mov 12(%rsi), %r9d", "mov 16(%rsi), %eax", "cmp $1, %eax", "ja failed",
            f"mov ${rounds}, %ecx", "lea table(%rip), %r8", "xor %r11d, %r11d", "xor %r12d, %r12d",
            "jmp *targets(,%rax,8)",
        ]
        # Initializing every cell with a value computed in the loop
        # should pay for only one allocation, even after scattered stores.
        warm = mode in ("scalar", "vector", "warm-add")
        warm_count = 0
        if warm:
            unit = 32 if mode == "vector" else 4
            body = (["movdqa %xmm0, %xmm1", "pslld $1, %xmm1", "movdqu %xmm1, (%r8,%rdx)",
                     "movdqu %xmm1, 16(%r8,%rdx)"] if mode == "vector" else
                    ["imul $7, %edx, %edi", "and $3, %edi", "mov %edi, (%r8,%rdx)"])
            body += [f"add ${unit}, %rdx", f"cmp ${4 * words}, %rdx", "jne prep"]
            setup[-1:-1] = ["xor %edx, %edx", "pxor %xmm0, %xmm0", "prep:", *body]
            warm_count = (4 * words // unit - 1) * len(body) - 1
        index = ["imul %r15d, %ebx", "add %r14d, %ebx", "mov %ebx, %edx", "shr $8, %edx", "and %r9d, %edx"]
        if mode in ("guarded", "compare"):
            # Only the guarded form needs the index live across a block boundary.
            index += [f"cmp ${words}, %edx", "jae failed"]
        index.append("add %rdx, %r11")
        if mode == "guarded-inc":
            index += [f"cmp ${words}, %edx", "jae failed"]
        operation, width, layouts_to_check = inplace.get(mode, ("", 4, ()))
        address = f"(%r8,%rdx,{width})"
        if mode in ("pointer", "overlap", "marker", "clobbered"):
            if mode in ("overlap", "marker"):
                index.append(f"lea {address}, %rdx")
                address = "(%rdx)"
            else:
                index.extend([f"lea {address}, %rbp", "xor %edx, %edx"])
                address = "(%rbp)"
        marker = mode in ("compare", "marker")
        load = ([f"cmpl $1, {address}", "adc $0, %r12", "mov $1, %edi"] if marker else
                [f"mov {address}, %edi", "add %rdi, %r12", "add $1, %edi"])
        store = f"mov %edi, {address}"
        tail = ["xor %ebp, %ebp"] if mode == "clobbered" else []
        finish = [
            "cmp 24(%rsi), %r11", "jne failed", "cmp 32(%rsi), %r12", "jne failed",
            "xor %edi, %edi", "mov $60, %eax", "syscall",
        ]
        if operation:
            load, store = [], f"{operation} {address}"
            if mode == "sub":
                setup.insert(-1, "mov $1, %r10d")
            if mode == "lost-index":
                # A partial overwrite invalidates an otherwise plausible
                # sample even when every page number stays unchanged.
                tail = ["xor $1, %dl"]
            # Validate the final word without adding another memory
            # operand to the measured loop. Recompute the index even if
            # the tail clobbered it. Decrements count down from zero.
            result = "%r12d" if width == 4 else "%r12"
            verify = ["mov %ebx, %edx", "shr $8, %edx", "and %r9d, %edx", f"mov {address}, {result}"]
            if mode in ("dec", "sub"):
                verify.append("neg %r12")
            finish[:0] = verify
        source = "\n".join([
            ".text", ".global _start", "_start:", *setup,
            ".p2align 6", "read:", *index, *load, "mov %edi, %r13d", *tail, "sub $1, %ecx", "jnz read", "jmp finish",
            ".p2align 6", "write:", *index, *load, store, *tail, "sub $1, %ecx", "jnz write", "jmp finish",
            "finish:", *finish, "failed:", "mov $1, %edi", "mov $60, %eax", "syscall",
            ".section .rodata", "targets: .quad read, write",
            ".bss", "params: .skip 40", ".balign 4096", f"table: .skip {width * words}", "",
        ])
        name = "sparse-" + mode
        binary = assemble(root, name, source)
        count = len(setup) + warm_count + rounds * (len(index) + len(load) + len(tail) + 3) + 1 + len(finish)
        for (layout, write), payloads in inputs.items():
            if operation and (not write or layout not in layouts_to_check):
                continue
            if warm and layout != "sparse":
                continue
            data = payloads[2 if operation else marker]
            label = f"{name}-{layout}-{'write' if write else 'read'}"
            activity = checked_activity(args, label, binary, data, count, report_for)
            delay = activity["load_delay_x4"]
            if warm:
                if delay > 30000:
                    raise ValueError(f"{label}: charged twice for initialized pages {activity}")
            elif layout == "sparse" and write and mode not in ("clobbered", "locked", "narrow", "lost-index"):
                if delay <= 30000:
                    raise ValueError(f"{label}: missed sparse allocation {activity}")
            elif delay >= 20000:
                raise ValueError(f"{label}: unexpected sparse delay {activity}")
    check_short_updates(args, root, assemble, report_for)


def check_short_updates(args, root, assemble, report_for):
    # A three-instruction update after an eight-instruction guard gets
    # few ordinary samples. Move the same loop relative to the sample
    # grid using a register-only prefix. No table page is touched there.
    rounds = 4096
    words = rounds * 1024
    cases = [
        # layout, prefix iterations, mask, spacing in words, clear first, distinct pages
        ("dense", 80000, 4095, 1, False, 4),
        ("tiny", 80000, 1, 1024, False, 2),
        ("ring128", 80000, 127 << 5, 1024, False, 128),
        ("monotone", 80000, 4095, 1024, False, 4096),
        ("cleared-dense", 80000, 4095, 1, True, 4),
        ("cleared-sparse", 80000, 4095, 1024, True, 2611),
        ("sparse", 80000, 4095, 1024, False, 2611),
        ("shifted", 80010, 4095, 1024, False, 2611),
    ]
    records = []
    for name, prefix, mask, spacing, cleared, pages in cases:
        seed, multiplier, step = ((0xfff00000, 1, 1 << 20) if name == "monotone" else
                                  (0xcab00d1e, 1664525, 1013904223))
        state = seed
        counts = [0] * rounds
        for _ in range(rounds):
            state = (multiplier * state + step) % 2**32
            counts[(state >> 20) & mask] += 1
        if len({i * spacing // 1024 for i, n in enumerate(counts) if n}) != pages:
            raise ValueError(f"{name}: unexpected number of distinct pages")
        records += [f".long {seed}, {multiplier}, {step}, {mask}, {spacing}, {prefix}, {int(cleared)}",
                    ".short " + ",".join(map(str, counts))]

    setup = [
        "xor %eax, %eax", "xor %edi, %edi", "lea choice(%rip), %rsi", "mov $1, %edx",
        "syscall", "cmp $1, %eax", "jne failed", "movzbl (%rsi), %eax",
        f"cmp ${len(cases)}, %eax", "jae failed", f"imul ${28 + 2 * rounds}, %eax", "lea records(%rax), %rsi",
        "mov (%rsi), %ebx", "mov 4(%rsi), %r15d", "mov 8(%rsi), %r14d", "mov 12(%rsi), %r9d",
        "mov 16(%rsi), %r10d", "mov 20(%rsi), %ecx", "lea table(%rip), %r8",
        "xor %edx, %edx", "pxor %xmm0, %xmm0", "cmpl $0, 24(%rsi)", "je pad",
    ]
    clear = [f"movdqa %xmm0, {i}(%r8,%rdx)" for i in range(0, 64, 16)]
    clear += ["add $64, %rdx", f"cmp ${4 * words}, %rdx", "jne clear"]
    update = [
        "imul %r15d, %ebx", "add %r14d, %ebx", "mov %ebx, %edx", "shr $20, %edx",
        "and %r9d, %edx", "imul %r10d, %edx", f"cmp ${words}, %edx", "jae failed",
        "incl (%r8,%rdx,4)", "sub $1, %ecx", "jnz update",
    ]
    # Check every count, including the zeroes, outside the measured loop.
    verify = [
        "mov %ecx, %edx", "imul %r10d, %edx", "movzwl 28(%rsi,%rcx,2), %edi",
        "cmp %edi, (%r8,%rdx,4)", "jne failed", "inc %ecx", f"cmp ${rounds}, %ecx", "jne verify",
    ]
    binary = assemble(root, "short-updates", "\n".join([
        ".text", ".global _start", "_start:", *setup, "clear:", *clear,
        "pad:", "dec %ecx", "jnz pad", f"mov ${rounds}, %ecx", "update:", *update, "verify:", *verify,
        "xor %edi, %edi", "mov $60, %eax", "syscall", "failed:", "mov $1, %edi", "mov $60, %eax", "syscall",
        ".section .rodata", "records:", *records, ".bss", "choice: .skip 1", ".balign 4096",
        f"table: .skip {4 * words}", "",
    ]))
    delays = {}
    for i, (name, prefix, _, _, cleared, _) in enumerate(cases):
        label = "short-" + name
        count = len(setup) + 2 * prefix + 1 + rounds * (len(update) + len(verify)) + 3
        if cleared:
            count += len(clear) * (4 * words // 64)
        activity = checked_activity(args, label, binary, bytes([i]), count, report_for)
        # The ordinary sample_positions grid intersects the update block
        # twice for the first prefix and six times for the shifted prefix.
        # Additional observations cannot enlarge the per-thread budget.
        if activity["blocks"] != (508 if cleared else 60):
            raise ValueError(f"{label}: changed ordinary sample count {activity}")
        delays[name] = activity["load_delay_x4"]
    if abs(delays["cleared-sparse"] - delays["cleared-dense"]) > 20000:
        raise ValueError(f"charged twice for cleared pages {delays}")
    if max(delays[name] for name in ("dense", "tiny", "ring128", "monotone")) >= 20000:
        raise ValueError(f"unexpected short update delay {delays}")
    if min(delays["sparse"], delays["shifted"]) <= 30000:
        raise ValueError(f"missed short dispersed updates {delays}")
