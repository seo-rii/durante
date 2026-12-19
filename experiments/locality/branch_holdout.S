/* Return three position-weighted sums of unsigned 16-bit amounts:
 * the full amount and the portions above each of two thresholds.
 * The input is a regular file. Visit numbers continue across passes. */
.global _start
.bss
.p2align 12
amounts: .skip 2 * ROWS
output:  .skip 24

.text
_start:
    xor %eax, %eax
    xor %edi, %edi
    lea amounts(%rip), %rsi
    mov $(2 * ROWS), %edx
    syscall
    cmp $(2 * ROWS), %eax
    jne error
    mov $ROUNDS, %r8d
    xor %r9d, %r9d
    xor %r10d, %r10d
    xor %r11d, %r11d
    xor %r12d, %r12d
pass:
    lea amounts(%rip), %rsi
    lea output(%rip), %rdi
    jmp head
.p2align 6
head:
    movzwl (%rsi), %eax
#if FORK
    cmp $32767, %eax
    ja upper
    inc %r11
    imul %r11, %rax
    add %rax, %r9
    jmp latch
upper:
#endif
    inc %r11
    mov %rax, %rdx
    imul %r11, %rdx
    add %rdx, %r9
#if RARE
    /* Test the rare condition first. Each adjustment falls through. */
    cmp $64511, %eax
    jbe lower
    lea -64511(%rax), %rdx
    imul %r11, %rdx
    add %rdx, %r12
lower:
    cmp $32767, %eax
    jbe latch
    sub $32767, %eax
    imul %r11, %rax
    add %rax, %r10
#else
#if !FORK
    cmp $32767, %eax
    jbe latch
#endif
    lea -32767(%rax), %rdx
    imul %r11, %rdx
    add %rdx, %r10
    cmp $64511, %eax
    jbe latch
    sub $64511, %eax
    imul %r11, %rax
    add %rax, %r12
#endif
latch:
    add $2, %rsi
    cmp %rdi, %rsi
    jne head
    dec %r8d
    jne pass
    mov %r9, output(%rip)
    mov %r10, output+8(%rip)
    mov %r12, output+16(%rip)
    mov $1, %eax
    mov $1, %edi
    lea output(%rip), %rsi
    mov $24, %edx
    syscall
    cmp $24, %eax
    jne error
    xor %edi, %edi
    mov $60, %eax
    syscall
error:
    mov $1, %edi
    mov $60, %eax
    syscall
.section .note.GNU-stack,"",@progbits
