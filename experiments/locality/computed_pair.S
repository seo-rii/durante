/* Each 64-byte record holds (line, line xor 1). Read records in the
 * order supplied on stdin. The larger of the two words contributes to
 * a separate weighted sum for each outcome of the comparison. */
.global _start
.bss
.p2align 12
offsets: .skip 4 * ROWS
arena:   .skip 64 * ROWS

.text
_start:
    xor %eax, %eax
    xor %edi, %edi
    lea offsets(%rip), %rsi
    mov $(4 * ROWS), %edx
    syscall
    cmp $(4 * ROWS), %eax
    jne error
    lea arena(%rip), %rbx
    xor %ecx, %ecx
    jmp fill

.p2align 5
fill:
    andl $(64 * (ROWS - 1)), (%rsi,%rcx,4)
    mov %rcx, (%rbx)
    mov %ecx, %eax
    xor $1, %eax
    mov %rax, 8(%rbx)
    add $64, %rbx
    inc %ecx
    cmp $ROWS, %ecx
    jb fill

    lea arena(%rip), %r12
    mov $ROUNDS, %r8d
    xor %r9d, %r9d
    xor %r10d, %r10d
    mov $1, %r11d
pass:
    lea offsets(%rip), %rsi
    jmp key
.p2align 6
key:
    mov (%rsi), %ebx
    add %r12, %rbx
    jmp pair
.p2align 5
pair:
    /* Both addresses are ready in RBX on entry. Only one guest
     * expresses them through RDI, which is first defined here. */
    mov %rbx, %rdi
    add $32, %rdi
#if CALCULATED
    mov -32(%rdi), %rax
    mov -24(%rdi), %rdx
#else
    {disp8} mov (%rbx), %rax
    mov 8(%rbx), %rdx
#endif
    cmp %rdx, %rax
    ja odd
    imul %r11, %rdx
    add %rdx, %r9
    jmp next
odd:
    imul %r11, %rax
    add %rax, %r10
    jmp next
    ud2
next:
    inc %r11
    add $4, %rsi
    cmp %r12, %rsi
    jne key
    dec %r8d
    jne pass

    mov %r9, offsets(%rip)
    mov %r10, offsets+8(%rip)
    mov $1, %eax
    mov $1, %edi
    lea offsets(%rip), %rsi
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
