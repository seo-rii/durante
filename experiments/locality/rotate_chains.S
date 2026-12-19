/* Four consecutive intervals of one 64-bit recurrence. The serial
 * version advances the first seed through all four. The parallel
 * version advances each seed by one interval. Emit the same endpoints. */
.global _start
.bss
output: .skip 32

.text
.macro step reg
    rol $13, \reg
    add $0x13579bdf, \reg
    xor $0x2468ace1, \reg
.endm
.macro body
    .rept STEPS / 4
        step %r8
#if CHAINS == 4
        step %r9
        step %r10
        step %r11
#else
        step %r8
        step %r8
        step %r8
#endif
    .endr
.endm

_start:
    movabs $S0, %r8
    movabs $S1, %r9
    movabs $S2, %r10
    movabs $S3, %r11
    mov $ROUNDS, %ecx
    jmp again
.p2align 6
again:
#if CALL
    call mix
#else
    body
    test %ecx, %ecx
    jz error
#endif
latch:
    dec %ecx
    jnz again
#if CHAINS == 4
    mov %r8, output(%rip)
    mov %r9, output+8(%rip)
    mov %r10, output+16(%rip)
    mov %r11, output+24(%rip)
#else
    mov %r9, output(%rip)
    mov %r10, output+8(%rip)
    mov %r11, output+16(%rip)
    mov %r8, output+24(%rip)
#endif
    mov $1, %eax
    mov $1, %edi
    lea output(%rip), %rsi
    mov $32, %edx
    syscall
    cmp $32, %eax
    jne error
    xor %edi, %edi
    mov $60, %eax
    syscall
error:
    mov $1, %edi
    mov $60, %eax
    syscall
#if CALL
.p2align 6
mix:
    body
    ret
#endif
.section .note.GNU-stack,"",@progbits
