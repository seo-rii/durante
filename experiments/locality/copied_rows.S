/* Fix the initialization and walk lengths. Only the active cycle
 * size and the destination of the indexed load vary between builds.
 * Row zero is reserved. Row i + 1 links to LCG(i) + 1 in both columns. */
    .file "copied_rows.S"
    .section .bss
    .balign 4096
table:
    .skip 8 * ((1 << 22) + 1)
    .section .text
    .globl _start
_start:
    lea table(%rip), %r15
    mov $(1 << 22), %r12d
    xor %ecx, %ecx
fill:
    imul $1664525, %ecx, %eax
    add $1013904223, %eax
    and $(CYCLE - 1), %eax
    inc %eax
    mov %eax, 8(%r15,%rcx,8)
    mov %eax, 12(%r15,%rcx,8)
    inc %ecx
    cmp %r12d, %ecx
    jne fill
    inc %r12d
    mov $1, %r8d
    mov $0x56c12879, %ebx
    mov $((1 << 22) + 1), %ebp
    jmp check
next:
    mov RESULT, %r8d  /* self-copy on the direct path */
    dec %ebp
    cmp $1, %ebp
    jbe finish
check:
    cmp %r12, %r8
    jae fail
read_row:
    lea -2(%rbp), %ecx
    xor %eax, %eax
    bt %ecx, %ebx
    setb %al
    lea (%r15,%r8,8), %rcx
    mov (%rcx,%rax,4), RESULT
    test RESULT, RESULT
    jne next
fail:
    ud2
finish:
    cmp $1, %r8d
    jne fail
    xor %edi, %edi
    mov $60, %eax
    syscall
    .section .note.GNU-stack,"",@progbits
