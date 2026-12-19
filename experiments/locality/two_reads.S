/* Compare signed elements of two arrays at the same position. The
 * harness supplies a regular file. Sum the winning 32-bit patterns
 * as unsigned words, separately for left and right. */
.global _start
.bss
.p2align 12
left:   .skip 4 * ROWS
right:  .skip 4 * ROWS
output: .skip 16

.text
_start:
    xor %eax, %eax
    xor %edi, %edi
    lea left(%rip), %rsi
    mov $(8 * ROWS), %edx
    syscall
    cmp $(8 * ROWS), %eax
    jne error
    mov $ROWS, %r8d
    mov $ROWS, %r9d
    lea left(%rip), %r10
    lea right(%rip), %r11
    mov $VISITS, %ebx
    xor %ecx, %ecx
    xor %r12d, %r12d
    xor %r13d, %r13d
    jmp head
.p2align 6
head:
    cmp %r8d, %ecx
    jae error
    /* Recompute each index in its own block so neither effective
     * address is a direct input to the entry-time observer. */
    movslq %ecx, %rax
    mov (%r10,%rax,4), %edi
    cmp %r9d, %ecx
    jae error
    movslq %ecx, %rdx
    mov (%r11,%rdx,4), %esi
    cmp %edi, %esi
    jl take_right
    add %rdi, %r12
    jmp latch
take_right:
    add %rsi, %r13
    jmp latch
    ud2
latch:
    inc %ecx
    and $(ROWS - 1), %ecx
    dec %ebx
    jnz head
    mov %r12, output(%rip)
    mov %r13, output+8(%rip)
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
