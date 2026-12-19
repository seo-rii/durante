/* Each visit executes three conditional blocks. Both tests use the
 * same token and the second can branch straight to either latch. */
    .global _start
    .text
_start:
    xor %eax, %eax
    xor %edi, %edi
    lea input(%rip), %rsi
    mov $ROWS, %edx
    syscall
    cmp $ROWS, %eax
    jne error
    lea table(%rip), %r9
    mov $VISITS, %ecx
    xor %r10d, %r10d
    xor %r11d, %r11d
    jmp first

    .macro probe mask
    mov %ecx, %edx
    neg %edx
    and $(ROWS-1), %edx
    movzbl (%rsi,%rdx), %edi
    testb $\mask, (%r9,%rdi)
    .endm

    .p2align 6
first:
    probe 1
    jne first_set
first_clear:
    add %rcx, %r10
    probe 2
    jne second_set
second_clear:
    add %rcx, %r11
    dec %ecx
    jnz first
    ud2  /* every input has the second bit set at the last visit */
first_set:
    sub %rcx, %r10
    probe 2
    je second_clear
second_set:
    sub %rcx, %r11
    dec %ecx
    jnz first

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

    .section .rodata
    .p2align 6
table:
    .byte 0, 1, 2, 3
    .bss
    .p2align 12
input:
    .skip ROWS
output:
    .skip 16
    .section .note.GNU-stack,"",@progbits
