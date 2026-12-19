/* Three conditional forks per visit. Each re-reads the flag byte through
 * a dependent lookup in the same cache line. Both arms take three
 * instructions and add the remaining visit count with opposite signs. */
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
    xor %r12d, %r12d
    jmp first

    .macro fork mask, target
    mov %ecx, %edx
    neg %edx
    and $(ROWS-1), %edx
    movzbl (%rsi,%rdx), %edi
    testb $\mask, (%r9,%rdi)
    jne \target
    .endm

    .p2align 6
first:
    fork 1, first_set
    add %rcx, %r10
    test %ecx, %ecx
    jnz second
    ud2
first_set:
    sub %rcx, %r10
    test %ecx, %ecx
    jnz second
    ud2
second:
    fork 2, second_set
    add %rcx, %r11
    test %ecx, %ecx
    jnz third
    ud2
second_set:
    sub %rcx, %r11
    test %ecx, %ecx
    jnz third
    ud2
third:
    fork 4, third_set
    add %rcx, %r12
    dec %ecx
    jnz first
    ud2  /* all streams end with the third bit set */
third_set:
    sub %rcx, %r12
    dec %ecx
    jnz first

    mov %r10, output(%rip)
    mov %r11, output+8(%rip)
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

    .section .rodata
    .p2align 6
table:
    .byte 0, 1, 2, 3, 4, 5, 6, 7
    .skip 248
    .bss
    .p2align 12
input:
    .skip ROWS
output:
    .skip 24
    .section .note.GNU-stack,"",@progbits
