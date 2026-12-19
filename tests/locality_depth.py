"""Compare equal work spread across one, two, four or eight pointer chains."""
from array import array
import random
from struct import pack


def check_depth_controls(args, root, assemble, report_for):
    nodes = 1 << 18
    rounds = nodes // 8
    gap = 12 << 20
    # One word per cache line. This shuffle has no adjacent links, so
    # every sample must be far regardless of the hop selected in a block.
    order = list(range(0, nodes * 64, 64))
    random.Random(1).shuffle(order)
    links = array("I", [0]) * (nodes * 16)
    for a, b in zip(order, order[1:] + order[:1]):
        if abs(a - b) <= 64:
            raise ValueError("unexpected short hop in shuffled ring")
        links[a // 4] = b
    table = root / "depth.bin"
    table.write_bytes(links.tobytes())

    # Rewrite two edges on every run. Restoring their original values
    # leaves the shuffled ring intact. Linking them to each other gives
    # two hot lines with a large displacement in exactly the same loop.
    setup = [
        "xor %eax, %eax", "xor %edi, %edi", "lea params(%rip), %rsi", "mov $84, %edx",
        "syscall", "cmp $84, %eax", "jne failed", "lea table(%rip), %rdi",
        "mov (%rsi), %eax", "mov %eax, (%rdi)", "mov 4(%rsi), %eax", f"mov %eax, {gap}(%rdi)",
        "mov 8(%rsi), %eax", "mov walks(,%rax,8), %rbp",
        *(f"mov {12 + 4 * i}(%rsi), %r{i + 8}d" for i in range(8)),
        "xor %eax, %eax", "xor %ebx, %ebx", "xor %edx, %edx", "xor %esi, %esi",
        f"mov ${rounds}, %ecx", "jmp *%rbp",
    ]
    widths = (1, 2, 4, 8)
    walks = []
    for width in widths:
        walks.extend([".p2align 7", f"walk{width}:"])
        for i, acc in enumerate(("rax", "rbx", "rdx", "rsi") * 2):
            reg = 8 + i % width
            walks.extend([f"mov (%rdi,%r{reg}), %r{reg}d", f"add %r{reg}, %{acc}"])
        walks.extend(["dec %ecx", f"jnz walk{width}", "jmp finish"])
    finish = [
        "add %rbx, %rax", "add %rdx, %rax", "add %rsi, %rax", "cmp params+76(%rip), %rax", "jne failed",
    ]
    for i in range(8):
        finish.extend([f"cmp params+{44 + 4 * i}(%rip), %r{i + 8}d", "jne failed"])
    finish.extend(["xor %edi, %edi", "mov $60, %eax", "syscall"])
    binary = assemble(root, "depth", "\n".join([
        ".text", ".global _start", "_start:", *setup, *walks, "finish:", *finish, "failed:", "ud2",
        ".section .rodata", "walks: .quad walk1, walk2, walk4, walk8", ".bss", "params: .skip 84",
        ".data", ".balign 4096", "table:", f'.incbin "{table}"', "",
    ]))
    count = len(setup) + rounds * 18 + 1 + len(finish)
    delays = {}
    for hot in (False, True):
        edges = (gap, 0) if hot else (links[0], links[gap // 4])
        total = gap * (nodes // 2) if hot else sum(order)
        for index, width in enumerate(widths):
            # Active lanes traverse disjoint equal arcs of the same ring.
            # Each ends at its neighbor's start. Inactive registers stay put.
            starts = [0] * width if hot else order[::nodes // width]
            ends = starts[1:] + starts[:1]
            zeros = [0] * (8 - width)
            payload = pack("<19IQ", *edges, index, *starts, *zeros, *ends, *zeros, total)
            label = f"depth-{'hot' if hot else 'shuffled'}-{width}"
            plain, live = [report_for(args, label, binary, clock, stdin=payload) for clock in (False, True)]
            if plain["instructions"] != count or plain["rep_bytes"] or live["rep_bytes"]:
                raise ValueError(f"{label}: expected {count} instructions and no REP bytes")
            for field in ("instructions", "locality", "activity", "rep_locality"):
                if plain[field] != live[field]:
                    raise ValueError(f"{label}: live page changed {field}")
            loc, activity = plain["locality"], plain["activity"]
            # The first sample falls in setup and all others in the loop.
            hops = activity["blocks"] - 1
            got = (loc["serial_pairs"], loc["serial_far"], loc["parallel_pairs"], loc["parallel_far"])
            expected = (hops, hops, 0, 0) if width == 1 else (0, 0, hops, hops)
            if hops < 100 or got != expected or (width > 1 and activity["bounded_hops"]):
                raise ValueError(f"{label}: expected {expected}, got {loc} and {activity}")
            delays[hot, width] = activity["load_delay_x4"]

    if not delays[False, 1] > delays[False, 2] > delays[False, 4] > delays[False, 8]:
        raise ValueError(f"missing delay for dependent steps within each lane: {delays}")
    for width in widths[:-1]:
        if 2 * delays[True, width] >= delays[False, width]:
            raise ValueError(f"repeated hot pair charged like a full ring: {delays}")
