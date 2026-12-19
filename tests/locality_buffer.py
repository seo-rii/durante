"""Check kernel buffer transfer charges and the ordinary sample budget."""


def check_buffer_controls(args, root, assemble, report_for):
    # All reads on stdin fit in one atomic pipe write. Keep output in a
    # private anonymous file and verify the resulting length in the guest.
    payload = 2048
    numbers = dict(read=0, write=1, pread64=17, pwrite64=18, readv=19, writev=20, getpid=39,
                   preadv=295, pwritev=296, preadv2=327, pwritev2=328)

    def run(call, chunk, result="full", *, dense=False):
        name = f"buffer-{call}-{chunk}-{result}" + ("-dense" if dense else "")
        reading = "read" in call
        positioned = call.startswith("p")
        vector = "v" in call
        rounds = payload // chunk
        # A zero-length call in each direction precedes any data movement.
        # Neither consumes the respective first-transfer allowance.
        setup = [
            "mov $319, %eax", "lea name(%rip), %rdi", "xor %esi, %esi", "syscall",
            "test %rax, %rax", "js failed", "mov %eax, %r12d",
            "mov %eax, %edi", "lea area(%rip), %rsi", "xor %edx, %edx",
            "mov $1, %eax", "syscall", "test %rax, %rax", "jne failed",
            "xor %edi, %edi", "xor %eax, %eax", "syscall", "test %rax, %rax", "jne failed",
            "mov $1, %edx", "xor %eax, %eax", "syscall", "cmp $1, %rax", "jne failed",
        ]
        if reading and positioned:
            setup += ["mov $77, %eax", "mov %r12d, %edi", f"mov ${payload}, %esi", "syscall",
                      "test %rax, %rax", "jne failed"]
        if result == "bad-fd":
            setup += ["mov $-1, %edi"]
        elif reading and not positioned:
            setup += ["xor %edi, %edi"]
        else:
            setup += ["mov %r12d, %edi"]
        size = 0 if result == "zero" else 2 if vector else chunk
        setup += ["lea vector(%rip), %rsi" if vector else "lea area(%rip), %rsi", f"mov ${size}, %edx",
                  "xor %r10d, %r10d", "xor %r8d, %r8d", "xor %r9d, %r9d", f"mov ${rounds}, %ebx"]
        expected = {"full": chunk, "zero": 0, "eof": 0, "bad-fd": -9}
        check = (["test %rax, %rax", "jle failed"] if call == "getpid" else
                 [f"cmp ${expected[result]}, %rax", "jne failed"])
        body = [f"mov ${numbers[call]}, %eax", "syscall", *check,
                f"add ${chunk}, %r10d", "dec %ebx", "jnz again"]
        # Leave room for the whole charge in the ordinary loops. No
        # application load or store competes for the sample budget.
        if not dense:
            body = ["nop"] * (64 - len(body)) + body
        writes = "write" in call and result == "full"
        length = payload if writes or (reading and positioned) else 0
        finish = ["mov $8, %eax", "mov %r12d, %edi", "xor %esi, %esi", "mov $2, %edx", "syscall",
                  f"cmp ${length}, %rax", "jne failed", "xor %edi, %edi", "mov $60, %eax", "syscall"]
        source = "\n".join([
            ".text", ".global _start", "_start:", *setup, "again:", *body, *finish,
            "failed:", "mov $1, %edi", "mov $60, %eax", "syscall",
            ".data", 'name: .asciz "buffer"', ".balign 64", "area: .fill 32,1,65",
            f"vector: .quad area,1,area+1,{chunk - 1}", "",
        ])
        binary = assemble(root, name, source)
        count = len(setup) + rounds * len(body) + len(finish)
        stdin = b"H" + (b"A" * payload if reading and not positioned and result == "full" else b"")
        plain, live = [report_for(args, name, binary, clock, stdin=stdin) for clock in (False, True)]
        for key in ("instructions", "activity", "locality", "rep_locality"):
            if plain[key] != live[key]:
                raise ValueError(f"{name}: live page changed {key}")
        if plain["instructions"] != count or plain["rep_bytes"]:
            raise ValueError(f"{name}: expected {count} instructions and no REP bytes")
        # The header consumed the first read. The first successful
        # write is still included in the initial launch cost.
        units = 9 * rounds if reading and result == "full" else 14 * (rounds - 1) if writes else 0
        activity = plain["activity"]
        cap = 2048 * activity["blocks"]
        if (units > cap) != dense:
            raise ValueError(f"{name}: wrong side of the sample budget, {units} vs {cap}")
        if activity["load_delay_x4"] != min(units, cap):
            raise ValueError(f"{name}: expected delay {min(units, cap)}, got {activity}")

    for call in ("read", "write"):
        run(call, 1)
        run(call, 32)
        run(call, 1, dense=True)
        run(call, 32, "zero")
        run(call, 32, "bad-fd")
    for call in ("readv", "writev", "pread64", "pwrite64", "preadv", "pwritev", "preadv2", "pwritev2"):
        run(call, 32)
    run("read", 32, "eof")
    run("readv", 32, "eof")
    run("getpid", 32)
