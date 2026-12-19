/* Echo one payload. The header selects size, which leg to split, and
 * the chunk size on that leg. The other leg uses full 4 KiB transfers. */
.global _start
.bss
.balign 4096
buffer: .skip 49152

.section .rodata
.balign 4
sizes: .long 4096, 16384, 49152
chunks: .long 1, 256

.text
_start:
    xor %eax, %eax
    xor %edi, %edi
    lea buffer(%rip), %rsi
    mov $4096, %edx
    syscall
    cmp $4096, %eax
    jne invalid

    /* The first four bytes are three ASCII indices and a newline. */
    mov (%rsi), %eax
    xor $0x0a303030, %eax
    test $0xfffefefc, %eax
    jnz invalid
    cmp $2, %al
    ja invalid
    movzbl %al, %ecx
    mov sizes(,%rcx,4), %r8d
    add %rsi, %r8
    mov %eax, %ecx
    shr $16, %ecx
    mov chunks(,%rcx,4), %r9d
    mov %edx, %r10d
    test $256, %eax
    cmovnz %r9d, %r10d
    cmovz %r9d, %edx

read_loop:
    xor %eax, %eax
    syscall
    cmp %edx, %eax
    jne invalid
    add %rdx, %rsi
    cmp %r8, %rsi
    jb read_loop

rewind:
    lea buffer(%rip), %rsi
    mov %r10d, %edx
    mov $1, %edi

write_loop:
    mov %edi, %eax
    syscall
    cmp %edx, %eax
    jne invalid
    add %rdx, %rsi
    cmp %r8, %rsi
    jb write_loop

finish:
    xor %edi, %edi
    mov $60, %eax
    syscall
invalid:
    mov $1, %edi
    mov $60, %eax
    syscall
.section .note.GNU-stack,"",@progbits
