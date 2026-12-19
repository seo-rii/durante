/* Each input byte gives a fresh trip count. The gap between the
 * register-only loops consists of two blocks on every restart. */
.global _start
.bss
.p2align 12
table:   .skip ROWS
runs:    .skip 4
.set bytes, . - table
output:  .skip 16

.text
_start:
    xor %eax, %eax
    xor %edi, %edi
    lea table(%rip), %rsi
    mov $bytes, %edx
    syscall
    cmp $bytes, %eax
    jne error
    mov %rsi, %r9
    lea runs(%rip), %rdx
    mov runs(%rip), %r8d
    xor %r10d, %r10d
    xor %r11d, %r11d
    jmp next

.p2align 6
next:
    movzbl (%rsi), %ecx
#if ADD
    /* A changed value can still depend on the preceding result. */
    add %ecx, %eax
#elif CARRY
    /* The first seed is the checked read length. Preserve the previous
     * result across every restart, including the end of the table. */
    mov %eax, %eax
#else
    mov %ecx, %eax
#endif
    test %ecx, %ecx
    jz error
inner:
#if MUL
    imul $33, %eax, %eax
    xor %ecx, %eax
    imul $37, %eax, %eax
#else
    lea (%rax,%rax,8), %eax
    xor %ecx, %eax
    rol $7, %eax
#endif
    add %ecx, %eax
    dec %ecx
    jnz inner
    add %rax, %r10
    add %r10, %r11
    inc %rsi
    cmp %rdx, %rsi
    cmove %r9, %rsi
    dec %r8d
    jnz next

    mov %r10, output(%rip)
    mov %r11, output+8(%rip)
    mov $1, %eax
    mov $1, %edi
    lea output(%rip), %rsi
    mov $16, %edx
    syscall
    cmp $16, %eax
    jne error
    xor %edi, %edi
    mov $60, %eax
    syscall
error:
    mov $1, %edi
    mov $60, %eax
    syscall
.section .note.GNU-stack,"",@progbits
