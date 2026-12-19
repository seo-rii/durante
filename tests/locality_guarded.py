"""Check indexed load chains whose back edge reaches a bounds check."""

from array import array
import random
import subprocess


def check_guarded_chains(args, root, assemble, check_modes, sample_targets, *, baseline=False):
    size = 1 << 17
    rounds = 3 * size + 73
    table = root / "links.bin"
    rows = {}
    load = "mov (%r14,%rdi,8), %rdi"
    guard = ["cmp %rsi, %rdi", "jae failed"]
    latch = ["dec %r9", "jne again"]

    def run(name, ops, steps, pairs=0, far=0, *, guarded_n=0, clipped=0):
        source = "\n".join([".text", ".global _start", "_start:", *ops,
                            "xor %edi, %edi", "mov $60, %eax", "syscall", "failed:", "ud2",
                            ".section .rodata", ".balign 4096", "links:", f'.incbin "{table}"',
                            "other:", f'.incbin "{table}"', ""])
        exe = assemble(root, name, source)
        subprocess.run([exe], check=True, timeout=5)
        report = check_modes(args, name, exe, steps + 3)
        loc, activity = report["locality"], report["activity"]
        got = (loc["serial_pairs"], loc["serial_far"], loc["parallel_pairs"], loc["parallel_far"])
        if got != (pairs, far, 0, 0):
            raise ValueError(f"{name}: expected {pairs} pairs and {far} far, got {loc}")
        # Every link stays inside a single 1 MiB table. After the first
        # four observations all far hops fit the sampler's bounded span.
        bounded, delay = activity["bounded_hops"], activity["load_delay_x4"]
        minimum = pairs * ((64 + guarded_n // 2) // guarded_n if guarded_n else clipped)
        if not (max(0, far - 3) <= bounded <= far and delay >= minimum and (delay > minimum) == bool(far)):
            raise ValueError(f"{name}: {far} far, {bounded} bounded and {delay} delay")
        rows[name] = (steps + 3, activity["blocks"], pairs, far, bounded, delay)

    init = ["lea links(%rip), %r14", f"mov ${size}, %esi", "xor %edi, %edi",
            f"mov ${rounds}, %r9d", "jmp again"]
    narrow = "mov %edi, %edi"
    word = "mov (%r14,%rdi,4), %edi"
    copy = "mov %edi, %eax"
    compare_copy = ["cmp %rsi, %rax", "jae failed"]
    via_copy = "mov (%r14,%rax,4), %edi"

    def walk(kind, head, reads, *, width=8, scale=1, unroll=1, offset=0):
        # The address can carry an element index or a byte offset.
        setup = init.copy()
        setup[1] = f"mov ${size * scale}, %esi"
        if offset:
            setup[2] = f"mov ${order[offset]}, %edi"
        if width == 4:
            setup.insert(0, "xor %r10d, %r10d")
        body = [*head, *reads, *latch]
        end = len(setup) + rounds * len(body)
        pairs = far = 0
        if not baseline or (not head and width == 8):
            for target, phase in sample_targets(end):
                i, off = divmod(target - len(setup), len(body))
                # An unrolled block supplies both indices even on exit.
                # Otherwise the next iteration must reach another read.
                if i < 0 or off < len(head) or (unroll == 1 and i + 1 >= rounds):
                    continue
                pairs += 1
                # The last load supplies no further address on exit.
                choices = unroll - (i + 1 == rounds)
                hop = ((phase & 65535) * choices) >> 16
                src = order[(i * unroll + offset + hop) % size]
                far += abs(src - links[src]) * width > 64
        check = [f"cmp ${order[(rounds * unroll + offset) % size] * scale}, %rdi", "jne failed"]
        # A dependency costs four cycles to load and one for the
        # destination. Keep only the part missing from the 7-bit field.
        n = len(body)
        extra = max(0, (20 * unroll - n - 127 + 2) // 4)
        run(f"{kind}-{layout}", [*setup, "again:", *body, *check], end + len(check), pairs, far,
            guarded_n=len(reads) + len(latch) if head else 0, clipped=(16 * extra + n // 2) // n)

    order = list(range(size))
    for layout in ("linear", "shuffled"):
        if layout == "shuffled":
            random.Random(3841).shuffle(order)
            start = order.index(0)
            order = order[start:] + order[:start]
        links = array("Q", [0]) * size
        for src, dst in zip(order, order[1:] + [0]):
            links[src] = dst
        table.write_bytes(links.tobytes())
        walk("direct", [], [load])
        walk("guarded", guard, [load])
        walk("guarded32", guard, ["mov (%r14,%rdi,8), %edi"])

        # The loaded link also selects the exit. This three-instruction
        # body can look like a field walk and a checked load at once.
        body = [*guard, "mov (%r14,%rdi,8), %edi", "cmp $0, %edi", "jne again"]
        end = len(init) + size * len(body)
        visits = (divmod(t - len(init), len(body)) for t, _ in sample_targets(end))
        starts = [order[i] for i, off in visits
                  if not baseline and 0 <= i < size - 1 and off >= len(guard)]
        run(f"guarded-link-{layout}", [*init, "again:", *body], end, len(starts),
            sum(abs(i - links[i]) * 8 > 64 for i in starts), guarded_n=len(body) - len(guard))

        table.write_bytes(array("Q", (x * 8 for x in links)).tobytes())
        walk("guarded-base", guard, ["mov (%rdi,%r14), %rdi"], scale=8)

        # Copies emitted for unsigned 32-bit indices can precede the
        # bounds check, or the first read in an unchecked loop.
        table.write_bytes(array("I", links).tobytes())
        walk("guard-narrow", [narrow, *guard], [word], width=4)
        walk("guard-prefix", [narrow, *guard], ["add $1, %r10d", word], width=4)
        walk("guard-copy", [copy, *compare_copy], [via_copy], width=4)
        walk("direct-narrow", [], [narrow, "inc %r10d", word], width=4)
        walk("unrolled-narrow", [], [narrow, *([word] * 8)], width=4, unroll=8)
        walk("unrolled-long", [], [narrow, *([word] * 28)], width=4, unroll=28)

    # Alternate nearby and distant hops. Rotating by one vertex
    # used to change the measured fraction from almost zero to one.
    # Check both the exact selected steps and their aggregate balance.
    pairs = list(range(size // 2))
    random.Random(3842).shuffle(pairs)
    order = [2 * i + j for i in pairs for j in (0, 1)]
    zero = order.index(0)
    order = order[zero:] + order[:zero]
    links = array("I", [0]) * size
    for src, dst in zip(order, order[1:] + [0]):
        links[src] = dst
    table.write_bytes(links.tobytes())
    layout = "alternating"
    for unroll in (2, 8, 28):
        for start in (0, 1):
            name = f"phase-{unroll}-{start}"
            walk(name, [], [narrow, *([word] * unroll)], width=4, unroll=unroll, offset=start)
            _, _, count, far, *_ = rows[name + "-" + layout]
            if not baseline and not 0.4 < far / count < 0.6:
                raise ValueError(f"{name}: unbalanced samples {far}/{count}")

    # The last load returns an out-of-range sentinel. Only the two
    # internal addresses are used, so every measured hop must be near.
    table.write_bytes(array("I", [1, 0xffffffff]).tobytes())
    setup = ["lea links(%rip), %r14", f"mov ${rounds}, %r8d", "jmp reset"]
    reset = ["xor %edi, %edi", "mov $1, %r9d", "jmp again"]
    inner = [word, word, *latch]
    tail = ["dec %r8d", "jne reset"]
    ops = [*setup, "reset:", *reset, "again:", *inner, *tail]
    step = len(reset) + len(inner) + len(tail)
    end = len(setup) + rounds * step
    hits = sum(len(reset) <= (target - len(setup)) % step < len(reset) + len(inner)
               for target, _ in sample_targets(end) if target >= len(setup))
    run("unrolled-sentinel", ops, end, hits)
    table.write_bytes(links.tobytes())

    # The next pointer can be copied into a base-only address. A similar
    # loop that reloads the root at every check has no such dependency.
    length = 1 << 14
    nodes = [".section .rodata", ".balign 4096", "nodes:"]
    nodes.extend(f".quad nodes+{8 * ((i + 8191) % length)}" for i in range(length))
    setup = ["lea nodes(%rip), %rax", "lea nodes(%rip), %r12", f"mov ${rounds}, %r9d", "jmp again"]
    for kind, src in (("linked-copy", "%rax"), ("linked-reset", "%r12")):
        head = [f"mov {src}, %rcx", "test %rcx, %rcx", "je failed"]
        body = ["mov (%rcx), %rax", *latch]
        step = len(head) + len(body)
        end = len(setup) + rounds * step
        hits = sum((target - len(setup)) % step >= len(head)
                   for target, _ in sample_targets(end - step) if target >= len(setup))
        if baseline or src != "%rax":
            hits = 0
        run(kind, [*nodes, ".text", *setup, "again:", *head, *body], end, hits, hits)

    # A different source, partial copy or reset does not prove that
    # the entry index was supplied by the preceding load.
    for name, head, reads in (
        ("guard-other", ["mov %r8d, %eax", *compare_copy], [via_copy]),
        ("guard-partial", ["mov %di, %ax", *compare_copy], [via_copy]),
        ("guard-overwrite", [copy, *compare_copy], [via_copy, "xor %edi, %edi"]),
        ("unrolled-other", [], ["mov %r8d, %edi", *([word] * 8)]),
    ):
        body = [*head, *reads, *latch]
        setup = ["xor %eax, %eax", "xor %r8d, %r8d", *init]
        run(name, [*setup, "again:", *body], len(setup) + rounds * len(body))
    table.write_bytes(array("Q", links).tobytes())

    # These still have a backward conditional branch and a short guard.
    # Either the address components are redefined or no loaded value feeds
    # the next address. XOR clears carry. Toggling the base by one slot
    # is safe even at the last index thanks to the second table copy.
    for name, head, reads in (
        ("kill-index", ["xor %edi, %edi", "jb failed"], [load]),
        ("kill-base", ["xor $8, %r14", "jb failed"], [load]),
        ("reset-index", guard, [load, "xor %edi, %edi"]),
        ("switch-base", guard, [load, "xchg %r14, %r13"]),
    ):
        body = [*head, *reads, *latch]
        run(name, ["lea other(%rip), %r13", *init, "again:", *body], 1 + len(init) + rounds * len(body))

    # Two independently addressed streams walk backward in lockstep.
    setup = ["lea links(%rip), %r14", "lea other(%rip), %r13",
             f"mov ${size}, %esi", f"mov ${size-1}, %edi", "jmp again"]
    body = [*guard, "mov (%r14,%rdi,8), %r10", "mov (%r13,%rdi,8), %r11", "dec %rdi", "jne again"]
    run("independent", [*setup, "again:", *body], len(setup) + (size - 1) * len(body))

    # Every lap takes the latch, then the guard exits before another load.
    # A sampler that completes a pair on arrival at the guard fails here.
    table.write_bytes(array("Q", [size]).tobytes())
    prefix = ["lea links(%rip), %r14", f"mov ${size}, %esi", f"mov ${rounds}, %r8d", "jmp reset"]
    reset = ["xor %edi, %edi", "mov $2, %r9d", "jmp again"]
    check = ["cmp %rsi, %rdi", "jae leave"]
    tail = ["dec %r8d", "jne reset"]
    ops = [*prefix, "reset:", *reset, "again:", *check, load, *latch, "ud2", "leave:", *tail]
    run("guard-exit", ops, len(prefix) + rounds * (len(reset) + 2 * len(check) + 1 + len(latch) + len(tail)))
    # Repeat a fixed number of hops from zero. Each complete traversal
    # also returns to zero, so all variants visit the same addresses.
    # Even semantically identical starts differ in the dependency graph.
    def restart(length, gap, label, *, checked=False, unroll=1, escape=()):
        base = ["lea links(%rip), %r14", f"mov ${size}, %esi", "xor %edi, %edi", "xor %r8d, %r8d",
                "mov $60000, %r10d", "jmp reset"]
        if escape:
            base[:0] = ["xor %eax, %eax", "mov %eax, -16(%rsp)"]
        # A single unrolled group can always enter through alignment
        # padding even though the branch target excludes that padding.
        padding = ["nop"] if length == unroll else []
        reset = [*gap, f"mov ${length // unroll}, %r9d", "jmp entry"]
        inner = [*(guard if checked else []), *([word] * unroll), *escape, *latch]
        outer = ["dec %r10d", "jne reset"]
        verify = ["test %edi, %edi", "jne failed"]
        name = f"restart-{label}-{length}-{unroll}-{int(checked)}"
        source = "\n".join([".text", ".global _start", "_start:", *base, "reset:", *reset,
                            "entry:", *padding, "again:", *inner, *outer, *verify, "xor %edi, %edi", "mov $60, %eax", "syscall",
                            "failed:", "ud2", ".section .rodata", ".balign 4096", "links:", f'.incbin "{table}"', ""])
        exe = assemble(root, name, source)
        subprocess.run([exe], check=True, timeout=5)
        work = len(base) + 60000 * (len(reset) + len(padding) + len(inner) * (length // unroll) + len(outer)) + len(verify) + 3
        report = check_modes(args, name, exe, work)
        loc, a = report["locality"], report["activity"]
        rows[name] = (work, a["blocks"], loc["serial_pairs"], loc["serial_far"], a["excess_x4"],
                      a["load_delay_x4"])
        return rows[name]

    # The checked loop costs five instructions per link, the plain
    # one three. 64 links only fit in two issue windows for the latter.
    for length, checked, unroll in ((8, False, 8), (16, False, 1), (16, True, 1), (16, False, 4),
                                    (36, False, 1), (64, False, 1), (64, True, 1), (128, False, 1)):
        ring = array("I", [0]) * size
        stride = size // length
        # Keep the new non-power-of-two cycle well above the first
        # long-distance threshold. 11 and 36 are relatively prime.
        step = 11 if length == 36 else 1
        for index in range(length):
            ring[index * stride] = (index + step) % length * stride
        table.write_bytes(ring.tobytes())
        same = restart(length, ["mov %edi, %eax", "mov %eax, %edi"], "carry", checked=checked, unroll=unroll)
        fresh = restart(length, ["mov %r8d, %eax", "mov %eax, %edi"], "fresh", checked=checked, unroll=unroll)
        changed = restart(length, ["mov %edi, %eax", "lea (%rax), %edi"], "via", checked=checked, unroll=unroll)
        if baseline and checked:
            if same != fresh or same != changed or any(same[2:]):
                raise ValueError(f"unexpected checked baseline {same} vs {fresh} vs {changed}")
            continue
        if same[:4] != fresh[:4] or changed != same or not same[2] or same[2] != same[3]:
            raise ValueError(f"restarted loop changed work or sampling {same} vs {fresh} vs {changed}")
        if length == 16 and unroll == 1:
            aliases = [("register", "mov %edi, %eax", "mov %eax, %edi")]
            if not checked:
                aliases.append(("memory", "mov %edi, -16(%rsp)", "mov -16(%rsp), %edi"))
            for kind, save, restore in aliases:
                direct = restart(length, ["mov %edi, %edi"], kind + "-direct", checked=checked, escape=[save])
                aliased = restart(length, [restore], kind + "-alias", checked=checked, escape=[save])
                if direct != aliased or not direct[2]:
                    raise ValueError(f"lost {kind} dependency {direct} vs {aliased}")
        span = 6 + int(length == unroll) + (length // unroll) * (unroll + len(latch) + (len(guard) if checked else 0))
        if span >= 320:
            if fresh != same:
                raise ValueError(f"long traversal unexpectedly overlapped {same} vs {fresh}")
        elif not baseline and (fresh[5] >= same[5] or (not checked and length != unroll and fresh[4] >= same[4])):
            raise ValueError(f"no overlap on independent restarts {same} vs {fresh}")
    return rows
