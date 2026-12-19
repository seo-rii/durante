"""Check split stores and the number of independent address dependencies."""
from pathlib import Path


def check_memory_controls(args, root, assemble, check_modes, sample_targets):
    rounds = 1 << 16

    def run(name, setup, ops, check, width=12):
        # Separate the setup block from the first iteration. Keep every
        # treatment the same width, including negative controls.
        name = "memory-" + name
        setup = [*setup, f"mov ${rounds}, %ecx", "jmp again"]
        body = ops + ["nop"] * (width - len(ops) - 2) + ["dec %ecx", "jnz again"]
        finish = [*check, "setne %dil", "movzbl %dil, %edi", "mov $60, %eax", "syscall"]
        end = len(setup) + width * rounds
        count = end + len(finish)
        targets = [n for n, _ in sample_targets(count)]
        if len(body) != width or not all(len(setup) <= n < end - width for n in targets[1:]):
            raise ValueError(f"{name}: unexpected sample positions")
        source = "\n".join([".text", ".global _start", "_start:", *setup, "again:", *body, *finish,
                            ".data", ".balign 64", "area: .zero 64", "slot: .quad node",
                            "node: .quad node, node, node, node", ""])
        binary = assemble(root, name, source)
        return check_modes(args, name, binary, count)["activity"], len(targets) - 1

    flags = [line.split() for line in Path("/proc/cpuinfo").read_text().splitlines() if line.startswith("flags")]
    # The two sign bits tell us which words the stores actually reached.
    # Keep both the stack and the array away from a cache-line boundary.
    setup = ["and $-64, %rsp", "sub $64, %rsp", "lea area(%rip), %rdi", "mov %rdi, %rbx",
             "pcmpeqd %xmm0, %xmm0", "pxor %xmm7, %xmm7"]
    for kind, base in (("stack", "%rsp"), ("array", "%rdi")):
        init = [*setup, f"movapd %xmm7, 16({base})", f"movapd %xmm7, 32({base})"]
        low, high = f"movsd %xmm0, 16({base})", f"movhpd %xmm0, 24({base})"
        read = f"movapd 16({base}), %xmm1"
        cases = [
            ("split", [low, high, read], 3, 1, True),
            ("separate", [low, high, f"movapd 32({base}), %xmm1"], 0, 1, False),
            ("whole", [f"movapd %xmm0, 16({base})", read], 3, 1, False),
        ]
        if kind == "array":
            cases += [
                ("reversed", [high, low, read], 3, 1, True),
                ("packed-single", ["movlps %xmm0, 16(%rdi)", "movhps %xmm0, 24(%rdi)", read], 3, 1, True),
                ("fenced", [low, high, "mfence", read], 3, 1, False),
                ("twice", [low, high, read, read], 3, 2, True),
                ("same-half", [low, low, read], 1, 1, False),
                ("one-word", [low, high, "movsd 16(%rdi), %xmm1"], 1, 1, False),
                ("opaque", [low, high, "movsd %xmm0, (%rbx)", read], 3, 1, False),
                ("clobbered", [low, "mov %rbx, %rdi", high, read], 3, 1, False),
            ]
            if flags and all("avx" in f for f in flags):
                for suffix in ("ps", "pd"):
                    ops = [f"vmovl{suffix} %xmm0, 16(%rdi)", f"vmovh{suffix} %xmm0, 24(%rdi)",
                           "vmovapd 16(%rdi), %xmm1"]
                    cases.append((f"avx-{suffix}", ops, 3, 1, True))
            for scale in (1, 2):
                ops = ["xor %esi, %esi", "movsd %xmm0, 16(%rdi,%rsi)",
                       f"movhpd %xmm0, 24(%rdi,%rsi,{scale})", "movapd 16(%rdi,%rsi), %xmm1"]
                cases.append((f"scale-{scale}", ops, 3, 1, scale == 1))
            # Count through ordinary instructions to the older store.
            for distance in (16, 17):
                ops = [low, high, *(["nop"] * (distance - 2)), read]
                cases.append((f"window-{distance}", ops, 3, 1, distance == 16))
        for label, ops, mask, reads, split in cases:
            width = 20 if len(ops) > 10 else 12
            name = f"{kind}-{label}"
            check = ["movmskpd %xmm1, %eax", f"cmp ${mask}, %eax"]
            activity, hits = run(name, init, ops, check, width=width)
            # Base pressure pays for entry and reads. A vector spanning
            # both stores waits once, even when loaded twice.
            cost = (128 * (1 + 2 * reads) + width // 2) // width
            if split:
                cost += (128 * 4 * 20 + width // 2) // width
            setup_width = len(init) + 2
            expected = (128 + setup_width // 2) // setup_width + hits * cost
            if activity["pressure_x128"] != expected:
                raise ValueError(f"{name}: expected pressure {expected}, got {activity}")

    # All four words point back to the same node. The register supplying
    # the base can be shared, reloaded or supplied by an earlier lookup.
    init = ["lea slot(%rip), %rdi", "lea node(%rip), %rdx"]
    load = "mov (%rdi), %rax"
    siblings = [f"mov {8 * i}(%rax), %r{8 + i}" for i in range(4)]
    for name, ops, units in [
        ("two", [load, *siblings[:2]], 1),
        ("four", [load, *siblings], 1),
        ("global", ["mov slot(%rip), %rax", *siblings], 1),
        ("fence", [load, siblings[0], "lfence", siblings[1]], 2),
        ("update", [load, siblings[0], "addq $0, 8(%rax)", siblings[1]], 3),
        ("fresh", [load, *siblings[:2], load, *siblings[2:]], 2),
        ("chain", [load, "mov (%rax), %rax", "mov (%rax), %rax", siblings[0]], 3),
    ]:
        check = ["xor %edi, %edi"]
        for i, op in enumerate(siblings):
            if op in ops:
                check.extend([f"xor %rdx, %r{8 + i}", f"or %r{8 + i}, %rdi"])
        activity, hits = run(name, init, ops, check)
        if activity["indirect"] != units * hits:
            raise ValueError(f"{name}: expected {units * hits} indirect, got {activity}")

    # Every case reads the same two words. The index can come from
    # block entry or depend on the first word, even after masking it.
    for name, middle, index, units in [
        ("entry-index", [], "%rsi", 1),
        ("masked-index", ["and $3, %r8d"], "%r8", 2),
        ("partial-index", ["mov $0, %r8b", "and $3, %r8d"], "%r8", 2),
    ]:
        ops = [load, siblings[0], *middle, f"mov 8(%rax,{index},8), %r9"]
        activity, hits = run(name, [*init, "xor %esi, %esi"], ops, ["cmp %rdx, %r9"])
        if activity["indirect"] != units * hits:
            raise ValueError(f"{name}: expected {units * hits} indirect, got {activity}")
