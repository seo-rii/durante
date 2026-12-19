/* Locate the first -1 among consecutive 32-bit words. Accumulate
 * the signed byte offset from the end, or zero when absent. */
.global _start
.bss
.p2align 12
input: .skip BYTES

.macro check offset, base
    cmp \offset(\base), %eax
#if TAKEN
    jne 1f
    jmp hit\offset
1:
#else
    je hit\offset
#endif
.endm

.macro found offset
hit\offset:
#if !TAKEN
    nop  /* Balance the extra jump on a match in the taken layout. */
#endif
    add $\offset, %rsi
    jmp done
.endm

.text
_start:
    xor %eax, %eax
    xor %edi, %edi
    lea input(%rip), %rsi
    mov $BYTES, %edx
    syscall
    cmp $BYTES, %eax
    jne error
    lea BYTES(%rsi), %r8
    mov $ROUNDS, %r9d
    mov $-1, %eax
    xor %r10d, %r10d
pass:
    lea input(%rip), %rsi
    mov %rsi, %rdi
    jmp head

.p2align 6
head:
    check 0, %rsi
#if ALTERNATE
    check 4, %rdi
    check 8, %rsi
    check 12, %rdi
#else
    check 4, %rsi
    check 8, %rsi
    check 12, %rsi
#endif
    add $16, %rsi
    mov %rsi, %rdi
    cmp %r8, %rsi
    jb head
    jmp done

/* Forward matches use long jumps. All four targets are distinct. */
.p2align 8
    found 0
    found 4
    found 8
    found 12
done:
    sub %r8, %rsi
    add %rsi, %r10
    dec %r9d
    jnz pass
    mov %r10, input(%rip)
    mov $1, %eax
    mov $1, %edi
    lea input(%rip), %rsi
    mov $8, %edx
    syscall
    cmp $8, %eax
    jne error
    xor %edi, %edi
    mov $60, %eax
    syscall
error:
    mov $1, %edi
    mov $60, %eax
    syscall
.section .note.GNU-stack,"",@progbits
