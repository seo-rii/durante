/* Trace three distinct chains across fork, failed exec and successful exec.
 * The parent follows a far serial chain. The child starts with two nearby
 * chains, then follows one nearby byte chain in the replacement image. */
.section .rodata
.balign 64
far_table:
    .quad 16
    .zero 120
    .quad 0
near_table:
    .quad 1, 0
byte_table:
    .byte 1, 0
empty:
    .byte 0

.section .text
.global _start
_start:
    cmpq $1, (%rsp)
    jne replaced
    lea far_table(%rip), %rbx
    xor %ecx, %ecx
    mov $ROUNDS, %edx
1:  mov (%rbx,%rcx,8), %ecx
    dec %edx
    jnz 1b
    mov $57, %eax
    syscall
    test %eax, %eax
    jz child
    mov %eax, %edi
    xor %esi, %esi
    xor %edx, %edx
    xor %r10d, %r10d
    mov $61, %eax
    syscall
    cmp %edi, %eax
    setne %dil
    movzbl %dil, %edi
    mov $60, %eax
    syscall

child:
    lea near_table(%rip), %rbx
    xor %ecx, %ecx
    xor %r11d, %r11d
    mov $ROUNDS, %edx
2:  mov (%rbx,%rcx,8), %ecx
    mov (%rbx,%r11,8), %r11d
    dec %edx
    jnz 2b
    /* Discard the first checkpoint when execve("") fails. */
    lea empty(%rip), %rdi
    xor %esi, %esi
    xor %edx, %edx
    mov $59, %eax
    syscall
    mov 8(%rsp), %rdi
    xor %edx, %edx
    push %rdx
    push %rdi
    push %rdi
    mov %rsp, %rsi
    mov $59, %eax
    syscall
    ud2

replaced:
    lea byte_table(%rip), %rbx
    xor %r8d, %r8d
    mov $ROUNDS, %edx
3:  movzbl (%rbx,%r8,1), %r8d
    dec %edx
    jnz 3b
    xor %edi, %edi
    mov $60, %eax
    syscall
