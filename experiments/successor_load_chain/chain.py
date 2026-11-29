"""Find a narrow loop-carried dependency witness in GNU objdump Intel disassembly."""
from bisect import bisect_left
from pathlib import Path
import re
import struct
import subprocess

# Only explicit destinations with ordinary integer register semantics are accepted.
WRITE_FIRST = set("mov movsx movsxd movzx lea add sub inc dec and or xor shl shr sar".split())
READ_ONLY = {"cmp", "test", "nop"}
JCC = set("ja jae jb jbe jc je jg jge jl jle jne jno jnp jns jo jp js".split())
FAMILIES = {name: family for family, names in (
    ("rax", "rax eax ax al ah"), ("rbx", "rbx ebx bx bl bh"), ("rcx", "rcx ecx cx cl ch"),
    ("rdx", "rdx edx dx dl dh"), ("rsi", "rsi esi si sil"), ("rdi", "rdi edi di dil"),
    ("rbp", "rbp ebp bp bpl"), ("rsp", "rsp esp sp spl"),
    *((f"r{i}", f"r{i} r{i}d r{i}w r{i}b") for i in range(8, 16))
) for name in names.split()}
FULL = set(FAMILIES.values()) | set("eax ebx ecx edx esi edi ebp esp".split()) | {f"r{i}d" for i in range(8, 16)}
LINE = re.compile(r"^\s*([0-9a-f]+):\s+(\S+)\s*(.*)$")
READ = re.compile(r"^(\w+),\s*(?:(?:BYTE|WORD|DWORD|QWORD) PTR )?\[([^\]]+)\]$")


def load_base(elf):
    if elf[:7] != b"\x7fELF\x02\x01\x01" or struct.unpack_from("<H", elf, 18)[0] != 62:
        raise ValueError("expected little-endian x86-64 ELF")
    start, = struct.unpack_from("<Q", elf, 32)
    size, count = struct.unpack_from("<HH", elf, 54)
    pages = []
    for i in range(count):
        kind, _, _, vaddr = struct.unpack_from("<IIQQ", elf, start + i * size)
        if kind == 1:
            pages.append(vaddr & ~4095)
    return min(pages)


def witness(instructions, site, max_bytes, max_instructions, image_base=0):
    pc, op, args = instructions[site]
    match = READ.fullmatch(args)
    if op not in ("mov", "movsx", "movsxd", "movzx") or not match:
        return None
    dest, address = match.groups()
    if dest not in FULL or FAMILIES[dest] not in re.findall(r"[a-z][a-z0-9]*", address):
        return None
    tracked = FAMILIES[dest]
    for end in range(site + 1, min(len(instructions), site + max_instructions)):
        at, op, args = instructions[end]
        if at - pc > max_bytes:
            break
        if op not in JCC:
            continue
        address = re.fullmatch(r"(?:0x)?([0-9a-f]+)(?: <.*>)?", args)
        if not address:
            continue
        target = int(address[1], 16) - image_base
        if not at - max_bytes <= target <= pc:
            continue
        start = next((i for i in range(max(0, end-max_instructions+1), site+1)
                      if instructions[i][0] == target), None)
        if start is None:
            continue
        for i in range(start, end):
            if i == site:
                continue
            _, name, operands = instructions[i]
            written = operands.split(",", 1)[0]
            if name in READ_ONLY or (name in WRITE_FIRST and FAMILIES.get(written) != tracked):
                continue
            break
        else:
            return {"load": pc, "dest": tracked, "loop": [target, at]}
    return None


def scan(elf_path, offsets, plan, *, correct_vma=True):
    if not offsets:
        return {}
    base = load_base(Path(elf_path).read_bytes())
    sites = sorted(base + offset for offset in offsets)
    width = plan["loop_bytes"]
    # Let objdump find real instruction boundaries, keeping only the windows we need.
    lines = []
    with subprocess.Popen(["objdump", "-d", "-M", "intel", "--no-show-raw-insn", elf_path],
                          stdout=subprocess.PIPE, text=True, env={"PATH": "/usr/bin:/bin", "LC_ALL": "C"}) as proc:
        for line in proc.stdout:
            match = LINE.match(line)
            if match:
                pc = int(match[1], 16)
                i = bisect_left(sites, pc - width)
                if i < len(sites) and sites[i] <= pc + width:
                    lines.append((pc - base, match[2], match[3].partition("#")[0].strip()))
    if proc.returncode:
        raise ValueError("objdump failed")
    mapping = {pc: i for i, (pc, _, _) in enumerate(lines)}
    return {pc: witness(lines, mapping[pc], width, plan["loop_instructions"], base if correct_vma else 0) for pc in sorted(offsets)}
