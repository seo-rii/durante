"""Check CMOV's input address, carried result and independent issue work."""


def check_select_controls(args, root, assemble, report_for):
    rounds = 1 << 17

    def exercise(name, setup, loop, finish, data=()):
        source = "\n".join([
            ".text", ".global _start", "_start:", *setup, "again:", *loop, *finish,
            "failed:", "ud2", *data, "",
        ])
        binary = assemble(root, name, source)
        plain, live = [report_for(args, name, binary, clock) for clock in (False, True)]
        count = len(setup) + rounds * len(loop) + len(finish)
        if plain["instructions"] != count or plain["rep_bytes"] or live["rep_bytes"]:
            raise ValueError(f"{name}: expected {count} instructions and no REP bytes")
        for key in ("instructions", "activity", "locality", "rep_locality"):
            if plain[key] != live[key]:
                raise ValueError(f"{name}: live page changed {key}")
        return plain["activity"]

    for lines in (64, rounds):
        # The low bits of 5*x+1 permute each power-of-two range. Access
        # one 64-bit word per line. The small range fits in one page.
        mask = lines - 1
        expected = rounds * 4 * mask
        delays = {}
        for kind, index in (("retained", "%r11"), ("overwritten", "%r10")):
            name = f"select-index-{kind}-{lines}"
            setup = ["lea table(%rip), %r8", "xor %edx, %edx", "xor %eax, %eax", "xor %edi, %edi",
                     "mov $1, %esi", f"mov ${rounds}, %ecx", "jmp again"]
            # Both copies name exactly the same element. The compare
            # always sees zero, so CMOV always replaces R10 with one.
            # Neither the entry nor the exit value can stand in for R10.
            loop = [
                "imul $5, %edx, %edx", "inc %edx", "mov %edx, %r10d",
                f"and ${mask}, %r10d", "shl $3, %r10", "mov %r10, %r11", "add %r11, %rax",
                f"cmp %rsi, (%r8,{index},8)", "cmovne %rsi, %r10", "add %r10, %rdi",
                "dec %ecx", "jnz again",
            ]
            finish = [
                f"mov ${expected}, %rdx", "cmp %rdx, %rax", "jne failed",
                f"cmp ${rounds}, %rdi", "jne failed", "xor %edi, %edi", "mov $60, %eax", "syscall",
            ]
            data = [".bss", ".balign 4096", f"table: .skip {64 * lines}"]
            delays[kind] = exercise(name, setup, loop, finish, data)["load_delay_x4"]
        if delays["retained"] != delays["overwritten"] or (delays["retained"] > 0) != (lines == rounds):
            raise ValueError(f"select-index-{lines}: wrong delay for matched reads {delays}")

    # The unsigned clamp hits the upper bound after 18 steps and
    # wraps to the lower bound on step 19. Each copy feeds the next LEA.
    setup = ["mov $-309, %rax", "mov $-309, %rdi", "mov $-5, %rsi", f"mov ${rounds}, %ecx",
             *(f"xor %r{i}d, %r{i}d" for i in range(8, 12)), "jmp again"]
    chain = ["lea 17(%rax), %rdx", "cmp %rsi, %rdx", "cmova %rsi, %rdx",
             "cmp %rdi, %rdx", "cmovb %rdi, %rdx"]
    last = min(-5, -309 + 17 * (rounds % 19))
    curves = {}
    for op, copy in (("mov", "mov %rdx, %rax"), ("lea", "lea (%rdx), %rax")):
        curve = []
        for n in (0, 8, 12):
            work = [f"add ${i + 1}, %r{8 + i % 4}" for i in range(n)]
            loop = [*chain, copy, *work, "dec %ecx", "jnz again"]
            finish = [f"cmp ${last}, %rax", "jne failed"]
            for lane in range(4):
                expected = rounds * sum(range(lane + 1, n + 1, 4))
                finish.extend([f"cmp ${expected}, %r{8 + lane}", "jne failed"])
            finish.extend(["xor %edi, %edi", "mov $60, %eax", "syscall"])
            activity = exercise(f"select-copy-{op}-{n}", setup, loop, finish)

            # Pressure includes one entry and the unfilled slots of the
            # five-cycle chain. Remove these to isolate issue pressure
            # per instruction sample as the loop grows.
            # The first sample falls in setup and all others in the loop.
            gap = max(0, 4 * len(chain) - len(loop))
            base = (128 * (1 + gap) + len(loop) // 2) // len(loop)
            first = (128 + len(setup) // 2) // len(setup)
            samples = activity["blocks"] - 1
            if samples <= 0:
                raise ValueError(f"select-copy-{op}-{n}: no loop samples")
            issue = (activity["pressure_x128"] - first + samples // 2) // samples - base
            curve.append((activity["excess_x4"], issue, samples))
        curves[op] = curve
    excess, pressure, samples = zip(*curves["mov"])
    if not (excess[0] > excess[1] > excess[2] == 0 and 0 < pressure[0] <= pressure[1] <= pressure[2]
            and samples[0] < samples[1] < samples[2]):
        raise ValueError(f"select-copy: wrong recurrence or issue pressure {curves}")
    if curves["mov"] != curves["lea"]:
        raise ValueError(f"select-copy: unequal full-register transfers {curves}")
