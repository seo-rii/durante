/* One pointer load per iteration in both loops. Only the address
 * base of the following loads changes from %r15 to %r14. */
.global _start
.bss
.balign 4096
data:   .skip (1 << 20) + 192
params: .skip 8
result: .skip 32

.section .rodata
.balign 64
slot: .quad data
.balign 64
targets:
    .quad held1, loaded1, held2, loaded2, held4, loaded4

.text
_start:
    xor %eax, %eax
    xor %edi, %edi
    lea params(%rip), %rsi
    mov $5, %edx
    syscall
    cmp $4, %eax
    jne invalid
    /* ASCII indices for width, size, stride and base. */
    mov (%rsi), %eax
    sub $0x30303030, %eax
    test $0xfefefefc, %eax
    jnz invalid
    cmp $2, %al
    ja invalid
    movzbl %al, %r12d
    shr $24, %eax
    lea (%rax,%r12,2), %r13d

    movzbl 1(%rsi), %edx
    sub $48, %edx
    imul $(131072 - 512), %edx, %edx
    add $512, %edx
    movzbl 2(%rsi), %ebx
    sub $48, %ebx
    imul $72, %ebx, %ebx
    inc %ebx
    lea slot(%rip), %rdi
    mov (%rdi), %r15
    lea 24(%rdx), %ecx
    xor %eax, %eax
/* Word i contains i + 1, including the 24 words of padding. */
initialize:
    inc %eax
    mov %rax, -8(%r15,%rax,8)
    cmp %ecx, %eax
    jb initialize

    dec %edx
    xor %eax, %eax
    xor %r8d, %r8d
    xor %r9d, %r9d
    xor %r10d, %r10d
    xor %r11d, %r11d
    mov $((1 << 21) + 17), %ecx
    jmp *targets(,%r13,8)

.macro reader label, width, base
.p2align 6
\label:
    mov (%rdi), %r14
    mov (\base,%rax,8), %rsi
.if \width >= 2
    mov 64(\base,%rax,8), %r12
.endif
.if \width == 4
    mov 128(\base,%rax,8), %r13
    mov 192(\base,%rax,8), %rbp
.endif
    add %rsi, %r8
.if \width >= 2
    add %r12, %r9
.endif
.if \width == 4
    add %r13, %r10
    add %rbp, %r11
.endif
    add %ebx, %eax
    and %edx, %eax
    dec %ecx
    jnz \label
    jmp finish
.endm

reader held1,   1, %r15
reader loaded1, 1, %r14
reader held2,   2, %r15
reader loaded2, 2, %r14
reader held4,   4, %r15
reader loaded4, 4, %r14

finish:
    mov %r8, result(%rip)
    mov %r9, result+8(%rip)
    mov %r10, result+16(%rip)
    mov %r11, result+24(%rip)
    mov $1, %eax
    mov $1, %edi
    lea result(%rip), %rsi
    mov $32, %edx
    syscall
    cmp $32, %eax
    jne invalid
    xor %edi, %edi
    mov $60, %eax
    syscall
invalid:
    mov $60, %eax
    mov $1, %edi
    syscall
.section .note.GNU-stack,"",@progbits
