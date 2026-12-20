/* Each 16-byte row stores the same successor in four columns. Compute
 * the successor independently in %esi on every path. The negative
 * controls use only this shadow index to form the next address. */
.global _start
.bss
.p2align 12
table:  .skip 16 * ROWS
input:  .skip 8
output: .skip 40

.text
_start:
    xor %eax, %eax
    xor %edi, %edi
    lea input(%rip), %rsi
    mov $8, %edx
    syscall
    cmp $8, %eax
    jne error
    mov (%rsi), %ebx
    cmp $3, %ebx
    ja error
    mov 4(%rsi), %r12d
    test %r12d, %r12d
    jz error
    cmp $ROWS, %r12d
    ja error
    lea -1(%r12), %edx
    test %edx, %r12d
    jnz error
    shl $2, %r12d
    lea table(%rip), %rdi
    xor %ecx, %ecx
    mov %rdi, %r14
    jmp fill

/* Write every page at all active sizes. The increment is odd and
 * the multiplier is one modulo four, giving a full power-of-two cycle. */
.p2align 5
fill:
    imul $1664525, %ecx, %eax
    add $1013904223, %eax
    and %edx, %eax
    mov %eax, (%r14)
    mov %eax, 4(%r14)
    mov %eax, 8(%r14)
    mov %eax, 12(%r14)
    add $16, %r14
    inc %ecx
    cmp $ROWS, %ecx
    jb fill
    xor %ecx, %ecx
    xor %esi, %esi
    mov $VISITS, %r8d
    xor %r9d, %r9d
    xor %r10d, %r10d
    xor %r14d, %r14d
    xor %r15d, %r15d
    jmp *entries(,%rbx,8)

/* A multiply of the countdown chooses the column independently of
 * both indices. Check sums and prefixes of the loaded rows and the
 * actual element indices, including the column bits. */
.macro walk name, index, checked
.p2align 6
\name:
    imul $0x9e3779b1, %r8d, %r11d
    shr $30, %r11d
    lea (%r11,\index,4), %rax
.if \checked
    cmp %r12, %rax
    jae error
    mov (%rdi,%rax,4), %ecx
.else
    mov (%rdi,%rax,4), %r13d
    mov %r13d, %ecx
.endif
    imul $1664525, %esi, %esi
    add $1013904223, %esi
    and %edx, %esi
    add %rcx, %r9
    add %r9, %r10
    add %rax, %r14
    add %r14, %r15
    dec %r8d
.if !\checked
    test %r8d, %r8d
.endif
    jnz \name
    jmp done
.endm

walk copy, %rcx, 0
walk copy_independent, %rsi, 0
walk checked, %rcx, 1
walk checked_independent, %rsi, 1

done:
    cmp %esi, %ecx
    jne error
    mov %rcx, output(%rip)
    mov %r9, output+8(%rip)
    mov %r10, output+16(%rip)
    mov %r14, output+24(%rip)
    mov %r15, output+32(%rip)
    mov $1, %eax
    mov $1, %edi
    lea output(%rip), %rsi
    mov $40, %edx
    syscall
    cmp $40, %eax
    jne error
    xor %edi, %edi
    mov $60, %eax
    syscall
error:
    mov $1, %edi
    mov $60, %eax
    syscall

.section .rodata
entries: .quad copy, copy_independent, checked, checked_independent
.section .note.GNU-stack,"",@progbits
