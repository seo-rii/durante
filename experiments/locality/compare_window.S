/* Match the two-arm fork in branch_paths.S. Each comparison reads
 * the same flag and both addresses use a one-byte displacement.
 * The selector chooses the length of the block ending in JNE. */
.global _start
.bss
.p2align 12
input:  .skip 4096
flags:  .skip ROWS
output: .skip 16
.set size, output - input
.section .rodata
entries:
    .quad pass_3, pass_7, pass_11, pass_12, pass_16, pass_24

.text
_start:
    xor %eax, %eax
    xor %edi, %edi
    lea input(%rip), %rsi
    mov $size, %edx
    syscall
    cmp $size, %eax
    jne error
    mov $ROUNDS, %r8d
    xor %r9d, %r9d
    xor %r10d, %r10d
    xor %r11d, %r11d
    xor %r12d, %r12d
    xor %r13d, %r13d
    xor %r14d, %r14d
    xor %r15d, %r15d
    movzbl input(%rip), %eax
    cmp $5, %eax
    ja error
    jmp *entries(,%rax,8)

.macro run n
pass_\n:
    lea flags(%rip), %rsi
    lea output(%rip), %rdi
    jmp head_\n
    .p2align 6
head_\n:
    /* Four independent chains leave the flags, pointer and sums alone. */
    .set lane, 0
    .rept \n - 3
        .if lane == 0
        lea 1(%r12), %r12
        .elseif lane == 1
        lea 1(%r13), %r13
        .elseif lane == 2
        lea 1(%r14), %r14
        .else
        lea 1(%r15), %r15
        .endif
        .set lane, (lane + 1) % 4
    .endr
    lea -1(%rsi), %rax
#if CALCULATED
    cmpb $0, 1(%rax)
#else
    {disp8} cmpb $0, (%rsi)
#endif
    jne one_\n
    lea 1(%r11,%r9), %r9
    jmp join_\n
one_\n:
    lea 1(%r11,%r10), %r10
    jmp join_\n
    ud2
join_\n:
    add $6, %r11
    inc %rsi
    cmp %rdi, %rsi
    jne head_\n
    dec %r8d
    jne pass_\n
    jmp done
.endm
run 3
run 7
run 11
run 12
run 16
run 24

done:
    mov %r9, output(%rip)
    mov %r10, output+8(%rip)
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
