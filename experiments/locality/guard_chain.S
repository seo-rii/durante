/* Each pass visits every guard once. Equal words fall through in
 * ascending order. Unequal words visit 0, N-1, N-2, ..., 1, then the
 * same latch. Both words and the selector are read from a regular file. */
.global _start
.bss
.p2align 12
input:  .skip 12
output: .skip 16
.section .rodata
entries:
    .quad head_3_4, head_3_8, head_5_4, head_5_8, head_8_4, head_8_8

.text
_start:
    xor %eax, %eax
    xor %edi, %edi
    lea input(%rip), %rsi
    mov $12, %edx
    syscall
    cmp $12, %eax
    jne error
    mov (%rsi), %eax
    cmp $5, %eax
    ja error
    mov 4(%rsi), %r8d
    mov 8(%rsi), %r9d
    xor %r10d, %r10d
    xor %r11d, %r11d
    mov $VISITS, %ecx
    jmp *entries(,%rax,8)

.macro check width, target
    .set current, .
#if READS
    mov 4(%rsi), %eax
    mov 8(%rsi), %edx
#else
    mov %r8d, %eax
    mov %r9d, %edx
#endif
    .rept \width - 4
    nop
    .endr
    cmp %edx, %eax
    jne \target
    .set previous, current
.endm

.macro group name, count, width
    .p2align 6
head_\name:
    check \width, last_\name
    check \width, latch_\name
    .rept \count - 3
    check \width, previous
    .endr
last_\name:
    check \width, previous
latch_\name:
    add %rax, %r10
    add %rdx, %r11
    dec %ecx
    jnz head_\name
    jmp done
.endm
group 3_4, 3, 4
group 3_8, 3, 8
group 5_4, 5, 4
group 5_8, 5, 8
group 8_4, 8, 4
group 8_8, 8, 8

done:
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
