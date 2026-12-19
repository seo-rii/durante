"""Check independent and carried FP operations against the ordinary activity clock."""
from pathlib import Path


def check_fp_controls(args, root, assemble, check_modes, sample_targets):
    rounds = 1 << 14
    flags = [line.split() for line in Path("/proc/cpuinfo").read_text().splitlines() if line.startswith("flags")]
    prefixes = ("", "v") if flags and all("avx" in f for f in flags) else ("",)

    def run(prefix, op, suffix, path, width=12):
        name = f"fp-{prefix}{op}{suffix}-{path}-{width}"
        double = suffix.endswith("d")
        # All lanes start at 1. The addend is normal but below half an
        # ulp there. Every step rounds back to 1 in the default mode.
        one = 0x3ff0000000000000 if double else 0x3f8000003f800000
        bias = 0x3c30000000000000 if double else 0x3080000030800000
        setup = []
        for bits, dst in ((one, "%xmm4"), (bias, "%xmm5")):
            setup += [f"movabs ${bits}, %rax", f"movq %rax, {dst}", f"punpcklqdq {dst}, {dst}"]
        setup += [f"movaps %xmm4, %xmm{i}" for i in range(4)]
        setup += [f"mov ${rounds}, %ecx", "jmp again"]
        ops = []
        for i in range(4):
            reg = f"%xmm{i if path == 'four' else 0}"
            source = reg if op == "sqrt" and path != "fresh" else "%xmm4"
            # Packed square root is unary even in the VEX encoding.
            merge = f"{reg}, " if prefix and (op != "sqrt" or suffix.startswith("s")) else ""
            ops += [f"{prefix}{op}{suffix} {source}, {merge}{reg}",
                    f"{prefix}add{suffix} %xmm5, {reg}, {reg}" if prefix else f"add{suffix} %xmm5, {reg}"]
        body = ops + ["nop"] * (width - len(ops) - 2) + ["dec %ecx", "jnz again"]
        finish = [f"pcmpeqd %xmm4, %xmm{i}" for i in range(4)]
        finish += [f"pand %xmm{i}, %xmm0" for i in range(1, 4)]
        finish += ["pmovmskb %xmm0, %eax", "cmp $65535, %eax", "setne %dil", "movzbl %dil, %edi",
                   "mov $60, %eax", "syscall"]
        source = "\n".join([".text", ".global _start", "_start:", *setup, "again:", *body, *finish, ""])
        end = len(setup) + rounds * width
        count = end + len(finish)
        targets = [n for n, _ in sample_targets(count)]
        offsets = [(n - len(setup)) % width for n in targets[1:]]
        if (len(body) != width or targets[0] != 0 or set(offsets) != set(range(width))
                or not all(len(setup) <= n < end - width for n in targets[1:])):
            raise ValueError(f"{name}: unexpected sample positions")

        # The four operations share a unit, but only results carried
        # around the loop incur another full dependency latency.
        latency, interval = {"mul": (3, 0), "div": (13, 5) if double else (10, 4),
                             "sqrt": (20, 9) if double else (14, 5)}[op]
        links = {"serial": 4, "four": 1, "fresh": 0}[path]
        cycles = max(links * (latency + 3), 4 * interval)
        extra = max(0, 4 * cycles - width)
        # A sample at offset 4 enters the second group of up to
        # 127 quarter cycles. Pressure uses the full cost at every hit.
        residual = sum(min(127, max(0, extra - 127 * (off // 4))) for off in offsets)
        pressure = (128 + len(setup) // 2) // len(setup)
        pressure += len(offsets) * min(2048, (128 * (1 + extra) + width // 2) // width)
        expected = dict(blocks=len(targets), excess_x4=residual, pressure_x128=pressure,
                        divides=0, addresses=0, indirect=0, load_delay_x4=0)
        binary = assemble(root, name, source)
        actual = check_modes(args, name, binary, count)["activity"]
        if any(actual[k] != v for k, v in expected.items()):
            raise ValueError(f"{name}: expected {expected}, got {actual}")

    for prefix in prefixes:
        for suffix in ("ss", "sd", "ps", "pd"):
            for op in ("mul", "div", "sqrt"):
                for path in ("serial", "four"):
                    run(prefix, op, suffix, path)
        # Reusing a destination with fresh operands carries no result.
        # Four square roots still need 36 cycles. Test excess 127 and 128.
        for width in (17, 16):
            run(prefix, "sqrt", "pd", "fresh", width)

    check_fp_feedback(args, root, assemble, check_modes, "v" in prefixes)


def check_fp_feedback(args, root, assemble, check_modes, avx):
    """Both streams compute one. Only one reuses the previous result."""
    outer = 1 << 17

    def measure(path, link, *, mode="open", trips=4):
        name = f"fp-round-{path}-{link}-{trips}-{mode}"
        setup = ["mov $1, %r8d", "mov $1, %r9d", "cvtsi2sd %r8d, %xmm4",
                 "movabs $0x3fe0000000000000, %rax", "movq %rax, %xmm3",
                 "mov $" + str(outer) + ", %esi", "jmp again"]
        feed = "%r8" if link == "carry" else "%r9"
        start = [f"lea ({feed}), %edx"]
        if path == "leaf":
            start += ["pxor %xmm0, %xmm0", "cvtsi2sd %edx, %xmm0", "call root"]
            proc = ["pxor %xmm1, %xmm1", "ucomisd %xmm0, %xmm1", "ja fail",
                    "jmp compute", "compute:", "sqrtsd %xmm0, %xmm0", "ret"]
            if mode == "lane":
                proc[-2] = "vsqrtsd %xmm4, %xmm0, %xmm0"
            elif mode == "dead":
                proc[-1:-1] = ["movapd %xmm4, %xmm0"]
            inner = []
            work = len(start) + len(proc) - 1
        else:
            start += ["pxor %xmm2, %xmm2", "movapd %xmm4, %xmm0",
                      "cvtsi2sd %edx, %xmm2", "mov $" + str(trips) + ", %ecx"]
            if path == "jump":
                start += ["jmp loop"]
            inner = ["loop:", "movapd %xmm2, %xmm1", "divsd %xmm0, %xmm1", "addsd %xmm1, %xmm0",
                     "mulsd %xmm3, %xmm0", "dec %ecx", "jnz loop"]
            if mode == "dead":
                inner[-2:-2] = ["movapd %xmm4, %xmm0"]
            work = len(start) + trips * (len(inner) - 1)
            proc = []
        tail = ["cvttsd2si %xmm0, %r8d"]
        if mode == "test":
            # TEST reads the result but clears CF unconditionally.
            tail += ["test %r8d, %r8d", "mov $1, %r8d", "adc $0, %r8d"]
        elif mode == "cancel":
            tail += ["cmp %r9d, %r9d", "sbb %r8d, %r8d", "add $1, %r8d"]
        elif mode == "carry":
            # CMP sets CF, which INC preserves and ADC consumes.
            tail += ["cmp $2, %r8d", "mov $0, %r8d", "inc %edi", "adc $0, %r8d"]
        elif mode in ("long", "short"):
            arg = "%r8d" if mode == "long" else "%r9d"
            tail += [f"mov {arg}, %eax"] + ["imul $1, %eax, %eax"] * 6
        else:
            tail += ["imul $1, %r8d, %eax", "mov %eax, %r8d", "lfence" if mode == "stop" else "nop"]
        tail += ["dec %esi", "jnz again"]
        finish = ["cmp $1, %r8d", "jne fail", "xor %edi, %edi", "mov $60, %eax", "syscall"]
        text = "\n".join([".text", ".global _start", "_start:", *setup, "again:", *start, *inner, *tail,
                          *finish, "fail:", "ud2", "root:", *proc, ""])
        binary = assemble(root, name, text)
        count = len(setup) + outer * (work + len(tail)) + len(finish)
        activity = check_modes(args, name, binary, count)["activity"]
        if activity["divides"] or activity["overlapped_divides"]:
            raise ValueError(f"{name}: integer divider counter changed")
        return activity["excess_x4"], activity["pressure_x128"]

    for path in ("leaf", "jump", "embedded"):
        fresh, carry = [measure(path, link) for link in ("reset", "carry")]
        if not all(large > small for small, large in zip(fresh, carry, strict=True)):
            raise ValueError(f"{path}: missing floating-point dependency: {fresh}, {carry}")
        # LFENCE interrupts the register-only path. With no positive
        # evidence both streams must revert to the same body cost.
        for mode in ("stop", "dead", "test", "cancel"):
            if measure(path, "reset", mode=mode) != measure(path, "carry", mode=mode):
                raise ValueError(f"{path}: spurious dependency through {mode}")
    if avx and measure("leaf", "reset", mode="lane") != measure("leaf", "carry", mode="lane"):
        raise ValueError("used a preserved high lane as an input to a scalar result")
    if measure("leaf", "carry", mode="carry")[0] <= measure("leaf", "reset", mode="carry")[0]:
        raise ValueError("lost a dependency through the carry flag")
    if measure("leaf", "carry", mode="long") != measure("leaf", "carry", mode="short"):
        raise ValueError("an independent multiply chain extended the recurrence")
    if measure("embedded", "reset", trips=1) != measure("embedded", "carry", trips=1):
        raise ValueError("a single pass did not reach the backedge")
