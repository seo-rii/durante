"""Separate dependent record walks and running updates from independent loads."""
from array import array
import random
from struct import pack


def sampled_delay(args, label, binary, count, report_for, stdin=None):
    plain, live = [report_for(args, label, binary, clock, stdin=stdin) for clock in (False, True)]
    if plain["instructions"] != count or plain["rep_bytes"] or live["rep_bytes"]:
        raise ValueError(f"{label}: expected {count} instructions and no REP bytes")
    for field in ("instructions", "locality", "activity", "rep_locality"):
        if plain[field] != live[field]:
            raise ValueError(f"{label}: live page changed {field}")
    activity = plain["activity"]
    if activity["blocks"] < 100:
        raise ValueError(f"{label}: insufficient samples")
    return activity["load_delay_x4"] / activity["blocks"]


def check_field_controls(args, root, assemble, report_for):
    check_conditional_updates(args, root, assemble, report_for)
    steps = 1 << 18
    size = 8 * steps
    # Alternate distant regions in the same 16 MiB table. Two hot
    # records and 256 scattered records occupy unused slots between
    # entries of the shuffled ring. Every hop spans at least 10 MiB.
    low = list(range(steps, 2 * steps, 2))
    high = list(range(7 * steps, size, 2))
    rng = random.Random(127)
    rng.shuffle(low)
    rng.shuffle(high)
    resident = zip(rng.sample(range(steps + 3, 2 * steps, 2), 128),
                   rng.sample(range(7 * steps + 3, size, 2), 128))
    rings = dict(near=list(range(steps)), hot=[steps + 1, 7 * steps + 1],
                 resident=[i for pair in resident for i in pair],
                 cold=[i for pair in zip(low, high) for i in pair])
    words = array("I", [0]) * (size * 2)
    for ring in rings.values():
        for i, j in zip(ring, ring[1:] + ring[:1]):
            words[2 * i], words[2 * i + 1] = j, i + 1
    table = root / "fields.bin"
    table.write_bytes(words.tobytes())

    setup = [
        "xor %eax, %eax", "xor %edi, %edi", "lea state(%rip), %rsi", "mov $20, %edx",
        "syscall", "cmp $20, %eax", "jne failed", "mov %rsi, %rdi", "lea table(%rip), %rsi",
        "mov (%rdi), %edx", "mov 8(%rdi), %eax", "xor %ebx, %ebx", f"mov ${steps}, %ecx",
        "push $-1", "mov %edx, %r9d", "jmp *walks(,%rax,8)",
    ]
    stride = size // 2 + 3
    # Both checked loops have the same load instructions. The independent
    # guard obtains the next distant index from the loop counter.
    checked = [f"cmp ${size}, %r8d", "jae failed", "mov (%rsi,%r8,8), %edx", "add 4(%rsi,%r8,8), %ebx"]
    # Two PCs alternate as the link source. A fixed sentinel shares
    # each block. The clobbered variant replaces the link before use.
    link = "mov (%rsi,%rdx,8), %edx"
    sentinel = ["cmp (%rsp), %edx", "je failed"]
    loops = dict(
        direct=["lea (%rsi,%rdx,8), %rax", "add 4(%rax), %ebx", "mov (%rax), %edx"],
        guarded=["mov %edx, %r8d", *checked],
        independent=[f"imul ${stride}, %ecx, %r8d", f"and ${size - 1}, %r8d", *checked],
        helper=["call advance"],
        alternating=[link, *sentinel] * 2,
        # A range check and a single-field walk both see this access.
        # Follow the ring until the link returns to its starting point.
        backguard=[f"cmp ${size}, %edx", "jae failed", link, "cmp %r9d, %edx", "jne backguard"],
        clobbered=[link, "mov %ebx, %edx", *sentinel, f"add ${stride}, %ebx", f"and ${size - 1}, %ebx"],
    )
    advance = [
        "mov (%rdi), %eax", "lea (%rsi,%rax,8), %rax", "mov (%rax), %edx", "mov 4(%rax), %eax",
        "add 4(%rdi), %eax", "mov %edx, (%rdi)", "mov %eax, 4(%rdi)", "ret",
    ]
    finish = [
        "cmp 12(%rdi), %edx", "jne failed", "cmp 16(%rdi), %ebx", "jne failed",
        "xor %edi, %edi", "mov $60, %eax", "syscall",
    ]
    bodies = []
    for name, body in loops.items():
        bodies.extend([".p2align 6", name + ":", *body])
        if name != "backguard":
            bodies.extend(["dec %ecx", "jnz " + name])
        if name == "helper":
            bodies.extend(["mov (%rdi), %edx", "mov 4(%rdi), %ebx"])
        bodies.append("jmp finish")
    binary = assemble(root, "fields", "\n".join([
        ".text", ".global _start", "_start:", *setup, *bodies, "advance:", *advance,
        "finish:", *finish, "failed:", "ud2", ".bss", "state: .skip 20",
        ".section .rodata", "walks: .quad " + ", ".join(loops),
        ".balign 4096", "table:", f'.incbin "{table}"', "",
    ]))

    delays = {}
    for index, (name, body) in enumerate(loops.items()):
        tail = 0 if name == "backguard" else 2
        count = len(setup) + (len(body) + tail) * steps + 1 + len(finish)
        if name == "helper":
            count += steps * len(advance) + 2
        for layout, ring in rings.items():
            if name == "backguard" and len(ring) != steps:
                continue
            if name in ("independent", "clobbered") and layout != "cold":
                continue
            if name == "independent":
                end = words[2 * stride]
                total = sum(words[2 * (stride * i % size) + 1] for i in range(1, steps + 1))
            elif name == "clobbered":
                end = stride * (steps - 1) % size
                total = stride * steps % size
            elif name in ("alternating", "backguard"):
                end, total = ring[0], 0
            else:
                end = ring[0]
                total = (sum(ring) + len(ring)) * (steps // len(ring))
            payload = pack("<5I", ring[0], 0, index, end, total & 0xffffffff)
            label = f"fields-{name}-{layout}"
            delays[name, layout] = sampled_delay(args, label, binary, count, report_for, payload)

    # Compare delay per sample because the guards and calls change the
    # instruction count. A hot pair can incur a few initial misses.
    for (name, layout), delay in delays.items():
        if layout == "resident":
            if 3 * delay >= delays[name, "cold"]:
                raise ValueError(f"repeated scattered records charged like a full ring: {delays}")
        elif layout == "cold" and name not in ("independent", "clobbered"):
            if delay <= 64:
                raise ValueError(f"missing cold dependent record delay per sample: {delays}")
        elif delay > 32:
            raise ValueError(f"spurious record delay per sample: {delays}")


def check_conditional_updates(args, root, assemble, report_for):
    # Take an unsigned prefix minimum in place. An optional reset between
    # selecting and storing interrupts the dependency on the previous cell.
    steps = 1 << 17
    mask = (1 << 64) - 1
    values = array("Q", ((i * 0x9e3779b97f4a7c15) & mask for i in range(steps + 1)))
    table = root / "updates.bin"
    table.write_bytes(values.tobytes())
    delays = {}
    for mode in ("carry", "alternate", "reset", "fresh", "copy", "separate"):
        gate = {"alternate": 1, "reset": 0}.get(mode, -1)
        destination = "%r11" if mode == "separate" else "%rsi"
        source = "%rax" if mode == "copy" else "%rbx"
        setup = [
            "lea table(%rip), %rsi", "lea scratch(%rip), %r11", "mov $1, %edx",
            "mov $-1, %rbx", f"mov ${gate}, %r8", "jmp head",
        ]
        head = [
            "mov $-1, %rbx" if mode == "fresh" else "nop",
            "mov (%rsi,%rdx,8), %rax", "cmp %rax, %rbx", "cmova %rax, %rbx",
            "test %r8, %rdx", "jne store",
        ]
        store = [
            f"mov {source}, ({destination},%rdx,8)", "inc %rdx", f"cmp ${steps + 1}, %rdx", "jb head",
        ]

        # Verify the whole stored sequence with an order-sensitive sum.
        current, resets, total = mask, 0, 0
        for i, value in enumerate(values[1:], 1):
            current = value if mode == "fresh" else min(current, value)
            if not (i & gate):
                current = mask
                resets += 1
            total += i * (value if mode == "copy" else current)
        verify = [
            f"mov ({destination},%rdx,8), %rax", "imul %rdx, %rax", "add %rax, %rcx",
            "dec %rdx", "jnz verify",
        ]
        finish = [
            f"movabs ${total & mask}, %rax", "cmp %rax, %rcx", "setne %dil", "movzbl %dil, %edi",
            "mov $60, %eax", "syscall",
        ]
        label = "updates-" + mode
        binary = assemble(root, label, "\n".join([
            ".text", ".global _start", "_start:", *setup, ".p2align 6", "head:", *head,
            "mov $-1, %rbx", "store:", *store, "dec %rdx", "xor %ecx, %ecx", "verify:", *verify,
            *finish, ".bss", f"scratch: .skip {8 * (steps + 1)}", ".data", ".balign 4096",
            "table:", f'.incbin "{table}"', "",
        ]))
        count = len(setup) + (len(head) + len(store) + len(verify)) * steps + resets + 2 + len(finish)
        delays[mode] = sampled_delay(args, label, binary, count, report_for)

    if not 0 < delays["alternate"] < delays["carry"]:
        raise ValueError(f"conditional store delay does not track resets: {delays}")
    if any(delays[name] for name in ("reset", "fresh", "copy", "separate")):
        raise ValueError(f"spurious carried store delay: {delays}")
