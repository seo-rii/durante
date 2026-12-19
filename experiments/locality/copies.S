/* The checksum always consumes the copy. Only the input register of the
 * first LEA changes when the copy also feeds the next iteration. */
.set iterations, 1 << 23
.section .rodata
entries:
    .quad short32_mov_direct, short32_mov_copy, short32_lea_direct, short32_lea_copy
    .quad long32_mov_direct, long32_mov_copy, long32_lea_direct, long32_lea_copy
    .quad short64_mov_direct, short64_mov_copy, short64_lea_direct, short64_lea_copy
    .quad long64_mov_direct, long64_mov_copy, long64_lea_direct, long64_lea_copy

.bss
params: .skip 5
result: .skip 48

.text
.global _start
_start:
    xor %eax, %eax
    xor %edi, %edi
    lea params(%rip), %rsi
    mov $5, %edx
    syscall
    cmp $4, %eax
    jne invalid
    mov (%rsi), %r15d
    test $0xfefefefe, %r15d
    jne invalid
    /* Fold four bytes, each 0 or 1, into 8*width + 4*work + 2*op + path. */
    imul $0x08040201, %r15d, %r15d
    shr $24, %r15d
    mov $-309, %rdx
    mov %rdx, %rax
    mov %rdx, %rsi
    mov $-5, %rdi
    mov $iterations, %ecx
    xor %ebx, %ebx
    xor %r8d, %r8d
    xor %r9d, %r9d
    xor %r10d, %r10d
    xor %r11d, %r11d
    jmp *entries(,%r15,8)

.macro clamp work, width, op, path, input, selected, upper, lower, copy
    .p2align 7
\work\()\width\()_\op\()_\path:
    lea 17(\input), \selected
    cmp \upper, \selected
    cmova \upper, \selected
    cmp \lower, \selected
    cmovb \lower, \selected
.ifc \op,mov
    mov \selected, \copy
.else
    lea (%rdx), \copy
.endif
    add %rax, %rbx
.ifc \work,long
    add $3, %r8
    add $5, %r9
    add $7, %r10
    add $11, %r11
    add $13, %r8
    add $17, %r9
    add $19, %r10
    add $23, %r11
.endif
    dec %ecx
    jne \work\()\width\()_\op\()_\path
    jmp finish
.endm

.irp work,short,long
.irp op,mov,lea
    clamp \work, 32, \op, direct, %rdx, %edx, %edi, %esi, %eax
    clamp \work, 32, \op, copy,   %rax, %edx, %edi, %esi, %eax
    clamp \work, 64, \op, direct, %rdx, %rdx, %rdi, %rsi, %rax
    clamp \work, 64, \op, copy,   %rax, %rdx, %rdi, %rsi, %rax
.endr
.endr

finish:
    mov %rax, result(%rip)
    mov %rbx, result+8(%rip)
    mov %r8, result+16(%rip)
    mov %r9, result+24(%rip)
    mov %r10, result+32(%rip)
    mov %r11, result+40(%rip)
    mov $1, %eax
    mov $1, %edi
    lea result(%rip), %rsi
    mov $48, %edx
    syscall
    cmp $48, %eax
    jne invalid
    xor %edi, %edi
    mov $60, %eax
    syscall
invalid:
    mov $1, %edi
    mov $60, %eax
    syscall
.section .note.GNU-stack,"",@progbits
