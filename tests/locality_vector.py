"""Check integer SIMD operations that sever a fixed-address update dependency."""
from pathlib import Path


SEED = bytes.fromhex("ff ff ff ff ff ff ff ff ef cd ab 89 67 45 23 01")
ROUNDS = (1 << 16) + 1


def result(op, width, same):
    """XMM12 contains -1 in every lane. The trip count is odd."""
    if op == "pand":
        return SEED
    if same:
        return bytes([255 if op.startswith("pcmpeq") else 0]) * 16
    if op == "pxor":
        return bytes(v ^ 255 for v in SEED)
    mask = (1 << (8 * width)) - 1
    answer = bytearray()
    for i in range(0, 16, width):
        x = int.from_bytes(SEED[i:i + width], "little", signed=True)
        if op.startswith("psub"):
            value = (x + ROUNDS) & mask
        elif op.startswith("pcmpeq"):
            # Only -1 remains equal to the comparator after the first pass.
            value = mask if x == -1 else 0
        else:
            # Greater-than maps nonnegative inputs to -1 and negatives
            # to zero. Further applications alternate those two results.
            value = mask if x > -1 else 0
        answer.extend(value.to_bytes(width, "little"))
    return bytes(answer)


def check_vector_constants(args, root, assemble, check_modes, sample_positions):
    """Only a result independent of the old word may lose its update charge."""
    # SSE2 is mandatory on x86-64. Qword comparisons need SSE4.1/4.2.
    flags = [line.split() for line in Path("/proc/cpuinfo").read_text().splitlines() if line.startswith("flags")]
    cases = [("pxor", 1), ("pand", 1)]
    for family in ("psub", "pcmpeq", "pcmpgt"):
        for width, suffix in ((1, "b"), (2, "w"), (4, "d"), (8, "q")):
            op = family + suffix
            feature = {"pcmpeqq": "sse4_1", "pcmpgtq": "sse4_2"}.get(op)
            if not feature or (flags and all(feature in cpu for cpu in flags)):
                cases.append((op, width))

    end = 4 + 5 * ROUNDS
    targets = list(sample_positions(end + 8))
    if len(targets) < 3 or targets[0] != 0 or not all(4 <= t < end - 5 for t in targets[1:]):
        raise ValueError("unexpected vector update sampling window")
    hits = len(targets) - 1
    # One entry and one read per sampled update. A stationary address
    # reserves fourteen cycles including the read, starting at hit two.
    base = 128 // 4 + hits * ((3 * 128 + 2) // 5)
    carried = base + (hits - 1) * ((128 * (56 - 2 - 5) + 2) // 5)
    errors = {}
    for op, width in cases:
        for same in (True, False):
            name = f"vector-constant-{op}-{'self' if same else 'other'}"
            source = "%xmm9" if same else "%xmm12"
            answer = result(op, width, same)
            binary = assemble(root, name, f"""
    .text
    .global _start
_start:
    lea cell(%rip), %rbx
    pcmpeqd %xmm12, %xmm12
    mov ${ROUNDS}, %ecx
    jmp again
again:
    movdqu (%rbx), %xmm9
    {op} {source}, %xmm9
    movdqu %xmm9, (%rbx)
    dec %ecx
    jnz again
    movdqu (%rbx), %xmm10
    pcmpeqb expected(%rip), %xmm10
    pmovmskb %xmm10, %edi
    cmp $65535, %edi
    setne %dil
    movzbl %dil, %edi
    mov $60, %eax
    syscall
    .data
    .balign 64
cell:
    .byte {",".join(map(str, SEED))}
expected:
    .byte {",".join(map(str, answer))}
""")
            sample = check_modes(args, name, binary, end + 8)["activity"]
            counts = dict(addresses=hits, regions=1, branch_pairs=hits - 1, changes=0, excess_x4=0)
            if any(sample[k] != v for k, v in counts.items()):
                raise ValueError(f"{name}: expected {counts}, got {sample}")
            # PAND with itself is an identity and still needs the loaded value.
            expected = base if same and op != "pand" else carried
            if sample["pressure_x128"] != expected:
                errors[name] = (expected, sample["pressure_x128"])
    if errors:
        raise ValueError(f"vector update pressure_x128 (expected, observed): {errors}")
