#!/usr/bin/env python3
"""Exercise the plain counter against exact cyclic scalar-load fixtures."""
import argparse
from pathlib import Path
import subprocess
import sys
import tempfile

from live_work_client import PAGE, compare_page

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from collect import collect

ROUNDS = 1 << 22
ENGINE = ["-quiet", "-follow_children", "-disable_traces", "-vm_size", "32M", "-vmheap_size", "32M"]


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
    exe = root / "cycle"
    subprocess.run(["cc", "-static", "-nostdlib", "-no-pie", "-x", "assembler", "-", "-o", exe],
                   input=source.encode(), check=True, timeout=30)
    return exe, 9 + len(body) * ROUNDS


def emulated_fixture(root):
    # XGETBV writes EDX even when its emulation contains only an app NOP.
    # Neither the entry value nor the value after the previous iteration
    # can stand for the first index. The loop is ineligible for sampling.
    binary = root / "emulated"
    source = b"""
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
    """
    subprocess.run(["cc", "-static", "-nostdlib", "-no-pie", "-x", "assembler", "-", "-o", binary],
                   input=source, check=True, timeout=30)
    return binary


def run(args, name, binary, live, *, profile=False):
    with tempfile.TemporaryDirectory() as tmp:
        records = Path(tmp) / "records"
        records.mkdir()
        page = Path(tmp) / "page"
        cmd = [args.drrun, *ENGINE, "-c", args.client, "-outdir", records, "-rep_bytes"]
        if profile:
            cmd.extend(["-cpuid_profile", "x86-64-v2"])
        if live:
            page.write_bytes(bytes(PAGE.size))
            cmd.extend(["-live_work_v1", page, "-live_work_require_eligible"])
        with subprocess.Popen([*cmd, "--", binary], stdout=subprocess.PIPE) as child:
            try:
                stdout, _ = child.communicate(timeout=60)
            except subprocess.TimeoutExpired:
                child.kill()
                raise
            if child.returncode or stdout:
                raise ValueError(f"{name}: wrong output or exit {child.returncode}")
            report = (compare_page(name, page, records, child.pid) if live
                      else collect(records, child.pid))
        if not report.get("valid") or not report["complete"] or report["quality"] != "uninterrupted":
            raise ValueError(f"{name}: unusable records {report.get('reason')}")
        return report["instructions"], report["locality"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--drrun", type=Path, required=True)
    parser.add_argument("--client", type=Path, required=True)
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
        binary = emulated_fixture(Path(tmp))
        for live in (False, True):
            count, sample = run(args, "emulated", binary, live, profile=True)
            if count != 8 + 6 * 65536 or sample["serial_pairs"] or sample["parallel_pairs"]:
                raise ValueError(f"emulated operand clobber: {count}, {sample}")
        for name, cycle, start, options, expected in fixtures:
            binary, instructions = fixture(Path(tmp), cycle, start, **options)
            observation = run(args, name, binary, False)
            if observation != run(args, name, binary, True) or observation[0] != instructions:
                raise ValueError(f"{name}: different work or live sampling")
            sample = observation[1]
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
