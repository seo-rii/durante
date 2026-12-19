/* Each row has two independent positive trip counts. Both loops execute
 * five instructions per iteration. The first loop falls right into the
 * second, and the pair fits in one aligned 32-byte instruction region. */
.global _start
.section .rodata
.p2align 12
table: .incbin "table"
end:

.text
_start:
    mov $ROUNDS, %r8d
    xor %r10d, %r10d
    xor %r11d, %r11d
outer:
    lea table(%rip), %rsi
    lea end(%rip), %rdi
next:
    mov (%rsi), %ecx
    mov 4(%rsi), %edx
    mov %ecx, %eax
    mov %edx, %ebx
    jmp first
.p2align 5
first:
#if POP
    popcnt %ecx, %r12d
    add %r12d, %eax
    rol $5, %eax
#else
    add %ecx, %eax
    rol $5, %eax
    xor %ecx, %eax
#endif
    dec %ecx
    jnz first
second:
#if POP
    popcnt %edx, %r13d
    add %r13d, %ebx
    rol $5, %ebx
#else
    add %edx, %ebx
    rol $5, %ebx
    xor %edx, %ebx
#endif
    dec %edx
    jnz second
    add %eax, %r10d
    add %ebx, %r11d
    add $8, %rsi
    cmp %rdi, %rsi
    jne next
    dec %r8d
    jnz outer
    xor %edi, %edi
    cmp $CHECKSUM, %r10d
    jne error
    cmp $CHECKSUM, %r11d
    jne error
done:
    mov $60, %eax
    syscall
error:
    mov $1, %edi
    jmp done
.section .note.GNU-stack,"",@progbits
