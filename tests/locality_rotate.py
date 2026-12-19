"""Check rotate throughput separately from the latency of a carried register."""
from pathlib import Path


def check_rotate_controls(args, root, assemble, check_modes, sample_targets):
    rounds = (1 << 16) - 1
    seeds = (1, 3, 5, 7)

    def run(bits, op, lanes, rotates=8):
        name = f"rotate-{bits}-{op}-{lanes}-{rotates}"
        setup = [f"mov ${seed}, %r{i+8}d" for i, seed in enumerate(seeds)]
        setup += ["xor %eax, %eax", f"mov ${rounds}, %ecx", "jmp again"]
        shifts = [0] * len(seeds)
        body = []
        for i in range(rotates):
            lane = i % lanes
            reg = f"%r{lane+8}" + {16: "w", 32: "d", 64: ""}[bits]
            opcode = ("rol", "ror")[i % 2] if op == "mixed" else op
            shifts[lane] += 7 if opcode == "rol" else -7
            source = f"{reg}, " if opcode == "rorx" else ""
            body.append(f"{opcode} $7, {source}{reg}")
        # Keep the short loops at twelve instructions on both sides of the issue boundary.
        adds = max(0, 8 - rotates)
        body += ["add $19, %eax"] * adds + ["nop", "nop", "dec %ecx", "jnz again"]
        finish = [f"xor ${19 * adds * rounds}, %eax"]
        for i, seed in enumerate(seeds):
            n = shifts[i] * rounds % bits
            value = ((seed << n) | (seed >> (bits - n))) % (1 << bits)
            finish += [f"movabs ${value}, %rdi", f"xor %r{i+8}, %rdi", "or %rdi, %rax"]
        finish += ["setne %dil", "movzbl %dil, %edi", "mov $60, %eax", "syscall"]
        source = "\n".join([".text", ".global _start", "_start:", *setup, "again:", *body, *finish, ""])
        width = len(body)
        end = len(setup) + rounds * width
        count = end + len(finish)
        targets = [n for n, _ in sample_targets(count)]
        offsets = [(n - len(setup)) % width for n in targets[1:]]
        if set(offsets) != set(range(width)) or not all(len(setup) <= n < end - width for n in targets[1:]):
            raise ValueError(f"{name}: unexpected sample positions")

        # The longest chain and the shared rotate unit can overlap. A
        # partial register write cannot use this throughput shortcut.
        longest = max((rotates + lanes - 1) // lanes, adds)
        issue = 2 * rotates if bits != 16 else 0
        extra = max(width, 4 * longest, issue) - width
        pressure = (128 + len(setup) // 2) // len(setup)
        pressure += len(offsets) * ((128 * (1 + extra) + width // 2) // width)
        # The full-width accumulator and iteration counter share the
        # same issue floor. The entry has already paid for one slot.
        if bits != 16:
            pressure += len(offsets) * (88 - (128 + width // 2) // width)
        residual = sum(min(127, max(0, extra - 127 * (off // 4))) for off in offsets)
        expected = dict(excess_x4=residual, pressure_x128=pressure,
                        divides=0, addresses=0, indirect=0, load_delay_x4=0)
        binary = assemble(root, name, source)
        actual = check_modes(args, name, binary, count)["activity"]
        if any(actual[k] != v for k, v in expected.items()):
            raise ValueError(f"{name}: expected {expected}, got {actual}")

    flags = [line.split() for line in Path("/proc/cpuinfo").read_text().splitlines() if line.startswith("flags")]
    ops = ["rol", "ror"]
    if flags and all("bmi2" in f for f in flags):
        ops.append("rorx")
    for bits in (32, 64):
        for op in ops:
            for lanes in (4, 2, 1):
                run(bits, op, lanes)
        for rotates in (5, 6, 7, 8):
            run(bits, "mixed", 4, rotates)
    run(16, "rol", 4)
    # At 128 quarter cycles, offsets 4 through 7 must each report the
    # one remaining unit. Every hit still sees the whole pressure.
    for rotates in (131, 132):
        run(64, "ror", 4, rotates)
