/* For each positive integer, divide by a constant until the quotient
 * reaches zero. The pair field records the exact number of digits. */
.global _start
.section .rodata
.p2align 12
table: .incbin "table"
end:
.text
_start:
    mov $ROUNDS, %r8d
    mov $BASE, %ebx
    xor %r9d, %r9d
outer:
    lea table(%rip), %rsi
    lea end(%rip), %rdi
next:
    mov (%rsi), %eax
    mov 4(%rsi), %ecx
    jmp loop
.p2align 5
loop:
    xor %edx, %edx
#if SIGNED
    idiv %ebx
#else
    div %ebx
#endif
    dec %ecx
    test TEST, TEST
    jnz loop
    or %eax, %r9d
    or %ecx, %r9d
    add $8, %rsi
    cmp %rdi, %rsi
    jne next
    dec %r8d
    jnz outer
    test %r9d, %r9d
    jnz error
    xor %edi, %edi
done:
    mov $60, %eax
    syscall
error:
    mov $1, %edi
    jmp done
.section .note.GNU-stack,"",@progbits
