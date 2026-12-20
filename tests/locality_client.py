#!/usr/bin/env python3
"""Check locality and activity samples against exact work and live counts."""
import argparse
import json
import os
from pathlib import Path
import random
import signal
import subprocess
import sys
import tempfile

from live_work_client import PAGE, compare_page
from locality_carried import check_carried_reads
from locality_fp import check_fp_controls
from locality_guarded import check_guarded_chains
from locality_memory import check_memory_controls
from locality_rotate import check_rotate_controls
from locality_buffer import check_buffer_controls
from locality_sparse import check_sparse_controls
from locality_select import check_select_controls
from locality_stream import check_stream_controls
from locality_depth import check_depth_controls
from locality_fields import check_field_controls
from locality_vector import check_vector_constants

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


def report_for(args, name, binary, live, *, profile=False, latency=False, rep=True, stdin=None):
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
        with subprocess.Popen([*cmd, "--", binary], stdin=subprocess.PIPE if stdin is not None else None,
                              stdout=subprocess.PIPE, start_new_session=True) as child:
            try:
                stdout, _ = child.communicate(input=stdin, timeout=60)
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


def sample_targets(instructions):
    # All of the single-thread assembly fixtures use blocks shorter
    # than one gap. Their targets therefore depend only on exact work.
    target, state = 0, 0
    while target < instructions:
        yield target, state
        if not target:
            target, state = 4096, 1
            continue
        state ^= (state << 13) & 0xffffffff
        state ^= state >> 17
        state ^= (state << 5) & 0xffffffff
        target += 3584 + (state >> 22)


def sample_positions(instructions):
    return (target for target, _ in sample_targets(instructions))


def check_modes(args, name, binary, instructions, *, profile=False):
    plain, live = [report_for(args, name, binary, clock, profile=profile) for clock in (False, True)]
    for field in ("instructions", "locality", "activity", "rep_locality"):
        if plain[field] != live[field]:
            raise ValueError(f"{name}: live page changed {field}: {plain[field]} vs {live[field]}")
    if plain["instructions"] != instructions:
        raise ValueError(f"{name}: {plain['instructions']} instructions, expected {instructions}")
    expected = sum(1 for _ in sample_positions(instructions))
    activity = plain["activity"]
    if (activity["version"] != 2 or not 0 <= activity["periodic_changes"] <= activity["changes"]
            or not 0 <= activity["write_evictions"] <= activity["blocks"] - activity["addresses"]
            or not 0 <= activity["overlapped_divides"] <= activity["divides"]
            or not 0 <= activity["bounded_hops"] <= min(plain["locality"]["serial_far"], activity["blocks"])
            or not 0 <= activity["load_delay_x4"] <= 2048 * activity["blocks"]):
        raise ValueError(f"{name}: invalid activity counters {activity}")
    if activity["blocks"] != expected:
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


def vector_guards():
    loads = [f"movdqa values+{16*i}(%rip), %xmm{i}" for i in range(16)]
    checks = []
    for i in range(16):
        checks.extend([f"pcmpeqb values+{16*i}(%rip), %xmm{i}", f"pmovmskb %xmm{i}, %eax",
                       "cmp $65535, %eax", "jne failed"])
    data = [".section .rodata", ".balign 16", "values:"]
    data.extend(f".quad {i+1}, {-i-1}" for i in range(16))
    return loads, checks, data


def check_rep_registers(args, root):
    # The raw REP callback saves only general registers. Keep different
    # live values in all 16 XMM registers, an x87 value and status flags.
    ops, checks, data = vector_guards()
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
    ops.extend(checks)
    ops.extend(["xor %edi, %edi", "mov $60, %eax", "syscall"])
    name = "rep-registers"
    binary = assemble(root, name, "\n".join([
        ".text", ".global _start", "_start:", *ops, "failed:", "ud2",
        ".bss", "output: .skip 32", *data, "",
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
    # The pressure covers one more issue interval than the capped field.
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
    pressure = 613 + 16 * ((8 * 20 + 7) // 14)
    if (not four["blocks"] - 2 <= loops <= four["blocks"] or loops < 1000
            or four["divides"] != 3 * loop_samples(3, 14, rounds, 8)
            or four["excess_x4"] != loop_samples(3, 14, rounds, 4) * 66
            or not 0 <= four["pressure_x128"] - loops * pressure <= 128 * (four["blocks"] - loops)):
        raise ValueError(f"divider count capped before computing cost {four}")


def check_divide_window(args, root):
    # Vary only the padding, through the 20-quarter-cycle issue floor.
    # One more instruction changes the sampling window by at most one.
    rounds = 1 << 16
    for width in (11, 12, 13, 16, 18, 19, 20, 21):
        name = f"divide-window-{width}"
        exe = assemble(root, name, f"""
    .text
    .global _start
_start:
    mov ${rounds}, %ecx
    mov $3, %r10d
    jmp again
again:
    mov $21, %eax
    xor %edx, %edx
    div %r10d
    .rept {width - 5}
    nop
    .endr
    dec %ecx
    jne again
    cmp $7, %eax
    setne %dil
    movzbl %dil, %edi
    mov $60, %eax
    syscall
""")
        sample = check_modes(args, name, exe, 8 + width * rounds)["activity"]
        window = min(16, max(8, width - 4))
        expected = dict(divides=loop_samples(3, width, rounds, window), overlapped_divides=0,
                        excess_x4=loop_samples(3, width, rounds, 4) * max(0, 20 - width))
        if any(sample[k] != v for k, v in expected.items()):
            raise ValueError(f"{name}: expected {expected}, got {sample}")


def check_divide_stream(args, root):
    # The divider interval exceeds the ten-instruction issue cost. Only
    # offsets 0..7 contribute. Every sample after the first in this loop
    # has a completed stride observation from the preceding sample.
    rounds = 1 << 16
    end = 5 + 10 * rounds
    window = [(pos - 5) % 10 < 8 for pos in sample_positions(end) if pos >= 5]
    divides, confirmed = sum(window), sum(window[1:])
    # Displacements on RSI share one stream. RDI moves independently.
    for name, step, second, third, op, eligible in (
        ("fixed", 0, "4(%rsi)", "8(%rsi)", "div", False),
        ("record", 12, "4(%rsi)", "8(%rsi)", "div", True),
        ("half-line", 32, "4(%rsi)", "8(%rsi)", "div", True),
        ("over-half", 33, "4(%rsi)", "8(%rsi)", "div", False),
        ("signed", 12, "4(%rsi)", "$0", "idiv", True),
        ("one-read", 12, "$0", "$0", "div", False),
        ("distant", 12, "4(%rsi)", "4096(%rsi)", "div", False),
        ("stationary", 12, "4(%rsi)", "table(%rip)", "div", False),
        ("two-streams", 12, "4(%rsi)", "(%rdi)", "div", False),
    ):
        name = "divide-stream-" + name
        binary = assemble(root, name, f"""
    .text
    .global _start
_start:
    lea table(%rip), %rsi
    lea table+16(%rip), %rdi
    mov $3, %r10d
    mov ${rounds}, %ecx
    jmp again
again:
    mov (%rsi), %eax
    add {second}, %eax
    add {third}, %eax
    add $21, %eax
    xor %edx, %edx
    {op} %r10d
    add ${step}, %rsi
    add $4, %rdi
    dec %ecx
    jnz again
    cmp $7, %eax
    setne %dil
    movzbl %dil, %edi
    mov $60, %eax
    syscall
    .bss
    .balign 4096
table:
    .skip {rounds * max(step, 4) + 4096 + 4}
""")
        sample = check_modes(args, name, binary, end + 5)["activity"]
        expected = confirmed if eligible else 0
        if (sample["divides"] != divides or sample["overlapped_divides"] != expected
                or not sample["excess_x4"]):
            raise ValueError(f"{name}: expected {expected} of {divides} overlapping, got {sample}")
    print("divider stream", confirmed, "of", divides, "samples after confirmation")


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


def check_mixed_arithmetic(args, root):
    # A two-instruction guard precedes an eight-instruction back edge.
    # The independent scalar shifts and multiplies can overlap. A read
    # excludes the multiply group but keeps the shifts and read charge.
    rounds = 1 << 18
    total = 9 + 10 * rounds
    fixed = guards = tails = 0
    for position in sample_positions(total):
        if position < 6:
            fixed += 21  # round(128 / 6)
        elif position >= 6 + 10 * rounds:
            fixed += 43  # round(128 / 3)
        elif (position - 6) % 10 < 2:
            guards += 1
        else:
            tails += 1
    for shifts, multiplies, read, units in (
        (1, 3, False, 3), (2, 3, False, 3), (3, 2, False, 3),
        (2, 2, False, 2), (2, 3, True, 2), (1, 3, True, 0),
    ):
        name = f"mixed-{shifts}-{multiplies}-{int(read)}"
        ops = ["shl $1, %eax", "shr $1, %esi", "shl $3, %edi"][:shifts]
        ops += [f"imul $3, %ebx, %r{i}d" for i in range(8, 8 + multiplies)]
        ops += ["nop"] * (5 - len(ops))
        body = "\n    ".join(ops)
        binary = assemble(root, name, f"""
    .text
    .global _start
_start:
    mov ${rounds}, %ecx
    mov $7, %ebx
    xor %eax, %eax
    xor %esi, %esi
    xor %edi, %edi
    jmp head
head:
    test %ecx, %ecx
    jz fail
    {"mov (%rsp), %r11d" if read else "nop"}
    {body}
    dec %ecx
    jnz head
    xor %edi, %edi
    mov $60, %eax
    syscall
fail:
    ud2
""")
        sample = check_modes(args, name, binary, total)["activity"]
        # One entry per block. The tail adds 2 per read and 4 per
        # occupied unit, all scaled by 128 / 8.
        expected = fixed + guards * 64 + tails * (16 + 32 * read + 64 * units)
        if tails < 100 or sample["pressure_x128"] != expected or sample["excess_x4"]:
            raise ValueError(f"{name}: {tails} tails, expected {expected}, got {sample}")
        print(name, "mixed arithmetic pressure", expected)


def check_guarded_remainders(args, root):
    # DIV has a short ordinary test delay even on the last iteration.
    # Only a returning pair carries the divisor and the remainder.
    rounds = 1 << 13
    for bits, left, right in ((32, 75025, 46368), (64, 12586269025, 7778742049)):
        name = f"guarded-remainder-{bits}"
        steps, a, b = 0, left, right
        while b:
            steps, a, b = steps + 1, b, a % b
        block = 3 + 10 * steps + 2
        total = 2 + rounds * block + 3
        binary = assemble(root, name, f"""
    .text
    .global _start
_start:
    mov ${rounds}, %r10d
    jmp init
init:
    mov ${left}, %rax
    mov ${right}, %rdx
    jmp check
check:
    mov %rdx, %r15
    mov %rax, %rdx
    or %r15, %rdx
    shr ${bits - 1}, %rdx
    jne fail
    xor %edx, %edx
    div {"%r15" if bits == 64 else "%r15d"}
    mov %r15, %rax
    test %rdx, %rdx
    jne check
    dec %r10d
    jne init
    xor %edi, %edi
    mov $60, %eax
    syscall
fail:
    ud2
""")
        activity = check_modes(args, name, binary, total)["activity"]
        pressure = divides = 0
        for position in sample_positions(total):
            offset = (position - 2) % block
            if position < 2:
                pressure += 64
            elif position >= total - 3 or offset < 3:
                pressure += 43
            elif offset >= block - 2:
                pressure += 64
            elif (offset - 3) % 10 < 5:
                pressure += 26
            else:
                divides += 1
                # 30 quarter cycles beyond issue, plus 20 for DIV
                # minus the 10 already paid in its sampling window.
                pressure += 26 + (1024 if offset < block - 7 else 598)
        if (activity["divides"], activity["pressure_x128"]) != (divides, pressure):
            raise ValueError(f"{name} expected {divides} divides and {pressure} pressure, got {activity}")


def check_guarded_arithmetic(args, root):
    # Each eight-instruction body has three multiplies. A taken return
    # through a register test leaves the chain intact. Resetting its
    # input or visiting another block prevents a confirmed recurrence.
    rounds = 1 << 18
    for mode in ("chain", "reset", "independent", "extra", "store", "skip", "mask"):
        name = "guarded-products-" + mode
        gap = 2 + (mode == "extra") + 2 * (mode == "skip")
        total = 5 + rounds * (gap + 8) + 3
        code = ("imul $3, %ebx, %r8d\n    imul $5, %ebx, %r9d\n    imul $7, %ebx, %r10d"
                if mode == "independent" else "imul $3, %eax, %eax\n    imul $5, %eax, %eax\n    imul $7, %eax, %eax")
        binary = assemble(root, name, f"""
    .text
    .global _start
_start:
    mov ${rounds}, %ecx
    mov $7, %eax
    xor %ebx, %ebx
    lea target(%rip), %rdi
    jmp head
head:
    {"mov %ebx, %eax" if mode == "extra" else ""}
    test ${2 if mode == "mask" else 1}, %bl
    jnz fail
    {"test %ecx, %ecx; jz fail" if mode == "skip" else ""}
    {"mov %ebx, %eax" if mode == "reset" else "nop"}
    {code}
    {"mov %eax, (%rdi)" if mode == "store" else "nop"}
    nop
    dec %ecx
    jnz head
    xor %edi, %edi
    mov $60, %eax
    syscall
fail:
    ud2
    .bss
target:
    .long 0
""")
        sample = check_modes(args, name, binary, total)["activity"]
        expected = 0
        for position in sample_positions(total):
            if position < 5:
                expected += 26
            elif position >= total - 3:
                expected += 43
            elif (position - 5) % (gap + 8) < gap:
                expected += 43 if mode == "extra" else 64
            else:
                # 9 cycles less the 10-instruction issue floor, 416
                # instead of 192 units. Keep the entry charge of 16.
                # A visible store has its own descriptor, taking
                # priority over both arithmetic costs.
                expected += 16 if mode == "store" else 16 + 192
                if mode == "chain" and position < total - 3 - 8:
                    expected += 224
        if sample["pressure_x128"] != expected or sample["excess_x4"]:
            raise ValueError(f"{name} expected {expected} units of pressure, got {sample}")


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

    # Two packed shifts use the same execution resource even when
    # they act on different registers. A read anywhere in the block
    # excludes this term. A separate integer group takes the maximum.
    for name, left, right, other, extra in (
        ("plain", "nop", "nop", "nop", 0),
        ("one", "pslld $1, %xmm0", "nop", "nop", 0),
        ("word", "psllw $1, %xmm0", "psraw $3, %xmm1", "nop", 171),
        ("long", "psrld $3, %xmm0", "psrad $1, %xmm0", "nop", 171),
        ("quad", "psrlq $2, %xmm0", "psllq $2, %xmm1", "bsf %ebx, %esi", 171),
        ("bytes", "pslldq $1, %xmm0", "psrldq $1, %xmm1", "psrlw $1, %xmm1", 256),
        ("mixed", "pslld $1, %xmm0", "bsf %ebx, %esi", "nop", 0),
        ("memory", "nop", "nop", "mov (%rsp), %eax", 0),
        ("read", "psrld $1, %xmm0", "pslld $1, %xmm1", "mov (%rsp), %eax", 0),
    ):
        binary = assemble(root, "packed-" + name, f"""
    .text
    .global _start
_start:
    mov ${rounds}, %ecx
    mov $3, %ebx
    pxor %xmm0, %xmm0
    jmp head
head:
    pxor %xmm1, %xmm1
    {left}
    {right}
    {other}
    test %ebx, %ebx
    jz fail
    nop
    dec %ecx
    jnz head
    xor %edi, %edi
    mov $60, %eax
    syscall
fail:
    ud2
""")
        sample = check_modes(args, "packed-" + name, binary, 7 + 9 * rounds)["activity"]
        samples[name] = sample
        baseline = samples["memory" if name in ("read", "memory") else "plain"]
        if sample["pressure_x128"] != baseline["pressure_x128"] + regular * extra:
            raise ValueError(f"{name}: {regular} packed heads, expected {extra} extra, got {sample}")
        print(name, "packed shift pressure", sample["pressure_x128"])

    # The two loads have no loop-carried address dependence. Vary
    # the widths and sources of two writes in the conditional block.
    heads = loop_samples(4, 8, rounds, 6)
    for name, left, right, extra in (
        ("wide", "mov %eax", "mov %edx", 0),
        ("mixed", "mov %al", "mov %edx", 0),
        ("byte", "mov %al", "mov %dl", 171),
        ("half", "mov %ax", "mov %dx", 171),
        ("literal", "movb $7", "mov %dl", 0),
    ):
        binary = assemble(root, "writes-" + name, f"""
    .text
    .global _start
_start:
    mov ${rounds}, %ecx
    lea source(%rip), %rbx
    lea result(%rip), %rbp
    jmp head
head:
    movzwl (%rbx), %eax
    movzwl 2(%rbx), %edx
    {left}, (%rbp)
    {right}, 4(%rbp)
    test %eax, %eax
    jz fail
    dec %ecx
    jnz head
    cmpb $7, (%rbp)
    jne fail
    cmpb $9, 4(%rbp)
    jne fail
    xor %edi, %edi
    mov $60, %eax
    syscall
fail:
    ud2
    .data
source: .short 7, 9
result: .quad 0
""")
        sample = check_modes(args, "writes-" + name, binary, 11 + 8 * rounds)["activity"]
        if name == "wide":
            wide = sample["pressure_x128"]
        if sample["pressure_x128"] != wide + heads * extra:
            raise ValueError(f"{name}: {heads} heads, expected {extra} per head, got {sample}")
        print(name, "narrow write pressure", sample["pressure_x128"])

    # A computed vector address shares the second field with the
    # sustained group. Whether the base survives cannot erase the
    # cost of repeated narrow stores.
    heads = loop_samples(6, 9, rounds, 7)
    for name, left, right, extra in (
        ("wide", "mov %eax", "mov %edx", 0),
        ("byte", "mov %al", "mov %dl", 146),
    ):
        name = "vector-writes-" + name
        binary = assemble(root, name, f"""
    .text
    .global _start
_start:
    mov ${rounds}, %ecx
    lea source(%rip), %rdi
    lea result(%rip), %rsi
    mov $7, %eax
    mov $9, %edx
    jmp head
head:
    lea (%rdi,%rax,4), %rbx
    movdqu (%rbx), %xmm0
    movdqu 16(%rbx), %xmm1
    {left}, (%rsi)
    {right}, 4(%rsi)
    test %ecx, %ecx
    jz fail
    dec %ecx
    jnz head
    cmpb $7, (%rsi)
    jne fail
    cmpb $9, 4(%rsi)
    jne fail
    xor %edi, %edi
    mov $60, %eax
    syscall
fail:
    ud2
    .bss
source: .skip 64
result: .skip 8
""")
        sample = check_modes(args, name, binary, 13 + 9 * rounds)["activity"]
        if not extra:
            wide = sample["pressure_x128"]
        if (sample["addresses"] != heads or sample["regions"] != 1
                or sample["pressure_x128"] != wide + heads * extra):
            raise ValueError(f"{name}: {heads} heads, expected {extra} per head, got {sample}")
        print(name, "narrow write pressure", sample["pressure_x128"])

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
    # The six-instruction loop contains three control transfers.
    # A matched path adds round(128 * 3 * 7 / 6) to every member.
    # Derive all raw and discounted changes from the sampled ordinals.
    for mask, activity in enumerate(seen):
        last = learned = None
        changes = periodic = pressure = addresses = latch = 0
        for index, (target, phase) in enumerate(sample_targets(6 + 6 * rounds)):
            step, offset = divmod(target - 3, 6)
            if not 0 <= step < rounds:
                pressure += 43  # three startup or exit instructions
                continue
            # TEST group, one JMP, two instructions in the latch.
            pressure += 128 if offset <= 3 else 64
            latch += offset >= 4
            active = learned is not None and index - learned <= 512
            if active:
                pressure += 448
            if offset <= 2:
                addresses += 1
                taken = not ((rounds - step) & mask)
                if last is not None and last != taken:
                    changes += 1
                    periodic += active
                last = taken
                if phase % 16 == 0 and rounds - step > 32:
                    learned = index
        # Before recognition, retain the one-bit parity surcharge and
        # the shorter direct-read allowance for the next bit.
        pressure += (changes - periodic) * (1920 if mask == 1 else 1536)
        expected = dict(changes=changes, periodic_changes=periodic, pressure_x128=pressure,
                        addresses=addresses, regions=1, branch_pairs=addresses + latch - 2,
                        indirect=0, divides=0, excess_x4=0)
        if (mask and not 0 < periodic < changes) or any(activity[k] != v for k, v in expected.items()):
            raise ValueError(f"mask {mask}: expected {expected}, got {activity}")
        print("read branch", mask, expected)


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
    # yields 21 and the unsigned quotient is seven. Keep all vector
    # registers live across hits, promotions and evictions.
    loads, checks, data = vector_guards()
    rounds = 1 << 19
    for name, pages, stride in (("one-page", 1, 1 << 24), ("two-pages", 2, 1 << 24),
                                ("eight-pages", 8, 1 << 22)):
        mask = (pages - 1) * stride
        binary = assemble(root, name, f"""
    .text
    .global _start
_start:
    {chr(10).join(loads)}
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
    {chr(10).join(checks)}
    mov $60, %eax
    syscall
failed:
    ud2
    .bss
    .balign 4096
table:
    .skip {mask + 8}
    {chr(10).join(data)}
""")
        subprocess.run([binary], check=True, timeout=10)
        instructions = 11 + len(loads) + len(checks) + 9 * rounds
        sample = check_modes(args, name, binary, instructions)["activity"]
        addresses, regions = sample["addresses"], sample["regions"]
        expected = regions == pages if pages <= 4 else 0.35 * addresses < regions < 0.65 * addresses
        if (addresses < 700 or not expected or
                abs(sample["divides"] - loop_samples(6 + len(loads), 9, rounds, 8)) > 2 or
                any(abs(sample[k] - addresses) > 2 for k in ("blocks", "indirect"))):
            raise ValueError(f"{name}: unexpected memory sample {sample}")
        print(name, "region replacements", regions, "/", addresses)


def check_input_phase(args, root):
    # Test a chosen instruction total on either side of each transition.
    # Each delay iteration is one tiny block. Loop length cannot affect
    # the mapping from an instruction position to a sampled block count.
    def delay(count):
        assert count >= 3
        return (f"mov ${(count - 1) // 2}, %r10d\n1: dec %r10d\njnz 1b\n"
                + ("nop\n" if count % 2 == 0 else ""))

    def fixture(mode, first, end):
        # Include the syscall in 'first'. Check each result before moving on.
        fd = "mov %eax, %edi" if mode == "other" else "xor %edi, %edi"
        if mode == "upper":
            fd = "movabs $0x100000000, %rdi"  # Linux consumes the low 32 bits.
        dup = "mov $32, %eax\nxor %edi, %edi\nsyscall\n" if mode == "other" else ""
        vector = mode == "readv"
        fault = mode in ("fault", "retry")
        expect = -14 if fault else 0 if mode == "eof" else 1
        lead = delay(first - 5 - (3 if dup else 0)) + dup
        code = f"""{lead}{fd}
            mov ${19 if vector else 0}, %eax
            {"mov $1, %esi" if fault else "lea vector(%rip), %rsi" if vector else "lea byte(%rip), %rsi"}
            mov $1, %edx
            syscall
            cmp ${expect}, %rax
            jne failed
        """
        charged = first + 2
        if mode in ("retry", "again"):
            code += delay(8192 - 7) + """
            xor %edi, %edi
            xor %eax, %eax
            lea byte(%rip), %rsi
            mov $1, %edx
            syscall
            cmp $1, %rax
            jne failed
            """
            charged += 8192
        return assemble(root, "input-phase", f"""
            .text
            .global _start
        _start:
            {code}
            {delay(end - charged - 3)}
            xor %edi,%edi
            mov $60,%eax
            syscall
        failed:
            mov $1,%edi
            mov $60,%eax
            syscall
            .section .rodata
        vector: .quad byte, 1
            .bss
        byte: .skip 1
        """)

    def check(mode, first, end, count):
        binary = fixture(mode, first, end)
        label = f"input-phase-{mode}-{first}-{end}"
        readings = [report_for(args, label, binary, live, stdin=b"" if mode == "eof" else b"AB")
                    for live in (False, True)]
        for report in readings:
            observed = report["instructions"], report["activity"]["blocks"]
            if observed != (end, count):
                raise ValueError(f"{label}: work and samples {observed}, expected {(end, count)}")
        for key in ("activity", "locality", "rep_locality"):
            if readings[0][key] != readings[1][key]:
                raise ValueError(f"{label}: live clock changed {key}")

    # Neither moving the read by one instruction nor reading exactly on
    # the second sample can remove an observation from a short program.
    for first in (4095, 4096, 4097):
        check("read", first, 6000, 2)
    for mode, first in (("fault", 4096), ("eof", 4096), ("other", 4096),
                        ("read", 2048), ("readv", 4095), ("again", 4095)):
        for end in (28500, 30208, 32000):
            check(mode, first, end, len(list(sample_positions(end))))
    # The same pending target leaves 2049 or 2048 instructions after
    # the read. Both cases clamp some gaps but in opposite directions.
    for first, targets in (
            (5631, [7680, 11779, 16386, 20993, 25600, 30207]),
            (5632, [7680, 11280, 15495, 19152, 23040, 26624, 30208])):
        for previous, target in enumerate(targets, 2):
            check("read", first, target, previous)
            check("read", first, target + 1, previous + 1)
    # The prior targets through the first pending sample stay in place.
    # Count the intervening steps independently of their precise spacing.
    for mode, first in (("read", 4096), ("readv", 4097), ("readv", 7680),
                        ("upper", 8873), ("again", 17321), ("retry", 22991)):
        success = first + (8192 if mode == "retry" else 0)
        prior, target = next((i, t) for i, t in enumerate(sample_positions(success + 4608))
                             if t >= success)
        count = prior + (6 if target - success <= 2048 else 5)
        aligned = success + 6 * 4096
        for delta, extra in ((0, 0), (1, 1), (3584, 1), (3585, 2)):
            check(mode, first, aligned + delta, count + extra)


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
        # Two reads with an output adjacent to one of them. Retain
        # either continuation even when the adjacent load comes first.
        ("adjacent-first", "nop", "prefix",
         "mov (%rbx,%rcx,4), %eax; mov (%r10,%rcx,4), %r8d; mov %r8d, 4(%rbx,%rcx,4)", True),
        ("adjacent-last", "nop", "prefix",
         "mov (%r10,%rcx,4), %r8d; mov (%rbx,%rcx,4), %eax; mov %r8d, 4(%rbx,%rcx,4)", True),
        ("adjacent-other", "nop", "prefix",
         "mov (%rbx,%rcx,4), %eax; mov (%r10,%rcx,4), %r8d; mov %eax, 4(%r10,%rcx,4)", True),
        ("adjacent-mismatch", "nop", "prefix",
         "mov (%rbx,%rcx,2), %eax; mov (%r10,%rcx,4), %r8d; mov %r8d, 4(%rbx,%rcx,2)", False),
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
        # A NOP before the loop target can consume a sample, but the
        # hop is eligible only from the target through its branch.
        skip = int(target == "inner")
        pairs = sum(6 <= pos < 6 + length * rounds and skip <= (pos - 6) % length < 4
                    for pos in sample_positions(9 + length * rounds)) if matched else 0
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


def check_chain_pages(args, root):
    # The same two records alternate in both directions. After the
    # first observed hop each page bucket is warm. Exactly one span
    # aliases the two buckets, and two independent chains never pay.
    rounds = 1 << 16
    span = 16 << 20
    hops = loop_samples(6, 4, rounds, 4)
    for gap, parallel, cost in (
        (16384 - 8, False, 0),
        (16384, False, 0),
        (65536, False, 0),
        (262144, False, 0),
        (524288, False, 0),
        (524288, True, 0),
        ((1 << 20) - 8, False, 0),
        (1 << 20, False, 0),
        ((8 << 20) - 8, False, 0),
        (8 << 20, False, 0),
        (span - 8, False, 0),
        (span, False, 1024),
        (span + 4096, False, 2048),
        (span + 4096, True, 0),
    ):
        name = f"chain-pages-{gap}-{'parallel' if parallel else 'serial'}"
        second = "mov (%rdi), %rdi" if parallel else "nop"
        exe = assemble(root, name, f"""
    .text
    .global _start
_start:
    lea nodes(%rip), %rbx
    lea nodes+{gap}(%rip), %rdi
    mov %rdi, (%rbx)
    mov %rbx, (%rdi)
    mov ${rounds}, %ecx
    jmp again
again:
    mov (%rbx), %rbx
    {second}
    dec %ecx
    jne again
    cmp %rbx, (%rdi)
    setne %dil
    movzbl %dil, %edi
    mov $60, %eax
    syscall
    .bss
    .balign 4096
nodes: .skip {gap + 8}
""")
        report = check_modes(args, name, exe, 6 + 4 * rounds + 5)
        sample = report["activity"]
        field = "parallel" if parallel else "serial"
        # This two-node rotation has a hot working set even when
        # the two records are megabytes apart. Keep every raw hop.
        # Four samples now confirm reuse even above the wide threshold.
        if (hops < 4 or report["locality"][field + "_far"] != hops
                or sample["bounded_hops"] != (0 if parallel else hops - 3)
                or sample["load_delay_x4"] != cost):
            raise ValueError(f"{name}: expected {hops} far pairs and delay {cost}, got {report}")


def check_link_delay(args, root):
    # Four instructions through the call, one return and two latch ops.
    # Links point back to the first node. Store into a separate field so
    # every visit traverses exactly the same two pointers.
    rounds = 1 << 16
    reads = loop_samples(6, 7, rounds, 4)
    for kind, delta, offset, cycles in (
        ("adjacent", 64, 0, 0), ("below", 524288 - 8, 0, 8),
        ("backwards", -524288, 0, 16), ("limit", 1 << 24, 0, 256),
        ("different-field", 524288, 8, 0),
    ):
        name = "link-delay-" + kind
        binary = assemble(root, name, f"""
    .text
    .global _start
_start:
    lea nodes+{max(-delta, 0)}(%rip), %rbx
    lea nodes+{max(delta, 0)}(%rip), %rdx
    mov %rdx, (%rbx)
    mov %rbx, {offset}(%rdx)
    mov ${rounds}, %ecx
    jmp again
again:
    mov (%rbx), %rdi
    mov {offset}(%rdi), %rax
    mov %rax, 8(%rbx)
    call leaf
    dec %ecx
    jne again
    cmp %rbx, 8(%rbx)
    setne %dil
    movzbl %dil, %edi
    mov $60, %eax
    syscall
leaf:
    ret
    .bss
    .balign 4096
nodes:
    .skip {abs(delta) + 16}
""")
        sample = check_modes(args, name, binary, 6 + 7 * rounds + 5)["activity"]
        # Both ends are hot after the first sample. Each new page
        # contributes cycles * 16 / 4 once, even for the 16 MiB gap.
        expected = dict(addresses=reads, regions=1, indirect=reads, load_delay_x4=8 * cycles)
        if not reads or any(sample[k] != v for k, v in expected.items()):
            raise ValueError(f"{name}: expected {expected}, got {sample}")
        print(name, reads, "samples, delay", sample["load_delay_x4"])


def check_tested_links(args, root):
    # Two live addresses far apart. Even in a long run, only their
    # first appearances can miss. An old base is not evidence that
    # the loaded value was used for an address on the next visit.
    rounds = 1 << 17
    for kind in ("immediate", "carried", "unused", "clobbered", "different", "narrow", "adjacent"):
        name = "tested-link-" + kind
        gap = 64 if kind == "adjacent" else 1 << 22
        dst = "%ecx" if kind == "narrow" else "%rcx"
        test = "%rbx" if kind == "different" else dst
        read = "%rbx" if kind in ("carried", "unused") else "%rcx"
        assign = "%rbx" if kind == "unused" else "%rcx"
        binary = assemble(root, name, f"""
    .text
    .global _start
_start:
    lea nodes(%rip), %rbx
    lea nodes+{gap}(%rip), %r12
    mov %r12, (%rbx)
    mov %rbx, (%r12)
    mov ${rounds}, %edx
    jmp again
again:
    mov (%rbx), {dst}
    {"mov %r12, %rcx" if kind == "clobbered" else "nop"}
    test {test}, {test}
    jz failed
    mov 8({read}), %rdi
    mov {assign}, %rbx
    dec %edx
    jnz again
    xor %edi, %edi
    mov $60, %eax
    syscall
failed:
    ud2
    .bss
    .balign 4096
nodes:
    .skip {gap + 16}
""")
        activity = check_modes(args, name, binary, 6 + 8 * rounds + 3)["activity"]
        expected = 2 * (16 * 128 // 4) if kind in ("immediate", "carried") else 0
        if activity["load_delay_x4"] != expected:
            raise ValueError(f"{name} expected {expected} units of load delay, got {activity}")

    # RCX and R12 hold the same pointer. Only an actual use of RCX
    # can confirm the tested link. The conditional after the reads
    # stops the next loop visit from confirming a carried pointer.
    for kind, other, compare in (
        ("first", "%rcx", "cmp %edi, %eax"),
        ("second", "%rcx", "cmp %eax, %edi"),
        ("unused", "%r12", "cmp %edi, %eax"),
    ):
        name = "tested-comparison-" + kind
        binary = assemble(root, name, f"""
    .text
    .global _start
_start:
    lea nodes(%rip), %rbx
    lea nodes+4194304(%rip), %r12
    mov %r12, (%rbx)
    mov ${rounds}, %edx
    jmp again
again:
    mov (%rbx), %rcx
    test %rcx, %rcx
    jz failed
    mov 8(%r12), %edi
    mov 8({other}), %eax
    {compare}
    jne failed
    dec %edx
    jnz again
    xor %edi, %edi
    mov $60, %eax
    syscall
failed:
    ud2
    .bss
    .balign 4096
nodes:
    .skip 4194320
""")
        activity = check_modes(args, name, binary, 5 + 9 * rounds + 3)["activity"]
        expected = (16 * 128 + 1) // 3 if other == "%rcx" else 0
        if activity["load_delay_x4"] != expected:
            raise ValueError(f"{name} expected {expected} units of load delay, got {activity}")
        print(name, expected)


def check_constant_rows(args, root):
    # A linear address calculation feeds the next row. The two offset
    # values are far apart, but each line can be cold only once here.
    rounds = 1 << 16
    for kind in ("direct", "checked", "single", "near", "partial", "wrong", "reset", "extra"):
        name = "fixed-row-" + kind
        state = 2 if kind == "near" else 1 << 18
        single = kind == "single"
        guarded = kind != "direct"
        pad = (2 if guarded else 0) + (2 if kind == "extra" else 0)
        body = 8
        gap = 3
        binary = assemble(root, name, f"""
    .text
    .global _start
_start:
    lea table(%rip), %rdi
    movl ${state}, (%rdi)
    xor %r9d, %r9d
    mov ${state + 1}, %r11d
    xor %ecx, %ecx
    mov ${rounds}, %edx
    jmp again
again:
    {"cmp %r11, %rcx; jae fail" if guarded else ""}
    {"nop" if single else "mov (%rsp), %r9"}
    xor %r9d, %r9d
    lea (,%rcx,2), %rax
    {"add %cx, %ax" if kind == "partial" else "add %rcx, %rax"}
    lea (%rdi,%rax,8), %rax
    mov (%rax,%r9,4), %ecx
    {"cmp %r11, %r9" if kind == "wrong" else "cmp %r11, %rcx"}
    jae fail
    {"xor %ecx, %ecx" if kind == "reset" else "nop"}
    {"cmp %r11, %rcx; jae fail" if kind == "extra" else ""}
    dec %edx
    jnz again
    xor %edi, %edi
    mov $60, %eax
    syscall
fail:
    ud2
    .bss
    .balign 4096
table:
    .skip {24 * state + 16}
""")
        sample = check_modes(args, name, binary, 7 + (body + gap + pad) * rounds + 3)["activity"]
        delay = 2 * ((16 * 128 + body // 2) // body) if kind in ("direct", "checked", "single") else 0
        if sample["load_delay_x4"] != delay:
            raise ValueError(f"{name} expected {delay} units of load delay, got {sample}")


def check_copied_rows(args, root):
    # The load can write the row directly or pass it through a copy
    # on the taken edge. Both far rows are cold only on their first visit.
    rounds = 1 << 16
    for kind in ("direct", "copied", "unchecked", "outer", "near", "missing", "reverse", "partial",
                 "base", "insert"):
        name = "copied-row-" + kind
        gap = 2 if kind == "near" else 1 << 20
        rows = gap + rounds + 2
        out = "%r8d" if kind == "direct" else "%r13d"
        copy = {"missing": "nop", "reverse": "mov %r8d, %r13d",
                "partial": "mov %r13w, %r8w"}.get(kind, f"mov {out}, %r8d")
        guard = "cmp %r12, %r8; jae fail"
        if kind == "unchecked":
            guard = ""
        elif kind == "base":
            # Identical columns hide a changed base from a value-only check.
            guard = "xor $4, %r15; jz fail"
        # On an empty slot insert a fresh child in the opposite half.
        # Every visit then takes the fall-through edge before the copy.
        child = 0 if kind == "insert" else gap + 1
        binary = assemble(root, name, f"""
    .text
    .global _start
_start:
    lea table(%rip), %r15
    movl ${child}, 8(%r15)
    movl ${child}, 12(%r15)
    movl $1, {8 * (gap + 1)}(%r15)
    movl $1, {8 * (gap + 1) + 4}(%r15)
    mov ${rows}, %r12d
    mov $1, %r8d
    mov ${0 if kind == "base" else 0x56c12879}, %ebx
    mov ${rounds + 1}, %ebp
    jmp check
    {"outer: jmp finish" if kind == "outer" else ""}
next:
    {copy}
    dec %ebp
    cmp $1, %ebp
    jbe {"outer" if kind == "outer" else "finish"}
check:
    {guard}
    lea -2(%rbp), %ecx
    xor %eax, %eax
    bt %ecx, %ebx
    setb %al
    lea (%r15,%r8,8), %rcx
    mov (%rcx,%rax,4), {out}
    test {out}, {out}
    jne next
    mov %r8d, %r13d
    xor ${gap}, %r13d
    inc %r13d
    mov %r13d, (%rcx,%rax,4)
    jmp next
finish:
    cmp ${rounds + 1 if kind == "insert" else 1}, %r8d
    jne fail
    xor %edi, %edi
    mov $60, %eax
    syscall
fail:
    ud2
    .bss
    .balign 4096
table:
    .skip {8 * rows}
""")
        body = 8
        step = body + 4 + (2 if guard else 0) + (5 if kind == "insert" else 0)
        total = 10 + step * rounds + 5 + int(kind == "outer")
        activity = check_modes(args, name, binary, total)["activity"]
        far = kind in ("direct", "copied", "unchecked", "outer")
        expected = 2 * ((16 * 128 + body // 2) // body) if far else 0
        if activity["load_delay_x4"] != expected:
            raise ValueError(f"{name} expected {expected} units of load delay, got {activity}")


def check_record_rows(args, root):
    # Start the first read at sample 4096. The second visit confirms
    # the hop, before any other sample can contribute a delay. Both
    # fields use the same selector. Payloads sum to ten only if the
    # successor was visited, even in the equal-value negative controls.
    for kind in ("copy", "stack", "reverse", "near", "wrong", "slot", "partial", "narrow",
                 "reset", "extra", "base", "outside", "latch-read", "atomic"):
        name = "record-row-" + kind
        target = 3 if kind == "near" else (1 << 18) + 1
        stack = kind in ("stack", "slot", "narrow", "latch-read")
        selector = 2 if kind == "outside" else 1
        source = "%r12d" if kind == "wrong" else "%r13d"
        field = "%r13w" if kind == "partial" else "%r13d"
        spill = "%r13w" if kind == "narrow" else "%r13d"
        offset = 12 if kind == "slot" else 8
        change = 16 if kind == "base" else 0
        loads = [f"mov (%r8,%rcx,8), {field}", "mov 4(%r8,%rcx,8), %r9d"]
        if kind == "reverse":
            loads.reverse()
        guard = f"""
next:
    mov {source}, %r8d
    cmp $1, %ebp
    jb fail
"""
        latch = f"""
next:
    mov {offset}(%rsp), %r8d
    {"cmpl $0, (%r15)" if kind == "latch-read" else "cmp $1, %ebp"}
    jae read
"""
        binary = assemble(root, name, f"""
    .text
    .global _start
_start:
    sub $16, %rsp
    lea table(%rip), %r15
    movl ${target}, {16 + 8 * selector}(%r15)
    movl $3, {20 + 8 * selector}(%r15)
    movl $7, {16 * target + change + 8 * selector + 4}(%r15)
    mov ${target}, %r12d
    mov ${target ^ 1}, %r13d
    mov %r13d, 8(%rsp)
    mov %r12d, 12(%rsp)
    mov $1, %r8d
    mov ${selector}, %ecx
    xor %r10d, %r10d
    mov $2, %ebp
    mov $2040, %edx
pad:
    dec %edx
    jnz pad
    nop
    jmp read
    {"" if stack else guard}
read:
    shl $4, %r8
    add %r15, %r8
    {loads[0]}
    {"mov 12(%rsp), %edx" if kind == "extra" else ""}
    {loads[1]}
    {f"mov {spill}, 8(%rsp)" if stack else ""}
    {"lock incq 8(%rsp)" if kind == "atomic" else ""}
    {"mov %r12d, %r13d" if kind == "reset" else ""}
    {"add $16, %r15" if change else ""}
    add %r9d, %r10d
    dec %ebp
    jnz next
    cmp $10, %r10d
    setne %dil
    movzbl %dil, %edi
    mov $60, %eax
    syscall
    {latch if stack else ""}
fail:
    ud2
    .bss
    .balign 4096
table:
    .skip {16 * target + change + 8 * (selector + 1)}
""")
        body = 7 + stack + (kind in ("extra", "reset", "base", "atomic"))
        activity = check_modes(args, name, binary, 4096 + 2 * body + 3 + 5)["activity"]
        expected = (16 * 128 + body // 2) // body if kind in ("copy", "stack", "reverse") else 0
        if activity["load_delay_x4"] != expected:
            raise ValueError(f"{name} expected {expected} units of load delay, got {activity}")


def check_carried_table_rows(args, root):
    # The read at 4096 is the only sampled trip. Column one selects
    # the same values even when the shift permits out-of-row columns.
    # Both rows point to the second row. Check its score as well as
    # the final index so an equal-value replacement cannot skip a hop.
    for kind in ("record", "record-add", "record-wide", "record-near", "record-base", "record-mixed",
                 "split", "split-wide", "split-near", "split-other", "split-partial", "split-reset"):
        name = "carried-table-" + kind
        split = kind.startswith("split")
        width, column = (16, 4) if split else (32, 8)
        target = 2 if kind.endswith("-near") else 1 + (1 << 22) // width
        change = width if kind == "record-base" else 0
        shift = 29 if kind.endswith("-wide") else 30
        score, offset = ("%r14", 4) if split else ("%r15", 12)
        guard = """
next:
    cmp %rbx, %r8
    jae fail
    cmp %rdi, %r8
    jae fail
"""
        body = ["mov %r13d, %ecx", f"shr ${shift}, %ecx"]
        if split:
            body += ["shl $4, %r8", "lea (%r8,%r15), %r11", "shl $2, %rcx",
                     "mov (%rcx,%r11), %edx", "add %r14, %r8"]
            if kind == "split-reset":
                body.append("mov $4, %ecx")
            body += ["mov (%rcx,%r8), %r9d", "add %r9d, %r10d"]
            if kind == "split-partial":
                body.append("mov %r12w, %dx")
            body.append("mov %r12, %r8" if kind == "split-other" else "mov %rdx, %r8")
        else:
            if kind == "record-mixed":
                # Adding another entry register, even a zero, loses the original row.
                body += ["mov %r8d, %r8d", "add %r14, %r8", "mov %r8d, %r8d"]
            ptr, adjust = ("%r8", "add %r15, %r8") if kind == "record-add" else ("%r11", "lea (%r15,%r8), %r11")
            body += ["shl $5, %r8", adjust, f"mov 4({ptr},%rcx,8), %r9d",
                     f"mov ({ptr},%rcx,8), %r8d", "add %r9d, %r10d"]
            if change:
                body.append(f"add ${change}, %r15")
        body += ["dec %ebp", "jnz next" if split else "jnz read"]
        loop = "\n    ".join(body)
        binary = assemble(root, name, f"""
    .text
    .global _start
_start:
    lea table(%rip), %r15
    {"xor %r14d, %r14d" if kind == "record-mixed" else "lea scores(%rip), %r14"}
    movl ${target}, {width + column}(%r15)
    movl ${target}, {target * width + change + column}(%r15)
    movl $3, {width + offset}({score})
    movl $7, {target * width + change + offset}({score})
    mov ${target}, %r12d
    lea 1(%r12), %rbx
    lea 2(%r12), %rdi
    mov ${1 << shift}, %r13d
    mov $1, %r8d
    xor %r10d, %r10d
    mov $2, %ebp
    mov $2040, %edx
pad:
    dec %edx
    jnz pad
    nop
    jmp read
    {guard if split else ""}
read:
    {loop}
    cmp %r12d, %r8d
    jne fail
    cmp $10, %r10d
    jne fail
    xor %edi, %edi
    mov $60, %eax
    syscall
fail:
    ud2
    .bss
    .balign 4096
table:
    .skip {width * (target + 1) + change}
scores:
    {f".skip {width * (target + 1)}" if split else ""}
""")
        n = len(body)
        activity = check_modes(args, name, binary, 4096 + 2 * n + 4 * split + 7)["activity"]
        expected = (16 * 128 + n // 2) // n if kind in ("record", "record-add", "split") else 0
        if activity["load_delay_x4"] != expected:
            raise ValueError(f"{name} expected {expected} units of load delay, got {activity}")


def check_row_recurrence(args, root):
    # A multiply and a column offset lead to a single read. Split
    # the loop with a carry check, or close it with a direct edge.
    rounds = 1 << 17
    for kind in ("direct", "split", "near", "replaced", "overwritten", "new-width"):
        name = "indexed-row-" + kind
        gap = 64 if kind == "near" else 1 << 22
        split = kind != "direct"
        binary = assemble(root, name, f"""
    .text
    .global _start
_start:
    lea table(%rip), %rdi
    movl ${gap // 8}, 4(%rdi)
    mov $2, %r12d
    mov $1, %r13d
    xor %ecx, %ecx
    xor %r9d, %r9d
    mov ${rounds}, %edx
    jmp again
again:
    imul %r12, %rcx
    lea (%rcx,%r13), %rax
    {"mov $1, %eax" if kind == "replaced" else "nop"}
    movslq (%rdi,%rax,4), %rcx
    {"xor %ecx, %ecx" if kind == "overwritten" else "add %rcx, %r9"}
    {"jc failed" if split else "nop"}
    {"xor $3, %r12" if kind == "new-width" else "nop"}
    dec %edx
    jnz again
    xor %edi, %edi
    mov $60, %eax
    syscall
failed:
    ud2
    .bss
    .balign 4096
table:
    .skip {gap + 16}
""")
        activity = check_modes(args, name, binary, 8 + 9 * rounds + 3)["activity"]
        expected = 0
        if kind == "direct":
            expected = 2 * ((16 * 128 + 4) // 9)
        elif kind in ("split", "near"):
            heads = loop_samples(8, 9, rounds, 6)
            cold = 2 if kind == "split" else 0
            expected = (heads - cold) * ((16 * 7 + 3) // 6) + cold * ((16 * 135 + 3) // 6)
        if activity["load_delay_x4"] != expected:
            raise ValueError(f"{name} expected {expected} units of load delay, got {activity}")


def check_scatter_delay(args, root):
    # Keep the two byte stores fixed while moving the last operand
    # around a power-of-two buffer. Replay the sampled page history
    # and the separation between successive observations of the site.
    rounds = 1 << 16
    head, width = 8, 12
    end = 4 + width * rounds
    visits = [(pos - 4) // width for pos in sample_positions(end)
              if pos >= 4 and (pos - 4) % width < head]
    for name, size, step, second, store, after in (
        ("same", 4096, 8, "mov %dl", "mov %eax", "nop"),
        ("short", 16384, 8, "mov %dl", "mov %eax", "nop"),
        ("moving", 8 << 20, 4096, "mov %dl", "mov %eax", "nop"),
        ("wide", 8 << 20, 4096, "mov %dx", "mov %rax", "nop"),
        ("one", 8 << 20, 4096, "mov %edx", "mov %eax", "nop"),
        ("small", 8 << 20, 4096, "mov %dl", "mov %ax", "nop"),
        ("lost", 8 << 20, 4096, "mov %dl", "mov %eax", "mov %rsi, %rsi"),
    ):
        name = "scatter-" + name
        exe = assemble(root, name, f"""
    .text
    .global _start
_start:
    lea table(%rip), %rdi
    xor %esi, %esi
    mov ${rounds}, %ecx
    jmp head
head:
    mov first(%rip), %eax
    mov second(%rip), %edx
    mov %al, (%rdi)
    {second}, 4(%rdi)
    {store}, 8(%rdi,%rsi)
    {after}
    test %ecx, %ecx
    jz fail
    add ${step}, %esi
    and ${size - 1}, %esi
    dec %ecx
    jne head
    cmpb $7, 8(%rdi)
    jne fail
    cmpb $9, 4(%rdi)
    jne fail
    xor %edi, %edi
    mov $60, %eax
    syscall
fail:
    ud2
    .section .rodata
first: .long 7
second: .long 9
    .bss
    .balign 4096
table: .skip {size + 16}
""")
        sample = check_modes(args, name, exe, end + 7)["activity"]
        pages = [[] for _ in range(256)]
        previous, cost = None, 0
        for i in visits:
            at = (step * i) % size
            page = at >> 12
            bucket = pages[page % 256]
            if page in bucket:
                bucket.remove(page)
            elif previous is not None and abs(at - previous) >= 4096:
                gap = abs(at - previous)
                cycles = 256 if gap >= 4194304 else 128 if gap >= 524288 else 64
                cost += 16 * cycles // head
            bucket.insert(0, page)
            del bucket[4:]
            previous = at
        expected = 0 if name.endswith(("-one", "-lost", "-small")) else cost
        if sample["load_delay_x4"] != expected or (size > 4096 and not cost):
            raise ValueError(f"{name}: expected {expected} delay, got {sample}")
        print(name, len(visits), "samples, delay", expected)


def check_layer_delay(args, root):
    # Four slots descend through tables eight pages apart. Each index
    # addresses a separate word of a page numbered by the setup loop.
    rounds = 1 << 16
    start = 3 + 6 * 304 + 4
    end = start + 21 * rounds
    visits = [(tick, (pos - start) // 21) for tick, pos in enumerate(sample_positions(end))
              if pos >= start and (pos - start) % 21 >= 13]
    moving = (24, 16, 8, 0)
    for kind, bases, shift, mask, step, other_step, dest in (
        ("moving", moving, 2, 31, 9, 9, "%edx"),
        ("lost-base", moving, 2, 31, 9, 9, "%edi"),
        ("kept-index", moving, 2, 31, 9, 9, "%eax"),
        ("first-only", moving, 2, 31, 9, 0, "%edx"),
        ("second-only", moving, 2, 31, 0, 9, "%edx"),
        ("fixed-base", (0, 0, 0, 0), 2, 31, 9, 9, "%edx"),
        ("fixed-index", moving, 2, 31, 0, 0, "%edx"),
        ("hot", moving, 0, 3, 8, 0, "%edx"),
    ):
        name = "layer-delay-" + kind
        slots = ", ".join(f"table+{4096 * b}" for b in bases)
        # Both lanes visit every value of their masks equally often.
        checksum = (rounds // 2) * (sum(bases) + mask * step + 31 * other_step)
        binary = assemble(root, name, f"""
    .text
    .global _start
_start:
    lea table(%rip), %rsi
    xor %ecx, %ecx
    jmp fill
fill:
    mov %ecx, (%rsi)
    mov %ecx, 4(%rsi)
    add $4096, %rsi
    inc %ecx
    cmp $304, %ecx
    jne fill
    lea slots(%rip), %rbp
    xor %r11d, %r11d
    xor %r9d, %r9d
    jmp indices
indices:
    mov %r11d, %r8d
    and $3, %r8d
    lea (%rbp,%r8,8), %r8
    mov %r11d, %ecx
    shr ${shift}, %ecx
    and ${mask}, %ecx
    imul ${1024 * step}, %ecx, %ecx
    mov %r11d, %edx
    shr $7, %edx
    and $31, %edx
    imul ${1024 * other_step}, %edx, %edx
    inc %edx
    jmp lookup
lookup:
    mov (%r8), %rdi
    mov (%rdi,%rcx,4), %ecx
    mov (%rdi,%rdx,4), {dest}
    add %ecx, %r9d
    add {dest}, %r9d
    inc %r11d
    cmp ${rounds}, %r11d
    jne indices
    cmp ${checksum}, %r9d
    setne %dil
    movzbl %dil, %edi
    mov $60, %eax
    syscall
    .section .rodata
    .balign 32
slots:
    .quad {slots}
    .bss
    .balign 4096
table:
    .skip 304 * 4096
""")
        # At most two of these pages map to any four-way set. A repeated
        # page is always hot, including the control where base + index
        # stays on page 24 despite large changes to both components.
        seen = set()
        delayed = 0
        prior_base = prior_indices = prior_tick = None
        moved = False
        for tick, visit in visits:
            base = bases[visit % 4]
            indices = (((visit >> shift) & mask) * step, ((visit >> 7) & 31) * other_step)
            changed = prior_base is not None and base != prior_base
            if moved and changed and tick - prior_tick <= 8:
                distant = {base + i for i, prev in zip(indices, prior_indices, strict=True)
                           if abs(i - prev) >= 8}
                delayed += len(distant - seen)
            seen.update(base + i for i in indices)
            prior_base, prior_indices, prior_tick, moved = base, indices, tick, changed
        sample = check_modes(args, name, binary, end + 5)["activity"]
        expected = dict(addresses=len(visits), regions=1, indirect=2 * len(visits),
                        load_delay_x4=delayed * (16 * 64 // 8))
        if (bool(delayed) != (kind not in ("fixed-base", "fixed-index", "hot"))
                or any(sample[k] != v for k, v in expected.items())):
            raise ValueError(f"{name}: expected {expected}, got {sample}")
        print(name, delayed, "distant pages in", len(visits), "samples, delay", sample["load_delay_x4"])


def comparison_pages():
    # The two indices rotate independently with a common base. Only
    # insertions in the four-way table replace an alternate entry.
    sets = [[] for _ in range(64)]
    alternate = [None] * 67

    def cold(page):
        group = sets[page % len(sets)]
        if page in group:
            group.remove(page)
            group.append(page)
            return False
        group.append(page)
        del group[:-4]
        key = page % len(alternate)
        hit = alternate[key] == page
        alternate[key] = page
        return not hit

    return cold


def check_record_bases(args, root):
    # Four instructions select a pair of positions. The next ten include
    # both scaled addresses and the branch. Vary the register holding
    # the final result and include a pair aliased by a displacement.
    rounds, pages = 1 << 16, 513
    start = 4 + 5 * pages + 4
    end = start + 14 * rounds
    visits = [(rounds - (pos - start) // 14) % 64 for pos in sample_positions(end)
              if pos >= start and (pos - start) % 14 >= 4]
    wide = [(8 * i, 8 * ((11 * i + 3) % 64)) for i in range(64)]
    duplicate = [(a, a) for a, _ in wide]
    for kind, pairs, extra in (
        ("wide", wide, 0), ("duplicate", duplicate, 0), ("displaced", duplicate, 1),
        ("evict", [(64 * (i % 8), 64 * ((i + 3) % 8)) for i in range(64)], 0),
        ("near", [(i % 8, b) for i, (_, b) in enumerate(wide)], 0),
        ("aliased", [(a, a + 1) for a, _ in wide], -1),
        ("surviving", wide, 0),
        ("lost-first", wide, 0), ("same-base", wide, 0),
    ):
        name = "record-bases-" + kind
        first = "%eax" if kind == "lost-first" else "%esi"
        base, last = ("%rax", "%eax") if kind == "same-base" else ("%rdx", "%edx")
        if kind == "surviving":
            last = "%ebx"
        shared = int(kind == "displaced")
        positions = ", ".join(str(1024 * p) for pair in pairs for p in pair)
        checksum = (rounds // 64) * sum(a + (a if kind == "same-base" else b) + extra + shared for a, b in pairs)
        binary = assemble(root, name, f"""
    .text
    .global _start
_start:
    lea table(%rip), %r9
    mov %r9, %rsi
    xor %eax, %eax
    jmp fill
fill:
    mov %eax, (%rsi)
    add $4096, %rsi
    inc %eax
    cmp ${pages}, %eax
    jne fill
    lea positions(%rip), %r8
    xor %r10d, %r10d
    mov ${rounds}, %ecx
    jmp next
next:
    mov %ecx, %eax
    and $63, %eax
    lea (%r8,%rax,8), %rdi
    jmp lookup
lookup:
    mov (%rdi), %eax
    mov 4(%rdi), %edx
    lea (%r9,%rax,4), %rax
    lea (%r9,%rdx,4), %rdx
    mov {4096 * shared}(%rax), {first}
    mov {4096 * extra}({base}), {last}
    add {first}, %r10d
    add {last}, %r10d
    dec %ecx
    jne next
    cmp ${checksum}, %r10d
    setne %dil
    movzbl %dil, %edi
    mov $60, %eax
    syscall
    .section .rodata
    .balign 4096
positions:
    .long {positions}
    .bss
    .balign 4096
table:
    .skip {pages * 4096}
""")
        # Alignment makes the set mapping a common rotation. The history
        # uses the bases without displacements, in program order, including
        # visits before two successive moves of at least eight pages.
        cold = comparison_pages()
        previous, moved, delay = None, False, 0
        for i in visits:
            a, b = pairs[i]
            far = previous is not None and abs(a - previous) >= 8
            misses = cold(a) + cold(b)
            if moved and far and kind not in ("lost-first", "same-base", "aliased"):
                delay += (16 * 64 * misses + 5) // 10
            previous, moved = a, far
        sample = check_modes(args, name, binary, end + 5)["activity"]
        expected = dict(addresses=len(visits), regions=1, indirect=2 * len(visits), load_delay_x4=delay)
        if (bool(delay) != (kind in ("wide", "duplicate", "displaced", "evict", "surviving"))
                or any(sample[k] != v for k, v in expected.items())):
            raise ValueError(f"{name}: expected {expected}, got {sample}")
        print(name, len(visits), "samples, delay", delay)


def check_indexed_updates(args, root):
    # Compare the two most recent *iterations* at each sample. A
    # frequently reused key at successive samples is insufficient.
    rounds = 1 << 18
    for direct, width in ((False, 7), (True, 5)):
        samples = [divmod(t - 5, width)[0] for t in sample_positions(10 + width * rounds)
                   if 5 <= t < 5 + width * (rounds - 1)]
        for run in (1, 4, 16, rounds):
            name = f"indexed-{'inc' if direct else 'mov'}-{run}"
            keys = root / f"{name}.keys"
            pattern = bytes(4 * run) + b"\x01\x00\x00\x00" * run
            keys.write_bytes((pattern * max(rounds // (2 * run), 1))[:4 * rounds])
            streak = charged = 0
            for visit in samples:
                streak = streak + 1 if visit % run else 0
                charged += streak >= 6
            controls = []
            for separate in (True, False):
                # The extra address register in the INC arm is unused.
                # Both arms read the same key stream and verify the result.
                kernel = ("incl (%r11,%rax,4)" if direct else
                          "mov (%r10,%rax,4), %edx\n    inc %edx\n    mov %edx, (%r11,%rax,4)")
                count = rounds if run == rounds else rounds // 2
                expected = 1 if separate and not direct else count
                binary = assemble(root, f"{name}-{int(separate)}", f"""
    .global _start
    .text
_start:
    lea keys(%rip), %rsi
    mov ${rounds}, %ecx
    lea counters+{64 * separate}(%rip), %r10
    lea counters(%rip), %r11
    jmp again
again:
    mov (%rsi), %eax
    {kernel}
    add $4, %rsi
    dec %ecx
    jnz again
    cmpl ${expected}, (%r11)
    setne %dil
    movzbl %dil, %edi
    mov $60, %eax
    syscall
    .bss
    .balign 4096
counters:
    .skip 128
    .section .rodata
    .balign 4096
keys:
    .incbin "{keys}"
""")
                report = check_modes(args, name, binary, 10 + width * rounds)
                sample = report["activity"].copy()
                if sample["indirect"] != len(samples) or sample["excess_x4"]:
                    raise ValueError(f"{name}: unexpected sample {sample}")
                due = charged if direct or not separate else 0
                sample["pressure_x128"] -= due * ((128 * (24 - width) + width // 2) // width)
                controls.append((sample, report["locality"]))
            if controls[0] != controls[1]:
                raise ValueError(f"{name}: unequal adjusted controls {controls}")
            # One initial five-instruction entry, then two reads per loop.
            base = (128 + 2) // 5 + len(samples) * ((128 * 5 + width // 2) // width)
            if controls[0][0]["pressure_x128"] != base:
                raise ValueError(f"{name}: unexpected adjusted pressure {controls[0]}")
            print(name, len(samples), "samples,", charged, "confirmed")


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


def check_vector_reduction(args, root):
    # Each reset replaces one NOP. Clearing after extraction leaves
    # the current scalar intact, but the next pass starts from zero.
    # The high XMM registers also exercise bits above the low byte.
    rounds = 1 << 16
    clear = "pxor %xmm9, %xmm9"
    cases = [(n, width, "carry", "\n    ".join(["nop"] * (n - 5)), "", 3 * rounds)
             for n, width in ((5, 4), (6, 4), (7, 8), (8, 4))]
    cases += [(6, 4, "reset", "movd %ecx, %xmm9", "", 4),
              (6, 4, "clear-before", clear, "", 3),
              (6, 4, "clear-after", "", clear, 3)]
    for n, size, mode, before, after, answer in cases:
        name = f"vector-reduction-{n}-{mode}"
        suffix, result = ("d", "%eax") if size == 4 else ("q", "%rax")
        binary = assemble(root, name, f"""
    .text
    .global _start
_start:
    lea table-{size}(%rip), %rsi
    pxor %xmm9, %xmm9
    mov ${rounds}, %ecx
    jmp again
again:
    mov{suffix} (%rsi,%rcx,{size}), %xmm8
    {before}
    padd{suffix} %xmm8, %xmm9
    mov{suffix} %xmm9, {result}
    {after}
    dec %ecx
    jnz again
    cmp ${answer}, {result}
    setne %dil
    movzbl %dil, %edi
    mov $60, %eax
    syscall
    .section .rodata
    .balign 4096
table:
    .fill {rounds}, {size}, 3
""")
        a = check_modes(args, name, binary, 4 + n * rounds + 5)["activity"]
        # A single load costs two units plus one entry. Pressure uses
        # every loop hit, while only offsets 0..3 count residual excess.
        hits = loop_samples(4, n, rounds, n)
        extra = 8 - n if n in (6, 7) and mode == "carry" else 0
        # The four-instruction entry is always sampled. The six-op
        # variant also has a target in the five-instruction exit.
        exit_hit = any(t >= 4 + n * rounds for t in sample_positions(4 + n * rounds + 5))
        pressure = 32 + 26 * exit_hit + hits * ((128 * (3 + extra) + n // 2) // n)
        expected = dict(addresses=hits, branch_pairs=hits - 1, changes=0,
                        excess_x4=extra * loop_samples(4, n, rounds, 4), pressure_x128=pressure)
        if not hits or any(a[k] != v for k, v in expected.items()):
            raise ValueError(f"{name}: expected {expected}, got {a}")


def check_scalar_stores(args, root):
    rounds = 1 << 16

    def exercise(name, arithmetic, bound, *, destination="%r8", other=False, distance=4, before="",
                 step="inc %rbx", first=0, stop=rounds, index="%rbx", suffix="", bits=32, reads=1,
                 signed=False, copy_step=0):
        table = "other" if other else "source"
        value, size = {8: ("%al", 1), 16: ("%ax", 2), 32: ("%eax", 4), 64: ("%rax", 8)}[bits]
        load = {8: "movsbl" if signed else "movzbl", 16: "movswl" if signed else "movzwl"}.get(bits, "mov")
        result = "%eax" if bits < 32 else value
        body = [before, f"{load} (%r8,{index},{size}), {result}", *arithmetic,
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
        if copy_step:
            # The page-aligned arrays fit together without evictions.
            # A visit to a new output page costs two pressure units
            # when the read and write streams advance in lockstep.
            indexes = (first + copy_step * ((t - 4) // width) for t in targets)
            pages = {i * size // 4096 for i in indexes}
            expected.update(addresses=len(targets), regions=len(pages), write_evictions=0)
            if other:
                expected["pressure_x128"] += 256 * len(pages)
        if any(sample[k] != v for k, v in expected.items()):
            raise ValueError(f"{name}: {sample} expected {expected}")
        return sample

    add = ["add $1, %eax"] * 4
    # Four cycles of arithmetic plus six quarter cycles for forwarding.
    # A second read stream already contributes two quarter cycles.
    exercise("two-loads", add, 20, before="mov (%r9,%rbx,4), %edx", other=True, reads=2)
    # Extending reloads must consume the stored byte or word on the
    # next visit. Arithmetic independent of the store can still overlap.
    for name, width in (("byte", 1), ("word", 2)):
        opts = dict(bits=8 * width, distance=width)
        exercise(name, add, 50, **opts)
        exercise("signed-" + name, add, 54, signed=True, **opts)
        exercise(name + "-reverse", add, 50, bits=8 * width, distance=-width,
                 step="dec %rbx", first=rounds, stop=0)
        exercise(name + "-not-next", add, 16, bits=8 * width, distance=2 * width)
        exercise(name + "-overwritten", ["mov %ebx, %eax", *add], 0, **opts)
        exercise(name + "-alias", add, 50, destination="%r9", **opts)
        exercise(name + "-separate", add, 16, destination="%r9", other=True, **opts)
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
    exercise("plain-copy", [], 0, destination="%r9", other=True, distance=0, copy_step=1)
    exercise("plain-copy-reverse", [], 0, destination="%r9", other=True, distance=0, bits=64,
             step="dec %rbx", first=rounds - 1, stop=-1, copy_step=-1)
    exercise("plain-copy-alias", [], 0, destination="%r9", distance=0, copy_step=1)
    # Saturation of the carried path must not change the disjoint bound.
    deep = ["inc %eax"] * 55
    exercise("deep-alias", deep, 226, destination="%r9")
    exercise("deep-independent", deep, 118, destination="%r9", other=True)
    # A real count with the high bit set and two recorded streams
    # must never be decoded as the one-read address comparison.
    exercise("many-reads", ["mov (%r9,%rbx,4), %eax"] * 128, 0, destination="%r9", other=True, reads=129)


def check_division_visits(args, root):
    # Each input starts from the same positive value. The quotient
    # reaches zero on exactly the same iteration as the counter. A
    # 33-iteration run exceeds the bound by one, even at 64 bits.
    rounds = 1 << 16
    for length, predicate, signed in ((4, "rax", False), (7, "rcx", True),
                                       (32, "rax", False), (33, "rcx", False)):
        name = f"div-visits-{length}-{predicate}"
        divide = "cqto; idiv %rbx" if signed else "xor %edx, %edx; div %rbx"
        exe = assemble(root, name, f"""
    .text
    .global _start
_start:
    mov ${rounds}, %r8d
    mov $2, %ebx
    jmp outer
outer:
    mov ${1 << (length - 1)}, %rax
    mov ${length}, %ecx
    jmp inner
inner:
    {divide}
    dec %ecx
    test %{predicate}, %{predicate}
    jnz inner
    dec %r8d
    jnz outer
    xor %edi, %edi
    mov $60, %eax
    syscall
""")
        width = 3 + length * 5 + 2
        instructions = 6 + rounds * width
        activity = check_modes(args, name, exe, instructions)["activity"]
        pressure, divides, excess, discounted = 0, 0, 0, 0
        last = None
        for index, (target, phase) in enumerate(sample_targets(instructions)):
            if target < 3 or target >= instructions - 3:
                pressure += 43
                continue
            offset = (target - 3) % width
            if offset < 3:
                pressure += 43
                continue
            if offset >= width - 2:
                pressure += 64
                continue
            trip, pos = divmod(offset - 3, 5)
            divides += 1
            # A sign extension adds one cycle to the unadjusted recurrence.
            residual = 39 if signed else 35
            charged = residual
            if last is not None and index - last <= 512:
                # At these lengths the five-cycle issue floor binds.
                residual = 15
                charged = 15 - (15 * (160 - length * 5) + 80) // 160
                discounted += 1
            pressure += (128 * (1 + charged) + 2) // 5
            if pos < 4:
                excess += residual
            if trip == length - 1 and phase % 8 == 0 and length <= 32:
                last = index
        if bool(discounted) != (length <= 32):
            raise ValueError(f"{name}: missing sampling control")
        expected = dict(divides=divides, pressure_x128=pressure, excess_x4=excess)
        if any(activity[k] != v for k, v in expected.items()):
            raise ValueError(f"{name}: expected {expected} got {activity}")

    # Keep both MOVs and all six instructions. The original loop leaves
    # the quotient in EAX. Moving the divisor to the accumulator after DIV
    # instead leaves the next dividend there. Include 31, 32 and 40
    # visits and a pair with zero low halves whose doubled divisor
    # would wrap at 64 bits.
    for a, b, scratch in ((4181, 2584, None), (19683, 6560, None),
                          (4181, 2584, "%r11d"), (2584, 4181, "%rcx"),
                          (3524578, 2178309, None), (5702887, 3524578, "%r11d"),
                          (267914296, 165580141, None), (267914296, 165580141, "%rcx"),
                          (13 << 60, 8 << 60, "%rcx")):
        name = f"remainder-visits-{a}-{b}" + (f"-{scratch[1:]}" if scratch else "")
        acc, rem = ("%rax", "%rdx") if scratch == "%rcx" else ("%eax", "%edx")
        divisor = scratch or "%ecx"
        move = f"mov {divisor}, {acc}"
        exe = assemble(root, name, f"""
    .text
    .global _start
_start:
    mov ${rounds}, %r8d
    nop
    jmp outer
outer:
    mov ${a}, {acc if scratch else divisor}
    mov ${b}, {rem}
    jmp inner
inner:
    {"" if scratch else move}
    mov {rem}, {divisor}
    xor %edx, %edx
    div {divisor}
    {move if scratch else ""}
    test {rem}, {rem}
    jnz inner
    dec %r8d
    jnz outer
    xor %edi, %edi
    mov $60, %eax
    syscall
""")
        # Compute the quotient trace independently of the surviving register.
        quotients = []
        while b:
            quotients.append(a // b)
            a, b = b, a % b
        width = 3 + 6 * len(quotients) + 2
        instructions = 6 + rounds * width
        activity = check_modes(args, name, exe, instructions)["activity"]
        pressure = divides = excess = run = hidden = resets = floors = 0
        confirmed = -513
        for tick, (target, phase) in enumerate(sample_targets(instructions)):
            offset = (target - 3) % width
            if target < 3 or target >= instructions - 3 or offset < 3:
                pressure += 43
                continue
            if offset >= width - 2:
                pressure += 64
                continue
            trip, pos = divmod(offset - 3, 6)
            divides += 1
            # A probe starts only after two earlier unit samples.
            # Count its visits from the current instruction to the
            # next restart, without counting another regular target.
            active = tick - confirmed <= 512
            if not active and run >= 2 and not phase % 16 and len(quotients) - trip >= 32:
                confirmed = tick
            unit = quotients[trip] == 1
            resets += not unit and run >= 3
            run = run + 1 if unit else 0
            hidden += run >= 3
            # Both full-width MOVs fit within the five-cycle divider
            # interval. The ten-cycle recurrence must still trigger
            # the 32-visit probe at equality, whichever MOV comes first.
            floors += active and run >= 3
            residual = 40 - 6 if run < 3 else (20 - 6 if active else 0)
            pressure += (128 * (1 + residual) + 3) // 6
            if pos < 4:
                excess += residual
        if (len(quotients) >= 32) != bool(floors):
            raise ValueError(f"{name}: missing divider issue floor control")
        if (1 in quotients) != bool(hidden and resets):
            raise ValueError(f"{name}: missing quotient streak control")
        expected = dict(divides=divides, overlapped_divides=0,
                        pressure_x128=pressure, excess_x4=excess)
        if any(activity[k] != v for k, v in expected.items()):
            raise ValueError(f"{name}: expected {expected} got {activity}")


def check_periodic_changes(args, root):
    # Alternate 4+6 and 6+4 iterations. The negative control holds
    # both counts fixed, with identical work and sampling positions.
    rounds = 1 << 18
    for toggle in (0, 2):
        name = f"paired-loops-{toggle}"
        exe = assemble(root, name, f"""
    .text
    .global _start
_start:
    mov ${rounds}, %ecx
    mov $4, %edx
    jmp pair
pair:
    mov %edx, %esi
    mov $10, %edi
    sub %esi, %edi
    jmp first
first:
    dec %esi
    jnz first
second:
    dec %edi
    jnz second
    xor ${toggle}, %edx
    dec %ecx
    jnz pair
    xor %edi, %edi
    mov $60, %eax
    syscall
""")
        width = 4 + 20 + 3
        instructions = 3 + rounds * width + 3
        activity = check_modes(args, name, exe, instructions)["activity"]
        previous, observed = {}, {}
        pairs = changes = periodic = 0
        for index, (target, phase) in enumerate(sample_targets(instructions)):
            if target < 3 or target >= instructions - 3:
                continue
            iteration, offset = divmod(target - 3, width)
            if offset < 4:
                continue
            # Classify the successor of each sampled conditional block
            # directly from the ordinal of the sampled instruction.
            split = 4 + 2 * (4 + toggle * (iteration % 2))
            if offset < split:
                key, exit_loop = "first", offset >= split - 2
            elif offset < 24:
                key, exit_loop = "second", offset >= 22
            else:
                key, exit_loop = "tail", iteration == rounds - 1
            if key in previous:
                pairs += 1
                if previous[key] != exit_loop:
                    changes += 1
                    if key in observed and index - observed[key] <= 512:
                        periodic += 1
                    # A sampled exit following a sampled self-edge can
                    # reveal a period before the next regular sample.
                    if toggle and exit_loop and key != "tail" and not phase % 8:
                        # Either partner can retain a recent period
                        # when the other one qualifies.
                        observed[key] = index
            previous[key] = exit_loop
        expected = dict(branch_pairs=pairs, changes=changes, periodic_changes=periodic)
        if not changes or bool(periodic) != bool(toggle) or any(activity[k] != v for k, v in expected.items()):
            raise ValueError(f"{name}: expected {expected} got {activity}")
        print(name, expected)


def check_branch_samples(name, activity, edges, addresses):
    # The sampled instruction selects a whole conditional block.
    # Each site has its own first observation without a predecessor.
    pairs = sum(len(edge) - 1 for edge in edges)
    changes = sum(a != b for edge in edges for a, b in zip(edge, edge[1:]))
    expected = dict(branch_pairs=pairs, changes=changes, addresses=addresses, indirect=0, divides=0)
    if not all(edges) or not changes or any(activity[k] != v for k, v in expected.items()):
        raise ValueError(f"{name}: expected {expected}, got {activity}")


def check_paired_trips(args, root):
    # Every trip count from 2 through 14 occurs equally often on both
    # sides. Only the paired order completes exactly 16 trips per row.
    first = bytearray(range(2, 15)) * (1 << 14)
    random.Random(401).shuffle(first)
    second = bytearray(16 - x for x in first)
    rounds = len(first)
    instructions = 5 + rounds * (4 + 3 * 16 + 2) + 7
    samples = []
    for order in ("paired", "shuffled"):
        name = "trips-" + order
        if order == "shuffled":
            random.Random(409).shuffle(second)
        data = root / (name + ".bin")
        table = bytearray(2 * rounds)
        table[::2], table[1::2] = first, second
        data.write_bytes(table)
        # Weight both trip counts by the decreasing outer counter.
        left, right = (sum((rounds - i) * x for i, x in enumerate(row)) & 0xffffffff for row in (first, second))
        binary = assemble(root, name, f"""
    .text
    .global _start
_start:
    lea table(%rip), %rsi
    mov ${rounds}, %ebx
    xor %r10d, %r10d
    xor %r11d, %r11d
    jmp pair
pair:
    movzbl (%rsi), %ecx
    movzbl 1(%rsi), %edx
    add $2, %rsi
    jmp first
first:
    add %ebx, %r10d
    dec %ecx
    jnz first
second:
    add %ebx, %r11d
    dec %edx
    jnz second
    dec %ebx
    jnz pair
    sub ${left}, %r10d
    sub ${right}, %r11d
    or %r10d, %r11d
    setne %dil
    movzbl %dil, %edi
    mov $60, %eax
    syscall
    .section .rodata
table:
    .incbin "{data}"
""")
        activity = check_modes(args, name, binary, instructions)["activity"]
        # The shuffled arm also varies the location of the next pair.
        edges = ([], [], [])
        addresses = i = 0
        start = 5
        for target in sample_positions(instructions):
            if not 5 <= target < instructions - 7:
                continue
            while target >= start + 6 + 3 * (first[i] + second[i]):
                start += 6 + 3 * (first[i] + second[i])
                i += 1
            split = start + 4 + 3 * first[i]
            tail = split + 3 * second[i]
            if target < start + 4:
                addresses += 1
            elif target < split:
                edges[0].append(target >= split - 3)
            elif target < tail:
                edges[1].append(target >= tail - 3)
            else:
                edges[2].append(i == rounds - 1)
        check_branch_samples(name, activity, edges, addresses)
        samples.append(activity)
    paired, shuffled = samples
    # A probe of the second loop sees its partner from the same row.
    # A probe of the first straddles rows. Compare shares, allowing
    # accidental matches in short probes of the shuffled input.
    if paired["periodic_changes"] * shuffled["changes"] <= shuffled["periodic_changes"] * paired["changes"]:
        raise ValueError(f"paired trips: {samples}")
    print("paired trips", paired["periodic_changes"], "periodic changes vs", shuffled["periodic_changes"])


def check_conditional_paths(args, root):
    # The two latches return directly to the same byte comparison. Keep
    # the last byte set so both streams exit from the same arm. Check
    # both the balance and the order-sensitive sum of signed loop counts.
    rounds = 1_000_000
    instructions = 5 + 7 * rounds + 6
    regular = bytearray([0] * 5 + [1] * 5) * (rounds // 10)
    mixed = regular[:-1]
    random.Random(0).shuffle(mixed)
    mixed.append(1)
    samples = []
    for name, stream in (("path-runs", regular), ("path-shuffled", mixed)):
        data = root / (name + ".bin")
        data.write_bytes(stream)
        checksum = sum((1 - 2 * bit) * (rounds - i) for i, bit in enumerate(stream)) & 0xffffffff
        binary = assemble(root, name, f"""
    .text
    .global _start
_start:
    lea stream(%rip), %rsi
    mov ${rounds}, %ecx
    xor %eax, %eax
    xor %edi, %edi
    jmp head
head:
    cmpb $0, (%rsi)
    jne upper
    add %ecx, %eax
    inc %edi
    inc %rsi
    dec %ecx
    jne head
    ud2
upper:
    sub %ecx, %eax
    dec %edi
    inc %rsi
    dec %ecx
    jne head
    sub ${checksum}, %eax
    or %eax, %edi
    setne %dil
    movzbl %dil, %edi
    mov $60, %eax
    syscall
    .section .rodata
stream:
    .incbin "{data}"
""")
        activity = check_modes(args, name, binary, instructions)["activity"]
        # Every sampled latch returns to head. Only head changes
        # successor, according to the byte at the sampled visit.
        targets = [t - 5 for t in sample_positions(instructions) if 5 <= t < instructions - 6]
        heads = [stream[t // 7] for t in targets if t % 7 < 2]
        changes = sum(a != b for a, b in zip(heads, heads[1:]))
        # One first observation per conditional site has no prior pair.
        expected = dict(addresses=len(heads), branch_pairs=len(targets) - 3, changes=changes)
        if not changes or any(activity[k] != v for k, v in expected.items()):
            raise ValueError(f"{name}: expected {expected}, got {activity}")
        samples.append(activity)
    runs, shuffled = samples
    # A changed successor by itself can cost at most the entire block
    # cap. Greater separation requires charging the paths between changes.
    if (runs["periodic_changes"] != runs["changes"] or shuffled["periodic_changes"]
            or shuffled["pressure_x128"] - runs["pressure_x128"] <= 2048 * shuffled["changes"]):
        raise ValueError(f"conditional paths: {samples}")
    print("conditional paths", runs["periodic_changes"], "periodic changes vs", shuffled["changes"], "irregular")


def check_guarded_branches(args, root):
    # Compute two signed sums per byte. Five blocks per visit put the
    # 28-visit period outside the 128-block circuit window. Neither
    # branch can reach itself again within a short three-block path.
    rounds = 28 * 32768
    instructions = 5 + 15 * rounds + 7
    for label, row in (("balanced", [0, 2, 4, 6] * 7),
                       ("biased", [0] * 16 + [2] * 5 + [4] * 5 + [6] * 2)):
        random.Random(0).shuffle(row)
        stream = bytearray(row) * (rounds // len(row))
        samples = []
        for shuffle in (False, True):
            name = f"guards-{label}-{'shuffled' if shuffle else 'periodic'}"
            if shuffle:
                random.Random(1).shuffle(stream)
            data = root / (name + ".bin")
            data.write_bytes(stream)
            first = second = 0
            for i, byte in enumerate(stream):
                weight = rounds - i
                first += weight * (byte + 1) * (-1 if byte & 2 else 1)
                second += weight * (byte + 2) * (-1 if byte & 4 else 1)
            exe = assemble(root, name, f"""
    .text
    .global _start
_start:
    lea stream(%rip), %rsi
    mov ${rounds}, %ecx
    xor %r8d, %r8d
    xor %r9d, %r9d
    jmp head
head:
    movzbl (%rsi), %eax
    lea 1(%rax), %r10d
    imul %ecx, %r10d
    lea (%r10,%rcx), %r11d
    test $2, %al
    jne negative
    add %r10d, %r8d
    jmp second
negative:
    sub %r10d, %r8d
    jmp second
second:
    test $4, %al
    jne subtract
    add %r11d, %r9d
    jmp latch
subtract:
    sub %r11d, %r9d
    jmp latch
latch:
    inc %rsi
    dec %ecx
    jnz head
    sub ${first & 0xffffffff}, %r8d
    sub ${second & 0xffffffff}, %r9d
    or %r8d, %r9d
    setne %dil
    movzbl %dil, %edi
    mov $60, %eax
    syscall
    .section .rodata
stream:
    .incbin "{data}"
""")
            activity = check_modes(args, name, exe, instructions)["activity"]
            previous = {}
            pairs = changes = head_changes = addresses = 0
            periodic = at = prior = 0
            wait = 1024
            targets = list(sample_targets(instructions))
            for tick, (target, _) in enumerate(targets, 1):
                visit, pos = divmod(target - 5, 15)
                if not 0 <= visit < rounds:
                    continue
                if pos < 6:
                    addresses += 1
                    key, outcome = 2, stream[visit] & 2
                elif 8 <= pos < 10:
                    key, outcome = 4, stream[visit] & 4
                elif pos >= 12:
                    key, outcome = 0, visit == rounds - 1
                else:
                    continue  # unconditional arm
                if key in previous:
                    pairs += 1
                    if previous[key] != outcome:
                        changes += 1
                        head_changes += key == 2
                        # A probe starts after its triggering change.
                        # The next 1024 samples can use both periodic guards.
                        if key and not shuffle and at and tick - at <= 1024:
                            periodic += 1
                        if key and tick - at >= wait and changes - prior >= 32:
                            at, prior = tick, changes
                            # The successor callback sees the phase already
                            # advanced to the next regular sample.
                            if tick < len(targets):
                                wait = 128 + (targets[tick][1] >> 24)
                previous[key] = outcome
            expected = dict(addresses=addresses, branch_pairs=pairs, changes=changes, periodic_changes=periodic)
            if not at or any(activity[k] != v for k, v in expected.items()):
                raise ValueError(f"{name}: expected {expected}, got {activity}")
            samples.append((activity, head_changes))
        (regular, _), (mixed, heads) = samples
        # Only the first guard reads memory. Even charging each change
        # at that site the full cap cannot explain the pressure gap.
        if not regular["periodic_changes"] or mixed["pressure_x128"] - regular["pressure_x128"] <= 2048 * heads:
            raise ValueError(f"guard pressure {label}: {samples}")
        print("guarded", label, regular["periodic_changes"], "periodic changes vs", mixed["changes"], "irregular")


def check_two_read_guards(args, root):
    # Two adjacent blocks each sign-extend their index before the load.
    # Each must recover the proper base and index at block entry.
    # Both bounds checks always pass. Only the signed comparison varies.
    rows, rounds = 1 << 13, 1 << 20
    instructions = 9 + 16 * rounds + 7
    flags = bytearray([0] * 4 + [1] * 4) * (rows // 8)
    samples = []
    for order in ("periodic", "shuffled"):
        name = "two-reads-" + order
        if order == "shuffled":
            random.Random(823601).shuffle(flags)
        data = root / (name + ".bin")
        data.write_bytes(b"".join(((i + 1) * (-1 if flag == side else 1)).to_bytes(4, "little", signed=True)
                                  for side in (0, 1) for i, flag in enumerate(flags)))
        # The smaller element is always -(i + 1). Check each winning
        # side independently so a changed decision affects the exit.
        left, right = (-(rounds // rows) * sum(i for i, bit in enumerate(flags, 1) if bit == side)
                       for side in (0, 1))
        binary = assemble(root, name, f"""
    .text
    .global _start
_start:
    mov ${rows}, %r8d
    mov ${rows}, %r9d
    lea table(%rip), %r10
    lea table+{4 * rows}(%rip), %r11
    mov ${rounds}, %ebx
    xor %ecx, %ecx
    xor %r12d, %r12d
    xor %r13d, %r13d
    jmp head
head:
    cmp %r8d, %ecx
    jae error
    movslq %ecx, %rax
    mov (%r10,%rax,4), %edi
    cmp %r9d, %ecx
    jae error
    movslq %ecx, %rdx
    mov (%r11,%rdx,4), %esi
    cmp %edi, %esi
    jl smaller
    add %edi, %r12d
    jmp latch
smaller:
    add %esi, %r13d
    jmp latch
error:
    ud2
latch:
    inc %ecx
    and ${rows - 1}, %ecx
    dec %ebx
    jnz head
    sub ${left & 0xffffffff}, %r12d
    sub ${right & 0xffffffff}, %r13d
    or %r12d, %r13d
    setne %dil
    movzbl %dil, %edi
    mov $60, %eax
    syscall
    .section .rodata
table:
    .incbin "{data}"
""")
        activity = check_modes(args, name, binary, instructions)["activity"]
        edges = ([], [], [], [])
        for target in sample_positions(instructions):
            visit, pos = divmod(target - 9, 16)
            if not 0 <= visit < rounds:
                continue
            if pos < 2:
                edges[0].append(False)
            elif pos < 6:
                edges[1].append(False)
            elif pos < 10:
                edges[2].append(flags[visit % rows])
            elif pos >= 12:
                edges[3].append(visit == rounds - 1)
        check_branch_samples(name, activity, edges, len(edges[1]) + len(edges[2]))
        if activity["regions"] != rows * 8 // 4096:
            raise ValueError(f"{name}: did not cover both arrays")
        samples.append(activity)
    regular, mixed = samples
    # The first probe must warm up before a discount is possible.
    if (not 0 < regular["periodic_changes"] < regular["changes"] or mixed["periodic_changes"]
            or mixed["pressure_x128"] <= regular["pressure_x128"]):
        raise ValueError(f"two-read guards: {samples}")
    print("two-read guards", regular["periodic_changes"], "periodic changes vs", mixed["changes"], "irregular")


def check_indirect_fragments(args, root):
    # Include dependent and biased decisions. Even without a repeating
    # route, short runs of these outcomes frequently match by chance.
    for label, motif in (("balanced", [0, 1, 2, 3] * 16),
                         ("correlated", [0, 3] * 32),
                         ("biased", [0] * 36 + [1] * 12 + [2] * 12 + [3] * 4)):
        check_fragment_stream(args, root, label, bytearray(motif))


def check_fragment_stream(args, root, group, pattern):
    # Four conditional blocks per visit. Both variable branches have
    # distinct successors, and even the short pattern spans 256 blocks.
    # The low bit selects the table byte and the next bit the final arm.
    mixed = pattern * 1024
    for row in (pattern, mixed):
        row.pop()
        random.Random(0).shuffle(row)
        row.append(3)  # both streams exit through the subtraction arm
    passes = 64
    rounds = passes * len(mixed)
    instructions = 8 + 14 * rounds + 7
    delay_unit = (16 * 16 + 3) // 6
    results = []
    for label, stream in (("periodic", pattern * 1024), ("shuffled", mixed)):
        # Sum the decreasing loop counter at position i across all
        # passes. The additive constant also matters for biased inputs.
        start = len(stream) * passes * (passes + 1) // 2
        first, second = [sum((start - passes * i) * (-1 if v & mask else 1)
                             for i, v in enumerate(stream)) for mask in (1, 2)]
        head_visits = []
        pairs = changes = 0
        previous = {}
        for target in sample_positions(instructions):
            visit, pos = divmod(target - 8, 14)
            if not 0 <= visit < rounds:
                continue
            value = stream[visit % len(stream)]
            if pos < 6:
                head_visits.append(visit % len(stream))
                key, outcome = "head", value & 1
            elif pos < 9:
                key, outcome = ("join", value & 1), True
            elif pos < 11:
                key, outcome = "second", value & 2
            else:
                key, outcome = ("tail", value & 2), visit != rounds - 1
            if key in previous:
                pairs += 1
                changes += previous[key] != outcome
            previous[key] = outcome
        expected = dict(indirect=len(head_visits), addresses=0, branch_pairs=pairs, changes=changes)
        for grouping in ("near", "hot", "spread"):
            # Keep the flags and branch paths identical. Four distant
            # addresses can all stay hot. Spread just the zero-valued
            # bytes over many pages, preserving the two low index bits.
            stride = 1 if grouping == "near" else 65537
            rng = random.Random(123)
            indexes = [v * stride + (rng.randrange(64) << 18 if grouping == "spread" and not v & 1 else 0)
                       for v in stream]
            name = f"fragments-{group}-{label}-{grouping}"
            data = root / (name + ".bin")
            data.write_bytes(b"".join(i.to_bytes(4, "little") for i in indexes))
            binary = assemble(root, name, f"""
    .text
    .global _start
_start:
    lea stream(%rip), %rsi
    lea table(%rip), %r9
    movb $1, {stride}(%r9)
    movb $1, {3 * stride}(%r9)
    xor %r10d, %r10d
    xor %r11d, %r11d
    mov ${rounds}, %ecx
    jmp head
    .p2align 6
head:
    mov %ecx, %edx
    neg %edx
    and $65535, %edx
    mov (%rsi,%rdx,4), %edi
    cmpb $0, (%r9,%rdi)
    jne upper
    add %ecx, %r10d
    test %ecx, %ecx
    jnz second
    ud2
upper:
    sub %ecx, %r10d
    test %ecx, %ecx
    jnz second
    ud2
second:
    test $2, %edi
    jnz subtract
    add %ecx, %r11d
    dec %ecx
    jnz head
    ud2
subtract:
    sub %ecx, %r11d
    dec %ecx
    jnz head
    sub ${first & 0xffffffff}, %r10d
    sub ${second & 0xffffffff}, %r11d
    or %r10d, %r11d
    setne %dil
    movzbl %dil, %edi
    mov $60, %eax
    syscall
    .section .rodata
stream:
    .incbin "{data}"
    .bss
    .balign 4096
table:
    .skip 3*65537+1+63*262144
""")
            activity = check_modes(args, name, binary, instructions)["activity"]
            if not changes or any(activity[k] != v for k, v in expected.items()):
                raise ValueError(f"{name}: expected {expected}, got {activity}")
            # Outside a confirmed traversal the final CMP consults a
            # separate comparison history. All shuffled heads use this
            # path. Reconstruct it from the input and sample schedule.
            if label == "shuffled":
                cold = comparison_pages()
                previous_address, moved, waits = None, False, 0
                for visit in head_visits:
                    address = indexes[visit]
                    distance = 0 if previous_address is None else abs(address - previous_address)
                    if cold(address // 4096) and moved and distance >= 512 * 1024:
                        waits += 1
                    previous_address, moved = address, distance >= 32 * 1024
                delay = waits * delay_unit
                if bool(delay) != (grouping == "spread") or activity["load_delay_x4"] != delay:
                    raise ValueError(f"{name}: expected delay {delay}, got {activity}")
            results.append(activity)
    near, hot, spread, random_near, random_hot, random_spread = results
    # At most four new pages for the hot control. A confirmed distant
    # miss adds 16 nominal cycles over the six-instruction head.
    unit = (128 * 4 * 16 + 3) // 6
    warm = hot["pressure_x128"] - near["pressure_x128"]
    extra = spread["pressure_x128"] - near["pressure_x128"]
    if (not near["periodic_changes"] or near["periodic_changes"] != hot["periodic_changes"]
            or near["periodic_changes"] != spread["periodic_changes"]
            or near["load_delay_x4"] or hot["load_delay_x4"]
            or random_near["periodic_changes"] or random_hot != random_near
            or dict(random_spread, load_delay_x4=0) != random_near
            or near["pressure_x128"] >= random_near["pressure_x128"]
            or warm % unit or not 0 <= warm <= 4 * unit or extra <= 4 * unit or extra % unit):
        raise ValueError(f"indirect fragments {group}: {results}")
    # Before the traversal is established, the periodic case may
    # expose the same delay. The two charges are mutually exclusive.
    waits, remainder = divmod(spread["load_delay_x4"], delay_unit)
    if remainder or not waits or waits + extra // unit > spread["indirect"]:
        raise ValueError(f"indirect fragments {group}: invalid overlap {spread}")
    print("indirect fragments", group, near["periodic_changes"], "periodic changes, pressure delta", extra)


def check_leaf_branches(args, root):
    # Each arm calls a leaf and tests its own loop counter. Indirect
    # calls do the same work but cannot authorize a direct path.
    rounds = 1 << 20
    # Saving both three-site paths on the sampling boundary must leave
    # every vector register intact. Neither leaf writes any of them.
    loads, checks, data = vector_guards()
    prefix = len(loads) + 5
    instructions = prefix + 7 * rounds + 4 + len(checks)
    active = changed = 0
    end = last = None
    for i, (target, phase) in enumerate(sample_targets(instructions)):
        visit, pos = divmod(target - prefix, 7)
        if not 0 <= visit < rounds:
            continue
        live = end is not None and i <= end
        active += live
        if pos < 2:
            right = bool((rounds - visit) & 2)
            changed += live and last is not None and right != last
            last = right
            if not phase % 16 and visit + 32 < rounds:
                end = i + 512

    samples = []
    for name, first, second in (("indirect", "*%r8", "*%r9"), ("direct", "one", "two")):
        binary = assemble(root, "leaf-" + name, f"""
    .text
    .global _start
_start:
    {chr(10).join(loads)}
    mov ${rounds}, %ecx
    lea one(%rip), %r8
    lea two(%rip), %r9
    xor %eax, %eax
    jmp head
head:
    test $2, %ecx
    jnz other
    call {first}
    dec %ecx
    jnz head
    sub ${rounds}, %eax
    mov %eax, %edi
    {chr(10).join(checks)}
    mov $60, %eax
    syscall
failed:
    ud2
other:
    call {second}
    dec %ecx
    jnz head
    ud2
one:
    inc %eax
    ret
two:
    add $1, %eax
    ret
    {chr(10).join(data)}
""")
        subprocess.run([binary], check=True, timeout=10)
        samples.append(check_modes(args, "leaf-" + name, binary, instructions)["activity"])
    before, after = samples
    # Seven instructions cover four transfers at seven quarter cycles
    # each. The periodic arms have no extra miss allowance.
    if (not changed or before["changes"] != after["changes"] or before["periodic_changes"]
            or after["periodic_changes"] != changed
            or after["pressure_x128"] - before["pressure_x128"] != 512 * active):
        raise ValueError(f"leaf paths: {changed} periodic changes, {active} members, got {samples}")
    print("leaf paths", changed, "periodic changes", active, "members")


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
    # compare always equal. The conditional write to EDX needs a saved
    # index. A write to the base still cancels deferral even though
    # the condition is false on every iteration.
    mask = (8 << 20) - 1
    setup = f"lea table(%rip), %r8; xor %edx, %edx; xor %eax, %eax; xor %esi, %esi; mov ${rounds}, %ecx"
    for step in (4, 64, 1024, 2048):
        # ADD/AND take two cycles. Feeding the address back through
        # CMP/CMOV adds six cycles for the index or takes six on the base.
        for dest, cycles in (("%eax", 2), ("%edx", 8), ("%r8d", 6)):
            name = f"select-{step}-{dest[1:]}"
            defer = dest != "%r8d"
            sample, targets = exercise(name, setup, f"add ${step}, %edx; and ${mask}, %edx; "
                                       f"cmp %eax, (%r8,%rdx); cmovne %esi, {dest}; dec %ecx", 6, 6)
            pressure, excess, run, previous = 21, 0, 0, None
            for iteration, off in targets:
                address = ((iteration + 1) * step) & mask
                distance = abs(address - previous) if previous is not None else 0
                run = run + 1 if distance >= 32768 else 0
                previous = address
                residual = 4 * cycles - 6 if not defer or run >= 2 else 0
                extra = 0
                if defer and run >= 2:
                    extra = 20 if distance >= 1048576 else 4 if distance >= 524288 else 0
                pressure += min(2048, (128 * (3 + residual + 4 * extra) + 3) // 6)
                if off < 4:
                    excess += residual
            if (sample["pressure_x128"] != pressure or sample["excess_x4"] != excess
                    or sample["addresses"] or (not defer and sample["load_delay_x4"])):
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
        ("computed-inc", 7, "lea (%rbx,%rdx), %r10; incl (%r10); nop; test %ecx,%ecx; jz fail", True),
        ("computed-lost", 7, "lea (%rbx,%rdx), %r10; incl (%r10); xor %r10d,%r10d; "
                             "test %ecx,%ecx; jz fail", False),
        ("two-writes", 7, "lea (%rbx,%rdx), %r10; incl (%r10); movl $0, (%r10); "
                          "test %ecx,%ecx; jz fail", False),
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
        def movements(step, sample):
            prior = None
            delays = 0
            cold = comparison_pages()
            steps = []
            hidden = set()
            for pos in sample_positions(instructions):
                iteration, offset = divmod(pos - 5, length_with_tail)
                if not 0 <= iteration < rounds or offset >= length:
                    continue
                now = ((iteration + 1) * step) & mask
                if not cold(now >> 12):
                    # The first probe fixes the successor. After sixteen
                    # more matches, a hit hides a lone comparison wait.
                    probe = len(steps) + 1  # zero based, including the first probe
                    if name in ("compare", "test") and probe >= 17:
                        hidden.add(probe)
                elif (name in ("compare", "test", "computed-inc", "lookup", "two-reads")
                      and steps and steps[-1] >= 32768
                      and abs(now - prior) >= 524288):
                    # Here only a wrap across the 4 MiB table is large
                    # enough. A single read already pays 16 cycles.
                    assert 1 << 20 <= abs(now - prior) < 4 << 20
                    # A loaded pointer followed by a comparison exposes
                    # only the last sixteen cycles outside a traversal.
                    cycles = {"lookup": 64, "two-reads": 16}.get(name, 48)
                    delays += (16 * cycles + length // 2) // length
                if prior is not None:
                    steps.append(abs(now - prior))
                prior = now
            observed = sample.pop("load_delay_x4")
            if observed != delays:
                raise ValueError(f"{name}/{step}: expected delay {delays}, got {observed}")
            return steps, hidden

        def qualifying(history, *, near=False):
            steps, hidden = history
            moves = [(d < 32768) == near for d in steps]
            return [i for i, (a, b) in enumerate(zip(moves, moves[1:]), 2)
                    if a and b and i not in hidden]

        small, large = movements(4, samples[0]), movements(128, samples[1])
        extra = (128 * 64 + length // 2) // length
        hits = len(qualifying(large)) - len(qualifying(small))
        expected = extra * hits
        if name.startswith("lookup"):
            # The same non-self successor repeats on every visit.
            # After sixteen matches, a local pair can hide both reads.
            # Round each complete pressure term before subtraction.
            def reduction(i):
                reads = 0 if i >= 17 else 1
                return (128 * 5 + length // 2) // length - (128 * (1 + 2 * reads) + length // 2) // length

            local, scattered = qualifying(small, near=True), qualifying(large, near=True)
            hits = len(local) - len(scattered)
            expected = sum(map(reduction, local)) - sum(map(reduction, scattered))
        observed = samples[1].pop("pressure_x128") - samples[0].pop("pressure_x128")
        if hits < 100 or samples[0] != samples[1] or observed != (expected if eligible else 0):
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


def check_dense_writes(args, root):
    # Trace the sampled entry registers independently. LEA advances the
    # destination before the store, so the entry proxy is one step behind.
    passes = 4
    for size, read in ((1 << 24, False), (1 << 25, False), (1 << 25, True)):
        name = f"dense-{'update' if read else 'write'}-{size >> 20}MiB"
        rounds = size // 16
        instructions = 4 + passes * (5 + 4 * rounds)
        exe = assemble(root, name, f"""
    .text
    .global _start
_start:
    mov ${passes}, %esi
outer:
    lea table-16(%rip), %rdi
    mov ${rounds}, %ecx
    jmp again
again:
    lea 16(%rdi), %rdi
    {'incb (%rdi)' if read else 'movb $1, (%rdi)'}
    dec %ecx
    jnz again
    dec %esi
    jnz outer
    mov $60, %eax
    xor %edi, %edi
    syscall
    .bss
    .balign 4096
table:
    .zero {size}
""")
        sample = check_modes(args, name, exe, instructions)["activity"]
        recent = [[] for _ in range(1024)]
        addresses = regions = evictions = 0
        for pos in sample_positions(instructions):
            if pos < 1 or pos >= instructions - 3:
                continue
            step = ((pos - 1) % (5 + 4 * rounds) - 3) // 4
            # Need an immediate return to the same basic block.
            if not 0 <= step < rounds - 1:
                continue
            page = (step - 1) * 16 // 4096
            group = recent[page % len(recent)]
            if read:
                addresses += 1
            if page in group:
                group.remove(page)
            elif read:
                regions += 1
            elif len(group) == 4:
                evictions += 1
            group.insert(0, page)
            del group[4:]
        expected = dict(addresses=addresses, regions=regions, write_evictions=evictions)
        if bool(evictions) != (size > 1 << 24 and not read) or any(sample[k] != v for k, v in expected.items()):
            raise ValueError(f"{name}: expected {expected}, got {sample}")
        print(name, expected)


def check_sweep_cost(args, root):
    # Each program writes four equally long streams. Changing the
    # number of buffers changes the span, not the instruction count.
    size = 4 << 20
    for stride in (4, 32, 128):
        for reverse in (False, True):
            check_sweep_buffers(args, root, size, stride, reverse)


def check_sweep_buffers(args, root, size, stride, reverse):
    rounds = size // stride
    stores = "\n    ".join(f"movl $0, {j}(%rdi)" for j in range(0, stride, min(stride, 32)))
    width = 3 + len(stores.splitlines())
    charges = []
    for buffers in (1, 2, 4):
        name = f"sweep-{stride}-{'down' if reverse else 'up'}-{buffers}"
        loops = []
        for j in range(4):
            offset = (j % buffers) * size
            if reverse:
                offset = buffers * size - offset - stride
            loops.append(f"""
    lea table+{offset}(%rip), %rdi
    mov ${rounds}, %edx
    jmp fill{j}
fill{j}:
    {stores}
    add ${-stride if reverse else stride}, %rdi
    dec %edx
    jnz fill{j}
""")
        binary = assemble(root, name, f"""
    .text
    .global _start
_start:
{''.join(loops)}
    xor %edi, %edi
    mov $60, %eax
    syscall
    .bss
    .balign 4096
table:
    .skip {size * 4}
""")
        span = 3 + width * rounds
        count = 4 * span + 3
        measured = check_modes(args, name, binary, count)["activity"]
        # Reconstruct the covered distance from sample positions
        # alone. In either direction the frontier advances by the
        # same amount. Omit gaps between distinct loops.
        boundary = 2 << 20
        floor = 0
        previous = []
        for j in range(4):
            start = j * span + 3
            steps = [((target - start) // width) * stride + (j % buffers) * size
                     for target in sample_positions(count)
                     if start <= target < start + (rounds - 1) * width]
            for left, right in zip(steps, steps[1:]):
                # A later pass can start earlier or end later
                # than the first. Count both uncovered ends.
                if previous:
                    gap = max(0, min(right, min(previous)) - left)
                    gap += max(0, right - max(left, max(previous)))
                else:
                    gap = right - left
                overlap = min(gap, boundary)
                boundary -= overlap
                floor += min(2048, overlap // 128 + (gap - overlap) // 512)
            previous.extend((steps[0], steps[-1]))
        if any(measured[field] for field in ("addresses", "regions", "write_evictions")):
            raise ValueError(f"{name}: unexpected read activity {measured}")
        # Only the initial three-instruction setup is sampled outside
        # the four write loops. Its pressure cannot pay for the fill.
        if [t for t in sample_positions(count) if t % span < 3] != [0]:
            raise ValueError(f"{name}: unexpected sample outside the fill")
        fill_pressure = measured["pressure_x128"] - (128 + 1) // 3
        due = max(0, floor - fill_pressure // 32)
        if measured["load_delay_x4"] != due:
            raise ValueError(f"{name}: expected delay {due}, got {measured}")
        if stride == 4 and not reverse and buffers == 2:
            # The same prefix followed by independent register work.
            # No further memory address or sweep is possible.
            later = assemble(root, name + "-tail", f"""
    .text
    .global _start
_start:
{''.join(loops)}
    mov $1, %r8d
    mov $4194304, %ecx
    jmp multiply
multiply:
    imul $1664525, %r8d, %r8d
    dec %ecx
    jne multiply
    xor %edi, %edi
    mov $60, %eax
    syscall
    .bss
    .balign 4096
table:
    .skip {size * 4}
""")
            after = check_modes(args, name + "-tail", later, count + 3 + 3 * 4194304)["activity"]
            if after["load_delay_x4"] != due or after["pressure_x128"] // 32 <= floor:
                raise ValueError(f"{name}: unrelated computation changed the sweep cost {after}")
        charges.append(due)
    if not 0 < charges[0] < charges[1] < charges[2]:
        raise ValueError(f"sweep reverse={reverse}: unexpected charges {charges}")


def fill_remainder(start, width, fills):
    # Only complete intervals between samples of the write loop count.
    # Each sample is on a new page. At a separation of 32 KiB or more
    # the fixed 64-byte stride exhausts the pressure allowance.
    steps = [(p - start) // width for p in sample_positions(start + width * (fills - 1)) if p >= start]
    entry = (128 + width // 2) // width
    floor, pressure, boundary = 0, entry, 2 << 20
    for a, b in zip(steps, steps[1:]):
        gap = (b - a) * 64
        early = min(gap, boundary)
        boundary -= early
        floor += min(2048, early // 128 + (gap - early) // 512)
        pressure += 2048 if gap >= 32768 else entry
    return max(0, floor - pressure // 32)


def compare_after_fill(args, root, name, program, count, size, due):
    # A write floor can hide a later comparison delay. Read the written
    # span after the last comparison to expose that delay independently.
    # Also check that one hot page cannot cancel the cost of a large span.
    modes = ["original", "scan"]
    if name in ("fill-compare-covered-10", "filled-hits-covered-14"):
        modes.append("hot")
    samples = {}
    for mode in modes:
        label = name if mode == "original" else f"{name}-{mode}"
        tail, body = "", 0
        if mode == "scan":
            rounds = 2 << 20
            body = rounds * 7
            tail = f"""
    lea table(%rip), %rdi
    mov ${rounds}, %ecx
    jmp scan
scan:
    movzbl (%rdi), %eax
    add ${size // rounds}, %rdi
    nop
    nop
    nop
    dec %ecx
    jnz scan
"""
        elif mode == "hot":
            rounds = 3 << 20
            body = rounds * 3
            tail = f"""
    lea table+1048576(%rip), %rdi
    mov ${rounds}, %ecx
    jmp reread
reread:
    movl (%rdi), %eax
    dec %ecx
    jnz reread
"""
        binary = assemble(root, label, f"""{program}{tail}
    xor %edi, %edi
    mov $60, %eax
    syscall
fail:
    ud2
    .bss
    .balign 4096
table:
    .skip {2 * size}
""")
        instructions = count + (3 + body if body else 0)
        activity = check_modes(args, label, binary, instructions)["activity"]
        reads = sum(count <= p < count + body for p in sample_positions(instructions))
        if (activity["addresses"] != reads or (mode == "hot" and activity["regions"] != 1)
                or (mode == "scan" and reads * 2 + activity["regions"] * 13 <= due)):
            raise ValueError(f"{label}: unexpected read credits {activity}")
        samples[mode] = activity
    exposed = samples["scan"]
    if samples["original"]["load_delay_x4"] != max(due, exposed["load_delay_x4"]):
        raise ValueError(f"{name}: expected floor {due}, got {samples}")
    if "hot" in samples:
        hot = samples["hot"]
        remaining = due - 2 * hot["addresses"] - 13
        if remaining <= exposed["load_delay_x4"] or hot["load_delay_x4"] != remaining:
            raise ValueError(f"{name}: one page hid the write cost {samples}")
    return exposed


def check_fill_comparisons(args, root):
    # Same comparison addresses in the two controls. One uses an
    # adjusted base, the other a displacement omitted by the motion
    # proxy. Both are outside the range of the preceding stores.
    size, visits = 8 << 20, 1 << 18
    fills = size // 64
    for n in (7, 8, 9, 10):
        due = fill_remainder(4, n, fills)
        delays = []
        for kind in ("covered", "outside", "displaced", "displaced-store", "reverse", "nt"):
            reverse = kind == "reverse"
            base = size if kind == "outside" else 0
            disp = size if kind == "displaced" else 0
            store = size if kind == "displaced-store" else 0
            write = "movnti %eax, (%rdi)" if kind == "nt" else f"movb $0, {store}(%rdi)"
            name = f"fill-compare-{kind}-{n}"
            program = f"""
    .text
    .global _start
_start:
    lea table+{size - 64 if reverse else 0}(%rip), %rdi
    mov ${fills}, %edx
    xor %eax, %eax
    jmp fill
fill:
    {write}
    {''.join('nop; ' for _ in range(n - 4))}
    add ${-64 if reverse else 64}, %rdi
    dec %edx
    jnz fill
    sfence
    lea table+{base}(%rip), %r14
    mov $16777259, %r9d
    mov ${visits}, %esi
    jmp draw
draw:
    imul $1664525, %r9d, %r9d
    add $1013904223, %r9d
    mov %r9d, %r10d
    and ${size - 1}, %r10d
    dec %esi
    js fail
    lea (%r14,%r10), %r11
    cmpb $0, {disp}(%r11)
    jne fail
    test %esi, %esi
    jne draw
"""
            count = 12 + n * fills + 11 * visits
            sample = compare_after_fill(args, root, name, program, count, size,
                                        0 if kind in ("nt", "displaced-store") else due)
            delays.append(sample["load_delay_x4"])
        shared, other, offset, shifted, reverse, nt = delays
        if not other == offset == shifted == nt or max(shared, reverse) * 2 >= other:
            raise ValueError(f"fill-compare length {n} unexpected delays {delays}")


def check_filled_page_hits(args, root):
    # Four addresses, many revisits and varying branch decisions. Both
    # sides read zeros. Only the first table was filled by the guest.
    size, visits = 2 << 20, 1 << 18
    fills = size // 64
    due = fill_remainder(3, 7, fills)
    # Of 175 comparison samples, 91 change outcome and no streak
    # exceeds six. For each shift count the hits with two consecutive
    # far moves and a last move below 512 KiB, the subset that changed
    # branch, and any cold delay on the unfilled control.
    for gap, hits, changes, cold in (
        (13, 0, 0, 0), (14, 23, 7, 0), (15, 94, 51, 0),
        (17, 94, 51, 0), (18, 43, 27, 85), (19, 0, 0, 341),
    ):
        measured = {}
        for kind in ("covered", "outside", "displaced"):
            operand = "4(%r11)" if kind == "displaced" else "(%r11)"
            start = size // 8 + (size if kind == "outside" else 0)
            name = f"filled-hits-{kind}-{gap}"
            program = f"""
    .text
    .global _start
_start:
    lea table(%rip), %rdi
    mov ${fills}, %edx
    jmp fill
fill:
    movb $0, (%rdi)
    nop
    nop
    nop
    add $64, %rdi
    dec %edx
    jnz fill
    lea table+{start}(%rip), %r14
    mov $16777259, %r9d
    mov ${visits}, %esi
    jmp draw
draw:
    imul $1664525, %r9d, %r9d
    add $1013904223, %r9d
    mov %r9d, %edx
    shr $31, %edx
    mov %r9d, %r10d
    shr $12, %r10d
    and $3, %r10d
    shl ${gap}, %r10d
    jmp probe
probe:
    lea (%r14,%r10), %r11
    cmpb %dl, {operand}
    jne other
    nop
    jmp next
other:
    nop
    jmp next
next:
    dec %esi
    jnz draw
"""
            count = 10 + 7 * fills + 16 * visits
            measured[kind] = compare_after_fill(args, root, name, program, count, size, due)
        expected = measured["outside"].copy()
        if expected != measured["displaced"] or expected["changes"] != 91:
            raise ValueError(f"filled comparison controls at shift {gap}: {measured}")
        # A changing branch gets 12 cycles back when its comparison
        # wait disappears. Remove the corresponding three-instruction
        # overflow and the cold delay hidden inside a recent fill.
        expected["pressure_x128"] -= (2048 - 128) * hits - 1536 * changes
        expected["load_delay_x4"] -= 48 * changes + cold
        if measured["covered"] != expected:
            raise ValueError(f"filled comparison shift {gap}: expected {expected}, got {measured['covered']}")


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
                    row["activity"]["version"] != 2 or row["activity"]["blocks"] < pairs):
                raise ValueError(f"unexpected tree segment: {row}")
        for group in [*report["processes"], report]:
            included = [s for s in segments if group is report or s["pid"] == group["pid"]]
            for field in ("locality", "activity"):
                expected = {k: (2 if field == "activity" else 1) if k == "version" else sum(s[field][k] for s in included)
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
        check_divide_window(args, Path(tmp))
        check_divide_stream(args, Path(tmp))
        check_divider_lanes(args, Path(tmp))
        check_split_arithmetic(args, Path(tmp))
        check_mixed_arithmetic(args, Path(tmp))
        check_guarded_arithmetic(args, Path(tmp))
        check_guarded_remainders(args, Path(tmp))
        check_activity(args, Path(tmp))
        check_carried_reads(args, Path(tmp), assemble, check_modes, sample_positions)
        check_guarded_chains(args, Path(tmp), assemble, check_modes, sample_targets)
        check_vector_constants(args, Path(tmp), assemble, check_modes, sample_positions)
        check_sample_phase(args, Path(tmp))
        check_input_phase(args, Path(tmp))
        check_exit_chain(args, Path(tmp))
        check_chain_pages(args, Path(tmp))
        check_link_delay(args, Path(tmp))
        check_tested_links(args, Path(tmp))
        check_row_recurrence(args, Path(tmp))
        check_constant_rows(args, Path(tmp))
        check_copied_rows(args, Path(tmp))
        check_record_rows(args, Path(tmp))
        check_carried_table_rows(args, Path(tmp))
        check_scatter_delay(args, Path(tmp))
        check_layer_delay(args, Path(tmp))
        check_record_bases(args, Path(tmp))
        check_indexed_updates(args, Path(tmp))
        check_updates(args, Path(tmp))
        check_vector_reduction(args, Path(tmp))
        check_scalar_stores(args, Path(tmp))
        check_division_visits(args, Path(tmp))
        check_periodic_changes(args, Path(tmp))
        check_paired_trips(args, Path(tmp))
        check_conditional_paths(args, Path(tmp))
        check_guarded_branches(args, Path(tmp))
        check_two_read_guards(args, Path(tmp))
        check_indirect_fragments(args, Path(tmp))
        check_leaf_branches(args, Path(tmp))
        check_deferred_activity(args, Path(tmp))
        check_exit_addresses(args, Path(tmp))
        check_streams(args, Path(tmp))
        check_dense_writes(args, Path(tmp))
        check_store_pages(args, Path(tmp))
        check_sweep_cost(args, Path(tmp))
        check_memory_controls(args, Path(tmp), assemble, check_modes, sample_targets)
        check_fp_controls(args, Path(tmp), assemble, check_modes, sample_targets)
        check_rotate_controls(args, Path(tmp), assemble, check_modes, sample_targets)
        check_buffer_controls(args, Path(tmp), assemble, report_for)
        check_sparse_controls(args, Path(tmp), assemble, report_for)
        check_select_controls(args, Path(tmp), assemble, report_for)
        check_stream_controls(args, Path(tmp), assemble, report_for)
        check_depth_controls(args, Path(tmp), assemble, report_for)
        check_field_controls(args, Path(tmp), assemble, report_for)
        check_fill_comparisons(args, Path(tmp))
        check_filled_page_hits(args, Path(tmp))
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
