"""Check recurrence costs on sampled self-edges and loop exits."""


def check_carried_reads(args, root, assemble, check_modes, sample_positions):
    rounds = 1 << 14
    load = "mov (%rsp), %eax"
    multiply = "imul $3, %ebx, %ebx"

    def pressure(cost, width):
        return min(2048, (128 * cost + width // 2) // width)

    def check(name, edges, body, width=9, cycles=3, *, carried=False, reads=1):
        # The reset jump ensures that even a one-visit head is a separate
        # block. Every load reads the same zero, including the stack chain.
        label = "carried-" + name
        visits = edges + 1
        code = "\n    ".join(body + ["nop"] * (width - len(body) - 2))
        binary = assemble(root, label, f"""
    .text
    .global _start
_start:
    pushq $0
    mov %rsp, %r9
    xor %eax, %eax
    mov $1, %ebx
    pxor %xmm0, %xmm0
    mov ${rounds}, %r8d
    jmp reset
reset:
    mov ${visits}, %ecx
    jmp head
head:
    {code}
    dec %ecx
    jnz head
    dec %r8d
    jnz reset
    mov %eax, %edi
    mov $60, %eax
    syscall
""")
        period = 2 + visits * width + 2
        end = 7 + rounds * period
        report = check_modes(args, label, binary, end + 3)
        sample = report["activity"]
        # Price the whole block once, including its entry and reads.
        extra = min(127, 4 * cycles - width)
        total = residual = pairs = changes = addresses = divides = serial = 0
        previous = {}
        observed = set()
        for target in sample_positions(end + 3):
            if target < 7 or target >= end:
                total += pressure(1, 7 if target < 7 else 3)
                continue
            outer, pos = divmod(target - 7, period)
            if pos < 2:
                total += pressure(1, 2)
                continue
            visit, offset = divmod(pos - 2, width)
            head = visit < visits
            taken = visit < edges if head else outer + 1 < rounds
            if head in previous:
                pairs += 1
                changes += previous[head] != taken
            previous[head] = taken
            if not head:
                total += pressure(1, 2)
                continue
            observed.add((taken, offset < 4))
            cost = extra if taken or not carried else 0
            total += pressure(1 + 2 * reads + cost, width)
            if offset < 4:
                residual += cost
            addresses += name == "address"
            divides += name == "divide" and offset < 8
            serial += name == "chain" and taken
        if carried and len(observed) != (4 if edges else 2):
            raise ValueError(f"{label}: incomplete edge and residual window coverage {observed}")
        expected = dict(pressure_x128=total, excess_x4=residual, branch_pairs=pairs,
                        changes=changes, addresses=addresses, divides=divides)
        if any(sample[k] != value for k, value in expected.items()):
            raise ValueError(f"{label}: expected {expected}, got {sample}")
        if report["locality"]["serial_pairs"] != serial:
            raise ValueError(f"{label}: expected {serial} serial pairs, got {report['locality']}")

    # These costs still apply on exits. R9 and RSP hold the same address.
    check("address", 0, ["mov (%r9), %eax", multiply])
    check("store", 0, [load, "mov %eax, (%rsp)", multiply])
    check("materialized", 0, [load, "test %eax, %eax", "sete %dl", "movzbl %dl, %edx", multiply])
    check("two", 0, [load, "mov (%rsp), %edx", multiply], reads=2)
    check("divide", 0, [load, "xor %edx, %edx", "div %ebx"], cycles=5)
    check("wide", 0, [load, multiply, multiply], 12, 6)
    # The stack-based chain has a four-cycle load plus one move cycle.
    # Only completed hops add serial pairs, even on the same address.
    check("chain", 1, ["mov (%rsp,%rax,8), %rax", multiply], cycles=5)

    # At width nine, round(6*128/9) - round(3*128/9) is 42, while
    # rounding the difference separately gives 43. Exercise both outcomes.
    for edges in (0, 1, 7):
        check(str(edges), edges, [load, multiply], carried=True)
    # Clearing the index hides the address at entry. Here the multiply
    # itself consumes the read and carries its result to the next visit.
    check("computed", 1, ["xor %edx, %edx", "imul (%r9,%rdx,4), %ebx", "mov %ebx, %eax"],
          carried=True)
    check("narrow", 1, [load, multiply, multiply], 11, 6, carried=True)
    # Three dependent square roots saturate both the seven-bit excess
    # and per-sample pressure. Only the entry and read survive an exit.
    check("capped", 1, [load] + ["sqrtss %xmm0, %xmm0"] * 3, 6, 3 * 14, carried=True)
