#!/usr/bin/env python3
"""Check locality and activity samples against exact work and live counts."""
import argparse
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile

from live_work_client import PAGE, compare_page

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from collect import collect

ROUNDS = 1 << 22
ENGINE = ["-quiet", "-follow_children", "-disable_traces", "-vm_size", "32M", "-vmheap_size", "32M"]


def assemble(root, name, source):
    exe = root / name
    subprocess.run(["cc", "-static", "-nostdlib", "-no-pie", "-x", "assembler", "-", "-o", exe],
                   input=source.encode(), check=True, timeout=30)
    return exe


def fixture(root, cycle, start, *, lanes=1, unroll=1, padding=0, prefix=None):
    # Every table entry holds an index. RCX is both the serial chain
    # register and the register the fast path must spill and restore.
    table = dict(zip(cycle, cycle[1:] + cycle[:1]))
    slots = [table.get(i, 0) for i in range(max(cycle) + 1)]
    body = [prefix] if prefix else []
    body.extend(["mov (%rbx,%rcx,8), %ecx"] * unroll)
    if lanes == 2:
        body.append("mov (%rbx,%r11,8), %r11d")
    body.extend(["nop"] * padding + ["dec %edx", "jnz again"])
    last = cycle[(start + ROUNDS * unroll) % len(cycle)]
    source = "\n".join([".text", ".global _start", "_start:",
                         "lea table(%rip), %rbx", f"mov ${cycle[start]}, %ecx",
                         f"mov ${cycle[start]}, %r11d", f"mov ${ROUNDS}, %edx", "again:",
                         *body, f"cmp ${last}, %ecx", "setne %dil", "movzbl %dil,%edi",
                         "mov $60,%eax", "syscall", ".section .rodata", ".balign 64", "table:",
                         ".quad " + ",".join(map(str, slots)), ""])
    return assemble(root, "cycle", source), 9 + len(body) * ROUNDS


def emulated_fixture(root):
    # XGETBV writes EDX even when its emulation contains only an app NOP.
    # Neither the entry value nor the value after the previous iteration
    # can stand for the first index. The loop is ineligible for sampling.
    return assemble(root, "emulated", """
    .text
    .global _start
_start:
    lea table(%rip), %rsi
    mov $1024, %edx
    mov $65536, %r8d
again:
    xor %ecx, %ecx
    xgetbv
    mov (%rsi,%rdx,8), %edx
    mov (%rsi,%rdx,8), %edx
    dec %r8d
    jnz again
    cmp $1024, %edx
    setne %dil
    movzbl %dil, %edi
    mov $60, %eax
    syscall
    .section .rodata
table:
    .quad 1024
    .zero 8184
    .quad 1024
    """)


def report_for(args, name, binary, live, *, profile=False, latency=False, rep=True):
    with tempfile.TemporaryDirectory() as tmp:
        records = Path(tmp) / "records"
        records.mkdir()
        page = Path(tmp) / "page"
        cmd = [args.drrun, *ENGINE, "-c", args.client, "-outdir", records]
        if rep:
            cmd.append("-rep_bytes")
        if profile:
            cmd.extend(["-cpuid_profile", "x86-64-v2"])
        if latency:
            cmd.append("-latency_bound")
        if live:
            page.write_bytes(bytes(PAGE.size))
            cmd.extend(["-live_work_v1", page, "-live_work_require_eligible"])
        with subprocess.Popen([*cmd, "--", binary], stdout=subprocess.PIPE, start_new_session=True) as child:
            try:
                stdout, _ = child.communicate(timeout=60)
            except subprocess.TimeoutExpired:
                os.killpg(child.pid, signal.SIGKILL)
                raise
            if child.returncode or stdout:
                raise ValueError(f"{name}: wrong output or exit {child.returncode}")
            report = (compare_page(name, page, records, child.pid) if live
                      else collect(records, child.pid))
        if not report.get("valid") or not report["complete"] or report["quality"] != "uninterrupted":
            raise ValueError(f"{name}: unusable records {report.get('reason')}")
        if getattr(args, "collector_bin", None):
            rust = subprocess.check_output([args.collector_bin, "collect", "--dir", records,
                                            "--root-pid", str(child.pid)], timeout=10)
            if json.loads(rust) != report:
                raise ValueError(f"{name}: Rust and Python observations differ")
        return report


def sample_positions(instructions):
    # All of the single-thread assembly fixtures use blocks shorter
    # than one gap. Their targets therefore depend only on exact work.
    target, state = 0, 1
    while target < instructions:
        yield target
        if not target:
            target = 4096
            continue
        state ^= (state << 13) & 0xffffffff
        state ^= state >> 17
        state ^= (state << 5) & 0xffffffff
        target += 3584 + (state >> 22)


def check_modes(args, name, binary, instructions, *, profile=False):
    plain, live = [report_for(args, name, binary, clock, profile=profile) for clock in (False, True)]
    for field in ("instructions", "locality", "activity", "rep_locality"):
        if plain[field] != live[field]:
            raise ValueError(f"{name}: live page changed {field}: {plain[field]} vs {live[field]}")
    if plain["instructions"] != instructions:
        raise ValueError(f"{name}: {plain['instructions']} instructions, expected {instructions}")
    expected = sum(1 for _ in sample_positions(instructions))
    if plain["activity"]["version"] != 1 or plain["activity"]["blocks"] != expected:
        raise ValueError(f"{name}: expected {expected} samples, got {plain['activity']['blocks']}")
    return plain


def check_rep_motion(args, root):
    # 32-bit addresses ignore the high halves. A zero-count operation
    # does not move either span. STOS ignores the source of the last copy.
    name = "rep-motion"
    binary = assemble(root, name, """
    .text
    .global _start
_start:
    cld
    movabs $source+0x100000000, %rsi
    movabs $target+0x200000000, %rdi
    mov $16, %ecx
    addr32 rep movsb
    lea source(%rip), %rsi
    lea target(%rip), %rdi
    mov $16, %ecx
    rep movsb
    xor %ecx, %ecx
    xor %esi, %esi
    rep movsb
    lea source+1048576(%rip), %rsi
    lea target(%rip), %rdi
    mov $3, %ecx
    rep movsq
    lea source+16777216(%rip), %rsi
    lea target(%rip), %rdi
    mov $7, %ecx
    rep movsb
    lea target(%rip), %rdi
    mov $8, %ecx
    mov $1, %eax
    rep stosw
    lea target+16777216(%rip), %rdi
    mov $2, %ecx
    rep stosq
    xor %edi, %edi
    mov $60, %eax
    syscall
    .bss
source: .skip 16777280
target: .skip 16777280
""")
    result = check_modes(args, name, binary, 30)
    expected = dict(version=1, movs_wide_bytes=31, movs_stream_bytes=7,
                    stos_wide_bytes=16, stos_stream_bytes=16)
    if result["rep_locality"] != expected or result["rep_bytes"] != 95:
        raise ValueError(f"wrong REP observations {result}")
    for kwargs in (dict(rep=False), dict(latency=True)):
        if "rep_locality" in report_for(args, name, binary, False, **kwargs):
            raise ValueError(f"unexpected REP observations with {kwargs}")


def check_rep_registers(args, root):
    # The raw REP callback saves only general registers. Keep different
    # live values in all 16 XMM registers, an x87 value and status flags.
    ops = [f"movdqa values+{16*i}(%rip), %xmm{i}" for i in range(16)]
    ops.extend([
        "fld1", "xor %eax, %eax", "movabs $0x123456789abcdef0, %rax",
        "lea output+8(%rip), %rdi", "mov $2, %ecx", "std", "stc", "rep stosq",
        "lea output+8(%rip), %rsi", "lea output+24(%rip), %rdi", "mov $2, %ecx",
        "rep movsq", "pushfq", "pop %r11", "cld", "and $0xcc5, %r11d",
        "cmp $0x445, %r11d", "jne failed", "test %rcx, %rcx", "jnz failed",
        "lea output-8(%rip), %rdx", "cmp %rdx, %rsi", "jne failed",
        "add $16, %rdx", "cmp %rdx, %rdi", "jne failed",
        "cmp %rax, output+16(%rip)", "jne failed", "cmp %rax, output+24(%rip)", "jne failed",
        "fistpq output(%rip)", "cmpq $1, output(%rip)", "jne failed",
    ])
    for i in range(16):
        ops.extend([f"pcmpeqb values+{16*i}(%rip), %xmm{i}", f"pmovmskb %xmm{i}, %eax",
                    "cmp $65535, %eax", "jne failed"])
    ops.extend(["xor %edi, %edi", "mov $60, %eax", "syscall"])
    constants = [f".quad {i+1}, {-i-1}" for i in range(16)]
    name = "rep-registers"
    binary = assemble(root, name, "\n".join([
        ".text", ".global _start", "_start:", *ops, "failed:", "ud2",
        ".bss", "output: .skip 32", ".section .rodata", ".balign 16", "values:", *constants, "",
    ]))
    subprocess.run([binary], check=True, timeout=10)
    sample = check_modes(args, name, binary, len(ops))
    if sample["rep_bytes"] != 32 or sample["rep_entries"] != 2:
        raise ValueError(f"{name}: wrong REP counts")


def check_register_flow(args, root):
    # A far hop through a copied index is still a dependency. Keep
    # the block length constant so even its sampling phase must match.
    read = "mov (%rbx,%rcx,8), %r10d"
    copy = "mov %r10d, %ecx"
    direct = "mov (%rbx,%rcx,8), %ecx"
    forms = {
        "direct": [direct],
        "immediate-mask": [direct, "and $2048, %ecx"],
        "copy": [read, copy],
        "copy-word": [read, "movzwl %r10w, %ecx"],
        "copy-word64": [read, "movzwq %r10w, %rcx"],
        "copy-extended": [read, "movzwl %r10w, %r10d", copy],
        "copy-byte": [read, "movzbl %r10b, %ecx"],
        "copy-high": ["mov (%rbx,%rcx,8), %eax", "and $8192, %eax", "movzbl %ah, %ecx"],
        "masked-copy": [read, "and %r8d, %r10d", copy],
        "copy-mask": [read, "mov %r10, %rcx", "and %r8, %rcx"],
        "mask-dead-copy": [read, copy, "and %edx, %r10d"],
        "self-and": [direct, "and %ecx, %ecx"],
        "negative-mask": [direct, "and $-2048, %ecx", "and $2048, %ecx"],
        "through-rax": [read, "mov %r10d, %eax", "mov %rax, %rcx"],
    }
    excluded = {
        "reset": [read, "mov $0, %ecx"],
        "zero-mask": [direct, "and $0, %ecx"],
        "disjoint-masks": [direct, "and $2048, %ecx", "and $1, %ecx"],
        "disjoint-copy": [read, "and $2048, %r10d", copy, "and $1, %ecx"],
        "discarded-byte": ["movzbl (%rbx,%rcx,8), %ecx", "and $2048, %ecx"],
        "discarded-low": [read, "movzbl %r10b, %ecx", "and $2048, %ecx"],
        "discarded-high": ["movzbl (%rbx,%rcx,8), %eax", "movzbl %ah, %ecx"],
        "masked-high": ["mov (%rbx,%rcx,8), %eax", "and $255, %eax", "movzbl %ah, %ecx"],
        "partial": [read, "mov %r10w, %cx"],
        "modified-before": ["add $0, %ecx", read, copy],
        "modified-base": [read, copy, "add $0, %rbx"],
        "modified-mask": [read, "and %r8d, %r10d", copy, "add $0, %r8d"],
        "second-read": [read, copy, "mov (%rbx), %eax"],
    }
    observed = None
    rounds = 1 << 19
    for name, sequence in {**forms, **excluded}.items():
        # Use a 256-byte hop when the index must fit in a single byte.
        stride = 32 if name in ("copy-byte", "copy-high") else 2048
        entry = stride << 8 if name == "copy-high" else stride
        body = "\n    ".join(sequence + ["nop"] * (4 - len(sequence)))
        binary = assemble(root, name, f"""
    .text
    .global _start
_start:
    lea table(%rip), %rbx
    xor %ecx, %ecx
    mov $2048, %r8d
    mov ${rounds}, %edx
    jmp again
again:
    {body}
    sub $1, %edx
    jnz again
    test %rcx, %rcx
    setne %dil
    movzbl %dil, %edi
    mov $60, %eax
    syscall
    .section .rodata
    .balign 4096
table:
    .quad {entry}
    .zero {8 * stride - 8}
    .quad 0
""")
        sample = check_modes(args, name, binary, 10 + 6 * rounds)["locality"]
        if name in forms:
            if observed is None:
                observed = sample
            if (sample != observed or sample["parallel_pairs"] or sample["serial_pairs"] < 700
                    or sample["serial_pairs"] != sample["serial_far"]):
                raise ValueError(f"{name}: lost or changed chain {sample}")
        elif sample["serial_pairs"] or sample["parallel_pairs"]:
            raise ValueError(f"{name}: unexpected chain {sample}")
    print("register flow", len(forms), "equivalent,", len(excluded), "excluded", observed)


def loop_samples(prefix, count, rounds, window):
    return sum((pos - prefix) % count < window for pos in sample_positions(prefix + count * rounds)
               if pos >= prefix)


def check_divider(args, root):
    # Register clearing by XOR, SUB or MOV produces the same dividend.
    # A partial clear does not define the entire register. Keep a real
    # dependency on the preceding remainder as a separate positive control.
    rounds = 1 << 19
    samples = {}
    for name, value, clear in (("mov", "$21", "mov $0, %edx"),
                               ("xor", "$21", "xor %edx, %edx"),
                               ("sub", "$21", "sub %rdx, %rdx"),
                               ("partial", "$21", "xor %dx, %dx"),
                               ("partial-mov", "$21", "mov $0, %dx"),
                               ("low-byte", "$21", "mov $0, %dl"),
                               ("high-byte", "$21", "mov $0, %dh"),
                               ("serial", "%edx", "xor %edx, %edx")):
        binary = assemble(root, "divide-" + name, f"""
    .text
    .global _start
_start:
    mov ${rounds}, %ecx
    mov $3, %r10d
    xor %edx, %edx
    jmp again
again:
    mov {value}, %eax
    {clear}
    div %r10d
    sub $1, %ecx
    jnz again
    cmp ${0 if name == 'serial' else 7}, %eax
    setne %dil
    movzbl %dil, %edi
    mov $60, %eax
    syscall
""")
        samples[name] = check_modes(args, name, binary, 9 + 5 * rounds)["activity"]
        # The optional latency ABI keeps its original register dependencies
        # and four-wide issue bound. Only the ordinary sampler models clearing
        # and finite divider overlap.
        legacy = report_for(args, name, binary, False, latency=True)
        cycles_x16 = 9 * 4 + rounds * (5 * 4 if clear.startswith("mov ") else 21 * 16)
        if ("locality" in legacy or "activity" in legacy
                or legacy.get("latency_bound") != {"version": 1, "cycles_x16": cycles_x16}):
            raise ValueError(f"{name}: changed latency bound {legacy.get('latency_bound')}")
    free = samples["mov"]
    # At most two overlapping operations of ten cycles. In quarter
    # cycles each independent divide has 20 units minus five for issue.
    residual = loop_samples(4, 5, rounds, 4)
    if (free != samples["xor"] or free != samples["sub"] or free["divides"] < 500
            or free["divides"] != loop_samples(4, 5, rounds, 8)
            or free["excess_x4"] != 15 * residual
            or any(samples[key]["excess_x4"] != 35 * residual
                   for key in ("partial-mov", "low-byte", "high-byte"))
            or any(samples[key]["excess_x4"] <= free["excess_x4"] for key in ("serial", "partial"))):
        raise ValueError(f"inconsistent divider pressure {samples}")
    print("divider", free["divides"], "samples,", free["excess_x4"], "independent quarter cycles")

    # Four independent DIVs contribute to the cost even though the
    # per-block observation stores a maximum of three. A 14-instruction
    # loop adds 4*20 - 14 = 66 excess quarter cycles per early sample.
    binary = assemble(root, "four-divides", f"""
    .text
    .global _start
_start:
    mov ${rounds}, %ecx
    mov $3, %r10d
    jmp again
again:
    .rept 4
    mov $21, %eax
    xor %edx, %edx
    div %r10d
    .endr
    sub $1, %ecx
    jnz again
    cmp $7, %eax
    setne %dil
    movzbl %dil, %edi
    mov $60, %eax
    syscall
""")
    four = check_modes(args, "four-divides", binary, 8 + 14 * rounds)["activity"]
    loops = loop_samples(3, 14, rounds, 14)
    if (not four["blocks"] - 2 <= loops <= four["blocks"] or loops < 1000
            or four["divides"] != 3 * loop_samples(3, 14, rounds, 8)
            or four["excess_x4"] != loop_samples(3, 14, rounds, 4) * 66
            or not 0 <= four["pressure_x128"] - loops * 613 <= 128 * (four["blocks"] - loops)):
        raise ValueError(f"divider count capped before computing cost {four}")


def check_divider_lanes(args, root):
    # The dividend and result are identical throughout. Reading a freshly
    # defined byte or word does not consume any other part of the previous
    # remainder. An overlapping read can still need the old bits.
    rounds = 1 << 18
    variants = {
        "separate": ("setz %r11b", "movzbl %r11b, %edx"),
        "low": ("setz %dl", "movzbl %dl, %edx"),
        "high": ("setz %dh", "movzbl %dh, %edx"),
        "word": ("mov $0, %dx", "movzwl %dx, %edx"),
        "xor-low": ("xor %dl, %dl", "movzbl %dl, %edx"),
        "sub-high": ("sub %dh, %dh", "movzbl %dh, %edx"),
        "word-low": ("mov $0, %dx", "movzbl %dl, %edx"),
        "word-high": ("mov $0, %dx", "movzbl %dh, %edx"),
        "other-byte": ("setz %dl", "movzbl %dh, %edx"),
        "other-high": ("setz %dh", "movzbl %dl, %edx"),
        "whole-word": ("setz %dl", "movzwl %dx, %edx"),
        "partial-word": ("setz %dh", "movzwl %dx, %edx"),
    }
    for name, (write, extend) in variants.items():
        binary = assemble(root, "lanes-" + name, f"""
    .text
    .global _start
_start:
    mov ${rounds}, %ecx
    mov $3, %r10d
    xor %edx, %edx
    jmp again
again:
    test %ecx, %ecx
    {write}
    {extend}
    mov $21, %eax
    div %r10d
    sub $1, %ecx
    jnz again
    cmp $7, %eax
    setne %dil
    movzbl %dil, %edi
    mov $60, %eax
    syscall
""")
        sample = check_modes(args, name, binary, 9 + 7 * rounds)["activity"]
        # One independent DIV every five cycles, or an 11-cycle path
        # (previous remainder, MOVZX, DIV). The issue cost is seven.
        serial = name in ("other-byte", "other-high", "whole-word", "partial-word")
        excess = 4 * (11 if serial else 5) - 7
        if (sample["divides"] != loop_samples(4, 7, rounds, 8)
                or sample["excess_x4"] != excess * loop_samples(4, 7, rounds, 4)):
            raise ValueError(f"{name}: expected {excess} quarter cycles per sample, got {sample}")
        # The opt-in v1 bound still shares one slot among all GPR aliases.
        # A self XOR/SUB adds a dependency there, while SETcc replaces it.
        legacy = report_for(args, name, binary, False, latency=True)["latency_bound"]
        prior = 22 * 16 if name in ("xor-low", "sub-high") else 7 * 4
        if legacy != {"version": 1, "cycles_x16": 9 * 4 + rounds * prior}:
            raise ValueError(f"{name}: changed legacy latency {legacy}")
    print("divider subregisters", len(variants), "cases")


def check_split_arithmetic(args, root):
    # A two-block loop keeps the division or multiply group out of the
    # self-loop recurrence. Both division forms produce 7 with remainder
    # 1. Reset EAX at the tail to make it available on the next entry.
    rounds = 1 << 18
    samples = {}
    regular = loop_samples(4, 9, rounds, 6)
    for name, prefix, body, check, extra in (
        ("multiply", "mov $22, %eax", "imul %ebx, %eax", "test %eax, %eax", 0),
        ("pair", "bsf %ebx, %esi", "imul %ebx, %eax", "test %eax, %eax", 171),
        ("local", "mov $22, %eax", "div %ebx", "test %edx, %edx", 214),
        ("carried", "nop", "div %ebx", "test %eax, %eax", 427),
        ("copy", "nop", "div %ebx; mov %edx, %esi", "cmp $0, %esi", 427),
        ("cleared", "nop", "div %ebx; mov $1, %edx", "test %edx, %edx", 0),
        ("other", "nop", "div %ebx", "test %ebx, %ebx", 0),
    ):
        if ";" not in body:
            body += "; nop"
        binary = assemble(root, name, f"""
    .text
    .global _start
_start:
    mov ${rounds}, %ecx
    mov $3, %ebx
    mov $22, %eax
    jmp head
head:
    {prefix}
    xor %edx, %edx
    {body}
    {check}
    jz fail
    mov $22, %eax
    dec %ecx
    jnz head
    xor %edi, %edi
    mov $60, %eax
    syscall
fail:
    ud2
""")
        sample = check_modes(args, name, binary, 7 + 9 * rounds)["activity"]
        samples[name] = sample
        # The matched six-instruction heads differ only in integer
        # pressure. Compare against a single independent multiply.
        base = samples["multiply"]["pressure_x128"]
        if (regular < 100 or sample["pressure_x128"] != base + regular * extra
                or sample["divides"] != (regular if "div" in body else 0)):
            raise ValueError(f"{name}: {regular} heads, expected {extra} extra per head, got {sample}")
        print(name, "split arithmetic pressure", sample["pressure_x128"])

    # RET reads the return address. Both callees keep that read and
    # return seven. Only the second contains two shifts or rotates.
    heads = loop_samples(3, 7, rounds, 4)
    shifted = []
    for name, finish in (("single", "mov $7, %eax"), ("opposite", "rol $3, %eax")):
        binary = assemble(root, "rotate-" + name, f"""
    .text
    .global _start
_start:
    mov ${rounds}, %ecx
    jmp again
again:
    call rotate
    dec %ecx
    jnz again
    sub $7, %eax
    mov %eax, %edi
    mov $60, %eax
    syscall
rotate:
    mov $7, %eax
    ror $3, %eax
    {finish}
    ret
""")
        shifted.append(check_modes(args, name, binary, 6 + 7 * rounds)["activity"])
    increase = shifted[1].pop("pressure_x128") - shifted[0].pop("pressure_x128")
    if heads < 100 or increase != heads * 256 or shifted[0] != shifted[1]:
        raise ValueError(f"rotates: {heads} calls, {increase} extra pressure, {shifted}")
    print("rotate pair pressure", increase)

    # At a forward conditional edge a pair of rotates contributes.
    # A shift paired with a rotate does not. Zero stays zero either way.
    heads = loop_samples(2, 7, rounds, 5)
    shifted = []
    for op in ("shl", "rol"):
        name = "rotate-forward-" + op
        binary = assemble(root, name, f"""
    .text
    .global _start
_start:
    mov ${rounds}, %ecx
    jmp head
head:
    xor %eax, %eax
    ror $3, %eax
    {op} $3, %eax
    test %ecx, %ecx
    jz fail
    dec %ecx
    jnz head
    mov %eax, %edi
    mov $60, %eax
    syscall
fail:
    ud2
""")
        shifted.append(check_modes(args, name, binary, 5 + 7 * rounds)["activity"])
    increase = shifted[1].pop("pressure_x128") - shifted[0].pop("pressure_x128")
    if heads < 100 or increase != heads * 205 or shifted[0] != shifted[1]:
        raise ValueError(f"forward rotates: {heads} samples, {increase} extra pressure, {shifted}")

    # Both arms run the same number of instructions. Vary the flags
    # without changing the address, the target schedule or loop length.
    seen = []
    for mask in (0, 1, 2):
        name = f"read-branch-{mask}"
        binary = assemble(root, name, f"""
    .text
    .global _start
_start:
    lea cell(%rip), %rbx
    mov ${rounds}, %ecx
    jmp head
head:
    mov (%rbx), %eax
    test ${mask}, %ecx
    jz zero
    jmp tail
zero:
    jmp tail
tail:
    dec %ecx
    jnz head
    xor %edi, %edi
    mov $60, %eax
    syscall
    .section .rodata
cell:
    .long 13
""")
        seen.append(check_modes(args, name, binary, 6 + 6 * rounds)["activity"])
    baseline = seen[0]
    unchanged = baseline.pop("changes")
    cost = baseline.pop("pressure_x128")
    # The parity surcharge leaves room for 2048 - 128 units. Bit one
    # retains the original three-instruction direct-read allowance.
    for mask, extra in ((1, 1920), (2, 1536)):
        changes = seen[mask].pop("changes") - unchanged
        pressure = seen[mask].pop("pressure_x128") - cost
        if changes < 40 or pressure != extra * changes or baseline != seen[mask]:
            raise ValueError(f"mask {mask}: {changes} changes, {pressure} pressure, {seen}")
        print("read branch", mask, "pressure", pressure)


def check_activity(args, root):
    # The second address can consume a copy even after the original has
    # been overwritten. A constant index addresses the same element here
    # but is independent of the first read.
    rounds = 1 << 18
    for name, copy, final, linked in (
        ("direct", "nop", "nop", True),
        ("copy32", "mov %eax, %r10d", "mov $0, %eax", True),
        ("copy64", "mov %rax, %r10", "mov $0, %eax", True),
        ("two-copies", "mov %eax, %r11d", "mov %r11, %r10", True),
        ("lea", "lea (%rax), %r10", "mov $0, %eax", True),
        ("scaled", "lea (,%rax,8), %r10d", "mov $0, %eax", True),
        ("lea-reset", "lea (%rax), %r10", "mov $0, %r10d", False),
        ("overwritten", "mov %eax, %r10d", "mov $0, %r10d", False),
        ("independent", "mov $0, %eax", "mov %eax, %r10d", False),
    ):
        index = "%rax" if name == "direct" else "%r10"
        binary = assemble(root, "indirect-" + name, f"""
    .text
    .global _start
_start:
    mov ${rounds}, %ecx
    lea table(%rip), %rbx
    jmp again
again:
    mov (%rbx), %eax
    {copy}
    {final}
    mov 4(%rbx,{index},4), %edx
    sub $1, %ecx
    jnz again
    cmp $7, %edx
    setne %dil
    movzbl %dil, %edi
    mov $60, %eax
    syscall
    .section .rodata
table:
    .long 0, 7
""")
        sample = check_modes(args, name, binary, 8 + 6 * rounds)["activity"]
        if sample["addresses"] < 300 or sample["indirect"] != (sample["addresses"] if linked else 0):
            raise ValueError(f"{name}: unexpected indirect read count {sample}")

    # Reading an operand and updating a stack or string pointer are
    # independent. A following access can use either result. In each
    # pair both pointers address exactly the same data.
    for name, body, linked in (
        ("pop-index", "push %rbx; pop %r10; mov (%r10), %rax", True),
        ("pop-stack", "push %rbx; pop %r10; mov (%rsp), %rax", False),
        ("push-stack", "push (%rbx); mov (%rsp), %rax; pop %r10", False),
        ("lods-index", "mov %rdx, %rsi; lodsq; mov (%rax), %rax", True),
        ("lods-source", "mov %rdx, %rsi; lodsq; mov (%rsi), %rax", False),
        ("hint", "mov (%rdx), %r10; prefetcht0 (%r10); mov 8(%rdx), %rax", False),
    ):
        binary = assemble(root, name, f"""
    .text
    .global _start
_start:
    lea pointer(%rip), %rdx
    pushq $7
    mov %rsp, %rbx
    mov ${rounds}, %ecx
    jmp again
again:
    {body}
    dec %ecx
    jnz again
    cmp $7, %rax
    setne %dil
    movzbl %dil,%edi
    mov $60,%eax
    syscall
    .section .rodata
pointer:
    .quad pointer+8, 7
""")
        sample = check_modes(args, name, binary, 10 + 5 * rounds)["activity"]
        if sample["indirect"] != (loop_samples(5, 5, rounds, 5) if linked else 0):
            raise ValueError(f"{name}: unexpected indirect read count {sample}")

    # Change one immediate move into a memory read. The two variants have
    # identical instruction counts, loop-carried work and branch outcomes.
    # Each loop has 3 instructions and 1 quarter-cycle of excess. The extra
    # read changes its contribution from round(256/3) to round(512/3).
    samples = []
    rounds = 1 << 20
    for name, source in (("immediate", "$7"), ("read", "(%rdx)")):
        binary = assemble(root, name, f"""
    .text
    .global _start
_start:
    mov ${rounds}, %ecx
    lea value(%rip), %rdx
    jmp again
again:
    mov {source}, %eax
    sub $1, %ecx
    jnz again
    cmp $7, %eax
    setne %dil
    movzbl %dil, %edi
    mov $60, %eax
    syscall
    .section .rodata
value:
    .long 7
""")
        samples.append(check_modes(args, name, binary, 8 + 3 * rounds)["activity"])
    plain, loaded = samples
    loops = plain["excess_x4"]
    if (not plain["blocks"] - 2 <= loops <= plain["blocks"] or loops < 500
            or loaded["blocks"] != plain["blocks"] or loaded["excess_x4"] != loops
            or loaded["pressure_x128"] - plain["pressure_x128"] != 86 * loops):
        raise ValueError(f"unexpected read or block-length weight {samples}")

    # Multiplication by an odd number permutes all 20-bit inputs. The XOR of
    # bits 8 and 19 is exactly balanced. Both arms have two instructions.
    rounds = 1 << 20
    for name, mask in (("constant", 0), ("mixed", 256)):
        binary = assemble(root, name, f"""
    .text
    .global _start
_start:
    mov ${rounds}, %ecx
    xor %edi, %edi
again:
    imul $-1640531535, %ecx, %eax
    mov %eax, %edx
    shr $11, %edx
    xor %edx, %eax
    test ${mask}, %eax
    jnz minus
    inc %edi
    jmp tail
minus:
    dec %edi
    jmp tail
    ud2
tail:
    dec %ecx
    jnz again
    cmp ${0 if mask else rounds}, %edi
    setne %dil
    movzbl %dil, %edi
    mov $60, %eax
    syscall
""")
        sample = check_modes(args, name, binary, 7 + 10 * rounds)["activity"]
        pairs, changes = sample["branch_pairs"], sample["changes"]
        # The predictable loop back edge also contributes pairs.
        expected = 0.12 * pairs < changes < 0.5 * pairs if mask else changes <= 1
        if pairs < 500 or not expected:
            raise ValueError(f"{name}: unexpected branch sample {sample}")
        print(name, "branch changes", changes, "/", pairs)

    # Page strides of 16 MiB and 4 MiB both collide in one four-way set.
    # Each page starts with index zero, so the dependent load always
    # yields 21 and the unsigned quotient is seven.
    rounds = 1 << 19
    for name, pages, stride in (("one-page", 1, 1 << 24), ("two-pages", 2, 1 << 24),
                                ("eight-pages", 8, 1 << 22)):
        mask = (pages - 1) * stride
        binary = assemble(root, name, f"""
    .text
    .global _start
_start:
    mov ${rounds}, %r8d
    lea table(%rip), %r12
    xor %r13d, %r13d
    movl $21, 4(%r12)
    mov $3, %r10d
    xor %edi, %edi
again:
    mov (%r12,%r13), %ebx
    mov 4(%r12,%rbx), %eax
    xor %edx, %edx
    div %r10d
    add %eax, %edi
    add ${stride}, %r13d
    and ${mask}, %r13d
    dec %r8d
    jnz again
    cmp ${7 * rounds}, %edi
    setne %dil
    movzbl %dil, %edi
    mov $60, %eax
    syscall
    .bss
    .balign 4096
table:
    .skip {mask + 8}
""")
        sample = check_modes(args, name, binary, 11 + 9 * rounds)["activity"]
        addresses, regions = sample["addresses"], sample["regions"]
        expected = regions == pages if pages <= 4 else 0.35 * addresses < regions < 0.65 * addresses
        if (addresses < 700 or not expected or
                abs(sample["divides"] - loop_samples(6, 9, rounds, 8)) > 2 or
                any(abs(sample[k] - addresses) > 2 for k in ("blocks", "indirect"))):
            raise ValueError(f"{name}: unexpected memory sample {sample}")
        print(name, "region replacements", regions, "/", addresses)


def check_sample_phase(args, root):
    # The 12- and 3-instruction blocks alternate. Exactly one reads memory.
    # If a sample is attributed to the next block, the fractions swap.
    errors = {}
    for name, long_src, short_src, expected in (
        ("read-long", "(%rbx)", "$1", 12 / 15),
        ("read-short", "$1", "(%rbx)", 3 / 15),
    ):
        binary = assemble(root, name, f"""
    .text
    .global _start
_start:
    lea value(%rip), %rbx
    mov ${ROUNDS}, %ecx
    xor %eax, %eax
    jmp long_block
long_block:
    add {long_src}, %eax
    .rept 9
    nop
    .endr
    test %ecx, %ecx
    jnz short_block
    ud2
short_block:
    add {short_src}, %eax
    dec %ecx
    jnz long_block
    cmp ${3 * ROUNDS}, %eax
    setne %dil
    movzbl %dil, %edi
    mov $60, %eax
    syscall
    .section .rodata
value:
    .long 2
""")
        sample = check_modes(args, name, binary, 9 + 15 * ROUNDS)["activity"]
        blocks, reads = sample["blocks"], sample["addresses"]
        print(name, "address samples", reads, "/", blocks, "expected fraction", expected)
        positions = (i - 4 for i in sample_positions(9 + 15 * ROUNDS) if 4 <= i < 4 + 15 * ROUNDS)
        observed = sum((i % 15 < 12) == (name == "read-long") for i in positions)
        if reads != observed or blocks < 4096 or abs(reads / blocks - expected) > 0.03:
            errors[name] = (reads, observed, blocks)
    if errors:
        raise ValueError(f"biased or missing block samples: {errors}")


def check_exit_chain(args, root):
    # The conditional edge is never taken. A successor that still uses
    # the chain as its address consumes exactly one hop per outer round.
    rounds = 1 << 20
    for name, padding, target, consumer, matched in (
        ("padded", ".byte 0x66,0x90", "inner", "mov (%rbx,%rcx,4), %ecx", True),
        ("direct", "nop", "prefix", "mov (%rbx,%rcx,4), %eax", True),
        ("no-read", "nop", "prefix", "mov %ecx, %eax", False),
        ("prefetch", "nop", "prefix", "prefetcht0 (%rbx,%rcx,4)", False),
        ("prefetch-only-match", "nop", "prefix",
         "prefetcht0 (%rbx,%rcx,4); mov (%r10,%rcx,4), %eax", False),
        ("read-after-prefetch", "nop", "prefix",
         "prefetcht0 (%r10,%rcx,4); mov (%rbx,%rcx,4), %eax", True),
        ("write-only", "nop", "prefix", "movl $0, (%rbx,%rcx,4)", False),
        ("changed-base", "nop", "prefix", "mov (%r10,%rcx,4), %eax", False),
        ("changed-scale", "nop", "prefix", "mov (%rbx,%rcx,8), %eax", False),
        ("side-effect", "inc %r9d", "inner", "mov (%rbx,%rcx,4), %eax", False),
    ):
        binary = assemble(root, "exit-" + name, f"""
    .text
    .global _start
_start:
    lea table(%rip), %rbx
    mov %rbx, %r10
    xor %ecx, %ecx
    xor %r11d, %r11d
    mov ${rounds}, %edx
    jmp prefix
prefix:
    {padding}
inner:
    mov (%rbx,%rcx,4), %ecx
    test %r11d, %r11d
    jnz {target}
    {consumer}
    dec %edx
    jnz prefix
    mov $60, %eax
    xor %edi, %edi
    syscall
    .section .data
table:
    .long 32
    .zero 256
""")
        length = 7 + consumer.count(";")
        loc = check_modes(args, "exit-" + name, binary, 9 + length * rounds)["locality"]
        pairs = loop_samples(6, length, rounds, 4) if matched else 0
        if loc["serial_pairs"] != pairs or loc["serial_far"] != pairs or loc["parallel_pairs"]:
            raise ValueError(f"exit-{name}: expected {pairs} serial far hops, got {loc}")
        print("exit-" + name, pairs)

    # Both reads run before the untaken edge. The next block need not
    # read anything at all. The second hop returns to the starting index.
    for step in (1, 32):
        name = f"unrolled-exit-{step}"
        binary = assemble(root, name, f"""
    .text
    .global _start
_start:
    lea table(%rip), %rbx
    xor %ecx, %ecx
    xor %r11d, %r11d
    mov ${rounds}, %edx
    jmp inner
inner:
    mov (%rbx,%rcx,4), %ecx
    mov (%rbx,%rcx,4), %ecx
    test %r11d, %r11d
    jnz inner
    dec %edx
    jnz inner
    mov $60, %eax
    xor %edi, %edi
    syscall
    .section .rodata
table:
    .long {step}
    .zero 128
""")
        loc = check_modes(args, name, binary, 8 + 6 * rounds)["locality"]
        pairs = loop_samples(5, 6, rounds, 4)
        if (loc["serial_pairs"] != pairs or loc["parallel_pairs"]
                or loc["serial_far"] != (pairs if step > 16 else 0)):
            raise ValueError(f"{name}: expected {pairs} first hops, got {loc}")
        print(name, pairs)


def check_updates(args, root):
    # Only the store displacement changes within a pair. Split the loop
    # after the store to check that updates need no direct self-edge.
    rounds = 1 << 19
    errors = {}
    for layout, edge in (("single", "nop"), ("split", "jnz tail\n    ud2")):
        for kind, move, reg, add in (("scalar", "mov", "%eax", "add $1, %eax"),
                                     ("simd", "movd", "%xmm0", "paddd %xmm1, %xmm0")):
            controls, pressure = [], []
            for offset, expected in ((64, 1), (0, rounds)):
                name = f"update-{layout}-{kind}-{offset}"
                binary = assemble(root, name, f"""
    .text
    .global _start
_start:
    lea cells(%rip), %rdi
    mov ${rounds}, %ecx
    mov $1, %eax
    movd %eax, %xmm1
    jmp again
again:
    {move} (%rdi), {reg}
    {add}
    {move} {reg}, {offset}(%rdi)
    test %ecx, %ecx
    {edge}
tail:
    dec %ecx
    jnz again
    cmpl ${expected}, {offset}(%rdi)
    setne %dil
    movzbl %dil, %edi
    mov $60, %eax
    syscall
    .bss
    .balign 64
cells:
    .skip 68
""")
                report = check_modes(args, name, binary, 10 + 7 * rounds)
                sample = report["activity"].copy()
                if sample["addresses"] < 256:
                    raise ValueError(f"{name}: missing update samples {sample}")
                pressure.append(sample.pop("pressure_x128"))
                controls.append((report["locality"], sample))
            if controls[0] != controls[1]:
                raise ValueError(f"{layout} {kind}: unequal counter controls {controls}")
            before, after = pressure
            print(layout, kind, "separate and in-place pressure", before, after)
            if not (after > before if kind == "simd" else after == before):
                errors[layout, kind] = (before, after)
    if errors:
        raise ValueError(f"unexpected update pressure: {errors}")


def check_scalar_stores(args, root):
    rounds = 1 << 16

    def exercise(name, arithmetic, bound, *, destination="%r8", other=False, distance=4, before="",
                 step="inc %rbx", first=0, stop=rounds, index="%rbx", suffix="", bits=32, reads=1):
        table = "other" if other else "source"
        value, size = ("%eax", 4) if bits == 32 else ("%rax", 8)
        body = [before, f"mov (%r8,{index},{size}), {value}", *arithmetic,
                f"mov {value}, {distance}({destination},{index},{size})", suffix, step,
                f"cmp ${stop}, %ebx", "jne again"]
        body = [op for op in body if op]
        loop = "\n    ".join(body)
        binary = assemble(root, name, f"""
    .text
    .global _start
_start:
    lea source(%rip), %r8
    lea {table}(%rip), %r9
    mov ${first}, %ebx
    jmp again
again:
    {loop}
    xor %edi, %edi
    mov $60, %eax
    syscall
    .bss
    .align 4096
source:
    .skip 1048576
other:
    .skip 1048576
""")
        width = len(body)
        end = 4 + rounds * width
        report = check_modes(args, name, binary, end + 3)
        targets = list(sample_positions(end + 3))[1:]
        if not targets or targets[-1] >= end - width:
            raise ValueError("fixture expects every nonzero target before the last iteration")
        excess = min(127, max(0, bound - width))
        offsets = sum((t - 4) % width < 4 for t in targets)
        sample = report["activity"]
        per_iteration = (128 * (1 + 2 * reads + excess) + width // 2) // width
        expected = {"excess_x4": excess * offsets, "pressure_x128": 32 + len(targets) * per_iteration,
                    "changes": 0, "divides": 0, "indirect": 0}
        if any(sample[k] != v for k, v in expected.items()):
            raise ValueError(f"{name}: {sample} expected {expected}")
        return sample

    add = ["add $1, %eax"] * 4
    # Four cycles of arithmetic plus six quarter cycles for forwarding.
    same = exercise("next", add, 22)
    alias = exercise("different-base-same-buffer", add, 22, destination="%r9")
    separate = exercise("different-base-other-buffer", add, 16, destination="%r9", other=True)
    four = exercise("later-read", add, 16, distance=16)
    if same != alias or separate != four:
        raise ValueError("the store dependency must follow the effective address")
    exercise("reverse", ["add $1, %rax"] * 4, 22, bits=64, distance=-8, step="dec %rbx", first=rounds, stop=0)
    exercise("copied-index", add, 22, before="mov %rbx, %rcx", index="%rcx", step="lea 1(%rcx), %rbx")
    exercise("copied-other", add, 16, destination="%r9", other=True, before="mov %rbx, %rcx",
             index="%rcx", step="lea 1(%rcx), %rbx")
    exercise("conditional", ["cmp $2, %eax", "cmova %ebx, %eax", "inc %eax"], 18)
    exercise("conditional-alias", ["cmp $2, %eax", "cmova %ebx, %eax", "inc %eax"], 18, destination="%r9")
    exercise("conditional-independent", ["cmp $2, %eax", "cmova %ebx, %eax", "inc %eax"], 0,
             destination="%r9", other=True)
    exercise("different-condition", ["cmp $2, %eax", "cmova %ebx, %eax", "inc %eax"], 0,
             destination="%r9", other=True, distance=0)
    exercise("cleared", add[:3] + ["xor %eax, %eax"], 14)
    exercise("overwritten", ["mov %ebx, %eax", "add $4, %eax"], 0)
    exercise("partial", ["inc %ah", "inc %eax"], 0)
    exercise("two-writes", add, 0, suffix="mov %eax, (%r9,%rbx,4)", other=True)
    exercise("narrow-step", add, 0, step="inc %ebx")
    exercise("unchanged-index", add, 0, before="mov $0, %ecx", index="%rcx")
    exercise("plain-copy", [], 0, destination="%r9", other=True, distance=0)
    # Saturation of the carried path must not change the disjoint bound.
    deep = ["inc %eax"] * 55
    exercise("deep-alias", deep, 226, destination="%r9")
    exercise("deep-independent", deep, 118, destination="%r9", other=True)
    # A real count with the high bit set and two recorded streams
    # must never be decoded as the one-read address comparison.
    exercise("many-reads", ["mov (%r9,%rbx,4), %eax"] * 128, 0, destination="%r9", other=True, reads=129)


def check_deferred_activity(args, root):
    rounds = 1 << 17

    def exercise(name, setup, body, start, width):
        binary = assemble(root, name, f"""
    .text
    .global _start
_start:
    {setup}
    jmp again
again:
    {body}
    jnz again
    xor %edi, %edi
    mov $60, %eax
    syscall
fail:
    ud2
    .bss
    .align 4096
table:
    .skip 8388608
""")
        end = start + rounds * width
        report = check_modes(args, name, binary, end + 3)
        targets = list(sample_positions(end + 3))[1:]
        if not targets or targets[-1] >= end:
            raise ValueError("test expects all nonzero targets in the loop")
        return report["activity"], [divmod(t - start, width) for t in targets]

    # The same number of divisions and the same branch outcomes. RAX
    # holds a unit, a different quotient, or a near miss in the high bits.
    for quotient, size in ((0, 32), (1, 32), (2, 32), (1, 64), ((1 << 32) + 1, 64)):
        counter, dividend = ("%ecx", "%eax") if size == 32 else ("%rcx", "%rax")
        initial = quotient * rounds + rounds - 1
        name = f"quotient-{size}-{quotient}"
        src, rem = ("%esi", "%edx") if size == 32 else ("%rsi", "%rdx")
        sample, targets = exercise(name, f"mov ${initial}, {counter}; mov ${rounds}, %esi",
                                   f"mov {counter}, {dividend}; dec {counter}; xor %edx, %edx; "
                                   f"div {src}; test {rem}, {rem}", 3, 6)
        charged = targets[:2] if quotient == 1 else targets
        # Issue interval of 20 quarter cycles, with six instructions.
        expected = 43 + 320 * len(charged) + 21 * (len(targets) - len(charged))
        if (sample["pressure_x128"] != expected or sample["divides"] != len(targets)
                or sample["excess_x4"] != 14 * sum(off < 4 for _, off in charged)):
            raise ValueError(f"{name}: expected {expected} pressure, got {sample}")

    # A second read from the stack cannot supply an entry address.
    # The last comparison observes a remainder, either via a direct
    # operand or a MOV. Overwriting the index must cancel the latter.
    setup = f"lea table(%rip), %r8; mov $8388608, %esi; xor %ebx, %ebx; mov ${rounds}, %ecx"
    for step in (16, 1536, 3072, 8192):
        for mode, test in (("memory", "nop; cmpl $0, (%r8,%rdx)"),
                           ("register", "mov (%r8,%rdx), %edi; test %edi, %edi"),
                           ("clobber", "mov (%r8,%rdx), %edx; test %edx, %edx")):
            name = f"divide-address-{step}-{mode}"
            sample, targets = exercise(name, setup,
                                       f"mov (%rsp), %r15; add ${step}, %ebx; mov %ebx, %eax; "
                                       f"xor %edx, %edx; div %esi; {test}; jne fail; dec %ecx", 5, 10)
            pressure, divides, previous, far = 26, 0, None, False
            for iteration, off in targets:
                if off >= 8:
                    pressure += 64
                    continue
                divides += 1
                pressure += 80
                value = ((iteration + 1) * step) % (8 << 20)
                delta = 0 if previous is None else abs(value - previous)
                if mode != "clobber" and far and delta >= (512 << 10):
                    cycles = 26 if delta < (1 << 20) else 42 if delta < (4 << 20) else 74
                    pressure += min(2048 - 80, 64 * cycles)
                previous, far = value, delta >= 32768
            if (sample["pressure_x128"] != pressure or sample["divides"] != divides
                    or sample["addresses"] or sample["excess_x4"]):
                raise ValueError(f"{name}: expected {pressure} pressure, {divides} divides, got {sample}")

    # The direct self-loop computes its address after entry. Make the
    # compare always equal. A CMOV to an address component must suppress
    # deferral even if the write never happens in these runs.
    mask = (8 << 20) - 1
    setup = f"lea table(%rip), %r8; xor %edx, %edx; xor %eax, %eax; xor %esi, %esi; mov ${rounds}, %ecx"
    for step in (4, 64, 1024, 2048):
        for dest in ("%eax", "%edx"):
            name = f"select-{step}-{dest[1:]}"
            sample, targets = exercise(name, setup, f"add ${step}, %edx; and ${mask}, %edx; "
                                       f"cmp %eax, (%r8,%rdx); cmovne %esi, {dest}; dec %ecx", 6, 6)
            pressure, excess, run, previous = 21, 0, 0, None
            for iteration, off in targets:
                address = ((iteration + 1) * step) & mask
                distance = abs(address - previous) if previous is not None else 0
                run = run + 1 if distance >= 32768 else 0
                previous = address
                defer = dest == "%eax"
                # CMOV to EDX feeds the load address back through ADD
                # and AND. Its static path takes eight cycles (32 - 6).
                # CMOV to EAX leaves just the two-cycle recurrence.
                residual = (2 if run >= 2 else 0) if defer else 26
                extra = 0
                if defer and run >= 2:
                    extra = 20 if distance >= 1048576 else 4 if distance >= 524288 else 0
                pressure += (128 * (3 + residual + 4 * extra) + 3) // 6
                if off < 4:
                    excess += residual
            if (sample["pressure_x128"] != pressure or sample["excess_x4"] != excess
                    or sample["addresses"]):
                raise ValueError(f"{name}: expected pressure {pressure}, excess {excess}, got {sample}")

    # Address multiplication in SHL and in the addressing mode should
    # agree. A fresh constant drops the dependency altogether.
    for step in (4, 256):
        for kind, operation, scale in (("shift", "shl $2, %eax", 1), ("index", "nop", 4),
                                       ("copy", "mov %eax, %eax", 1), ("clear", "xor %eax, %eax", 4)):
            name = f"scaled-read-{step}-{kind}"
            sample, targets = exercise(name, setup,
                                       f"mov (%r8,%rdx), %eax; {operation}; mov (%r8,%rax,{scale}), %eax; "
                                       f"test %ecx, %ecx; jz fail; add ${step}, %edx; and ${mask}, %edx; dec %ecx",
                                       6, 9)
            pressure, reads, run, previous = 21, 0, 0, None
            for iteration, off in targets:
                if off >= 5:
                    pressure += 32
                    continue
                pressure += 128
                reads += 1
                address = (iteration * step) & mask
                run = run + 1 if previous is not None and abs(address - previous) >= 32768 else 0
                previous = address
                if run >= 4 and kind in ("shift", "index"):
                    pressure += 1638
            if (sample["pressure_x128"] != pressure or sample["addresses"] != reads
                    or sample["indirect"] != (0 if kind == "clear" else reads)):
                raise ValueError(f"{name}: expected {pressure} pressure, {reads} reads, got {sample}")


def check_exit_addresses(args, root):
    # Only the immediate successor sees the computed pointer. The
    # control after INC overwrites that pointer. No application data,
    # first read, instruction count or branch outcome depends on it.
    rounds = 1 << 17
    mask = (1 << 22) - 1
    for name, length, body, eligible in (
        ("compare", 5, "lea (%rbx,%rdx), %r10; cmpl $0, (%r10); jne fail", True),
        ("test", 5, "lea (%rbx,%rdx), %r10; testl $1, (%r10); jne fail", True),
        ("two-reads", 6, "lea pointer(%rip), %r11; mov (%r11), %r10; "
                         "cmpl $0, (%r10,%rdx); jne fail", False),
        ("lookup", 6, "mov (%rdi), %r10; mov (%r10,%rdx), %eax; test %eax, %eax; jnz fail", True),
        ("lookup-lost", 6, "mov (%rdi), %r10; mov (%r10,%rdx), %r10d; test %r10d, %r10d; jnz fail", False),
        ("inc", 7, "mov (%rdi), %r10; incl (%r10,%rdx); nop; test %ecx,%ecx; jz fail", True),
        ("lost", 7, "mov (%rdi), %r10; incl (%r10,%rdx); xor %r10d,%r10d; test %ecx,%ecx; jz fail", False),
        ("write-back", 7, "mov (%rdi), %r10; mov (%r10,%rdx), %eax; "
                          "mov %eax, (%r10,%rdx); test %ecx,%ecx; jz fail", True),
        ("other-cell", 7, "mov (%rdi), %r10; mov (%r10,%rdx), %eax; "
                          "mov %eax, 4(%r10,%rdx); test %ecx,%ecx; jz fail", False),
        ("other-width", 7, "mov (%rdi), %r10; mov (%r10,%rdx), %eax; "
                           "mov %al, (%r10,%rdx); test %ecx,%ecx; jz fail", False),
    ):
        length_with_tail = length + 2
        instructions = 10 + length_with_tail * rounds
        samples = []
        for step in (4, 128):
            label = f"exit-{name}-{step}"
            binary = assemble(root, label, f"""
    .text
    .global _start
_start:
    lea table(%rip), %rbx
    lea pointer(%rip), %rdi
    xor %edx, %edx
    mov ${rounds}, %ecx
    jmp again
again:
    add ${step}, %edx
    and ${mask}, %edx
    {body}
    dec %ecx
    jnz again
    cmp ${(rounds * step) & mask}, %edx
    setne %dil
    movzbl %dil,%edi
    mov $60,%eax
    syscall
fail:
    ud2
    .section .rodata
pointer:
    .quad table
    .bss
    .balign 4096
table:
    .skip {mask + 1 + 4}
""")
            samples.append(check_modes(args, label, binary, instructions)["activity"])
        # Compute motion exactly at sampled iterations, including wraps
        # and intervening samples of the tail or of the entry block.
        def moves(step, *, near=False):
            seen = [((iteration + 1) * step) & mask
                    for pos in sample_positions(instructions) if 5 <= pos < instructions - 5
                    for iteration, offset in [divmod(pos - 5, length_with_tail)] if offset < length]
            qualifies = [(abs(a - b) < 32768) == near for a, b in zip(seen, seen[1:])]
            return sum(a and b for a, b in zip(qualifies, qualifies[1:]))

        extra = (128 * 64 + length // 2) // length
        hits = moves(128) - moves(4)
        if name.startswith("lookup"):
            # Small steps can hide the last of the two reads. Round
            # the two per-block totals before taking their difference.
            extra = (128 * 5 + length // 2) // length - (128 * 3 + length // 2) // length
            hits = moves(4, near=True) - moves(128, near=True)
        observed = samples[1].pop("pressure_x128") - samples[0].pop("pressure_x128")
        if hits < 100 or samples[0] != samples[1] or observed != (extra * hits if eligible else 0):
            raise ValueError(f"{name}: {hits} combinations, pressure difference {observed}, {samples}")
        print(name, "exit address pressure", observed)


def check_streams(args, root):
    # A 257-word step visits every element of either power-of-two ring.
    # The upper half of RCX changes on every iteration, but MOV to R10D
    # discards it before the scaled access. Following the full RCX would
    # falsely charge both the contiguous walk and the small ring.
    rounds = 1 << 17
    for kind, access in (("load", "mov (%rbx,%r10,4), %eax"),
                         ("store", "mov %eax, (%rbx,%r10,4)"),
                         ("direct", "mov (%rbx,%rcx,4), %eax")):
        samples = []
        high = 0 if kind == "direct" else 1 << 32
        for label, words, step in (("contiguous", 1 << 20, 1),
                                   ("small", 1 << 12, 257),
                                   ("large", 1 << 20, 257),
                                   ("fixed", 1 << 20, 0),
                                   ("half-line", 1 << 21, 8),
                                   ("over-half", 1 << 21, 9),
                                   ("one-line", 1 << 22, 16),
                                   ("over-line", 1 << 22, 17)):
            name = f"stream-{kind}-{label}"
            binary = assemble(root, name, f"""
    .text
    .global _start
_start:
    lea table(%rip), %rbx
    xor %ecx, %ecx
    movabs ${high + step}, %r8
    movabs ${words - 1 - (1 << 32)}, %r9
    mov ${rounds}, %edx
    xor %eax, %eax
    jmp again
again:
    mov %ecx, %r10d
    {access}
    add %r8, %rcx
    and %r9, %rcx
    dec %edx
    jnz again
    cmp ${rounds * step % words}, %ecx
    setne %dil
    movzbl %dil, %edi
    mov $60, %eax
    syscall
    .bss
    .balign 4096
table:
    .skip {4 * words}
""")
            samples.append(check_modes(args, name, binary, 12 + 6 * rounds)["activity"])
        for field in ("blocks", "branch_pairs", "excess_x4"):
            if len({s[field] for s in samples}) != 1:
                raise ValueError(f"{kind}: different {field} at equal work: {samples}")
        contiguous, small, large = [s["pressure_x128"] for s in samples[:3]]
        if not contiguous == small < large:
            raise ValueError(f"{kind}: unexpected stream pressure {contiguous}, {small}, {large}")
        # A direct read always supplies the address, even for a fixed
        # location. Copied reads need a step in [1, 64]. Dense stores
        # must not inflate the footprint used to price later reads.
        for sample, dense in zip(samples, (True, False, False, False, True, True, True, False), strict=True):
            if kind == "direct" or (dense and kind == "load"):
                if not sample["blocks"] - 1 <= sample["addresses"] <= sample["blocks"]:
                    raise ValueError(f"{kind}: missing or duplicate address {sample}")
                if dense and sample["regions"] < sample["blocks"] // 3:
                    raise ValueError(f"{kind}: missing sequential regions {sample}")
            elif sample["addresses"] or sample["regions"]:
                raise ValueError(f"{kind}: unexpected address {sample}")
        print(kind, "stream pressure", contiguous, small, large)

    # Mirror two 1,028-byte walks so even ring wraps occur at identical
    # iterations. The r+r and 2*r forms of one walk must leave the second
    # descriptor available for a different address in the third load.
    forward = "table(%rcx,%rcx)"
    alias = "table(,%rcx,2)"
    reverse = "table(,%rsi,2)"
    half = 1 << 21
    pressure = {}
    controls = set()
    for name, first, second, third in (("forward", forward, forward, forward),
                                       ("reverse", reverse, reverse, reverse),
                                       ("alias", forward, alias, forward),
                                       ("both", forward, alias, reverse)):
        binary = assemble(root, "stream-" + name, f"""
    .text
    .global _start
_start:
    mov ${rounds}, %edx
    xor %ecx, %ecx
    mov ${half - 2}, %esi
    jmp again
again:
    mov {first}, %eax
    mov {second}, %ebx
    mov {third}, %edi
    add $514, %ecx
    and ${half - 1}, %ecx
    sub $514, %esi
    and ${half - 1}, %esi
    dec %edx
    jnz again
    add %ecx, %esi
    cmp ${half - 2}, %esi
    setne %dil
    movzbl %dil, %edi
    mov $60, %eax
    syscall
    .bss
    .balign 4096
table:
    .skip {2 * half}
""")
        sample = check_modes(args, name, binary, 10 + 9 * rounds)["activity"]
        controls.add((sample["blocks"], sample["branch_pairs"], sample["excess_x4"]))
        pressure[name] = sample["pressure_x128"]
    if len(controls) != 1:
        raise ValueError(f"unequal work in mirrored stream controls {controls}")
    if not pressure["forward"] == pressure["reverse"] == pressure["alias"] < pressure["both"]:
        raise ValueError(f"unexpected distinct stream pressure {pressure}")
    print("distinct stream pressure", pressure)


def check_store_pages(args, root):
    rounds = 1 << 21
    instructions = 7 + 7 * rounds
    for pages in (1, 128, 4096):
        name = f"write-pages-{pages}"
        exe = assemble(root, name, f"""
    .text
    .global _start
_start:
    lea table(%rip), %rbx
    xor %ecx, %ecx
    mov ${rounds}, %edx
    jmp again
again:
    add $4096, %ecx
    and ${4096*pages-1}, %ecx
    test %edx, %edx
    jnz write
    ud2
write:
    movb $1, (%rbx,%rcx)
    dec %edx
    jnz again
    mov $60, %eax
    xor %edi, %edi
    syscall
    .bss
    .balign 4096
table:
    .zero {4096*pages}
""")
        sample = check_modes(args, name, exe, instructions)["activity"]
        # The absolute base shifts all sets by the same amount. Only a
        # second consecutive insertion at this PC can raise pressure.
        recent = [[] for _ in range(256)]
        previous, pressure, raised = None, 0, 0
        for tick, pos in enumerate(sample_positions(instructions)):
            step, offset = divmod(pos - 4, 7)
            if step < rounds and (step < 0 or offset < 4):
                pressure += 32
                continue
            pressure += 43
            if step >= rounds:
                continue
            page = (step + 1) % pages
            group = recent[page % len(recent)]
            if page in group:
                group.remove(page)
                previous = None
            else:
                if previous is not None and tick - previous <= 8:
                    pressure += 2048 - 43
                    raised += 1
                previous = tick
            group.insert(0, page)
            del group[4:]
        if sample["addresses"] or sample["regions"] or sample["pressure_x128"] != pressure:
            raise ValueError(f"{name}: expected {pressure} pressure and no reads, got {sample}")
        print(name, raised, "repeated insertions")


def check_tree(args, root):
    exe = root / "tree"
    rounds = 1 << 20
    subprocess.run(["cc", "-static", "-nostdlib", "-no-pie", f"-DROUNDS={rounds}",
                    Path(__file__).with_name("locality_tree.S"), "-o", exe], check=True, timeout=30)
    # As in the live clock lifecycle tests, keep SIGCHLD from making the
    # otherwise uninterrupted sample ineligible.
    previous = signal.pthread_sigmask(signal.SIG_BLOCK, {signal.SIGCHLD})
    try:
        plain, live = [report_for(args, "tree", exe, clock) for clock in (False, True)]
    finally:
        signal.pthread_sigmask(signal.SIG_SETMASK, previous)
    images = []
    for report in (plain, live):
        segments = report["segments"]
        parent = [s for s in segments if s["pid"] == report["root_pid"]]
        child = [s for s in segments if s["pid"] != report["root_pid"]]
        if len(parent) != 1 or len(child) != 2 or len(report["processes"]) != 2:
            raise ValueError("missing fork or exec image")
        images.append([(s["locality"], s["activity"]) for s in parent + child])
        for row, expected, bucket, far in (
            (parent[0], 3 * rounds + 20, "serial", True),
            (child[0], 4 * rounds + 19, "parallel", False),
            (child[1], 3 * rounds + 8, "serial", False),
        ):
            observation = row["locality"]
            pairs = observation[bucket + "_pairs"]
            other = "parallel" if bucket == "serial" else "serial"
            if (row["instructions"] != expected or pairs < 500 or observation[other + "_pairs"] or
                    observation[bucket + "_far"] != int(far) * pairs or
                    row["activity"]["version"] != 1 or row["activity"]["blocks"] < pairs):
                raise ValueError(f"unexpected tree segment: {row}")
        for group in [*report["processes"], report]:
            included = [s for s in segments if group is report or s["pid"] == group["pid"]]
            for field in ("locality", "activity"):
                expected = {k: 1 if k == "version" else sum(s[field][k] for s in included)
                            for k in included[0][field]}
                if group[field] != expected:
                    raise ValueError(f"wrong aggregate {field}: {group[field]} vs {expected}")
    if images[0] != images[1]:
        raise ValueError("live page affected tree sampling")
    print("tree", plain["locality"], plain["activity"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--drrun", type=Path, required=True)
    parser.add_argument("--client", type=Path, required=True)
    parser.add_argument("--collector-bin", type=Path, help="also compare the Rust collector")
    args = parser.parse_args()
    mixed = [0, 1, 2048, 2049]
    fixtures = [
        ("phase-0", mixed, 0, dict(padding=1), 0.5),
        ("phase-1", mixed, 1, dict(padding=1), 0.5),
        ("parallel", mixed, 0, dict(lanes=2), 0.5),
        ("variable", [0, 8, 16, 2048, 2056, 4096, 4104, 4112], 0, dict(padding=5), 3 / 8),
        ("unrolled-far", [0, 2048], 0, dict(unroll=4), 1.0),
        ("unrolled-near", list(range(128)), 0, dict(unroll=9), 1 / 128),
        ("prefix", mixed, 0, dict(prefix="nop"), 0.5),
        ("flags-dead", mixed, 1, dict(prefix="test %edx,%edx"), 0.5),
        ("parallel-unrolled", [0, 2048], 0, dict(lanes=2, unroll=4, prefix="test %edx,%edx"), 1.0),
    ]
    errors = []
    with tempfile.TemporaryDirectory() as tmp:
        check_rep_motion(args, Path(tmp))
        check_rep_registers(args, Path(tmp))
        check_register_flow(args, Path(tmp))
        check_divider(args, Path(tmp))
        check_divider_lanes(args, Path(tmp))
        check_split_arithmetic(args, Path(tmp))
        check_activity(args, Path(tmp))
        check_sample_phase(args, Path(tmp))
        check_exit_chain(args, Path(tmp))
        check_updates(args, Path(tmp))
        check_scalar_stores(args, Path(tmp))
        check_deferred_activity(args, Path(tmp))
        check_exit_addresses(args, Path(tmp))
        check_streams(args, Path(tmp))
        check_store_pages(args, Path(tmp))
        check_tree(args, Path(tmp))
        binary = emulated_fixture(Path(tmp))
        sample = check_modes(args, "emulated", binary, 8 + 6 * 65536, profile=True)["locality"]
        if sample["serial_pairs"] or sample["parallel_pairs"]:
            raise ValueError(f"emulated operand clobber: {sample}")
        for name, cycle, start, options, expected in fixtures:
            binary, instructions = fixture(Path(tmp), cycle, start, **options)
            sample = check_modes(args, name, binary, instructions)["locality"]
            bucket, other = (("parallel", "serial") if options.get("lanes") == 2 else ("serial", "parallel"))
            pairs, far = sample[bucket + "_pairs"], sample[bucket + "_far"]
            print(f"{name} {bucket} {far}/{pairs} expected fraction {expected}")
            if (sample["version"] != 1 or sample[other + "_pairs"] or pairs < 2048 or
                    abs(far / pairs - expected) > 0.04):
                errors.append(name)
    if errors:
        raise ValueError(f"biased or missing locality samples: {errors}")


if __name__ == "__main__":
    main()
